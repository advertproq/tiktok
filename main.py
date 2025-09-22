import logging
import sys

# Configure logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

try:
    from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, PreCheckoutQueryHandler, filters
    from config import BOT_TOKEN, ADMIN_IDS
    from handlers import (
        start, 
        button_handler, 
        message_handler, 
        handle_admin_done, 
        handle_admin_video_upload,
        handle_successful_payment,
        handle_successful_payment_message
    )
    print("✅ Всі модулі успішно імпортовані")
except ImportError as e:
    print(f"❌ Помилка імпорту: {e}")
    sys.exit(1)
except Exception as e:
    print(f"❌ Неочікувана помилка: {e}")
    sys.exit(1)

# Admin panel handler
async def admin_panel(update, context):
    """Обробка команди /admin"""
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ Access denied.")
        return
    
    try:
        from admin import show_admin_panel
        await show_admin_panel(update, context)
    except Exception as e:
        logger.error(f"Admin panel error: {e}")
        await update.message.reply_text("🔧 Admin Panel\n\nAdmin features temporarily unavailable. Try again later.")

def main():
    """Запуск бота"""
    try:
        print("🔧 Створення застосунку...")
        application = Application.builder().token(BOT_TOKEN).build()
        
        print("📝 Додавання обробників...")
        
        # Команди
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("admin", admin_panel))
        application.add_handler(CommandHandler("done", handle_admin_done))
        
        # Платежі - правильний порядок важливий
        application.add_handler(PreCheckoutQueryHandler(handle_successful_payment))
        application.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, handle_successful_payment_message))
        
        # Кнопки (callback queries)
        application.add_handler(CallbackQueryHandler(button_handler))
        
        # Адмін завантаження відео (має бути перед загальним text handler)
        for admin_id in ADMIN_IDS:
            application.add_handler(MessageHandler(filters.VIDEO & filters.User(user_id=admin_id), handle_admin_video_upload))
        
        # Текстові повідомлення (останні, щоб не перехоплювали інші)
        application.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), message_handler))
        
        print("🤖 Бот запускається...")
        print(f"🔑 Token: {BOT_TOKEN[:10]}...")
        print(f"👨‍💼 Адміністратори: {ADMIN_IDS}")
        
        application.run_polling(drop_pending_updates=True)
        
    except Exception as e:
        print(f"❌ Помилка запуску бота: {e}")
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n⏹️ Бот зупинено користувачем")
    except Exception as e:
        print(f"❌ Критична помилка: {e}")
        import traceback
        traceback.print_exc()