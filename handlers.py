import asyncio
import logging
import sqlite3
import aiohttp
import json
import uuid
import hashlib
import hmac
import traceback

from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Message, LabeledPrice
from telegram.ext import ContextTypes

from config import ADMIN_IDS, BOT_USERNAME, FREE_LIMIT, HEARTS_PACKAGES, CRYPTOPAY_TOKEN
from database import bot
from texts import get_text, ACHIEVEMENT_TEXTS

logger = logging.getLogger(__name__)

def get_video_reaction_keyboard(user_id: int, video_id: int, likes: int, dislikes: int):
    """Створити клавіатуру з поточним станом лайків/дизлайків"""
    # Перевіряємо чи користувач вже поставив реакцію
    with sqlite3.connect('adult_bot.db', timeout=30.0) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT action FROM user_video_interactions
            WHERE user_id = ? AND video_id = ? AND action IN ('like', 'dislike')
        ''', (user_id, video_id))
        user_reaction = cursor.fetchone()

    # Створюємо текст для кнопок з індикаторами
    if user_reaction and user_reaction[0] == 'like':
        like_text = f"👍 {likes} ✅"
        dislike_text = f"👎 {dislikes}"
    elif user_reaction and user_reaction[0] == 'dislike':
        like_text = f"👍 {likes}"
        dislike_text = f"👎 {dislikes} ✅"
    else:
        like_text = f"👍 {likes}"
        dislike_text = f"👎 {dislikes}"

    keyboard = [
        [
            InlineKeyboardButton(like_text, callback_data=f"like_{video_id}"),
            InlineKeyboardButton(dislike_text, callback_data=f"dislike_{video_id}")
        ],
        [
            InlineKeyboardButton(get_text(user_id, 'next_video'), callback_data="next_video")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка команди /start"""
    user = update.effective_user
    user_id = user.id

    if not bot.get_user_info(user_id):
        referrer_id = None
        if context.args and context.args[0].startswith("ref_"):
            referrer_id = bot.get_user_by_referral_code(context.args[0])

        subscription_granted = bot.add_user(user_id, user.username, user.first_name, 'en', referrer_id)

        if subscription_granted and referrer_id:
            try:
                referral_count = bot.get_referral_count(referrer_id)
                
                # Визначаємо тип підписки та тривалість
                subscription_types = {
                    'weekly': {'duration_key': 'subscription_duration_7', 'type_key': 'weekly_subscription'},
                    'monthly': {'duration_key': 'subscription_duration_30', 'type_key': 'monthly_subscription'},
                    'premium': {'duration_key': 'subscription_duration_90', 'type_key': 'premium_subscription'}
                }
                
                if subscription_granted in subscription_types:
                    sub_info = subscription_types[subscription_granted]
                    subscription_type = get_text(referrer_id, sub_info['type_key'])
                    duration = get_text(referrer_id, sub_info['duration_key'])
                    
                    congratulations_text = get_text(referrer_id, 'referral_subscription_granted',
                                                  subscription_type=subscription_type,
                                                  count=referral_count,
                                                  duration=duration)

                    await context.bot.send_message(
                        referrer_id,
                        congratulations_text,
                        parse_mode='Markdown'
                    )

            except Exception as e:
                print(f"Error notifying referrer about subscription: {e}")

    if not bot.is_age_verified(user_id):
        await show_age_verification(update)
    else:
        await show_main_menu(update, user_id)

async def show_age_verification(update: Update) -> None:
    """Показати меню підтвердження віку"""
    user_id = update.effective_user.id
    keyboard = [
        [
            InlineKeyboardButton(get_text(user_id, 'age_confirm'), callback_data="verify_age"),
            InlineKeyboardButton(get_text(user_id, 'age_deny'), callback_data="deny_age")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(get_text(user_id, 'age_verification'), reply_markup=reply_markup)

async def show_main_menu(update: Update, user_id: int, message: Message = None) -> None:
    """Показати головне меню - виправлена версія"""
    user_info = bot.get_user_info(user_id)

    if not user_info:
        user = update.effective_user
        bot.add_user(user_id, user.username, user.first_name, 'en')
        user_info = bot.get_user_info(user_id)

    keyboard = [
        [KeyboardButton(get_text(user_id, 'watch_video'))],
        [KeyboardButton(get_text(user_id, 'profile'))]
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

    text = get_text(user_id, 'welcome', hearts=user_info['hearts'], watched=user_info['videos_watched'], limit=FREE_LIMIT)

    # Виправлена логіка відправки повідомлення
    if message:
        await message.reply_text(text, reply_markup=reply_markup)
    elif update.message:
        await update.message.reply_text(text, reply_markup=reply_markup)
    elif update.callback_query:
        # Якщо це callback query, редагуємо повідомлення і надсилаємо нове з клавіатурою
        query = update.callback_query
        try:
            await query.edit_message_text("✅ Вік підтверджено! Переходимо до головного меню...")
        except:
            pass  # Ігноруємо помилки редагування
        
        # Надсилаємо нове повідомлення з головним меню
        await query.message.reply_text(text, reply_markup=reply_markup)
    else:
        # Якщо нічого не вийшло, використовуємо context.bot
        await update.get_bot().send_message(user_id, text, reply_markup=reply_markup)

async def show_video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Надіслати користувачу відео"""
    user_id = update.effective_user.id
    query = update.callback_query

    if query:
        await query.answer()

    if not bot.can_watch_free_video(user_id):
        keyboard = [
            [InlineKeyboardButton(get_text(user_id, 'buy_subscription'), callback_data="show_subscriptions")],
            [InlineKeyboardButton(get_text(user_id, 'invite_friends'), callback_data="show_referrals")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        if query:
            await query.edit_message_text(get_text(user_id, 'limit_reached'), reply_markup=reply_markup)
        else:
            await update.message.reply_text(get_text(user_id, 'limit_reached'), reply_markup=reply_markup)
        return

    video = bot.get_next_video(user_id)

    if not video:
        text = get_text(user_id, 'out_of_videos')
        if query:
            await query.delete_message()
            await context.bot.send_message(chat_id=user_id, text=text)
        else:
            await update.message.reply_text(text)
        return

    try:
        new_achievements = bot.record_video_view(user_id, video['id'])
    except Exception as e:
        print(f"Error recording video view: {e}")
        new_achievements = []

    reply_markup = get_video_reaction_keyboard(user_id, video['id'], video['likes'], video['dislikes'])

    try:
        if query:
            await query.delete_message()
            await context.bot.send_video(
                chat_id=user_id,
                video=video['file_id'],
                caption=video['description'],
                reply_markup=reply_markup
            )
        else:
            await update.message.reply_video(
                video=video['file_id'],
                caption=video['description'],
                reply_markup=reply_markup
            )
    except Exception as e:
        logger.error(f"Failed to send video: {e}")
        await update.effective_message.reply_text("Error sending video. Try again.")

    # ВИПРАВЛЕНА ЧАСТИНА - відправка повідомлень про досягнення з правильною мовою
    if new_achievements:
        # Отримуємо мову користувача
        user_info = bot.get_user_info(user_id)
        language = user_info['language_code'] if user_info else 'en'
        
        # Формуємо повідомлення залежно від мови користувача
        if language == 'uk':
            message_text = f"🎉 **Нові досягнення!**\n\n"
            for name, reward in new_achievements:
                message_text += f"**{name}** (+{reward} ❤)\n"
        elif language == 'ru':
            message_text = f"🎉 **Новые достижения!**\n\n"
            for name, reward in new_achievements:
                message_text += f"**{name}** (+{reward} ❤)\n"
        else:  # English
            message_text = f"🎉 **New achievements!**\n\n"
            for name, reward in new_achievements:
                message_text += f"**{name}** (+{reward} ❤)\n"
        
        try:
            await context.bot.send_message(user_id, message_text, parse_mode='Markdown')
        except Exception as e:
            try:
                # Якщо Markdown не працює, відправляємо простий текст
                if language == 'uk':
                    simple_text = f"Нові досягнення! {', '.join([f'{name} (+{reward} сердечок)' for name, reward in new_achievements])}"
                elif language == 'ru':
                    simple_text = f"Новые достижения! {', '.join([f'{name} (+{reward} сердечек)' for name, reward in new_achievements])}"
                else:
                    simple_text = f"New achievements! {', '.join([f'{name} (+{reward} hearts)' for name, reward in new_achievements])}"
                await context.bot.send_message(user_id, simple_text)
            except Exception as e2:
                pass
                
                # === ОБРОБНИКИ КОЛБЕКІВ КНОПОК ===
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Основний обробник всіх callback кнопок"""
    query = update.callback_query
    user_id = query.from_user.id
    data = query.data

    try:
        # Підтвердження віку
        if data == "verify_age":
            bot.verify_age(user_id)
            await query.answer()
            # Виправлений виклик show_main_menu для callback query
            await show_main_menu(update, user_id)
            return

        elif data == "deny_age":
            await query.edit_message_text(get_text(user_id, 'access_denied'))
            return

        # Основне меню та навігація
        elif data == "next_video":
            await show_video(update, context)
            return

        elif data == "back_profile":
            await query.delete_message()
            # Створюємо нове повідомлення з головним меню
            user_info = bot.get_user_info(user_id)
            keyboard = [
                [KeyboardButton(get_text(user_id, 'watch_video'))],
                [KeyboardButton(get_text(user_id, 'profile'))]
            ]
            reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
            text = get_text(user_id, 'welcome', hearts=user_info['hearts'], 
                          watched=user_info['videos_watched'], limit=FREE_LIMIT)
            await context.bot.send_message(user_id, text, reply_markup=reply_markup)
            return

        # Профіль та меню
        elif data == "show_achievements":
            await show_achievements(update, user_id)
            return

        elif data == "show_leaderboard":
            await show_leaderboard(update, user_id)
            return

        elif data == "show_subscriptions":
            await show_subscriptions(update, user_id)
            return

        elif data == "show_top_up":
            await show_top_up_menu(update, user_id)
            return

        elif data == "show_referrals":
            await show_referral_menu(update, user_id)
            return

        # Лайки/дизлайки
        elif data.startswith("like_") or data.startswith("dislike_"):
            action, video_id = data.split("_", 1)
            video_id = int(video_id)
            is_like = action == "like"

            bot.record_video_reaction(user_id, video_id, is_like)

            with sqlite3.connect('adult_bot.db', timeout=30.0) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT likes, dislikes FROM videos WHERE id = ?', (video_id,))
                result = cursor.fetchone()

            if result:
                likes, dislikes = result
                new_keyboard = get_video_reaction_keyboard(user_id, video_id, likes, dislikes)
                await query.edit_message_reply_markup(reply_markup=new_keyboard)

                if is_like:
                    await query.answer(get_text(user_id, 'like_success'))
                else:
                    await query.answer(get_text(user_id, 'dislike_success'))
            return

        # Покупка підписок
        elif data in ["buy_weekly", "buy_monthly", "buy_premium"]:
            subscription_type = data.replace("buy_", "")
            await handle_subscription_purchase(update, context, subscription_type)
            return

        # Покупка через Stars
        elif data.startswith("buy_stars_"):
            package_key = data.replace("buy_stars_", "")
            await handle_stars_payment(update, context, package_key)
            return

        # Адмін панель
        elif data.startswith("admin_"):
            if user_id in ADMIN_IDS:
                from admin import handle_admin_callback
                await handle_admin_callback(update, context)
            else:
                await query.answer("❌ Access denied")
            return

        # Зміна мови
        elif data == "change_language":
            keyboard = [
                [InlineKeyboardButton("🇺🇸 English", callback_data="set_lang_en")],
                [InlineKeyboardButton("🇺🇦 Українська", callback_data="set_lang_uk")],
                [InlineKeyboardButton("🇷🇺 Русский", callback_data="set_lang_ru")],
                [InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text("🌍 Choose your language:", reply_markup=reply_markup)
            return

        elif data.startswith("set_lang_"):
            language = data.replace("set_lang_", "")
            bot.set_user_language(user_id, language)
            await query.answer("✅ Language updated!")
            await show_profile(update, user_id)
            return

        elif data == "show_profile_menu":
            await show_profile(update, user_id)
            return

        else:
            await query.answer("⚠️ Unknown action")

    except Exception as e:
        logger.error(f"Error in button_handler: {e}")
        traceback.print_exc()
        await query.answer("❌ An error occurred. Please try again.")

# === ОБРОБНИК ТЕКСТОВИХ ПОВІДОМЛЕНЬ ===
async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка звичайних текстових повідомлень"""
    user_id = update.effective_user.id
    text = update.message.text

    # Перевіряємо чи є активні адмін дії
    if user_id in ADMIN_IDS and user_id in bot.temp_admin_data:
        from admin import handle_admin_broadcast_message
        await handle_admin_broadcast_message(update, context)
        return

    if not bot.is_age_verified(user_id):
        await show_age_verification(update)
        return

    # Отримуємо правильні тексти для кнопок
    watch_video_text = get_text(user_id, 'watch_video')
    profile_text = get_text(user_id, 'profile')

    # Головне меню
    if text == watch_video_text:
        await show_video(update, context)
    elif text == profile_text:
        await show_profile(update, user_id)
    else:
        await show_main_menu(update, user_id)

async def show_profile(update: Update, user_id: int) -> None:
    """Показати профіль користувача з обробкою помилок"""
    query = update.callback_query

    user_info = bot.get_user_info(user_id)
    referrals_count = bot.get_referral_count(user_id)

    experience = user_info['experience']
    level = experience // 100 + 1
    progress = experience % 100

    if user_info['level'] != level:
        conn = sqlite3.connect('adult_bot.db')
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET level = ? WHERE user_id = ?', (level, user_id))
        conn.commit()
        conn.close()

    # Перевіряємо активну підписку
    subscription_text = ""
    language = user_info['language_code']

    with sqlite3.connect('adult_bot.db', timeout=30.0) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT type, end_date FROM subscriptions
            WHERE user_id = ? AND is_active = 1 AND end_date > datetime('now')
            ORDER BY end_date DESC LIMIT 1
        ''', (user_id,))
        sub_data = cursor.fetchone()

    if sub_data:
        sub_type, end_date = sub_data
        end_datetime = datetime.fromisoformat(end_date)
        formatted_date = end_datetime.strftime('%d.%m.%Y %H:%M')

        if language == 'uk':
            type_names = {'weekly': 'Тижнева', 'monthly': 'Місячна', 'premium': 'Преміум'}
            subscription_text = f"\n💎 Підписка: {type_names.get(sub_type, sub_type)} (до {formatted_date})"
        elif language == 'ru':
            type_names = {'weekly': 'Недельная', 'monthly': 'Месячная', 'premium': 'Премиум'}
            subscription_text = f"\n💎 Подписка: {type_names.get(sub_type, sub_type)} (до {formatted_date})"
        else:
            type_names = {'weekly': 'Weekly', 'monthly': 'Monthly', 'premium': 'Premium'}
            subscription_text = f"\n💎 Subscription: {type_names.get(sub_type, sub_type)} (until {formatted_date})"
    else:
        if language == 'uk':
            subscription_text = "\n💎 Підписка: Немає активної"
        elif language == 'ru':
            subscription_text = "\n💎 Подписка: Нет активной"
        else:
            subscription_text = "\n💎 Subscription: No active"

    text = get_text(user_id, 'profile_text',
                     level=level,
                     progress=progress,
                     hearts=user_info['hearts'],
                     watched=user_info['videos_watched'],
                     streak=user_info['streak_days'],
                     referrals=referrals_count,
                     referral_code=user_info['referral_code']) + subscription_text

    keyboard = [
        [InlineKeyboardButton(get_text(user_id, 'achievements'), callback_data="show_achievements")],
        [InlineKeyboardButton(get_text(user_id, 'leaderboard'), callback_data="show_leaderboard")],
        [InlineKeyboardButton(get_text(user_id, 'subscriptions'), callback_data="show_subscriptions")],
        [InlineKeyboardButton(get_text(user_id, 'top_up'), callback_data="show_top_up")],
        [InlineKeyboardButton(get_text(user_id, 'invite_friends'), callback_data="show_referrals")],
        [InlineKeyboardButton(get_text(user_id, 'change_language'), callback_data="change_language")],
        [InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    if query:
        try:
            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')
        except Exception as e:
            if "Message is not modified" in str(e):
                # Якщо повідомлення не змінилося, просто відповідаємо на callback
                await query.answer()
            else:
                logger.error(f"Error editing profile message: {e}")
                # Відправляємо нове повідомлення замість редагування
                await query.message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')
    else:
        await update.message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')
        async def show_achievements(update: Update, user_id: int):
    """Показати досягнення користувача"""
    query = update.callback_query
    user_info = bot.get_user_info(user_id)
    language = user_info['language_code']

    conn = sqlite3.connect('adult_bot.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT a.achievement_key, a.hearts_reward, a.requirement_type, a.requirement_value,
               ua.earned_at
        FROM achievements a
        LEFT JOIN user_achievements ua ON a.id = ua.achievement_id AND ua.user_id = ?
        ORDER BY
            CASE WHEN ua.earned_at IS NOT NULL THEN 0 ELSE 1 END,
            ua.earned_at DESC,
            a.requirement_value ASC
    ''', (user_id,))

    all_achievements = cursor.fetchall()
    conn.close()

    text = get_text(user_id, 'achievements_title')

    if not all_achievements:
        text += get_text(user_id, 'no_achievements')
    else:
        referral_count = bot.get_referral_count(user_id)

        earned_achievements = []
        available_achievements = []

        for achievement_key, reward, req_type, req_value, earned_date in all_achievements:
            if achievement_key in ACHIEVEMENT_TEXTS.get(language, ACHIEVEMENT_TEXTS['en']):
                achievement_info = ACHIEVEMENT_TEXTS[language][achievement_key]

                if earned_date:
                    earned_achievements.append({
                        'name': achievement_info['name'],
                        'desc': achievement_info['desc'],
                        'reward': reward,
                        'date': earned_date
                    })
                else:
                    current_progress = 0
                    if req_type == "videos_watched":
                        current_progress = user_info['videos_watched']
                    elif req_type == "referrals":
                        current_progress = referral_count
                    elif req_type == "streak":
                        current_progress = user_info['streak_days']

                    available_achievements.append({
                        'name': achievement_info['name'],
                        'desc': achievement_info['desc'],
                        'reward': reward,
                        'progress': current_progress,
                        'target': req_value
                    })

        if earned_achievements:
            text += get_text(user_id, 'earned_achievements')

            for achievement in earned_achievements:
                safe_name = achievement['name'].replace('*', '\\*').replace('_', '\\_')
                safe_desc = achievement['desc'].replace('*', '\\*').replace('_', '\\_')

                text += f"🎖️ *{safe_name}*\n"
                text += f"_{safe_desc}_\n"
                text += f"{get_text(user_id, 'reward')}: +{achievement['reward']} ❤\n"
                try:
                    date_obj = datetime.strptime(achievement['date'], '%Y-%m-%d %H:%M:%S')
                    formatted_date = date_obj.strftime('%d.%m.%Y')
                    text += f"{get_text(user_id, 'earned_on')}: {formatted_date}\n\n"
                except:
                    text += f"{get_text(user_id, 'earned_on')}: {achievement['date']}\n\n"

        if available_achievements:
            text += get_text(user_id, 'available_achievements')

            for achievement in available_achievements:
                safe_name = achievement['name'].replace('*', '\\*').replace('_', '\\_')
                safe_desc = achievement['desc'].replace('*', '\\*').replace('_', '\\_')

                text += f"🎯 *{safe_name}*\n"
                text += f"_{safe_desc}_\n"
                text += f"{get_text(user_id, 'reward')}: {achievement['reward']} ❤\n"
                text += f"{get_text(user_id, 'progress')}: {achievement['progress']}/{achievement['target']}\n"

                progress_percent = min(achievement['progress'] / achievement['target'], 1.0)
                filled_bars = int(progress_percent * 10)
                empty_bars = 10 - filled_bars
                progress_bar = "▰" * filled_bars + "▱" * empty_bars
                text += f"[{progress_bar}] {int(progress_percent * 100)}%\n\n"

        if not earned_achievements and not available_achievements:
            text += get_text(user_id, 'no_achievements')

    keyboard = [[InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    try:
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')
    except Exception as e:
        logger.error(f"Markdown error in achievements: {e}")
        clean_text = text.replace('*', '').replace('_', '').replace('`', '')
        await query.edit_message_text(clean_text, reply_markup=reply_markup)

async def show_leaderboard(update: Update, user_id: int):
    """Показати топ користувачів з повним перекладом"""
    query = update.callback_query
    user_info = bot.get_user_info(user_id)
    language = user_info['language_code']

    with sqlite3.connect('adult_bot.db', timeout=30.0) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT first_name, username, videos_watched, hearts, created_at
            FROM users
            WHERE age_verified = 1
            ORDER BY videos_watched DESC, hearts DESC
            LIMIT 20
        ''')
        top_users = cursor.fetchall()

    if language == 'uk':
        text = "🏆 *Топ користувачів (за весь час)*\n\n"
        no_users_text = "Немає активних користувачів."
        views_text = "Переглядів"
        hearts_text = "Сердець"
        registered_text = "Зареєстрований"
        no_username_text = "без імені"
    elif language == 'ru':
        text = "🏆 *Рейтинг пользователей (за всё время)*\n\n"
        no_users_text = "Нет активных пользователей."
        views_text = "Просмотров"
        hearts_text = "Сердечек"
        registered_text = "Зарегистрирован"
        no_username_text = "без имени"
    else:
        text = "🏆 *Top Users (All Time)*\n\n"
        no_users_text = "No active users."
        views_text = "Views"
        hearts_text = "Hearts"
        registered_text = "Registered"
        no_username_text = "no username"

    if not top_users:
        text += no_users_text
    else:
        for i, (name, username, watched, hearts, created) in enumerate(top_users):
            # Екрануємо спеціальні символи в іменах користувачів
            safe_name = name.replace('*', '\\*').replace('_', '\\_').replace('`', '\\`').replace('[', '\\[').replace(']', '\\]')

            if username:
                username_str = f"@{username}"
            else:
                username_str = no_username_text

            text += f"*{i+1}. {safe_name}* ({username_str})\n"
            text += f"🔹 {views_text}: {watched} | ❤ {hearts_text}: {hearts}\n"
            text += f"📅 {registered_text}: {created[:10]}\n\n"

    keyboard = [[InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    try:
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')
    except Exception as e:
        # Якщо Markdown не працює, відправляємо без форматування
        logger.error(f"Markdown error in leaderboard: {e}")
        clean_text = text.replace('*', '').replace('_', '').replace('`', '')
        await query.edit_message_text(clean_text, reply_markup=reply_markup)

async def show_subscriptions(update: Update, user_id: int):
    """Показати тарифи та підписки"""
    from config import WEEKLY_SUBSCRIPTION, MONTHLY_SUBSCRIPTION, PREMIUM_SUBSCRIPTION, REFERRAL_GOALS

    query = update.callback_query
    user_info = bot.get_user_info(user_id)
    language = user_info['language_code']

    # Перевіряємо активну підписку
    has_subscription = bot.has_active_subscription(user_id)

    # Отримуємо інформацію про поточну підписку
    subscription_info = ""
    if has_subscription:
        with sqlite3.connect('adult_bot.db', timeout=30.0) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT type, end_date FROM subscriptions
                WHERE user_id = ? AND is_active = 1 AND end_date > datetime('now')
                ORDER BY end_date DESC LIMIT 1
            ''', (user_id,))
            sub_data = cursor.fetchone()

        if sub_data:
            sub_type, end_date = sub_data
            end_datetime = datetime.fromisoformat(end_date)
            formatted_date = end_datetime.strftime('%d.%m.%Y %H:%M')

            if language == 'uk':
                type_names = {'weekly': 'Тижнева', 'monthly': 'Місячна', 'premium': 'Преміум'}
                subscription_info = f"✅ **Активна підписка: {type_names.get(sub_type, sub_type)}**\n⏰ Діє до: {formatted_date}\n\n"
            elif language == 'ru':
                type_names = {'weekly': 'Недельная', 'monthly': 'Месячная', 'premium': 'Премиум'}
                subscription_info = f"✅ **Активная подписка: {type_names.get(sub_type, sub_type)}**\n⏰ Действует до: {formatted_date}\n\n"
            else:
                type_names = {'weekly': 'Weekly', 'monthly': 'Monthly', 'premium': 'Premium'}
                subscription_info = f"✅ **Active subscription: {type_names.get(sub_type, sub_type)}**\n⏰ Valid until: {formatted_date}\n\n"

    if language == 'uk':
        text = f"""
💎 **Тарифи та підписки**

{subscription_info}🎯 **Що дає підписка?**
- Безлімітний перегляд відео (без ліміту {FREE_LIMIT})
- Пріоритетний доступ до нового контенту
- Ексклюзивні відео тільки для підписників

💳 **Тарифні плани:**

🥉 **Тижнева підписка**
- Ціна: {WEEKLY_SUBSCRIPTION}❤ сердечок
- Альтернатива: {REFERRAL_GOALS['weekly']} запрошених друзів
- Тривалість: 7 днів безлімітного доступу

🥈 **Місячна підписка**
- Ціна: {MONTHLY_SUBSCRIPTION}❤ сердечок
- Альтернатива: {REFERRAL_GOALS['monthly']} запрошених друзів
- Тривалість: 30 днів безлімітного доступу

🥇 **Преміум підписка**
- Ціна: {PREMIUM_SUBSCRIPTION}❤ сердечок
- Альтернатива: {REFERRAL_GOALS['premium']} запрошених друзів
- Тривалість: 90 днів безлімітного доступу

💡 **Порада:** Запросити друзів набагато дешевше ніж купувати підписку!

❤ **У вас зараз: {user_info['hearts']} сердечок**
"""
    elif language == 'ru':
        text = f"""
💎 **Тарифы и подписки**

{subscription_info}🎯 **Что даёт подписка?**
- Безлимитный просмотр видео (без лимита {FREE_LIMIT})
- Приоритетный доступ к новому контенту
- Эксклюзивные видео только для подписчиков

💳 **Тарифные планы:**

🥉 **Недельная подписка**
- Цена: {WEEKLY_SUBSCRIPTION}❤ сердечек
- Альтернатива: {REFERRAL_GOALS['weekly']} приглашенных друзей
- Длительность: 7 дней безлимитного доступа

🥈 **Месячная подписка**
- Цена: {MONTHLY_SUBSCRIPTION}❤ сердечек
- Альтернатива: {REFERRAL_GOALS['monthly']} приглашенных друзей
- Длительность: 30 дней безлимитного доступа

🥇 **Премиум подписка**
- Цена: {PREMIUM_SUBSCRIPTION}❤ сердечек
- Альтернатива: {REFERRAL_GOALS['premium']} приглашенных друзей
- Длительность: 90 дней безлимитного доступа

💡 **Совет:** Пригласить друзей намного дешевле чем покупать подписку!

❤ **У вас сейчас: {user_info['hearts']} сердечек**
"""
    else:
        text = f"""
💎 **Plans & Subscriptions**

{subscription_info}🎯 **What does subscription give?**
- Unlimited video viewing (no {FREE_LIMIT} limit)
- Priority access to new content
- Exclusive videos for subscribers only

💳 **Pricing plans:**

🥉 **Weekly Subscription**
- Price: {WEEKLY_SUBSCRIPTION}❤ hearts
- Alternative: {REFERRAL_GOALS['weekly']} invited friends
- Duration: 7 days unlimited access

🥈 **Monthly Subscription**
- Price: {MONTHLY_SUBSCRIPTION}❤ hearts
- Alternative: {REFERRAL_GOALS['monthly']} invited friends
- Duration: 30 days unlimited access

🥇 **Premium Subscription**
- Price: {PREMIUM_SUBSCRIPTION}❤ hearts
- Alternative: {REFERRAL_GOALS['premium']} invited friends
- Duration: 90 days unlimited access

💡 **Pro tip:** Inviting friends is much cheaper than buying subscription!

❤ **You currently have: {user_info['hearts']} hearts**
"""

    keyboard = []

    # Показуємо кнопки купівлі тільки якщо немає активної підписки
    if not has_subscription:
        if language == 'uk':
            keyboard.append([InlineKeyboardButton("🥉 Купити тижневу підписку", callback_data="buy_weekly")])
            keyboard.append([InlineKeyboardButton("🥈 Купити місячну підписку", callback_data="buy_monthly")])
            keyboard.append([InlineKeyboardButton("🥇 Купити преміум підписку", callback_data="buy_premium")])
        elif language == 'ru':
            keyboard.append([InlineKeyboardButton("🥉 Купить недельную подписку", callback_data="buy_weekly")])
            keyboard.append([InlineKeyboardButton("🥈 Купить месячную подписку", callback_data="buy_monthly")])
            keyboard.append([InlineKeyboardButton("🥇 Купить премиум подписку", callback_data="buy_premium")])
        else:
            keyboard.append([InlineKeyboardButton("🥉 Buy Weekly Subscription", callback_data="buy_weekly")])
            keyboard.append([InlineKeyboardButton("🥈 Buy Monthly Subscription", callback_data="buy_monthly")])
            keyboard.append([InlineKeyboardButton("🥇 Buy Premium Subscription", callback_data="buy_premium")])

    keyboard.append([InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")])
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')
    async def handle_subscription_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE, subscription_type: str):
    """Обробка покупки підписки"""
    from config import WEEKLY_SUBSCRIPTION, MONTHLY_SUBSCRIPTION, PREMIUM_SUBSCRIPTION

    query = update.callback_query
    user_id = query.from_user.id
    user_info = bot.get_user_info(user_id)
    language = user_info['language_code']

    prices = {
        'weekly': WEEKLY_SUBSCRIPTION,
        'monthly': MONTHLY_SUBSCRIPTION,
        'premium': PREMIUM_SUBSCRIPTION
    }

    durations = {
        'weekly': 7,
        'monthly': 30,
        'premium': 90
    }

    price = prices[subscription_type]
    duration = durations[subscription_type]

    if user_info['hearts'] < price:
        if language == 'uk':
            text = f"⚠ Недостатньо сердечок!\n\nВам потрібно {price} ❤, а у вас {user_info['hearts']} ❤\n\nПоповніть рахунок або запросіть друзів!"
        elif language == 'ru':
            text = f"⚠ Недостаточно сердечек!\n\nВам нужно {price} ❤, а у вас {user_info['hearts']} ❤\n\nПополните счет или пригласите друзей!"
        else:
            text = f"⚠ Not enough hearts!\n\nYou need {price} ❤, but you have {user_info['hearts']} ❤\n\nTop up your account or invite friends!"

        keyboard = [
            [InlineKeyboardButton(get_text(user_id, 'top_up'), callback_data="show_top_up")],
            [InlineKeyboardButton(get_text(user_id, 'invite_friends'), callback_data="show_referrals")],
            [InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_subscriptions")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)
        return

    try:
        # Списуємо сердечка та створюємо підписку
        with sqlite3.connect('adult_bot.db', timeout=30.0) as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET hearts = hearts - ? WHERE user_id = ?', (price, user_id))
            end_date = datetime.now() + timedelta(days=duration)
            cursor.execute('''
                INSERT INTO subscriptions (user_id, type, hearts_paid, start_date, end_date, is_active)
                VALUES (?, ?, ?, datetime('now'), ?, 1)
            ''', (user_id, subscription_type, price, end_date.isoformat()))
            conn.commit()

        if language == 'uk':
            sub_names = {'weekly': 'тижневу', 'monthly': 'місячну', 'premium': 'преміум'}
            success_text = f"""
🎉 **Підписку успішно активовано!**
✅ **Активована:** {sub_names[subscription_type]} підписка
⏰ **Діє до:** {end_date.strftime('%d.%m.%Y %H:%M')}
💰 **Списано:** {price}❤ сердечок
Тепер ви можете дивитися відео без обмежень!
"""
        elif language == 'ru':
            sub_names = {'weekly': 'недельную', 'monthly': 'месячную', 'premium': 'премиум'}
            success_text = f"""
🎉 **Подписка успешно активирована!**
✅ **Активирована:** {sub_names[subscription_type]} подписка
⏰ **Действует до:** {end_date.strftime('%d.%m.%Y %H:%M')}
💰 **Списано:** {price}❤ сердечек
Теперь вы можете смотреть видео без ограничений!
"""
        else:
            sub_names = {'weekly': 'weekly', 'monthly': 'monthly', 'premium': 'premium'}
            success_text = f"""
🎉 **Subscription successfully activated!**
✅ **Activated:** {sub_names[subscription_type]} subscription
⏰ **Valid until:** {end_date.strftime('%d.%m.%Y %H:%M')}
💰 **Charged:** {price}❤ hearts
Now you can watch videos without limits!
"""

        keyboard = [[InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(success_text, reply_markup=reply_markup, parse_mode='Markdown')

    except Exception as e:
        logger.error(f"Error processing subscription purchase: {e}")
        await query.answer("⚠ Помилка обробки покупки. Спробуйте пізніше.")

# === ПОПОВНЕННЯ РАХУНКУ ЧЕРЕЗ ЗІРКИ ===
async def show_top_up_menu(update: Update, user_id: int):
    """Показати меню поповнення рахунку"""
    query = update.callback_query
    user_info = bot.get_user_info(user_id)
    language = user_info['language_code']

    if language == 'uk':
        text = f"""
💰 **Поповнити рахунок**
❤ **Поточний баланс:** {user_info['hearts']} сердечок

💳 **Доступні пакети сердечок:**
🥉 **Малий пакет**
- 50 ❤ сердечок
- Ціна: 100 ⭐ зірок Telegram

🥈 **Середній пакет**
- 150 ❤ сердечок
- Ціна: 250 ⭐ зірок Telegram

🥇 **Великий пакет**
- 300 ❤ сердечок
- Ціна: 450 ⭐ зірок Telegram

👑 **Мега пакет**
- 500 ❤ сердечок
- Ціна: 700 ⭐ зірок Telegram

Оберіть пакет для покупки:
"""
    elif language == 'ru':
        text = f"""
💰 **Пополнить счет**
❤ **Текущий баланс:** {user_info['hearts']} сердечек

💳 **Доступные пакеты сердечек:**
🥉 **Малый пакет**
- 50 ❤ сердечек
- Цена: 100 ⭐ звезд Telegram

🥈 **Средний пакет**
- 150 ❤ сердечек
- Цена: 250 ⭐ звезд Telegram

🥇 **Большой пакет**
- 300 ❤ сердечек
- Цена: 450 ⭐ звезд Telegram

👑 **Мега пакет**
- 500 ❤ сердечек
- Цена: 700 ⭐ звезд Telegram

Выберите пакет для покупки:
"""
    else:
        text = f"""
💰 **Top Up Account**
❤ **Current balance:** {user_info['hearts']} hearts

💳 **Available heart packages:**
🥉 **Small package**
- 50 ❤ hearts
- Price: 100 ⭐ Telegram stars

🥈 **Medium package**
- 150 ❤ hearts
- Price: 250 ⭐ Telegram stars

🥇 **Large package**
- 300 ❤ hearts
- Price: 450 ⭐ Telegram stars

👑 **Mega package**
- 500 ❤ hearts
- Price: 700 ⭐ Telegram stars

Choose package to buy:
"""

    keyboard = []
    for package_key, package_info in HEARTS_PACKAGES.items():
        hearts = package_info['hearts']
        stars = package_info['stars']
        name = package_info[f'name_{language}']
        button_text = f"{name} - {hearts}❤ ({stars}⭐)"
        keyboard.append([InlineKeyboardButton(button_text, callback_data=f"buy_stars_{package_key}")])

    keyboard.append([InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")])
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def handle_stars_payment(update: Update, context: ContextTypes.DEFAULT_TYPE, package_key: str):
    """Обробка оплати через Telegram Stars"""
    query = update.callback_query
    user_id = query.from_user.id

    if package_key not in HEARTS_PACKAGES:
        await query.answer("⚠ Unknown package")
        return

    package_info = HEARTS_PACKAGES[package_key]
    hearts = package_info['hearts']
    stars = package_info['stars']
    name = package_info['name_en']  # Завжди англійська для invoice

    try:
        await context.bot.send_invoice(
            chat_id=user_id,
            title=f"{name} - {hearts} Hearts",
            description=f"Purchase {hearts} hearts for your account",
            payload=f"hearts_{package_key}_{user_id}",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=f"{hearts} Hearts", amount=stars)],
            need_name=False,
            need_phone_number=False,
            is_flexible=False
        )
        await query.answer()

    except Exception as e:
        logger.error(f"Error handling stars payment: {e}")
        await query.answer("⚠ Error creating invoice. Please try again.")

async def handle_successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка pre-checkout запитів"""
    query = update.pre_checkout_query

    if query.invoice_payload.startswith("hearts_"):
        await query.answer(ok=True)
    else:
        await query.answer(ok=False, error_message="Something went wrong during checkout. Please try again.")

async def handle_successful_payment_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка успішних платежів"""
    user_id = update.effective_user.id
    payload = update.effective_message.successful_payment.invoice_payload

    if payload.startswith("hearts_"):
        try:
            parts = payload.split('_')
            package_key = parts[1]
            hearts_to_add = HEARTS_PACKAGES[package_key]['hearts']

            bot.add_hearts(user_id, hearts_to_add)

            user_info = bot.get_user_info(user_id)
            language = user_info['language_code']

            if language == 'uk':
                text = f"✅ **Оплата успішна!**\n\nВам нараховано **{hearts_to_add}** ❤ сердечок.\nПоточний баланс: **{user_info['hearts']}** ❤"
            elif language == 'ru':
                text = f"✅ **Оплата успешна!**\n\nВам начислено **{hearts_to_add}** ❤ сердечек.\nТекущий баланс: **{user_info['hearts']}** ❤"
            else:
                text = f"✅ **Payment successful!**\n\nYou have been credited with **{hearts_to_add}** ❤ hearts.\nCurrent balance: **{user_info['hearts']}** ❤"

            await update.effective_message.reply_text(text, parse_mode='Markdown')

        except Exception as e:
            logger.error(f"Error processing successful payment: {e}")
            await update.effective_message.reply_text("⚠ Помилка при обробці платежу. Зверніться до підтримки.")

# === РЕФЕРАЛЬНА ПРОГРАМА ===
async def show_referral_menu(update: Update, user_id: int):
    """Показати меню реферальної програми"""
    from config import REFERRAL_GOALS

    query = update.callback_query
    user_info = bot.get_user_info(user_id)
    language = user_info['language_code']
    referral_code = user_info['referral_code']
    referral_count = bot.get_referral_count(user_id)
    referral_link = f"https://t.me/{BOT_USERNAME}?start={referral_code}"

    if language == 'uk':
        text = f"""
👥 **Запросіть друзів та отримайте винагороди!**
Запрошуючи друзів, ви отримуєте сердечка ❤ та бонусну підписку!

🔗 **Ваше реферальне посилання:**
`{referral_link}`

**Ви запросили:** {referral_count} друзів.

**Ваші винагороди:**
- {REFERRAL_GOALS['weekly']} запрошень: 🎁 **Тижнева підписка**
- {REFERRAL_GOALS['monthly']} запрошень: 🎁 **Місячна підписка**
- {REFERRAL_GOALS['premium']} запрошень: 🎁 **Преміум підписка**

**💡Як це працює?**
1.  Ви надсилаєте посилання другу.
2.  Друг заходить в бота по вашому посиланню.
3.  Після підтвердження віку, друг зараховується у ваші запрошення.

Кожен новий користувач, який підтвердив вік по вашому посиланню, буде зарахований до ваших рефералів.
"""
    elif language == 'ru':
        text = f"""
👥 **Приглашайте друзей и получайте вознаграждения!**
Приглашая друзей, вы получаете сердечки ❤ и бонусную подписку!

🔗 **Ваша реферальная ссылка:**
`{referral_link}`

**Вы пригласили:** {referral_count} друзей.

**Ваши вознаграждения:**
- {REFERRAL_GOALS['weekly']} приглашений: 🎁 **Недельная подписка**
- {REFERRAL_GOALS['monthly']} приглашений: 🎁 **Месячная подписка**
- {REFERRAL_GOALS['premium']} приглашений: 🎁 **Премиум подписка**

**💡Как это работает?**
1.  Вы отправляете ссылку другу.
2.  Друг заходит в бота по вашей ссылке.
3.  После подтверждения возраста, друг засчитывается в ваши приглашения.

Каждый новый пользователь, подтвердивший возраст по вашей ссылке, будет засчитан в ваши рефералы.
"""
    else:
        text = f"""
👥 **Invite friends and get rewards!**
By inviting friends, you get hearts ❤ and a bonus subscription!

🔗 **Your referral link:**
`{referral_link}`

**You have invited:** {referral_count} friends.

**Your rewards:**
- {REFERRAL_GOALS['weekly']} invitations: 🎁 **Weekly subscription**
- {REFERRAL_GOALS['monthly']} invitations: 🎁 **Monthly subscription**
- {REFERRAL_GOALS['premium']} invitations: 🎁 **Premium subscription**

**💡How does it work?**
1.  You send the link to a friend.
2.  The friend enters the bot using your link.
3.  After age verification, the friend is counted as your referral.

Every new user who verifies their age through your link will be counted as your referral.
"""

    keyboard = [[InlineKeyboardButton(get_text(user_id, 'back'), callback_data="show_profile_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')

# === АДМІНІСТРАТИВНІ ОБРОБНИКИ ===
async def handle_admin_video_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка завантаження відео адміністратором"""
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        return

    from admin import handle_video_upload
    await handle_video_upload(update, context)

async def handle_admin_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробка команди /done для завершення адмін дій"""
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        return

    from admin import handle_admin_done_command
    await handle_admin_done_command(update, context)

# Експортуємо необхідні функції для main.py
__all__ = [
    'start',
    'button_handler',
    'message_handler',
    'handle_admin_done',
    'handle_admin_video_upload',
    'handle_successful_payment',
    'handle_successful_payment_message'
]