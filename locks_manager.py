"""
مدیریت قفل‌های گروه تلگرام
Scul BOT v5.0 Pro
"""

import json
import os
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

LOCK_TYPES = {
    'link': {'name': 'لینک', 'emoji': '🔗', 'default': True},
    'hashtag': {'name': 'هشتگ', 'emoji': '#️⃣', 'default': True},
    'username': {'name': 'یوزرنیم', 'emoji': '👤', 'default': True},
    'persian': {'name': 'فارسی', 'emoji': '🇮🇷', 'default': False},
    'english': {'name': 'انگلیسی', 'emoji': '🇬🇧', 'default': False},
    'telegram': {'name': 'سرویس تلگرام', 'emoji': '📱', 'default': True},
    'text': {'name': 'متن', 'emoji': '📝', 'default': False},
    'profanity': {'name': 'فحش', 'emoji': '🤬', 'default': True},
    'emoji': {'name': 'ایموجی', 'emoji': '😀', 'default': False},
    'glass_button': {'name': 'دکمه شیشه‌ای', 'emoji': '🔘', 'default': False},
    'video': {'name': 'فیلم', 'emoji': '🎬', 'default': False},
    'photo': {'name': 'عکس', 'emoji': '🖼️', 'default': False},
    'document': {'name': 'فایل', 'emoji': '📄', 'default': False},
    'audio': {'name': 'آهنگ', 'emoji': '🎵', 'default': False},
    'sticker': {'name': 'استیکر', 'emoji': '🎭', 'default': False},
    'animation': {'name': 'گیف', 'emoji': '🎞️', 'default': False},
    'contact': {'name': 'مخاطب', 'emoji': '📇', 'default': False},
    'location': {'name': 'مکان', 'emoji': '📍', 'default': False},
    'animated_sticker': {'name': 'استیکر متحرک', 'emoji': '✨', 'default': False},
    'voice': {'name': 'ویس', 'emoji': '🎤', 'default': False},
    'video_note': {'name': 'فیلم سلفی', 'emoji': '📹', 'default': False},
    'pin': {'name': 'سنجاق', 'emoji': '📌', 'default': False},
    'command': {'name': 'کامند', 'emoji': '⌨️', 'default': False},
    'creator': {'name': 'منشئ', 'emoji': '👑', 'default': False},
    'new_member': {'name': 'عضو جدید', 'emoji': '🆕', 'default': False},
    'spoiler': {'name': 'اسپویلر', 'emoji': '🙈', 'default': False},
    'reply': {'name': 'ریپلای', 'emoji': '↩️', 'default': False},
    'external_reply': {'name': 'ریپلای خارجی', 'emoji': '🔀', 'default': False},
    'story': {'name': 'استوری', 'emoji': '📖', 'default': False},
    'poll': {'name': 'نظرسنجی', 'emoji': '📊', 'default': False},
}

PAGE_1_LOCKS = [
    ('link', 'لینک'),
    ('hashtag', 'هشتگ'),
    ('username', 'یوزرنیم'),
    ('persian', 'فارسی'),
    ('english', 'انگلیسی'),
    ('telegram', 'سرویس تلگرام'),
    ('text', 'متن'),
    ('profanity', 'فحش'),
    ('emoji', 'ایموجی'),
    ('glass_button', 'دکمه شیشه‌ای'),
]

PAGE_2_LOCKS = [
    ('video', 'فیلم'),
    ('photo', 'عکس'),
    ('document', 'فایل'),
    ('audio', 'آهنگ'),
    ('sticker', 'استیکر'),
    ('animation', 'گیف'),
    ('contact', 'مخاطب'),
    ('location', 'مکان'),
    ('animated_sticker', 'استیکر متحرک'),
    ('voice', 'ویس'),
    ('video_note', 'فیلم سلفی'),
]

PAGE_3_LOCKS = [
    ('pin', 'سنجاق'),
    ('command', 'کامند'),
    ('creator', 'منشئ'),
    ('new_member', 'عضو جدید'),
    ('spoiler', 'اسپویلر'),
    ('reply', 'ریپلای'),
    ('external_reply', 'ریپلای خارجی'),
    ('story', 'استوری'),
    ('poll', 'نظرسنجی'),
]


class LockManager:
    """مدیریت قفل‌های گروه"""

    def __init__(self, data_file='group_data.json'):
        self.data_file = data_file
        self.lock_types = LOCK_TYPES

    @staticmethod
    async def log_action(chat_id, user_id, action, details):
        """ثبت لاگ عملیات"""
        logger.info(f"[{chat_id}] User {user_id}: {action} - {details}")

    def get_default_locks(self):
        """دریافت قفل‌های پیش‌فرض"""
        return {key: info['default'] for key, info in LOCK_TYPES.items()}

    def get_locks_for_chat(self, chat_data):
        """دریافت قفل‌های یک چت"""
        if 'specific_locks' not in chat_data:
            chat_data['specific_locks'] = self.get_default_locks()
        return chat_data.get('specific_locks', {})

    def toggle_lock(self, chat_data, lock_key):
        """تغییر وضعیت یک قفل"""
        if 'specific_locks' not in chat_data:
            chat_data['specific_locks'] = self.get_default_locks()

        current = chat_data['specific_locks'].get(lock_key, False)
        chat_data['specific_locks'][lock_key] = not current
        return not current

    def set_lock(self, chat_data, lock_key, status):
        """تنظیم یک قفل"""
        if 'specific_locks' not in chat_data:
            chat_data['specific_locks'] = self.get_default_locks()

        chat_data['specific_locks'][lock_key] = status
        return status

    def get_lock_status(self, chat_data, lock_key):
        """دریافت وضعیت یک قفل"""
        locks = self.get_locks_for_chat(chat_data)
        return locks.get(lock_key, False)

    def get_active_locks_count(self, chat_data):
        """تعداد قفل‌های فعال"""
        locks = self.get_locks_for_chat(chat_data)
        return sum(1 for v in locks.values() if v)

    def get_lock_info(self, lock_key):
        """دریافت اطلاعات یک قفل"""
        return LOCK_TYPES.get(lock_key, {'name': lock_key, 'emoji': '🔒', 'default': False})

    def get_all_locks_status(self, chat_data):
        """دریافت وضعیت همه قفل‌ها"""
        locks = self.get_locks_for_chat(chat_data)
        result = []
        for key, info in LOCK_TYPES.items():
            status = locks.get(key, info['default'])
            result.append({
                'key': key,
                'name': info['name'],
                'emoji': info['emoji'],
                'status': status
            })
        return result


class LockEnforcer:
    """اجرای قفل‌ها روی پیام‌ها"""

    def __init__(self, lock_manager):
        self.lock_manager = lock_manager

    def should_delete_message(self, chat_data, message, is_admin=False):
        """بررسی اینکه آیا پیام باید حذف شود"""
        if is_admin:
            return False, None

        locks = self.lock_manager.get_locks_for_chat(chat_data)

        if message.sticker and locks.get('sticker', False):
            return True, 'استیکر'

        if message.photo and locks.get('photo', False):
            return True, 'عکس'

        if message.video and locks.get('video', False):
            return True, 'ویدیو'

        if message.document and locks.get('document', False):
            return True, 'فایل'

        if message.audio and locks.get('audio', False):
            return True, 'آهنگ'

        if message.voice and locks.get('voice', False):
            return True, 'ویس'

        if message.video_note and locks.get('video_note', False):
            return True, 'پیام ویدیویی'

        if message.animation and locks.get('animation', False):
            return True, 'گیف'

        if message.poll and locks.get('poll', False):
            return True, 'نظرسنجی'

        if message.location and locks.get('location', False):
            return True, 'موقعیت'

        if message.contact and locks.get('contact', False):
            return True, 'مخاطب'

        return False, None

    def check_text_locks(self, chat_data, text, is_admin=False):
        """بررسی قفل‌های متنی"""
        if is_admin or not text:
            return False, None

        locks = self.lock_manager.get_locks_for_chat(chat_data)
        import re

        # قفل لینک
        if locks.get('link', False):
            link_pattern = r'(https?://|www\.[^\s]+|[^\s]+\.(com|ir|org|net|me|co)(/[^\s]*)?)'
            if re.search(link_pattern, text, re.IGNORECASE):
                return True, 'لینک'

        # قفل هشتگ
        if locks.get('hashtag', False):
            if '#' in text:
                return True, 'هشتگ'

        # قفل یوزرنیم
        if locks.get('username', False):
            if '@' in text:
                return True, 'یوزرنیم'

        # قفل متن فارسی
        if locks.get('persian', False):
            persian_pattern = r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]'
            if re.search(persian_pattern, text):
                return True, 'متن فارسی'

        # قفل متن انگلیسی
        if locks.get('english', False):
            english_pattern = r'[a-zA-Z]'
            if re.search(english_pattern, text):
                return True, 'متن انگلیسی'

        # قفل سرویس تلگرام (لینک‌های تلگرامی)
        if locks.get('telegram', False):
            telegram_pattern = r'(t\.me|telegram\.me|telegram\.org)'
            if re.search(telegram_pattern, text, re.IGNORECASE):
                return True, 'سرویس تلگرام'

        # قفل کل متن
        if locks.get('text', False):
            if len(text.strip()) > 0:
                return True, 'متن'

        # قفل فحش
        if locks.get('profanity', False):
            bad_words = ['کیر', 'کس', 'کص', 'کون', 'گایید', 'جنده', 'حروم', 'کثافت', 
                        'fuck', 'shit', 'damn', 'ass', 'bitch']
            for word in bad_words:
                if word.lower() in text.lower():
                    return True, 'فحش'

        # قفل ایموجی
        if locks.get('emoji', False):
            emoji_pattern = r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF\U0001F1E0-\U0001F1FF\U00002702-\U000027B0\U0001F900-\U0001F9FF]'
            if re.search(emoji_pattern, text):
                return True, 'ایموجی'

        # قفل دکمه شیشه‌ای (inline buttons در پیام)
        if locks.get('glass_button', False):
            # این معمولاً در پیام‌های forward شده یا bot forwarded هست
            pass

        return False, None


lock_manager = LockManager()
lock_enforcer = LockEnforcer(lock_manager)
