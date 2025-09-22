import sqlite3
import random
import threading
from typing import Dict, List, Optional
from datetime import datetime

# Глобальний lock для синхронізації доступу до бази даних
db_lock = threading.RLock()

class AdultContentBot:
    def __init__(self):
        self.init_database()
        self.temp_admin_data = {}

    def _get_connection(self, timeout=30.0):
        """Отримати з'єднання з базою даних з блокуванням"""
        return sqlite3.connect('adult_bot.db', timeout=timeout, check_same_thread=False)

    def init_database(self):
        """Ініціалізація бази даних"""
        with db_lock:
            with self._get_connection() as conn:
                conn.execute('PRAGMA journal_mode=WAL;')  # Дозволяє одночасний доступ
                conn.execute('PRAGMA synchronous=NORMAL;')  # Оптимізація швидкості
                conn.execute('PRAGMA cache_size=10000;')   # Збільшуємо кеш
                conn.execute('PRAGMA temp_store=MEMORY;')  # Тимчасові дані в пам'яті
                cursor = conn.cursor()

                # Користувачі
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS users (
                        user_id INTEGER PRIMARY KEY,
                        username TEXT,
                        first_name TEXT,
                        language_code TEXT DEFAULT 'en',
                        age_verified INTEGER DEFAULT 0,
                        hearts INTEGER DEFAULT 0,
                        videos_watched INTEGER DEFAULT 0,
                        last_activity TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        streak_days INTEGER DEFAULT 0,
                        last_streak_date DATE,
                        level INTEGER DEFAULT 1,
                        experience INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        referrer_id INTEGER,
                        referral_code TEXT UNIQUE
                    )
                ''')

                # Відео контент
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS videos (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        file_id TEXT NOT NULL,
                        description TEXT,
                        likes INTEGER DEFAULT 0,
                        dislikes INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        is_active INTEGER DEFAULT 1
                    )
                ''')

                # Перегляди користувачів
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS user_video_interactions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        video_id INTEGER,
                        action TEXT, -- 'view', 'like', 'dislike'
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (user_id) REFERENCES users (user_id),
                        FOREIGN KEY (video_id) REFERENCES videos (id)
                    )
                ''')

                # Реферальні запрошення
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS referrals (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        referrer_id INTEGER,
                        referred_id INTEGER,
                        hearts_earned INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (referrer_id) REFERENCES users (user_id),
                        FOREIGN KEY (referred_id) REFERENCES users (user_id),
                        UNIQUE(referrer_id, referred_id)
                    )
                ''')

                # Досягнення
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS achievements (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        achievement_key TEXT UNIQUE NOT NULL,
                        name TEXT NOT NULL,
                        description TEXT,
                        hearts_reward INTEGER DEFAULT 0,
                        requirement_type TEXT, -- 'videos_watched', 'referrals', 'streak'
                        requirement_value INTEGER
                    )
                ''')

                # Досягнення користувачів
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS user_achievements (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        achievement_id INTEGER,
                        earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (user_id) REFERENCES users (user_id),
                        FOREIGN KEY (achievement_id) REFERENCES achievements (id),
                        UNIQUE(user_id, achievement_id)
                    )
                ''')

                # Щоденні завдання
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS daily_tasks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        task_type TEXT, -- 'watch_videos', 'invite_friend', 'give_likes'
                        target_count INTEGER,
                        current_count INTEGER DEFAULT 0,
                        hearts_reward INTEGER,
                        date DATE,
                        completed INTEGER DEFAULT 0,
                        FOREIGN KEY (user_id) REFERENCES users (user_id)
                    )
                ''')

                # Підписки
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS subscriptions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        type TEXT, -- 'weekly', 'monthly'
                        hearts_paid INTEGER,
                        start_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        end_date TIMESTAMP,
                        is_active INTEGER DEFAULT 1,
                        FOREIGN KEY (user_id) REFERENCES users (user_id)
                    )
                ''')

                # Топ користувачів
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS leaderboard (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        period TEXT, -- 'daily', 'weekly'
                        videos_watched INTEGER DEFAULT 0,
                        likes_given INTEGER DEFAULT 0,
                        date DATE,
                        FOREIGN KEY (user_id) REFERENCES users (user_id)
                    )
                ''')

                # Вставляємо базові досягнення
                self._insert_default_achievements(cursor)
                
                # Очищуємо дублікати після вставки
                cursor.execute('''
                    DELETE FROM achievements WHERE id NOT IN (
                        SELECT MIN(id) FROM achievements 
                        GROUP BY achievement_key, requirement_type, requirement_value
                    )
                ''')

    def _insert_default_achievements(self, cursor):
        """Додаємо базові досягнення"""
        achievements = [
            ("first_step", "Перший крок", "Переглянути перше відео", 2, "videos_watched", 1),
            ("movie_fan", "Кіноман", "Переглянути 50 відео", 10, "videos_watched", 50),
            ("expert", "Експерт", "Переглянути 100 відео", 25, "videos_watched", 100),
            ("referrer", "Рефер", "Запросити 3 друзів", 15, "referrals", 3),
            ("ambassador", "Амбасадор", "Запросити 10 друзів", 50, "referrals", 10),
            ("streaker", "Стрікер", "7 днів поспіль", 10, "streak", 7),
            ("marathoner", "Марафонець", "30 днів поспіль", 50, "streak", 30)
        ]
        
        for key, name, desc, reward, req_type, req_value in achievements:
            cursor.execute('''
                INSERT OR IGNORE INTO achievements (achievement_key, name, description, hearts_reward, requirement_type, requirement_value)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (key, name, desc, reward, req_type, req_value))

    def add_hearts(self, user_id: int, hearts: int):
        """Додати сердечка користувачу"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('UPDATE users SET hearts = hearts + ? WHERE user_id = ?', (hearts, user_id))
                    conn.commit()
                    print(f"Added {hearts} hearts to user {user_id}")
            except Exception as e:
                print(f"Error adding hearts: {e}")

    def check_and_award_achievements(self, user_id: int):
        """Перевірити та нарахувати досягнення користувачу"""
        print(f"Checking achievements for user {user_id}")
        
        newly_earned = []
        
        try:
            # Отримуємо інформацію про користувача
            user_info = self.get_user_info(user_id)
            if not user_info:
                print(f"User {user_id} not found")
                return []
            
            # Отримуємо мову користувача для правильних назв досягнень
            language = user_info['language_code']
            print(f"User language: {language}")
                
            referral_count = self.get_referral_count(user_id)
            print(f"User stats - videos: {user_info['videos_watched']}, referrals: {referral_count}, streak: {user_info['streak_days']}")
            
            # Коротка транзакція для отримання доступних досягнень
            with db_lock:
                with self._get_connection(timeout=10.0) as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        SELECT a.id, a.achievement_key, a.name, a.hearts_reward, a.requirement_type, a.requirement_value
                        FROM achievements a
                        WHERE a.id NOT IN (
                            SELECT achievement_id FROM user_achievements WHERE user_id = ?
                        )
                    ''', (user_id,))
                    available_achievements = cursor.fetchall()
            
            print(f"Available achievements for user {user_id}: {len(available_achievements)}")
            
            # Імпортуємо тексти досягнень
            from texts import ACHIEVEMENT_TEXTS
            
            # Перевіряємо кожне досягнення окремо
            for achievement_id, achievement_key, name, reward, req_type, req_value in available_achievements:
                earned = False
                
                if req_type == "videos_watched" and user_info['videos_watched'] >= req_value:
                    earned = True
                    print(f"Achievement {achievement_key} earned by videos: {user_info['videos_watched']}>={req_value}")
                elif req_type == "referrals" and referral_count >= req_value:
                    earned = True
                    print(f"Achievement {achievement_key} earned by referrals: {referral_count}>={req_value}")
                elif req_type == "streak" and user_info['streak_days'] >= req_value:
                    earned = True
                    print(f"Achievement {achievement_key} earned by streak: {user_info['streak_days']}>={req_value}")
                
                if earned:
                    try:
                        print(f"Awarding achievement {achievement_key} to user {user_id}")
                        
                        # Окрема швидка транзакція для кожного досягнення
                        with db_lock:
                            with self._get_connection(timeout=5.0) as conn:
                                cursor = conn.cursor()
                                
                                # Додаємо досягнення користувачу
                                cursor.execute('''
                                    INSERT OR IGNORE INTO user_achievements (user_id, achievement_id)
                                    VALUES (?, ?)
                                ''', (user_id, achievement_id))
                                
                                # Додаємо нагороду
                                cursor.execute('''
                                    UPDATE users SET hearts = hearts + ? WHERE user_id = ?
                                ''', (reward, user_id))
                                
                                conn.commit()
                                print(f"Achievement {achievement_key} awarded successfully")
                        
                        # Отримуємо правильну назву досягнення для мови користувача
                        achievement_texts = ACHIEVEMENT_TEXTS.get(language, ACHIEVEMENT_TEXTS['en'])
                        achievement_info = achievement_texts.get(achievement_key)
                        
                        if achievement_info:
                            achievement_name = achievement_info['name']
                        else:
                            # Якщо переклад не знайдено, використовуємо англійську назву
                            achievement_name = ACHIEVEMENT_TEXTS['en'][achievement_key]['name']
                        
                        newly_earned.append((achievement_name, reward))
                        
                    except Exception as e:
                        print(f"Error awarding achievement {achievement_key}: {e}")
                        # Продовжуємо з наступним досягненням
            
            print(f"User {user_id} earned {len(newly_earned)} new achievements")
            return newly_earned
            
        except Exception as e:
            print(f"Error in check_and_award_achievements: {e}")
            import traceback
            traceback.print_exc()
            return []

    # === КОРИСТУВАЧІ ===
    def add_user(self, user_id: int, username: str = None, first_name: str = None, 
                 language_code: str = 'en', referrer_id: int = None):
        """Додати користувача"""
        subscription_granted = None
        with db_lock:
            try:
                # Завжди встановлюємо англійську мову за замовчуванням
                if not language_code or language_code not in ['en', 'uk', 'ru']:
                    language_code = 'en'
                
                # Генеруємо унікальний реферальний код
                referral_code = f"ref_{user_id}_{random.randint(1000, 9999)}"
                
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    
                    # Перевіряємо чи користувач уже існує
                    cursor.execute('SELECT user_id FROM users WHERE user_id = ?', (user_id,))
                    if cursor.fetchone():
                        print(f"User {user_id} already exists")
                        return subscription_granted
                    
                    cursor.execute('''
                        INSERT INTO users 
                        (user_id, username, first_name, language_code, referrer_id, referral_code)
                        VALUES (?, ?, ?, ?, ?, ?)
                    ''', (user_id, username, first_name, language_code, referrer_id, referral_code))
                    
                    conn.commit()
                    print(f"Added user {user_id} with referrer {referrer_id}")
                    
                # Якщо це реферал, обробляємо нагороди окремо
                if referrer_id:
                    print(f"Processing referral reward for referrer {referrer_id}")
                    subscription_granted = self.process_referral_reward(referrer_id, user_id)
                    
            except Exception as e:
                print(f"Error adding user: {e}")
                import traceback
                traceback.print_exc()
                
        return subscription_granted

    def process_referral_reward(self, referrer_id: int, new_user_id: int):
        """Обробка винагород за нового реферала за новою системою"""
        from config import REFERRAL_REWARDS, REFERRAL_BONUSES, REFERRAL_GOALS
        
        subscription_granted = None
        
        with db_lock:
            try:
                with self._get_connection(timeout=10.0) as conn:
                    cursor = conn.cursor()
                    
                    # Спочатку перевіряємо чи вже існує цей реферал
                    cursor.execute('''
                        SELECT id FROM referrals WHERE referrer_id = ? AND referred_id = ?
                    ''', (referrer_id, new_user_id))
                    
                    if cursor.fetchone():
                        print(f"Referral already exists: {referrer_id} -> {new_user_id}")
                        return subscription_granted
                    
                    # Підраховуємо кількість рефералів
                    cursor.execute('SELECT COUNT(*) FROM referrals WHERE referrer_id = ?', (referrer_id,))
                    current_referrals = cursor.fetchone()[0]
                    new_referral_count = current_referrals + 1
                    
                    print(f"Referrer {referrer_id} will have {new_referral_count} referrals")
                    
                    # Визначаємо розмір винагороди залежно від кількості рефералів
                    if new_referral_count <= 5:
                        reward = REFERRAL_REWARDS['basic']  # 5❤
                    elif new_referral_count <= 15:
                        reward = REFERRAL_REWARDS['active']  # 7❤
                    else:
                        reward = REFERRAL_REWARDS['vip']  # 10❤
                    
                    # Додаємо запис про реферала
                    cursor.execute('''
                        INSERT INTO referrals (referrer_id, referred_id, hearts_earned)
                        VALUES (?, ?, ?)
                    ''', (referrer_id, new_user_id, reward))
                    
                    # Додаємо основну винагороду
                    cursor.execute('''
                        UPDATE users SET hearts = hearts + ? WHERE user_id = ?
                    ''', (reward, referrer_id))
                    
                    # Перевіряємо чи є бонус за досягнення певної кількості рефералів
                    bonus = REFERRAL_BONUSES.get(new_referral_count, 0)
                    if bonus > 0:
                        cursor.execute('''
                            UPDATE users SET hearts = hearts + ? WHERE user_id = ?
                        ''', (bonus, referrer_id))
                        print(f"User {referrer_id} got {reward}❤ + {bonus}❤ bonus for {new_referral_count} referrals")
                    else:
                        print(f"User {referrer_id} got {reward}❤ for referral #{new_referral_count}")
                    
                    # Перевіряємо чи заслужив підписку
                    if new_referral_count >= REFERRAL_GOALS['premium']:  # 25 друзів
                        subscription_granted = 'premium'
                    elif new_referral_count >= REFERRAL_GOALS['monthly']:  # 10 друзів
                        subscription_granted = 'monthly'
                    elif new_referral_count >= REFERRAL_GOALS['weekly']:  # 3 друзі
                        subscription_granted = 'weekly'
                    
                    # Якщо заслужив підписку, створюємо її
                    if subscription_granted:
                        from datetime import timedelta
                        
                        durations = {'weekly': 7, 'monthly': 30, 'premium': 90}
                        duration = durations[subscription_granted]
                        end_date = datetime.now() + timedelta(days=duration)
                        
                        # Перевіряємо чи вже є активна підписка такого типу
                        cursor.execute('''
                            SELECT id FROM subscriptions 
                            WHERE user_id = ? AND type = ? AND is_active = 1 AND end_date > datetime('now')
                        ''', (referrer_id, subscription_granted))
                        
                        if not cursor.fetchone():
                            cursor.execute('''
                                INSERT INTO subscriptions (user_id, type, hearts_paid, start_date, end_date, is_active)
                                VALUES (?, ?, 0, datetime('now'), ?, 1)
                            ''', (referrer_id, subscription_granted, end_date.isoformat()))
                            print(f"Granted {subscription_granted} subscription to user {referrer_id}")
                    
                    conn.commit()
                    print(f"Referral reward processed successfully")
                    
            except Exception as e:
                print(f"Error processing referral reward: {e}")
                import traceback
                traceback.print_exc()
                
        return subscription_granted

    def verify_age(self, user_id: int):
        """Підтвердити вік користувача"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('UPDATE users SET age_verified = 1 WHERE user_id = ?', (user_id,))
                    conn.commit()
            except Exception as e:
                print(f"Error verifying age: {e}")

    def is_age_verified(self, user_id: int) -> bool:
        """Перевірити чи підтверджений вік"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT age_verified FROM users WHERE user_id = ?', (user_id,))
                    result = cursor.fetchone()
                    return result and result[0] == 1
            except Exception as e:
                print(f"Error checking age verification: {e}")
                return False

    def set_user_language(self, user_id: int, language_code: str):
        """Встановити мову користувача"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('UPDATE users SET language_code = ? WHERE user_id = ?', (language_code, user_id))
                    conn.commit()
            except Exception as e:
                print(f"Error setting user language: {e}")

    def get_user_info(self, user_id: int) -> Optional[Dict]:
        """Отримати інформацію про користувача"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        SELECT user_id, username, first_name, language_code, hearts, videos_watched,
                               streak_days, level, experience, referral_code
                        FROM users WHERE user_id = ?
                    ''', (user_id,))
                    result = cursor.fetchone()
                    
                    if result:
                        return {
                            'user_id': result[0], 'username': result[1], 'first_name': result[2],
                            'language_code': result[3], 'hearts': result[4], 'videos_watched': result[5],
                            'streak_days': result[6], 'level': result[7], 'experience': result[8],
                            'referral_code': result[9]
                        }
            except Exception as e:
                print(f"Error getting user info: {e}")
            return None

    def can_watch_free_video(self, user_id: int) -> bool:
        """Перевірити чи може користувач дивитися безкоштовно"""
        from config import FREE_LIMIT
        user_info = self.get_user_info(user_id)
        if not user_info:
            return False
        
        # Перевіряємо активну підписку
        if self.has_active_subscription(user_id):
            return True
            
        return user_info['videos_watched'] < FREE_LIMIT

    def has_active_subscription(self, user_id: int) -> bool:
        """Перевірити чи є активна підписка"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        SELECT COUNT(*) FROM subscriptions 
                        WHERE user_id = ? AND is_active = 1 AND end_date > datetime('now')
                    ''', (user_id,))
                    result = cursor.fetchone()
                    return result[0] > 0
            except Exception as e:
                print(f"Error checking active subscription: {e}")
                return False

    # === ВІДЕО ===
    def add_video(self, file_id: str, description: str = ""):
        """Додати відео"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        INSERT INTO videos (file_id, description) VALUES (?, ?)
                    ''', (file_id, description))
                    return cursor.lastrowid
            except Exception as e:
                print(f"Error adding video: {e}")
                return None

    def add_videos_bulk(self, videos_data: List[Dict]):
        """Масове додавання відео"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    
                    video_ids = []
                    for video in videos_data:
                        cursor.execute('''
                            INSERT INTO videos (file_id, description) VALUES (?, ?)
                        ''', (video['file_id'], video.get('description', '')))
                        video_ids.append(cursor.lastrowid)
                    
                    return video_ids
            except Exception as e:
                print(f"Error bulk adding videos: {e}")
                return []

    def get_random_unwatched_video(self, user_id: int) -> Optional[Dict]:
        """Отримати випадкове не переглянуте відео"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    
                    # Отримуємо відео які користувач ще не дивився
                    cursor.execute('''
                        SELECT v.id, v.file_id, v.description, v.likes, v.dislikes
                        FROM videos v
                        WHERE v.is_active = 1 
                        AND v.id NOT IN (
                            SELECT video_id FROM user_video_interactions 
                            WHERE user_id = ? AND action = 'view'
                        )
                        ORDER BY RANDOM()
                        LIMIT 1
                    ''', (user_id,))
                    
                    result = cursor.fetchone()
                    
                    if result:
                        return {
                            'id': result[0], 'file_id': result[1], 'description': result[2],
                            'likes': result[3], 'dislikes': result[4]
                        }
            except Exception as e:
                print(f"Error getting random unwatched video: {e}")
            return None

    def get_popular_video(self, user_id: int) -> Optional[Dict]:
        """Отримати популярне відео за покращеним алгоритмом"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    
                    # Покращений алгоритм рейтингу: 
                    # 1. Спочатку сортуємо за кількістю лайків (більше лайків = популярніше)
                    # 2. Потім за рейтингом (% лайків від загальних реакцій)
                    # 3. Мінімум 3 реакції для участі в рейтингу популярності
                    cursor.execute('''
                        SELECT v.id, v.file_id, v.description, v.likes, v.dislikes,
                               (v.likes * 1.0 / NULLIF(v.likes + v.dislikes, 0)) as rating,
                               (v.likes + v.dislikes) as total_reactions
                        FROM videos v
                        WHERE v.is_active = 1 
                        AND v.id NOT IN (
                            SELECT video_id FROM user_video_interactions 
                            WHERE user_id = ? AND action = 'view'
                        )
                        AND (v.likes + v.dislikes) >= 3
                        ORDER BY v.likes DESC, rating DESC, RANDOM()
                        LIMIT 1
                    ''', (user_id,))
                    
                    result = cursor.fetchone()
                    
                    if result:
                        return {
                            'id': result[0], 'file_id': result[1], 'description': result[2],
                            'likes': result[3], 'dislikes': result[4]
                        }
                        
            except Exception as e:
                print(f"Error getting popular video: {e}")
                
            # Якщо немає відео з достатньою кількістю реакцій, повертаємо випадкове
            return self.get_random_unwatched_video(user_id)

    def get_next_video(self, user_id: int) -> Optional[Dict]:
        """Отримати наступне відео (85% популярне, 15% випадкове для різноманітності)"""
        if random.random() < 0.85:  # Збільшено ймовірність популярного відео до 85%
            video = self.get_popular_video(user_id)
            if video:
                return video
        
        return self.get_random_unwatched_video(user_id)

    def record_video_view(self, user_id: int, video_id: int):
        """Записати перегляд відео"""
        print(f"Starting record_video_view for user {user_id}, video {video_id}")
        
        newly_earned = []
        
        with db_lock:
            try:
                with self._get_connection(timeout=30.0) as conn:
                    cursor = conn.cursor()
                    
                    print(f"Recording view interaction...")
                    # Записуємо перегляд
                    cursor.execute('''
                        INSERT INTO user_video_interactions (user_id, video_id, action)
                        VALUES (?, ?, 'view')
                    ''', (user_id, video_id))
                    
                    print(f"Updating user stats...")
                    # Оновлюємо лічильник переглядів користувача
                    cursor.execute('''
                        UPDATE users SET videos_watched = videos_watched + 1,
                                       experience = experience + 1,
                                       last_activity = CURRENT_TIMESTAMP
                        WHERE user_id = ?
                    ''', (user_id,))
                    
                    # Комітимо основні зміни перед перевіркою досягнень
                    conn.commit()
                    print(f"Main updates committed")
                    
                # ОКРЕМА ТРАНЗАКЦІЯ для досягнень щоб уникнути блокування
                print(f"Checking achievements...")
                try:
                    newly_earned = self.check_and_award_achievements(user_id)
                except Exception as e:
                    print(f"Error in achievements check: {e}")
                    # Продовжуємо роботу навіть якщо досягнення не працюють
                    
                print(f"record_video_view completed successfully")
                return newly_earned
                    
            except Exception as e:
                print(f"Error in record_video_view: {e}")
                import traceback
                traceback.print_exc()
                return []

    def record_video_reaction(self, user_id: int, video_id: int, is_like: bool):
        """Записати лайк/дизлайк"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    
                    action = 'like' if is_like else 'dislike'
                    
                    # Перевіряємо чи вже є реакція від цього користувача
                    cursor.execute('''
                        SELECT action FROM user_video_interactions 
                        WHERE user_id = ? AND video_id = ? AND action IN ('like', 'dislike')
                    ''', (user_id, video_id))
                    existing_reaction = cursor.fetchone()
                    
                    if existing_reaction:
                        # Якщо та ж реакція - видаляємо
                        if existing_reaction[0] == action:
                            cursor.execute('''
                                DELETE FROM user_video_interactions 
                                WHERE user_id = ? AND video_id = ? AND action = ?
                            ''', (user_id, video_id, action))
                            
                            # Зменшуємо лічильник
                            if is_like:
                                cursor.execute('UPDATE videos SET likes = likes - 1 WHERE id = ? AND likes > 0', (video_id,))
                            else:
                                cursor.execute('UPDATE videos SET dislikes = dislikes - 1 WHERE id = ? AND dislikes > 0', (video_id,))
                        else:
                            # Змінюємо реакцію
                            cursor.execute('''
                                UPDATE user_video_interactions 
                                SET action = ? 
                                WHERE user_id = ? AND video_id = ? AND action IN ('like', 'dislike')
                            ''', (action, user_id, video_id))
                            
                            # Оновлюємо лічильники
                            if is_like:
                                cursor.execute('UPDATE videos SET likes = likes + 1, dislikes = dislikes - 1 WHERE id = ? AND dislikes > 0', (video_id,))
                            else:
                                cursor.execute('UPDATE videos SET dislikes = dislikes + 1, likes = likes - 1 WHERE id = ? AND likes > 0', (video_id,))
                    else:
                        # Додаємо нову реакцію
                        cursor.execute('''
                            INSERT INTO user_video_interactions (user_id, video_id, action)
                            VALUES (?, ?, ?)
                        ''', (user_id, video_id, action))
                        
                        # Оновлюємо лічильники
                        if is_like:
                            cursor.execute('UPDATE videos SET likes = likes + 1 WHERE id = ?', (video_id,))
                        else:
                            cursor.execute('UPDATE videos SET dislikes = dislikes + 1 WHERE id = ?', (video_id,))
                    
                    conn.commit()
                    
            except Exception as e:
                print(f"Error recording video reaction: {e}")

    # === РЕФЕРАЛЬНА СИСТЕМА ===
    def get_user_by_referral_code(self, referral_code: str) -> Optional[int]:
        """Отримати користувача за реферальним кодом"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT user_id FROM users WHERE referral_code = ?', (referral_code,))
                    result = cursor.fetchone()
                    return result[0] if result else None
            except Exception as e:
                print(f"Error getting user by referral code: {e}")
                return None

    def get_referral_count(self, user_id: int) -> int:
        """Отримати кількість рефералів"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT COUNT(*) FROM referrals WHERE referrer_id = ?', (user_id,))
                    result = cursor.fetchone()
                    count = result[0] if result else 0
                    print(f"User {user_id} has {count} referrals")
                    return count
            except Exception as e:
                print(f"Error getting referral count: {e}")
                return 0

    # === СТАТИСТИКА ===
    def get_user_stats(self):
        """Статистика користувачів"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    
                    cursor.execute('SELECT COUNT(*) FROM users')
                    total_users = cursor.fetchone()[0]
                    
                    cursor.execute('SELECT COUNT(*) FROM users WHERE age_verified = 1')
                    verified_users = cursor.fetchone()[0]
                    
                    cursor.execute('SELECT COUNT(*) FROM videos')
                    total_videos = cursor.fetchone()[0]
                    
                    cursor.execute('SELECT COUNT(*) FROM user_video_interactions WHERE action = "view"')
                    total_views = cursor.fetchone()[0]
                    
                    cursor.execute('''
                        SELECT language_code, COUNT(*) 
                        FROM users 
                        GROUP BY language_code 
                        ORDER BY COUNT(*) DESC
                    ''')
                    languages = cursor.fetchall()
                    
                    cursor.execute('''
                        SELECT DATE(created_at) as date, COUNT(*) as new_users
                        FROM users 
                        WHERE created_at >= datetime('now', '-7 days')
                        GROUP BY DATE(created_at)
                        ORDER BY date DESC
                    ''')
                    daily_registrations = cursor.fetchall()
                    
                    return {
                        'total_users': total_users,
                        'verified_users': verified_users, 
                        'total_videos': total_videos,
                        'total_views': total_views,
                        'languages': languages,
                        'daily_registrations': daily_registrations
                    }
            except Exception as e:
                print(f"Error getting user stats: {e}")
                return {}
    
    def get_all_users(self):
        """Отримати всіх користувачів для розсилки"""
        with db_lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT user_id FROM users WHERE age_verified = 1')
                    users = [row[0] for row in cursor.fetchall()]
                    return users
            except Exception as e:
                print(f"Error getting all users: {e}")
                return []

# Ініціалізуємо бот
bot = AdultContentBot()