import asyncio
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from config import ADMIN_IDS
from database import bot
from texts import get_text

logger = logging.getLogger(__name__)

# === АДМІН-ПАНЕЛЬ ===
async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка команди /admin"""
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        return
        
    keyboard = [
        [InlineKeyboardButton("➕ Додати відео", callback_data="admin_add_video")],
        [InlineKeyboardButton("📤 Масове завантаження", callback_data="admin_bulk_upload")],
        [InlineKeyboardButton("📢 Масова розсилка", callback_data="admin_broadcast")],
        [InlineKeyboardButton("📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton("👥 Користувачі", callback_data="admin_users")],
        [InlineKeyboardButton("🌍 Змінити мову всім на EN", callback_data="admin_reset_lang")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if hasattr(update, 'message') and update.message:
        await update.message.reply_text("🔧 **Адмін-панель**", reply_markup=reply_markup, parse_mode='Markdown')
    elif hasattr(update, 'callback_query') and update.callback_query:
        await update.callback_query.edit_message_text("🔧 **Адмін-панель**", reply_markup=reply_markup, parse_mode='Markdown')

async def handle_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка адмін колбеків"""
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id
    
    if user_id not in ADMIN_IDS:
        await query.answer("❌ У вас немає доступу до адмін-панелі")
        return
    
    if data == "admin_add_video":
        bot.temp_admin_data[user_id] = {"action": "upload_video"}
        await query.edit_message_text("🔹 **Додавання відео**\n\nНадішліть відео файл з описом (опціонально)", parse_mode='Markdown')
        
    elif data == "admin_bulk_upload":
        bot.temp_admin_data[user_id] = {"action": "bulk_upload", "videos": []}
        await query.edit_message_text("📤 **Масове завантаження**\n\nНадсилайте відео одне за одним. Після завершення напишіть /done", parse_mode='Markdown')
        
    elif data == "admin_broadcast":
        bot.temp_admin_data[user_id] = {"action": "broadcast"}
        await query.edit_message_text("📢 **Масова розсилка**\n\nНапишіть повідомлення для розсилки всім користувачам:", parse_mode='Markdown')
        
    elif data == "admin_stats":
        await show_admin_stats(update)
        
    elif data == "admin_users":
        await show_admin_users(update)
    
    elif data == "admin_reset_lang":
        # Оновлюємо мову всіх користувачів на англійську
        import sqlite3
        with sqlite3.connect('adult_bot.db', timeout=30.0) as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET language_code = ?', ('en',))
            cursor.execute('SELECT COUNT(*) FROM users WHERE language_code = ?', ('en',))
            count = cursor.fetchone()[0]
        
        await query.edit_message_text(
            f"✅ **Мову змінено**\n\n"
            f"Усім {count} користувачам встановлено англійську мову.",
            parse_mode='Markdown'
        )
    
    elif data == "admin_back":
        await show_admin_panel(update, context)

# === СТАТИСТИКА ===
async def show_admin_stats(update: Update) -> None:
    """Показати статистику для адміна"""
    query = update.callback_query
    stats = bot.get_user_stats()
    
    text = "📊 **Статистика бота**\n\n"
    text += f"👥 Всього користувачів: {stats['total_users']}\n"
    text += f"✅ Підтверджених: {stats['verified_users']}\n"
    text += f"🔹 Всього відео: {stats['total_videos']}\n"
    text += f"👀 Всього переглядів: {stats['total_views']}\n\n"
    
    text += "🌍 **Мови користувачів:**\n"
    for lang, count in stats['languages']:
        flag = {"uk": "🇺🇦", "ru": "🇷🇺", "en": "🇺🇸"}.get(lang, "🌍")
        text += f"{flag} {lang}: {count}\n"
    
    if stats.get('daily_registrations'):
        text += "\n📈 **Реєстрації за останні 7 днів:**\n"
        for date, count in stats['daily_registrations']:
            text += f"{date}: {count} нових\n"
    
    keyboard = [[InlineKeyboardButton("◀️ Назад", callback_data="admin_back")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def show_admin_users(update: Update) -> None:
    """Показати топ користувачів для адміна"""
    query = update.callback_query
    
    import sqlite3
    conn = sqlite3.connect('adult_bot.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT first_name, username, videos_watched, hearts, created_at
        FROM users 
        WHERE age_verified = 1
        ORDER BY videos_watched DESC 
        LIMIT 20
    ''')
    top_users = cursor.fetchall()
    conn.close()
    
    text = "👥 **Топ-20 користувачів**\n\n"
    
    if not top_users:
        text += "Немає активних користувачів."
    else:
        for i, (name, username, watched, hearts, created) in enumerate(top_users):
            username_str = f"@{username}" if username else "без username"
            text += f"**{i+1}. {name}** ({username_str})\n"
            text += f"🔹 Переглядів: {watched} | ❤️ Сердець: {hearts}\n"
            text += f"📅 Зареєстрований: {created[:10]}\n\n"
    
    keyboard = [[InlineKeyboardButton("◀️ Назад", callback_data="admin_back")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')

# === ЗАВАНТАЖЕННЯ ВІДЕО ===
async def handle_video_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка завантаження відео адміністратором"""
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS or not bot.temp_admin_data.get(user_id):
        return

    action = bot.temp_admin_data[user_id].get("action")
    
    if action == "upload_video":
        file_id = update.message.video.file_id
        description = update.message.caption or ""
        video_id = bot.add_video(file_id, description)
        await update.message.reply_text(f"✅ Відео додано з ID: {video_id}")
        bot.temp_admin_data[user_id] = {}
        
    elif action == "bulk_upload":
        file_id = update.message.video.file_id
        description = update.message.caption or ""
        
        if "videos" not in bot.temp_admin_data[user_id]:
            bot.temp_admin_data[user_id]["videos"] = []
            
        bot.temp_admin_data[user_id]["videos"].append({
            "file_id": file_id,
            "description": description
        })
        
        count = len(bot.temp_admin_data[user_id]["videos"])
        await update.message.reply_text(f"🔹 Відео #{count} додано до черги. Продовжуйте надсилати або напишіть /done")

# === РОЗСИЛКА ===
async def handle_admin_broadcast_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка повідомлення для масової розсилки"""
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS or not bot.temp_admin_data.get(user_id) or bot.temp_admin_data[user_id].get("action") != "broadcast":
        return
        
    # Отримуємо всіх користувачів
    users = bot.get_all_users()
    message_text = update.message.text
    
    await update.message.reply_text(f"📢 Розпочинаю розсилку для {len(users)} користувачів...")
    
    success_count = 0
    failed_count = 0
    
    for target_user_id in users:
        try:
            await context.bot.send_message(chat_id=target_user_id, text=message_text)
            success_count += 1
            
            # Невелика затримка щоб не спамити Telegram API
            await asyncio.sleep(0.05)
            
        except Exception as e:
            failed_count += 1
            logger.error(f"Failed to send message to {target_user_id}: {e}")
    
    await update.message.reply_text(
        f"✅ **Розсилка завершена**\n\n"
        f"📤 Відправлено: {success_count}\n"
        f"❌ Помилок: {failed_count}",
        parse_mode='Markdown'
    )
    
    bot.temp_admin_data[user_id] = {}

# === ЗАВЕРШЕННЯ АДМІН ДІЙ ===
async def handle_admin_done_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Завершення адмін-дії"""
    user_id = update.message.from_user.id
    if user_id not in ADMIN_IDS or not bot.temp_admin_data.get(user_id):
        return
    
    action = bot.temp_admin_data[user_id].get("action")
    
    if action == "bulk_upload":
        videos = bot.temp_admin_data[user_id].get("videos", [])
        if videos:
            video_ids = bot.add_videos_bulk(videos)
            await update.message.reply_text(
                f"✅ **Масове завантаження завершено**\n\n"
                f"🔹 Додано відео: {len(video_ids)}\n"
                f"🆔 ID відео: {', '.join(map(str, video_ids))}",
                parse_mode='Markdown'
            )
        else:
            await update.message.reply_text("❌ Не було додано жодного відео")
    
    # Видаляємо тимчасові дані
    bot.temp_admin_data[user_id] = {}