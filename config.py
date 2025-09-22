# ВАЖЛИВО: Замініть на ваш токен від BotFather
BOT_TOKEN = "8304493947:AAGc1ZA2qxNlqLR3TYOsFAtC-9sj9PtiOgo"
BOT_USERNAME = "tikqqaab_bot"

# ID адміністраторів
ADMIN_IDS = [7504261156]

# Налаштування контенту
FREE_LIMIT = 30

# ЦІНОВА ПОЛІТИКА (в сердечках ❤)
WEEKLY_SUBSCRIPTION = 15    # ~$5
MONTHLY_SUBSCRIPTION = 45   # ~$15  
PREMIUM_SUBSCRIPTION = 90   # ~$30 (3 місяці)

# РЕФЕРАЛЬНА СИСТЕМА
REFERRAL_REWARDS = {
    'basic': 5,      # 1-5 друзів: 5❤ за кожного
    'active': 7,     # 6-15 друзів: 7❤ за кожного
    'vip': 10        # 16+ друзів: 10❤ за кожного
}

# БОНУСИ ЗА ДОСЯГНЕННЯ
REFERRAL_BONUSES = {
    3: 0,    # 3 друзі = доступ до тижневої підписки
    5: 10,   # 5 друзів + 10❤ бонус = 35❤ разом
    10: 20,  # 10 друзів + 20❤ бонус = 70❤ разом
    25: 50   # 25 друзів + 50❤ бонус = 200❤ разом
}

# РЕФЕРАЛЬНІ ЦІЛІ
REFERRAL_GOALS = {
    'weekly': 3,     # 3 друзі замість $5
    'monthly': 10,   # 10 друзів замість $15
    'premium': 25    # 25 друзів замість $30
}


# ПОПОВНЕННЯ РАХУНКУ
CRYPTOPAY_TOKEN = "452330:AAxCXRojDQoaJv6rsZCi8nmN1IhnWWjXijT"

# Пакети сердечок для покупки
HEARTS_PACKAGES = {
    'small': {'hearts': 50, 'stars': 100, 'crypto_usd': 5, 'name_uk': '50 сердечок', 'name_ru': '50 сердечек', 'name_en': '50 hearts'},
    'medium': {'hearts': 150, 'stars': 250, 'crypto_usd': 12, 'name_uk': '150 сердечок', 'name_ru': '150 сердечек', 'name_en': '150 hearts'},
    'large': {'hearts': 300, 'stars': 450, 'crypto_usd': 20, 'name_uk': '300 сердечок', 'name_ru': '300 сердечек', 'name_en': '300 hearts'},
    'mega': {'hearts': 500, 'stars': 700, 'crypto_usd': 30, 'name_uk': '500 сердечок', 'name_ru': '500 сердечек', 'name_en': '500 hearts'}
}