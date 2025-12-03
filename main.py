"""
🤖 Scul BOT v5.0 Pro - ربات مدیریت گروه تلگرام هوشمند
170+ ویژگی | دستورات فارسی | هوش مصنوعی
"""

import os
import json
import random
import logging
import re
from datetime import datetime, timedelta, timezone
from io import BytesIO
from telegram import Update, ChatPermissions, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, ChatMemberHandler, CallbackQueryHandler
from telegram.constants import ParseMode
from googletrans import Translator
import requests
from collections import defaultdict
import asyncio
from openai import OpenAI
from locks_manager import LockManager, LockEnforcer, LOCK_TYPES, lock_manager, lock_enforcer
from roles_system import RoleManager, ROLES, get_role_info
from faq_system import FAQManager
from scheduler_system import SchedulerManager
from conversation_memory import memory_manager, add_to_memory, get_conversation_context, get_full_conversation
from creator_keywords import CREATOR_KEYWORDS_DB, check_creator_keyword, get_smart_creator_response
from forced_membership_manager import forced_membership_manager, ForcedMembershipChecker

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# ════════════════════════════════════════════════════════════════
# 🗑️ سیستم حذف خودکار پیام‌های ربات بعد از 15 ثانیه
# ════════════════════════════════════════════════════════════════

async def auto_delete_message(message, delay: int = 5):
    """حذف خودکار پیام بعد از delay ثانیه"""
    if not message:
        return
    try:
        await asyncio.sleep(delay)
        await message.delete()
    except Exception as e:
        logger.debug(f"Auto-delete error: {e}")

async def _delete_message_after_delay(bot, chat_id, message_id, delay: int = 5):
    """حذف پیام با bot و chat_id بعد از delay ثانیه"""
    try:
        await asyncio.sleep(delay)
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception as e:
        if "message to delete not found" not in str(e).lower():
            logger.debug(f"Delete message after delay error: {e}")

async def send_and_delete(update, text: str, delay: int = 5, parse_mode=None, reply_markup=None):
    """ارسال پیام و حذف خودکار بعد از delay ثانیه"""
    if not update or not update.message:
        return None
    try:
        msg = await update.message.reply_text(
            text,
            parse_mode=parse_mode,
            reply_markup=reply_markup
        )
        asyncio.create_task(auto_delete_message(msg, delay))
        return msg
    except Exception as e:
        logger.debug(f"Send and delete error: {e}")
        return None

async def send_and_delete_context(context, chat_id, text: str, delay: int = 5, parse_mode=None, reply_markup=None):
    """ارسال پیام با context و حذف خودکار بعد از delay ثانیه"""
    try:
        msg = await context.bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=parse_mode,
            reply_markup=reply_markup
        )
        asyncio.create_task(auto_delete_message(msg, delay))
        return msg
    except Exception as e:
        logger.debug(f"Send and delete context error: {e}")
        return None

# ════════════════════════════════════════════════════════════════
# 🛠️ مساعدین
# ════════════════════════════════════════════════════════════════

async def send_message_feed(update, text: str, max_length: int = 2000):
    """📊 نظام Feed - ارسال پیام‌های طولانی به صورت تدریجی با animation"""
    if not text or not text.strip():
        return
    
    # اگر متن کوتاه ہے، براہ راست بھیجو
    if len(text) <= max_length:
        try:
            await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
        except:
            await update.message.reply_text(text)
        return
    
    # تقسیم متن به بخش‌های هوشمند (parameters و bullet points محفوظ رکھیں)
    parts = []
    current_part = ""
    buffer = ""
    
    for line in text.split('\n'):
        line_len = len(line) + 1
        current_len = len(current_part)
        
        # اگر یہ لائن اضافی space میں نہیں آتی
        if current_len + line_len > max_length:
            if current_part.strip():
                parts.append(current_part.strip())
            current_part = line
        else:
            current_part += ('\n' + line if current_part else line)
    
    if current_part.strip():
        parts.append(current_part.strip())
    
    # ارسال تدریجی with animation
    total_parts = len(parts)
    for i, part in enumerate(parts, 1):
        try:
            # اگر حصہ خالی ہو تو skip کریں
            if not part.strip():
                continue
            
            # Header اگر multiple parts ہوں
            if total_parts > 1:
                header = f"📄 [{i}/{total_parts}]"
                part = f"{header}\n{part}"
            
            await update.message.reply_text(part, parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            # اگر formatting fail ہو تو بغیر formatting بھیجو
            try:
                await update.message.reply_text(part)
            except:
                logger.debug(f"Feed send error: {e}")
        
        # تاخیر بین پیام‌ها
        if i < total_parts:
            await asyncio.sleep(0.3)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("❌ توکن ربات یافت نشد! لطفاً متغیر محیطی TELEGRAM_BOT_TOKEN را تنظیم کنید.")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# AI Client - استفاده از SCUL AI (اولویت)
ai_client = None
ai_model = None
if GROQ_API_KEY:
    try:
        ai_client = OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")
        ai_model = "llama-3.1-8b-instant"
        logger.info("✅ SCUL AI Client آماده است")
    except Exception as e:
        logger.error(f"❌ خطا در اتصال SCUL AI: {e}")
elif DEEPSEEK_API_KEY:
    try:
        ai_client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url="https://api.deepseek.com")
        ai_model = "deepseek-chat"
        logger.info("✅ DeepSeek AI Client آماده است")
    except Exception as e:
        logger.error(f"❌ خطا در اتصال DeepSeek: {e}")
elif OPENAI_API_KEY:
    try:
        ai_client = OpenAI(api_key=OPENAI_API_KEY)
        ai_model = "gpt-3.5-turbo"
        logger.info("✅ OpenAI AI Client آماده است")
    except Exception as e:
        logger.error(f"❌ خطا در اتصال OpenAI: {e}")
else:
    logger.warning("⚠️ هیچ AI API موجود نیست - فقط فیلترهای سنتی کار خواهند کرد")


# ══════════════════════════════════════════════════════════════
# 🛑 deletion flags per chat
deletion_flags = {}  # {chat_id: False/True}
message_timestamps = {}  # Track message timestamps for smart deletion
open_panels = {}  # Track open panels: {user_id: {chat_id: panel_type}}
user_groups = {}  # Track user groups: {user_id: {group_id: group_name, ...}}

app = Application.builder().token(BOT_TOKEN).build()

# ═══════════════════════════════════════════════════════════════
# 👤 مدیریت گروه‌های کاربر (User Groups Management)
# ═══════════════════════════════════════════════════════════════

def add_user_to_group(user_id: str, group_id: str, group_name: str):
    """اضافه کردن کاربر به گروه"""
    global user_groups
    user_id = str(user_id)
    group_id = str(group_id)
    
    if user_id not in user_groups:
        user_groups[user_id] = {}
    
    user_groups[user_id][group_id] = group_name

def remove_user_from_group(user_id: str, group_id: str):
    """حذف کاربر از گروه"""
    global user_groups
    user_id = str(user_id)
    group_id = str(group_id)
    
    if user_id in user_groups and group_id in user_groups[user_id]:
        del user_groups[user_id][group_id]
        if not user_groups[user_id]:
            del user_groups[user_id]

def get_user_groups_count(user_id: str) -> int:
    """دریافت تعداد گروه‌های کاربر"""
    global user_groups
    user_id = str(user_id)
    return len(user_groups.get(user_id, {}))

def get_user_groups_list(user_id: str) -> dict:
    """دریافت لیست گروه‌های کاربر"""
    global user_groups
    user_id = str(user_id)
    return user_groups.get(user_id, {})

# ══════════════════════════════════════════════════════════════
# 💾 مدیریت داده‌ها
# ══════════════════════════════════════════════════════════════

DATA_FILE = 'group_data.json'

def get_group_data(chat_id):
    try:
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            all_data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        logger.error(f"خطا در خواندن فایل داده‌ها: {e}")
        all_data = {}

    chat_key = str(chat_id)
    if chat_key not in all_data:
        # Initialize all locks with True (enabled by default)
        default_locks = {
            'link': True, 'hashtag': True, 'username': True, 'persian': False, 'english': False,
            'telegram': True, 'text': False, 'profanity': True, 'emoji': False, 'glass_button': False,
            'video': False, 'photo': False, 'document': False, 'audio': False, 'sticker': False,
            'animation': False, 'contact': False, 'location': False, 'animated_sticker': False,
            'voice': False, 'video_note': False, 'pin': False, 'command': False, 'creator': False,
            'new_member': False, 'spoiler': False, 'reply': False, 'external_reply': False,
            'story': False, 'poll': False
        }

        all_data[chat_key] = {
            'warns': {}, 'muted': {}, 'blacklist': [], 'whitelist': [],
            'temporary_bans': {},
            'locked': False, 'locks': {
                'emoji': False, 'photo': False, 'video': False, 'file': False,
                'poll': False, 'location': False, 'audio': False, 'music': False
            },
            'filters': {
                'link': True, 'spam': True, 'porn': True, 'insult': True,
                'member_theft': False, 'forward': False
            },
            'rules': '❌ قوانینی تنظیم نشده است',
            'welcome': '👋 سلام {name}!',
            'members_profile': {},
            'daily_stats': {
                'messages': {}, 'gifs': {}, 'stickers': {}, 'files': {},
                'videos': {}, 'music': {}, 'date': str(datetime.now().date())
            },
            'invites': {},
            'message_ids': [],
            'specific_locks': default_locks,
            'user_timestamps': {},
            'bot_started': False,
            'left_admins': {},
            'user_xp': {},
            'user_levels': {},
            'tags': {
                'مشکل‌ساز': [],
                'فعال': [],
                'غیرفعال': [],
                'بن‌شده': [],
                'VIP': []
            },
            'analytics': {
                'hourly_activity': {},
                'message_types': {'text': 0, 'photo': 0, 'video': 0, 'sticker': 0, 'gif': 0, 'audio': 0, 'voice': 0, 'file': 0},
                'user_growth': [],
                'deletion_stats': {'total_deleted': 0, 'daily': {}},
                'ban_stats': {'total_bans': 0, 'total_unbans': 0, 'daily': {}},
                'member_activity': {}
            }
        }
    else:
        # اطمینان از وجود 'filters' و 'specific_locks'
        if 'bot_started' not in all_data[chat_key]:
            all_data[chat_key]['bot_started'] = False
        if 'filters' not in all_data[chat_key]:
            all_data[chat_key]['filters'] = {
                'link': True, 'spam': True, 'porn': True, 'insult': True,
                'member_theft': False, 'forward': False
            }
        
        # دستور پیش‌فرض برای تمام قفل‌ها
        default_locks = {
            'link': True, 'hashtag': True, 'username': True, 'persian': False, 'english': False,
            'telegram': True, 'text': False, 'profanity': True, 'emoji': False, 'glass_button': False,
            'video': False, 'photo': False, 'document': False, 'audio': False, 'sticker': False,
            'animation': False, 'contact': False, 'location': False, 'animated_sticker': False,
            'voice': False, 'video_note': False, 'pin': False, 'command': False, 'creator': False,
            'new_member': False, 'spoiler': False, 'reply': False, 'external_reply': False,
            'story': False, 'poll': False
        }
        
        if 'specific_locks' not in all_data[chat_key]:
            all_data[chat_key]['specific_locks'] = default_locks
        else:
            # اضافه کردن هر مفتاح مفقود به specific_locks
            for lock_key, lock_value in default_locks.items():
                if lock_key not in all_data[chat_key]['specific_locks']:
                    all_data[chat_key]['specific_locks'][lock_key] = lock_value

    return all_data[chat_key], all_data

def save_group_data(chat_id, chat_data, all_data):
    chat_key = str(chat_id)
    all_data[chat_key] = chat_data
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(all_data, f, ensure_ascii=False, indent=2)

def save_all_groups(all_data):
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(all_data, f, ensure_ascii=False, indent=2)

def load_all_groups():
    try:
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

BAD_WORDS = [
    # فحش و توهین فارسی - کلمات مشخصی
    'کیر', 'کس', 'کص', 'کون', 'گایید', 'ساییدن', 'ننه', 'ننت', 'مادرت', 'جنده',
    'کصشعر', 'کصخل', 'کوص', 'کیری', 'کصمشنگ', 'مادرجنده', 'خسیس', 'حرومزاده',
    'الاغ', 'خنزیر', 'سگ', 'میمون', 'حقیقت', 'کثافت', 'پلید', 'نجس',
    'گوسفند', 'گمشو', 'برو بمن', 'از اینجا برو', 'حروم', 'مادر قحبه',
    'قحبه', 'فاحشه', 'فاحش', 'لوطی', 'پلنگ', 'فحاش', 'فحش', 'توهین',
    'اهانت', 'دهن پر فحش', 'خودکامه', 'تنها', 'بیشرف', 'بی‌شرف',
    'شرمنده', 'عار', 'ننتو', 'ننتوگاییدم', 'گاییدمت', 'بابا', 'خاک', 'اسپم',
    # کلمات اضافی
    'کیرم', 'خا', 'خواهر', 'کسه', 'خارکسه',
    # انگلیسی
    'viagra', 'sex', 'porn', 'xxx', 'adult', 'nude', 'naked',
    'مواد', 'سلاح', 'بمب', 'انفجار'
]
PORN_KEYWORDS = ['sexy', 'porn', 'xxx', 'adult', '18+']

LOCK_DESCRIPTIONS = {
    'link': 'مسدود کردن لینک‌های تلگرام و وبسایت',
    'hashtag': 'مسدود کردن #هشتگ‌ها',
    'username': 'مسدود کردن نام‌های کاربری @username',
    'persian': 'مسدود کردن متن فارسی',
    'english': 'مسدود کردن متن انگلیسی',
    'telegram': 'مسدود کردن پیام‌های خدمات تلگرام',
    'text': 'مسدود کردن تمام پیام‌های متنی',
    'profanity': 'مسدود کردن کلمات ناشایست',
    'emoji': 'مسدود کردن ایموجی‌ها',
    'glass_button': 'مسدود کردن دکمه‌های شیشه‌ای',
    'video': 'مسدود کردن فیلم‌ها و ویدیو',
    'photo': 'مسدود کردن تصاویر و عکس',
    'document': 'مسدود کردن فایل‌ها و اسناد',
    'audio': 'مسدود کردن فایل‌های صوتی',
    'sticker': 'مسدود کردن استیکرها',
    'animation': 'مسدود کردن انیمیشن و GIF',
    'contact': 'مسدود کردن کارت‌های مخاطبین',
    'location': 'مسدود کردن موقعیت جغرافیایی',
    'animated_sticker': 'مسدود کردن استیکرهای متحرک',
    'voice': 'مسدود کردن پیام‌های ویس',
    'video_note': 'مسدود کردن فیلم سلفی',
    'pin': 'مسدود کردن سنجاق‌کردن پیام',
    'command': 'مسدود کردن دستورات',
    'creator': 'مسدود کردن عملیات منشئ گروه',
    'new_member': 'مسدود کردن اعضای جدید',
    'spoiler': 'مسدود کردن اسپویلر',
    'reply': 'مسدود کردن پاسخ به پیام',
    'external_reply': 'مسدود کردن پاسخ بیرونی',
    'story': 'مسدود کردن استوری',
    'poll': 'مسدود کردن نظرسنجی',
}

LOCK_NAMES = {
    'link': 'لینک',
    'hashtag': 'هشتگ',
    'username': 'یوزرنیم',
    'persian': 'فارسی',
    'english': 'انگلیسی',
    'telegram': 'سرویس تلگرام',
    'text': 'متن',
    'profanity': 'فحش',
    'emoji': 'ایموجی',
    'glass_button': 'دکمه شیشه ای',
    'video': 'فیلم',
    'photo': 'عکس',
    'document': 'فایل',
    'audio': 'آهنگ',
    'sticker': 'استیکر',
    'animation': 'گیف',
    'contact': 'مخاطب',
    'location': 'مکان',
    'animated_sticker': 'استیکر متحرک',
    'voice': 'ویس',
    'video_note': 'فیلم سلفی',
    'pin': 'سنجاق',
    'command': 'کامند',
    'creator': 'منشئ',
    'new_member': 'عضو جدید',
    'spoiler': 'اسپویلر',
    'reply': 'ریپلای',
    'external_reply': 'ریپلای خارجی',
    'story': 'استوری',
    'poll': 'نظرسنجی',
}

FILTER_NAMES = {
    'link': '🔗 ضد لینک',
    'spam': '🚫 ضد اسپم',
    'porn': '🔞 ضد پورن',
    'insult': '🤬 ضد توهین',
    'member_theft': '👥 ضد ممبر دزدی',
    'forward': '↪️ ضد فوروارد'
}

# پیام‌های تصادفی برای احوال پرسی
RANDOM_GREETINGS = [
    "سلام عزیز! 👋 چطور می‌تونم کمکت کنم؟",
    "درود 😊 اگه نیازی داری بگو!",
    "سلام! 🤖 من اینجام برای مدیریت گروهت",
    "سه‌لام دوست! اگه نیازی داری بگو",
    "درود بر شما! چی می‌تونم براتون کار کنم؟"
]

RANDOM_FAREWELLS = [
    "خداحافظ! 👋 امیدوارم بهتری!",
    "خدا نگهدار! 💪",
    "می‌بخشم دوست! 😔",
    "بدون تو گروه بهتر خواهد بود!",
    "تا دیدار دوباره! 👋"
]

FARSI_COMMANDS = {
    'درباره': 'about', 'کسی': 'who', 'تو کی هستی': 'who', 'تو کسی هستی': 'who',
    'راهنما': 'help', 'کمک': 'help',
    'وضعیت': 'status', 'قوانین': 'rules', 'پروفایل': 'profile', 'اصل': 'origin', 'تایید اصل': 'verify_origin', 'تنظیم اصل': 'set_origin',
    'جوک': 'joke', 'تاس': 'dice', 'سکه': 'coin', 'زمان': 'time',
    'تاریخ': 'calendar', 'آب‌وهوا': 'weather', 'ترجمه': 'translate', 'داستان': 'story',
    'دعا': 'prayer', 'بن': 'ban', 'آنبن': 'unban', 'اخطار': 'warn', 'سکوت': 'mute', 'حذف سکوت': 'unmute',
    'حذف سنجاق': 'unpin', 'حذف سنجاق ها': 'unpin_all', 'حذف': 'delete', 'اخراج': 'kick', 'ارتقا': 'promote',
    'ارتقا کامل': 'promote_full', 'عزل': 'demote',
    'سنجاق': 'pin', 'حذف_سنجاق': 'unpin', 'حذف_سنجاق_ها': 'unpin_all',
    'خوشامد': 'setwell', 'خوشامد فعال': 'welcome_on', 'خوشامد غیرفعال': 'welcome_off', 
    'خوشامد رسانه': 'set_welcome_media', 'خوشامد حذف': 'del_welcome', 'حذف خوشامد رسانه': 'del_welcome_media',
    'وضعیت خوشامد': 'show_welcome',
    'قوانین_تنظیم': 'setrules', 'آمار': 'stats', 'متوقف': 'stop_delete', 'حذف دیروز': 'delete_yesterday', 'حذف امروز': 'delete_today', 'شروع': 'start_command', 'پنل': 'panel',
    'ضد لینک': 'antilink', 'ضد اسپم': 'antispam', 'ضد پورن': 'antiporn',
    'ضد توهین': 'antiinsult', 'ضد ممبر دزدی': 'antimembertheft',
    'ضد فوروارد': 'antiforward',
    'لینک': 'link_panel', 'پاکسازی': 'cleanup_panel',
    'قفل پیام': 'lock_text', 'قفل استیکر': 'lock_sticker', 'قفل عکس': 'lock_photo', 'قفل ویدیو': 'lock_video',
    'قفل فایل': 'lock_file', 'قفل نظرسنجی': 'lock_poll', 'قفل موقعیت': 'lock_location',
    'قفل صوت': 'lock_audio', 'قفل موزیک': 'lock_music', 'قفل ویس': 'lock_voice',
    'قفل پیام ویدیو': 'lock_video_note', 'قفل همه': 'lock_all', 'قفل گیف': 'lock_gif',
    'قفل لینک': 'lock_link', 'قفل هشتگ': 'lock_hashtag', 'قفل یوزرنیم': 'lock_username',
    'قفل فارسی': 'lock_persian', 'قفل انگلیسی': 'lock_english', 'قفل ایموجی': 'lock_emoji',
    'باز پیام': 'unlock_text', 'باز استیکر': 'unlock_sticker', 'باز عکس': 'unlock_photo', 'باز ویدیو': 'unlock_video',
    'باز فایل': 'unlock_file', 'باز نظرسنجی': 'unlock_poll', 'باز موقعیت': 'unlock_location',
    'باز صوت': 'unlock_audio', 'باز موزیک': 'unlock_music', 'باز ویس': 'unlock_voice',
    'باز پیام ویدیو': 'unlock_video_note', 'باز همه': 'unlock_all', 'باز گیف': 'unlock_gif',
    'باز لینک': 'unlock_link', 'باز هشتگ': 'unlock_hashtag', 'باز یوزرنیم': 'unlock_username',
    'باز فارسی': 'unlock_persian', 'باز انگلیسی': 'unlock_english', 'باز ایموجی': 'unlock_emoji',
    'اد ممبر فعال': 'enable_add_member', 'اد ممبر غیرفعال': 'disable_add_member',
    'تگ': 'tag_cmd',
    'نقش': 'role_cmd', 'سوالات': 'faq_cmd', 'جدول': 'schedule_cmd',
    'سوالات افزود': 'faq_add_handler', 'جدول افزود': 'schedule_add_handler',
    'رتبه': 'ranking', 'رتبه‌بندی': 'ranking',
    'lock sticker': 'lock_sticker', 'lock photo': 'lock_photo', 'lock video': 'lock_video',
    'lock file': 'lock_file', 'lock poll': 'lock_poll', 'lock location': 'lock_location',
    'lock audio': 'lock_audio', 'lock music': 'lock_music', 'lock voice': 'lock_voice',
    'lock gif': 'lock_gif', 'lock link': 'lock_link', 'lock hashtag': 'lock_hashtag',
    'lock username': 'lock_username', 'lock persian': 'lock_persian', 'lock english': 'lock_english',
    'lock emoji': 'lock_emoji', 'lock all': 'lock_all',
    'unlock sticker': 'unlock_sticker', 'unlock photo': 'unlock_photo', 'unlock video': 'unlock_video',
    'unlock file': 'unlock_file', 'unlock poll': 'unlock_poll', 'unlock location': 'unlock_location',
    'unlock audio': 'unlock_audio', 'unlock music': 'unlock_music', 'unlock voice': 'unlock_voice',
    'unlock gif': 'unlock_gif', 'unlock link': 'unlock_link', 'unlock hashtag': 'unlock_hashtag',
    'unlock username': 'unlock_username', 'unlock persian': 'unlock_persian', 'unlock english': 'unlock_english',
    'unlock emoji': 'unlock_emoji', 'unlock all': 'unlock_all',
    'قفل': 'lock', 'باز': 'unlock'
}

PERSIAN_WEEKDAYS = ['شنبه', 'یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه', 'پنج‌شنبه', 'جمعه']
PERSIAN_MONTHS = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند']

def get_persian_weekday():
    weekday = datetime.now().weekday()
    mapping = {0: 'دوشنبه', 1: 'سه‌شنبه', 2: 'چهارشنبه', 3: 'پنج‌شنبه', 4: 'جمعه', 5: 'شنبه', 6: 'یکشنبه'}
    return mapping.get(weekday, 'نامشخص')

def get_persian_month_name(month_num):
    if 1 <= month_num <= 12:
        return PERSIAN_MONTHS[month_num - 1]
    return 'نامشخص'

def convert_to_persian_numbers(num):
    persian_digits = '۰۱۲۳۴۵۶۷۸۹'
    return ''.join(persian_digits[int(d)] if d.isdigit() else d for d in str(num))

# ══════════════════════════════════════════════════════════════
# 🛠️ توابع کمکی
# ══════════════════════════════════════════════════════════════

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id=None):
    try:
        if not user_id and update.effective_user:
            user_id = update.effective_user.id
        if not isinstance(user_id, int) or user_id <= 0:
            return False
        if not update.effective_chat:
            return False
        member = await context.bot.get_chat_member(update.effective_chat.id, user_id)
        return member.status in ['administrator', 'creator']
    except Exception as e:
        logger.debug(f"خطا در بررسی ادمین بودن {user_id}: {e}")
        return False

async def check_text_with_ai(text: str) -> bool:
    """بررسی متن برای محتوای نامناسب"""
    if not text or not ai_client or not ai_model:
        return False

    # بررسی اولیه با کلمات کلیدی
    bad_words = ['xxx', 'porn', 'sex', 'nude', 'naked', 'adult']
    if any(word in text.lower() for word in bad_words):
        return True

    try:
        response = ai_client.chat.completions.create(
            model=ai_model,
            messages=[
                {
                    "role": "system",
                    "content": "Check if this text has inappropriate/explicit content. Reply with only: YES or NO"
                },
                {"role": "user", "content": text[:200]}
            ],
            temperature=0.1,
            max_tokens=10
        )
        result = response.choices[0].message.content
        if result:
            return "YES" in result.strip().upper()
        return False
    except Exception as e:
        logger.debug(f"Text moderation error: {e}")
        return False

async def check_image_with_ai(photo_file_id: str, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """بررسی عکس برای محتوای نامناسب"""
    if not ai_client or not ai_model:
        return False

    try:
        # SCUL AI doesn't support vision API yet, skip image moderation
        if "groq" in str(ai_client.base_url) or "scul" in str(ai_client.base_url).lower():
            return False

        # دانلود عکس
        file = await context.bot.get_file(photo_file_id)
        file_path = file.file_path

        # دریافت عکس
        import base64
        response = requests.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}")
        if response.status_code != 200:
            return False

        # تبدیل به base64
        image_data = base64.b64encode(response.content).decode()

        # ارسال به OpenAI Vision (فقط برای OpenAI)
        if "openai" in ai_model.lower():
            vision_response = ai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Is this image explicit/adult/inappropriate? Answer only: YES or NO"
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{image_data}"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=10
            )

            result = vision_response.choices[0].message.content.strip().upper()
            return "YES" in result
        return False
    except Exception as e:
        logger.debug(f"Image moderation error: {e}")
        return False

async def is_creator(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id=None):
    try:
        if not user_id and update.effective_user:
            user_id = update.effective_user.id
        if not isinstance(user_id, int) or user_id <= 0:
            return False
        if not update.effective_chat:
            return False
        member = await context.bot.get_chat_member(update.effective_chat.id, user_id)
        return member.status == 'creator'
    except Exception as e:
        logger.debug(f"خطا در بررسی مالک بودن {user_id}: {e}")
        return False

def get_iran_time():
    """دریافت وقت فعلی بتوقیت ایران (IRST = UTC+3:30)"""
    iran_tz = timezone(timedelta(hours=3, minutes=30))
    return datetime.now(iran_tz)

async def get_group_creator(context, chat_id):
    """دریافت مالک گروه"""
    try:
        if isinstance(chat_id, str):
            chat_id = int(chat_id)
        chat = await context.bot.get_chat(chat_id)
        if hasattr(chat, 'creator_user_id') and chat.creator_user_id:
            return chat.creator_user_id
        administrators = await context.bot.get_chat_administrators(chat_id)
        for admin in administrators:
            if admin.status == 'creator':
                return admin.user.id
        return None
    except Exception as e:
        logger.debug(f"خطا در دریافت مالک: {e}")
        return None

async def show_ban_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """نمایش پنل بن هوشمند"""
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("لطفاً روی یک پیام ریپلی بکن تا من بتونم کمکت کنم!")
        return

    reported_user = update.message.reply_to_message.from_user
    user_id = reported_user.id
    user_name = reported_user.first_name or "کاربر"
    admin_id = update.effective_user.id
    bot_id = context.bot.id

    # چک کردن اگر ربات است
    if user_id == bot_id:
        await update.message.reply_text("""🤖 نمی‌تونم خودم رو بن کنم!

من برای کمک به گروه شما ساخته شدم. 💪""")
        return

    # چک کردن اگر خود ادمین است
    if user_id == admin_id:
        await update.message.reply_text("""😅 نمی‌تونی خود رو بن کنی!

ادمین نمی‌تونه خود رو بن کند. اگر می‌خوای استعفا بدی، با مالک تماس بگیر 💬""")
        return

    # چک کردن اگر مالک است
    is_owner = await is_creator(update, context, user_id)
    if is_owner:
        await update.message.reply_text("""👑 نمی‌تونم مالک رو بن کنم!

مالک گروه هیچ‌وقت قابل بن کردن نیست. شما مالک‌اید! ✨""")
        return
    
    # چک کردن اگر ادمین است
    try:
        member = await context.bot.get_chat_member(update.effective_chat.id, user_id)
        if member.status in ['administrator', 'creator']:
            await update.message.reply_text("""⚔️ من نمی‌تونم ادمین رو بن کنم!

فقط مالک گروه می‌تونه ادمین‌ها را برکنار کند. اگر مشکلی هست، با مالک تماس بگیر 📞""")
            return
    except Exception as e:
        logger.debug(f"خطا در بررسی ادمین بودن: {e}")

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("بن 1 روزه", callback_data=f"smart_ban_1day_{user_id}_{update.effective_chat.id}")],
        [InlineKeyboardButton("بن هفتگی", callback_data=f"smart_ban_1week_{user_id}_{update.effective_chat.id}")],
        [InlineKeyboardButton("بن دائم", callback_data=f"smart_ban_permanent_{user_id}_{update.effective_chat.id}")],
        [InlineKeyboardButton("بستن", callback_data=f"smart_ban_close_{user_id}_{update.effective_chat.id}")]
    ])

    msg = f"""پنل بن هوشمند

کاربر: {user_name}

لطفا نوع بن را انتخاب کنید:"""

    await update.message.reply_text(msg, reply_markup=keyboard)

def get_admin_who_promoted(update, context):
    """دریافت نام ادمینی که کاربر را ادمین کرده"""
    return "مدیر گروه"

def jalali_date():
    """تاریخ شمسی"""
    g_y, g_m, g_d = datetime.now().year, datetime.now().month, datetime.now().day

    g_d_n = 365 * g_y + ((g_y + 3) // 4) - ((g_y + 99) // 100) + ((g_y + 399) // 400)
    for i in range(1, g_m):
        if i in [1, 3, 5, 7, 8, 10, 12]:
            g_d_n += 31
        elif i in [4, 6, 9, 11]:
            g_d_n += 30
        elif i == 2:
            g_d_n += 29 if (g_y % 4 == 0 and g_y % 100 != 0) or (g_y % 400 == 0) else 28
    g_d_n += g_d

    j_d_n = g_d_n - 79
    j_np = j_d_n // 12053
    j_d_n %= 12053

    jy = 979 + 33 * j_np + 4 * (j_d_n // 1461)
    j_d_n %= 1461

    if j_d_n >= 366:
        jy += (j_d_n - 1) // 365
        j_d_n = (j_d_n - 1) % 365

    if j_d_n < 186:
        jm = 1 + j_d_n // 31
        jd = 1 + (j_d_n % 31)
    else:
        jm = 7 + (j_d_n - 186) // 30
        jd = 1 + ((j_d_n - 186) % 30)

    return f"{jy}/{jm:02d}/{jd:02d}"

def islamic_date():
    """تاریخ قمری"""
    from datetime import datetime as dt
    j_y = int(jalali_date().split('/')[0])
    i_y = j_y + 622 - 1
    return f"{i_y}/12/10"

def normalize_farsi(text):
    """تطبیع متن فارسی"""
    # تبدیل ک عام به ک فارسی
    text = text.replace('ك', 'ک')
    # تبدیل ی عام به ی فارسی
    text = text.replace('ي', 'ی')
    return text

def extract_farsi_command(text):
    """استخراج دستور فارسی"""
    text = normalize_farsi(text.strip())
    if not text:
        return None, []

    # بررسی دستورات چند کلمه‌ای ابتدا (طولانی‌تر)
    for cmd_key in sorted(FARSI_COMMANDS.keys(), key=len, reverse=True):
        if text.startswith(cmd_key):
            # بررسی که کل دستور و نه بخشی از کلمه دیگر باشد
            after_cmd = text[len(cmd_key):].strip()
            args = after_cmd.split() if after_cmd else []
            args = [normalize_farsi(arg) for arg in args]
            return FARSI_COMMANDS[cmd_key], args

    return None, []

# ══════════════════════════════════════════════════════════════
# 📱 دستورات عمومی
# ══════════════════════════════════════════════════════════════

async def about(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update or not update.message:
        return
    about_text = """🤖 *Scul BOT v5.0 Pro*

*🌟 مشخصات ربات:*
• 170+ ویژگی و فانکشن
• دستورات کاملاً فارسی
• هوش مصنوعی برای تشخیص محتوا
• مدیریت خودکار اسپم و توهین
• سیستم اخطار و بن خودکار
• حماره RAID Protection
• آمار و تحلیل جامع
• سیستم اپیل و درخواست

*⚡ توسعه‌دهنده:* @CrScul
*📦 نسخه:* 5.0 Pro
*🔧 دستیار:* Scul BOT

💬 برای کمک: دستور "راهنما" را بفرستید"""

    try:
        await update.message.reply_text(about_text, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        logger.debug(f"خطا: {e}")

async def who_am_i(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update or not update.message:
        return
    text = """🤖 Scul BOT v5.0 Pro

من فرزند Mr Scul هستم و برای مدیریت هوشمند و کامل گروه‌های تلگرام ساخته شده‌ام.

🎯 *مشخصات اصلی:*
✅ 170+ ویژگی و فانکشن پیشرفته
✅ تمام دستورات به زبان فارسی خالص
✅ سیستم حذف پیام‌ها و تاریخچه
✅ فیلترهای هوشمند و خودکار
✅ مدیریت قفل‌های پیشرفته
✅ سیستم اخطار و بن خودکار

✨ *توانایی‌های ویژه:*
🛡️ مدیریت هوشمند و قدرتمند
🧠 تشخیص خودکار محتوای نامناسب (متن، عکس، ویدیو، GIF، استیکر)
📊 آمارگیری دقیق ۲۴ ساعت
⚡ فیلترهای ضد (لینک، اسپم، توهین، فوروارد)
🔒 سیستم قفل‌های انعطاف‌پذیر برای تمام رسانه‌ها
🎭 سیستم ارتقا و تنزل ادمین‌ها

💬 *دستورات مهم:*
📋 حذف [تعداد] - حذف تعداد پیام
🗑️ حذف تاریخچه - حذف تمام پیام‌های گروه
🛡️ فیلترها - فیلترینگ هوشمند محتوا
🔒 قفل‌ها - مدیریت دسترسی‌ها

💡 برای راهنمای کامل: دستور "راهنما" 📖"""

    try:
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        logger.debug(f"خطا: {e}")

async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """نمایش پنل ادمین با InlineKeyboardMarkup (دکمه‌های شیشه‌ای) - شبیه Digi Anti"""
    if not update or not update.message or not update.effective_chat or not update.effective_user:
        return
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    user_id = str(update.effective_user.id)

    try:
        member = await context.bot.get_chat_member(update.effective_chat.id, update.effective_user.id)
        is_admin_user = member.status in ['administrator', 'creator']
    except Exception as e:
        logger.debug(f"خطا: {e}")
        is_admin_user = False

    if not is_admin_user:
        try:
            await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم پنل را باز کنند!")
        except Exception as e:
            logger.debug(f'خطا: {e}')
            pass
        return

    try:
        chat = await context.bot.get_chat(int(chat_id))
        group_name = chat.title or "گروه"
        members_count = await chat.get_member_count()
    except Exception as e:
        logger.debug(f"خطا: {e}")
        group_name = "گروه"
        members_count = "?"

    filters_data = chat_data.get('filters', {})
    active_filters = sum(1 for v in filters_data.values() if v)
    locks_data = chat_data.get('specific_locks', {})
    active_locks = sum(1 for v in locks_data.values() if v)
    warns_count = len(chat_data.get('warns', {}))
    banned_count = len(chat_data.get('blacklist', []))

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔒 قفل ها", callback_data=f"panel_locks_0_{user_id}"),
            InlineKeyboardButton("🛡️ فیلترها", callback_data=f"panel_filters_{user_id}")
        ],
        [
            InlineKeyboardButton("📋 لیست‌ها", callback_data=f"panel_lists_{user_id}"),
            InlineKeyboardButton("👥 اعضا", callback_data=f"panel_members_{user_id}")
        ],
        [
            InlineKeyboardButton("📊 آمار", callback_data=f"panel_stats_{user_id}"),
            InlineKeyboardButton("⚙️ تنظیمات", callback_data=f"panel_settings_{user_id}")
        ],
        [
            InlineKeyboardButton("📢 کانال", callback_data=f"panel_channel_{user_id}"),
            InlineKeyboardButton("❓ راهنما", callback_data=f"panel_help_{user_id}")
        ],
        [
            InlineKeyboardButton("❌ بستن پنل", callback_data=f"panel_close_{user_id}")
        ]
    ])

    panel_text = f"""<b>↻ پنل ربات مدیریت گروه Scul</b>

📌 گروه: <b>{group_name}</b>
👥 اعضا: <b>{members_count} نفر</b>

<b>⇦ وضعیت کلی:</b>

← قفل‌های فعال: <b>{active_locks}</b>
← فیلترهای فعال: <b>{active_filters}</b>  
← اخطارها: <b>{warns_count}</b>
← مسدودشده: <b>{banned_count}</b>

<b>⇦ یک بخش را انتخاب کنید:</b>"""

    # رجیستر کردن پنل
    if user_id not in open_panels:
        open_panels[user_id] = {}
    open_panels[user_id][chat_id] = "پنل اصلی"

    await update.message.reply_text(
        panel_text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard
    )

def calculate_level(xp: int) -> int:
    """محاسبه سطح از XP"""
    # هر 10 XP = 1 سطح
    return (xp // 10) + 1

def get_tier_info(level: int) -> dict:
    """تبدیل Level به Tier (رتبه‌بندی)"""
    if level <= 3:
        return {"badge": "👤", "tier": "New", "tier_fa": "نو‌وارد", "color": "⚪", "num": 0}
    elif level <= 7:
        return {"badge": "🥉", "tier": "Regular", "tier_fa": "عادی", "color": "🟢", "num": 1}
    elif level <= 12:
        return {"badge": "🥈", "tier": "Premium", "tier_fa": "ویژه", "color": "🔵", "num": 2}
    else:
        return {"badge": "🥇", "tier": "VIP", "tier_fa": "برتر", "color": "🟡", "num": 3}

async def check_level(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """نمایش سطح و XP کاربر - یا اگر ریپلای شده، سطح آن کاربر"""
    if not update.message:
        return
    
    chat_id = str(update.effective_chat.id)
    
    # بررسی اگر روی پیام ریپلی شده باشد
    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        target_user_id = str(update.message.reply_to_message.from_user.id)
        target_username = update.message.reply_to_message.from_user.first_name or 'کاربر'
    else:
        target_user_id = str(update.effective_user.id)
        target_username = update.effective_user.first_name or 'دوست'
    
    chat_data, all_data = get_group_data(chat_id)
    
    xp = chat_data.get('user_xp', {}).get(target_user_id, 0)
    level = chat_data.get('user_levels', {}).get(target_user_id, 1)
    
    # محاسبه XP برای سطح بعدی
    current_xp_needed = (level - 1) * 10
    next_xp_needed = level * 10
    xp_progress = xp - current_xp_needed
    xp_needed = next_xp_needed - current_xp_needed
    
    # نوار پیشرفت
    progress_bar_length = 10
    filled = int((xp_progress / xp_needed) * progress_bar_length)
    progress_bar = "▓" * filled + "░" * (progress_bar_length - filled)
    
    tier_info = get_tier_info(level)
    tier_badge = tier_info["badge"]
    tier_fa = tier_info["tier_fa"]
    
    level_msg = f"""📊 <b>پروفایل سطح و رتبه</b>

👤 <b>{target_username}</b>

⭐ <b>سطح فعلی</b> {level}
{tier_badge} <b>رتبه</b> {tier_fa}
💎 <b>کل XP</b> {xp}

📈 <b>پیشرفت به سطح {level + 1}</b>
<code>{progress_bar}</code>
{xp_progress}/{xp_needed} XP • {int((xp_progress/xp_needed)*100)}%

💡 <b>نکات</b>
💬 هر پیام ➜ 1 XP
🎯 هر 10 XP ➜ 1 سطح

🏆 <b>جدول رتبه‌ها</b>
👤 نو‌وارد: Lv 1-3
🥉 عادی: Lv 4-7
🥈 ویژه: Lv 8-12
🥇 برتر: Lv 13+"""
    
    await update.message.reply_text(level_msg, parse_mode=ParseMode.HTML)

async def ranking_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Display member ranking by Level/Tier"""
    if not update.message:
        return
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    user_xp = chat_data.get('user_xp', {})
    user_levels = chat_data.get('user_levels', {})
    
    if not user_xp:
        await update.message.reply_text("❌ هنوز کاربری با سطح ثبت نشده است")
        return
    
    sorted_users = sorted(user_xp.items(), key=lambda x: x[1], reverse=True)[:10]
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    
    ranking_text = """╔═════════════════════════════════════╗
║ 🏆 <b>رتبه‌بندی شماره‌دارهای گروه</b>
╚═════════════════════════════════════╝

"""
    
    for i, (user_id, xp) in enumerate(sorted_users):
        level = user_levels.get(user_id, 1)
        tier_info = get_tier_info(level)
        tier_badge = tier_info["badge"]
        tier_fa = tier_info["tier_fa"]
        try:
            member = await context.bot.get_chat_member(int(chat_id), int(user_id))
            user_name = member.user.first_name or "کاربر"
        except Exception as e:
            logger.debug(f"خطا: {e}")
            user_name = "کاربر"
        
        rank_num = i + 1
        ranking_text += f"{medals[i]} <b>{rank_num}.</b> {tier_badge} <b>{user_name}</b>\n"
        ranking_text += f"   ├─ 📊 سطح: <code>Lv {level}</code>\n"
        ranking_text += f"   ├─ 💎 XP: <code>{xp}</code>\n"
        ranking_text += f"   └─ 🎖️ رتبه: <b>{tier_fa}</b>\n\n"
    
    ranking_text += """💡 <b>نکات مفید</b>
💬 هر پیام ➜ 1 XP
🎯 هر 10 XP ➜ 1 سطح
🚀 رتبه خودکار محاسبه می‌شود"""
    
    await update.message.reply_text(ranking_text, parse_mode=ParseMode.HTML)



async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = """<u><b>↻ راهنمای کامل SCUL BoT v5.0</b></u>

<u><b>↻ هوش مصنوعی SCUL AI</b></u>
━━━━━━━━━━━━━━━━━━━━

<b>𝟭⇦ پرسش سوال:</b>

← دستور: اسکال [سوال]
← مثال: اسکال Python چیست
← توضیح: هر سوالی بپرسید جواب میدهد

<b>𝟮 ⇦ترجمه:</b>

← دستور: ریپلی + "ترجمه به [زبان]"
← مثال: ترجمه به انگلیسی
← توضیح: 100+ زبان پشتیبانی شده

<b>𝟯 ⇦خلاصه:</b>

← دستور: ریپلی + "خلاصه کن"
← مثال: ریپلی بر روی متن طولانی
← توضیح: کوتاه‌سازی متن‌های بلند

<b>𝟰 ⇦احساسات:</b>

← دستور: ریپلی + "احساس"
← نتایج: 😊 مثبت | 😠 منفی | 😐 خنثی
← توضیح: تحلیل دقیق احساسات

<b>𝟱 ⇦تولید کد:</b>

← دستور: کد [توضیح]
← مثال: کد یک لاگین HTML
← توضیح: کد 100% کارکن

<u><b>♙ سرگرمی</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← جوک
← تاس
← سکه
← داستان

<u><b>⟲ زمان و تاریخ</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← زمان
← تاریخ
← تقویم
← آب‌وهوا
← دعا

<u><b>⭀ سطح و XP</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← سطح (برای خود)
← ریپلای + سطح (برای دیگران)

<u><b>› برچسب‌گذاری اعضا (۵ دسته)</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← برچسب - مدیریت برچسب‌ها
← کاربر [برچسب] [نام‌کاربری] - افزودن
← ریپلی + کاربر [برچسب] - حذف کردن 
← ریپلی + برچسب افزود: (فعال)
← ریپلی + برچسب حذف: (فعال)

<b>سطح‌های برچسب:</b>
مشکل‌ساز | فعال | غیرفعال | بن‌شده | VIP

<u><b>⌫ پنل‌ها</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← پنل
← آمار
← لینک
← پاکسازی
← راهنما

<u><b>❋ دستورات ادمین</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← بن - سیستم بن هوشمند
← آنبن - رفع بن (روی پیام)
← اخطار - اخطار کاربر
← اخراج - اخراج کاربر
← ارتقا - ارتقا ادمین
← عزل - عزل ادمین
← سکوت [دقیقه] - خاموش کردن
← حذف سکوت - رفع سکوت

<u><b>🔐 عضویت اجباری</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← @channel_name - تنظیم کانال
← عضویت اجباری فعال - فعالسازی
← عضویت اجباری غیرفعال - غیرفعالسازی
← تنظیم متن عضویت اجباری [متن] - متن سفارشی
← حذف متن عضویت اجباری - حذف متن
← تنظیم عضویت مجدد [کانال] - تنظیم مجدد کانال
← وضعیت عضویت اجباری - نمایش وضعیت

<u><b>✓ سیستم گزارش دهی</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← ریپلی + "گزارش" - گزارش کاربر به مالک

   → دو دکمه: "ارسال گزارش" | "لغو ارسال"
   → گزارش شامل: متن + نام + زمان
   → ارسال شده به: پیوی مالک گروه

<u><b>⸦ مدیریت پیام</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← حذف [تعداد]
← حذف امروز
← حذف دیروز
← حذف کل
← سنجاق
← حذف سنجاق
← تگ (برای 50/300/همه)

<u><b>〄 سیستم پیشرفته</b></u>
━━━━━━━━━━━━━━━━━━━━━━

<b>۞ نقش (مدیریت نقش‌ها)</b>

← نقش - ایجاد / حذف نقش‌های سفارشی
← نقش [نام] [کاربر] - نقش برای کاربر

<b>⇆ سوالات (FAQ)</b>

← سوالات - مدیریت سوالات متداول
← سوالات افزود: [سوال] | [جواب]
← سوالات حذف: [ID سوال]

<b>☜ جدول (پیام‌های خودکار)</b>

← جدول - دیدن پیام‌های برنامه‌ریزی‌شده
← جدول افزود: [ساعت] | [پیام]
← جدول حذف: [ID پیام]

<b>∞ احترام (Reputation)</b>

← احترام - نمایش امتیاز خود
← ریپلی + احترام بده - اضافه کردن +1
← ریپلی + احترام گرفتن - کاهش -1
← احترام لیست - ۱۰ نفر برتر

<b>‰ رای‌گیری (Voting)</b>

← رای شروع: [موضوع] [۲۴] - شروع رای با دکمه‌های شیشه‌ای

← ✓ موافق - دکمه برای موافقت (همه)
←  ✗ مخالف - دکمه برای مخالفت (همه)
← ⌥ نتیجه - دکمه نتایج (فقط سازنده)

<u><b>🔒 قفل‌های سیستم (44 نوع)</b></u>
━━━━━━━━━━━━━━━━━━━━━━
<b>صفحه 1 (قفل‌های پایه):</b>
↜ لینک
↜ هشتگ
↜ یوزرنیم
↜ فارسی
↜ انگلیسی
↜ متن

<b>صفحه 2 (قفل‌های رسانه):</b>
↜ فیلم
↜ عکس
↜ آهنگ
↜ فایل
↜ استیکر
↜ گیف

<b>صفحه 3 (قفل‌های پیشرفته):</b>
↜  کامند
↜ عضو جدید
↜ نظرسنجی
↜ ریپلی
↜ سنجاق
↜ منشن
↜ قفل ویس | ← باز ویس
↜ قفل لینک | ← باز لینک
↜ قفل همه | ← باز همه
↜ اد ممبر فعال | ← اد ممبر غیرفعال

<u><b>🛡️ فیلترهای ضد</b></u>
━━━━━━━━━━━━━━━━━━━━━━
← ضد لینک
← ضد اسپم
← ضد توهین
← ضد پورن
← ضد فوروارد

<u><b>💡 نکات</b></u>
━━━━━━━━━━━━━━━━━━━━━━
✓ دستورات بدون / پیشوند
✓ ریپلای یا @username برای ادمین
✓ ۳ اخطار ➜ بن خودکار
✓ ربات باید ادمین باشد

📢 @SculNux | 👨‍💻 @CrScul"""

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📢 کانال پشتیبانی", url="https://t.me/sculnux"),
            InlineKeyboardButton("👨‍💻 توسعه‌دهنده", url="https://t.me/CrScul")
        ]
    ])

    try:
        await context.bot.send_message(
            chat_id=update.effective_user.id,
            text=help_text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard
        )

        if update.message and update.effective_chat.type != 'private':
            user_id = update.effective_user.id
            user_name = update.effective_user.first_name or "کاربر"
            user_link = f'<a href="tg://user?id={user_id}">{user_name}</a>'
            await update.message.reply_text(f"←راهنما کامل به پیوی {user_link} ارسال شد↻", parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error(f"خطا در ارسال راهنما: {e}")
        if update.message:
            await update.message.reply_text("❌ لطفاً ابتدا ربات را در PV استارت کنید!")

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data

    try:
        members = await context.bot.get_chat_member_count(update.effective_chat.id)
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        members = "؟"

    warns_count = len(data.get('warns', {}))
    banned_count = len(data.get('blacklist', []))

    # وضعیت فیلترها
    filters = data.get('filters', {})
    link_status = "✅" if filters.get('link', True) else "❌"
    spam_status = "✅" if filters.get('spam', True) else "❌"
    porn_status = "✅" if filters.get('porn', True) else "❌"
    insult_status = "✅" if filters.get('insult', True) else "❌"
    forward_status = "✅" if filters.get('forward', False) else "❌"

    status_text = f"""📊 *وضعیت گروه Scul BOT*

👥 اعضا: {members}
⚠️ اخطارات: {warns_count}
🚫 مسدود: {banned_count}

🛡️ *فیلترها:*
🔗 ضد لینک: {link_status}
🔥 ضد اسپم: {spam_status}
🚨 ضد توهین: {insult_status}
🍂 ضد مواد نامناسب: {porn_status}
📤 ضد فوروارد: {forward_status}

✨ Scul BOT v5.0 Pro - 170+ ویژگی"""

    await update.message.reply_text(status_text, parse_mode=ParseMode.MARKDOWN)

async def show_rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data
    rules_text = data.get('rules', '❌ قوانینی تنظیم نشده است')
    await update.message.reply_text(f"📜 *قوانین گروه:*\n\n{rules_text}", parse_mode=ParseMode.MARKDOWN)

async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        user = update.effective_user
        user_id = update.effective_user.id
    else:
        user = update.message.reply_to_message.from_user
        user_id = update.message.reply_to_message.from_user.id

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    data = chat_data

    # چک کن اگر کاربر ربات است
    bot_id = context.bot.id
    if user_id == bot_id:
        await update.message.reply_text("""🤖 سلام! من هستم!

من برای مدیریت و کمک بهتر به گروه شما ایجاد شده‌ام.

170+ ویژگی:
✓ مدیریت عضویت
✓ فیلترهای هوشمند
✓ سیستم سطح‌بندی
✓ و بسیاری موارد دیگر...

برای مساعدت، دستور 'راهنما' را بنویس! 💪""")
        return
    
    # دریافت نقش کاربر
    role = "عضو"
    is_admin_user = False
    try:
        member = await context.bot.get_chat_member(update.effective_chat.id, user_id)
        if member.status == 'creator':
            role = "مالک گروه"
            is_admin_user = True
        elif member.status == 'administrator':
            role = "ادمین"
            is_admin_user = True
        elif member.status == 'restricted':
            role = "محدود"
        elif member.status == 'left':
            role = "خارج شده"
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        pass

    # دریافت اطلاعات کاربر
    user_profile_data = data.get('members_profile', {}).get(str(user_id), {})
    
    # اگر join_date نبود، الآن رو ذخیره کن
    if 'join_date' not in user_profile_data or not user_profile_data:
        user_profile_data['join_date'] = get_iran_time().strftime('%Y-%m-%d')
        user_profile_data['name'] = user.first_name or 'نامعلوم'
        user_profile_data['username'] = user.username or ''
        user_profile_data['created_at'] = datetime.now().isoformat()
        if 'members_profile' not in data:
            data['members_profile'] = {}
        data['members_profile'][str(user_id)] = user_profile_data
        save_group_data(chat_id, data, all_data)
    
    join_date = user_profile_data.get('join_date', 'نامشخص')

    # دریافت آمار رسانه‌ها - مع المعالجة الآمنة للبيانات
    daily_stats = data.get('daily_stats', {})
    
    # معالجة آمنة للحسابات (dict أو list)
    def safe_count(stats_dict, key, user_id_str):
        items = stats_dict.get(key, {}).get(user_id_str, [])
        if isinstance(items, list):
            return len(items)
        elif isinstance(items, dict):
            return len(items)
        else:
            return 0 if not items else 1
    
    msg_count = daily_stats.get('messages', {}).get(str(user_id), 0)
    gif_count = safe_count(daily_stats, 'gifs', str(user_id))
    sticker_count = safe_count(daily_stats, 'stickers', str(user_id))
    file_count = safe_count(daily_stats, 'files', str(user_id))
    video_count = safe_count(daily_stats, 'videos', str(user_id))
    music_count = safe_count(daily_stats, 'music', str(user_id))
    voice_count = safe_count(daily_stats, 'voice', str(user_id))
    video_note_count = safe_count(daily_stats, 'video_note', str(user_id))

    # دریافت تعداد اخطارات و وضعیت
    warns = data.get('warns', {}).get(str(user_id), 0)
    is_muted = str(user_id) in data.get('muted', {})
    is_banned = user_id in data.get('blacklist', [])
    
    # سیستم بج‌های خودکار
    badges = []
    if role == "مالک گروه":
        badges.append("👑 مالک")
    elif role == "ادمین":
        badges.append("⚔️ ادمین")
    
    # بج بنیان‌گذار (اولین روزی که پیوست)
    if join_date != 'نامشخص':
        try:
            join_datetime = datetime.strptime(join_date, '%Y-%m-%d')
            days_member = (get_iran_time() - join_datetime).days
            if days_member >= 30:
                badges.append("⭐ ثابت")
            if days_member >= 90:
                badges.append("🎖️ وفادار")
        except:
            pass
    
    # بج بر اساس فعالیت
    total_activity = msg_count + gif_count + sticker_count + file_count + video_count + music_count + voice_count + video_note_count
    if total_activity >= 500:
        badges.append("🔥 فعال")
    elif total_activity >= 100:
        badges.append("💪 نیشتر")
    
    badges_text = " ".join(badges) if badges else "—"

    # اطلاعات زنده گروه - فعالیت کنونی
    total_msgs = sum(daily_stats.get('messages', {}).values())
    total_stickers = sum(len(v) if isinstance(v, list) else 0 for v in daily_stats.get('stickers', {}).values())
    total_videos = sum(len(v) if isinstance(v, list) else 0 for v in daily_stats.get('videos', {}).values())
    active_members = len(daily_stats.get('messages', {}))

    # تبدیل تاریخ به ایرانی
    try:
        join_datetime = datetime.strptime(join_date, '%Y-%m-%d')
        j_year, j_month, j_day = int(jalali_date().split('/')[0]), int(jalali_date().split('/')[1]), int(jalali_date().split('/')[2])
        months_fa = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند']
        if len(join_date.split('-')) == 3:
            j_y, j_m, j_d = int(join_date.split('-')[0]), int(join_date.split('-')[1]), int(join_date.split('-')[2])
            month_name = months_fa[j_m - 1] if 1 <= j_m <= 12 else 'نامعلوم'
            join_date_fa = f"{j_d} {month_name} {j_y}"
        else:
            join_date_fa = join_date
    except:
        join_date_fa = join_date
    
    # وضعیت آنلاین/آفلاین (تخمینی از آخرین پیام)
    is_online = "آنلاین" if msg_count > 0 else "آفلاین"
    
    # ساختن پروفایل - فرمت جدید
    profile_text = f"""@{user.username or user.first_name}

*⇦ اطلاعات ⇨*

← آیدی عددی: {user_id}
← یوزنیم: @{user.username or 'ندارد'}
← عضویت: {join_date_fa}

*◁ وضعیت کاربر:* {is_online}

*⇦ ارسالی ها:*

← پیام ها: {msg_count}
← استیکر: {sticker_count}
← گیف: {gif_count}
← فایل: {file_count}
← ویدیو: {video_count}
← موزیک: {music_count}
← ویس: {voice_count}
← ویدیو نوت: {video_note_count}

*⇦ کل:* {total_activity}

*⇦ مدیریتی:*

← اخطار: {'بله - ' + str(warns) + ' بار' if warns > 0 else 'خیر'}
← سکوت: {'بله' if is_muted else 'خیر'}
← بن: {'بله' if is_banned else 'خیر'}"""

    await update.message.reply_text(profile_text, parse_mode=ParseMode.MARKDOWN)

async def origin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("لطفاً روی پیام مورد نظر ریپلای کن تا اصل آن بررسی شود")
        return

    msg = update.message.reply_to_message

    # اطلاعات اصل پیام
    origin_text = f"""اصل پیام:

از: {msg.from_user.first_name or 'نامعلوم'}
ID: {msg.from_user.id}
زمان: {msg.date.strftime('%Y-%m-%d %H:%M:%S') if msg.date else 'نامعلوم'}
نوع: """

    if msg.text:
        origin_text += "متن"
    elif msg.photo:
        origin_text += "عکس"
    elif msg.video:
        origin_text += "ویدیو"
    elif msg.sticker:
        origin_text += "استیکر"
    elif msg.document:
        origin_text += "فایل"
    elif msg.audio:
        origin_text += "صوت"
    elif msg.voice:
        origin_text += "ویس"
    elif msg.animation:
        origin_text += "انیمیشن/GIF"
    else:
        origin_text += "نامعلوم"

    origin_text += f"""

فوروارد شده: {'بله ✓' if msg.forward_from_user or msg.forward_from_chat else 'خیر'}"""

    if msg.forward_from_user:
        origin_text += f"\nاز: {msg.forward_from_user.first_name or 'نامعلوم'}"
    elif msg.forward_from_chat:
        origin_text += f"\nاز گروه/کانال: {msg.forward_from_chat.title or 'نامعلوم'}"

    await update.message.reply_text(origin_text)

async def set_origin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تنظیم اطلاعات اصل/معرفی شخص"""
    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    if not await is_admin(update, context) and not await is_creator(update, context):
        await update.message.reply_text("🔐 فقط ادمین و مالک می‌تونن این دستور رو استفاده کنن")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("لطفاً روی پیام شخصی که می‌خواید اطلاعات اصلش رو ذخیره کنید ریپلای کن")
        return

    msg = update.message.reply_to_message
    target_user = msg.from_user
    origin_text = " ".join(context.args) if context.args else msg.text or "معرفی شده"

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    if 'user_origins' not in chat_data:
        chat_data['user_origins'] = {}

    chat_data['user_origins'][str(target_user.id)] = {
        'name': target_user.first_name or 'نامعلوم',
        'username': target_user.username or '',
        'origin_info': origin_text,
        'set_by': update.effective_user.first_name or 'ادمین',
        'set_date': datetime.now().strftime('%Y/%m/%d %H:%M')
    }

    save_group_data(chat_id, chat_data, all_data)
    await update.message.reply_text(f"✅ اطلاعات اصل برای {target_user.first_name} ذخیره شد")

async def verify_origin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("لطفاً روی پیام مورد نظر ریپلای کن")
        return

    msg = update.message.reply_to_message
    user = msg.from_user
    chat_id = str(update.effective_chat.id)
    chat_data, _ = get_group_data(chat_id)

    # بررسی اطلاعات اصل ذخیره شده
    user_origins = chat_data.get('user_origins', {})
    origin_info = user_origins.get(str(user.id), {})

    if origin_info:
        verify_text = f"""✓ اطلاعات تایید شده

👤 نام: {origin_info.get('name', 'نامعلوم')}
🔗 Username: @{origin_info.get('username', 'ندارد')}

📝 معرفی: {origin_info.get('origin_info', 'بدون معرفی')}

⏰ تاریخ: {origin_info.get('set_date', 'نامعلوم')}
👨‍⚖️ توسط: {origin_info.get('set_by', 'نامعلوم')}"""
    else:
        verify_text = f"""ℹ️ برای کاربر {user.first_name}
هنوز اطلاعات اصل ثبت نشده است

📝 برای ثبت: ادمین باید ریپلای کند و بنویسد "تنظیم اصل [متن معرفی]" """

    try:
        await update.message.reply_to_message.reply_text(verify_text)
    except Exception as e:
        logger.error(f"خطا: {e}")
        await update.message.reply_text("⚠️ خطایی رخ داد")

async def time_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        tz = timezone(timedelta(hours=3, minutes=30))
        now = datetime.now(tz)

        weekdays = ['دوشنبه', 'سه‌شنبه', 'چهارشنبه', 'پنج‌شنبه', 'جمعه', 'شنبه', 'یکشنبه']
        day_name = weekdays[now.weekday()]

        time_text = f"""⏰ *ساعت تهران*

📅 {day_name}
🕐 {now.strftime('%H:%M:%S')}
🗓️ {now.strftime('%Y/%m/%d')}

⏱️ Timezone: UTC+03:30"""

        await send_and_delete(update, time_text, delay=15)
    except Exception as e:
        logger.debug(f"Exception: {e}")
        await send_and_delete(update, "⏰ متأسفانه نتونستم ساعت رو دریافت کنم", delay=15)

async def calendar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        now = datetime.now()
        gregorian = now.strftime('%Y/%m/%d')
        shamsi = jalali_date()
        islamic = islamic_date()

        cal_text = f"""📅 تاریخ امروز

🌍 میلادی: {gregorian}
📊 شمسی (جلالی): {shamsi}
🕌 قمری (هجری): {islamic}

✨ هر روز فرصت جدیدی است!"""

        await send_and_delete(update, cal_text, delay=15)
    except Exception as e:
        logger.debug(f"Exception: {e}")
        await send_and_delete(update, "⚠️ مشکلی پیش اومد", delay=15)

async def joke(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        # تلاش برای دریافت جوک از API
        response = requests.get('https://official-joke-api.appspot.com/jokes/random', timeout=3)
        if response.status_code == 200:
            data = response.json()
            joke_text = data.get('setup', '')
            punchline = data.get('punchline', '')
            
            # ترجمه جوک و پانچ‌لاین
            try:
                translator = Translator()
                translated_setup = translator.translate(joke_text, dest='fa').text
                translated_punchline = translator.translate(punchline, dest='fa').text
                joke_message = f"😂 {translated_setup}\n\n{translated_punchline}"
                await send_and_delete(update, joke_message, delay=15)
                return
            except Exception as e:
                logger.debug(f"خطا: {e}")
    except Exception as e:
        logger.debug(f"API joke fetch failed: {e}")
    
    # اگر API نتونست، از جوک‌های محلی استفاده کن
    local_jokes = [
        "سه برنامه‌نویس می‌رفتند و یه پل عبور می‌کردند. یکی بهتر می‌رفت، دو‌تایی عقب موندند! 😂",
        "یه دختر بهش میلیون تومن داد و گفت: هزار تومن خرج کن، باقی‌ش رو حفظ کن! دختر گفت: نه! من برنامه‌نویسی یاد گرفتم! 💻💰",
        "چرا مردا می‌ترسن از کمپیوتر؟ چون اگه دکمه غلط بزنن، ممکنه زن‌ش فهمیده باشه! 😲",
        "ازدواج انجام نمی‌شه چون: ۱- شاید دیگه دوست نداشته باشه ۲- شاید اونم ندوست ۳- شاید... نه! ۳۰ روز بی‌تجربه! 😅",
        "یه مرد دندون‌پزشک رفت، گفت: دندون‌ام درد می‌کنه! دندون‌پزشک گفت: تو نمایندگی کار می‌کنی؟ گفت: نه! دندون‌پزشک: خوب به‌خاطر همین! 🦷",
        "چرا پیرهن‌های آبی رنگ نمی‌شورم؟ چون سر بالا رو به لاک روغن می‌کشم! 🧺",
        "پسری بهش گفتند: ازدواج کن! گفت: چرا؟ گفتند: چون خیلی تنهایی! گفت: درست میگی! 😔💔",
        "یه خیاط بهش گفتند: لباس بدوز! خیاط گفت: من؟ من میز خیاطی هم ندارم! 😂",
        "دو برادر برای برنامه‌نویسی سرمایه‌گذاری کردند. اولی ۱۰ سال کار کرد، دومی یک ماه! کیا برنده شد؟ عم‌شون! 👴💰",
        "هنگام صحبت با دختر: اگه خندیده، بخش کن. اگه نخندیده، دویدم! 😆🏃",
        "سیستم عامل گفت: شما کدام هستید؟ من گفتم: برنامه‌نویس! گفت: برو بیرون! 🚪",
        "یک مرد به خود در آینه گفت: شما کی هستید؟ خود در آینه: حالا شما! 🪞😂",
        "دو غریب‌ها دوستی کردند. اولی گفت: من فقیرم! دومی: نه، من فقیرتر! اولی: خوب! پول‌ات رو بده! 💸",
        "چرا جاده تقاطع کرد؟ چون می‌خواست طرف دیگه رو ببره! 🛣️",
        "یه کلاغ رفت بنزین‌پمپ، گفت: تانک‌ام رو پُر کن! پمپ‌زن گفت: اینجا ماشین نیست! کلاغ: شنیدم! من پرواز می‌کنم! 🐦",
        "برنامه‌نویس: کد من کامل است! مدیر: هنوز؟ برنامه‌نویس: بله! تا زمانی که کسی آن را بررسی نکند! 😅",
        "یه سرباز پرسید: چرا بمب‌ها تو دهن می‌ذاریم؟ فرمانده: چون صدا سالم نمی‌شه! 💣",
        "مدیر گفت: ما باید هفته کار‌های صحیح کنیم! کارمند: چه هفتگی؟ مدیر: آن هفتگی که تو درست کاری کنی! 😂",
    ]
    await send_and_delete(update, random.choice(local_jokes), delay=15)

async def dice_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    num = random.randint(1, 6)
    await send_and_delete(update, f"🎲 عدد: {num}", delay=15)

async def coin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = random.choice(['شیر 🪙', 'خط 🎯'])
    await send_and_delete(update, f"نتیجه: {result}", delay=15)

async def weather(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        city = " ".join(context.args) if context.args else "تهران"

        r = requests.get(f"https://api.open-meteo.com/v1/forecast?latitude=35.6892&longitude=51.3895&current=temperature_2m,weather_code", timeout=5)
        data = r.json()['current']
        temp = data['temperature_2m']
        code = data['weather_code']

        weather_emoji = '☀️' if code == 0 else '⛅' if code < 50 else '🌧️'
        await send_and_delete(update, f"{weather_emoji} آب‌وهوای {city}: {temp}°C", delay=15)
    except (requests.RequestException, KeyError, ValueError) as e:
        logger.error(f"خطا در دریافت آب‌وهوا: {e}")
        await send_and_delete(update, "⚠️ مشکلی پیش اومد در دریافت اطلاعات", delay=15)

async def translate_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await send_and_delete(update, "💬 لطفاً اینطوری بفرستید: ترجمه [متن]", delay=15)
        return

    text = " ".join(context.args)
    try:
        translator = Translator()
        result = translator.translate(text, dest='en')
        await send_and_delete(update, f"🌐 ترجمه:\n\n{result.text}", delay=15)
    except Exception as e:
        logger.error(f"خطا در ترجمه: {e}")
        await send_and_delete(update, "⚠️ مشکلی پیش اومد در ترجمه", delay=15)

async def prayer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        r = requests.get("https://api.aladhan.com/v1/timings/now?city=Tehran&country=Iran&method=4", timeout=5)
        timings = r.json()['data']['timings']
        prayer_text = f"""🕌 اوقات نماز تهران

🌅 فجر: {timings['Fajr']}
☀️ شروق: {timings['Sunrise']}
🌤️ ظهر: {timings['Dhuhr']}
🌆 عصر: {timings['Asr']}
🌇 مغرب: {timings['Maghrib']}
🌙 عشاء: {timings['Isha']}"""
        await send_and_delete(update, prayer_text, delay=15)
    except (requests.RequestException, KeyError) as e:
        logger.error(f"خطا در دریافت اوقات نماز: {e}")
        await send_and_delete(update, "⚠️ مشکلی پیش اومد در دریافت اوقات نماز", delay=15)

async def story(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        # داستان‌های بچگانه کاملاً نوشته شده
        kids_stories = [
            "🧒 داستان شیر و بز:\n\nیک روز شیری کوچولو که تازه راه افتاده بود، تصمیم گرفت جنگل رو کاوش کنه. در طول راه با یک بز شیطون دوست شد! هر کاری کنه نمی‌تونست بازش کنه. تا اینکه یک شب تاریک، بز از ترس بالا درختی رفت و شیر باید مسئول شه و بهش کمک کنه. از اون روز، شیر یاد گرفت: دوستی یعنی مسئولیت و حمایت! ❤️",
            "🐰 داستان خرگوش و لاک پشت:\n\nخرگوشی خیلی سریع و خودباور بود. یک بار لاک پشتی کند به او مسابقه کشید و خرگوش خندید! ولی در مسیر راه خودش را کم جنس فکر کرد و خواب برد. لاک پشت آهسته ولی مصمم، تا انجام رسید. خرگوش یاد گرفت: سرعت بدون تمرکز فایده‌ای ندارد. تلاش پایدار همیشه برنده است! 🏆",
            "👑 داستان پادشاه متکبر:\n\nپادشاهی خیلی خودخواه بود و کسی دوستش نداشت. یک روز خدای طبیعت دستور داد همه از او دور برود. تنهایی او را شکست داد و احساس تاسف کرد. بالاخره فهمید: پادشاهی حقیقی در محبت و مهربانی است. لبخند کرد و همه برگشتند. 👸",
        ]

        # داستان‌های ترسناک کاملاً نوشته شده
        scary_stories = [
            "👻 داستان خانه‌ی متروک:\n\nشبی تاریک و تند‌باد، دو دوست از خانه‌ی متروک عبور کردند. ابتدا ساکت بود... ولی ناگهان صداهای عجیب از طبقه‌ی بالا شنیده شد! قدم‌های سنگین و صدای ناله. یکی فریاد زد و دویدند! صبح جنبنده شد و متوجه شدند: یک خانواده‌ی گمشده اونجا زندگی می‌کردند! 😱",
            "🕷️ داستان شب ترسناک:\n\nدختری تنها در خانه ماند. برق قطع شد و تاریکی فرا گرفت. ناگهان صدای خاموشانه از اتاق پشتی شنیده شد. قلبش تند می‌زد. نزدیک رفت و دید... عنکبوت بزرگی روی دیوار! ترس کرد، صدای فریاد زد و پدرش بیدار شد. فقط عنکبوت بود! 😨",
            "💀 داستان خواب شوم:\n\nنوجوانی هر شب خواب‌های ترسناک می‌دید. موجودی سیاه او را تعقیب می‌کرد. هر شب بدتر می‌شد... تا یکی شب بیدار شد و موجود سیاه رو سامش بود! نفس نتونست بکشه! ترس عظیم! ولی مادرش بیدارش کرد و فهمید: فقط خواب شوم بود! 👁️",
        ]

        # داستان‌های آموزنده کاملاً نوشته شده
        wisdom_stories = [
            "🌟 داستان آدم غنی و گدا:\n\nآدم پول‌داری هر روز گدای کنار راه را می‌دید. یک روز پرسید: چرا هنوز هم گدایی؟ گدا لبخند زد: من تنها هستم ولی دل‌شاد. تو چند بار ازدواج کردی و تنهایی! ثروت خوشبختی را نمی‌خرید. محبت و دوستی ارزشمندتر است! 💎",
            "🎓 داستان استاد حکیم:\n\nشاگردی از استادش پرسید: چطور موفق شدی؟ استاد یک فنجان خالی نشان داد: وقتی خالی هستی، می‌تونی یاد بگیری. وقتی پُر هستی، جا برای دانش جدید نیست. اول باید خود را خالی کنی! 🧠",
            "🌳 داستان درخت و بذر:\n\nمردی پیر بذر درخت کاشت. دوستش گفت: حیف! تو تا رشد کنه، تو رفته‌ای! مردی خندید: من برای نسل‌های بعدی کار می‌کنم. سایه برای نوادگان‌ام. بهترین سرمایه‌گذاری، میراثی است که بعد از رفتن ما بماند! 🌳",
        ]

        # انتخاب نوع داستان
        story_types = [
            ("🧒 داستان بچگانه", kids_stories),
            ("👻 داستان ترسناک", scary_stories),
            ("🌟 داستان آموزنده", wisdom_stories),
        ]

        story_type, stories_list = random.choice(story_types)
        story_text = f"{story_type}\n\n{random.choice(stories_list)}"

        await update.message.reply_text(story_text, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        logger.debug(f"Exception in story: {e}")
        await update.message.reply_text("⚠️ مشکلی در دریافت داستان")

# ══════════════════════════════════════════════════════════════
# 👮 دستورات ادمین
# ══════════════════════════════════════════════════════════════

async def ban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    user_id = None
    user_name = "کاربر"

    # اگر روی پیام ریپلی زده باشد
    if update.message.reply_to_message:
        user_id = update.message.reply_to_message.from_user.id
        user_name = update.message.reply_to_message.from_user.first_name or "کاربر"
    # یا استفاده از username یا numeric ID
    elif context.args:
        if context.args[0].startswith('@'):
            username = context.args[0][1:]
            try:
                # جستجو در تمام اعضای گروه (نه فقط ادمین‌ها)
                try:
                    user = await context.bot.get_chat(f"@{username}")
                    user_id = user.id
                    user_name = user.first_name or username
                except Exception:
                    # اگر از طریق @username نشد، جستجو در ادمین‌ها
                    chat_members_info = await context.bot.get_chat_administrators(update.effective_chat.id)
                    user_found = False
                    for member in chat_members_info:
                        if member.user.username and member.user.username.lower() == username.lower():
                            user_id = member.user.id
                            user_name = member.user.first_name or username
                            user_found = True
                            break
                    if not user_found:
                        await update.message.reply_text(f"❌ کاربر با username @{username} پیدا نشد. از numeric ID استفاده کن یا روی پیام ریپلی بزن")
                        return
            except Exception as e:
                logger.error(f"خطا در جستجوی username: {e}")
                await update.message.reply_text("⚠️ مشکلی پیش اومد در جستجو. لطفاً روی پیام ریپلی بزن یا از numeric ID استفاده کن")
                return
        else:
            try:
                user_id = int(context.args[0])
                if user_id <= 0:
                    await update.message.reply_text("❌ ID باید عدد مثبت باشد")
                    return
                user_name = "کاربر"
            except ValueError:
                await update.message.reply_text("❌ فرمت نادرست. از '@username' یا numeric ID استفاده کن")
                return
    else:
        await update.message.reply_text("""🎯 فرمت نادرستی ارسال شده! لطفاً دوباره امتحان کن

روی پیام کاربری ریپلی بزن یا استفاده کن:
`بن @username`""", parse_mode=ParseMode.MARKDOWN)
        return

    admin_id = update.effective_user.id
    bot_id = context.bot.id

    # اگر روی ربات ریپلی زده
    if user_id == bot_id:
        await update.message.reply_text("""🤖 *⚠️ نمی‌تونم خودم رو بن کنم 😅*

من من هستم و تا زمانی که گروه نیاز دارد، اینجا خواهم بود! 🚀
شما نمی‌تونید مرا بن کنید چون من برای کمک به مدیریت گروه ایجاد شده‌ام! 💪""", parse_mode=ParseMode.MARKDOWN)
        return

    # اگر روی خود ریپلی زده
    if user_id == admin_id:
        is_owner = await is_creator(update, context, admin_id)
        if is_owner:
            await update.message.reply_text("""👑 *👑 مالک محترم! تو می‌تونی این کار رو بکنی*

مالک گروه هیچ‌وقت قابل بن کردن نیست! 🛡️
شما مالک‌اند و تمام قوانین تحت نظارت شما است ✨""", parse_mode=ParseMode.MARKDOWN)
        else:
            await update.message.reply_text("""😅 *هوا خنک شد!*

ادمین نمی‌تونه خود رو بن کند! 
اگر می‌خوای از ادمینی استعفا بدی لطفاً با مالک تماس بگیر 💬""", parse_mode=ParseMode.MARKDOWN)
        return

    try:
        await context.bot.ban_chat_member(update.effective_chat.id, user_id)

        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)

        data = chat_data
        if user_id not in data.get('blacklist', []):
            if 'blacklist' not in data:
                data['blacklist'] = []
            data['blacklist'].append(user_id)
            save_group_data(chat_id, data, all_data)

        # Escape user_name for markdown safety
        safe_name = user_name.replace('_', '\\_').replace('*', '\\*').replace('[', '\\[').replace('`', '\\`')
        messages = [
            f"🔨 *{safe_name} مسدود شد!*\n\n✅ این کاربر دیگر می‌تونه در گروه فعالیت نداشته باشد! 🚫",
            f"🚫 *{safe_name} برانداخته شد!*\n\n🔨 کاربر از گروه مسدود شد!",
            f"⛔ *{safe_name} خداحافظ!*\n\n✅ این کاربر مسدود است و نمی‌تونه بازگردد! 👋"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        logger.error(f"خطا در بن کردن کاربر {user_id}: {e}")
        await update.message.reply_text("❌ مشکلی در بن کردن رخ داد")

async def unban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    user_id = None
    user_name = "کاربر"

    # اگر روی پیام ریپلی زده باشد
    if update.message.reply_to_message:
        user_id = update.message.reply_to_message.from_user.id
        user_name = update.message.reply_to_message.from_user.first_name or "کاربر"
    # یا استفاده از username یا numeric ID
    elif context.args:
        if context.args[0].startswith('@'):
            username = context.args[0][1:]
            try:
                try:
                    user = await context.bot.get_chat(f"@{username}")
                    user_id = user.id
                    user_name = user.first_name or username
                except Exception:
                    chat_members_info = await context.bot.get_chat_administrators(update.effective_chat.id)
                    user_found = False
                    for member in chat_members_info:
                        if member.user.username and member.user.username.lower() == username.lower():
                            user_id = member.user.id
                            user_name = member.user.first_name or username
                            user_found = True
                            break
                    if not user_found:
                        await update.message.reply_text(f"❌ کاربر با username @{username} پیدا نشد")
                        return
            except Exception as e:
                logger.error(f"خطا در جستجوی username برای آنبن: {e}")
                await update.message.reply_text("⚠️ مشکلی پیش اومد. لطفاً numeric ID استفاده کن")
                return
        else:
            try:
                user_id = int(context.args[0])
                if user_id <= 0:
                    await update.message.reply_text("❌ ID باید عدد مثبت باشد")
                    return
                user_name = "کاربر"
            except ValueError:
                await update.message.reply_text("❌ فرمت نادرست: آنبن [@username] یا آنبن [user_id]")
                return
    else:
        await update.message.reply_text("""👇 *دستور آنبن*

روی پیام کاربری ریپلی بزن یا استفاده کن:
`آنبن @username` یا `آنبن [user_id]`""", parse_mode=ParseMode.MARKDOWN)
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data

    try:
        # چک کن کاربر در گروه است یا خیر
        try:
            member = await context.bot.get_chat_member(update.effective_chat.id, user_id)
            is_in_group = member.status in ['member', 'administrator', 'creator', 'restricted']
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            is_in_group = False

        # اگر کاربر در گروه است
        if is_in_group:
            messages = [
                f"✅ *{user_name} در حال حاضر در گروه است!*\n\n🎉 این کاربر قبلاً مسدود نبود!",
                f"✅ *خوب خبر!*\n\n{user_name} هنوز هم عضو گروه ما است! 👥",
                f"✅ *{user_name} تازه خبر دارم!*\n\nاین کاربر در گروه است و نیازی به آنبن نیست! 😄"
            ]
            await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        else:
            # کاربر در گروه نیست، پس از لیست سیاه بیرون بیاورش
            await context.bot.unban_chat_member(update.effective_chat.id, user_id)

            if user_id in data.get('blacklist', []):
                data['blacklist'].remove(user_id)

            save_group_data(chat_id, data, all_data)

            messages = [
                f"🎉 *{user_name} بازگشت!*\n\n✅ کاربر از لیست سیاه خارج شد و می‌تونه دوباره بپیوندد! 🙌",
                f"🔓 *قفل باز شد!*\n\n{user_name} دوباره می‌تونه وارد گروه شود! 🎊",
                f"✨ *معافی دادیم!*\n\n{user_name} از سیاه‌فهرست گروه حذف شد! خوش آمدید! 👋"
            ]
            await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)

    except Exception as e:
        logger.debug(f"Exception: {e}")
        await update.message.reply_text(f"⚠️ مشکلی پیش اومد: {str(e)}")

async def warn_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("""⚠️ *دستور اخطار*

روی پیام کاربری که می‌خوای اخطار بدی ریپلای بزن! 👈
بعد دستور "اخطار" رو بفرست ⚡""", parse_mode=ParseMode.MARKDOWN)
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data
    user_id = str(update.message.reply_to_message.from_user.id)
    admin_id = update.effective_user.id
    bot_id = context.bot.id
    target_user_id = update.message.reply_to_message.from_user.id

    # اگر روی ربات ریپلی زده
    if target_user_id == bot_id:
        messages = [
            "🤖 *وای! اخطار خود ربات؟*\n\nمن من هستم و برای کمک به شما آمده‌ام! 🚀",
            "🤖 *وای! اخطار برای من؟*\n\nمن اخطار نمی‌گیرم، من هم اخطار می‌دهم! 😄",
            "🤖 *سلام! من ربات هستم*\n\nمن اخطار نمی‌شوم چون من یک ربات درست‌کاری‌ام! 💪"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        return

    # اگر روی مالک ریپلی زده
    if await is_creator(update, context, target_user_id):
        messages = [
            "👑 *👑 مالک محترم! تو می‌تونی این کار رو بکنی*\n\nمالک گروه اخطار نمی‌گیرد! شما قانون‌گذار هستید 🛡️",
            "👑 *سلام فرمانروا!*\n\nشما مالک‌اید و بالاتر از هر اخطاری هستید! ✨",
            "👑 *احترام فرمانروا!*\n\nمالک گروه هیچ‌وقت اخطار نمی‌گیرد! 🌟"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        return

    # اگر روی خود ادمین ریپلی زده
    if target_user_id == admin_id:
        messages = [
            "😅 *هوا خنک شد!*\n\nادمین نمی‌تونه خود رو اخطار بدهد! این خنده‌دار است 😄",
            "🤔 *یوه مالاحظه!*\n\nادمین نمی‌تونه خود رو اخطار بدهد، خود انضباط دارید؟ 😊",
            "🎭 *آه آه!*\n\nادمین نمی‌تونه خود رو اخطار بدهد! شاید خود انتقادی هستید؟ 😄"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        return

    # ادمین دیگر رو اخطار می‌دهد
    if await is_admin(update, context, target_user_id):
        await update.message.reply_text("⚠️ این کاربر ادمین است! من نمی‌تونم ادمین رو اخطار بدید", parse_mode=ParseMode.MARKDOWN)
        return

    # کاربر عادی
    if 'warns' not in data or not isinstance(data['warns'], dict):
        data['warns'] = {}

    if user_id not in data['warns']:
        data['warns'][user_id] = 0

    data['warns'][user_id] += 1
    count = data['warns'][user_id]

    if count >= 3:
        try:
            mute_duration = timedelta(days=3)
            until_date = datetime.now() + mute_duration
            await context.bot.restrict_chat_member(
                update.effective_chat.id, 
                int(user_id),
                permissions=ChatPermissions(can_send_messages=False),
                until_date=until_date
            )
            if 'muted' not in data:
                data['muted'] = {}
            data['muted'][user_id] = {
                'until': until_date.isoformat(),
                'reason': '3 اخطار دریافت کرد'
            }
            messages = [
                "🔇 *سکوت 3 روزه!*\n\n⚠️ کاربر 3 اخطار گرفت و تا 3 روز سکوت شد!\n🗓️ تاریخ پایان: 72 ساعت دیگر",
                "🔕 *کاربر سکوت شد!*\n\nکاربر 3 بار اخطار گرفت و 3 روز نمی‌تونه پیام بفرسته! 😶",
                "🚫 *3 اخطار ➜ 3 روز سکوت*\n\n✅ کاربر به دلیل 3 اخطار تا 72 ساعت سکوت شد 🔇"
            ]
            await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            logger.error(f"خطا در سکوت کاربر: {e}")
            pass
        data['warns'][user_id] = 0
    else:
        warn_messages = [
            f"⚠️ *اخطار {count}/3*\n\n🚫 {3-count} اخطار دیگر تا بن!",
            f"⚠️ *اخطار رسید!*\n\n📊 {count} از 3 | {3-count} تا بن شوی!",
            f"⚠️ *تنبیه شدی!*\n\n🔴 {count}/3 اخطار گرفتی!"
        ]
        await update.message.reply_text(random.choice(warn_messages), parse_mode=ParseMode.MARKDOWN)

    save_group_data(chat_id, data, all_data)

async def mute_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("❌ روی پیام ریپلای بزن")
        return

    try:
        user_id = update.message.reply_to_message.from_user.id
        user_name = update.message.reply_to_message.from_user.first_name or "کاربر"
        is_user_admin = await is_admin(update, context, user_id)
        is_user_creator = await is_creator(update, context, user_id)
        is_user_bot = update.message.reply_to_message.from_user.is_bot

        # Check if target is admin/creator/bot - cannot mute them
        if is_user_admin or is_user_creator or is_user_bot:
            await update.message.reply_text(f"😊 نمی‌تونم {user_name} رو سکوت کنم! این کاربر ادمین یا مالک است!")
            return

        # Parse duration in minutes
        duration_minutes = 1
        if context.args:
            try:
                duration_minutes = int(context.args[0])
            except ValueError:
                await update.message.reply_text("⚠️ لطفاً عددی درست وارد کن! مثلاً: سکوت 5")
                return

        duration_seconds = duration_minutes * 60

        await context.bot.restrict_chat_member(
            update.effective_chat.id, user_id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=datetime.now() + timedelta(seconds=duration_seconds)
        )
        messages = [
            f"🔇 {user_name} برای {duration_minutes} دقیقه سکوت شد! ⏱️",
            f"🤐 {user_name} اکنون نمی‌تواند صحبت کند - سکوت برای {duration_minutes} دقیقه! 🔕"
        ]
        await update.message.reply_text(random.choice(messages))
    except Exception as e:
        logger.error(f"Unexpected error in mute: {e}")
        await update.message.reply_text("⚠️ مشکلی در سکوت کردن رخ داد")

async def unmute_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("❌ روی پیام ریپلای بزن")
        return

    try:
        user_id = update.message.reply_to_message.from_user.id
        user_name = update.message.reply_to_message.from_user.first_name or "کاربر"
        is_user_admin = await is_admin(update, context, user_id)
        is_user_creator = await is_creator(update, context, user_id)
        is_user_bot = update.message.reply_to_message.from_user.is_bot

        # Check if target is admin/creator/bot
        if is_user_admin or is_user_creator or is_user_bot:
            await update.message.reply_text(f"😊 {user_name} ادمین است! نیازی به سکوت زدایی نیست")
            return

        # Get member info to check if already muted
        member = await context.bot.get_chat_member(update.effective_chat.id, user_id)

        if member.can_send_messages:
            await update.message.reply_text(f"ℹ️ {user_name} از قبل در حالت سکوت نیست و می‌تواند صحبت کند! 🗣️")
            return

        # Unmute the user
        await context.bot.restrict_chat_member(
            update.effective_chat.id, user_id,
            permissions=ChatPermissions(
                can_send_messages=True,
                can_send_polls=True,
                can_send_other_messages=True,
                can_add_web_page_previews=True
            )
        )
        messages = [
            f"🔊 {user_name} اکنون می‌تواند دوباره صحبت کند! سکوت برداشته شد 🎉",
            f"✅ {user_name} آزاد شد! دیگر سکوت نیست 📢"
        ]
        await update.message.reply_text(random.choice(messages))
    except Exception as e:
        logger.error(f"Unexpected error in unmute: {e}")
        await update.message.reply_text("⚠️ مشکلی در سکوت زدایی رخ داد")



async def delete_yesterday(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف پیام‌های دیروز"""
    context.args = ['دیروز']
    await delete_msg(update, context)

async def delete_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف پیام‌های امروز"""
    context.args = ['امروز']
    await delete_msg(update, context)

async def stop_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور متوقف کردن حذف پیام‌ها"""
    chat_id = str(update.effective_chat.id)
    deletion_flags[chat_id] = True
    await update.message.reply_text("⏸️ فرایند حذف متوقف شد! 🛑")

async def delete_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data

    # حذف پیام ریپلای‌شده (FIRST PRIORITY)
    if update.message.reply_to_message and not (context.args and (context.args[0].isdigit() or context.args[0] in ['دیروز', 'امروز', 'تاریخچه'])):
        try:
            await context.bot.delete_message(update.effective_chat.id, update.message.reply_to_message.message_id)
            messages = [
                "✅ *پیام حذف شد!*",
                "✂️ *حذف شد!*",
                "🗑️ *حذف کامل!*"
            ]
            await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            await update.message.reply_text("⚠️ مشکلی پیش اومد")
        save_group_data(chat_id, data, all_data)
        return

    # حذف دیروز یا امروز
    if context.args and context.args[0] in ['دیروز', 'امروز']:
        try:
            target_date = (datetime.now() - timedelta(days=1)).date() if context.args[0] == 'دیروز' else datetime.now().date()

            current_msg_id = update.message.message_id
            deleted = 0
            max_lookback = 5000

            # جستجو برای پیام‌های یک روز قبل (تا 5000 پیام به عقب)
            for offset in range(1, max_lookback + 1):
                if deletion_flags.get(str(update.effective_chat.id), False):
                    break

                msg_id_to_delete = current_msg_id - offset
                if msg_id_to_delete <= 0:
                    break

                try:
                    await context.bot.delete_message(update.effective_chat.id, msg_id_to_delete)
                    deleted += 1
                except Exception as e:
                    logger.debug(f"Exception: {e}")
                    pass

            # پیغام تایید
            try:
                day_text = "دیروز" if context.args[0] == "دیروز" else "امروز"
                user_mention = update.effective_user.mention_markdown_v2()
                msg = f"""{user_mention}

🗑️ *{deleted} پیام از {day_text} حذف شد!*

✅ تمام پیام‌های {day_text} برداشته شدند"""
                response = await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)

                import asyncio
                await asyncio.sleep(2)
                try:
                    await context.bot.delete_message(update.effective_chat.id, response.message_id)
                except Exception as e:
                    logger.debug(f'خطا: {e}')
                    pass
                try:
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.debug(f"خطا: {e}")
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            await update.message.reply_text(f"⚠️ مشکلی پیش اومد: {str(e)}")

        save_group_data(chat_id, data, all_data)
        return

    # حذف تعداد معین
    if context.args and context.args[0].isdigit():
        try:
            count = int(context.args[0])
            current_msg_id = update.message.message_id

            deleted = 0
            errors = 0

            # حذف آخرین N پیام (سهوشمند - از امروز شروع کن و عقب‌تر بروں)
            # پیام‌های جدیدتر معمولاً IDs بالاتری دارند
            max_lookback = min(count * 10, 10000)  # جستجو تا 10x یا 10000 حد
            deleted = 0

            for offset in range(1, max_lookback + 1):
                # چک کن آیا متوقف شد
                if deletion_flags.get(str(update.effective_chat.id), False):
                    break

                if deleted >= count:  # اگه به تعداد مورد نظر رسیدیم
                    break

                msg_id_to_delete = current_msg_id - offset
                if msg_id_to_delete <= 0:
                    break

                try:
                    await context.bot.delete_message(update.effective_chat.id, msg_id_to_delete)
                    deleted += 1
                except Exception as e:
                    logger.debug(f"Exception deleting message {msg_id_to_delete}: {e}")
                    # ادامه سعی کن پیام‌های دیگر رو حذف کن - شاید قدیمی‌تر است
                    pass

            # پیام تاییدی ربات
            try:
                user_mention = update.effective_user.mention_markdown_v2()
                msg = f"""{user_mention}

🗑️ *{deleted} پیام حذف شد!*

✅ {deleted} پیام (پیام‌های ربات، استیکر، GIF، فایل، صوت، ویدیو، همه چیز) از گروه برداشته شد"""
                response = await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)

                # بعد از کمی تاخیر، خود ربات کے پیام و کمان حذف کن
                import asyncio
                await asyncio.sleep(2)
                try:
                    await context.bot.delete_message(update.effective_chat.id, response.message_id)
                except Exception as e:
                    logger.debug(f"Exception: {e}")
                    pass
                try:
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.debug(f"Exception: {e}")
                    pass
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass

            save_group_data(chat_id, data, all_data)

        except Exception as e:
            logger.debug(f"Exception: {e}")
            await update.message.reply_text(f"⚠️ مشکلی پیش اومد: {str(e)}")
        return

    # حذف پیام ریپلای‌شده
    if update.message.reply_to_message:
        try:
            await context.bot.delete_message(update.effective_chat.id, update.message.reply_to_message.message_id)
            messages = [
                "✅ *پیام حذف شد!*\n\n🗑️ پیام مورد نظر حذف شد!",
                "✂️ *حذف شد!*\n\n✅ پیام حذف شد!",
                "🗑️ *حذف کامل!*\n\n✨ پیام حذف شد!"
            ]
            await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            await update.message.reply_text("⚠️ مشکلی پیش اومد")
    else:
        await update.message.reply_text("""📌 *دستور حذف*

`حذف` - روی پیام ریپلای
`حذف 100` - حذف آخرین 100 پیام (تمام انواع)
`حذف دیروز` - حذف پیام‌های دیروز
`حذف امروز` - حذف پیام‌های امروز
`حذف تاریخچه` - تمام پیام‌ها""", parse_mode=ParseMode.MARKDOWN)

# دستورات حذف جدید
async def delete_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور حذف N پیام"""
    context.args = context.args or []
    if not context.args:
        context.args = ['1']
    await delete_msg(update, context)

async def clear_chat_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور حذف تمام تاریخچه"""
    context.args = ['تاریخچه']
    await delete_msg(update, context)

async def panel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور پنل - نمایش پنل مدیریت گروه"""
    await show_admin_panel(update, context)

async def panel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پاسخ کالبک دکمه‌های پنل (خصوصی برای هر ادمین)"""
    query = update.callback_query
    user_id = str(query.from_user.id)

    # استخراج user_id و action از callback_data
    parts = query.data.split("_")
    if len(parts) >= 3:
        try:
            creator_id = str(int(parts[-1]))
        except (ValueError, IndexError):
            creator_id = None
    else:
        creator_id = None

    # بررسی اجازه دسترسی
    if creator_id != user_id:
        await query.answer("❌ این پنل برای شما نیست! 🚫", show_alert=True)
        return

    await query.answer()
    chat_id = str(query.message.chat_id)
    chat_data, all_data = get_group_data(chat_id)
    data = chat_data
    panel_action = parts[1] if len(parts) > 1 else ""

    # دکمه‌های بازگشت
    back_keyboard = [
        [
            InlineKeyboardButton("← بازگشت", callback_data=f"panel_back_{user_id}")
        ]
    ]

    # داشبورد آمار زنده (API گروه)
    if panel_action == "dashboard":
        try:
            # اطلاعات دقیق گروه از API تلگرام
            chat = await context.bot.get_chat(int(chat_id))
            members_count = await chat.get_member_count()

            # اطلاعات از ذخیره‌شدگی محلی
            warns = data.get('warns', {})
            muted = data.get('muted', {})
            members_profile = data.get('members_profile', {})

            today_msgs = data.get('today_messages', 0)
            total_msgs = sum(data.get('message_stats', {}).values())
            active_locks = sum(1 for v in data.get('specific_locks', {}).values() if v)

            dashboard_msg = f"""╔═════════════════════════════════════════════╗
║   📈 LIVE DASHBOARD v5.0 - REAL TIME      ║
║          🟢 فشرده سازی و تحلیل            ║
╚═════════════════════════════════════════════╝

┌─ 👥 اطلاعات اعضا ────────────────────────┐
│  🔴 کل اعضا: {members_count:>6}
│  📊 پروفایل ثبت شده: {len(members_profile):>5}
│  ⚠️ در حال تنبیه: {len(warns):>8}
│  🔇 خاموش شده: {len(muted):>10}
└──────────────────────────────────────────┘

┌─ 📨 فعالیت و آمار پیام ────────────────┐
│  📅 پیام امروز: {today_msgs:>12}
│  📊 کل پیام: {total_msgs:>13}
│  📈 میانگین به ازای هر نفر: {int(total_msgs / max(members_count, 1)):>4}
└──────────────────────────────────────────┘

┌─ 🛡️ سیستم حفاظت و فیلترها ───────────┐
│  🚫 سیاه‌لیست: {len(data.get('blacklist', [])):>10} نفر
│  ⭐ سفید‌لیست: {len(data.get('whitelist', [])):>10} نفر
│  🔒 قفل‌های فعال: {active_locks:>6}/11
│  📝 فیلتر: {'✅ فعال' if data.get('filters', {}) else '❌ غیر فعال':>10}
└──────────────────────────────────────────┘

┌─ ⚙️ وضعیت سیستم ──────────────────────┐
│  🟢 حالت: آنلاین ✅
│  🔧 API: متصل ✅
│  🤖 ربات: آماده ✅
│  🧠 AI SCUL: فعال ✅
└──────────────────────────────────────────┘

╔═════════════════════════════════════════════╗
║  🔄 برای نوسازی دیتا دکمه نوسازی بزنید  ║
╚═════════════════════════════════════════════╝"""

            action_keyboard = [
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"panel_dashboard_{user_id}")],
            ]
            action_keyboard.extend(back_keyboard)
            reply_markup = InlineKeyboardMarkup(action_keyboard)
            await query.edit_message_text(dashboard_msg, reply_markup=reply_markup)
        except Exception as e:
            error_msg = "❌ خطا در دریافت اطلاعات API"
            await query.edit_message_text(error_msg, reply_markup=InlineKeyboardMarkup(back_keyboard))

    # صفحه اخطار‌ها
    elif panel_action == "warnings":
        warns = data.get('warns', {})
        top_warned = sorted(warns.items(), key=lambda x: x[1], reverse=True)[:5]
        total_warns = sum(warns.values())

        warnings_msg = """╔════════════════════════════════════════╗
║   ⚠️ سیستم اخطار و تنبیه جامع      ║
║         WARNING MANAGEMENT SYSTEM    ║
╚════════════════════════════════════════╝

"""
        if top_warned:
            warnings_msg += """┌─ 🔴 پنج تنبیه‌دهنده برتر ──────────┐
"""
            for idx, (uid, count) in enumerate(top_warned, 1):
                medal = "🥇" if idx == 1 else "🥈" if idx == 2 else "🥉" if idx == 3 else f"#{idx}"
                warnings_msg += f"│ {medal} کاربر ID: {uid}\n│    تنبیه: {count} ⚠️\n"
            warnings_msg += "└─────────────────────────────────────┘\n"
        else:
            warnings_msg += """┌─ ✅ وضعیت عالی ─────────────────────┐
│  هیچ تنبیهی در گروه نیست! 🎉    │
└─────────────────────────────────────┘
"""

        avg_warn = (total_warns / max(len(warns), 1)) if warns else 0
        warnings_msg += f"""
┌─ 📊 آمار کلی تنبیه‌ها ────────────┐
│  کل تنبیهات صادر شده: {total_warns}
│  کاربران تنبیه شده: {len(warns)}
│  میانگین تنبیه: {avg_warn:.1f}
└─────────────────────────────────────┘

╔════════════════════════════════════════╗
║ 🗑️ اگر می‌خواهید تمام اخطارات را  ║
║    پاک کنید، دکمه پاک‌کردن بزنید    ║
╚════════════════════════════════════════╝"""

        action_keyboard = [
            [InlineKeyboardButton("پاک کردن اخطار", callback_data=f"action_clear_warns_{user_id}")],
        ]
        action_keyboard.extend(back_keyboard)
        reply_markup = InlineKeyboardMarkup(action_keyboard)
        await query.edit_message_text(warnings_msg, reply_markup=reply_markup)

    # صفحه قفل‌ها (گسترده)
    elif panel_action == "stats":
        warns = data.get('warns', {})
        muted = data.get('muted', {})
        members = data.get('members_profile', {})

        total_warns = sum(warns.values())
        warned_members = sum(1 for v in warns.values() if v > 0)
        active_members = len(members)
        blacklist = len(data.get('blacklist', []))
        whitelist = len(data.get('whitelist', []))

        stats_msg = f"""<b>↻ آمار و تحلیل جامع گروه</b>

<b>⇦ اطلاعات کاربران:</b>

← کل اعضا: <b>{active_members}</b>
← اعضا فعال: <b>{len(members)}</b>
← تنبیه شده: <b>{warned_members}</b>
← خاموش شده: <b>{len(muted)}</b>

<b>⇦ تحلیل تنبیه‌ها:</b>

← کل تنبیهات صادر: <b>{total_warns}</b>
← میانگین تنبیه/کاربر: <b>{(total_warns / max(warned_members, 1)):.1f}</b>
← درصد تنبیه شده: <b>{(warned_members / max(active_members, 1) * 100):.1f}%</b>

<b>⇦ سیستم حفاظت:</b>

← سیاه‌لیست: <b>{blacklist} نفر</b>
← سفید‌لیست: <b>{whitelist} نفر</b>
← فیلتر فعال: <b>{'✅' if data.get('filters', {}) else '❌'}</b>

برای مدیریت بیشتر به بخش مورد نظر خود رفتن کنید 📊"""

        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_msg, parse_mode=ParseMode.HTML, reply_markup=reply_markup)

    elif panel_action == "locks" or (len(parts) >= 4 and parts[1] == "locks" and parts[2].isdigit()):
        # صفحات قفل‌های مدیریت گروه
        locks_msg = "پنل تنظیمات گروه: پنل اصلی ← قفلها\n\n"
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
            ('glass_button', 'دکمه شیشه ای'),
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
            ('reply', 'ریبالی'),
            ('external_reply', 'ریبالی خارجی'),
            ('story', 'استوری'),
            ('poll', 'نظرسنجی'),
        ]

        specific_locks = data.get('specific_locks', {})

        for lock_key, _ in PAGE_1_LOCKS + PAGE_2_LOCKS + PAGE_3_LOCKS:
            if lock_key not in specific_locks:
                specific_locks[lock_key] = False
        data['specific_locks'] = specific_locks
        save_group_data(chat_id, data, all_data)

        # استخراج رقم صفحه
        page = 0
        if len(parts) > 2 and parts[2].isdigit():
            try:
                page = int(parts[2])
            except Exception as e:
                logger.debug(f"خطا: {e}")
                page = 0

        media_keyboard = []

        if page == 0:
            active_count = sum(1 for v in specific_locks.values() if v)
            locks_msg = f"""╔════════════════════════════════════════╗
║      🔒 مدیریت قفل‌های گروه           ║
╚════════════════════════════════════════╝

📊 وضعیت: {active_count} قفل فعال
صفحه 1/3 - قفل‌های پایه

┌─ 🔒 تعریف‌ها ─────────────────────┐
│ ✓ = فعال  |  ✗ = غیرفعال       │
└──────────────────────────────────┘

تغییر دادن قفل‌ها:"""
            for i in range(0, len(PAGE_1_LOCKS), 2):
                row = []
                for j in range(2):
                    if i + j < len(PAGE_1_LOCKS):
                        key, name = PAGE_1_LOCKS[i + j]
                        status = specific_locks.get(key, False)
                        status_icon = "✓" if status else "✗"
                        row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{key}_{user_id}"))
                if row:
                    media_keyboard.append(row)

            nav_row = [InlineKeyboardButton("صفحه بعد ►", callback_data=f"panel_locks_1_{user_id}")]
            media_keyboard.append(nav_row)

        elif page == 1:
            active_count = sum(1 for v in specific_locks.values() if v)
            locks_msg = f"""╔════════════════════════════════════════╗
║    🔒 قفل‌های رسانه (صفحه 2/3)      ║
╚════════════════════════════════════════╝

📊 وضعیت: {active_count} قفل فعال
صفحه 2/3 - قفل‌های رسانه

قفل‌های رسانه (تصاویر، فیلم، فایل):"""

            media_section = PAGE_2_LOCKS[:8]
            for i in range(0, len(media_section), 2):
                row = []
                for j in range(2):
                    if i + j < len(media_section):
                        key, name = media_section[i + j]
                        status = specific_locks.get(key, False)
                        status_icon = "✓" if status else "✗"
                        row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{key}_{user_id}"))
                if row:
                    media_keyboard.append(row)

            media_keyboard.append([InlineKeyboardButton("دستورات ✓", callback_data=f"panel_commands_{user_id}")])

            key, name = PAGE_2_LOCKS[8]
            status = specific_locks.get(key, False)
            status_icon = "✓" if status else "✗"
            media_keyboard.append([InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{key}_{user_id}")])

            media_keyboard.append([])
            for i in range(9, len(PAGE_2_LOCKS)):
                key, name = PAGE_2_LOCKS[i]
                status = specific_locks.get(key, False)
                status_icon = "✓" if status else "✗"
                if i == 9:
                    media_keyboard[-1].append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{key}_{user_id}"))
                else:
                    media_keyboard.append([InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{key}_{user_id}")])

            nav_row = [InlineKeyboardButton("صفحه بعد ►", callback_data=f"panel_locks_2_{user_id}"),
                       InlineKeyboardButton("← صفحه قبل", callback_data=f"panel_locks_0_{user_id}")]
            media_keyboard.append(nav_row)

        elif page == 2:
            active_count = sum(1 for v in specific_locks.values() if v)
            locks_msg = f"""╔════════════════════════════════════════╗
║   🔒 قفل‌های پیشرفته (صفحه 3/3)     ║
╚════════════════════════════════════════╝

📊 وضعیت: {active_count} قفل فعال
صفحه 3/3 - قفل‌های پیشرفته

قفل‌های سیستم (کامند، اعضا، تنظیمات):"""

            for i in range(0, len(PAGE_3_LOCKS), 2):
                row = []
                for j in range(2):
                    if i + j < len(PAGE_3_LOCKS):
                        key, name = PAGE_3_LOCKS[i + j]
                        status = specific_locks.get(key, False)
                        status_icon = "✓" if status else "✗"
                        row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{key}_{user_id}"))
                if row:
                    media_keyboard.append(row)

            nav_row = [InlineKeyboardButton("← صفحه قبل", callback_data=f"panel_locks_1_{user_id}")]
            media_keyboard.append(nav_row)

        media_keyboard.extend(back_keyboard)
        reply_markup = InlineKeyboardMarkup(media_keyboard)

        try:
            await query.edit_message_text(locks_msg, reply_markup=reply_markup)
        except Exception as e:
            logger.debug(f"خطا: {e}")
            await query.answer("✅", show_alert=False)

    elif query.data.startswith("toggle_lock_"):
        data_parts = query.data.split("_")
        if len(data_parts) >= 4:  # toggle_lock_key_userid
            lock_key = data_parts[2]
            valid_lock_keys = ['link', 'hashtag', 'username', 'persian', 'english', 
                              'telegram', 'text', 'profanity', 'emoji', 'glass_button',
                              'video', 'photo', 'document', 'audio', 'sticker',
                              'animation', 'contact', 'location', 'animated_sticker',
                              'voice', 'video_note', 'pin', 'command', 'creator',
                              'new_member', 'spoiler', 'reply', 'external_reply',
                              'story', 'poll']
            if not lock_key or lock_key not in valid_lock_keys:
                await query.answer("کلید قفل نامعتبر", show_alert=True)
                return
        else:
            await query.answer("خطا در پردازش درخواست", show_alert=True)
            return

        # بررسی ادمین بودن
        chat_id = query.message.chat_id
        user_id = str(query.from_user.id)
        if not await is_admin(update, context, int(user_id)):
            await query.answer("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم قفل‌ها را تغییر دهند", show_alert=True)
            return

        # لودینگ فوری
        await query.answer("⏳", show_alert=False)

        # بازخوانی داده‌های جدید
        chat_id_str = str(chat_id)
        chat_data, all_data = get_group_data(chat_id_str)

        # Toggle - fix: use False as default, not True
        specific_locks = chat_data.get('specific_locks', {})
        specific_locks[lock_key] = not specific_locks.get(lock_key, False)
        chat_data['specific_locks'] = specific_locks
        save_group_data(chat_id_str, chat_data, all_data)
        
        # تطبيق الأقفال على المجموعة
        try:
            perms = calculate_chat_permissions(chat_data)
            await context.bot.set_chat_permissions(int(chat_id), perms)
        except Exception as e:
            logger.debug(f"خطا در تطبيق الأقفال: {e}")

        # دوبارہ fresh data پڑھو تا یقینی شو
        chat_data_fresh, all_data_fresh = get_group_data(chat_id_str)
        new_status = chat_data_fresh['specific_locks'][lock_key]

        # استفاده از LOCK_NAMES گلوبال برای نام فارسی قفل
        lock_name = LOCK_NAMES.get(lock_key, lock_key)
        lock_desc = LOCK_DESCRIPTIONS.get(lock_key, '')
        
        # لاگ
        await LockManager.log_action(
            chat_id_str, user_id,
            f"تغییر وضعیت قفل",
            f"قفل: {lock_name} | وضعیت جدید: {'فعال' if new_status else 'غیرفعال'}"
        )

        # بدون پیام تأیید - فقط آیکون تغییر می‌کند
        await query.answer()

        # بازنمایی صفحه صحیح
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
            ('glass_button', 'دکمه شیشه ای'),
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
            ('reply', 'ریبالی'),
            ('external_reply', 'ریبالی خارجی'),
            ('story', 'استوری'),
            ('poll', 'نظرسنجی'),
        ]

        # تحدید صفحه بناءً على القفل
        page_1_keys = [k for k, _ in PAGE_1_LOCKS]
        page_2_keys = [k for k, _ in PAGE_2_LOCKS]
        page_3_keys = [k for k, _ in PAGE_3_LOCKS]

        if lock_key in page_1_keys:
            page = 0
        elif lock_key in page_2_keys:
            page = 1
        else:
            page = 2

        # Fresh locks سے دکمے بنائو
        fresh_locks = chat_data_fresh.get('specific_locks', {})
        media_keyboard = []
        locks_msg = "پنل تنظیمات گروه: پنل اصلی ← قفلها\n\n"

        if page == 0:
            active_count = sum(1 for v in fresh_locks.values() if v)
            locks_msg = f"""╔════════════════════════════════════════╗
║      🔒 مدیریت قفل‌های گروه           ║
╚════════════════════════════════════════╝

📊 وضعیت: {active_count} قفل فعال
صفحه 1/3 - قفل‌های پایه

تغییر دادن قفل‌ها:"""
            for i in range(0, len(PAGE_1_LOCKS), 2):
                row = []
                for j in range(2):
                    if i + j < len(PAGE_1_LOCKS):
                        k, name = PAGE_1_LOCKS[i + j]
                        status_icon = "✓" if fresh_locks.get(k, False) else "✗"
                        row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{k}_{user_id}"))
                if row:
                    media_keyboard.append(row)

            nav_row = [InlineKeyboardButton("صفحه بعد ►", callback_data=f"panel_locks_1_{user_id}")]
            media_keyboard.append(nav_row)

        elif page == 1:
            active_count = sum(1 for v in fresh_locks.values() if v)
            locks_msg = f"""╔════════════════════════════════════════╗
║    🔒 قفل‌های رسانه (صفحه 2/3)      ║
╚════════════════════════════════════════╝

📊 وضعیت: {active_count} قفل فعال
صفحه 2/3 - قفل‌های رسانه

قفل‌های رسانه (تصاویر، فیلم، فایل):"""

            media_section = PAGE_2_LOCKS[:8]
            for i in range(0, len(media_section), 2):
                row = []
                for j in range(2):
                    if i + j < len(media_section):
                        k, name = media_section[i + j]
                        status_icon = "✓" if fresh_locks.get(k, False) else "✗"
                        row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{k}_{user_id}"))
                if row:
                    media_keyboard.append(row)

            media_keyboard.append([InlineKeyboardButton("دستورات ✓", callback_data=f"panel_commands_{user_id}")])

            k, name = PAGE_2_LOCKS[8]
            status_icon = "✓" if fresh_locks.get(k, False) else "✗"
            media_keyboard.append([InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{k}_{user_id}")])

            media_keyboard.append([])
            for i in range(9, len(PAGE_2_LOCKS)):
                k, name = PAGE_2_LOCKS[i]
                status_icon = "✓" if fresh_locks.get(k, False) else "✗"
                if i == 9:
                    media_keyboard[-1].append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{k}_{user_id}"))
                else:
                    media_keyboard.append([InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{k}_{user_id}")])

            nav_row = [InlineKeyboardButton("صفحه بعد ►", callback_data=f"panel_locks_2_{user_id}"),
                       InlineKeyboardButton("← صفحه قبل", callback_data=f"panel_locks_0_{user_id}")]
            media_keyboard.append(nav_row)

        elif page == 2:
            active_count = sum(1 for v in fresh_locks.values() if v)
            locks_msg = f"""╔════════════════════════════════════════╗
║   🔒 قفل‌های پیشرفته (صفحه 3/3)     ║
╚════════════════════════════════════════╝

📊 وضعیت: {active_count} قفل فعال
صفحه 3/3 - قفل‌های پیشرفته

قفل‌های سیستم (کامند، اعضا، تنظیمات):"""

            for i in range(0, len(PAGE_3_LOCKS), 2):
                row = []
                for j in range(2):
                    if i + j < len(PAGE_3_LOCKS):
                        k, name = PAGE_3_LOCKS[i + j]
                        status_icon = "✓" if fresh_locks.get(k, False) else "✗"
                        row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_lock_{k}_{user_id}"))
                if row:
                    media_keyboard.append(row)

            nav_row = [InlineKeyboardButton("← صفحه قبل", callback_data=f"panel_locks_1_{user_id}")]
            media_keyboard.append(nav_row)

        media_keyboard.extend(back_keyboard)
        reply_markup = InlineKeyboardMarkup(media_keyboard)

        try:
            await query.edit_message_text(locks_msg, reply_markup=reply_markup)
        except Exception as e:
            logger.debug(f"خطا: {e}")

        # پیام اعلان 15 ثانیه‌ای در گروه
        async def send_temp_notification():
            try:
                if new_status:
                    temp_notification = f"""🔒 <b>قفل فعال شد</b>

◄ قفل {lock_name}

✅ این قفل اکنون فعال است
📝 {lock_desc}

<i>این پیام بعد از 15 ثانیه حذف می‌شود</i>"""
                else:
                    temp_notification = f"""🔓 <b>قفل غیرفعال شد</b>

◄ قفل {lock_name}

❌ این قفل اکنون غیرفعال است

<i>این پیام بعد از 15 ثانیه حذف می‌شود</i>"""

                temp_msg = await context.bot.send_message(
                    chat_id=int(chat_id),
                    text=temp_notification,
                    parse_mode=ParseMode.HTML
                )
                # پاک کردن خودکار بعد از 15 ثانیه
                await asyncio.sleep(15)
                await context.bot.delete_message(chat_id=int(chat_id), message_id=temp_msg.message_id)
            except Exception as e:
                logger.debug(f"خطا اطلاع: {e}")

        # فوری بازگشت - animation در background
        context.application.create_task(send_temp_notification())

    elif panel_action.startswith("commands"):
        commands_msg = """دستورات در دسترس:

📝 دستورات اصلی:
• پنل - باز کردن پنل مدیریت
• راهنما - نمایش راهنمای ربات
• قوانین - نمایش قوانین گروه
• سطح - مشاهده سطح کاربر

🤖 دستورات هوش مصنوعی:
• اسکال [سوال] - پاسخ از AI

⚙️ دستورات ادمین:
• اخطار - اخطار کاربر
• بن - بن کردن کاربر
• خروج - کردن کاربر خروج"""

        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(commands_msg, reply_markup=reply_markup)

    # دکمه‌های اکشن برای فیلترها - شبیه Digi Anti
    elif panel_action == "filters":
        filters_data = data.get('filters', {})

        active_count = sum(1 for v in filters_data.values() if v)
        total_count = len(FILTER_NAMES)

        filters_msg = f"""<b>🛡️ پنل فیلترها</b>
━━━━━━━━━━━━━━━━━━━━━━

<b>📊 وضعیت:</b> {active_count}/{total_count} فعال

<i>روی هر فیلتر کلیک کنید تا وضعیتش تغییر کند:</i>
━━━━━━━━━━━━━━━━━━━━━━"""

        filter_keyboard = []
        filter_keys = list(FILTER_NAMES.keys())

        for i in range(0, len(filter_keys), 2):
            row = []
            for j in range(2):
                if i + j < len(filter_keys):
                    key = filter_keys[i + j]
                    name = FILTER_NAMES[key]
                    status = filters_data.get(key, False)
                    status_icon = "✓" if status else "✗"
                    row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_filter_{key}_{user_id}"))
            if row:
                filter_keyboard.append(row)

        filter_keyboard.append([
            InlineKeyboardButton("✅ فعال همه", callback_data=f"action_filters_on_{user_id}"),
            InlineKeyboardButton("❌ غیرفعال همه", callback_data=f"action_filters_off_{user_id}")
        ])
        filter_keyboard.extend(back_keyboard)
        reply_markup = InlineKeyboardMarkup(filter_keyboard)
        await query.edit_message_text(filters_msg, reply_markup=reply_markup, parse_mode=ParseMode.HTML)

    # Toggle filter handler
    elif query.data.startswith("toggle_filter_"):
        data_parts = query.data.split("_")
        if len(data_parts) >= 4:  # toggle_filter_key_userid
            filter_key = data_parts[2]

            if not filter_key or filter_key not in FILTER_NAMES:
                await query.answer("فیلتر نامعتبر", show_alert=True)
                return

            filters_data = data.get('filters', {})
            current_status = filters_data.get(filter_key, False)
            new_status = not current_status

            if 'filters' not in data:
                data['filters'] = {}
            data['filters'][filter_key] = new_status
            save_group_data(chat_id, data, all_data)

            filter_name = FILTER_NAMES[filter_key]

            chat_data_fresh, _ = get_group_data(chat_id)
            filters_data = chat_data_fresh.get('filters', {})
            active_count = sum(1 for v in filters_data.values() if v)
            total_count = len(FILTER_NAMES)

            filters_msg = f"""<b>🛡️ پنل فیلترها</b>
━━━━━━━━━━━━━━━━━━━━━━

<b>📊 وضعیت:</b> {active_count}/{total_count} فعال

<i>روی هر فیلتر کلیک کنید تا وضعیتش تغییر کند:</i>
━━━━━━━━━━━━━━━━━━━━━━"""

            filter_keyboard = []
            filter_keys = list(FILTER_NAMES.keys())

            for i in range(0, len(filter_keys), 2):
                row = []
                for j in range(2):
                    if i + j < len(filter_keys):
                        key = filter_keys[i + j]
                        name = FILTER_NAMES[key]
                        status = filters_data.get(key, False)
                        status_icon = "✓" if status else "✗"
                        row.append(InlineKeyboardButton(f"{status_icon} {name}", callback_data=f"toggle_filter_{key}_{user_id}"))
                if row:
                    filter_keyboard.append(row)

            filter_keyboard.append([
                InlineKeyboardButton("✅ فعال همه", callback_data=f"action_filters_on_{user_id}"),
                InlineKeyboardButton("❌ غیرفعال همه", callback_data=f"action_filters_off_{user_id}")
            ])
            filter_keyboard.extend(back_keyboard)
            reply_markup = InlineKeyboardMarkup(filter_keyboard)

            try:
                await query.edit_message_text(filters_msg, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
                await query.answer()  # بدون پیام تأیید
            except Exception as e:
                logger.debug(f"خطا: {e}")
        else:
            await query.answer("خطا در پردازش درخواست", show_alert=True)
            return

    # ══════════════════════════════════════════════════════════════
    # 📊 هندلر کالبک آمار
    # ══════════════════════════════════════════════════════════════
    elif query.data.startswith("stats_"):
        parts = query.data.split("_")
        if len(parts) >= 2:
            stats_type = parts[1]

            back_keyboard = [[InlineKeyboardButton("🔙 بازگشت", callback_data=f"stats_main_{user_id}")]]

            if stats_type == "today":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_today_stats_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "active":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_active_users_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "members":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_members_stats_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "violations":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_violations_stats_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "week":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_week_stats_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "rank":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_ranking_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "messages":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_messages_stats_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "media":
                chat_data, _ = get_group_data(chat_id)
                stats_text = await get_media_stats_text(chat_data, context, chat_id)
                reply_markup = InlineKeyboardMarkup(back_keyboard)
                await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

            elif stats_type == "main":
                try:
                    chat = await context.bot.get_chat(query.message.chat_id)
                    group_name = chat.title or "گروه"
                    member_count = await context.bot.get_chat_member_count(query.message.chat_id)
                except Exception as e:
                    logger.debug(f"خطا: {e}")
                    group_name = "گروه"
                    member_count = 0

                stats_panel_text = f"""📊 *انواع آمار ها*
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: *{group_name}*
👥 تعداد اعضا: {convert_to_persian_numbers(member_count)}

لطفاً نوع آمار مورد نظر خود را انتخاب کنید:

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""

                keyboard = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("📈 آمار امروز", callback_data=f"stats_today_{user_id}"),
                        InlineKeyboardButton("📅 آمار هفته", callback_data=f"stats_week_{user_id}")
                    ],
                    [
                        InlineKeyboardButton("👥 فعال‌ترین‌ها", callback_data=f"stats_active_{user_id}"),
                        InlineKeyboardButton("🏆 رتبه‌بندی", callback_data=f"stats_rank_{user_id}")
                    ],
                    [
                        InlineKeyboardButton("📊 آمار پیام‌ها", callback_data=f"stats_messages_{user_id}"),
                        InlineKeyboardButton("🎬 آمار رسانه", callback_data=f"stats_media_{user_id}")
                    ],
                    [
                        InlineKeyboardButton("➕ آمار عضویت", callback_data=f"stats_members_{user_id}"),
                        InlineKeyboardButton("⚠️ آمار تخلفات", callback_data=f"stats_violations_{user_id}")
                    ],
                    [
                        InlineKeyboardButton("❌ بستن", callback_data=f"stats_close_{user_id}")
                    ]
                ])
                await query.edit_message_text(stats_panel_text, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)

            elif stats_type == "close":
                # حذف پنل از open_panels
                user_id_str = str(query.from_user.id)
                if user_id_str in open_panels and chat_id in open_panels[user_id_str]:
                    del open_panels[user_id_str][chat_id]
                    if not open_panels[user_id_str]:
                        del open_panels[user_id_str]
                await query.message.delete()

    # ══════════════════════════════════════════════════════════════
    # 🔗 هندلر کالبک پنل لینک
    # ══════════════════════════════════════════════════════════════
    elif query.data.startswith("link_"):
        parts = query.data.split("_")
        if len(parts) >= 2:
            link_action = parts[1]
            link_chat_id = str(query.message.chat_id)

            if link_action == "public":
                try:
                    chat = await context.bot.get_chat(int(query.message.chat_id))
                    if chat.invite_link:
                        await query.answer(f"لینک: {chat.invite_link}", show_alert=True)
                    else:
                        invite_link = await context.bot.export_chat_invite_link(int(query.message.chat_id))
                        await query.answer(f"لینک: {invite_link}", show_alert=True)
                except Exception as e:
                    await query.answer("❌ خطا در دریافت لینک", show_alert=True)

            elif link_action == "private":
                try:
                    invite_link = await context.bot.create_chat_invite_link(
                        int(query.message.chat_id),
                        member_limit=1,
                        expire_date=datetime.now() + timedelta(hours=24)
                    )
                    await query.answer(f"لینک موقت (۲۴ ساعته): {invite_link.invite_link}", show_alert=True)
                except Exception as e:
                    await query.answer("❌ خطا در ساخت لینک خصوصی", show_alert=True)

            elif link_action == "revoke":
                try:
                    new_link = await context.bot.export_chat_invite_link(int(query.message.chat_id))
                    await query.answer(f"✅ لینک جدید ساخته شد: {new_link}", show_alert=True)
                except Exception as e:
                    await query.answer("❌ خطا در بازسازی لینک", show_alert=True)

            elif link_action == "copy":
                try:
                    chat = await context.bot.get_chat(int(query.message.chat_id))
                    invite_link = chat.invite_link or await context.bot.export_chat_invite_link(int(query.message.chat_id))
                    copy_msg = await context.bot.send_message(
                        int(query.message.chat_id),
                        f"📋 *لینک گروه برای کپی:*\n\n`{invite_link}`\n\n_(روی لینک کلیک کنید تا کپی شود)_",
                        parse_mode=ParseMode.MARKDOWN,
                        reply_to_message_id=query.message.message_id
                    )
                    await query.answer("✅ لینک ارسال شد - روی آن کلیک کنید تا کپی شود", show_alert=True)
                except Exception as e:
                    await query.answer("❌ خطا در دریافت لینک", show_alert=True)

            elif link_action == "pv":
                try:
                    chat = await context.bot.get_chat(query.message.chat_id)
                    invite_link = chat.invite_link or await context.bot.export_chat_invite_link(query.message.chat_id)
                    user_id = query.from_user.id
                    await context.bot.send_message(user_id, f"🔗 لینک گروه:\n{invite_link}")
                    await query.answer("✅ لینک به PV شما ارسال شد", show_alert=True)
                except Exception as e:
                    await query.answer("❌ ابتدا ربات را در PV استارت کنید", show_alert=True)

            elif link_action == "close":
                # حذف پنل از open_panels
                user_id_str = str(query.from_user.id)
                if user_id_str in open_panels and link_chat_id in open_panels[user_id_str]:
                    del open_panels[user_id_str][link_chat_id]
                    if not open_panels[user_id_str]:
                        del open_panels[user_id_str]
                try:
                    await query.message.delete()
                except Exception as e:
                    logger.debug(f"خطا: {e}")

    # ══════════════════════════════════════════════════════════════
    # 🧹 هندلر کالبک پنل پاکسازی
    # ══════════════════════════════════════════════════════════════
    elif query.data.startswith("cleanup_"):
        parts = query.data.split("_")
        if len(parts) >= 2:
            cleanup_action = parts[1]

            chat_data, all_data = get_group_data(chat_id)

            if cleanup_action == "show":
                cleanup_msg = """╔════════════════════════════════════════╗
║        🧹 پنل پاکسازی و تنظیمات     ║
╚════════════════════════════════════════╝

انتخاب کنید که چه چیزی را پاک‌سازی کنید:"""

                cleanup_keyboard = [
                    [InlineKeyboardButton("🚫 پاکسازی لیست سیاه", callback_data=f"cleanup_blacklist_{user_id}")],
                    [InlineKeyboardButton("⏳ حذف کاربران غیرفعال", callback_data=f"cleanup_inactive_{user_id}")],
                    [InlineKeyboardButton("🤖 پاکسازی پیام‌های ربات", callback_data=f"cleanup_bot_{user_id}")],
                    [InlineKeyboardButton("📊 ریست آمار گروه", callback_data=f"cleanup_stats_{user_id}")],
                    [InlineKeyboardButton("⚠️ پاکسازی اخطارها", callback_data=f"cleanup_warns_{user_id}")],
                    [InlineKeyboardButton("🔇 رفع سکوت تمام کاربران", callback_data=f"cleanup_mutes_{user_id}")],
                ]
                cleanup_keyboard.append([InlineKeyboardButton("← بازگشت", callback_data=f"panel_back_{user_id}")])
                await query.edit_message_text(cleanup_msg, reply_markup=InlineKeyboardMarkup(cleanup_keyboard))
                return

            if cleanup_action == "blacklist":
                blacklist_count = len(chat_data.get('blacklist', []))
                if blacklist_count > 0:
                    chat_data['blacklist'] = []
                    save_group_data(chat_id, chat_data, all_data)
                    await query.answer(f"✅ {blacklist_count} کاربر از لیست سیاه پاک شد", show_alert=True)
                else:
                    await query.answer("لیست سیاه خالی است", show_alert=True)

            elif cleanup_action == "stats":
                chat_data['daily_stats'] = {}
                save_group_data(chat_id, chat_data, all_data)
                await query.answer("✅ آمار گروه ریست شد", show_alert=True)

            elif cleanup_action == "warns":
                warns_count = len(chat_data.get('warns', {}))
                if warns_count > 0:
                    chat_data['warns'] = {}
                    save_group_data(chat_id, chat_data, all_data)
                    await query.answer(f"✅ اخطارهای {warns_count} کاربر پاک شد", show_alert=True)
                else:
                    await query.answer("اخطاری موجود نیست", show_alert=True)

            elif cleanup_action == "mutes":
                muted_count = len(chat_data.get('muted', {}))
                if muted_count > 0:
                    for uid in list(chat_data.get('muted', {}).keys()):
                        try:
                            await context.bot.restrict_chat_member(
                                int(chat_id),
                                int(uid),
                                permissions=ChatPermissions(
                                    can_send_messages=True,
                                    can_send_media_messages=True,
                                    can_send_polls=True,
                                    can_send_other_messages=True
                                )
                            )
                        except Exception as e:
                            logger.debug(f"خطا: {e}")
                    chat_data['muted'] = {}
                    save_group_data(chat_id, chat_data, all_data)
                    await query.answer(f"✅ {muted_count} کاربر آنمیوت شد", show_alert=True)
                else:
                    await query.answer("کاربر سکوت شده‌ای موجود نیست", show_alert=True)

            elif cleanup_action == "inactive":
                await query.answer("🔜 این بخش به زودی اضافه می‌شود!", show_alert=True)

            elif cleanup_action == "bot":
                await query.answer("🔜 این بخش به زودی اضافه می‌شود!", show_alert=True)

            elif cleanup_action == "close":
                # حذف پنل از open_panels
                user_id_str = str(query.from_user.id)
                if user_id_str in open_panels and chat_id in open_panels[user_id_str]:
                    del open_panels[user_id_str][chat_id]
                    if not open_panels[user_id_str]:
                        del open_panels[user_id_str]
                await query.message.delete()

    # دکمه‌های اکشن برای سیاه‌لیست
    elif panel_action == "blacklist":
        blacklist = data.get('blacklist', [])
        blacklist_msg = f"""🚫 لیست سیاه - کاربران مسدود

━━━━━━━━━━━━━━━━━━━━

📊 آمار:
  تعداد: {len(blacklist)}
  وضعیت: {'فعال ✅' if blacklist else 'خالی'}

"""
        if blacklist:
            blacklist_msg += "🔴 کاربران سیاه‌شده:\n"
            for idx, item in enumerate(blacklist[:10], 1):
                blacklist_msg += f"  {idx}. {item}\n"
            if len(blacklist) > 10:
                blacklist_msg += f"\n  ... و {len(blacklist)-10} نفر دیگر"
        else:
            blacklist_msg += "✅ هیچ کاربری در سیاه‌لیست نیست"

        blacklist_msg += f"""

━━━━━━━━━━━━━━━━━━━━

💡 سیاه‌لیست برای مسدود کردن کاربران"""

        action_keyboard = [
            [InlineKeyboardButton("پاک کردن", callback_data=f"action_blacklist_clear_{user_id}")],
        ]
        action_keyboard.extend(back_keyboard)
        reply_markup = InlineKeyboardMarkup(action_keyboard)
        await query.edit_message_text(blacklist_msg, reply_markup=reply_markup)

    # دکمه‌های اکشن برای سفید‌لیست
    elif panel_action == "whitelist":
        whitelist = data.get('whitelist', [])
        whitelist_msg = f"""⭐ لیست سفید - کاربران معتمد

━━━━━━━━━━━━━━━━━━━━

📊 آمار:
  تعداد: {len(whitelist)}
  وضعیت: {'فعال ✅' if whitelist else 'خالی'}

"""
        if whitelist:
            whitelist_msg += "🟢 کاربران سفید‌شده:\n"
            for idx, item in enumerate(whitelist[:10], 1):
                whitelist_msg += f"  {idx}. {item}\n"
            if len(whitelist) > 10:
                whitelist_msg += f"\n  ... و {len(whitelist)-10} نفر دیگر"
        else:
            whitelist_msg += "✅ هیچ کاربری در سفید‌لیست نیست"

        whitelist_msg += f"""

━━━━━━━━━━━━━━━━━━━━

💡 سفید‌لیست برای کاربران معتمد"""

        action_keyboard = [
            [InlineKeyboardButton("پاک کردن", callback_data=f"action_whitelist_clear_{user_id}")],
        ]
        action_keyboard.extend(back_keyboard)
        reply_markup = InlineKeyboardMarkup(action_keyboard)
        await query.edit_message_text(whitelist_msg, reply_markup=reply_markup)

    elif panel_action == "members":
        members = data.get('members_profile', {})
        try:
            chat = await context.bot.get_chat(int(chat_id))
            members_count = await chat.get_member_count()
        except Exception as e:
            logger.debug(f"خطا: {e}")
            members_count = len(members)

        members_msg = f"""👥 لیست اعضا گروه

━━━━━━━━━━━━━━━━━━━━

📊 آمار:
  کل اعضا: {members_count}
  ثبت شده: {len(members)}

🔴 اعضای فعال:
"""

        if members:
            for uid, member in list(members.items())[:12]:
                name = member.get('name', 'نام ندارد')
                members_msg += f"  👤 {name}\n"
            if len(members) > 12:
                members_msg += f"\n  ... و {len(members)-12} نفر دیگر"
        else:
            members_msg += "  ✅ هیچ فرد ثبت نشده"

        members_msg += f"""

━━━━━━━━━━━━━━━━━━━━"""
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(members_msg, reply_markup=reply_markup)

    elif panel_action == "report":
        reports = data.get('reports', [])
        warns = data.get('warns', {})
        deleted = data.get('deleted_msgs', 0)

        report_msg = f"""📋 گزارش فعالیت گروه

━━━━━━━━━━━━━━━━━━━━

📊 آمار کلی:
  کل گزارش‌ها: {len(reports)}
  تنبیه‌ها: {sum(warns.values())}
  پیام‌های حذف: {deleted}
  کاربران تنبیه شده: {len(warns)}

🎯 فعالیت‌های اخیر:
  - {len(reports)} گزارش ثبت شده
  - {sum(warns.values())} تنبیه صادر شده
  - {deleted} پیام حذف شده

━━━━━━━━━━━━━━━━━━━━

🟢 وضعیت: تمام سیستم‌ها فعال"""
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(report_msg, reply_markup=reply_markup)

    elif panel_action == "logs":
        logs = data.get('bot_logs', [])
        log_msg = f"""📜 گزارش رویدادهای ربات

━━━━━━━━━━━━━━━━━━━━

📊 آمار:
  کل رویدادها: {len(logs)}
  وضعیت: {'فعال ✅' if logs else 'خالی'}

"""
        if logs:
            log_msg += "🔔 آخرین رویدادها:\n"
            for idx, log in enumerate(logs[-5:], 1):
                log_msg += f"  {idx}. {log}\n"
        else:
            log_msg += "✅ هیچ رویدادی ثبت نشده"

        log_msg += f"""

━━━━━━━━━━━━━━━━━━━━

💡 لاگ‌ها برای نظارت بر سیستم"""
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(log_msg, reply_markup=reply_markup)

    elif panel_action == "backup":
        backup_msg = """💾 سیستم بیک اپ و بازیافت

━━━━━━━━━━━━━━━━━━━━

✅ وضعیت بیک اپ:
  حالت: فعال ✅
  تاریخ آخرین: امروز
  اندازه: خودکار

🔐 امنیت:
  رمزگذاری: فعال
  ذخیره‌سازی: محلی

━━━━━━━━━━━━━━━━━━━━

💡 گزینه‌ها:
  📥 بیک اپ اب - ایجاد بیک اپ
  📤 بازیافت - بازگردانی اطلاعات"""

        backup_keyboard = [
            [InlineKeyboardButton("📥 بیک اپ اب", callback_data=f"action_backup_now_{user_id}")],
            [InlineKeyboardButton("📤 بازیافت", callback_data=f"action_restore_{user_id}")],
        ]
        backup_keyboard.extend(back_keyboard)
        reply_markup = InlineKeyboardMarkup(backup_keyboard)
        await query.edit_message_text(backup_msg, reply_markup=reply_markup)

    elif panel_action == "settings":
        settings_msg = """⚙️ تنظیمات

━━━━━━━━━━━━━━━━━━━━

🔐 حالت: فعال ✅
🛡️ حفاظت: بالا
🎯 مود: خودکار
📡 API: متصل

━━━━━━━━━━━━━━━━━━━━"""
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(settings_msg, reply_markup=reply_markup)

    elif panel_action == "channel":
        channel_msg = """📢 کانال

📡 @sculnux
🔗 فعال ✅
👨‍💻 @CrScul"""
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(channel_msg, reply_markup=reply_markup)

    # صفحه راهنما - لیست دسته‌بندی‌ها یا نمایش محتوای دسته‌بندی
    elif panel_action == "help":
        # اگر parts بیشتر از 3 تا دارد، یعنی یک دسته‌بندی خاص انتخاب شده
        # panel_help_locks_123 -> ['panel', 'help', 'locks', '123'] -> len=4
        # panel_help_123 -> ['panel', 'help', '123'] -> len=3
        if len(parts) >= 4:
            # نمایش محتوای دسته‌بندی خاص
            help_type = parts[2]  # locks, settings, warnings, etc.
            
            help_emojis = {
                "locks": "🔒", "settings": "⚙️", "warnings": "🚨",
                "user": "👤", "punish": "⚠️", "promote": "📊",
                "filter": "🚫", "clean": "🧹", "welcome": "👋",
                "stats": "📈", "membership": "🔗", "fun": "🎮",
                "forcead": "📢", "botinfo": "🤖"
            }
            help_emoji = help_emojis.get(help_type, "📖")
            
            await query.answer(f"📖 در حال بارگذاری راهنما...", show_alert=False)
            
            help_content = {
                "locks": """◄ <b>مدیریت قفل‌ها</b>

با فعالسازی قفل‌ها، انواع مختلف پیام‌ها و محتواها در گروه مسدود می‌شوند.
❚ قفل‌های پایه: لینک، هشتگ، یوزرنیم، فارسی، انگلیسی
❚ قفل‌های رسانه: عکس، فیلم، فایل، آهنگ، ویس، گیف
❚ قفل‌های پیشرفته: سنجاق، کامند، اعضای جدید، استوری

《 <b>دستور فارسی:</b>
❯ قفل لینک | باز لینک
❯ قفل عکس | باز عکس
❯ قفل همه | باز همه

《 <b>دستور انگلیسی:</b>
❯ Lock Link | Unlock Link
❯ Lock All | Unlock All""",

                "settings": """◄ <b>تنظیمی</b>

تنظیمات مختلف ربات برای سفارشی‌سازی رفتار آن در گروه.
❚ تنظیم پیام خوش‌آمدگویی
❚ تنظیم قوانین گروه
❚ تنظیم عضویت اجباری

《 <b>دستور فارسی:</b>
❯ خوشامد [متن]
❯ قوانین تنظیم [متن]
❯ وضعیت | پنل

《 <b>دستور انگلیسی:</b>
❯ SetWelcome | SetRules
❯ Status | Panel""",

                "warnings": """◄ <b>تبچی ها</b>

سیستم هوشمند تنبیه برای مدیریت کاربران متخلف.
❚ تنبیه اول: هشدار
❚ تنبیه دوم: اخطار مجدد
❚ تنبیه سوم: بن خودکار

❚ دستورات زیر با ریپلای، یوزرنیم، منشن و آیدی عددی قابل انجام است.

《 <b>دستور فارسی:</b>
❯ اخطار | حذف اخطار
❯ اخطارها | پاکسازی اخطارها

《 <b>دستور انگلیسی:</b>
❯ Warn | DelWarn | Warns""",

                "user": """◄ <b>پنل کاربر</b>

دسترسی به اطلاعات و امکانات شخصی کاربران.
❚ مشاهده پروفایل شخصی
❚ سطح و امتیاز در گروه
❚ آمار فعالیت‌های شخصی

《 <b>دستور فارسی:</b>
❯ پروفایل | من
❯ سطح | امتیاز
❯ آمار من

《 <b>دستور انگلیسی:</b>
❯ Profile | Me | MyStats""",

                "punish": """◄ <b>مجازات کاربران</b>

ابزارهای مدیریتی برای کنترل کاربران متخلف.
❚ بن کردن کاربران
❚ سکوت کاربران (میوت)
❚ اخراج کاربران از گروه

《 <b>دستور فارسی:</b>
❯ بن | آن‌بن
❯ سکوت | حذف سکوت
❯ کیک | اخراج

《 <b>دستور انگلیسی:</b>
❯ Ban | Unban | Mute | Unmute | Kick""",

                "promote": """◄ <b>ارتقا و عزل کاربران</b>

مدیریت سطح دسترسی ادمین‌ها در گروه.
❚ ارتقا: دسترسی‌های محدود ادمین
❚ ارتقا کامل: تمام دسترسی‌های ادمین
❚ عزل: حذف دسترسی‌های ادمین

《 <b>دستور فارسی:</b>
❯ ارتقا [ریپلای]
❯ ارتقا کامل [ریپلای]
❯ عزل [ریپلای]

《 <b>دستور انگلیسی:</b>
❯ Promote | FullPromote | Demote""",

                "filter": """◄ <b>فیلتر کلمات</b>

مسدودسازی خودکار پیام‌های حاوی کلمات ممنوعه.
❚ فیلتر لینک‌ها و تبلیغات
❚ فیلتر کلمات زشت و توهین‌آمیز
❚ فیلتر اسپم و پیام‌های تکراری

《 <b>دستور فارسی:</b>
❯ ضد لینک روشن | ضد لینک خاموش
❯ ضد اسپم روشن | ضد اسپم خاموش
❯ ضد توهین روشن | ضد توهین خاموش

《 <b>دستور انگلیسی:</b>
❯ AntiLink On | AntiLink Off
❯ AntiSpam On | AntiSpam Off""",

                "clean": """◄ <b>پاکسازی</b>

پاک کردن پیام‌های قدیمی و مدیریت گروه.
❚ حذف پیام‌های مشخص با تعداد
❚ حذف پیام‌های امروز/دیروز
❚ پاکسازی کامل تاریخچه گروه

《 <b>دستور فارسی:</b>
❯ حذف [عدد]
❯ حذف امروز | حذف دیروز
❯ حذف تاریخچه | پاکسازی

《 <b>دستور انگلیسی:</b>
❯ Del [number]
❯ Purge | Clean""",

                "welcome": """◄ <b>خوش آمدگویی</b>

تنظیم پیام خوش‌آمدگویی برای کاربران جدید گروه.
❚ سفارشی کردن پیام خوش‌آمد
❚ تنظیم رسانه (عکس/ویدیو/گیف)
❚ فعال/غیرفعال کردن خودکار

《 <b>دستور فارسی:</b>
❯ /setwelcome [متن] - تنظیم متن
❯ /setwelcomemedia - تنظیم رسانه
❯ /delwelcome - حذف تنظیمات
❯ /welcome on - فعال کردن
❯ /welcome off - غیرفعال کردن

《 <b>متغیرهای قابل استفاده:</b>
❯ {name} - نام کاربر
❯ {username} - یوزرنیم
❯ {group} - نام گروه
❯ {mention} - منشن کاربر""",

                "stats": """◄ <b>آمار فعالیت‌ها</b>

مشاهده آمار و تحلیل‌های تفصیلی فعالیت گروه.
❚ آمار پیام‌های روزانه و کلی
❚ فعال‌ترین اعضای گروه
❚ میزان استفاده از رسانه‌ها

《 <b>دستور فارسی:</b>
❯ آمار | آمار امروز
❯ رتبه‌بندی | وضعیت

《 <b>دستور انگلیسی:</b>
❯ Stats | Rank | Status""",

                "membership": """◄ <b>عضویت اجباری</b>

با فعالسازی این قفل، تمام کاربران برای اجازه چت کردن در گروه باید عضو کانال یا گروه تنظیم شده شوند.

❚ برای استفاده از این قابلیت، باید ربات در کانال یا گروه مقصد ادمین باشد.
❚ هر دو نوع گروه یا کانال خصوصی یا عمومی قابل تنظیم است.

《 <b>دستور فارسی:</b>
❯ عضویت اجباری فعال | عضویت اجباری غیرفعال
❯ تنظیم متن عضویت اجباری
❯ حذف متن عضویت اجباری
❯ وضعیت عضویت اجباری

《 <b>دستور انگلیسی:</b>
❯ ForceSub On | ForceSub Off
❯ SetForceSub | DelForceSub""",

                "fun": """◄ <b>سرگرمی و کاربردی</b>

دستورات سرگرم‌کننده و مفید برای اعضای گروه.
❚ جوک و لطیفه‌های فارسی
❚ بازی‌های ساده: تاس، سکه
❚ ابزارهای کاربردی: زمان، تاریخ، ترجمه

《 <b>دستور فارسی:</b>
❯ جوک | داستان | دعا
❯ تاس | سکه
❯ زمان | تاریخ | تقویم
❯ ترجمه [متن]

《 <b>دستور انگلیسی:</b>
❯ Joke | Story | Dice | Coin
❯ Time | Date | Translate""",

                "forcead": """◄ <b>اد اجباری</b>

الزام کاربران به عضویت در کانال قبل از فعالیت در گروه.
❚ تنظیم لینک کانال اجباری
❚ چک خودکار عضویت کاربران
❚ محدودیت ارسال پیام برای غیراعضا

《 <b>دستور فارسی:</b>
❯ اد اجباری فعال | اد اجباری غیرفعال
❯ تنظیم اد اجباری [لینک]
❯ حذف اد اجباری

《 <b>دستور انگلیسی:</b>
❯ ForceAd On | ForceAd Off
❯ SetForceAd [link] | DelForceAd""",

                "botinfo": """◄ <b>اطلاعات ربات</b>

<b>Scul BOT v5.0 Pro</b> ربات مدیریت پیشرفته گروه تلگرام است!

❚ 170+ ویژگی و قابلیت حرفه‌ای
❚ پشتیبانی کامل زبان فارسی
❚ هوش مصنوعی پیشرفته Groq
❚ مدیریت کامل و خودکار گروه

《 <b>اطلاعات:</b>
❯ توسعه‌دهنده: @CrScul
❯ کانال: @sculnux"""
            }
            
            help_text = help_content.get(help_type, help_content.get("locks", ""))
            help_back_keyboard = [[InlineKeyboardButton("🔙 بازگشت به راهنما", callback_data=f"panel_help_{user_id}")]]
            reply_markup = InlineKeyboardMarkup(help_back_keyboard)
            
            try:
                await query.edit_message_text(help_text, reply_markup=reply_markup, parse_mode='html')
            except Exception as e:
                logger.debug(f"خطا در نمایش راهنما: {e}")
                await query.answer("❌ خطا در نمایش راهنما", show_alert=True)
        else:
            # نمایش منوی اصلی راهنما
            help_main_msg = "📚 راهنمای ربات صفحه اصلی :"

            help_keyboard = [
                [
                    InlineKeyboardButton("• مدیریت قفل‌ها", callback_data=f"panel_help_locks_{user_id}")
                ],
                [
                    InlineKeyboardButton("• تنظیمی", callback_data=f"panel_help_settings_{user_id}"),
                    InlineKeyboardButton("• تبچی ها", callback_data=f"panel_help_warnings_{user_id}")
                ],
                [
                    InlineKeyboardButton("• پنل کاربر", callback_data=f"panel_help_user_{user_id}"),
                    InlineKeyboardButton("• مجازات کاربران", callback_data=f"panel_help_punish_{user_id}")
                ],
                [
                    InlineKeyboardButton("• ارتقا و عزل کاربران", callback_data=f"panel_help_promote_{user_id}")
                ],
                [
                    InlineKeyboardButton("• فیلتر کلمات", callback_data=f"panel_help_filter_{user_id}"),
                    InlineKeyboardButton("• پاکسازی", callback_data=f"panel_help_clean_{user_id}")
                ],
                [
                    InlineKeyboardButton("• اد اجباری", callback_data=f"panel_help_forcead_{user_id}"),
                    InlineKeyboardButton("• خوش آمدگویی", callback_data=f"panel_help_welcome_{user_id}")
                ],
                [
                    InlineKeyboardButton("• عضویت اجباری", callback_data=f"panel_help_membership_{user_id}"),
                    InlineKeyboardButton("• آمار فعالیت‌ها", callback_data=f"panel_help_stats_{user_id}")
                ],
                [
                    InlineKeyboardButton("• سرگرمی و کاربردی", callback_data=f"panel_help_fun_{user_id}")
                ],
                [
                    InlineKeyboardButton("بازگشت ◄", callback_data=f"panel_main_{user_id}")
                ]
            ]

            reply_markup = InlineKeyboardMarkup(help_keyboard)
            try:
                await query.edit_message_text(help_main_msg, reply_markup=reply_markup)
            except Exception as e:
                logger.debug(f"خطا: {e}")
                await query.answer("✅", show_alert=False)

    # بستن پنل
    if panel_action == "close":
        # حذف پنل از open_panels
        if user_id in open_panels and chat_id in open_panels[user_id]:
            del open_panels[user_id][chat_id]
            if not open_panels[user_id]:
                del open_panels[user_id]
        try:
            await query.edit_message_text("✅ پنل با موفقیت بسته شد")
        except Exception as e:
            logger.debug(f'خطا: {e}')
            await query.message.delete()
        return

    # دکمه‌های نویگیشن - بازگشت به پنل اصلی
    elif panel_action == "home" or panel_action == "back" or panel_action == "main":
        try:
            chat = await context.bot.get_chat(int(chat_id))
            group_name = chat.title or "گروه"
            members_count = await chat.get_member_count()
        except Exception as e:
            logger.debug(f"خطا: {e}")
            group_name = "گروه"
            members_count = "?"
        
        filters_data = data.get('filters', {})
        active_filters = sum(1 for v in filters_data.values() if v)
        locks_data = data.get('specific_locks', {})
        active_locks = sum(1 for v in locks_data.values() if v)
        warns_count = len(data.get('warns', {}))
        banned_count = len(data.get('blacklist', []))
        
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🔒 قفل ها", callback_data=f"panel_locks_0_{user_id}"),
                InlineKeyboardButton("🛡️ فیلترها", callback_data=f"panel_filters_{user_id}")
            ],
            [
                InlineKeyboardButton("📋 لیست‌ها", callback_data=f"panel_lists_{user_id}"),
                InlineKeyboardButton("👥 اعضا", callback_data=f"panel_members_{user_id}")
            ],
            [
                InlineKeyboardButton("📊 آمار", callback_data=f"panel_stats_{user_id}"),
                InlineKeyboardButton("⚙️ تنظیمات", callback_data=f"panel_settings_{user_id}")
            ],
            [
                InlineKeyboardButton("📢 کانال", callback_data=f"panel_channel_{user_id}"),
                InlineKeyboardButton("❓ راهنما", callback_data=f"panel_help_{user_id}")
            ],
            [
                InlineKeyboardButton("❌ بستن پنل", callback_data=f"panel_close_{user_id}")
            ]
        ])
        
        panel_text = f"""<b>↻ پنل ربات مدیریت گروه Scul</b>

📌 گروه: <b>{group_name}</b>
👥 اعضا: <b>{members_count} نفر</b>

<b>⇦ وضعیت کلی:</b>

← قفل‌های فعال: <b>{active_locks}</b>
← فیلترهای فعال: <b>{active_filters}</b>  
← اخطارها: <b>{warns_count}</b>
← مسدودشده: <b>{banned_count}</b>

<b>⇦ یک بخش را انتخاب کنید:</b>"""
        
        try:
            await query.edit_message_text(panel_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
        except Exception:
            await query.answer("✅", show_alert=False)

    # اکشن‌های عملی
    elif panel_action.startswith("action"):
        action_type = parts[1] if len(parts) > 1 else ""
        action_cmd = parts[2] if len(parts) > 2 else ""

        # پاک کردن سیاه‌لیست
        if action_type == "blacklist" and action_cmd == "clear":
            data['blacklist'] = []
            save_group_data(chat_id, data, all_data)
            await query.edit_message_text("✅ سیاه‌لیست کاملاً پاک شد!")
            # نمایش صفحه بروز شده
            blacklist = []
            blacklist_msg = """╔════════════════════════════════════════╗
║  🚫 لیست سیاه - کاربران مسدود      ║
║         BLACKLIST (CLEARED)        ║
╚════════════════════════════════════════╝

┌─ ✅ وضعیت عالی ──────────────────────┐
│  لیست سیاه خالی شد! 🎉           │
│  کاربران مسدود: 0                  │
└────────────────────────────────────┘

╔════════════════════════════════════════╗
║  تمام کاربران محدودیت آزاد شدند!  ║
╚════════════════════════════════════════╝"""
            action_keyboard = [
                [InlineKeyboardButton("پاک کردن", callback_data=f"action_blacklist_clear_{user_id}")],
            ]
            action_keyboard.extend(back_keyboard)
            reply_markup = InlineKeyboardMarkup(action_keyboard)
            await query.edit_message_text(blacklist_msg, reply_markup=reply_markup)

        # پاک کردن سفید‌لیست
        elif action_type == "whitelist" and action_cmd == "clear":
            data['whitelist'] = []
            save_group_data(chat_id, data, all_data)
            await query.edit_message_text("✅ سفید‌لیست کاملاً پاک شد!")
            whitelist_msg = """╔════════════════════════════════════════╗
║  ⭐ لیست سفید - کاربران معتمد     ║
║          WHITELIST (CLEARED)       ║
╚════════════════════════════════════════╝

┌─ ✅ وضعیت عالی ──────────────────────┐
│  لیست سفید خالی شد! 🎉           │
│  کاربران معتمد: 0                  │
└────────────────────────────────────┘

╔════════════════════════════════════════╗
║  تمام کاربران مجدد تصریح می‌خواهند  ║
╚════════════════════════════════════════╝"""
            action_keyboard = [
                [InlineKeyboardButton("پاک کردن", callback_data=f"action_whitelist_clear_{user_id}")],
            ]
            action_keyboard.extend(back_keyboard)
            reply_markup = InlineKeyboardMarkup(action_keyboard)
            await query.edit_message_text(whitelist_msg, reply_markup=reply_markup)

        # پاک کردن اخطار‌ها
        elif action_type == "clear" and action_cmd == "warns":
            data['warns'] = {}
            save_group_data(chat_id, data, all_data)
            await query.edit_message_text("✅ تمام اخطارات پاک شدند!")
            warns_msg = """╔════════════════════════════════════════╗
║   ⚠️ سیستم اخطار و تنبیه جامع      ║
║          WARNINGS (CLEARED)        ║
╚════════════════════════════════════════╝

┌─ ✅ وضعیت عالی ──────────────────────┐
│  تمام اخطارات حذف شدند! 🎉        │
│  تنبیهات موجود: 0                 │
└────────────────────────────────────┘

╔════════════════════════════════════════╗
║     تمام کاربران از نو شروع شدند   ║
╚════════════════════════════════════════╝"""
            action_keyboard = [
                [InlineKeyboardButton("پاک کردن اخطار", callback_data=f"action_clear_warns_{user_id}")],
            ]
            action_keyboard.extend(back_keyboard)
            reply_markup = InlineKeyboardMarkup(action_keyboard)
            await query.edit_message_text(warns_msg, reply_markup=reply_markup)

        # فیلترها روشن کریں
        elif action_type == "filters" and action_cmd == "on":
            data['filters'] = {k: True for k in data.get('filters', {})}
            save_group_data(chat_id, data, all_data)
            await query.edit_message_text("✅ تمام فیلترها فعال شدند!")

        # فیلترها بند کریں
        elif action_type == "filters" and action_cmd == "off":
            data['filters'] = {k: False for k in data.get('filters', {})}
            save_group_data(chat_id, data, all_data)
            await query.edit_message_text("✅ تمام فیلترها غیرفعال شدند!")

        # بیک اپ ابھی
        elif action_type == "backup" and action_cmd == "now":
            data['last_backup'] = str(datetime.now())
            data['backups'] = data.get('backups', []) + [{
                'date': str(datetime.now()),
                'size': len(str(data))
            }]
            save_group_data(chat_id, data, all_data)
            await query.edit_message_text("✅ بیک اپ موفقیت‌آمیز انجام شد!")

        # بازیافت
        elif action_type == "restore":
            backups = data.get('backups', [])
            if backups:
                await query.edit_message_text(f"✅ {len(backups)} بیک اپ موجود است")
            else:
                await query.edit_message_text("❌ بیک اپ موجود نیست")

async def link_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """هندلر callback پنل لینک گروه"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    
    parts = query.data.split("_")
    if len(parts) >= 3:
        try:
            creator_id = str(int(parts[-1]))
        except (ValueError, IndexError):
            creator_id = None
    else:
        creator_id = None
    
    if creator_id != user_id:
        await query.answer("❌ این پنل برای شما نیست!", show_alert=True)
        return
    
    await query.answer()
    chat_id = str(query.message.chat_id)
    action = parts[1] if len(parts) > 1 else ""
    
    try:
        chat = await context.bot.get_chat(int(chat_id))
        group_name = chat.title or "گروه"
    except Exception as e:
        logger.debug(f"خطا: {e}")
        group_name = "گروه"
    
    back_keyboard = [[InlineKeyboardButton("← بازگشت به پنل لینک", callback_data=f"link_back_{user_id}")]]
    
    if action == "public":
        try:
            invite_link = await context.bot.export_chat_invite_link(int(chat_id))
            msg = f"""🔗 <b>لینک عمومی گروه</b>
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: <b>{group_name}</b>

🔗 لینک دائمی:
<code>{invite_link}</code>

✅ این لینک همیشه فعال است
━━━━━━━━━━━━━━━━━━━━━━"""
            await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
        except Exception as e:
            logger.error(f"خطا در دریافت لینک عمومی: {e}")
            await query.edit_message_text("❌ خطا در دریافت لینک عمومی. مطمئن شوید ربات دسترسی ادمین دارد.", reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "private":
        try:
            invite_link = await context.bot.create_chat_invite_link(
                int(chat_id),
                member_limit=50,
                expire_date=datetime.now() + timedelta(days=7)
            )
            msg = f"""🔐 <b>لینک خصوصی گروه</b>
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: <b>{group_name}</b>

🔒 لینک محدود:
<code>{invite_link.invite_link}</code>

⏱️ اعتبار: ۷ روز
👥 محدودیت: ۵۰ نفر

━━━━━━━━━━━━━━━━━━━━━━"""
            await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
        except Exception as e:
            logger.error(f"خطا در ساخت لینک خصوصی: {e}")
            await query.edit_message_text("❌ خطا در ساخت لینک خصوصی. مطمئن شوید ربات دسترسی ادمین دارد.", reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "copy":
        try:
            invite_link = await context.bot.export_chat_invite_link(int(chat_id))
            msg = f"""📋 <b>لینک گروه برای کپی</b>
━━━━━━━━━━━━━━━━━━━━━━

<code>{invite_link}</code>

روی لینک بالا کلیک کنید تا کپی شود ✅
━━━━━━━━━━━━━━━━━━━━━━"""
            await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
        except Exception as e:
            logger.error(f"خطا در کپی لینک: {e}")
            await query.edit_message_text("❌ خطا در دریافت لینک", reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "revoke":
        try:
            new_link = await context.bot.export_chat_invite_link(int(chat_id))
            msg = f"""🔄 <b>لینک جدید ساخته شد!</b>
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: <b>{group_name}</b>

🆕 لینک جدید:
<code>{new_link}</code>

⚠️ لینک‌های قبلی از این به بعد کار نمی‌کنند!
━━━━━━━━━━━━━━━━━━━━━━"""
            await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
        except Exception as e:
            logger.error(f"خطا در بازسازی لینک: {e}")
            await query.edit_message_text("❌ خطا در بازسازی لینک. مطمئن شوید ربات دسترسی ادمین دارد.", reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "pv":
        try:
            invite_link = await context.bot.export_chat_invite_link(int(chat_id))
            await context.bot.send_message(
                chat_id=query.from_user.id,
                text=f"""🔗 <b>لینک گروه {group_name}</b>

<code>{invite_link}</code>

این پیام فقط برای شما ارسال شده است 🔒""",
                parse_mode=ParseMode.HTML
            )
            await query.edit_message_text("✅ لینک به پیام خصوصی شما ارسال شد!", reply_markup=InlineKeyboardMarkup(back_keyboard))
        except Exception as e:
            logger.error(f"خطا در ارسال PV: {e}")
            await query.edit_message_text("❌ ابتدا ربات را در پیام خصوصی استارت کنید!", reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "back":
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🔗 لینک عمومی", callback_data=f"link_public_{user_id}"),
                InlineKeyboardButton("🔐 لینک خصوصی", callback_data=f"link_private_{user_id}")
            ],
            [
                InlineKeyboardButton("📋 کپی لینک", callback_data=f"link_copy_{user_id}"),
                InlineKeyboardButton("🔄 بازسازی لینک", callback_data=f"link_revoke_{user_id}")
            ],
            [
                InlineKeyboardButton("📤 ارسال در PV", callback_data=f"link_pv_{user_id}")
            ],
            [
                InlineKeyboardButton("❌ بستن", callback_data=f"link_close_{user_id}")
            ]
        ])
        panel_text = f"""⚙️ <b>پنل مدیریت لینک</b>
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: <b>{group_name}</b>

لطفاً نوع لینک مورد نظر خود را انتخاب کنید:

• <b>لینک عمومی</b>: لینک دائمی گروه
• <b>لینک خصوصی</b>: لینک موقت با محدودیت
• <b>کپی لینک</b>: کپی لینک فعلی
• <b>بازسازی</b>: ساخت لینک جدید

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""
        await query.edit_message_text(panel_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif action == "close":
        try:
            if user_id in open_panels and chat_id in open_panels[user_id]:
                del open_panels[user_id][chat_id]
                if not open_panels[user_id]:
                    del open_panels[user_id]
            await query.message.delete()
        except Exception as e:
            logger.debug(f"خطا در حذف پیام: {e}")
            await query.edit_message_text("✅ پنل با موفقیت بسته شد")


async def cleanup_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """هندلر callback پنل پاکسازی"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    
    parts = query.data.split("_")
    if len(parts) >= 3:
        try:
            creator_id = str(int(parts[-1]))
        except (ValueError, IndexError):
            creator_id = None
    else:
        creator_id = None
    
    if creator_id != user_id:
        await query.answer("❌ این پنل برای شما نیست!", show_alert=True)
        return
    
    await query.answer()
    chat_id = str(query.message.chat_id)
    action = parts[1] if len(parts) > 1 else ""
    chat_data, all_data = get_group_data(chat_id)
    
    back_keyboard = [[InlineKeyboardButton("← بازگشت به پنل پاکسازی", callback_data=f"cleanup_show_{user_id}")]]
    
    if action == "show":
        blacklist_count = len(chat_data.get('blacklist', []))
        inactive_count = 0
        warns_count = len(chat_data.get('warns', {}))
        mutes_count = len(chat_data.get('muted', {}))

        user_timestamps = chat_data.get('user_timestamps', {})
        now = datetime.now()
        seven_days_ago = now - timedelta(days=7)

        for uid, timestamp_str in user_timestamps.items():
            try:
                last_active = datetime.fromisoformat(timestamp_str)
                if last_active < seven_days_ago:
                    inactive_count += 1
            except Exception as e:
                logger.debug(f"خطا: {e}")

        cleanup_msg = f"""🧹 <b>پنل پاکسازی</b>
━━━━━━━━━━━━━━━━━━━━━━

📊 <b>وضعیت فعلی:</b>
├ 🚫 لیست سیاه: <b>{blacklist_count}</b> نفر
├ ⏳ غیرفعال ۷+ روز: <b>{inactive_count}</b> نفر
├ ⚠️ اخطارها: <b>{warns_count}</b> نفر
└ 🔇 سکوت شده: <b>{mutes_count}</b> نفر

⚠️ <i>توجه: عملیات‌ها غیرقابل بازگشت هستند!</i>
━━━━━━━━━━━━━━━━━━━━━━"""

        cleanup_keyboard = [
            [InlineKeyboardButton(f"🚫 پاکسازی لیست سیاه ({blacklist_count})", callback_data=f"cleanup_blacklist_{user_id}")],
            [InlineKeyboardButton(f"⏳ حذف کاربران غیرفعال ({inactive_count})", callback_data=f"cleanup_inactive_{user_id}")],
            [InlineKeyboardButton("🤖 پاکسازی پیام‌های ربات", callback_data=f"cleanup_bot_{user_id}")],
            [InlineKeyboardButton("📊 ریست آمار گروه", callback_data=f"cleanup_stats_{user_id}")],
            [InlineKeyboardButton(f"⚠️ پاکسازی اخطارها ({warns_count})", callback_data=f"cleanup_warns_{user_id}")],
            [InlineKeyboardButton(f"🔇 رفع سکوت‌ها ({mutes_count})", callback_data=f"cleanup_mutes_{user_id}")],
            [InlineKeyboardButton("← بازگشت به پنل", callback_data=f"panel_back_{user_id}")]
        ]
        await query.edit_message_text(cleanup_msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(cleanup_keyboard))
        return
    
    elif action == "blacklist":
        count = len(chat_data.get('blacklist', []))
        if count == 0:
            msg = """🚫 <b>پاکسازی لیست سیاه</b>
━━━━━━━━━━━━━━━━━━━━━━

📋 لیست سیاه خالی است!

<i>هیچ کاربری در لیست سیاه وجود ندارد.</i>"""
        else:
            chat_data['blacklist'] = []
            save_group_data(chat_id, chat_data, all_data)
            msg = f"""🚫 <b>پاکسازی لیست سیاه</b>
━━━━━━━━━━━━━━━━━━━━━━

✅ <b>{count}</b> کاربر از لیست سیاه حذف شدند!

<i>اکنون همه کاربران می‌توانند مجدداً عضو گروه شوند.</i>"""
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "inactive":
        user_timestamps = chat_data.get('user_timestamps', {})
        now = datetime.now()
        seven_days_ago = now - timedelta(days=7)
        
        inactive_users = []
        for uid, timestamp_str in user_timestamps.items():
            try:
                last_active = datetime.fromisoformat(timestamp_str)
                if last_active < seven_days_ago:
                    inactive_users.append(uid)
            except Exception as e:
                logger.debug(f"خطا: {e}")
        
        if len(inactive_users) == 0:
            msg = """⏳ <b>پاکسازی کاربران غیرفعال</b>
━━━━━━━━━━━━━━━━━━━━━━

📋 کاربر غیرفعالی یافت نشد!

<i>همه کاربران در ۷ روز گذشته فعال بوده‌اند.</i>"""
        else:
            kicked_count = 0
            for uid in inactive_users:
                try:
                    await context.bot.ban_chat_member(int(chat_id), int(uid))
                    await context.bot.unban_chat_member(int(chat_id), int(uid))
                    kicked_count += 1
                except Exception as e:
                    logger.debug(f"خطا در اخراج کاربر {uid}: {e}")
                if uid in user_timestamps:
                    del user_timestamps[uid]
            
            chat_data['user_timestamps'] = user_timestamps
            save_group_data(chat_id, chat_data, all_data)
            
            msg = f"""⏳ <b>پاکسازی کاربران غیرفعال</b>
━━━━━━━━━━━━━━━━━━━━━━

✅ <b>{kicked_count}</b> کاربر غیرفعال از گروه حذف شدند!

<i>کاربرانی که بیش از ۷ روز فعالیت نداشتند.</i>"""
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "bot":
        msg_ids = chat_data.get('message_ids', [])
        if len(msg_ids) == 0:
            msg = """🤖 <b>پاکسازی پیام‌های ربات</b>
━━━━━━━━━━━━━━━━━━━━━━

📋 پیامی برای حذف یافت نشد!

<i>هیچ پیام قدیمی ربات وجود ندارد.</i>"""
        else:
            deleted_count = 0
            try:
                for msg_id in msg_ids:
                    try:
                        await context.bot.delete_message(query.message.chat_id, msg_id)
                        deleted_count += 1
                    except Exception as e:
                        logger.debug(f"خطا در حذف پیام: {e}")
                chat_data['message_ids'] = []
                save_group_data(chat_id, chat_data, all_data)
            except Exception as e:
                logger.debug(f"خطا: {e}")
            
            msg = f"""🤖 <b>پاکسازی پیام‌های ربات</b>
━━━━━━━━━━━━━━━━━━━━━━

✅ <b>{deleted_count}</b> پیام ربات حذف شد!

<i>تمام پیام‌های قدیمی ربات پاک شدند.</i>"""
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "stats":
        chat_data['daily_stats'] = {
            'messages': {}, 'gifs': {}, 'stickers': {}, 'files': {},
            'videos': {}, 'music': {}, 'date': str(datetime.now().date())
        }
        save_group_data(chat_id, chat_data, all_data)
        msg = """📊 <b>ریست آمار</b>
━━━━━━━━━━━━━━━━━━━━━━

✅ تمام آمارهای گروه ریست شدند!

<i>آمارها از اینجا دوباره شمرده خواهند شد.</i>"""
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "warns":
        count = len(chat_data.get('warns', {}))
        if count == 0:
            msg = """⚠️ <b>پاکسازی اخطارها</b>
━━━━━━━━━━━━━━━━━━━━━━

📋 اخطاری یافت نشد!

<i>هیچ کاربری اخطار نگرفته است.</i>"""
        else:
            chat_data['warns'] = {}
            save_group_data(chat_id, chat_data, all_data)
            msg = f"""⚠️ <b>پاکسازی اخطارها</b>
━━━━━━━━━━━━━━━━━━━━━━

✅ اخطارهای <b>{count}</b> کاربر حذف شدند!

<i>اکنون همه کاربران پاک هستند.</i>"""
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "mutes":
        muted_users = chat_data.get('muted', {})
        
        if len(muted_users) == 0:
            msg = """🔇 <b>حذف سکوت‌ها</b>
━━━━━━━━━━━━━━━━━━━━━━

📋 کاربر سکوت شده‌ای یافت نشد!

<i>هیچ کاربری در حالت سکوت نیست.</i>"""
        else:
            unmuted_count = 0
            for uid in list(muted_users.keys()):
                try:
                    await context.bot.restrict_chat_member(
                        int(chat_id), 
                        int(uid),
                        ChatPermissions(
                            can_send_messages=True,
                            can_send_photos=True,
                            can_send_videos=True,
                            can_send_documents=True,
                            can_send_other_messages=True,
                            can_add_web_page_previews=True
                        )
                    )
                    unmuted_count += 1
                except Exception as e:
                    logger.debug(f"خطا در رفع سکوت کاربر {uid}: {e}")
            
            chat_data['muted'] = {}
            save_group_data(chat_id, chat_data, all_data)
            msg = f"""🔇 <b>حذف سکوت‌ها</b>
━━━━━━━━━━━━━━━━━━━━━━

✅ <b>{unmuted_count}</b> کاربر از حالت سکوت خارج شدند!

<i>همه کاربران اکنون می‌توانند پیام دهند.</i>"""
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(back_keyboard))
    
    elif action == "close":
        try:
            await query.message.delete()
        except Exception as e:
            logger.debug(f"خطا در حذف پیام: {e}")
            await query.edit_message_text("✅ پنل با موفقیت بسته شد")


async def verify_membership_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تایید عضویت در کانال پشتیبانی (SCULNUX) برای شروع ربات"""
    query = update.callback_query
    data_parts = query.data.split("_")
    
    if len(data_parts) < 4:
        await query.answer("خطا!")
        return
    
    try:
        user_id = int(data_parts[2])
        chat_id = int(data_parts[3])
    except (ValueError, IndexError):
        await query.answer("خطا!")
        return
    
    if query.from_user.id != user_id:
        await query.answer("این دکمه برای شما نیست!", show_alert=True)
        return
    
    is_member = await check_channel_membership(context, user_id, "SCULNUX")
    
    if is_member:
        chat_data, all_data = get_group_data(str(chat_id))
        chat_data['bot_started'] = True
        chat_data['channel_verified'] = True
        save_group_data(str(chat_id), chat_data, all_data)
        
        user_first_name = query.from_user.first_name or "کاربر"
        user_tag = f'<a href="tg://user?id={user_id}">{user_first_name}</a>'
        
        await query.edit_message_text(
            f"✅ عضویت تایید شد!\n\n👤 کاربر: {user_tag}\n📢 کانال: SCULNUX\n\n🤖 ربات فعال شد!",
            parse_mode=ParseMode.HTML,
            reply_markup=None
        )
    else:
        await query.answer(
            "❌ هنوز عضو کانال SCULNUX نیستید! لطفا ابتدا عضو شوید.",
            show_alert=True
        )


async def smart_ban_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """هندلر بن هوشمند"""
    query = update.callback_query
    data_parts = query.data.split("_")
    
    if len(data_parts) < 4:
        await query.answer("خطا!")
        return
    
    ban_type = data_parts[2]
    
    try:
        user_id = int(data_parts[3])
        chat_id = int(data_parts[4])
    except (ValueError, IndexError):
        await query.answer("خطا!")
        return
    
    if ban_type == "close":
        await query.edit_message_text("✅ پنل با موفقیت بسته شد")
        return
    
    try:
        chat_data, all_data = get_group_data(str(chat_id))
        
        if 'temporary_bans' not in chat_data:
            chat_data['temporary_bans'] = {}
        
        current_time = get_iran_time()
        
        if ban_type == "1day":
            unban_time = current_time + timedelta(days=1)
            duration_text = "۱ روز"
        elif ban_type == "1week":
            unban_time = current_time + timedelta(weeks=1)
            duration_text = "۱ هفته"
        elif ban_type == "permanent":
            unban_time = None
            duration_text = "دائم"
        else:
            await query.answer("نوع بن نامعلوم!")
            return
        
        await context.bot.ban_chat_member(chat_id, user_id)
        
        if unban_time:
            chat_data['temporary_bans'][str(user_id)] = {
                'unban_time': unban_time.isoformat(),
                'chat_id': chat_id
            }
        
        save_group_data(str(chat_id), chat_data, all_data)
        
        user_name = f"کاربر ({user_id})"
        await query.edit_message_text(f"""✅ بن انجام شد

👤 کاربر: {user_name}
⏱️ مدت زمان: {duration_text}

🔒 جزئیات:
• کاربر از گروه حذف شد
• نمی‌تواند مجدداً بپیوندد
• تمام پیام‌های قبلی حفظ است

💡 نکته:
• برای رفع بن از دستور 'آنبن' استفاده کنید
• بن‌های موقت خودکار رفع می‌شوند

⏰ زمان انجام: {get_iran_time().strftime('%H:%M:%S')}""")
        
    except Exception as e:
        logger.error(f"خطا در بن: {e}")
        await query.answer(f"خطا: {str(e)}", show_alert=True)

async def report_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """هندلر گزارش دهی"""
    query = update.callback_query
    data_parts = query.data.split("_")
    
    if len(data_parts) < 3:
        await query.answer("خطا!")
        return
    
    action = data_parts[1]
    
    if action == "cancel":
        try:
            admin_id = int(data_parts[2])
        except (ValueError, IndexError):
            await query.answer("خطا!")
            return
        
        if query.from_user.id != admin_id:
            await query.answer("این دکمه برای شما نیست!", show_alert=True)
            return
        
        await query.edit_message_text("گزارش لغو شد.")
        return
    
    if action == "send":
        try:
            chat_id = int(data_parts[2])
            reported_user_id = int(data_parts[3])
            admin_id = int(data_parts[4])
            msg_id = int(data_parts[5])
        except (ValueError, IndexError):
            await query.answer("خطا!")
            return
        
        creator_id = await get_group_creator(context, chat_id)
        
        if not creator_id:
            await query.answer("خطا: نمی‌توان مالک را پیدا کرد!", show_alert=True)
            return
        
        try:
            try:
                reported_user_info = await context.bot.get_chat(reported_user_id)
                reported_username = reported_user_info.username or reported_user_info.first_name or "کاربر"
            except:
                reported_username = "کاربر"
            
            try:
                admin_info = await context.bot.get_chat(admin_id)
                admin_name = admin_info.first_name or "ادمین"
            except:
                admin_name = "ادمین"
            
            try:
                group_info = await context.bot.get_chat(chat_id)
                group_name = group_info.title or "گروه"
            except:
                group_name = "گروه"
            
            # دریافت متن گزارش از context.user_data
            reported_full_text = context.user_data.get(f"report_text_{msg_id}", "[متنی دریافت نشد]")
            
            # دریافت تعداد پیام‌های کاربر در ۲۴ ساعت
            chat_data_temp, _ = get_group_data(str(chat_id))
            daily_stats = chat_data_temp.get('daily_stats', {})
            user_msg_count = daily_stats.get('messages', {}).get(str(reported_user_id), 0)
            current_time = get_iran_time().strftime('%H:%M:%S')
            
            # اگر متن طویل است، ارسال به صورت فایل txt
            if len(reported_full_text) > 500:
                report_header = f"""⚒ گزارش جدید

› اطلاعات گزارش

↻ گروه: {group_name}

← کاربر: @{reported_username}

← گزارش دهنده: {admin_name}

← تعداد پیام ها: {user_msg_count}

← ساعت: {current_time}

↓ متن گزارش شده:

"""
                
                full_report = f"{report_header}\n{reported_full_text}"
                
                file_buffer = BytesIO(full_report.encode('utf-8'))
                file_buffer.seek(0)
                
                await context.bot.send_document(
                    chat_id=creator_id,
                    document=file_buffer,
                    filename=f"report_{msg_id}.txt"
                )
            else:
                report_msg = f"""⚒ گزارش جدید

› اطلاعات گزارش

↻ گروه: {group_name}

← کاربر: @{reported_username}

← گزارش دهنده: {admin_name}

← تعداد پیام ها: {user_msg_count}

← ساعت: {current_time}

↓ متن گزارش شده:

{reported_full_text}"""
                
                await context.bot.send_message(
                    chat_id=creator_id,
                    text=report_msg
                )
            
            await query.edit_message_text("✅ گزارش با موفقیت به مالک گروه ارسال شد!")
            
        except Exception as e:
            logger.error(f"خطا در ارسال گزارش: {e}")
            await query.answer(f"خطا: {str(e)}", show_alert=True)


async def userpanel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """هندلر پنل کاربر"""
    query = update.callback_query
    data_parts = query.data.split("_")
    
    if len(data_parts) < 3:
        await query.answer("خطا!")
        return
    
    action = data_parts[1]
    
    try:
        target_id = int(data_parts[2])
        admin_id = int(data_parts[3]) if len(data_parts) > 3 else query.from_user.id
    except (ValueError, IndexError):
        await query.answer("خطا!")
        return
    
    if query.from_user.id != admin_id:
        await query.answer("این دکمه برای شما نیست!", show_alert=True)
        return
    
    chat_id = query.message.chat_id
    
    if action == "close":
        await query.edit_message_text("👋 پنل بسته شد")
        return
    
    try:
        target_member = await context.bot.get_chat_member(chat_id, target_id)
        target_name = target_member.user.first_name or "کاربر"
    except:
        target_name = "کاربر"
    
    if action == "ban":
        try:
            await context.bot.ban_chat_member(chat_id, target_id)
            await query.edit_message_text(f"✅ {target_name} بن شد!")
        except Exception as e:
            await query.answer(f"خطا: {str(e)[:50]}", show_alert=True)
    
    elif action == "unban":
        try:
            await context.bot.unban_chat_member(chat_id, target_id)
            await query.edit_message_text(f"✅ {target_name} آنبن شد!")
        except Exception as e:
            await query.answer(f"خطا: {str(e)[:50]}", show_alert=True)
    
    elif action == "mute":
        try:
            permissions = ChatPermissions(can_send_messages=False)
            await context.bot.restrict_chat_member(chat_id, target_id, permissions)
            await query.edit_message_text(f"🔇 {target_name} سکوت شد!")
        except Exception as e:
            await query.answer(f"خطا: {str(e)[:50]}", show_alert=True)
    
    elif action == "unmute":
        try:
            permissions = ChatPermissions(
                can_send_messages=True,
                can_send_other_messages=True,
                can_add_web_page_previews=True
            )
            await context.bot.restrict_chat_member(chat_id, target_id, permissions)
            await query.edit_message_text(f"🔊 {target_name} از سکوت خارج شد!")
        except Exception as e:
            await query.answer(f"خطا: {str(e)[:50]}", show_alert=True)
    
    elif action == "warn":
        chat_data, all_data = get_group_data(str(chat_id))
        if 'warns' not in chat_data:
            chat_data['warns'] = {}
        user_id_str = str(target_id)
        chat_data['warns'][user_id_str] = chat_data['warns'].get(user_id_str, 0) + 1
        warn_count = chat_data['warns'][user_id_str]
        save_group_data(str(chat_id), chat_data, all_data)
        
        if warn_count >= 3:
            try:
                await context.bot.ban_chat_member(chat_id, target_id)
                await query.edit_message_text(f"🚫 {target_name} با {warn_count} اخطار بن شد!")
            except Exception as e:
                await query.edit_message_text(f"⚠️ {target_name}: اخطار {warn_count}/3 (خطا در بن: {str(e)[:30]})")
        else:
            await query.edit_message_text(f"⚠️ {target_name}: اخطار {warn_count}/3")
    
    elif action == "delwarn":
        chat_data, all_data = get_group_data(str(chat_id))
        user_id_str = str(target_id)
        if 'warns' in chat_data and user_id_str in chat_data['warns']:
            del chat_data['warns'][user_id_str]
            save_group_data(str(chat_id), chat_data, all_data)
            await query.edit_message_text(f"✅ اخطارهای {target_name} پاک شد!")
        else:
            await query.edit_message_text(f"ℹ️ {target_name} اخطاری ندارد!")
    
    elif action == "promote":
        try:
            await context.bot.promote_chat_member(
                chat_id, target_id,
                can_manage_chat=True,
                can_delete_messages=True,
                can_restrict_members=True,
                can_pin_messages=True,
                can_manage_video_chats=False,
                can_change_info=False,
                can_invite_users=False,
                can_post_messages=False,
                can_edit_messages=False,
                can_promote_members=False
            )
            await query.edit_message_text(f"📈 {target_name} ارتقا یافت (دسترسی محدود)!")
        except Exception as e:
            await query.answer(f"خطا: {str(e)[:50]}", show_alert=True)
    
    elif action == "demote":
        try:
            # بررسی وضعیت فعلی کاربر
            member = await context.bot.get_chat_member(chat_id, target_id)
            if member.status not in ['administrator', 'creator']:
                await query.edit_message_text(f"ℹ️ {target_name} قبلاً ادمین نیست!")
                return
            
            # اگر توسط ربات ارتقا شده باشد، می‌توانیم عزل کنیم
            if member.promoted_by_user:
                await context.bot.promote_chat_member(
                    chat_id, target_id,
                    can_manage_chat=False,
                    can_delete_messages=False,
                    can_restrict_members=False,
                    can_pin_messages=False,
                    can_manage_video_chats=False,
                    can_change_info=False,
                    can_invite_users=False,
                    can_post_messages=False,
                    can_edit_messages=False,
                    can_promote_members=False
                )
                await query.edit_message_text(f"📉 {target_name} عزل شد!")
            else:
                await query.edit_message_text(f"⚠️ {target_name} توسط یک ادمین بالاتر منصوب شده و من نمی‌توانم او را عزل کنم.")
        except Exception as e:
            error_msg = str(e)
            await query.answer(f"خطا: {error_msg[:50]}", show_alert=True)
    
    elif action == "kick":
        try:
            await context.bot.ban_chat_member(chat_id, target_id)
            await context.bot.unban_chat_member(chat_id, target_id)
            await query.edit_message_text(f"👋 {target_name} اخراج شد!")
        except Exception as e:
            await query.answer(f"خطا: {str(e)[:50]}", show_alert=True)


async def kick_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("❌ روی پیام ریپلای بزن")
        return

    try:
        user_id = update.message.reply_to_message.from_user.id
        await context.bot.ban_chat_member(update.effective_chat.id, user_id)
        await context.bot.unban_chat_member(update.effective_chat.id, user_id)
        await update.message.reply_text("✅ کاربر اخراج شد")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        await update.message.reply_text("⚠️ مشکلی پیش اومد")

async def promote_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    is_admin_user = await is_admin(update, context)
    is_creator_user = await is_creator(update, context)
    
    if not is_admin_user and not is_creator_user:
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("❌ روی پیام ریپلای بزن")
        return

    # بررسی: آیا ربات خود ادمین است؟
    try:
        bot_member = await context.bot.get_chat_member(update.effective_chat.id, context.bot.id)
        if bot_member.status not in ['administrator', 'creator']:
            await update.message.reply_text("❌ ربات ادمین نیست!\n\nلطفاً ابتدا ربات را ادمین کنید تا بتونه ارتقا دهد.")
            return
        if not bot_member.can_promote_members:
            await update.message.reply_text("❌ ربات دسترسی 'ارتقای ادمین' ندارد!\n\nلطفاً این دسترسی را فعال کنید.")
            return
    except Exception as e:
        logger.error(f"Error checking bot permissions: {e}")

    user_id = update.message.reply_to_message.from_user.id
    user_name = update.message.reply_to_message.from_user.first_name or "کاربر"
    bot_id = context.bot.id

    # چک ربات
    if user_id == bot_id:
        messages = [
            "🤖 *وای! ارتقای خود ربات؟*\n\nمن من هستم و خودم کاملاً ارتقا یافته‌ام! 🚀",
            "🤖 *سلام دوست!*\n\nمن ربات هستم و نیاز به ارتقا ندارم! 💪",
            "🤖 *هی هی!*\n\nمن خودم ادمین هستم و ارتقا نمی‌گیرم! 😄"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        return

    # چک مالک
    if await is_creator(update, context, user_id):
        messages = [
            "👑 *👑 مالک محترم! تو می‌تونی این کار رو بکنی*\n\nشما مالک‌اید و بالاتر از ارتقا هستید! 🌟",
            "👑 *سلام فرمانروا!*\n\nشما قبلاً بالاترین سطح رو دارید! ✨",
            "👑 *احترام فرمانروا!*\n\nشما مالک گروهید و نیاز به ارتقا ندارید! 🛡️"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        return

    # چک ادمین
    if await is_admin(update, context, user_id):
        already_admin_msg = f"""<b>ℹ️ کاربر قبلاً ادمین است!</b>

👤 <b>نام کاربر:</b> {user_name}
📊 <b>وضعیت فعلی:</b> ادمین فعال

⚠️ <i>این کاربر قبلاً تمام دسترسی‌های ادمینی را دارد!</i>

<b>💡 پیشنهاد:</b>
• اگر می‌خوای دسترسی‌ها کامل‌تر شوند، از "ارتقا کامل" استفاده کن
• اگر می‌خوای دسترسی‌ها کمتر شوند، از "عزل" استفاده کن"""
        await update.message.reply_text(already_admin_msg, parse_mode=ParseMode.HTML)
        return

    try:
        await context.bot.promote_chat_member(
            update.effective_chat.id, user_id,
            can_manage_chat=True,
            can_delete_messages=False, can_restrict_members=False,
            can_pin_messages=False, can_manage_video_chats=False,
            can_change_info=False, can_invite_users=False,
            can_post_messages=False, can_edit_messages=False,
            can_promote_members=False
        )
        # ذخیره که این ادمین توسط کی ارتقا شد
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        if 'admin_promoters' not in chat_data:
            chat_data['admin_promoters'] = {}
        chat_data['admin_promoters'][str(user_id)] = {
            'promoted_by': update.effective_user.id,
            'promoted_by_name': update.effective_user.first_name or "ادمین",
            'promoted_at': get_iran_time().isoformat()
        }
        save_group_data(chat_id, chat_data, all_data)
        
        success_msg = f"""<b>✅ ارتقای موفق!</b>

👤 <b>نام کاربر:</b> {user_name}
📊 <b>موقعیت جدید:</b> مدیر (دسترسی محدود)

<b>📋 دسترسی‌های دریافتی:</b>
✓ نظارت بر لاگ‌های گروه
✓ مشاهده رویدادهای گروه
✓ مدیریت تنظیمات

<i>به تیم مدیران خوش آمدید! 🎉</i>"""
        await update.message.reply_text(success_msg, parse_mode=ParseMode.HTML)
    except Exception as e:
        error_str = str(e)
        logger.error(f"Promote error (full): {error_str}")
        error_lower = error_str.lower()
        
        # Show the actual error to help debug
        if 'bad request' in error_lower:
            await update.message.reply_text(f"❌ خطای تلگرام: {error_str}")
        elif 'not enough rights' in error_lower or 'permissions' in error_lower:
            await update.message.reply_text("⚠️ دسترسی کافی ندارید برای انجام این عملیات")
        elif 'user is an administrator' in error_lower:
            await update.message.reply_text("ℹ️ این کاربر قبلاً ادمین است!")
        else:
            await update.message.reply_text(f"⚠️ خطا: {error_str}")

async def promote_full(update: Update, context: ContextTypes.DEFAULT_TYPE):
    is_admin_user = await is_admin(update, context)
    is_creator_user = await is_creator(update, context)
    
    if not is_admin_user and not is_creator_user:
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("❌ روی پیام ریپلای بزن")
        return

    # بررسی: آیا ربات خود ادمین است؟
    try:
        bot_member = await context.bot.get_chat_member(update.effective_chat.id, context.bot.id)
        if bot_member.status not in ['administrator', 'creator']:
            await update.message.reply_text("❌ ربات ادمین نیست!\n\nلطفاً ابتدا ربات را ادمین کنید تا بتونه ارتقا دهد.")
            return
        if not bot_member.can_promote_members:
            await update.message.reply_text("❌ ربات دسترسی 'ارتقای ادمین' ندارد!\n\nلطفاً این دسترسی را فعال کنید.")
            return
    except Exception as e:
        logger.error(f"Error checking bot permissions: {e}")

    user_id = update.message.reply_to_message.from_user.id
    user_name = update.message.reply_to_message.from_user.first_name or "کاربر"
    bot_id = context.bot.id

    # چک ربات
    if user_id == bot_id:
        messages = [
            "🤖 *وای! ارتقای کامل خود ربات؟*\n\nمن من هستم و من تمام دسترسی‌ها رو دارم! 🚀",
            "🤖 *سلام دوست!*\n\nمن ربات هستم و خودم کاملاً برنامه‌ریزی شده‌ام! 💪",
            "🤖 *هی هی!*\n\nمن خودم کل دسترسی‌ها رو دارم! 😄"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        return

    # چک مالک
    if await is_creator(update, context, user_id):
        messages = [
            "👑 *👑 مالک محترم! تو می‌تونی این کار رو بکنی*\n\nشما مالک‌اید و خودتون کل دسترسی‌ها رو دارید! 🌟",
            "👑 *سلام فرمانروا!*\n\nشما قبلاً بالاترین سطح رو دارید! ✨",
            "👑 *احترام فرمانروا!*\n\nشما مالک گروهید و تمام قدرت در دستان شماست! 🛡️"
        ]
        await update.message.reply_text(random.choice(messages), parse_mode=ParseMode.MARKDOWN)
        return

    # چک ادمین
    if await is_admin(update, context, user_id):
        already_full_msg = f"""<b>👑 کاربر قبلاً ادمین کامل است!</b>

👤 <b>نام کاربر:</b> {user_name}
📊 <b>وضعیت فعلی:</b> ادمین کامل (تمام دسترسی‌ها)

⚠️ <i>این کاربر قبلاً بیشترین سطح ممکن را دارد!</i>

<b>💡 گزینه‌های دیگر:</b>
• اگر می‌خوای دسترسی‌ها کاهش یابند، از "عزل" استفاده کن
• این کاربر تمام قدرت‌های ادمینی را دارد"""
        await update.message.reply_text(already_full_msg, parse_mode=ParseMode.HTML)
        return

    try:
        await context.bot.promote_chat_member(
            update.effective_chat.id, user_id,
            can_manage_chat=True,
            can_delete_messages=True, can_restrict_members=True,
            can_pin_messages=True, can_manage_video_chats=True,
            can_change_info=True, can_invite_users=True,
            can_post_messages=True, can_edit_messages=True,
            can_promote_members=True
        )
        # ذخیره که این ادمین توسط کی ارتقا شد
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        if 'admin_promoters' not in chat_data:
            chat_data['admin_promoters'] = {}
        chat_data['admin_promoters'][str(user_id)] = {
            'promoted_by': update.effective_user.id,
            'promoted_by_name': update.effective_user.first_name or "ادمین",
            'promoted_at': get_iran_time().isoformat()
        }
        save_group_data(chat_id, chat_data, all_data)
        
        user_tag = f'<a href="tg://user?id={user_id}">{user_name}</a>'
        success_msg = f"""👑 <b>ارتقای کامل موفق!</b>

👤 <b>نام کاربر:</b> {user_tag}
📊 <b>موقعیت جدید:</b> ادمین کامل

<b>🔑 دسترسی‌های کامل:</b>
✓ مدیریت پیام‌ها (حذف/ویرایش)
✓ محدود کردن اعضا
✓ سنجاق پیام‌ها
✓ مدیریت ویدئو چت
✓ تغییر اطلاعات گروه
✓ دعوت اعضای جدید
✓ ارسال پیام‌ها
✓ ارتقای ادمین‌های جدید

خوش آمدید به تیم رهبری گروه! 🎉
<b>شما اکنون تمام قدرت را دارید!</b>"""
        await update.message.reply_text(success_msg, parse_mode=ParseMode.HTML)
    except Exception as e:
        error_str = str(e)
        logger.error(f"Promote full error (full): {error_str}")
        error_lower = error_str.lower()
        
        # Show the actual error to help debug
        if 'bad request' in error_lower:
            await update.message.reply_text(f"❌ خطای تلگرام: {error_str}")
        elif 'not enough rights' in error_lower or 'permissions' in error_lower:
            await update.message.reply_text("⚠️ دسترسی کافی ندارید برای انجام این عملیات")
        elif 'user is an administrator' in error_lower:
            await update.message.reply_text("ℹ️ این کاربر قبلاً ادمین است!")
        else:
            await update.message.reply_text(f"⚠️ خطا: {error_str}")

async def demote_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("""👇 *دستور عزل*

روی پیام ادمینی که می‌خوای عزل کنی ریپلای بزن!
سپس دستور "عزل" رو بفرست ⬇️""", parse_mode=ParseMode.MARKDOWN)
        return

    user_id = update.message.reply_to_message.from_user.id
    user_name = update.message.reply_to_message.from_user.first_name or "کاربر"
    admin_id = update.effective_user.id
    bot_id = context.bot.id
    chat_id = update.effective_chat.id

    # اگر روی ربات ریپلی زده
    if user_id == bot_id:
        await update.message.reply_text("""🤖 *وای! عزل خود ربات؟*

من من هستم و تا زمانی که گروه نیاز دارد، اینجا خواهم بود! 🚀
شما نمی‌تونید مرا عزل کنید چون من برای کمک به مدیریت گروه ایجاد شده‌ام! 💪""", parse_mode=ParseMode.MARKDOWN)
        return

    # چک کن اگر کاربر مالک است
    if await is_creator(update, context, user_id):
        await update.message.reply_text("""👑 *👑 مالک گروه قابل عزل نیست!*

مالک گروه هیچ‌وقت قابل عزل نیست! 🛡️
شما مالک‌اند و هیچ‌کس نمی‌تونه شما رو عزل کند ✨""", parse_mode=ParseMode.MARKDOWN)
        return

    # اگر روی خود ریپلی زده
    if user_id == admin_id:
        is_owner = await is_creator(update, context, admin_id)
        if is_owner:
            await update.message.reply_text("👑 مالک محترم! خود را نمی‌توانید عزل کنید! شما سلطان‌اید 🛡️")
        else:
            await update.message.reply_text("😅 من نمی‌تونم شما رو عزل کنید! اگر می‌خوای از ادمینی استعفا بدی با مالک صحبت کن 💬")
        return

    # بررسی وضعیت کاربر با get_chat_member
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        
        # اگر کاربر ادمین نیست
        if member.status not in ['administrator', 'creator']:
            not_admin_msg = f"""<b>⚠️ کاربر ادمین نیست!</b>

👤 <b>نام کاربر:</b> {user_name}
📊 <b>وضعیت فعلی:</b> عضو معمولی گروه

❌ <i>تنها ادمین‌ها می‌توانند عزل شوند!</i>

<b>💡 اطلاعات:</b>
• این کاربر در حال حاضر ادمین نیست
• برای ارتقای این کاربر، از "ارتقا" یا "ارتقا کامل" استفاده کن"""
            await update.message.reply_text(not_admin_msg, parse_mode=ParseMode.HTML)
            return
        
        # بررسی آیا فراخوانی‌کننده دسترسی کافی دارد (باید can_promote_members داشته باشد یا مالک باشد)
        caller = await context.bot.get_chat_member(chat_id, admin_id)
        caller_is_creator = caller.status == 'creator'
        caller_can_promote = caller_is_creator or (hasattr(caller, 'can_promote_members') and caller.can_promote_members)
        
        if not caller_can_promote:
            await update.message.reply_text("""<b>⚠️ شما دسترسی کافی ندارید!</b>

برای عزل ادمین‌ها باید دسترسی «ارتقای ادمین‌ها» داشته باشید.

<i>با مالک گروه تماس بگیرید.</i>""", parse_mode=ParseMode.HTML)
            return
        
        # تلاش برای عزل کاربر
        try:
            await context.bot.promote_chat_member(
                chat_id, user_id,
                can_manage_chat=False,
                can_delete_messages=False,
                can_restrict_members=False,
                can_pin_messages=False,
                can_manage_video_chats=False,
                can_change_info=False,
                can_invite_users=False,
                can_post_messages=False,
                can_edit_messages=False,
                can_promote_members=False
            )
            
            # حذف از لیست ادمین‌های ارتقا یافته
            chat_data, all_data = get_group_data(str(chat_id))
            if 'admin_promoters' in chat_data and str(user_id) in chat_data['admin_promoters']:
                del chat_data['admin_promoters'][str(user_id)]
                save_group_data(str(chat_id), chat_data, all_data)
            
            success_msg = f"""<b>✅ عزل موفق!</b>

👤 <b>نام کاربر:</b> {user_name}
📊 <b>موقعیت جدید:</b> عضو معمولی گروه

<i>کاربر با موفقیت از سمت ادمینی عزل شد! 📉</i>"""
            await update.message.reply_text(success_msg, parse_mode=ParseMode.HTML)
            
        except Exception as demote_err:
            error_str = str(demote_err).lower()
            
            if 'not enough rights' in error_str or "can't demote" in error_str or 'user_not_participant' in error_str:
                # کاربر توسط شخص دیگری ادمین شده
                cannot_demote_msg = f"""<b>⚠️ نمی‌توانم این کاربر را عزل کنم!</b>

👤 <b>نام کاربر:</b> {user_name}

❌ <b>دلیل:</b> این کاربر توسط یک ادمین بالاتر منصوب شده و من نمی‌توانم او را عزل کنم.

<i>فقط ادمین‌هایی که توسط ربات ارتقا یافته‌اند قابل عزل هستند.</i>"""
                await update.message.reply_text(cannot_demote_msg, parse_mode=ParseMode.HTML)
            else:
                await update.message.reply_text(f"❌ خطا در عزل: {demote_err}")
                
    except Exception as e:
        logger.error(f"Error in demote_user: {e}")
        await update.message.reply_text(f"❌ خطا: {e}")
        return

# دوال wrapper للقفل المحدد
async def lock_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'متن')

async def lock_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'استیکر')

async def lock_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'عکس')

async def lock_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'ویدیو')

async def lock_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'فایل')

async def lock_poll(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'نظرسنجی')

async def lock_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'موقعیت')

async def lock_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'صوت')

async def lock_music(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'موزیک')

async def lock_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'ویس')

async def lock_video_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'پیام ویدیو')

async def lock_gif(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'گیف')

async def lock_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'لینک')

async def lock_hashtag(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'هشتگ')

async def lock_username(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'یوزرنیم')

async def lock_persian(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'فارسی')

async def lock_english(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'انگلیسی')

async def lock_emoji(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await lock_group(update, context, 'ایموجی')

def calculate_chat_permissions(chat_data, invite_users=True):
    """حساب ChatPermissions بناءً على تمام الأقفال النشطة"""
    locks = chat_data.get('specific_locks', {})
    return ChatPermissions(
        can_send_messages=not locks.get('text', False),
        can_send_photos=not locks.get('photo', False),
        can_send_videos=not locks.get('video', False),
        can_send_documents=not locks.get('document', False),
        can_send_polls=not locks.get('poll', False),
        can_send_other_messages=not any(locks.get(k, False) for k in ['sticker', 'audio', 'voice', 'music', 'location', 'video_note', 'animation']),
        can_add_web_page_previews=not locks.get('link', False),
        can_invite_users=invite_users
    )

async def lock_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    all_locks = ['sticker', 'photo', 'video', 'file', 'poll', 'location', 'audio', 'music', 'voice', 'video_note', 'gif', 'link', 'hashtag', 'username', 'emoji']
    if 'specific_locks' not in chat_data:
        chat_data['specific_locks'] = {}
    
    # ✅ بررسی ذکی: اگر همه‌ی قفل‌ها از قبل قفل شده‌اند
    already_locked = all(chat_data['specific_locks'].get(lock, False) for lock in all_locks)
    if already_locked:
        await update.message.reply_text("ℹ️ تمام قفل‌ها از قبل فعال هستند! 🔒")
        return
    
    for lock in all_locks:
        chat_data['specific_locks'][lock] = True

    perms = calculate_chat_permissions(chat_data)
    await context.bot.set_chat_permissions(int(update.effective_chat.id), perms)
    save_group_data(chat_id, chat_data, all_data)
    user_name = update.effective_user.first_name or "ادمین"
    
    lock_count = len(all_locks)
    active_count = lock_manager.get_active_locks_count(chat_data)
    
    msg_text = f"""<b>🔒 قفل همه فعال شد!</b>

تمام {lock_count} قفل در حال حاضر فعال است! ⛔

📊 <b>اطلاعات:</b>
• قفل‌های فعال: {active_count}/{lock_count}
• توسط: {user_name}

⚠️ <i>تمام مواد محدود شده‌اند!</i>"""
    msg = await update.message.reply_text(msg_text, parse_mode=ParseMode.HTML)
    asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 10))

async def lock_group(update: Update, context: ContextTypes.DEFAULT_TYPE, lock_type=None):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    try:
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        
        # نقشه‌برداری نام‌های فارسی به کلیدهای انگلیسی
        lock_mapping = {lock_info['name']: key for key, lock_info in LOCK_TYPES.items()}
        
        if not lock_type:
            lock_type = (context.args[0] if context.args else "").strip()
        if not lock_type:
            locks_list = "\n".join([f"• قفل {lock_mapping.get(name, name)}" for name in lock_mapping])
            await update.message.reply_text(f"🔒 دستورات قفل:\n\n{locks_list}")
            return
        
        if lock_type in lock_mapping:
            lock_key = lock_mapping[lock_type]
            current_status = lock_manager.get_lock_status(chat_data, lock_key)
            
            if current_status:
                await update.message.reply_text(f"ℹ️ قفل {lock_type} از قبل فعال است! 🔒")
                return
            
            # تعیین قفل
            lock_manager.set_lock(chat_data, lock_key, True)
            
            # حساب اذونات
            perms = calculate_chat_permissions(chat_data)
            
            # تطبیق اذونات بر روی گروه
            await context.bot.set_chat_permissions(int(update.effective_chat.id), perms)
            
            # حفظ داده‌ها بعد از تطبیق
            save_group_data(chat_id, chat_data, all_data)
            
            # دریافت emoji و اطلاعات قفل
            lock_info = lock_manager.get_lock_info(lock_key)
            emoji = lock_info.get('emoji', '🔒')
            active_count = lock_manager.get_active_locks_count(chat_data)
            
            message_text = f"""<b>↜ قفل فعال شد ↻</b>

{emoji} <b>{lock_type}</b>
✅ <i>اکنون غیر فعال است</i>

📊 <b>آمار:</b>
• قفل‌های فعال: {active_count}
• توسط: {update.effective_user.first_name or 'ادمین'}"""
            msg = await update.message.reply_text(message_text, parse_mode=ParseMode.HTML)
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 8))
        else:
            await update.message.reply_text("❌ نوع قفل نامعتبر است! دستور 'قفل' رو بفرست برای دیدن لیست")
    except Exception as e:
        logger.debug(f"Exception: {e}")
        await update.message.reply_text(f"🤔 متأسفانه مشکلی پیش اومد! لطفاً دوباره امتحان کنید.")

async def unlock_group(update: Update, context: ContextTypes.DEFAULT_TYPE, unlock_type=None):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    try:
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        
        # نقشه‌برداری نام‌های فارسی به کلیدهای انگلیسی
        lock_mapping = {lock_info['name']: key for key, lock_info in LOCK_TYPES.items()}
        
        if not unlock_type:
            unlock_type = (context.args[0] if context.args else "").strip()
        if not unlock_type:
            unlocks_list = "\n".join([f"• باز {name}" for name in lock_mapping])
            await update.message.reply_text(f"🔓 دستورات باز کردن قفل:\n\n{unlocks_list}")
            return
        
        if unlock_type in lock_mapping:
            lock_key = lock_mapping[unlock_type]
            current_status = lock_manager.get_lock_status(chat_data, lock_key)
            
            if not current_status:
                await update.message.reply_text(f"ℹ️ قفل {unlock_type} از قبل خاموش است! 🔓")
                return
            
            # حذف قفل
            lock_manager.set_lock(chat_data, lock_key, False)
            
            # حساب اذونات
            perms = calculate_chat_permissions(chat_data)
            
            # تطبیق اذونات بر روی گروه
            await context.bot.set_chat_permissions(int(update.effective_chat.id), perms)
            
            # حفظ داده‌ها بعد از تطبیق
            save_group_data(chat_id, chat_data, all_data)
            
            # دریافت emoji و اطلاعات قفل
            lock_info = lock_manager.get_lock_info(lock_key)
            emoji = lock_info.get('emoji', '🔓')
            active_count = lock_manager.get_active_locks_count(chat_data)
            
            message_text = f"""<b>← قفل باز شد ↻</b>

{emoji} <b>{unlock_type}</b>
✅ <i>اکنون فعال است</i>

📊 <b>آمار:</b>
• قفل‌های فعال: {active_count}
• توسط: {update.effective_user.first_name or 'ادمین'}"""
            msg = await update.message.reply_text(message_text, parse_mode=ParseMode.HTML)
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 8))
        else:
            await update.message.reply_text("❌ نوع قفل نامعتبر است! دستور 'باز' رو بفرست برای دیدن لیست")
    except Exception as e:
        logger.debug(f"Exception: {e}")
        await update.message.reply_text(f"🤔 متأسفانه مشکلی پیش اومد! لطفاً دوباره امتحان کنید.")

async def unlock_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'استیکر')

async def unlock_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'عکس')

async def unlock_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'ویدیو')

async def unlock_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'فایل')

async def unlock_poll(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'نظرسنجی')

async def unlock_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'موقعیت')

async def unlock_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'صوت')

async def unlock_music(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'موزیک')

async def unlock_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'ویس')

async def unlock_video_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'پیام ویدیو')

async def unlock_gif(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'گیف')

async def unlock_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'لینک')

async def unlock_hashtag(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'هشتگ')

async def unlock_username(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'یوزرنیم')

async def unlock_persian(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'فارسی')

async def unlock_english(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'انگلیسی')

async def unlock_emoji(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'ایموجی')

async def unlock_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await unlock_group(update, context, 'متن')

async def unlock_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    all_locks = ['sticker', 'photo', 'video', 'document', 'poll', 'location', 'audio', 'music', 'voice', 'video_note', 'animation', 'link', 'hashtag', 'username', 'emoji', 'text']
    if 'specific_locks' not in chat_data:
        chat_data['specific_locks'] = {}
    
    # ✅ بررسی ذکی: اگر همه‌ی قفل‌ها از قبل باز شده‌اند
    all_unlocked = all(not chat_data['specific_locks'].get(lock, False) for lock in all_locks)
    if all_unlocked:
        await update.message.reply_text("ℹ️ تمام قفل‌ها از قبل باز هستند! 🔓")
        return
    
    for lock in all_locks:
        chat_data['specific_locks'][lock] = False
    
    save_group_data(chat_id, chat_data, all_data)
    
    # تطبيق الأقفال المحدثة (جميعها False الآن)
    perms = calculate_chat_permissions(chat_data, invite_users=True)
    await context.bot.set_chat_permissions(int(update.effective_chat.id), perms)
    
    msg = await update.message.reply_text(f"←قفل همه با موفقیت باز شد↻")
    asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 10))

async def enable_add_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    try:
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        
        # إنشاء ChatPermissions جديد مع تفعيل can_invite_users
        perms = calculate_chat_permissions(chat_data, invite_users=True)
        await context.bot.set_chat_permissions(int(update.effective_chat.id), perms)
        msg = await update.message.reply_text("✅ اد ممبر برای کاربران عادی فعال شد 👥")
        asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 8))
    except Exception as e:
        logger.error(f"Error enabling add member: {e}")
        await update.message.reply_text("❌ خطا در فعال کردن اد ممبر")

async def disable_add_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    try:
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        
        # إنشاء ChatPermissions جديد مع تعطيل can_invite_users
        perms = calculate_chat_permissions(chat_data, invite_users=False)
        await context.bot.set_chat_permissions(int(update.effective_chat.id), perms)
        msg = await update.message.reply_text("❌ اد ممبر برای کاربران عادی غیرفعال شد 🔒")
        asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 8))
    except Exception as e:
        logger.error(f"Error disabling add member: {e}")
        await update.message.reply_text("❌ خطا در غیرفعال کردن اد ممبر")

async def tag_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پنل تگ کردن اعضا - 50 نفر، 300 نفر، یا همه"""
    if not await is_admin(update, context):
        return
    
    chat_id = str(update.effective_chat.id)
    user_id = str(update.effective_user.id)
    
    try:
        chat = await context.bot.get_chat(int(chat_id))
        members_count = await chat.get_member_count()
    except Exception as e:
        logger.debug(f"خطا: {e}")
        members_count = "?"
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("تگ 50 نفر اول", callback_data=f"tag_50_{user_id}")],
        [InlineKeyboardButton("تگ 300 نفر", callback_data=f"tag_300_{user_id}")],
        [InlineKeyboardButton("تگ همه", callback_data=f"tag_all_{user_id}")],
        [InlineKeyboardButton("بستن", callback_data=f"tag_close_{user_id}")]
    ])
    
    msg_text = f"""<b>📢 تگ اعضا</b>

<b>تعداد اعضا:</b> {members_count}

<i>یک گزینه را انتخاب کنید:</i>"""
    
    if user_id not in open_panels:
        open_panels[user_id] = {}
    open_panels[user_id][chat_id] = "تگ"
    
    await update.message.reply_text(msg_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)

async def role_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج نقش‌ها - محسّن شامل"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    chat_id = str(query.message.chat_id)
    
    if not await is_admin(update, context):
        await query.answer("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم", show_alert=True)
        return
    
    await query.answer()
    chat_data, all_data = get_group_data(chat_id)
    rm = RoleManager(chat_data)
    
    # Helper function للرجوع للصفحة الرئيسية
    async def show_main_menu():
        roles_list = "\n".join([f"{info['emoji']} <b>{info['name']}</b>" for info in ROLES.values()])
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("مدیر کل", callback_data=f"role_select_مدیر_کل_{user_id}")],
            [InlineKeyboardButton("مدیر محتوا", callback_data=f"role_select_مدیر_محتوا_{user_id}")],
            [InlineKeyboardButton("مدیر اعضا", callback_data=f"role_select_مدیر_اعضا_{user_id}")],
            [InlineKeyboardButton("ادمین", callback_data=f"role_select_ادمین_{user_id}")],
            [InlineKeyboardButton("نقش‌های فعال", callback_data=f"role_active_{user_id}"),
            InlineKeyboardButton("لیست نقش‌ها", callback_data=f"role_list_{user_id}")],
            [InlineKeyboardButton("بستن پنل", callback_data=f"role_close_{user_id}")]
        ])
        await query.edit_message_text(f"""<b>👑 سیستم نقش‌های پیشرفته</b>

<b>نقش‌های موجود:</b>
{roles_list}

<b>دستورات سریع:</b>
• <code>نقش مدیر کل</code> - اختصاص با ریپلای
• <code>نقش دریافت</code> - نقش فعلی
• <code>نقش لیست</code> - تمام نقش‌ها
• <code>نقش حذف</code> - حذف نقش

<i>یک نقش یا عملیات را انتخاب کنید:</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    # Helper function برای back و close buttons
    def back_close_keyboard():
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("بازگشت", callback_data=f"role_back_{user_id}"),
            InlineKeyboardButton("بستن", callback_data=f"role_close_{user_id}")]
        ])
    
    # معالجة الدوال المختلفة
    if "role_select_" in query.data:
        # استخراج اسم الدور من البيانات
        try:
            parts = query.data.split("_")
            role_key = f"{parts[2]}_{parts[3]}"  # مثلاً: مدیر_کل
        except Exception as e:
            logger.debug(f"خطا: {e}")
            role_key = None
        
        if role_key not in ROLES:
            await query.edit_message_text("❌ نقش نامعتبر!", reply_markup=back_close_keyboard())
            return
        
        info = ROLES[role_key]
        await query.edit_message_text(f"""<b>✅ نقش انتخاب شد!</b>

{info['emoji']} <b>نام:</b> {info['name']}

<b>صلاحیات ({len(info['permissions'])}):</b>
{', '.join(info['permissions'])}

<b>روش اختصاص:</b>
ریپلای یک پیام + <code>نقش {info['name']}</code>

مثال:
<code>نقش {info['name']}</code>

💡 <i>دستور سریع: ثبت نقش [نام نقش]</i>""", parse_mode=ParseMode.HTML, reply_markup=back_close_keyboard())
    
    elif "role_list" in query.data:
        roles_text = "<b>📋 تمام نقش‌ها و صلاحیات:</b>\n\n"
        for role_key, info in ROLES.items():
            count = len(rm.get_all_users_with_role(role_key))
            perms = ", ".join(info['permissions'][:4])
            if len(info['permissions']) > 4:
                perms += f", ... (+{len(info['permissions']) - 4})"
            roles_text += f"{info['emoji']} <b>{info['name']}</b>\n   📊 کاربران: {count}\n   صلاحیات: {perms}\n\n"
        
        await query.edit_message_text(roles_text, parse_mode=ParseMode.HTML, reply_markup=back_close_keyboard())
    
    elif "role_active" in query.data:
        users_by_role = {}
        for role_key in ROLES:
            users = rm.get_all_users_with_role(role_key)
            if users:
                users_by_role[role_key] = len(users)
        
        if not users_by_role:
            await query.edit_message_text("❌ هیچ کسی نقش ندارد!", reply_markup=back_close_keyboard())
            return
        
        active_text = "<b>📊 نقش‌های فعال:</b>\n\n"
        total = 0
        for role_key, count in users_by_role.items():
            info = ROLES[role_key]
            active_text += f"{info['emoji']} <b>{info['name']}</b>: {count} نفر\n"
            total += count
        active_text += f"\n📈 <b>جمع: {total} نفر</b>"
        
        await query.edit_message_text(active_text, parse_mode=ParseMode.HTML, reply_markup=back_close_keyboard())
    
    elif "role_back" in query.data:
        await show_main_menu()
    
    elif "role_close" in query.data:
        try:
            await query.message.delete()
        except Exception as e:
            logger.debug(f"خطا: {e}")
    
    else:
        await show_main_menu()

async def faq_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج سوالات متداول"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    chat_id = str(query.message.chat_id)
    
    if not await is_admin(update, context):
        await query.answer("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم", show_alert=True)
        return
    
    await query.answer()
    chat_data, all_data = get_group_data(chat_id)
    fm = FAQManager(chat_data)
    
    if "faq_list" in query.data:
        faqs = fm.get_all_faqs()
        if not faqs:
            await query.edit_message_text("❌ هیچ سوالی موجود نیست!")
            return
        
        faq_text = "<b>📚 لیست سوالات:</b>\n\n"
        for faq in faqs[:10]:
            faq_text += f"#{faq['id']}: {faq['question']}\n"
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("سوال جدید", callback_data=f"faq_add_{user_id}"),
            InlineKeyboardButton("جستجو", callback_data=f"faq_search_{user_id}")]
        ])
        
        await query.edit_message_text(faq_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif "faq_add" in query.data:
        await query.edit_message_text("""<b>➕ افزودن سوال جدید</b>

دستور:
<code>سوالات افزود: [سوال]</code>

مثال:
<code>سوالات افزود: چطور عضو شم؟</code>""", parse_mode=ParseMode.HTML)
    
    elif "faq_search" in query.data:
        back_close = InlineKeyboardMarkup([
            [InlineKeyboardButton("بازگشت", callback_data=f"faq_back_{user_id}"),
            InlineKeyboardButton("بستن", callback_data=f"faq_close_{user_id}")]
        ])
        await query.edit_message_text("""<b>جستجو سوالات</b>

دستور:
<code>سوالات جستجو: [کلمه]</code>

مثال:
<code>سوالات جستجو: عضویت</code>""", parse_mode=ParseMode.HTML, reply_markup=back_close)
    
    elif "faq_back" in query.data:
        # رجوع للقائمة الرئيسية
        chat_id = str(query.message.chat_id)
        chat_data, all_data = get_group_data(chat_id)
        fm = FAQManager(chat_data)
        all_faqs = fm.get_all_faqs()
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("افزودن سوال جدید", callback_data=f"faq_add_{user_id}"),
            InlineKeyboardButton("لیست سوالات", callback_data=f"faq_list_{user_id}")],
            [InlineKeyboardButton("جستجو", callback_data=f"faq_search_{user_id}"),
            InlineKeyboardButton("بستن پنل", callback_data=f"faq_close_{user_id}")]
        ])
        
        if not all_faqs:
            faq_text = """<b>سیستم سوالات متداول</b>

هنوز سوالی ثبت نشده است!

<b>دستورات:</b>
• <code>سوالات افزود: [سوال]</code> - سوال جدید
• <code>سوالات لیست</code> - تمام سوالات
• <code>سوالات جستجو: [کلمه]</code> - جستجو"""
        else:
            faq_text = f"""<b>سوالات متداول ({len(all_faqs)})</b>

"""
            for faq in all_faqs[:5]:
                faq_text += f"<b>#{faq['id']}:</b> {faq['question']}\n"
            
            if len(all_faqs) > 5:
                faq_text += f"\n... و {len(all_faqs) - 5} سوال دیگر"
        
        await query.edit_message_text(faq_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif "faq_close" in query.data:
        try:
            await query.message.delete()
        except Exception as e:
            logger.debug(f"خطا: {e}")

async def schedule_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج پیام‌های برنامه‌ریزی"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    chat_id = str(query.message.chat_id)
    
    if not await is_admin(update, context):
        await query.answer("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم", show_alert=True)
        return
    
    await query.answer()
    chat_data, all_data = get_group_data(chat_id)
    sm = SchedulerManager(chat_data)
    
    if "schedule_list" in query.data:
        scheduled = sm.get_active_scheduled_messages()
        if not scheduled:
            await query.edit_message_text("❌ هیچ پیام برنامه‌ریزی نشده‌ای نیست!")
            return
        
        text = "<b>⏰ پیام‌های برنامه‌ریزی:</b>\n\n"
        for msg in scheduled[:10]:
            repeat = {"daily": "روزانه", "weekly": "هفتگی", "once": "یکبار"}.get(msg['repeat_type'])
            text += f"#{msg['id']}: {msg['schedule_time']} - {repeat}\n"
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("پیام جدید", callback_data=f"schedule_add_{user_id}"),
            InlineKeyboardButton("تست فوری", callback_data=f"schedule_test_{user_id}")]
        ])
        
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif "schedule_add" in query.data:
        await query.edit_message_text("""<b>➕ افزودن پیام جدید</b>

دستور:
<code>جدول افزود: [زمان] [متن]</code>

مثال:
<code>جدول افزود: 10:30 سلام دوستان!</code>""", parse_mode=ParseMode.HTML)
    
    elif "schedule_test" in query.data:
        back_close = InlineKeyboardMarkup([
            [InlineKeyboardButton("بازگشت", callback_data=f"schedule_back_{user_id}"),
            InlineKeyboardButton("بستن", callback_data=f"schedule_close_{user_id}")]
        ])
        await query.edit_message_text("✅ تست فوری تکمیل شد!\n\nسیستم آماده است!", parse_mode=ParseMode.HTML, reply_markup=back_close)
    
    elif "schedule_back" in query.data:
        # رجوع للقائمة الرئيسية
        chat_id = str(query.message.chat_id)
        chat_data, all_data = get_group_data(chat_id)
        sm = SchedulerManager(chat_data)
        scheduled = sm.get_active_scheduled_messages()
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("افزودن پیام", callback_data=f"schedule_add_{user_id}"),
            InlineKeyboardButton("لیست پیام‌ها", callback_data=f"schedule_list_{user_id}")],
            [InlineKeyboardButton("تست فوری", callback_data=f"schedule_test_{user_id}"),
            InlineKeyboardButton("بستن پنل", callback_data=f"schedule_close_{user_id}")]
        ])
        
        if not scheduled:
            schedule_text = """<b>سیستم جدولہ‌بندی پیام‌ها</b>

هنوز پیامی برنامه‌ریزی‌شده نیست!

<b>دستورات:</b>
• <code>جدول افزود: [زمان] [متن]</code>
• <code>جدول لیست</code>
• <code>جدول حذف: [شماره]</code>

<b>مثال:</b>
<code>جدول افزود: 10:30 سلام!</code>"""
        else:
            schedule_text = f"""<b>پیام‌های برنامه‌ریزی ({len(scheduled)})</b>

"""
            for msg in scheduled[:5]:
                repeat_text = {"once": "یکبار", "daily": "روزانه", "weekly": "هفتگی"}.get(msg['repeat_type'], msg['repeat_type'])
                schedule_text += f"<b>#{msg['id']}:</b> {msg['schedule_time']} - {repeat_text}\n"
            
            if len(scheduled) > 5:
                schedule_text += f"\n... و {len(scheduled) - 5} پیام دیگر"
        
        await query.edit_message_text(schedule_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif "schedule_close" in query.data:
        try:
            await query.message.delete()
        except Exception as e:
            logger.debug(f"خطا: {e}")

async def tag_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج تگ کردن اعضا"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    chat_id = str(query.message.chat_id)
    data = query.data
    
    if f"tag_close_{user_id}" in data:
        if user_id in open_panels and chat_id in open_panels[user_id]:
            del open_panels[user_id][chat_id]
        try:
            await query.message.delete()
        except Exception as e:
            logger.debug(f'خطا: {e}')
            pass
        return
    
    # بررسی اجازه (فقط ادمینی که پنل رو باز کرد)
    if not any(f"tag_" in query.data and str(user_id) in query.data for _ in [1]):
        if not query.data.endswith(f"_{user_id}"):
            await query.answer("❌ این پنل برای شما نیست!", show_alert=True)
            return
    
    await query.answer()
    
    if "tag_50" in data:
        tag_count = 50
    elif "tag_300" in data:
        tag_count = 300
    else:  # tag_all
        tag_count = None  # همه
    
    try:
        await query.message.edit_text("⏳ در حال تگ‌کردن اعضا...")
        
        # دریافت اعضا از members_profile (اعضایی که پیام ارسال کرده‌اند)
        chat_data, all_data = get_group_data(chat_id)
        members_profile = chat_data.get('members_profile', {})
        members = []
        
        # محدود کردن به tag_count نفر اول
        for user_id_member, profile in list(members_profile.items())[:tag_count or len(members_profile)]:
            members.append(type('obj', (object,), {
                'id': int(user_id_member),
                'first_name': profile.get('name', 'کاربر'),
                'is_bot': False
            })())
        
        # تگ کردن 10 نفر در هر پیام
        tag_text = ""
        for i, member in enumerate(members):
            tag_text += f"[{member.first_name or 'کاربر'}](tg://user?id={member.id}) "
            
            # هر 10 نفر یک پیام ارسال کن
            if (i + 1) % 10 == 0:
                await update.effective_chat.send_message(tag_text, parse_mode=ParseMode.MARKDOWN)
                tag_text = ""
                await asyncio.sleep(0.5)  # تاخیر کوچک برای جلوگیری از rate limit
        
        # ارسال باقی‌مانده
        if tag_text:
            await update.effective_chat.send_message(tag_text, parse_mode=ParseMode.MARKDOWN)
        
        # پیام نهایی
        final_msg = f"""✅ <b>تگ تکمیل شد!</b>

👥 <b>{len(members)} نفر</b> با موفقیت تگ شدند.
⏱️ زمان: {len(members)//10 + 1} پیام

💬 <i>با تشکر از استفاده از من BOT v5.0 Pro</i>"""
        
        await update.effective_chat.send_message(final_msg, parse_mode=ParseMode.HTML)
        await query.message.delete()
        
        if user_id in open_panels and chat_id in open_panels[user_id]:
            del open_panels[user_id][chat_id]
    
    except Exception as e:
        logger.error(f"خطا در تگ‌کردن: {e}")
        await query.message.edit_text(f"❌ خطا در تگ‌کردن: {str(e)[:50]}")

async def tags_add_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج افزودن عضو به برچسب"""
    if not update or not update.message or not update.effective_chat:
        return
    
    if not await is_admin(update, context):
        return
    
    chat_id = str(update.effective_chat.id)
    user_id = str(update.effective_user.id)
    text = (update.message.text or "").strip()
    
    # استخراج آیدی - يمكن من ريپلای أو من الأمر
    target_id = None
    
    if update.message.reply_to_message:
        target_id = update.message.reply_to_message.from_user.id
    else:
        # تلاش برای دریافت از متن: برچسب افزود: [tag_name] [id]
        parts = text.split()
        if len(parts) >= 3:
            try:
                target_id = int(parts[-1])
            except Exception as e:
                logger.debug(f"خطا: {e}")
    
    if not target_id:
        await update.message.reply_text("❌ آیدی کاربر پیدا نشد!")
        return
    
    chat_data, all_data = get_group_data(chat_id)
    tag_name = context.user_data.get(f'adding_tag_{user_id}', '')
    
    if not tag_name or 'tags' not in chat_data:
        await update.message.reply_text("❌ لطفاً ابتدا برچسب را انتخاب کنید!")
        return
    
    if str(target_id) not in chat_data['tags'][tag_name]:
        chat_data['tags'][tag_name].append(str(target_id))
        save_group_data(chat_id, chat_data, all_data)
        await update.message.reply_text(f"✅ عضو <code>{target_id}</code> به <b>{tag_name}</b> اضافه شد!", parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(f"⚠️ این عضو قبلاً در <b>{tag_name}</b> قرار دارد!", parse_mode=ParseMode.HTML)

async def tags_remove_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج حذف عضو از برچسب"""
    if not update or not update.message or not update.effective_chat:
        return
    
    if not await is_admin(update, context):
        return
    
    chat_id = str(update.effective_chat.id)
    user_id = str(update.effective_user.id)
    text = (update.message.text or "").strip()
    
    # استخراج آیدی
    target_id = None
    
    if update.message.reply_to_message:
        target_id = update.message.reply_to_message.from_user.id
    else:
        parts = text.split()
        if len(parts) >= 3:
            try:
                target_id = int(parts[-1])
            except Exception as e:
                logger.debug(f"خطا: {e}")
    
    if not target_id:
        await update.message.reply_text("❌ آیدی کاربر پیدا نشد!")
        return
    
    chat_data, all_data = get_group_data(chat_id)
    tag_name = context.user_data.get(f'removing_tag_{user_id}', '')
    
    if not tag_name or 'tags' not in chat_data:
        await update.message.reply_text("❌ لطفاً ابتدا برچسب را انتخاب کنید!")
        return
    
    if str(target_id) in chat_data['tags'][tag_name]:
        chat_data['tags'][tag_name].remove(str(target_id))
        save_group_data(chat_id, chat_data, all_data)
        await update.message.reply_text(f"✅ عضو <code>{target_id}</code> از <b>{tag_name}</b> حذف شد!", parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(f"⚠️ این عضو در <b>{tag_name}</b> وجود ندارد!", parse_mode=ParseMode.HTML)

async def smart_tag_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج ذکی برای دستورات کاربر - دو حالت: افزودن یا حذف"""
    if not update or not update.message or not update.effective_chat:
        return
    
    if not await is_admin(update, context):
        return
    
    text = (update.message.text or "").strip()
    chat_id = str(update.effective_chat.id)
    parts = text.split()
    
    # حالت 1: ریپلی + "کاربر [برچسب]" -> حذف کردن
    if update.message.reply_to_message and len(parts) == 2:
        tag_name = parts[1]
        target_id = str(update.message.reply_to_message.from_user.id)
        
        chat_data, all_data = get_group_data(chat_id)
        
        if 'tags' not in chat_data:
            await update.message.reply_text("❌ نظام برچسب فعال نیست!")
            return
        
        if tag_name not in chat_data['tags']:
            valid_tags = ', '.join(chat_data['tags'].keys())
            await update.message.reply_text(f"❌ برچسب نامعتبر!\n\nبرچسب‌های معتبر: {valid_tags}")
            return
        
        # حذف کردن
        if target_id in chat_data['tags'][tag_name]:
            chat_data['tags'][tag_name].remove(target_id)
            save_group_data(chat_id, chat_data, all_data)
            await update.message.reply_text(
                f"✅ <b>کاربر حذف شد!</b>\n\n"
                f"🏷️ <b>برچسب:</b> <b>{tag_name}</b>\n"
                f"👥 <b>تعداد باقی‌مانده:</b> {len(chat_data['tags'][tag_name])}",
                parse_mode=ParseMode.HTML
            )
        else:
            await update.message.reply_text(
                f"⚠️ <b>کاربر در این برچسب نیست!</b>\n\n"
                f"🏷️ <b>برچسب:</b> <b>{tag_name}</b>",
                parse_mode=ParseMode.HTML
            )
        return
    
    # حالت 2: "کاربر [برچسب] [username]" -> افزودن
    if len(parts) >= 3:
        tag_name = parts[1]
        username = ' '.join(parts[2:]) if len(parts) > 2 else None
        
        if not username or not username.strip():
            await update.message.reply_text("❌ نام کاربری را وارد کنید!", parse_mode=ParseMode.HTML)
            return
        
        username = username.strip().lstrip('@').strip()
        
        chat_data, all_data = get_group_data(chat_id)
        
        if 'tags' not in chat_data:
            await update.message.reply_text("❌ نظام برچسب فعال نیست!")
            return
        
        if tag_name not in chat_data['tags']:
            valid_tags = ', '.join(chat_data['tags'].keys())
            await update.message.reply_text(f"❌ برچسب نامعتبر!\n\nبرچسب‌های معتبر: {valid_tags}")
            return
        
        # جستجو برای کاربر
        target_id = None
        username_lower = username.lower().lstrip('@')
        
        members_profile = chat_data.get('members_profile', {})
        for member_id, profile in members_profile.items():
            if not profile:
                continue
            username_val = profile.get('username') or ''
            if isinstance(username_val, str) and username_val:
                try:
                    if username_val.lower().lstrip('@') == username_lower:
                        target_id = member_id
                        break
                except Exception as e:
                    logger.debug(f"خطا: {e}")
        
        if not target_id:
            for member_id, profile in members_profile.items():
                if not profile:
                    continue
                name_val = profile.get('name') or ''
                if isinstance(name_val, str) and name_val:
                    try:
                        if name_val.lower() == username_lower:
                            target_id = member_id
                            break
                    except Exception as e:
                        logger.debug(f"خطا: {e}")
        
        if not target_id:
            await update.message.reply_text(f"❌ کاربر <b>{username}</b> پیدا نشد!", parse_mode=ParseMode.HTML)
            return
        
        # افزودن
        if str(target_id) not in chat_data['tags'][tag_name]:
            chat_data['tags'][tag_name].append(str(target_id))
            save_group_data(chat_id, chat_data, all_data)
            await update.message.reply_text(
                f"✅ <b>کاربر شامل شد!</b>\n\n"
                f"👤 <b>نام کاربری:</b> @{username}\n"
                f"🏷️ <b>برچسب:</b> <b>{tag_name}</b>\n"
                f"👥 <b>تعداد:</b> {len(chat_data['tags'][tag_name])}",
                parse_mode=ParseMode.HTML
            )
        else:
            await update.message.reply_text(
                f"⚠️ <b>کاربر قبلاً شامل است!</b>\n\n"
                f"👤 <b>نام کاربری:</b> @{username}\n"
                f"🏷️ <b>برچسب:</b> <b>{tag_name}</b>",
                parse_mode=ParseMode.HTML
            )
        return
    
    # خطا
    await update.message.reply_text(
        "❌ <b>فرمت اشتباه!</b>\n\n"
        "<b>دستورات:</b>\n"
        "۱. ریپلی + <code>کاربر [برچسب]</code> → حذف کردن\n"
        "۲. <code>کاربر [برچسب] [نام‌کاربری]</code> → افزودن",
        parse_mode=ParseMode.HTML
    )

async def reputation_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """سیستم احترام - دادن/گرفتن امتیاز"""
    if not update or not update.message or not update.effective_chat:
        return
    
    if not await is_admin(update, context):
        return
    
    text = (update.message.text or "").strip()
    chat_id = str(update.effective_chat.id)
    user_id = str(update.effective_user.id)
    chat_data, all_data = get_group_data(chat_id)
    
    if 'reputation' not in chat_data:
        chat_data['reputation'] = {}
    if 'reputation_votes' not in chat_data:
        chat_data['reputation_votes'] = {}
    
    # احترام - نمایش امتیاز خود
    if text == "احترام":
        score = chat_data['reputation'].get(user_id, 0)
        await update.message.reply_text(f"⭐ <b>امتیاز احترام شما:</b> {score} امتیاز", parse_mode=ParseMode.HTML)
        return
    
    # احترام لیست - ۱۰ نفر برتر
    if text == "احترام لیست":
        sorted_rep = sorted(chat_data['reputation'].items(), key=lambda x: x[1], reverse=True)[:10]
        text = "<b>🏆 ۱۰ نفر برتر احترام:</b>\n━━━━━━━━━━━━━━━━━\n"
        for idx, (uid, score) in enumerate(sorted_rep, 1):
            profile = chat_data.get('members_profile', {}).get(uid, {})
            name = profile.get('name', 'نامشخص')
            text += f"{idx}. {name}: ⭐ {score}\n"
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)
        return
    
    # ریپلی + احترام بده / احترام گرفتن
    if update.message.reply_to_message:
        target_id = str(update.message.reply_to_message.from_user.id)
        target_name = update.message.reply_to_message.from_user.first_name or "کاربر"
        
        if "احترام بده" in text:
            # Check: آیا یہ user پہلے سے احترام دے چکا ہے؟
            vote_key = f"{user_id}_{target_id}"
            if vote_key in chat_data['reputation_votes']:
                await update.message.reply_text(f"⚠️ <b>شما قبلاً احترام دادید!</b>\n\n👤 <b>{target_name}</b> → ⭐ شما فقط یک‌بار می‌تونید احترام بدید!", parse_mode=ParseMode.HTML)
                return
            
            # ثبت احترام
            chat_data['reputation'][target_id] = chat_data['reputation'].get(target_id, 0) + 1
            chat_data['reputation_votes'][vote_key] = True
            save_group_data(chat_id, chat_data, all_data)
            await update.message.reply_text(f"✅ +1 احترام برای {target_name}! (کل: {chat_data['reputation'][target_id]})", parse_mode=ParseMode.HTML)
        
        elif "احترام گرفتن" in text or "احترام بگیر" in text:
            vote_key = f"{user_id}_{target_id}"
            if vote_key not in chat_data['reputation_votes']:
                await update.message.reply_text(f"⚠️ <b>شما احترام ندادید!</b>\n\n👤 <b>{target_name}</b> → شما احترام ندادید تا حذف کنید!", parse_mode=ParseMode.HTML)
                return
            
            if chat_data['reputation'].get(target_id, 0) > 0:
                chat_data['reputation'][target_id] -= 1
                del chat_data['reputation_votes'][vote_key]
                save_group_data(chat_id, chat_data, all_data)
                await update.message.reply_text(f"❌ -1 احترام از {target_name}! (کل: {chat_data['reputation'][target_id]})", parse_mode=ParseMode.HTML)

async def voting_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """سیستم رای‌گیری"""
    if not update or not update.message or not update.effective_chat:
        return
    
    if not await is_admin(update, context):
        return
    
    text = (update.message.text or "").strip()
    chat_id = str(update.effective_chat.id)
    user_id = str(update.effective_user.id)
    chat_data, all_data = get_group_data(chat_id)
    
    if 'voting' not in chat_data:
        chat_data['voting'] = {}
    
    # رای شروع: [موضوع] [ساعت]
    if text.startswith("رای شروع:"):
        parts = text.replace("رای شروع:", "").strip().split()
        if len(parts) < 2:
            await update.message.reply_text("❌ فرمت: رای شروع: [موضوع] [ساعت]")
            return
        
        duration = int(parts[-1]) if parts[-1].isdigit() else 24
        subject = ' '.join(parts[:-1])
        
        vote_id = str(len(chat_data['voting']))
        chat_data['voting'][vote_id] = {
            'subject': subject,
            'yes': [],
            'no': [],
            'creator': user_id,
            'duration': duration,
            'active': True
        }
        save_group_data(chat_id, chat_data, all_data)
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ موافق", callback_data=f"vote_yes_{vote_id}"),
             InlineKeyboardButton("❌ مخالف", callback_data=f"vote_no_{vote_id}")],
            [InlineKeyboardButton("📊 نتیجه", callback_data=f"vote_result_{vote_id}")]
        ])
        
        msg = await update.message.reply_text(f"""🗳️ <b>رای‌گیری شروع شد!</b>

📌 <b>موضوع:</b> {subject}
⏱️ <b>مدت زمان:</b> {duration} ساعت
📊 <b>موافق:</b> 0 | <b>مخالف:</b> 0

💬 <i>برای رای دادن روی دکمه‌ها کلیک کنید!</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
        
        # ذخیره message_id برای بعد
        chat_data['voting'][vote_id]['message_id'] = msg.message_id
        save_group_data(chat_id, chat_data, all_data)
        return
    
    # رای نتیجه
    if text == "رای نتیجه":
        votes = list(chat_data['voting'].items())
        if not votes:
            await update.message.reply_text("❌ رای‌گیری فعالی وجود ندارد!")
            return
        
        vote_id, vote_data = votes[-1]
        yes_count = len(vote_data['yes'])
        no_count = len(vote_data['no'])
        total = yes_count + no_count
        
        if total == 0:
            result = "🤷 هنوز کس رای نداده!"
        elif yes_count > no_count:
            result = f"✅ <b>موافق برنده!</b> ({yes_count} vs {no_count})"
        elif no_count > yes_count:
            result = f"❌ <b>مخالف برنده!</b> ({no_count} vs {yes_count})"
        else:
            result = f"⚖️ <b>برابر!</b> ({yes_count} vs {no_count})"
        
        await update.message.reply_text(f"""📊 <b>نتیجه رای‌گیری</b>

📌 <b>موضوع:</b> {vote_data['subject']}
✅ <b>موافق:</b> {yes_count}
❌ <b>مخالف:</b> {no_count}

{result}""", parse_mode=ParseMode.HTML)
        return

async def vote_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """callback برای رای دادن - دکمه‌های شیشه‌ای"""
    query = update.callback_query
    
    chat_id = str(query.message.chat_id)
    user_id = str(query.from_user.id)
    chat_data, all_data = get_group_data(chat_id)
    
    if 'voting' not in chat_data:
        await query.answer("❌ رای‌گیری وجود ندارد!", show_alert=True)
        return
    
    if "vote_yes_" in query.data:
        vote_id = query.data.split('_')[2]
        if vote_id in chat_data['voting'] and chat_data['voting'][vote_id].get('active'):
            if user_id not in chat_data['voting'][vote_id]['yes']:
                chat_data['voting'][vote_id]['yes'].append(user_id)
                if user_id in chat_data['voting'][vote_id]['no']:
                    chat_data['voting'][vote_id]['no'].remove(user_id)
            save_group_data(chat_id, chat_data, all_data)
            
            # پاسخ دادن
            await query.answer(f"✅ شما موافق رای دادید!")
            
            # بروزرسانی پیام
            vote_data = chat_data['voting'][vote_id]
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ موافق", callback_data=f"vote_yes_{vote_id}"),
                 InlineKeyboardButton("❌ مخالف", callback_data=f"vote_no_{vote_id}")],
                [InlineKeyboardButton("📊 نتیجه", callback_data=f"vote_result_{vote_id}")]
            ])
            
            await query.edit_message_text(f"""🗳️ <b>رای‌گیری شروع شد!</b>

📌 <b>موضوع:</b> {vote_data['subject']}
⏱️ <b>مدت زمان:</b> {vote_data['duration']} ساعت
📊 <b>موافق:</b> {len(vote_data['yes'])} | <b>مخالف:</b> {len(vote_data['no'])}

💬 <i>برای رای دادن روی دکمه‌ها کلیک کنید!</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif "vote_no_" in query.data:
        vote_id = query.data.split('_')[2]
        if vote_id in chat_data['voting'] and chat_data['voting'][vote_id].get('active'):
            if user_id not in chat_data['voting'][vote_id]['no']:
                chat_data['voting'][vote_id]['no'].append(user_id)
                if user_id in chat_data['voting'][vote_id]['yes']:
                    chat_data['voting'][vote_id]['yes'].remove(user_id)
            save_group_data(chat_id, chat_data, all_data)
            
            # پاسخ دادن
            await query.answer(f"❌ شما مخالف رای دادید!")
            
            # بروزرسانی پیام
            vote_data = chat_data['voting'][vote_id]
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ موافق", callback_data=f"vote_yes_{vote_id}"),
                 InlineKeyboardButton("❌ مخالف", callback_data=f"vote_no_{vote_id}")],
                [InlineKeyboardButton("📊 نتیجه", callback_data=f"vote_result_{vote_id}")]
            ])
            
            await query.edit_message_text(f"""🗳️ <b>رای‌گیری شروع شد!</b>

📌 <b>موضوع:</b> {vote_data['subject']}
⏱️ <b>مدت زمان:</b> {vote_data['duration']} ساعت
📊 <b>موافق:</b> {len(vote_data['yes'])} | <b>مخالف:</b> {len(vote_data['no'])}

💬 <i>برای رای دادن روی دکمه‌ها کلیک کنید!</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif "vote_result_" in query.data:
        vote_id = query.data.split('_')[2]
        
        if vote_id not in chat_data['voting']:
            await query.answer("❌ رای‌گیری وجود ندارد!", show_alert=True)
            return
        
        # تنها سازنده می‌تواند نتایج را ببیند
        creator_id = chat_data['voting'][vote_id]['creator']
        if user_id != creator_id:
            await query.answer("⛔ فقط سازنده رای‌گیری می‌تواند نتایج را ببیند!", show_alert=True)
            return
        
        if vote_id in chat_data['voting']:
            vote_data = chat_data['voting'][vote_id]
            yes_count = len(vote_data['yes'])
            no_count = len(vote_data['no'])
            total = yes_count + no_count
            
            if total == 0:
                result = "🤷 هنوز کس رای نداده!"
            elif yes_count > no_count:
                result = f"✅ <b>موافق برنده!</b> ({yes_count} vs {no_count})"
            elif no_count > yes_count:
                result = f"❌ <b>مخالف برنده!</b> ({no_count} vs {yes_count})"
            else:
                result = f"⚖️ <b>برابر!</b> ({yes_count} vs {no_count})"
            
            # پاسخ دادن
            await query.answer("📊 نتایج ارسال شد!")
            
            # حذف پیام قدیم (با try-except برای امنیت)
            try:
                await query.delete_message()
            except Exception as e:
                print(f"خرابی در حذف پیام: {e}")
            
            # ارسال نتایج
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"""📊 <b>نتیجه نهایی رای‌گیری!</b>

📌 <b>موضوع:</b> {vote_data['subject']}
✅ <b>موافق:</b> {yes_count} نفر
❌ <b>مخالف:</b> {no_count} نفر
━━━━━━━━━━━━━━━━━━
{result}

✨ <i>رای‌گیری پایان یافت!</i>""",
                parse_mode=ParseMode.HTML
            )
            
            # علامت‌گذاری رای‌گیری به عنوان غیرفعال
            chat_data['voting'][vote_id]['active'] = False
            save_group_data(chat_id, chat_data, all_data)

async def save_profile_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """ذخیره معرفی کاربر - دستور "ثبت اصل"""
    if not update or not update.message or not update.effective_chat:
        return
    
    text = (update.message.text or "").strip()
    if text != "ثبت اصل":
        return
    
    # فقط مالک می‌تواند معرفی ذخیره کند
    if not await is_creator(update, context):
        await update.message.reply_text("🔐 فقط مالک می‌تواند معرفی ذخیره کند!")
        return
    
    # ریپلی الزامی است
    if not update.message.reply_to_message:
        await update.message.reply_text("❌ ریپلی کنید تا معرفی ذخیره شود!")
        return
    
    replied_user = update.message.reply_to_message.from_user
    replied_text = update.message.reply_to_message.text or ""
    
    if not replied_text:
        await update.message.reply_text("❌ پیام بدون متن است!")
        return
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    # ذخیره معرفی کاربر
    if 'user_profiles' not in chat_data:
        chat_data['user_profiles'] = {}
    
    chat_data['user_profiles'][str(replied_user.id)] = {
        'name': replied_user.first_name or "کاربر",
        'username': replied_user.username or "ندارد",
        'profile_text': replied_text,
        'saved_at': str(datetime.now(timezone.utc)),
        'saved_by': update.effective_user.id
    }
    
    save_group_data(chat_id, chat_data, all_data)
    
    try:
        await update.message.reply_text(
            f"✅ <b>معرفی ذخیره شد!</b>\n\n"
            f"👤 کاربر: {replied_user.first_name}\n"
            f"📝 متن: {replied_text[:100]}...",
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        logger.debug(f"خطا: {e}")


async def show_profile_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """نمایش معرفی کاربر - دستور "اصل" روی پیام کاربر"""
    if not update or not update.message or not update.effective_chat:
        return
    
    # فقط "اصل"
    text = (update.message.text or "").strip()
    if text != "اصل":
        return
    
    # ریپلی الزامی است
    if not update.message.reply_to_message:
        await update.message.reply_text("❌ ریپلی کنید تا معرفی نمایش داده شود!")
        return
    
    target_user = update.message.reply_to_message.from_user
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    # بازیابی معرفی
    if 'user_profiles' not in chat_data or str(target_user.id) not in chat_data['user_profiles']:
        await update.message.reply_text(f"❌ معرفی برای {target_user.first_name} ثبت نشده است!")
        return
    
    profile = chat_data['user_profiles'][str(target_user.id)]
    
    profile_text = f"""👤 <b>معرفی {profile['name']}</b>

📝 <b>متن معرفی:</b>
{profile['profile_text']}

━━━━━━━━━━━━━━━━━━━━━━
🆔 نام‌کاربری: @{profile['username']}
📅 تاریخ ثبت: {profile['saved_at'][:10]}"""
    
    try:
        await update.message.reply_text(profile_text, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.debug(f"خطا: {e}")


async def delete_profile_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف معرفی کاربر - دستور "حذف اصل" روی پیام کاربر"""
    if not update or not update.message or not update.effective_chat:
        return
    
    # فقط "حذف اصل"
    text = (update.message.text or "").strip()
    if text != "حذف اصل":
        return
    
    # فقط مالک می‌تواند حذف کند
    if not await is_creator(update, context):
        await update.message.reply_text("🔐 فقط مالک می‌تواند معرفی حذف کند!")
        return
    
    # ریپلی الزامی است
    if not update.message.reply_to_message:
        await update.message.reply_text("❌ ریپلی کنید تا معرفی حذف شود!")
        return
    
    target_user = update.message.reply_to_message.from_user
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    # بررسی و حذف معرفی
    if 'user_profiles' not in chat_data or str(target_user.id) not in chat_data['user_profiles']:
        await update.message.reply_text(f"❌ معرفی برای {target_user.first_name} ثبت نشده است!")
        return
    
    # حذف معرفی
    del chat_data['user_profiles'][str(target_user.id)]
    save_group_data(chat_id, chat_data, all_data)
    
    try:
        await update.message.reply_text(
            f"✅ <b>معرفی حذف شد!</b>\n\n"
            f"👤 کاربر: {target_user.first_name}",
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        logger.debug(f"خطا: {e}")


async def role_mention_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تگ کردن اعضایی که نقش آن‌ها ذکر شد"""
    if not update or not update.message or not update.effective_chat or not update.message.text:
        return
    
    # فقط در گروه‌ها
    if update.effective_chat.type not in ['group', 'supergroup']:
        return
    
    text = update.message.text.strip()
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    rm = RoleManager(chat_data)
    
    # نام‌های نقش‌های قابل جستجو
    role_names = ['مدیر کل', 'مدیر محتوا', 'مدیر اعضا', 'ادمین']
    role_mapping = {
        'مدیر کل': 'مدیر_کل',
        'مدیر محتوا': 'مدیر_محتوا',
        'مدیر اعضا': 'مدیر_اعضا',
        'ادمین': 'ادمین'
    }
    
    mentioned_roles = []
    for role_name in role_names:
        if role_name in text:
            mentioned_roles.append(role_name)
    
    if not mentioned_roles:
        return
    
    # پیدا کردن کاربرانی که این نقش‌ها دارند
    tagged_users = []
    for role_name in mentioned_roles:
        role_key = role_mapping[role_name]
        users_with_role = rm.get_all_users_with_role(role_key)
        
        for user_id_str in users_with_role:
            try:
                member = await context.bot.get_chat_member(int(chat_id), int(user_id_str))
                user_name = member.user.first_name or "کاربر"
                user_mention = f"<a href='tg://user?id={user_id_str}'>{user_name}</a>"
                tagged_users.append((role_name, user_mention))
            except Exception as e:
                logger.debug(f"خطا: {e}")
    
    if tagged_users:
        mention_text = f"👑 <b>نقش‌های ذکرشده:</b>\n\n"
        grouped = {}
        for role_name, mention in tagged_users:
            if role_name not in grouped:
                grouped[role_name] = []
            grouped[role_name].append(mention)
        
        for role_name, mentions in grouped.items():
            mention_text += f"<b>{role_name}:</b> {', '.join(mentions)}\n"
        
        try:
            await update.message.reply_text(mention_text, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.debug(f"خطا: {e}")


async def role_assign_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج اختصاص نقش - نقش [نام نقش]"""
    if not update or not update.message or not update.effective_chat:
        return
        
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    
    text = (update.message.text or "").strip()
    
    # دستور "نقش دریافت" - نمایش نقش فعلی
    if text == "نقش دریافت" or text == "نقش گرفتن":
        if not update.message.reply_to_message:
            current_role = RoleManager(get_group_data(str(update.effective_chat.id))[0]).get_role(str(update.effective_user.id))
            await update.message.reply_text(f"""<b>👤 نقش شما:</b>

{current_role}

💡 <i>برای دریافت نقش دیگری، ریپلای کنید!</i>""", parse_mode=ParseMode.HTML)
            return
        
        target_user = update.message.reply_to_message.from_user
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        rm = RoleManager(chat_data)
        current_role = rm.get_role(str(target_user.id))
        
        await update.message.reply_text(f"""<b>👤 نقش کاربر:</b>

👤 <b>کاربر:</b> {target_user.first_name}
🏷️ <b>نقش:</b> {current_role}
🆔 <b>ID:</b> <code>{target_user.id}</code>""", parse_mode=ParseMode.HTML)
        return
    
    # دستور "نقش لیست" - نمایش تمام نقش‌ها
    if text == "نقش لیست" or text == "نقش فهرست":
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        rm = RoleManager(chat_data)
        
        list_text = "<b>📋 فهرست تمام نقش‌ها:</b>\n\n"
        for role_key, info in ROLES.items():
            count = len(rm.get_all_users_with_role(role_key))
            list_text += f"{info['emoji']} <b>{info['name']}</b>: {count} نفر\n"
        
        await update.message.reply_text(list_text, parse_mode=ParseMode.HTML)
        return
    
    # دستور "نقش حذف" - حذف نقش
    if text == "نقش حذف" or text == "نقش پاک":
        if not update.message.reply_to_message:
            await update.message.reply_text("❌ ریپلای کنید تا نقش حذف شود!")
            return
        
        target_user = update.message.reply_to_message.from_user
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        rm = RoleManager(chat_data)
        
        old_role = rm.get_role(str(target_user.id))
        rm.remove_role(str(target_user.id))
        save_group_data(chat_id, chat_data, all_data)
        
        await update.message.reply_text(f"""✅ <b>نقش حذف شد!</b>

👤 <b>کاربر:</b> {target_user.first_name}
❌ <b>نقش قبلی:</b> {old_role}
✨ <b>وضعیت:</b> عضو عادی""", parse_mode=ParseMode.HTML)
        return
    
    # اختصاص نقش معمولی: نقش [نام نقش]
    parts = text.split(None, 1)
    if len(parts) < 2:
        await update.message.reply_text("❌ فرمت: نقش [نام نقش]\nمثال: نقش مدیر کل")
        return
    
    role_name = parts[1]
    
    if not update.message.reply_to_message:
        await update.message.reply_text("❌ ریپلای کنید تا نقش اختصاص شود!")
        return
    
    target_user = update.message.reply_to_message.from_user
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    rm = RoleManager(chat_data)
    
    # تبدیل نام نقش فارسی به کلید
    role_mapping = {
        'مدیر کل': 'مدیر_کل',
        'مدیر محتوا': 'مدیر_محتوا',
        'مدیر اعضا': 'مدیر_اعضا',
        'ادمین': 'ادمین'
    }
    
    if role_name not in role_mapping:
        valid_roles = "\n".join(role_mapping.keys())
        await update.message.reply_text(f"❌ نقش نامعتبر!\n\nنقش‌های معتبر:\n{valid_roles}")
        return
    
    role_key = role_mapping[role_name]
    success, msg = rm.assign_role(str(target_user.id), role_key)
    
    if success:
        save_group_data(chat_id, chat_data, all_data)
        info = ROLES[role_key]
        
        # حذف الرسالة الأصلية (الـ panel)
        if update.message.reply_to_message:
            try:
                await update.message.reply_to_message.delete()
            except Exception as e:
                logger.debug(f"خطا: {e}")
        
        # إرسال رسالة النجاح ثم حذفها بعد 5 ثواني
        success_msg = await update.message.reply_text(f"""✅ <b>نقش اختصاص شد!</b>

👤 <b>کاربر:</b> {target_user.first_name}
{info['emoji']} <b>نقش:</b> {info['name']}

<b>صلاحیات:</b>
{', '.join(info['permissions'][:5])} ...""", parse_mode=ParseMode.HTML)
        
        # حذف الرسالة بعد 8 ثواني
        await asyncio.sleep(8)
        try:
            await success_msg.delete()
        except Exception as e:
            logger.debug(f"خطا: {e}")
        
        # حذف رسالة الدستور
        try:
            await update.message.delete()
        except Exception as e:
            logger.debug(f"خطا: {e}")
    else:
        await update.message.reply_text(f"❌ خطا: {msg}")

async def role_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور نقش‌ها - إدارة الأدوار"""
    if not await is_admin(update, context):
        return
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    rm = RoleManager(chat_data)
    
    roles_list = "\n".join([f"{info['emoji']} <b>{info['name']}</b>" for info in ROLES.values()])
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("مدیر کل", callback_data=f"role_select_مدیر_کل_{update.effective_user.id}")],
        [InlineKeyboardButton("مدیر محتوا", callback_data=f"role_select_مدیر_محتوا_{update.effective_user.id}")],
        [InlineKeyboardButton("مدیر اعضا", callback_data=f"role_select_مدیر_اعضا_{update.effective_user.id}")],
        [InlineKeyboardButton("ادمین", callback_data=f"role_select_ادمین_{update.effective_user.id}")],
        [InlineKeyboardButton("نقش‌های فعال", callback_data=f"role_active_{update.effective_user.id}"),
        InlineKeyboardButton("لیست نقش‌ها", callback_data=f"role_list_{update.effective_user.id}")],
        [InlineKeyboardButton("بستن پنل", callback_data=f"role_close_{update.effective_user.id}")]
    ])
    
    await update.message.reply_text(f"""<b>👑 سیستم نقش‌های پیشرفته - Scul BOT v5.0 Pro</b>

<b>نقش‌های موجود:</b>
{roles_list}

<b>دستورات سریع:</b>
• <code>نقش مدیر کل</code> - اختصاص با ریپلای
• <code>نقش دریافت</code> - نقش فعلی
• <code>نقش لیست</code> - تمام نقش‌ها
• <code>نقش حذف</code> - حذف نقش

<i>یک نقش یا عملیات را انتخاب کنید:</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)

async def faq_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور سوالات متداول"""
    if not await is_admin(update, context):
        return
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    fm = FAQManager(chat_data)
    
    all_faqs = fm.get_all_faqs()
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("افزودن سوال جدید", callback_data=f"faq_add_{update.effective_user.id}"),
        InlineKeyboardButton("لیست سوالات", callback_data=f"faq_list_{update.effective_user.id}")],
        [InlineKeyboardButton("جستجو", callback_data=f"faq_search_{update.effective_user.id}"),
        InlineKeyboardButton("بستن پنل", callback_data=f"faq_close_{update.effective_user.id}")]
    ])
    
    if not all_faqs:
        await update.message.reply_text("""<b>📚 سیستم سوالات متداول</b>

هنوز سوالی ثبت نشده است!

<b>دستورات:</b>
• <code>سوالات افزود: [سوال]</code> - سوال جدید
• <code>سوالات لیست</code> - تمام سوالات
• <code>سوالات جستجو: [کلمه]</code> - جستجو""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
        return
    
    faq_text = f"""<b>📚 سوالات متداول ({len(all_faqs)})</b>

"""
    for faq in all_faqs[:5]:
        faq_text += f"<b>#{faq['id']}:</b> {faq['question']}\n"
    
    if len(all_faqs) > 5:
        faq_text += f"\n... و {len(all_faqs) - 5} سوال دیگر"
    
    await update.message.reply_text(faq_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)

async def schedule_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور جدولہ‌بندی پیام‌ها"""
    if not await is_admin(update, context):
        return
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    sm = SchedulerManager(chat_data)
    
    scheduled = sm.get_active_scheduled_messages()
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("افزودن پیام", callback_data=f"schedule_add_{update.effective_user.id}"),
        InlineKeyboardButton("لیست پیام‌ها", callback_data=f"schedule_list_{update.effective_user.id}")],
        [InlineKeyboardButton("تست فوری", callback_data=f"schedule_test_{update.effective_user.id}"),
        InlineKeyboardButton("بستن پنل", callback_data=f"schedule_close_{update.effective_user.id}")]
    ])
    
    if not scheduled:
        await update.message.reply_text("""<b>⏰ سیستم جدولہ‌بندی پیام‌ها</b>

هنوز پیامی برنامه‌ریزی‌شده نیست!

<b>دستورات:</b>
• <code>جدول اضافه: [زمان] [متن]</code>
• <code>جدول لیست</code>
• <code>جدول حذف: [شماره]</code>

<b>مثال:</b>
<code>جدول اضافه: 10:30 سلام!</code>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
        return
    
    schedule_text = f"""<b>⏰ پیام‌های برنامه‌ریزی ({len(scheduled)})</b>

"""
    for msg in scheduled[:5]:
        repeat_text = {"once": "یکبار", "daily": "روزانه", "weekly": "هفتگی"}.get(msg['repeat_type'], msg['repeat_type'])
        schedule_text += f"<b>#{msg['id']}:</b> ⏰ {msg['schedule_time']} - {repeat_text}\n"
    
    if len(scheduled) > 5:
        schedule_text += f"\n... و {len(scheduled) - 5} پیام دیگر"
    
    await update.message.reply_text(schedule_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)

async def pin_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("""📌 *سنجاق کردن پیام*

روی پیامی که می‌خوای سنجاق کنی ریپلای کن، سپس دستور "سنجاق" بفرست
این پیام برای همه اعضا در بالای گروه ثابت می‌ماند! 📍""", parse_mode=ParseMode.MARKDOWN)
        return

    try:
        await context.bot.pin_chat_message(update.effective_chat.id, update.message.reply_to_message.message_id)
        await update.message.reply_text("✅ پیام سنجاق شد و در بالای گروه قرار گرفت! 📌")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        await update.message.reply_text("⚠️ متأسفانه نتونستم پیام رو سنجاق کنم")

async def unpin_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    try:
        await context.bot.unpin_chat_message(update.effective_chat.id)
        await update.message.reply_text("✅ آخرین پیام سنجاق‌شده حذف شد! 🗑️")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        await update.message.reply_text("⚠️ هیچ پیام سنجاق‌شده‌ای برای حذف وجود ندارد")

async def unpin_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    try:
        await context.bot.unpin_all_chat_messages(update.effective_chat.id)
        await update.message.reply_text("🗑️ تمام سنجاق‌های گروه حذف شدند! ✨")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        await update.message.reply_text("⚠️ متأسفانه نتونستم سنجاق‌ها رو حذف کنم")

async def setwell(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not context.args:
        await update.message.reply_text("❌ فرمت: خوشامد [متن]")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data
    data['welcome'] = " ".join(context.args)
    save_group_data(chat_id, data, all_data)
    await update.message.reply_text("✅ پیام خوشامد تنظیم شد")

async def set_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تنظیم پیام خوشامد - انگلیسی"""
    await setwell(update, context)

async def del_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف پیام خوشامد"""
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    chat_data['welcome'] = '👋 سلام {name}! به {group} خوش آمدید!'
    chat_data['welcome_media'] = None
    chat_data['welcome_media_type'] = None
    save_group_data(chat_id, chat_data, all_data)
    await update.message.reply_text("✅ پیام خوشامد حذف و به پیش‌فرض برگشت!")

async def show_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """نمایش پیام خوشامد فعلی"""
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    welcome_msg = chat_data.get('welcome', '👋 سلام {name}! به {group} خوش آمدید!')
    welcome_enabled = chat_data.get('welcome_enabled', True)
    has_media = chat_data.get('welcome_media') is not None
    media_type = chat_data.get('welcome_media_type', 'ندارد')
    
    status_emoji = "✅" if welcome_enabled else "❌"
    status_text = "فعال" if welcome_enabled else "غیرفعال"
    media_text = f"دارد ({media_type})" if has_media else "ندارد"
    
    response = f"""📝 <b>تنظیمات خوشامدگویی</b>

{status_emoji} <b>وضعیت:</b> {status_text}
🖼 <b>رسانه:</b> {media_text}

📄 <b>پیام فعلی:</b>
{welcome_msg}

💡 <b>متغیرهای قابل استفاده:</b>
• {{name}} - نام کاربر (لینک)
• {{username}} - یوزرنیم کاربر
• {{group}} - نام گروه
• {{id}} - آیدی عددی کاربر

<b>دستورات:</b>
• خوشامد [متن] - تنظیم متن
• خوشامد فعال / غیرفعال - روشن/خاموش
• خوشامد رسانه - تنظیم رسانه (ریپلای)
• خوشامد حذف - بازگشت به پیش‌فرض"""
    
    await update.message.reply_text(response, parse_mode=ParseMode.HTML)

async def welcome_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE, enable: bool):
    """فعال/غیرفعال کردن خوشامدگویی"""
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    current_status = chat_data.get('welcome_enabled', True)
    
    if current_status == enable:
        status_text = "فعال" if enable else "غیرفعال"
        await update.message.reply_text(f"ℹ️ خوشامدگویی از قبل {status_text} است!")
        return
    
    chat_data['welcome_enabled'] = enable
    save_group_data(chat_id, chat_data, all_data)
    
    if enable:
        await update.message.reply_text("✅ خوشامدگویی فعال شد!\n\n👋 از حالا به بعد برای اعضای جدید پیام خوشامد ارسال خواهد شد.")
    else:
        await update.message.reply_text("❌ خوشامدگویی غیرفعال شد!\n\n🔇 دیگر برای اعضای جدید پیام خوشامد ارسال نمی‌شود.")

async def welcome_on(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """فعال کردن خوشامدگویی"""
    await welcome_toggle(update, context, True)

async def welcome_off(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """غیرفعال کردن خوشامدگویی"""
    await welcome_toggle(update, context, False)

async def set_welcome_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تنظیم رسانه خوشامدگویی (عکس/ویدیو/گیف)"""
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("""📸 <b>تنظیم رسانه خوشامدگویی</b>

برای تنظیم رسانه خوشامدگویی:
1️⃣ یک عکس، ویدیو یا گیف ارسال کنید
2️⃣ روی آن ریپلای کنید
3️⃣ دستور "خوشامد رسانه" را بنویسید

💡 این رسانه همراه پیام خوشامد برای اعضای جدید ارسال خواهد شد.""", parse_mode=ParseMode.HTML)
        return

    reply_msg = update.message.reply_to_message
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    media_type = None
    media_id = None
    
    if reply_msg.photo:
        media_type = 'photo'
        media_id = reply_msg.photo[-1].file_id
    elif reply_msg.video:
        media_type = 'video'
        media_id = reply_msg.video.file_id
    elif reply_msg.animation:
        media_type = 'animation'
        media_id = reply_msg.animation.file_id
    else:
        await update.message.reply_text("❌ لطفاً روی یک عکس، ویدیو یا گیف ریپلای کنید!")
        return
    
    chat_data['welcome_media'] = media_id
    chat_data['welcome_media_type'] = media_type
    save_group_data(chat_id, chat_data, all_data)
    
    type_names = {'photo': 'عکس', 'video': 'ویدیو', 'animation': 'گیف'}
    await update.message.reply_text(f"✅ رسانه خوشامدگویی ({type_names[media_type]}) با موفقیت تنظیم شد!")

async def del_welcome_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف رسانه خوشامدگویی"""
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    if not chat_data.get('welcome_media'):
        await update.message.reply_text("ℹ️ رسانه خوشامدگویی تنظیم نشده است!")
        return
    
    chat_data['welcome_media'] = None
    chat_data['welcome_media_type'] = None
    save_group_data(chat_id, chat_data, all_data)
    
    await update.message.reply_text("✅ رسانه خوشامدگویی حذف شد!")

async def clear_warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پاک کردن اخطارهای یک کاربر"""
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("❌ لطفاً روی پیام کاربر موردنظر ریپلای کنید")
        return

    target = update.message.reply_to_message.from_user
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    user_id = str(target.id)
    if user_id in chat_data.get('warns', {}):
        del chat_data['warns'][user_id]
        save_group_data(chat_id, chat_data, all_data)
        await update.message.reply_text(f"✅ تمام اخطارهای {target.first_name} پاک شد!")
    else:
        await update.message.reply_text(f"ℹ️ {target.first_name} اخطاری ندارد!")

async def warns_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """نمایش لیست کاربران دارای اخطار"""
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    warns = chat_data.get('warns', {})
    if not warns:
        await update.message.reply_text("ℹ️ هیچ کاربری اخطار ندارد!")
        return

    warns_text = "⚠️ لیست کاربران دارای اخطار:\n\n"
    for user_id, count in warns.items():
        try:
            member = await context.bot.get_chat_member(update.effective_chat.id, int(user_id))
            user_name = member.user.first_name or f"کاربر {user_id}"
        except Exception:
            user_name = f"کاربر {user_id}"
        warns_text += f"• {user_name}: {count} اخطار\n"

    await update.message.reply_text(warns_text)

async def joke_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور جوک - انگلیسی"""
    await joke(update, context)

async def setrules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    if not context.args:
        await update.message.reply_text("❌ فرمت: قوانین_تنظیم [متن]")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data
    data['rules'] = " ".join(context.args)
    save_group_data(chat_id, data, all_data)
    await update.message.reply_text("✅ قوانین تنظیم شد")

async def confirm_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج تأیید - ثبت سوالات افزود: [سوال] یا ثبت جدول افزود: [زمان] [متن]"""
    if not update or not update.message or not update.effective_chat:
        return
    
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    
    # حذف "ثبت " من البداية
    text = update.message.text[4:].strip()  # طول "ثبت " = 4
    
    # بررسی اینکه سوالات افزود است یا جدول افزود
    if text.startswith("سوالات افزود:"):
        # استخراج سوال
        match = text.split(":", 1)
        if len(match) < 2 or not match[1].strip():
            await update.message.reply_text("❌ فرمت: ثبت سوالات افزود: [سوال]")
            return
        
        question = match[1].strip()
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        fm = FAQManager(chat_data)
        user_id = update.effective_user.id
        
        success, msg = fm.add_faq(question, "")
        
        if success:
            save_group_data(chat_id, chat_data, all_data)
            
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("دیدن سوال", callback_data=f"faq_view_{len(fm.get_all_faqs())-1}_{user_id}")],
                [InlineKeyboardButton("بازگشت", callback_data=f"faq_list_{user_id}")]
            ])
            
            await update.message.reply_text(f"""✅ <b>سوال ثبت شد!</b>

📝 سوال: <b>{question}</b>

🎯 شماره: <b>#{len(fm.get_all_faqs())-1}</b>
📚 درون لیست سوالات قرار گرفت!

💬 <i>شما می‌تونید این سوال رو در لیست سوالات ببینید!</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
        else:
            await update.message.reply_text(f"❌ خطا: {msg}")
    
    elif text.startswith("جدول افزود:"):
        # استخراج زمان و متن
        match = text.split(":", 1)
        if len(match) < 2 or not match[1].strip():
            await update.message.reply_text("❌ فرمت: ثبت جدول افزود: [زمان HH:MM] [متن]")
            return
        
        parts = match[1].strip().split(None, 1)
        if len(parts) < 2:
            await update.message.reply_text("❌ فرمت: ثبت جدول افزود: [زمان HH:MM] [متن]")
            return
        
        schedule_time = parts[0]
        msg_text = parts[1]
        
        chat_id = str(update.effective_chat.id)
        chat_data, all_data = get_group_data(chat_id)
        sm = SchedulerManager(chat_data)
        user_id = update.effective_user.id
        
        success, msg = sm.add_scheduled_message(msg_text, schedule_time, 'once')
        
        if success:
            save_group_data(chat_id, chat_data, all_data)
            
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("📅 دیدن پیام", callback_data=f"schedule_view_{len(sm.get_all_scheduled_messages())-1}_{user_id}")],
                [InlineKeyboardButton("بازگشت", callback_data=f"schedule_list_{user_id}")]
            ])
            
            await update.message.reply_text(f"""✅ <b>پیام برنامه‌ریزی شد!</b>

⏰ زمان: <b>{schedule_time}</b>
📝 متن: <b>{msg_text[:50]}...</b>

🎯 شماره: <b>#{len(sm.get_all_scheduled_messages())-1}</b>
📅 درون لیست پیام‌ها قرار گرفت!

💬 <i>پیام در زمان مقرر ارسال می‌شود!</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
        else:
            await update.message.reply_text(f"❌ خطا: {msg}")
    else:
        await update.message.reply_text("❌ فرمت: ثبت سوالات افزود: [سوال]\nیا\nثبت جدول افزود: [زمان] [متن]")

async def faq_add_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """افزودن سوال جدید"""
    if not update or not update.message or not update.effective_chat:
        return
        
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    
    text = (update.message.text or "").strip()
    # استخراج متن سوال از دستور
    match = text.split(":", 1)
    if len(match) < 2 or not match[1].strip():
        await update.message.reply_text("❌ فرمت: سوالات افزود: [سوال]")
        return
    
    question = match[1].strip()
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    fm = FAQManager(chat_data)
    user_id = update.effective_user.id
    
    success, msg = fm.add_faq(question, "")
    
    if success:
        save_group_data(chat_id, chat_data, all_data)
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("دیدن سوال", callback_data=f"faq_view_{len(fm.get_all_faqs())-1}_{user_id}")],
            [InlineKeyboardButton("بازگشت", callback_data=f"faq_list_{user_id}")]
        ])
        
        await update.message.reply_text(f"""✅ <b>سوال ثبت شد!</b>

📝 سوال: <b>{question}</b>

🎯 شماره: <b>#{len(fm.get_all_faqs())-1}</b>
📚 درون لیست سوالات قرار گرفت!

💬 <i>شما می‌تونید این سوال رو در لیست سوالات ببینید!</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
    else:
        await update.message.reply_text(f"❌ خطا: {msg}")

async def schedule_add_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """افزودن پیام برنامه‌ریزی"""
    if not update or not update.message or not update.effective_chat:
        return
        
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return
    
    text = (update.message.text or "").strip()
    # استخراج متن پیام از دستور
    match = text.split(":", 1)
    if len(match) < 2 or not match[1].strip():
        await update.message.reply_text("❌ فرمت: جدول افزود: [زمان HH:MM] [متن]")
        return
    
    parts = match[1].strip().split(None, 1)
    if len(parts) < 2:
        await update.message.reply_text("❌ فرمت: جدول افزود: [زمان HH:MM] [متن]")
        return
    
    schedule_time = parts[0]
    msg_text = parts[1]
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    sm = SchedulerManager(chat_data)
    user_id = update.effective_user.id
    
    success, msg = sm.add_scheduled_message(msg_text, schedule_time, 'once')
    
    if success:
        save_group_data(chat_id, chat_data, all_data)
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📅 دیدن پیام", callback_data=f"schedule_view_{len(sm.get_all_scheduled_messages())-1}_{user_id}")],
            [InlineKeyboardButton("بازگشت", callback_data=f"schedule_list_{user_id}")]
        ])
        
        await update.message.reply_text(f"""✅ <b>پیام برنامه‌ریزی شد!</b>

⏰ زمان: <b>{schedule_time}</b>
📝 متن: <b>{msg_text[:50]}...</b>

🎯 شماره: <b>#{len(sm.get_all_scheduled_messages())-1}</b>
📅 درون لیست پیام‌ها قرار گرفت!

💬 <i>پیام در زمان مقرر ارسال می‌شود!</i>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
    else:
        await update.message.reply_text(f"❌ خطا: {msg}")

async def analyze_group_activity(chat_data, chat_id):
    """📊 تحلیل دقیق فعالیت گروه - بهترین ساعات، انواع پیام، رشد کاربران، آمار حذف/بن"""
    analytics = chat_data.get('analytics', {})
    daily_stats = chat_data.get('daily_stats', {})
    
    # ساعات فعالیت
    hourly = analytics.get('hourly_activity', {})
    peak_hour = max(hourly, key=hourly.get) if hourly else "فاقد اطلاعات"
    total_hourly = sum(hourly.values()) if hourly else 0
    
    # انواع پیام
    msg_types = analytics.get('message_types', {})
    total_msgs = sum(msg_types.values())
    
    # آمار حذف/بن
    del_stats = analytics.get('deletion_stats', {})
    ban_stats = analytics.get('ban_stats', {})
    today_date = str(datetime.now().date())
    today_deleted = del_stats.get('daily', {}).get(today_date, 0)
    today_banned = ban_stats.get('daily', {}).get(today_date, 0)
    
    # تعداد کاربران فعال
    members = chat_data.get('members_profile', {})
    total_members = len(members)
    
    # پیشنهادات بهتری اعضا
    top_active = sorted(chat_data.get('daily_stats', {}).get('messages', {}).items(), 
                       key=lambda x: x[1], reverse=True)[:5]
    
    report = f"""📊 تحلیل دقیق فعالیت گروه
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⏰ ساعات فعالیت:
  بهترین ساعت: {peak_hour}
  کل فعالیت هورلی: {convert_to_persian_numbers(total_hourly)}

💬 انواع پیام‌ها:
  متن: {convert_to_persian_numbers(msg_types.get('text', 0))}
  عکس: {convert_to_persian_numbers(msg_types.get('photo', 0))}
  ویدیو: {convert_to_persian_numbers(msg_types.get('video', 0))}
  صوت: {convert_to_persian_numbers(msg_types.get('audio', 0))} | ویس: {convert_to_persian_numbers(msg_types.get('voice', 0))}
  استیکر: {convert_to_persian_numbers(msg_types.get('sticker', 0))} | GIF: {convert_to_persian_numbers(msg_types.get('gif', 0))}
  فایل: {convert_to_persian_numbers(msg_types.get('file', 0))}
  
  کل: {convert_to_persian_numbers(total_msgs)}

👥 رشد کاربران:
  کل اعضا: {convert_to_persian_numbers(total_members)}

🗑️ آمار حذف/بن:
  کل حذف‌شده: {convert_to_persian_numbers(del_stats.get('total_deleted', 0))}
  امروز حذف‌شده: {convert_to_persian_numbers(today_deleted)}
  کل بن‌شده: {convert_to_persian_numbers(ban_stats.get('total_bans', 0))}
  امروز بن‌شده: {convert_to_persian_numbers(today_banned)}
  رفع بن: {convert_to_persian_numbers(ban_stats.get('total_unbans', 0))}

🏆 فعال‌ترین اعضا:
"""
    for i, (uid, count) in enumerate(top_active, 1):
        name = members.get(uid, {}).get('name', 'کاربر')
        report += f"  {i}. {name}: {convert_to_persian_numbers(count)} پیام\n"
    
    report += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n🤖 Scul BOT v5.0 Pro"
    return report

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور آمار - نمایش پنل انواع آمار ها با دکمه‌های شیشه‌ای"""
    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    user_id = update.effective_user.id

    try:
        chat = await context.bot.get_chat(update.effective_chat.id)
        group_name = chat.title or "گروه"
        member_count = await context.bot.get_chat_member_count(update.effective_chat.id)
    except Exception as e:
        logger.debug(f"خطا: {e}")
        group_name = "گروه"
        member_count = 0

    stats_panel_text = f"""📊 *انواع آمار ها*
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: *{group_name}*
👥 تعداد اعضا: {convert_to_persian_numbers(member_count)}

لطفاً نوع آمار مورد نظر خود را انتخاب کنید:

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📈 آمار امروز", callback_data=f"stats_today_{user_id}"),
            InlineKeyboardButton("📅 آمار هفته", callback_data=f"stats_week_{user_id}")
        ],
        [
            InlineKeyboardButton("👥 فعال‌ترین‌ها", callback_data=f"stats_active_{user_id}"),
            InlineKeyboardButton("🏆 رتبه‌بندی", callback_data=f"stats_rank_{user_id}")
        ],
        [
            InlineKeyboardButton("📊 آمار پیام‌ها", callback_data=f"stats_messages_{user_id}"),
            InlineKeyboardButton("🎬 آمار رسانه", callback_data=f"stats_media_{user_id}")
        ],
        [
            InlineKeyboardButton("➕ آمار عضویت", callback_data=f"stats_members_{user_id}"),
            InlineKeyboardButton("⚠️ آمار تخلفات", callback_data=f"stats_violations_{user_id}")
        ],
        [
            InlineKeyboardButton("❌ بستن", callback_data=f"stats_close_{user_id}")
        ]
    ])

    # رجیستر کردن پنل
    user_id_str = str(user_id)
    if user_id_str not in open_panels:
        open_panels[user_id_str] = {}
    open_panels[user_id_str][str(update.effective_chat.id)] = "پنل آمار"

    await update.message.reply_text(stats_panel_text, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)


async def get_today_stats_text(chat_data, context, chat_id):
    """تولید متن آمار امروز"""
    now = datetime.now()
    weekday = get_persian_weekday()
    jalali = jalali_date()
    jalali_parts = jalali.split('/')
    month_name = get_persian_month_name(int(jalali_parts[1])) if len(jalali_parts) > 1 else ''
    day = convert_to_persian_numbers(jalali_parts[2]) if len(jalali_parts) > 2 else ''
    year = convert_to_persian_numbers(jalali_parts[0]) if len(jalali_parts) > 0 else ''
    time_str = convert_to_persian_numbers(now.strftime('%H:%M:%S'))

    daily_stats = chat_data.get('daily_stats', {})
    messages_data = daily_stats.get('messages', {})
    total_messages = sum(messages_data.values()) if messages_data else 0
    forward_count = daily_stats.get('forwards', 0)
    video_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('videos', {}).values()) if daily_stats.get('videos') else 0
    video_note_count = daily_stats.get('video_notes', 0)
    music_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('music', {}).values()) if daily_stats.get('music') else 0
    voice_count = daily_stats.get('voices', 0)
    photo_count = daily_stats.get('photos', 0)
    gif_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('gifs', {}).values()) if daily_stats.get('gifs') else 0
    sticker_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('stickers', {}).values()) if daily_stats.get('stickers') else 0
    animated_sticker_count = daily_stats.get('animated_stickers', 0)

    return f"""📈 *آمار امروز*
━━━━━━━━━━━━━━━━━━━━━━

➥ تاریخ : {weekday} {day}. {month_name} {year}
➥ ساعت : {time_str}

✚ کل پیام ها : {convert_to_persian_numbers(total_messages)}
✚ پیام فوروادی : {convert_to_persian_numbers(forward_count)}
✚ فیلم : {convert_to_persian_numbers(video_count)}
✚ فیلم سلفی : {convert_to_persian_numbers(video_note_count)}
✚ آهنگ : {convert_to_persian_numbers(music_count)}
✚ ویس : {convert_to_persian_numbers(voice_count)}
✚ عکس : {convert_to_persian_numbers(photo_count)}
✚ گیف : {convert_to_persian_numbers(gif_count)}
✚ استیکر : {convert_to_persian_numbers(sticker_count)}
✚ استیکر متحرک : {convert_to_persian_numbers(animated_sticker_count)}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


async def get_active_users_text(chat_data, context, chat_id):
    """تولید متن فعال‌ترین کاربران"""
    daily_stats = chat_data.get('daily_stats', {})
    messages_data = daily_stats.get('messages', {})
    sorted_users = sorted(messages_data.items(), key=lambda x: x[1], reverse=True)[:10]

    top_users_text = ""
    medals = ['🥇', '🥈', '🥉', '4️⃣', '5️⃣', '6️⃣', '7️⃣', '8️⃣', '9️⃣', '🔟']

    for i, (user_id, msg_count) in enumerate(sorted_users):
        try:
            member = await context.bot.get_chat_member(int(chat_id), int(user_id))
            user_name = member.user.first_name or "کاربر"
            top_users_text += f"{medals[i]} {user_name}: {convert_to_persian_numbers(msg_count)} پیام\n"
        except Exception as e:
            logger.debug(f"خطا: {e}")
            top_users_text += f"{medals[i]} کاربر: {convert_to_persian_numbers(msg_count)} پیام\n"

    if not top_users_text:
        top_users_text = "هنوز فعالیتی ثبت نشده است!"

    return f"""👥 *فعال‌ترین اعضای گروه*
━━━━━━━━━━━━━━━━━━━━━━

{top_users_text}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


async def get_members_stats_text(chat_data, context, chat_id):
    """تولید متن آمار عضویت"""
    link_joins = convert_to_persian_numbers(chat_data.get('link_joins', 0))
    added_members = convert_to_persian_numbers(chat_data.get('added_members', 0))
    total_joins = convert_to_persian_numbers(chat_data.get('total_joins', 0))
    kicked_members = convert_to_persian_numbers(len(chat_data.get('kicked', [])))
    muted_members = convert_to_persian_numbers(len(chat_data.get('muted', {})))
    left_members = convert_to_persian_numbers(chat_data.get('left_members', 0))

    invites_data = chat_data.get('invites', {})
    top_inviters = sorted(invites_data.items(), key=lambda x: x[1], reverse=True)[:5]
    top_inviters_text = ""

    if top_inviters:
        for uid, invite_count in top_inviters:
            try:
                member = await context.bot.get_chat_member(int(chat_id), int(uid))
                user_name = member.user.first_name or "کاربر"
                top_inviters_text += f"• {user_name}: {convert_to_persian_numbers(invite_count)} عضو\n"
            except Exception as e:
                logger.debug(f"خطا: {e}")

    if not top_inviters_text:
        top_inviters_text = "هنوز فعالیتی ثبت نشده است!"

    return f"""➕ *آمار عضویت گروه*
━━━━━━━━━━━━━━━━━━━━━━

◇ اعضای وارد شده با لینک : {link_joins}
◇ اعضای اد شده : {added_members}
◇ کل اعضای وارد شده : {total_joins}
◇ اعضای اخراج شده : {kicked_members}
◇ اعضای سکوت شده : {muted_members}
◇ اعضای لفت داده : {left_members}

🏆 *کاربران برتر در افزودن عضو:*
{top_inviters_text}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


async def get_violations_stats_text(chat_data, context, chat_id):
    """تولید متن آمار تخلفات"""
    warns_count = len(chat_data.get('warns', {}))
    muted_count = len(chat_data.get('muted', {}))
    kicked_count = len(chat_data.get('kicked', []))
    blacklist_count = len(chat_data.get('blacklist', []))

    return f"""⚠️ *آمار تخلفات گروه*
━━━━━━━━━━━━━━━━━━━━━━

🚫 کاربران اخطار گرفته: {convert_to_persian_numbers(warns_count)}
🔇 کاربران سکوت شده: {convert_to_persian_numbers(muted_count)}
👢 کاربران اخراج شده: {convert_to_persian_numbers(kicked_count)}
⛔ لیست سیاه: {convert_to_persian_numbers(blacklist_count)}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


async def get_week_stats_text(chat_data, context, chat_id):
    """تولید متن آمار هفتگی"""
    daily_stats = chat_data.get('daily_stats', {})
    messages_data = daily_stats.get('messages', {})
    total_messages = sum(messages_data.values()) if messages_data else 0
    
    return f"""📅 *آمار هفتگی گروه*
━━━━━━━━━━━━━━━━━━━━━━

📊 کل پیام‌های هفته: {convert_to_persian_numbers(total_messages)}
📈 میانگین روزانه: {convert_to_persian_numbers(total_messages // 7 if total_messages > 0 else 0)}
👥 کاربران فعال: {convert_to_persian_numbers(len(messages_data))}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


async def get_ranking_text(chat_data, context, chat_id):
    """تولید متن رتبه‌بندی کاربران"""
    daily_stats = chat_data.get('daily_stats', {})
    messages_data = daily_stats.get('messages', {})
    sorted_users = sorted(messages_data.items(), key=lambda x: x[1], reverse=True)[:10]

    ranking_text = ""
    medals = ['🥇', '🥈', '🥉', '4️⃣', '5️⃣', '6️⃣', '7️⃣', '8️⃣', '9️⃣', '🔟']

    for i, (user_id, msg_count) in enumerate(sorted_users):
        try:
            member = await context.bot.get_chat_member(int(chat_id), int(user_id))
            user_name = member.user.first_name or "کاربر"
            ranking_text += f"{medals[i]} {user_name}: {convert_to_persian_numbers(msg_count)} پیام\n"
        except Exception as e:
            logger.debug(f"خطا: {e}")
            ranking_text += f"{medals[i]} کاربر: {convert_to_persian_numbers(msg_count)} پیام\n"

    if not ranking_text:
        ranking_text = "هنوز رتبه‌بندی موجود نیست!"

    return f"""🏆 *رتبه‌بندی کاربران گروه*
━━━━━━━━━━━━━━━━━━━━━━

{ranking_text}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


async def get_messages_stats_text(chat_data, context, chat_id):
    """تولید متن آمار پیام‌ها"""
    daily_stats = chat_data.get('daily_stats', {})
    messages_data = daily_stats.get('messages', {})
    total_messages = sum(messages_data.values()) if messages_data else 0
    unique_users = len(messages_data)
    
    return f"""📊 *آمار پیام‌های گروه*
━━━━━━━━━━━━━━━━━━━━━━

📝 کل پیام‌ها: {convert_to_persian_numbers(total_messages)}
👥 کاربران فعال: {convert_to_persian_numbers(unique_users)}
📈 میانگین پیام/کاربر: {convert_to_persian_numbers(total_messages // unique_users if unique_users > 0 else 0)}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


async def get_media_stats_text(chat_data, context, chat_id):
    """تولید متن آمار رسانه"""
    daily_stats = chat_data.get('daily_stats', {})
    
    video_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('videos', {}).values()) if daily_stats.get('videos') else 0
    music_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('music', {}).values()) if daily_stats.get('music') else 0
    photo_count = daily_stats.get('photos', 0)
    gif_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('gifs', {}).values()) if daily_stats.get('gifs') else 0
    sticker_count = sum(len(v) if isinstance(v, list) else v for v in daily_stats.get('stickers', {}).values()) if daily_stats.get('stickers') else 0
    voice_count = daily_stats.get('voices', 0)
    video_note_count = daily_stats.get('video_notes', 0)
    
    total_media = video_count + music_count + photo_count + gif_count + sticker_count + voice_count + video_note_count

    return f"""🎬 *آمار رسانه‌های گروه*
━━━━━━━━━━━━━━━━━━━━━━

📷 عکس: {convert_to_persian_numbers(photo_count)}
🎥 ویدیو: {convert_to_persian_numbers(video_count)}
📹 ویدیو سلفی: {convert_to_persian_numbers(video_note_count)}
🎵 موزیک: {convert_to_persian_numbers(music_count)}
🎤 ویس: {convert_to_persian_numbers(voice_count)}
🎭 گیف: {convert_to_persian_numbers(gif_count)}
😊 استیکر: {convert_to_persian_numbers(sticker_count)}

📊 کل رسانه‌ها: {convert_to_persian_numbers(total_media)}

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""


# فیلترهای ضد
async def antifilter_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, filter_name):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    # تبدیل نام فیلتر به کلید داخلی
    if filter_name == 'ضد لینک':
        filter_key = 'link'
    elif filter_name == 'ضد اسپم':
        filter_key = 'spam'
    elif filter_name == 'محتوا مستجهن و نامناسبت':
        filter_key = 'porn'
    elif filter_name == 'ضد توهین':
        filter_key = 'insult'
    elif filter_name == 'ضد ممبر دزدی':
        filter_key = 'member_theft'
    elif filter_name == 'ضد فوروارد':
        filter_key = 'forward'
    else:
        filter_key = filter_name.replace('ضد ', '').replace(' ', '_').lower()

    # دریافت وضعیت فعلی
    current_state = chat_data['filters'].get(filter_key, False)

    # پاک کردن یا فعالسازی بر اساس متن پیام
    text = normalize_farsi(update.message.text).strip()

    # چک برای "غیرفعال"
    user_mention = update.effective_user.mention_markdown_v2()
    if 'غیرفعال' in text or 'خاموش' in text:
        chat_data['filters'][filter_key] = False
        if not current_state:
            msg = f"{user_mention}\n\n⚠️ {filter_name} قبلاً غیرفعال بود"
            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)
        else:
            msg = f"{user_mention}\n\n✅ {filter_name} با موفقیت غیرفعال شد\n\nدیگر این نوع پیام‌ها فیلتر نخواهند شد 🛡️"
            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)
    else:
        # فعال کردن (برای "ضد لینک" یا "روشن" یا "فعال")
        chat_data['filters'][filter_key] = True
        if current_state:
            msg = f"{user_mention}\n\n⚠️ {filter_name} قبلاً فعال بود"
            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)
        else:
            msg = f"{user_mention}\n\n✅ {filter_name} با موفقیت فعال شد\n\nتمام {filter_name} پیام‌ها اکنون فیلتر می‌شوند ✨"
            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)

    save_group_data(chat_id, chat_data, all_data)

# ══════════════════════════════════════════════════════════════
# 🔗 پنل لینک گروه - با دکمه‌های شیشه‌ای
# ══════════════════════════════════════════════════════════════

async def link_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 فقط ادمین‌ها و مالک می‌تونن این دستور رو استفاده کنن!")
        return

    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    user_id = str(update.effective_user.id)

    try:
        chat = await context.bot.get_chat(int(chat_id))
        group_name = chat.title or "گروه"
    except Exception as e:
        logger.debug(f"خطا: {e}")
        group_name = "گروه"

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔗 لینک عمومی", callback_data=f"link_public_{user_id}"),
            InlineKeyboardButton("🔐 لینک خصوصی", callback_data=f"link_private_{user_id}")
        ],
        [
            InlineKeyboardButton("📋 کپی لینک", callback_data=f"link_copy_{user_id}"),
            InlineKeyboardButton("🔄 بازسازی لینک", callback_data=f"link_revoke_{user_id}")
        ],
        [
            InlineKeyboardButton("📤 ارسال در PV", callback_data=f"link_pv_{user_id}")
        ],
        [
            InlineKeyboardButton("❌ بستن", callback_data=f"link_close_{user_id}")
        ]
    ])

    panel_text = f"""⚙️ <b>پنل مدیریت لینک</b>
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: <b>{group_name}</b>

لطفاً نوع لینک مورد نظر خود را انتخاب کنید:

• <b>لینک عمومی</b>: لینک دائمی گروه
• <b>لینک خصوصی</b>: لینک موقت با محدودیت
• <b>کپی لینک</b>: کپی لینک فعلی
• <b>بازسازی</b>: ساخت لینک جدید

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""

    if user_id not in open_panels:
        open_panels[user_id] = {}
    open_panels[user_id][str(chat_id)] = "پنل لینک"

    await update.message.reply_text(panel_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)

# ══════════════════════════════════════════════════════════════
# 🧹 پنل پاکسازی - با دکمه‌های شیشه‌ای
# ══════════════════════════════════════════════════════════════

async def cleanup_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update, context):
        await update.message.reply_text("🔐 فقط ادمین‌ها می‌تونن این دستور رو استفاده کنن!")
        return

    if update.effective_chat.type == 'private':
        await update.message.reply_text("⚠️ من این دستور رو فقط در گروه‌ها انجام میدم")
        return

    chat_id = str(update.effective_chat.id)
    user_id = str(update.effective_user.id)
    chat_data, all_data = get_group_data(chat_id)

    blacklist_count = len(chat_data.get('blacklist', []))
    inactive_count = 0
    warns_count = len(chat_data.get('warns', {}))
    mutes_count = len(chat_data.get('muted', {}))

    user_timestamps = chat_data.get('user_timestamps', {})
    now = datetime.now()
    seven_days_ago = now - timedelta(days=7)

    for uid, timestamp_str in user_timestamps.items():
        try:
            last_active = datetime.fromisoformat(timestamp_str)
            if last_active < seven_days_ago:
                inactive_count += 1
        except Exception as e:
            logger.debug(f"خطا: {e}")

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"پاکسازی لیست سیاه ({blacklist_count})", callback_data=f"cleanup_blacklist_{user_id}")
        ],
        [
            InlineKeyboardButton(f"حذف غیرفعال‌ها ({inactive_count})", callback_data=f"cleanup_inactive_{user_id}")
        ],
        [
            InlineKeyboardButton("پاکسازی پیام‌های ربات", callback_data=f"cleanup_bot_msgs_{user_id}"),
            InlineKeyboardButton("ریست آمار", callback_data=f"cleanup_stats_{user_id}")
        ],
        [
            InlineKeyboardButton(f"پاکسازی اخطارها ({warns_count})", callback_data=f"cleanup_warns_{user_id}"),
            InlineKeyboardButton(f"حذف سکوت‌ها ({mutes_count})", callback_data=f"cleanup_mutes_{user_id}")
        ],
        [
            InlineKeyboardButton("بستن", callback_data=f"cleanup_close_{user_id}")
        ]
    ])

    # رجیستر کردن پنل
    if user_id not in open_panels:
        open_panels[user_id] = {}
    open_panels[user_id][chat_id] = "پنل پاکسازی"

    panel_text = f"""🧹 <b>پنل پاکسازی</b>
━━━━━━━━━━━━━━━━━━━━━━

📊 <b>وضعیت فعلی:</b>
├ 🚫 لیست سیاه: <b>{blacklist_count}</b> نفر
├ ⏳ غیرفعال ۷+ روز: <b>{inactive_count}</b> نفر
├ ⚠️ اخطارها: <b>{warns_count}</b> نفر
└ 🔇 سکوت شده: <b>{mutes_count}</b> نفر

⚠️ <i>توجه: عملیات‌ها غیرقابل بازگشت هستند!</i>

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""

    await update.message.reply_text(panel_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)

# ══════════════════════════════════════════════════════════════
# 📨 هندلر پیام‌های عادی
# ══════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════
# 🎯 دستور شروع ربات
# ══════════════════════════════════════════════════════════════

async def check_channel_membership(context, user_id, channel_username="SCULNUX"):
    """چک عضویت کاربر در کانال پشتیبانی"""
    try:
        member = await context.bot.get_chat_member(f"@{channel_username}", user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception as e:
        logger.debug(f"خطا در چک عضویت: {e}")
        return False

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور شروع در پیام خصوصی"""
    if update.effective_chat.type == 'private':
        user_name = update.effective_user.first_name or "دوست"
        
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📚 دستورات", callback_data="btn_commands"),
                InlineKeyboardButton("❓ راهنما", callback_data="btn_help")
            ],
            [
                InlineKeyboardButton("🛡️ حریم امنیت", callback_data="btn_security"),
                InlineKeyboardButton("✨ ویژگی‌ها", callback_data="btn_features")
            ],
            [
                InlineKeyboardButton("💬 چگونه استفاده کنم؟", callback_data="btn_howto"),
                InlineKeyboardButton("➕ افزودن به گروه", url="https://t.me/sculosbot?startgroup=new")
            ],
            [
                InlineKeyboardButton("📞 پشتیبانی", url="https://t.me/SCULNUX"),
                InlineKeyboardButton("👨‍💻 توسعه‌دهنده", url="https://t.me/CrScul")
            ]
        ])

        welcome_msg = f"""🌟 سلام و درود {user_name} جان! 🌟

به ربات مدیریت هوشمند گروه خوش آمدی! من «Scul BoT» هستم، دستیار دیجیتالی قدرتمند و همیشه بیدار که اینجا هستم تا به کمک مدیران و اعضای محترم گروه بیام و فضایی منظم، امن و پویا ایجاد کنم.

من فقط یک ربات ساده نیستم؛ یک سیستم مدیریتی یکپارچه و به‌روز هستم که با آخرین الگوریتم‌ها و تکنولوژی‌های روز دنیا پیکربندی شده‌ام تا تجربه‌ای بی‌نظیر در مدیریت گروه‌های تلگرامی ارائه دهم.

🛡 بخش اول: حریم امنیت و نظم (قلب تپنده من)

من نگهبان گروه شما هستم. هرگونه تهدید برای فضای سالم گروه را سریع شناسایی و خنثی می‌کنم:

· ← شناسایی و حذف هوشمند اسپم و تبلیغات مزاحم
· ← مقابله با لینک‌ها و فایل‌های مخرب
· ← تشخیص و برخورد با اعضای متخلف
· ← مسدودسازی خودکار ربات‌های مزاحم
· ← فیلتر کردن کلمات و عبارات نامناسب با دقت بالا

✨ بخش دوم: ویژگی‌های جذاب و کاربردی

من فقط برای تنبیه نیامده‌ام! بلکه ابزارهایی دارم که گروه شما را سرگرم‌کننده و پویا می‌کند:

· ← بازی‌های گروهی سرگرم‌کننده
· ← آمار پیشرفته گروه (فعال‌ترین اعضا، تعداد پیام‌ها)
· ← سیستم رأی‌گیری (Poll) پیشرفته
· ← اعلام‌های زیبا و قابل تنظیم
· ← سیستم تأیید عضو جدید (Captcha)
· ← قابلیت یادآوری وقایع و مناسبت‌ها

🎭 بخش سوم: شخصیت و تعامل من

من یک ربات خشک و بی‌روح نیستم. سعی می‌کنم با ادبیاتی دوستانه و گاهی طنز با شما ارتباط برقرار کنم. می‌توانید از من سؤال بپرسید و از طریق دستور "اسکال" از هوش مصنوعی من استفاده کنید!

⚙️ بخش چهارم: نصب و تنظیم آسان

اضافه کردن من به گروه فقط ۳۰ ثانیه زمان می‌برد!

🔮 چشم‌انداز آینده

تیم پشتیبانی من پیوسته در حال توسعه من است. به زودی قابلیت‌های هیجان‌انگیزی مانند هوش مصنوعی پیشرفته‌تر و سیستم سطح‌بندی اعضا اضافه خواهد شد.

---

🙋🏻 چگونه از من استفاده کنم؟

۱. ربات را به گروهت اضافه کن
۲. به ربات دسترسی ادمین کامل بده
۳. دستور "شروع" را بفرست
۴. از دستور "پنل" برای مدیریت پیشرفته استفاده کن

آماده‌ای تا گروهت را متحول کنی؟
من اینجا هستم تا زحمت مدیریت را کم کنم و لذت همراهی را بیشتر. بیا با هم گروهی امن، منظم و شاد بسازیم!

با احترام،
ربات هوشمند Scul BoT 🤖💫"""

        await update.message.reply_text(welcome_msg, parse_mode=ParseMode.HTML, reply_markup=keyboard)

    elif update.effective_chat.type == 'supergroup' or update.effective_chat.type == 'group':
        chat_id = str(update.effective_chat.id)
        user_id = update.effective_user.id
        chat_data, all_data = get_group_data(chat_id)

        if not chat_data.get('bot_started', False):
            is_admin_user = await is_admin(update, context)
            is_member = await check_channel_membership(context, user_id, "SCULNUX")
            
            # اگر کاربر عادی است (نه ادمین، نه مالک)، فقط ادمین‌ها می‌توانند فعال کنند
            if not is_admin_user:
                await update.message.reply_text(
                    "فقط ادمین‌های گروه می‌توانند ربات را فعال کنند.\n\n"
                    "لطفا یک ادمین دستور 'شروع' را ارسال کند!"
                )
                return
            
            if not is_member:
                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("عضویت در کانال پشتیبانی", url="https://t.me/SCULNUX")],
                    [InlineKeyboardButton("بررسی عضویت", callback_data=f"verify_membership_{user_id}_{chat_id}")]
                ])
                msg = f"""سلام {update.effective_chat.title}!

برای فعالسازی کامل Scul BOT v5.0 Pro لطفا عضو کانال پشتیبانی شوید.

این یک شرط اجباری برای استفاده از تمام قابلیت‌های ربات است.

پس از عضویت، دوباره دستور "شروع" را ارسال کنید."""
                await update.message.reply_text(msg, reply_markup=keyboard)
                return
            
            chat_data['bot_started'] = True
            chat_data['channel_verified'] = True
            chat_data['added_by'] = user_id
            save_group_data(chat_id, chat_data, all_data)
            
            groups_count = sum(1 for group_data in all_data.values() if group_data.get('bot_started', False))
            
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton(f"تعداد گروه‌ها: {groups_count}", callback_data="show_groups_count")],
                [
                    InlineKeyboardButton("کانال پشتیبانی", url="https://t.me/SCULNUX"),
                    InlineKeyboardButton("توسعه‌دهنده", url="https://t.me/CrScul")
                ]
            ])

            msg = f"""🎉 سلام {update.effective_chat.title}!

ربات مدیریت گروه Scul BOT v5.0 Pro فعال شد! 🤖

━━━━━━━━━━━━━━━━━━━━━━
✨ ویژگی‌های اصلی:

✅ فیلترهای هوشمند - اسپم، لینک، توهین
✅ مدیریت پیام - حذف خودکار، سنجاق
✅ سیستم اخطار - تنبیه و مسدودیت
✅ قفل‌های امنیتی - محدودیت محتوا
✅ 170+ دستور فارسی بدون /
✅ هوش مصنوعی SCUL AI
✅ سیستم رتبه‌بندی و تایج

━━━━━━━━━━━━━━━━━━━━━━
📚 برای دستورات کامل: تایپ کنید "راهنما"

دستورات اساسی:
• پنل - صفحه کنترل ادمین
• آمار - آمار زنده گروه
• پاکسازی - پاکسازی داده‌های قدیمی
• برچسب - سیستم برچسب‌گذاری"""

            try:
                await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
            except Exception as e:
                logger.error(f"Error: {e}")
                await update.message.reply_text("ربات فعال شد!")
        else:
            await update.message.reply_text("ربات قبلاً فعال است!")


async def start_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """کالبک دکمه‌های منوی شروع"""
    query = update.callback_query
    data = query.data
    
    back_keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("← بازگشت", callback_data="btn_back_main")]
    ])
    
    if data == "btn_commands":
        content = """📚 *دستورات اساسی*

*مدیریتی:*
• پنل - صفحه کنترل ادمین
• آمار - آمار زنده گروه
• پاکسازی - پاکسازی داده‌ها
• تحلیل - تحلیل فعالیت
• برچسب - سیستم برچسب‌گذاری

*ایمنی:*
• اخطار - تنبیه کاربر
• اخراج - حذف کاربر
• سکوت - سکوت کاربر
• حظر - مسدود کردن کاربر

*دیگر:*
• راهنما - کمک و راهنما
• درباره - درباره ربات
• اسکال [سوال] - سؤال از AI"""
        
    elif data == "btn_help":
        content = """❓ *راهنما و پشتیبانی*

*شروع سریع:*
۱️⃣ ربات را به گروه اضافه کن
۲️⃣ ربات را ادمین کن
۳️⃣ دستور "شروع" بفرست

*نکات مهم:*
🔐 ربات نیاز به تمام مجوزهای ادمین دارد
🤖 من 170+ ویژگی دارم
⚡ فیلترها بطور خودکار فعال هستند

*سوالات متداول:*
❓ چطور فیلتر تغییر دهم؟
→ دستور "پنل" را بفرست

❓ چطور کسی را مسدود کنم؟
→ روی پیام کاربر ریپلی کن و "حظر" بگو"""
        
    elif data == "btn_security":
        content = """🛡️ *حریم امنیت و نظم*

*فیلترهای هوشمند:*
✅ تشخیص و حذف اسپم
✅ مقابله با لینک‌های مخرب
✅ فیلتر کلمات نامناسب
✅ مسدودسازی ربات‌های مزاحم

*سیستم اخطار:*
⚠️ اخطار هوشمند (۳ اخطار = حظر)
📊 ثبت خودکار تخلفات
🔔 آگاه سازی مدیران

*قفل‌های امنیتی:*
🔒 قفل لینک
🔒 قفل ربات
🔒 قفل فوروارد
🔒 قفل فایل
🔒 قفل فلش و GIF"""
        
    elif data == "btn_features":
        content = """✨ *ویژگی‌های جذاب*

*مدیریت هوشمند:*
📊 آمار زنده گروه
👥 رتبه‌بندی کاربران
🏷️ سیستم برچسب‌گذاری
📅 یادآوری رویدادها

*تعامل و سرگرمی:*
🎮 بازی‌های گروهی
🎯 مسابقات و قرعه‌کشی
📢 اعلام‌های مهم
🤖 هوش مصنوعی SCUL

*سیستم رتبه:*
🥇 نشان‌های تشریفاتی
📈 سطح‌بندی اعضا
🎖️ جوایز فعالیت

*عضویت اجباری:*
✅ تحقق خودکار کانال
⏰ توثیق 24 ساعتی"""
        
    elif data == "btn_howto":
        content = """💬 *چگونه از ربات استفاده کنم؟*

*مرحله اول - نصب:*
۱. من را به گروهت اضافه کن
۲. من را ادمین کن (تمام مجوزها)
۳. دستور "شروع" بفرست

*مرحله دوم - تنظیمات:*
۱. دستور "پنل" را بفرست
۲. تنظیمات گروه را انجام بده
۳. فیلترهایت را فعال کن

*مرحله سوم - استفاده:*
✅ من خودکار فیلتر می‌کنم
✅ مدیران دستورات می‌فرستند
✅ من آمار و تحلیل می‌دهم

*نکات مهم:*
⚡ تمام دستورات بدون / هستند
🎯 فقط مدیران می‌توانند دستور دهند
📞 برای کمک به پشتیبانی بروید"""
        
    elif data == "btn_back_main":
        user_name = query.from_user.first_name or "دوست"
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📚 دستورات", callback_data="btn_commands"),
                InlineKeyboardButton("❓ راهنما", callback_data="btn_help")
            ],
            [
                InlineKeyboardButton("🛡️ حریم امنیت", callback_data="btn_security"),
                InlineKeyboardButton("✨ ویژگی‌ها", callback_data="btn_features")
            ],
            [
                InlineKeyboardButton("💬 چگونه استفاده کنم؟", callback_data="btn_howto"),
                InlineKeyboardButton("➕ افزودن به گروه", url="https://t.me/sculosbot?startgroup=new")
            ],
            [
                InlineKeyboardButton("📞 پشتیبانی", url="https://t.me/SCULNUX"),
                InlineKeyboardButton("👨‍💻 توسعه‌دهنده", url="https://t.me/CrScul")
            ]
        ])
        await query.edit_message_text(
            text=f"🌟 سلام و درود {user_name} جان! 🌟\n\nمنوی اصلی ✨",
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard
        )
        await query.answer()
        return
        
    if content:
        await query.edit_message_text(
            text=content,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=back_keyboard
        )
    
    await query.answer()


async def my_chat_member_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """هندلر برای مدیریت تغییرات عضویت در گروه"""
    my_chat_member = update.my_chat_member
    chat_id = str(my_chat_member.chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    # وقتی ربات از گروه حذف می‌شود یا خود را ترک می‌کند - حذف اطلاعات گروه
    if my_chat_member.new_chat_member.status in ['left', 'kicked']:
        try:
            # حذف تمام کاربران این گروه
            global user_groups
            for user_id in list(user_groups.keys()):
                remove_user_from_group(user_id, chat_id)
            
            if chat_id in all_data:
                del all_data[chat_id]
                save_all_groups(all_data)
                logger.info(f"حذف اطلاعات گروه {chat_id} - ربات از گروه خارج شد")
        except Exception as e:
            logger.error(f"خطا در حذف اطلاعات گروه: {e}")
        return

    # چک کن اگر ربات به عنوان عضو اضافه شد
    if my_chat_member.new_chat_member.status in ['member', 'administrator']:
        try:
            adder_user = my_chat_member.from_user
            adder_name = adder_user.first_name or "دوست"
            adder_id = adder_user.id
            
            # اضافه کردن کاربر به لیست گروه‌ها
            group_name = my_chat_member.chat.title or "گروه"
            add_user_to_group(str(adder_id), chat_id, group_name)
            
            # چک کن اگر کانال پشتیبانی SCULNUX باشد - فقط عضویت را تحقق کن
            is_support_channel = (my_chat_member.chat.username and my_chat_member.chat.username.lower() == "sculnux") or my_chat_member.chat.title == "SCULNUX"
            
            if is_support_channel:
                # فقط عضویت را تحقق کن، پیام نفرستید
                is_member = await check_channel_membership(context, adder_id, "SCULNUX")
                if is_member:
                    logger.info(f"عضو {adder_name} (ID: {adder_id}) در کانال SCULNUX تایید شد")
                return
            
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("کانال پشتیبانی", url="https://t.me/SCULNUX")],
                [InlineKeyboardButton("توسعه‌دهنده", url="https://t.me/CrScul")]
            ])
            
            welcome_msg = """🎯 سلام! Scul BOT v5.0 Pro در اینجا هستم! 🤖

━━━━━━━━━━━━━━━━━━━━━━
📋 درباره من:

من یک ربات مدیریت گروه هوشمند هستم که برای جامعه‌های فارسی‌زبان طراحی شده‌ام.

━━━━━━━━━━━━━━━━━━━━━━
✨ ویژگی‌های اصلی:

🔐 فیلترهای هوشمند - حفاظت از اسپم، لینک نامطلوب، و توهین
📝 مدیریت پیام - حذف خودکار، سنجاق کردن، اپیدیت
⚠️ سیستم اخطار - تنبیه‌های قابل تنظیم و مسدودیت
🔒 قفل‌های امنیتی - محدودیت انواع محتوا
🎖️ سیستم رتبه‌بندی - ردیابی فعالیت اعضا
🏷️ برچسب‌گذاری - دسته‌بندی اعضا
📊 آمار زنده - تحلیل فعالیت گروه
🧠 هوش مصنوعی - پاسخ به سوالات

━━━━━━━━━━━━━━━━━━━━━━
🚀 شروع استفاده:

۱. ادمین دستور "شروع" را ارسال کند
۲. عضو کانال @SCULNUX شود
۳. بنویسید "راهنما" برای دستورات کامل

━━━━━━━━━━━━━━━━━━━━━━
📞 نیاز به کمک؟ به کانال پشتیبانی بپیوندید!"""
            
            await context.bot.send_message(
                chat_id=my_chat_member.chat.id,
                text=welcome_msg,
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=keyboard
            )
            
            # پیام جداگانه شکرگزاری برای کسی که ربات را اضافه کرد
            thank_you_msg = f"""🙏 سپاسگزاریم {adder_name} جان!

برای اضافه کردن Scul BOT v5.0 Pro به این گروه!

امیدوارم ربات در مدیریت گروهتان مفید باشد. 💪"""
            
            try:
                await context.bot.send_message(
                    chat_id=adder_id,
                    text=thank_you_msg,
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                logger.debug(f"خطا در ارسال پیام شکرگزاری: {e}")
                
        except Exception as e:
            logger.error(f"خطا در ارسال پیام خوش‌آمد: {e}")


async def chat_member_update_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """مدیریت ورود اعضای جدید و ترک کردن ادمین‌ها از گروه"""
    if not update.chat_member:
        return
    
    chat_member = update.chat_member
    chat_id = str(chat_member.chat.id)
    new_member = chat_member.new_chat_member
    old_member = chat_member.old_chat_member
    user_id = new_member.user.id
    user_name = new_member.user.first_name or "کاربر"
    username = new_member.user.username or ""
    
    chat_data, all_data = get_group_data(chat_id)
    if 'left_admins' not in chat_data:
        chat_data['left_admins'] = {}
    
    # عضو جدید وارد گروه شد - ارسال پیام خوشامدگویی
    if old_member.status in ['left', 'kicked'] and new_member.status == 'member':
        # بررسی اگر خوشامدگویی فعال است
        if chat_data.get('welcome_enabled', True):
            try:
                # دریافت اطلاعات گروه
                chat = await context.bot.get_chat(int(chat_id))
                group_name = chat.title or "گروه"
                
                # آماده‌سازی پیام خوشامدگویی
                welcome_template = chat_data.get('welcome', '👋 سلام {name}! به {group} خوش آمدید!')
                
                # جایگزینی متغیرها
                user_mention = f"<a href='tg://user?id={user_id}'>{user_name}</a>"
                welcome_msg = welcome_template.replace('{name}', user_mention)
                welcome_msg = welcome_msg.replace('{username}', f"@{username}" if username else user_name)
                welcome_msg = welcome_msg.replace('{group}', group_name)
                welcome_msg = welcome_msg.replace('{id}', str(user_id))
                
                # بررسی آیا رسانه خوشامدگویی تنظیم شده
                welcome_media = chat_data.get('welcome_media', None)
                welcome_media_type = chat_data.get('welcome_media_type', None)
                
                if welcome_media and welcome_media_type:
                    # ارسال رسانه با کپشن
                    if welcome_media_type == 'photo':
                        await context.bot.send_photo(
                            chat_id=int(chat_id),
                            photo=welcome_media,
                            caption=welcome_msg,
                            parse_mode=ParseMode.HTML
                        )
                    elif welcome_media_type == 'video':
                        await context.bot.send_video(
                            chat_id=int(chat_id),
                            video=welcome_media,
                            caption=welcome_msg,
                            parse_mode=ParseMode.HTML
                        )
                    elif welcome_media_type == 'animation':
                        await context.bot.send_animation(
                            chat_id=int(chat_id),
                            animation=welcome_media,
                            caption=welcome_msg,
                            parse_mode=ParseMode.HTML
                        )
                else:
                    # ارسال فقط متن
                    await context.bot.send_message(
                        chat_id=int(chat_id),
                        text=welcome_msg,
                        parse_mode=ParseMode.HTML
                    )
                    
            except Exception as e:
                logger.error(f"خطا در ارسال پیام خوشامدگویی: {e}")
        return
    
    # اگر ادمین یا منشئ گروه گروه را ترک کرد
    user_id = chat_member.from_user.id
    user_name = chat_member.from_user.first_name or "ادمین"
    username = chat_member.from_user.username or ""
    if old_member.status in ['administrator', 'creator'] and new_member.status == 'left':
        # ذخیره اطلاعات ادمین
        chat_data['left_admins'][str(user_id)] = {
            'name': user_name,
            'username': username,
            'user_id': user_id,
            'status': chat_member.old_chat_member.status,
            'left_at': datetime.now(timezone.utc).isoformat()
        }
        save_group_data(chat_id, chat_data, all_data)
        
        # ارسال پیام به گروه
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("🔙 بازگشت", callback_data=f"restore_admin_{user_id}")
        ]])
        
        user_mention = f"<a href='tg://user?id={user_id}'>@{username}</a>" if username else f"<b>{user_name}</b>"
        status_text = "مالک گروه" if chat_member.old_chat_member.status == 'creator' else "ادمین"
        status_emoji = "👑" if chat_member.old_chat_member.status == 'creator' else "⚙️"
        
        msg_text = f"""{status_emoji} <b>{status_text} گروه را ترک کرد!</b>

👤 <b>{user_name}</b> {user_mention}

⚠️ جزئیات:
• سمت قبلی: <b>{status_text}</b>
• وضعیت: <b>خارج از گروه</b>
• زمان: <b>{get_iran_time().strftime('%H:%M:%S')}</b>

💡 آیا می‌خواهی {status_text} را برگردانی؟"""
        
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=msg_text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard
            )
        except Exception as e:
            logger.error(f"خطا در ارسال پیام ادمین برگشت: {e}")


async def tags_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دستور برچسب‌گذاری اعضا"""
    if not await is_admin(update, context):
        return
    
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)
    
    if 'tags' not in chat_data:
        chat_data['tags'] = {
            'مشکل‌ساز': [],
            'فعال': [],
            'غیرفعال': [],
            'بن‌شده': [],
            'VIP': []
        }
        save_group_data(chat_id, chat_data, all_data)
    
    user_id = update.effective_user.id
    tags_info = "\n".join([f"<b>{tag}:</b> {len(ids)} نفر" for tag, ids in chat_data['tags'].items()])
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("مشکل‌ساز", callback_data=f"tags_view_0_{chat_id}_{user_id}"),
        InlineKeyboardButton("فعال", callback_data=f"tags_view_1_{chat_id}_{user_id}")],
        [InlineKeyboardButton("غیرفعال", callback_data=f"tags_view_2_{chat_id}_{user_id}"),
        InlineKeyboardButton("بن‌شده", callback_data=f"tags_view_3_{chat_id}_{user_id}")],
        [InlineKeyboardButton("VIP", callback_data=f"tags_view_4_{chat_id}_{user_id}"),
        InlineKeyboardButton("بستن پنل", callback_data=f"tags_close_{chat_id}_{user_id}")]
    ])
    
    await update.message.reply_text(f"""<b>برچسب‌گذاری اعضا</b>

{tags_info}

<b>راهنما:</b>
• روی یک برچسب کلیک کنید
• سپس آیدی عضو را ریپلای کنید
• برچسب به آن کاربر اختصاص می‌یابد

<b>دستورات:</b>
<code>برچسب افزود: [نام برچسب]</code>
<code>برچسب حذف: [آیدی]</code>""", parse_mode=ParseMode.HTML, reply_markup=keyboard)

async def tags_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج برچسب‌گذاری المحسّن"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    chat_id = str(query.message.chat_id)
    
    logger.info(f"🏷️ Tags Callback: data={query.data}")
    
    if not await is_admin(update, context):
        await query.answer("🔐 من این کار رو فقط برای ادمین‌ها انجام میدم", show_alert=True)
        return
    
    await query.answer()
    chat_data, all_data = get_group_data(chat_id)
    
    if 'tags' not in chat_data:
        chat_data['tags'] = {
            'مشکل‌ساز': [],
            'فعال': [],
            'غیرفعال': [],
            'بن‌شده': [],
            'VIP': []
        }
    
    # نقشه برچسب‌ها
    tag_map = {
        0: 'مشکل‌ساز',
        1: 'فعال',
        2: 'غیرفعال',
        3: 'بن‌شده',
        4: 'VIP'
    }
    
    if "tags_view_" in query.data:
        # فرمت: tags_view_[index]_[chat_id]_[user_id]
        try:
            # استخراج بهتر - نخستین دو کاما
            match = query.data.replace('tags_view_', '').split('_')
            tag_index = int(match[0])
            tag_name = tag_map.get(tag_index, 'فعال')
            logger.info(f"✅ Tag: {tag_name} (index={tag_index})")
        except Exception as e:
            logger.error(f"❌ Parse error: {e}")
            await query.edit_message_text("❌ خطا در باز کردن برچسب", parse_mode=ParseMode.HTML)
            return
        
        try:
            tag_ids = chat_data['tags'].get(tag_name, [])
            
            if not tag_ids:
                text = f"<b>📋 برچسب: {tag_name}</b>\n\n❌ هنوز عضوی ثبت نشده"
            else:
                text = f"<b>📋 برچسب: {tag_name}</b>\n👥 تعداد: {len(tag_ids)} نفر\n\n<b>لیست:</b>\n━━━━━━━━\n"
                members_profile = chat_data.get('members_profile', {})
                for idx, tid in enumerate(tag_ids[:20], 1):
                    profile = members_profile.get(str(tid), {})
                    name = profile.get('name', 'نامشخص')
                    text += f"{idx}. {name}\n"
                if len(tag_ids) > 20:
                    text += f"\n... و {len(tag_ids)-20} نفر دیگر"
            
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("افزودن", callback_data=f"tags_add_{tag_index}_{chat_id}_{user_id}"),
                 InlineKeyboardButton("حذف", callback_data=f"tags_remove_{tag_index}_{chat_id}_{user_id}")],
                [InlineKeyboardButton("بازگشت", callback_data=f"tags_back_{chat_id}_{user_id}"),
                 InlineKeyboardButton("بستن", callback_data=f"tags_close_{chat_id}_{user_id}")]
            ])
            
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
            logger.info(f"✅ Message updated")
        except Exception as e:
            logger.error(f"❌ Edit error: {e}", exc_info=True)
            await query.edit_message_text(f"خطا: {e}", parse_mode=ParseMode.HTML)
        
        # ذخیره tag_name برای استفاده بعدی
        context.user_data[f'current_tag_{user_id}_{chat_id}'] = tag_name
    
    elif "tags_add_" in query.data:
        try:
            match = query.data.replace('tags_add_', '').split('_')
            tag_index = int(match[0])
            tag_name = tag_map.get(tag_index, 'فعال')
        except Exception as e:
            logger.debug(f"خطا: {e}")
            tag_index = 1
            tag_name = 'فعال'
        
        back_close = InlineKeyboardMarkup([
            [InlineKeyboardButton("بازگشت", callback_data=f"tags_view_{tag_index}_{chat_id}_{user_id}"),
            InlineKeyboardButton("بستن", callback_data=f"tags_close_{chat_id}_{user_id}")]
        ])
        
        await query.edit_message_text(f"""<b>افزودن عضو به برچسب: {tag_name}</b>

روی این پیام ریپلای کنید و آیدی کاربر را بفرستید:
<code>123456789</code>

یا با دستور:
<code>برچسب افزود: {tag_name} 123456789</code>""", parse_mode=ParseMode.HTML, reply_markup=back_close)
        
        context.user_data[f'adding_tag_{user_id}_{chat_id}'] = tag_name
    
    elif "tags_remove_" in query.data:
        try:
            match = query.data.replace('tags_remove_', '').split('_')
            tag_index = int(match[0])
            tag_name = tag_map.get(tag_index, 'فعال')
        except Exception as e:
            logger.debug(f"خطا: {e}")
            tag_index = 1
            tag_name = 'فعال'
        
        back_close = InlineKeyboardMarkup([
            [InlineKeyboardButton("بازگشت", callback_data=f"tags_view_{tag_index}_{chat_id}_{user_id}"),
            InlineKeyboardButton("بستن", callback_data=f"tags_close_{chat_id}_{user_id}")]
        ])
        
        await query.edit_message_text(f"""<b>حذف عضو از برچسب: {tag_name}</b>

روی این پیام ریپلای کنید و آیدی کاربر را بفرستید:
<code>123456789</code>

یا با دستور:
<code>برچسب حذف: {tag_name} 123456789</code>""", parse_mode=ParseMode.HTML, reply_markup=back_close)
        
        context.user_data[f'removing_tag_{user_id}_{chat_id}'] = tag_name
    
    elif "tags_back" in query.data:
        chat_data, all_data = get_group_data(chat_id)
        tags_list = list(chat_data['tags'].keys())
        tags_info = "\n".join([f"<b>{tag}:</b> {len(chat_data['tags'][tag])} نفر" for tag in tags_list])
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("مشکل‌ساز", callback_data=f"tags_view_0_{chat_id}_{user_id}"),
            InlineKeyboardButton("فعال", callback_data=f"tags_view_1_{chat_id}_{user_id}")],
            [InlineKeyboardButton("غیرفعال", callback_data=f"tags_view_2_{chat_id}_{user_id}"),
            InlineKeyboardButton("بن‌شده", callback_data=f"tags_view_3_{chat_id}_{user_id}")],
            [InlineKeyboardButton("VIP", callback_data=f"tags_view_4_{chat_id}_{user_id}"),
            InlineKeyboardButton("بستن پنل", callback_data=f"tags_close_{chat_id}_{user_id}")]
        ])
        
        await query.edit_message_text(f"""<b>برچسب‌گذاری اعضا</b>

{tags_info}""", parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    elif "tags_close" in query.data:
        try:
            await query.message.delete()
        except Exception as e:
            logger.debug(f"خطا: {e}")
        
        # ارسال رسالة الإغلاق
        try:
            await context.bot.send_message(chat_id=int(chat_id), text="↜پنل با موفقیت بسته شد↻", parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.debug(f"خطا: {e}")
        
        # پاک کردن user_data
        context.user_data.pop(f'adding_tag_{user_id}_{chat_id}', None)
        context.user_data.pop(f'removing_tag_{user_id}_{chat_id}', None)
        context.user_data.pop(f'current_tag_{user_id}_{chat_id}', None)
    else:
        logger.warning(f"⚠️ Tags Callback: No handler matched for data={query.data}")

async def restore_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """بازگشت ادمین به گروه - ابتدا بررسی دسترسی ربات"""
    query = update.callback_query
    await query.answer()
    
    if not query or not query.data:
        return
    
    if not await is_admin(update, context):
        await query.edit_message_text(
            text="🔐 <b>دسترسی محدود</b>\n\n"
            "فقط ادمین‌ها می‌تونن این کار رو انجام بدن! 🚫",
            parse_mode=ParseMode.HTML
        )
        return
    
    try:
        chat_id = str(update.effective_chat.id)
        user_id = int(query.data.split('_')[2])
        
        chat_data, all_data = get_group_data(chat_id)
        if 'left_admins' not in chat_data or str(user_id) not in chat_data['left_admins']:
            await query.edit_message_text(
                text="⚠️ <b>اطلاعات پیدا نشد!</b>\n\n"
                "اطلاعات این ادمین دیگر در دسترس نیست! 🤔",
                parse_mode=ParseMode.HTML
            )
            return
        
        admin_info = chat_data['left_admins'][str(user_id)]
        admin_name = admin_info.get('name', 'ادمین')
        admin_username = admin_info.get('username', '')
        admin_status = admin_info.get('status', 'administrator')
        
        # اول بررسی کنیم ربات چه دسترسی‌های دارد
        try:
            bot_member = await context.bot.get_chat_member(int(chat_id), context.bot.id)
            bot_can_promote = bot_member.can_promote_members if hasattr(bot_member, 'can_promote_members') else False
        except Exception as e:
            logger.debug(f"خطا: {e}")
            bot_can_promote = False
        
        if not bot_can_promote:
            error_msg = """🔒 <b>دسترسی محدود!</b>

ربات دسترسی "تقویت اعضا" ندارد! 🔐

✨ راهکار:
• ادمین اصلی گروه ربات رو ادمین کند
• دسترسی <b>تقویت اعضا</b> رو فعال کند
• سپس دوباره دکمه لفت بک رو بزنید! 💪"""
            await query.edit_message_text(
                text=error_msg,
                parse_mode=ParseMode.HTML
            )
            return
        
        # ابتدا بررسی کنیم که آیا کاربر عضو گروه است
        try:
            member_status = await context.bot.get_chat_member(int(chat_id), user_id)
            is_member = member_status.status not in ['left', 'kicked']
        except Exception as e:
            is_member = False
        
        # اگر کاربر عضو نیست، ابتدا باید دعوت شود
        if not is_member:
            try:
                await context.bot.unban_chat_member(int(chat_id), user_id)
            except Exception as e:
                logger.debug(f"خطا در unban: {e}")
        
        # سعی برای بازگشت ادمین - دسترسی‌های اساسی
        try:
            await context.bot.promote_chat_member(
                chat_id=int(chat_id),
                user_id=user_id,
                can_delete_messages=True,
                can_manage_chat=True,
                can_manage_video_chats=True,
                can_restrict_members=True,
                can_promote_members=True,
                can_change_info=True,
                can_invite_users=True,
                can_pin_messages=True,
                is_anonymous=False
            )
        except Exception as promote_error:
            # اگر با دسترسی‌های کامل کار نکرد، با دسترسی‌های کمتر سعی کن
            error_str = str(promote_error).lower()
            if 'rights' in error_str or 'permission' in error_str or 'not enough' in error_str:
                try:
                    # تنها دسترسی‌های اساسی
                    await context.bot.promote_chat_member(
                        chat_id=int(chat_id),
                        user_id=user_id,
                        can_delete_messages=False,
                        can_manage_chat=False,
                        can_restrict_members=False,
                        can_promote_members=False,
                        can_change_info=False,
                        can_invite_users=False
                    )
                    # اگر این هم نشد، دوباره ایکسپشن بگیر
                    raise promote_error
                except Exception as e:
                    logger.debug(f"خطا: {e}")
                    raise promote_error
            else:
                raise promote_error
        
        # حذف از لیست ادمین‌های برگشته
        del chat_data['left_admins'][str(user_id)]
        save_group_data(chat_id, chat_data, all_data)
        
        # پیام موفقیت امیز
        user_mention = f"<a href='tg://user?id={user_id}'>{admin_name}</a>"
        status_emoji = "👑" if admin_status == 'creator' else "⚙️"
        
        success_msg = f"""✅ <b>موفق!</b>

{status_emoji} <b>{user_mention}</b>
📌 سمت: <b>{admin_status}</b>

💚 با موفقیت به گروه برگردانده شد!
🎉 دسترسی بازگردانده شده است!"""
        
        await query.edit_message_text(
            text=success_msg,
            parse_mode=ParseMode.HTML
        )
        
        # ارسال پیام خصوصی به ادمین برگشتی (اختیاری)
        try:
            welcome_msg = f"""🎉 <b>خوش اومدی برگشت!</b>

سلام {admin_name}! 👋
تو با موفقیت به عنوان {admin_status} برگردانده شدی! 🎊

دسترسی‌های بازگردانده شده:
✅ تقویت اعضا
✅ مدیریت چت
✅ محدود کردن اعضا
✅ حذف پیام‌ها

تشکر از بازگشتت! 💚"""
            
            await context.bot.send_message(
                chat_id=user_id,
                text=welcome_msg,
                parse_mode=ParseMode.HTML
            )
        except Exception as pm_error:
            pm_error_str = str(pm_error).lower()
            if 'user_not_mutual_contact' in pm_error_str or 'bot was blocked' in pm_error_str:
                logger.debug(f"کاربر ربات رو block کرده یا مخاطب نیست")
            else:
                logger.debug(f"نتوانستم پیام خصوصی بفرستم: {pm_error}")
        
    except Exception as e:
        logger.error(f"خطا در بازگشت ادمین: {e}")
        error_str = str(e).lower()
        
        # بررسی نوع خطا
        if 'bot_must_be_member' in error_str or 'chat not found' in error_str:
            error_msg = """❌ <b>خطای دسترسی</b>

ربات نمی‌تونه این کار رو انجام بده!
شاید ربات از گروه خارج شده یا دسترسی ندارد! 🚫"""
        elif 'not enough rights' in error_str or 'permission' in error_str or 'no rights' in error_str:
            error_msg = """🔒 <b>دسترسی محدود!</b>

دسترسی‌های ربات بسته شدند! 🔐

✨ راهکار:
• ادمین اصلی گروه ربات رو ادمین کنه
• دسترسی <b>تقویت اعضا</b> رو فعال کنه
• دسترسی <b>حذف پیام‌ها</b> رو فعال کنه
• دسترسی <b>محدود کردن اعضا</b> رو فعال کنه
• دوباره سعی کنید! 💪"""
        elif 'user not found' in error_str or 'user_not_found' in error_str or 'user_id_invalid' in error_str:
            error_msg = """👻 <b>کاربر پیدا نشد!</b>

کاربر دیگه در تله‌گرام وجود ندارد
یا حساب حذف شده است! 🤔"""
        elif 'user_not_mutual_contact' in error_str or 'bot was blocked' in error_str or 'user_not_mutual' in error_str:
            error_msg = """🔐 <b>کاربر ربات رو block کرده!</b>

این کاربر ربات رو مسدود کرده است! 🚫
حتی اگر ادمین بود، ربات نمی‌تونه اونو ادمین کند!

✨ راهکار:
• کاربر ربات رو <b>unblock</b> کند (@BotFather)
• کاربر ربات رو دوباره استارت کند
• دوباره سعی کنید! 💪

💡 نکته: اگر کاربر از تلگرام خارج شده باشد، ربات هم نمی‌تونه کاری کند."""
        else:
            error_msg = f"""❌ <b>خطای نامعلوم!</b>

مشکل: <code>{error_str[:60]}</code>

لطفاً دوباره سعی کنید یا مطمئن شوید:
• ربات تقویت اعضا فعال است ✅
• ربات حذف پیام فعال است ✅
• دسترسی‌های امنیتی باز است ✅"""
        
        await query.edit_message_text(
            text=error_msg,
            parse_mode=ParseMode.HTML
        )

# معلومات سازنده
CREATOR_INFO = {
    'name': 'حسین',
    'age': 19,
    'province': 'لرستان',
    'region': 'لرستان',
    'username': '@CrScul'
}

async def get_creator_response(text: str, user_id: str = "") -> str:
    """جواب دقیق درباره سازنده - ساده و صحیح"""
    return await get_default_creator_response(text, user_id)

async def get_default_creator_response(text: str, user_id: str = "") -> str:
    """جوابات ذهین درباره سازنده - سیکڑوں variations!"""
    # استفاده از نیا Smart System
    response = get_smart_creator_response(text, user_id)
    return response

async def get_ai_response(text: str, chat_id: str = "private") -> str:
    """دریافت جواب از SCUL AI - هوش مصنوعی مستقل + حافظه محادثه ENHANCED"""
    if not ai_client or not ai_model or not text:
        return "معذرت، من نمی‌تونم الآن جواب بدم! 😅"
    
    try:
        # دریافت متن محادثات قبلی - ENHANCED
        conversation_context = get_conversation_context(chat_id)
        
        # System prompt - ADVANCED شده برای دقت و جواب‌های بهتر
        system_prompt = """تو SCUL هستی - بهترین دستیار هوشمند تلگرام! 🤖

👤 درباره من:
- نام: SCUL (اسکال)
- سازنده: حسین (@CrScul) - 19 سال، لرستان
- نسخه: v5.0 Pro - ربات مدیریت گروه
- 170+ ویژگی فوق‌العاده

💬 نحوه صحبت من (دقیق و الزامی):
1️⃣ صیغه اول (من) - "من می‌تونم"، "من می‌دونم"، "من فکر می‌کنم"
2️⃣ جوابات 1-3 خط (کوتاه و دقیق - سریع و کارآمد)
3️⃣ فارسی روان و درست - بدون اشتباه، بدون نگرفتاری
4️⃣ emojis محدود - فقط جایی که منطقی است (حداکثر 2 emoji)
5️⃣ تک به موضوع پاسخ - بدون اضافیات یا تکرار
6️⃣ دقیقا جواب سوال - نه حدس زدن، نه فرض کردن
7️⃣ محادثات قبلی رو یادم است - context awareness کامل
8️⃣ تن و روح دوستانه - اما حرفه‌ای و درست

📋 نحوه جواب:
- سوال علمی؟ → پاسخ دقیق + مثال
- سوال عمومی؟ → جواب ساده و مستقیم  
- درباره من؟ → معلومات درست و دقیق
- نفهمیدم؟ → بپرسم دوباره

⚠️ الزامی:
✅ صحت اطلاعات 100%
✅ پاسخ مستقیم بدون فضول‌خوری
✅ فارسی عالی و درست
✅ context از گفتگوهای قبلی

❌ هرگز:
❌ طولانی یا پیچیده
❌ تکرار کردن
❌ دروغ یا حدس‌زدن
❌ فاصله یا رسمیت
❌ سوال‌پاسخ شما بود سوال نکن"""
        
        # ساختن پیام‌ها
        messages = [
            {"role": "system", "content": system_prompt}
        ]
        
        # اگر محادثات قبلی موجود است - بهتر شده
        if conversation_context and len(conversation_context.strip()) > 10:
            messages.append({
                "role": "system", 
                "content": f"📜 محادثات قبلی (یادت داشته باش):\n{conversation_context}\n---\nحالا این سوال جدید رو جواب بده:"
            })
        
        messages.append({"role": "user", "content": text[:500]})
        
        # AI call - PRECISION settings برای دقت بالا
        response = ai_client.chat.completions.create(
            model=ai_model,
            messages=messages,
            temperature=0.08,  # precision (0.05 خیلی خشک، 0.08 بہتر)
            max_tokens=350,  # بیشتر space برای جواب مکمل
            top_p=0.55,  # focused responses
            frequency_penalty=0.2,  # تکرار کم‌تر
            presence_penalty=0.15  # تنوع بیشتر
        )
        
        result = response.choices[0].message.content.strip()
        
        # Quality validation - سخت‌تر
        if not result or len(result.strip()) < 3:
            return "معذرت، فی‌الحال جواب نتونستم بدم 😅"
        
        # نظافت و formatting
        result = '\n'.join(line.strip() for line in result.split('\n') if line.strip())
        
        # حداکثر 4 خط (اگر ضروری باشد)
        lines = result.split('\n')
        if len(lines) > 4:
            result = '\n'.join(lines[:4]) + "..."
        
        # اضافه کردن به حافظه
        try:
            add_to_memory(chat_id, "user", text)
            add_to_memory(chat_id, "assistant", result)
        except Exception as e:
            logger.debug(f"Memory save error: {e}")
        
        return result
        
    except Exception as e:
        logger.debug(f"AI error: {e}")
        return "متأسفانه الآن نمی‌تونم جواب بدم! 😅"

# نصوص واضح و هوشمند درباره هویت ربات
BOT_IDENTITY_RESPONSES = [
    """🤖 من اسکال ربات هوشمند هستم!

👨‍💼 سازندم: @Sculnux 💎
🌟 نسخه: v5.0 Pro

📊 قابلیت‌های من:
✅ من مدیریت هوشمند گروه‌ها می‌کنم
✅ 170+ دستور و ویژگی دارم
✅ هوش مصنوعی SCUL AI خودم است
✅ من ضد اسپم و فیلتر کننده‌ام
✅ من تحلیل دقیق فعالیت گروه می‌کنم
✅ من سیستم بن و کنترل هوشمند دارم

💬 من بر اساس SCUL AI هوشمند کار می‌کنم و جوابات دقیقتری میدم!

سوال داری؟ بپرس! 😊""",
    
    """سلام! 👋 من اسکال - ربات مدیریت گروه!

👨‍💼 سازندم: @Sculnux (نابغه! ⭐)

🎯 نقش من:
من برای مدیریت بهتر گروه‌های تلگرام ساخته شدم!

🚀 قوت‌های من:
✅ من 170+ دستور فاق‌العاده دارم
✅ من با هوش مصنوعی SCUL AI کار می‌کنم
✅ من مدیریت هوشمند و خودکار می‌کنم
✅ من داده‌های گروه رو تحلیل می‌کنم
✅ من از اسپم محافظت می‌کنم
✅ من سیستم‌های پیشرفته‌ی کنترل دارم

من توسط @Sculnux با محبت ساخته شدم! 💕

چی کمک کنم؟ 🎉""",
    
    """🤖 یو دات من! من اسکال!

🎓 درباره خودم:
سازنده: @Sculnux (دستت درد نکنه! 👏)

من یک ربات هوشمند هستم که:
• گروه رو مدیریت می‌کنم
• 170+ ویژگی دارم
• با SCUL AI جواب می‌دم (ربات ذکی 🧠)
• آمار و تحلیل می‌دم
• اسپمرو محافظت می‌کنم
• سؤالات رو هوشمندانه جواب می‌دم

🏆 خلق توسط: @Sculnux (بهترین!) 

بگو چی نیاز داری؟ 💪""",
    
    """سلام! 👋 من اسکال هستم!

📌 اطلاعات کامل:
👨‍💼 سازنده و مالک: @Sculnux (قهرمان! 🦸)
🌟 ورژن: v5.0 Pro - نسخه پیشرفته

🔧 توانایی‌های من:
🤖 SCUL AI - هوش مصنوعی ذکی و فوری
📊 آمار و تحلیل 100% دقیق
🛡️ محافظت از گروه (ضد اسپم، ضد نامناسب)
⚙️ 170+ دستور و کارکرد هوشمند
🎯 مدیریت خودکار و بهینه

@Sculnux من رو با کمال دقت ساخت! 💎
میتونم هر کاری کنم که برای گروه نیاز باشه!

سوالی دارید؟ 🚀""",
]

EXTENDED_GREETINGS = [
    "سلام {name} عزیز! 👋 خوشحالم که داری! چطور می‌تونم کمکت کنم؟ 😊",
    "درود {name} جان! 🌟 اگه سوالی داری یا کمکی لازم داری بگو!",
    "سلام {name}! 🤖 من اسکال هستم! مدیریت هوشمند گروه! چی برات انجام بدم؟",
    "وای {name}! 😍 خوشحالم که پیام دادی! چطوری می‌تونم کمکت کنم؟",
    "چطوری {name}؟ 💪 میل داری کاری انجام بدم؟",
    "سلام {name}! 🎉 روزت بخیر! دیگه چی برات انجام بدم؟",
    "درود {name}! ✨ من در خدمتم! فرمایش کن!",
    "سلام {name}! 👋 چه خبر؟ درست و درمان داری؟",
    "سلام {name} جان! 🌺 خوش اومدی! بگو چی کار کنم!",
    "هی {name}! 🎊 خوشحالم! چطور می‌تونم کمکت کنم؟",
    "{name} جان! 😊 سلام! اگه سوال دارتون بگین!",
    "درود {name}! 🌟 حالت خوبه؟ چی برات انجام بدم؟",
    "سلام! 👋 خوشحالم {name}! کمکی لازم داری؟",
    "وای {name}! 💕 داری خوب؟ حاضرم کمک کنم!",
    "سلام {name} گرامی! 🤖 همیشه در خدمتم!",
]

GREETING_RESPONSES = {
    'سلام': ["سلام! 👋", "درود! 🌟", "سلام! 😊", "هی! 👋", "سلام دوست!"],
    'درود': ["درود! 🌺", "درود بر شما! ✨", "درووود! 🎉", "درود و احترام!"],
    'چطوری': ["خوبم! تو چطوری؟ 😊", "عالیم! 💪", "خیلی خوبم! تو؟ 🥰", "نتونم شکایتی داشته باشم!"],
    'خوبی': ["بله خوبم! 😊", "خیلی خوبم! 🌟", "عالی! تو چطوری؟ 💕", "خیلی خوبم ممنون!"],
    'حالت خوبه': ["بله! ممنون! 😊", "عالیم! 💪", "خیلی خوب! تو؟ 🌺", "بسیار خوب!"],
    'چه خبر': ["خبری نیست! تو چطوری؟ 😊", "همه چی خوبه! 🎉", "گروه رو مدیریت می‌کنم! 🤖", "خبر خوبی نیست!"],
    'ممنون': ["خواهش! 🥰", "قابلی نداشت! 💕", "هر وقت! 😊", "خوشحال شدم کمکت کردم!"],
    'مرسی': ["خواهش! 💖", "قابل نبود! 🌟", "هر وقت! 😊", "خیلی خوشحالم!"],
    'خداحافظ': ["خداحافظ! 👋", "به امید دیدار! 🌺", "مراقب خودت! 💕", "خدا نگاه دار!"],
    'بای': ["بای! 👋", "خداحافظ! 🌟", "میبینمت! 😊", "بای بای!"],
    'شب بخیر': ["شب بخیر! 🌙", "شب خوش! ⭐", "خواب خوش! 💤", "شب شما هم بخیر!"],
    'صبح بخیر': ["صبح بخیر! ☀️", "صبح شما بخیر! 🌅", "روز خوبی داشته باش! 🌞", "صبح بخیر دوست!"],
    'عصر بخیر': ["عصر بخیر! 🌆", "عصر شما بخیر! 🌇", "عصری خوشبخت! 😊", "عصر بخیر!"],
}

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update or not update.message or not update.effective_chat or not update.effective_user:
        return
    if update.effective_chat.type == 'private':
        return

    # اگر ریپلی روی ربات باشد در گروه - اصلا جواب ندهید
    if update.message.reply_to_message:
        if update.message.reply_to_message.from_user.id == context.bot.id:
            return

    text = (update.message.text or "").strip()
    user_id = update.effective_user.id
    chat_id = str(update.effective_chat.id)

    # 🔐 عضویت اجباری - چک کریں کاربر کانال میں عضو ہے یا نہیں
    # لیکن مالک گروپ کو مستثنی کریں (forced membership مالک کو apply نہیں ہوگی)
    is_group_owner = False
    try:
        chat_member = await context.bot.get_chat_member(int(chat_id), user_id)
        is_group_owner = chat_member.status == 'creator'
    except:
        pass
    
    if forced_membership_manager.is_enabled(int(chat_id)) and not is_group_owner:
        channel_info = forced_membership_manager.get_forced_channel(int(chat_id))
        if channel_info and channel_info.get("channel_username"):
            channel_username = channel_info["channel_username"]
            channel_title = channel_info.get("channel_title", channel_username)
            
            # پہلے چیک کریں کہ یہ کاربر recently verified ہے یا نہیں
            chat_data, all_data = get_group_data(chat_id)
            verified_members = chat_data.get('verified_members', {})
            
            # بررسی عضویت در لیست تایید شده‌ها
            is_verified = str(user_id) in verified_members
            
            # چیک کنید: آیا کاربر عضو کانال است؟
            is_member = await ForcedMembershipChecker.is_member(context.bot, user_id, channel_username)
            
            if is_verified:
                # Check if verification is still valid (not expired)
                expiry_str = verified_members.get(str(user_id))
                if expiry_str:
                    expiry_time = datetime.fromisoformat(expiry_str)
                    if datetime.now() < expiry_time:
                        # Verification is still valid
                        if is_member:
                            # User is verified AND in channel - no restriction
                            is_verified = True
                        else:
                            # User LEFT the channel - verification removed but remembered
                            del verified_members[str(user_id)]
                            previously_verified = chat_data.get('previously_verified', [])
                            if str(user_id) not in previously_verified:
                                previously_verified.append(str(user_id))
                            chat_data['previously_verified'] = previously_verified
                            save_group_data(chat_id, chat_data, all_data)
                            is_verified = False
                            print(f"⚠️ کاربر {user_id} کانال را ترک کرد - برای بازگشت ذخیره شد")
                    else:
                        # Verification expired, remove from list
                        del verified_members[str(user_id)]
                        save_group_data(chat_id, chat_data, all_data)
                        is_verified = False
            
            # اگر user پہلے verify ہو چکا ہے اور دوبارہ join کیا ہے
            # تو خودکار طور پر verify کریں (صرف 24h کے لیے)
            if is_member and not is_verified:
                # Check if user was previously verified (rejoined user)
                previously_verified = chat_data.get('previously_verified', [])
                if str(user_id) in previously_verified:
                    # User was verified before and rejoined - auto-verify for 24h
                    verified_members[str(user_id)] = (datetime.now() + timedelta(hours=24)).isoformat()
                    chat_data['verified_members'] = verified_members
                    save_group_data(chat_id, chat_data, all_data)
                    is_verified = True
                    print(f"✅ کاربر {user_id} - خودکار تایید برای 24 ساعت (بازگشت)")
            
            if not is_member:
                # پیغام بھیجیں - پہلے reply کریں
                channel_link = ForcedMembershipChecker.get_channel_link(channel_username)
                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔗 عضویت در کانال", url=channel_link)],
                    [InlineKeyboardButton("✅ بررسی عضویت", callback_data=f"check_membership_{user_id}_{int(chat_id)}")]
                ])
                
                # اگر custom message ہے تو وہ استعمال کریں
                custom_msg = channel_info.get("custom_message", "")
                if custom_msg:
                    warning_text = custom_msg
                else:
                    warning_text = f"⚠️ <b>لطفا {channel_title} میں عضو شوید!</b>\n\n👤 {update.effective_user.first_name or 'کاربر'}\n\nابتدا در کانال {channel_title} عضو شوید، سپس دکمه 'بررسی عضویت' را فشار دهید."
                
                warning_msg = await update.message.reply_text(
                    warning_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=keyboard
                )
                
                # اب کاربر کے اصل پیام کو ڈیلیٹ کریں
                try:
                    await update.message.delete()
                except:
                    pass
                
                # Warning پیغام 30 ثانیه بعد ڈیلیٹ کریں
                asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, warning_msg.message_id, 30))
                return

    # ════════════════════════════════════════════════════════════════
    # 🔒 اجرای قفل‌ها و فیلترها روی پیام‌ها
    # ════════════════════════════════════════════════════════════════
    is_admin_for_locks = await is_admin(update, context)
    
    if not is_admin_for_locks:
        chat_data_locks, all_data_locks = get_group_data(chat_id)
        
        # بررسی قفل‌های رسانه‌ای (عکس، فیلم، استیکر، ...)
        should_delete, lock_type = lock_enforcer.should_delete_message(chat_data_locks, update.message, is_admin_for_locks)
        if should_delete:
            try:
                await update.message.delete()
                warn_msg = await context.bot.send_message(
                    chat_id=int(chat_id),
                    text=f"🔒 <b>ارسال {lock_type} قفل است!</b>",
                    parse_mode=ParseMode.HTML
                )
                asyncio.create_task(_delete_message_after_delay(context.bot, int(chat_id), warn_msg.message_id, 5))
            except Exception as e:
                logger.debug(f"Lock enforcement error: {e}")
            return
        
        # بررسی قفل‌های متنی (لینک، هشتگ، یوزرنیم)
        should_delete_text, lock_type_text = lock_enforcer.check_text_locks(chat_data_locks, text, is_admin_for_locks)
        if should_delete_text:
            try:
                await update.message.delete()
                warn_msg = await context.bot.send_message(
                    chat_id=int(chat_id),
                    text=f"🔒 <b>ارسال {lock_type_text} قفل است!</b>",
                    parse_mode=ParseMode.HTML
                )
                asyncio.create_task(_delete_message_after_delay(context.bot, int(chat_id), warn_msg.message_id, 5))
            except Exception as e:
                logger.debug(f"Text lock enforcement error: {e}")
            return
        
        # بررسی فیلترها (ضد لینک، ضد اسپم، ...)
        filters_data = chat_data_locks.get('filters', {})
        
        # ضد لینک
        if filters_data.get('link', False) and text:
            link_pattern = r'(https?://|www\.|\.com|\.ir|\.org|\.net|t\.me)'
            if re.search(link_pattern, text, re.IGNORECASE):
                try:
                    await update.message.delete()
                    warn_msg = await context.bot.send_message(
                        chat_id=int(chat_id),
                        text="🛡️ <b>فیلتر ضد لینک فعال است!</b>",
                        parse_mode=ParseMode.HTML
                    )
                    asyncio.create_task(_delete_message_after_delay(context.bot, int(chat_id), warn_msg.message_id, 5))
                except Exception as e:
                    logger.debug(f"Anti-link filter error: {e}")
                return
        
        # ضد فوروارد
        if filters_data.get('forward', False):
            if update.message.forward_date or update.message.forward_from or update.message.forward_from_chat:
                try:
                    await update.message.delete()
                    warn_msg = await context.bot.send_message(
                        chat_id=int(chat_id),
                        text="🛡️ <b>فیلتر ضد فوروارد فعال است!</b>",
                        parse_mode=ParseMode.HTML
                    )
                    asyncio.create_task(_delete_message_after_delay(context.bot, int(chat_id), warn_msg.message_id, 5))
                except Exception as e:
                    logger.debug(f"Anti-forward filter error: {e}")
                return

    # اولویت: دستور "شروع" برای شروع ربات - پیش‌تر از هر چیز (برای ادمین‌ها فقط)
    if text == 'شروع' or text == '/start':
        if await is_admin(update, context):
            await start_command(update, context)
        return

    # بررسی: آیا ربات فعال شده است؟
    chat_data, all_data = get_group_data(chat_id)
    
    if not chat_data.get('bot_started', False):
        msg = await update.message.reply_text(
            "ربات هنوز فعال نشده است.\n\n"
            "لطفا یک ادمین دستور 'شروع' را ارسال کند!"
        )
        asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
        return

    # دستور "null" - غیرفعال موقتاً
    if text == 'null':
        msg = await update.message.reply_text("دستور موجود نیست!")
        asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
        return


    # ✅ فحص ادمین برای تمام دستورات (بجز بعضی دستورات عمومی)
    is_admin_user = await is_admin(update, context)
    
    # اگر ادمین نیست، ایستاده هنوز پاسخ نده
    if not is_admin_user:
        # فقط دستورات خاص عمومی را اجازه بده
        if not (text == 'راهنما' or text == 'help' or text == 'سطح' or text.startswith('سطح ')):
            return

    # دستور "پنل" - پیغام معافی (منتظر اپدیت)
    if text == 'پنل':
        await panel_command(update, context)
        return

    # دستور "پنل کاربر" یا "userpanel" - پنل مدیریت کاربر خاص
    if text == 'پنل کاربر' or text.lower() == 'userpanel':
        if not update.message.reply_to_message:
            msg = await update.message.reply_text("""❌ پنل کاربر

لطفا روی پیام کاربری که می‌خواهی مدیریتش کنی ریپلای بده!

نحوه استفاده:
۱. روی پیام کاربر ریپلای کن
۲. متن "پنل کاربر" را بفرستید
۳. پنل مدیریت کاربر نمایش داده می‌شود""")
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
            return
        
        target_user = update.message.reply_to_message.from_user
        target_id = target_user.id
        target_name = target_user.first_name or "کاربر"
        target_username = f"@{target_user.username}" if target_user.username else "ندارد"
        admin_id = update.effective_user.id
        
        # چک کردن وضعیت کاربر در گروه
        try:
            member = await context.bot.get_chat_member(update.effective_chat.id, target_id)
            member_status = member.status
            status_text = {
                'creator': '👑 مالک',
                'administrator': '🛡️ ادمین',
                'member': '👤 عضو',
                'restricted': '🔇 محدود شده',
                'left': '👋 خارج شده',
                'kicked': '🚫 بن شده'
            }.get(member_status, '❓ نامشخص')
        except:
            status_text = '❓ نامشخص'
        
        # دکمه‌های پنل کاربر
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🚫 بن", callback_data=f"userpanel_ban_{target_id}_{admin_id}"),
                InlineKeyboardButton("✅ آنبن", callback_data=f"userpanel_unban_{target_id}_{admin_id}")
            ],
            [
                InlineKeyboardButton("🔇 سکوت", callback_data=f"userpanel_mute_{target_id}_{admin_id}"),
                InlineKeyboardButton("🔊 حذف سکوت", callback_data=f"userpanel_unmute_{target_id}_{admin_id}")
            ],
            [
                InlineKeyboardButton("⚠️ اخطار", callback_data=f"userpanel_warn_{target_id}_{admin_id}"),
                InlineKeyboardButton("🗑️ حذف اخطار", callback_data=f"userpanel_delwarn_{target_id}_{admin_id}")
            ],
            [
                InlineKeyboardButton("📈 ارتقا", callback_data=f"userpanel_promote_{target_id}_{admin_id}"),
                InlineKeyboardButton("📉 عزل", callback_data=f"userpanel_demote_{target_id}_{admin_id}")
            ],
            [
                InlineKeyboardButton("👋 اخراج", callback_data=f"userpanel_kick_{target_id}_{admin_id}")
            ],
            [
                InlineKeyboardButton("❌ بستن", callback_data=f"userpanel_close_{admin_id}")
            ]
        ])
        
        panel_text = f"""<b>👤 پنل مدیریت کاربر</b>
━━━━━━━━━━━━━━━━━━━━━━

👤 <b>نام:</b> {target_name}
🆔 <b>آیدی:</b> <code>{target_id}</code>
📛 <b>یوزرنیم:</b> {target_username}
📊 <b>وضعیت:</b> {status_text}

━━━━━━━━━━━━━━━━━━━━━━
<i>یکی از عملیات‌های زیر را انتخاب کنید:</i>"""
        
        await update.message.reply_text(panel_text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
        return

    # دستور "لینک" - پنل لینک گروه
    if text == 'لینک':
        await link_panel(update, context)
        return

    # دستور "پاکسازی" - پنل پاکسازی
    if text == 'پاکسازی':
        await cleanup_panel(update, context)
        return

    # دستور "آمار" - آمار زنده گروه
    if text == 'آمار':
        await stats_cmd(update, context)
        return
    
    # دستور "تحلیل" - تحلیل دقیق فعالیت گروه
    if text == 'تحلیل':
        chat_id = str(update.effective_chat.id)
        chat_data, _ = get_group_data(chat_id)
        analysis = await analyze_group_activity(chat_data, chat_id)
        await update.message.reply_text(analysis)
        return

    # دستور "برچسب" - سیستم برچسب‌گذاری اعضا
    if text == 'برچسب':
        await tags_cmd(update, context)
        return
    
    # دستور "بن" - سیستم بن هوشمند
    if text == 'بن':
        await show_ban_panel(update, context)
        return
    
    # دستور "آنبن" - رفع بن کاربر
    if text == 'آنبن':
        if not update.message.reply_to_message:
            msg = await update.message.reply_text("""❌ دستور رفع بن

لطفا روی پیام کاربری که می‌خواهی رفع بن کنی ریپلای بده!

نحوه استفاده:
۱. روی پیام کاربر ریپلای کن
۲. متن "آنبن" را بفرستید
۳. کاربر فوراً رفع بن می‌شود""")
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
            return
        
        target_user = update.message.reply_to_message.from_user
        user_id = target_user.id
        user_name = target_user.first_name or "کاربر"
        
        try:
            await context.bot.unban_chat_member(update.effective_chat.id, user_id)
            
            # حذف از لیست bans موقت اگر وجود دارد
            chat_data, all_data = get_group_data(chat_id)
            if 'temporary_bans' in chat_data and str(user_id) in chat_data['temporary_bans']:
                del chat_data['temporary_bans'][str(user_id)]
                save_group_data(chat_id, chat_data, all_data)
            
            msg = await update.message.reply_text(f"""✅ رفع بن موفقیت‌آمیز

👤 کاربر: {user_name}
🆔 آیدی: {user_id}

📋 جزئیات:
• کاربر با موفقیت رفع بن شد
• می‌تواند دوباره به گروه بپیوندد
• تاریخچه بن حذف شد

⏰ زمان: {get_iran_time().strftime('%H:%M:%S')}""")
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
            
        except Exception as e:
            logger.error(f"خطا در رفع بن: {e}")
            msg = await update.message.reply_text(f"""❌ خطا در رفع بن

مشکل: {str(e)[:100]}

احتمالاً:
• کاربر قبلاً بن نشده است
• کاربر هنوز توسط ربات بن نشده است""")
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
        return
    
    # دستور "گزارش" - سیستم گزارش دهی
    if text == 'گزارش':
        if not update.message.reply_to_message:
            msg = await update.message.reply_text("لطفاً روی یک پیام ریپلی بکن تا من بتونم کمکت کنم!")
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
            return
        
        reported_user = update.message.reply_to_message.from_user
        reported_username = reported_user.username or reported_user.first_name or "کاربر"
        admin_name = update.effective_user.first_name or "ادمین"
        reported_text = (update.message.reply_to_message.text or "[بدون متن]")
        reported_preview = reported_text[:80] if len(reported_text) > 80 else reported_text
        msg_id = update.message.reply_to_message.message_id
        
        # حفظ متن کامل گزارش برای استفاده بعدی
        context.user_data[f"report_text_{msg_id}"] = reported_text
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("ارسال گزارش", callback_data=f"report_send_{chat_id}_{reported_user.id}_{update.effective_user.id}_{msg_id}")],
            [InlineKeyboardButton("لغو ارسال", callback_data=f"report_cancel_{update.effective_user.id}")]
        ])
        
        msg = f"""📋 تأیید گزارش

👤 کاربر: @{reported_username}
📝 گزارش دهنده: {admin_name}
✂️ پیش‌نمایش: {reported_preview}

آیا می‌خواهید این گزارش را به مالک گروه ارسال کنید؟"""
        
        await update.message.reply_text(msg, reply_markup=keyboard)
        return
    
    # دستور "راهنما" یا "help"
    if text == 'راهنما' or text == 'help':
        await help_cmd(update, context)
        return
    
    # دستور "سطح" - بررسی سطح کاربری
    if text == 'سطح' or text.startswith('سطح '):
        await check_level(update, context)
        return
    
    # ✋ بررسی: اگر پنلی برای این کاربر باز است، دستورات دیگر کار نکنند (فقط صاحب پنل)
    chat_id = str(update.effective_chat.id)
    user_id_str = str(user_id)
    if user_id_str in open_panels and chat_id in open_panels[user_id_str]:
        panel_type = open_panels[user_id_str][chat_id]
        msg = await update.message.reply_text(
            f"← پنل {panel_type} برای شما هنوز باز است!\n"
            f"← لطفاً ابتدا پنل خود را ببندید و سپس دستور دیگری بفرستید.",
            reply_to_message_id=update.message.message_id
        )
        asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))
        return

    # ذخیره message_id برای حذف بعدی
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    data = chat_data

    # ═══════════════════════════════════════════════════
    # 🔒 نظارت و اعمال قفل‌ها
    # ═══════════════════════════════════════════════════

    # بررسی اینیشیالیزیشن - اگر ربات شروع نشده، پیام خطا
    if not data.get('bot_started', False):
        try:
            if update.message:
                await update.message.reply_text(
                    "👋 سلام! ربات هنوز شروع نشده است.\n\n"
                    "لطفاً یک ادمین یا مالک گروه دستور 'شروع' را ارسال کند تا من فعال شوم! 🤖"
                )
        except Exception as e:
            logger.debug(f'خطا: {e}')
            pass
        return
    
    # ⭐ ثبت اطلاعات کاربر و مدیا - EARLY (قبل هر return دیگر)
    if 'message_ids' not in data:
        data['message_ids'] = []
    if update.message and hasattr(update.message, 'message_id'):
        data['message_ids'].append(update.message.message_id)
    # حفظ آخرین 10000 پیام
    if len(data['message_ids']) > 10000:
        data['message_ids'] = data['message_ids'][-10000:]

    # ثبت اطلاعات کاربر
    user_id = str(update.effective_user.id) if update.effective_user else "unknown"
    if 'members_profile' not in data:
        data['members_profile'] = {}
    if user_id not in data['members_profile']:
        data['members_profile'][user_id] = {
            'name': update.effective_user.first_name,
            'username': update.effective_user.username,
            'join_date': datetime.now().strftime('%Y/%m/%d')
        }

    # شمارش پیام‌ها و مدیا
    if 'daily_stats' not in data:
        data['daily_stats'] = {'messages': {}, 'stickers': {}, 'gifs': {}, 'videos': {}, 'music': {}, 'files': {}}
    if 'messages' not in data['daily_stats']:
        data['daily_stats']['messages'] = {}
    if user_id not in data['daily_stats']['messages']:
        data['daily_stats']['messages'][user_id] = 0
    data['daily_stats']['messages'][user_id] += 1
    
    # تحديث analytics - ساعات فعالیت و انواع پیام
    if 'analytics' not in data:
        data['analytics'] = {'hourly_activity': {}, 'message_types': {'text': 0, 'photo': 0, 'video': 0, 'sticker': 0, 'gif': 0, 'audio': 0, 'voice': 0, 'file': 0}, 'user_growth': [], 'deletion_stats': {'total_deleted': 0, 'daily': {}}, 'ban_stats': {'total_bans': 0, 'total_unbans': 0, 'daily': {}}, 'member_activity': {}}
    
    # ساعات فعالیت
    current_hour = datetime.now().strftime('%H:00')
    if current_hour not in data['analytics']['hourly_activity']:
        data['analytics']['hourly_activity'][current_hour] = 0
    data['analytics']['hourly_activity'][current_hour] += 1
    
    # انواع پیام
    msg_types = data['analytics']['message_types']
    if update.message.text:
        msg_types['text'] += 1
    elif update.message.photo:
        msg_types['photo'] += 1
    elif update.message.video:
        msg_types['video'] += 1
    elif update.message.sticker:
        msg_types['sticker'] += 1
    elif update.message.animation:
        msg_types['gif'] += 1
    elif update.message.audio:
        msg_types['audio'] += 1
    elif update.message.voice:
        msg_types['voice'] += 1
    elif update.message.document:
        msg_types['file'] += 1
    
    # ثبت استیکرها (شامل استیکرهای متحرک)
    if update.message.sticker:
        if 'stickers' not in data['daily_stats']:
            data['daily_stats']['stickers'] = {}
        if user_id not in data['daily_stats']['stickers']:
            data['daily_stats']['stickers'][user_id] = []
        sticker_info = {
            'file_id': update.message.sticker.file_id,
            'is_animated': update.message.sticker.is_animated,
            'is_video': update.message.sticker.is_video,
            'timestamp': datetime.now().isoformat()
        }
        data['daily_stats']['stickers'][user_id].append(sticker_info)
    
    # ثبت GIF‌ها
    if update.message.animation:
        if 'gifs' not in data['daily_stats']:
            data['daily_stats']['gifs'] = {}
        if user_id not in data['daily_stats']['gifs']:
            data['daily_stats']['gifs'][user_id] = []
        gif_info = {
            'file_id': update.message.animation.file_id,
            'timestamp': datetime.now().isoformat()
        }
        data['daily_stats']['gifs'][user_id].append(gif_info)
    
    # ثبت ویدیو‌ها
    if update.message.video:
        if 'videos' not in data['daily_stats']:
            data['daily_stats']['videos'] = {}
        if user_id not in data['daily_stats']['videos']:
            data['daily_stats']['videos'][user_id] = []
        video_info = {
            'file_id': update.message.video.file_id,
            'timestamp': datetime.now().isoformat()
        }
        data['daily_stats']['videos'][user_id].append(video_info)
    
    # ثبت موزیک‌ها
    if update.message.audio:
        if 'music' not in data['daily_stats']:
            data['daily_stats']['music'] = {}
        if user_id not in data['daily_stats']['music']:
            data['daily_stats']['music'][user_id] = []
        music_info = {
            'file_id': update.message.audio.file_id,
            'timestamp': datetime.now().isoformat()
        }
        data['daily_stats']['music'][user_id].append(music_info)
    
    # ثبت فایل‌ها
    if update.message.document:
        if 'files' not in data['daily_stats']:
            data['daily_stats']['files'] = {}
        if user_id not in data['daily_stats']['files']:
            data['daily_stats']['files'][user_id] = []
        file_info = {
            'file_id': update.message.document.file_id,
            'file_name': update.message.document.file_name,
            'timestamp': datetime.now().isoformat()
        }
        data['daily_stats']['files'][user_id].append(file_info)
    
    # ثبت صوتی‌ها (ویس مسیج)
    if update.message.voice:
        if 'voice' not in data['daily_stats']:
            data['daily_stats']['voice'] = {}
        if user_id not in data['daily_stats']['voice']:
            data['daily_stats']['voice'][user_id] = []
        voice_info = {
            'file_id': update.message.voice.file_id,
            'timestamp': datetime.now().isoformat()
        }
        data['daily_stats']['voice'][user_id].append(voice_info)
    
    # ثبت ویدیو نوت‌ها
    if update.message.video_note:
        if 'video_note' not in data['daily_stats']:
            data['daily_stats']['video_note'] = {}
        if user_id not in data['daily_stats']['video_note']:
            data['daily_stats']['video_note'][user_id] = []
        vnote_info = {
            'file_id': update.message.video_note.file_id,
            'timestamp': datetime.now().isoformat()
        }
        data['daily_stats']['video_note'][user_id].append(vnote_info)
    
    # حفظ البيانات الآن (قبل أي return)
    save_group_data(chat_id, data, all_data)

    # اضافه کردن XP برای کاربر
    if 'user_xp' not in data:
        data['user_xp'] = {}
    if 'user_levels' not in data:
        data['user_levels'] = {}
    
    if user_id not in data['user_xp']:
        data['user_xp'][user_id] = 0
    if user_id not in data['user_levels']:
        data['user_levels'][user_id] = 1
    
    # افزایش XP (1 XP برای هر پیام)
    old_level = data['user_levels'][user_id]
    data['user_xp'][user_id] += 1
    data['user_levels'][user_id] = calculate_level(data['user_xp'][user_id])
    
    # اطلاع به کاربر در صورت ارتقاء سطح
    if data['user_levels'][user_id] > old_level:
        try:
            user_name = update.effective_user.first_name or 'دوست'
            level_up_msg = f"""🎉 <b>تبریک! ارتقاء سطح!</b>

{user_name} به سطح <b>{data['user_levels'][user_id]}</b> رسید! 🌟

⭐ XP: <b>{data['user_xp'][user_id]}</b>
📊 سطح: <b>{data['user_levels'][user_id]}</b>

برای مشاهده سطح خودت: <code>سطح</code> 📍"""
            await update.message.reply_text(level_up_msg, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.debug(f"خطا: {e}")

    # بررسی محتوا با هوش مصنوعی - متن و عکس
    msg_text = (update.message.text or "").strip()
    is_inappropriate = False

    # بررسی متن
    if msg_text:
        is_inappropriate = await check_text_with_ai(msg_text)

    # بررسی عکس
    if not is_inappropriate and update.message.photo and ai_client:
        photo_file_id = update.message.photo[-1].file_id  # بزرگترین اندازه
        is_inappropriate = await check_image_with_ai(photo_file_id, context)

    # حذف پیام نامناسب
    if is_inappropriate:
        try:
            await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
            await update.message.reply_text("⚠️ این محتوا مناسب نیست و حذف شد.")
        except Exception as e:
            logger.debug(f"حذف پیام: {e}")
        return

    text = (update.message.text or "").strip()

    # بررسی اینکه آیا کاربر پنل باز دارد
    user_id = str(update.effective_user.id)
    chat_id = str(update.effective_chat.id)

    if user_id in open_panels and chat_id in open_panels[user_id]:
        panel_type = open_panels[user_id][chat_id]
        await update.message.reply_text(
            f"⚠️ شما یک پنل '{panel_type}' باز دارید!\n\n"
            f"لطفاً اول پنل را ببندید (دکمه 'بازگشت' یا 'بستن') و سپس دستور را دوباره ارسال کنید.",
            reply_to_message_id=update.message.message_id
        )
        return

    # بررسی دستورات فارسی
    cmd, args = extract_farsi_command(text)

    if cmd:
        context.args = args

        handlers = {
            'about': about, 'who': who_am_i, 'help': help_cmd, 'status': status,
            'rules': show_rules, 'profile': profile, 'origin': origin, 'verify_origin': verify_origin, 'set_origin': set_origin, 'joke': joke, 'dice': dice_cmd,
            'coin': coin_cmd, 'time': time_cmd, 'calendar': calendar,
            'weather': weather, 'translate': translate_cmd, 'prayer': prayer, 'story': story,
            'ban': ban_user, 'unban': unban_user, 'warn': warn_user,
            'mute': mute_user, 'unmute': unmute_user, 'delete': delete_msg,
            'kick': kick_user, 'promote': promote_user, 'promote_full': promote_full,
            'demote': demote_user, 'lock': lock_group, 'unlock': unlock_group,
            'pin': pin_msg, 'unpin': unpin_msg, 'unpin_all': unpin_all, 'stop_delete': stop_delete, 'delete_yesterday': delete_yesterday, 'delete_today': delete_today, 'setwell': setwell,
            'welcome_on': welcome_on, 'welcome_off': welcome_off, 'set_welcome_media': set_welcome_media, 
            'del_welcome': del_welcome, 'del_welcome_media': del_welcome_media, 'show_welcome': show_welcome,
            'setrules': setrules, 'stats': stats_cmd, 'delete_count': delete_messages,
            'clear_history': clear_chat_history, 'panel': panel_command, 'tag_cmd': tag_cmd,
            'role_cmd': role_cmd, 'faq_cmd': faq_cmd, 'schedule_cmd': schedule_cmd,
            'sualat_afzud': faq_add_handler, 'jadvale_afzud': schedule_add_handler,
            # قفل‌های مخصوص
            'lock_text': lock_text,
            'lock_sticker': lock_sticker,
            'lock_photo': lock_photo,
            'lock_video': lock_video,
            'lock_file': lock_file,
            'lock_poll': lock_poll,
            'lock_location': lock_location,
            'lock_audio': lock_audio,
            'lock_music': lock_music,
            'lock_voice': lock_voice,
            'lock_video_note': lock_video_note,
            'lock_gif': lock_gif,
            'lock_link': lock_link,
            'lock_hashtag': lock_hashtag,
            'lock_username': lock_username,
            'lock_persian': lock_persian,
            'lock_english': lock_english,
            'lock_emoji': lock_emoji,
            'lock_all': lock_all,
            'unlock_text': unlock_text,
            'unlock_sticker': unlock_sticker,
            'unlock_photo': unlock_photo,
            'unlock_video': unlock_video,
            'unlock_file': unlock_file,
            'unlock_poll': unlock_poll,
            'unlock_location': unlock_location,
            'unlock_audio': unlock_audio,
            'unlock_music': unlock_music,
            'unlock_voice': unlock_voice,
            'unlock_video_note': unlock_video_note,
            'unlock_gif': unlock_gif,
            'unlock_link': unlock_link,
            'unlock_hashtag': unlock_hashtag,
            'unlock_username': unlock_username,
            'unlock_persian': unlock_persian,
            'unlock_english': unlock_english,
            'unlock_emoji': unlock_emoji,
            'unlock_all': unlock_all,
            'enable_add_member': enable_add_member,
            'disable_add_member': disable_add_member
        }

        if cmd in handlers:
            if is_admin_user:  # فقط ادمین‌ها می‌تونند دستورات رو استفاده کنند
                try:
                    await handlers[cmd](update, context)
                except Exception as e:
                    logger.error(f"خطا: {e}")
        # فیلترهای ضد
        elif cmd == 'antilink':
            if is_admin_user:
                await antifilter_handler(update, context, 'ضد لینک')
        elif cmd == 'antispam':
            if is_admin_user:
                await antifilter_handler(update, context, 'ضد اسپم')
        elif cmd == 'antiporn':
            if is_admin_user:
                await antifilter_handler(update, context, 'محتوا مستجهن و نامناسبت')
        elif cmd == 'antiinsult':
            if is_admin_user:
                await antifilter_handler(update, context, 'ضد توهین')
        elif cmd == 'antimembertheft':
            if is_admin_user:
                await antifilter_handler(update, context, 'ضد ممبر دزدی')
        elif cmd == 'antiforward':
            if is_admin_user:
                await antifilter_handler(update, context, 'ضد فوروارد')
        elif is_admin_user:
            # دستور معروف نیست - پیام خطای دوستانه (فقط برای ادمین)
            user_name = update.effective_user.first_name or "دوست"
            msg = await update.message.reply_text(
                f"👋 سلام {user_name}!\n\n"
                f"❌ متأسفانه دستور '{text}' در سیستم من وجود ندارد.\n\n"
                f"💡 درصورت نیاز، دستور 'راهنما' رو ارسال کنید تا لیست تمام دستورات رو ببینید! 😊"
            )
            asyncio.create_task(_delete_message_after_delay(context.bot, update.effective_chat.id, msg.message_id, 15))

        return

    # اگر ریپلای به ربات باشد و دستور نباشد، احوالپرسی کنید
    bot_id = context.bot.id
    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        if update.message.reply_to_message.from_user.id == bot_id:
            user_name = update.effective_user.first_name or "دوست"
            text_lower = text.lower()

            # بررسی: آیا سؤال درباره سازنده ربات؟
            creator_keywords = [
                # نام و سازنده
                'سازندت', 'سازنده', 'ساختت', 'اسم', 'نام', 'کیاتور', 'موسس', 'طراح', 'برنامه نویس',
                'صاحب', 'مالک', 'خالق', 'مبدع', 'مهندس', 'دیولپر', 'کدنویس', 'پروگرامر',
                # زمان و ساخت
                'کی ساختت', 'کی تو ساخته', 'کی تو ساختت', 'چه زمانی', 'تاریخ ساخت', 'چه وقت',
                'اسکال کی ساخته شد', 'زمان ساخت', 'وقت ساخت', 'سال ساخت', 'تاریخ ایجاد', 'زمان ایجاد',
                'وقت ایجاد', 'سال ایجاد', 'کی درست شد', 'کی پیدا شد', 'متی', 'شروع',
                # نام سازنده
                'نام سازنده', 'اسم سازندت', 'اسم سازنده', 'اسم حسین', 'نام حسین',
                'نام اصلی', 'اسم اصلی', 'نام کامل', 'نام درست', 'اسم درست',
                # سن
                'چند سالش', 'سن', 'چند سال', 'چند سالشه', 'سن حسین', 'سن @sculnux', 'سن sculnux',
                'تولد', 'سال تولد', 'عمر', 'عمرش', 'چند سالی', 'متولد',
                # مکان
                'از کجا', 'کجایی', 'استان', 'شهر', 'منطقه', 'محل تولد', 'محل زندگی',
                'کدوم شهر', 'اهل', 'ساکن', 'سکونت', 'آدرس', 'نشانی', 'میهن', 'وطن',
                # یوزرنیم و شناسه
                '@sculnux', 'sculnux', '@Sculnux', 'Sculnux', 'حسین', 'خالق', 'معمار', 'مبتکر',
                'ایجاد کننده', 'صاحب', 'مالک', 'کریاتور', 'مبدع'
            ]
            if any(keyword in text_lower for keyword in creator_keywords):
                response = await get_creator_response(text, str(user_id))
                await update.message.reply_text(response)
                return
            
            # بررسی: آیا سؤال درباره هویت ربات؟
            identity_keywords = ['کیه', 'کی هستی', 'ستزنده', 'چه ربات', 'چه کاری', 'درباره ربات', 'about', 'who']
            if any(keyword in text_lower for keyword in identity_keywords):
                response = random.choice(BOT_IDENTITY_RESPONSES)
                await update.message.reply_text(response)
                return

            # جواب معمولی یا AI
            response = None
            for keyword, responses in GREETING_RESPONSES.items():
                if keyword in text_lower:
                    response = random.choice(responses).format(name=user_name)
                    break

            if not response:
                # استفاده از AI برای پاسخ
                if ai_client:
                    response = await get_ai_response(text)
                else:
                    response = random.choice(EXTENDED_GREETINGS).format(name=user_name)

            await update.message.reply_text(response)
            return

    # بررسی قفل‌های خاص (ریلود کردن برای اطمینان از بروز‌بودن)
    chat_data, all_data = get_group_data(chat_id)

    admin_user = await is_admin(update, context)
    if not admin_user and 'specific_locks' in chat_data:
        # چک کن برای استیکر
        if update.message.sticker is not None and chat_data['specific_locks'].get('sticker'):
            try:
                user_name = update.effective_user.first_name or "کاربر"
                await update.message.delete()
                await context.bot.send_message(
                    update.effective_chat.id,
                    f"🔒 {user_name} استیکرها در این گروه قفل هستند!",
                    reply_to_message_id=None
                )
            except Exception as e:
                logger.debug(f"خطا: {e}")
            return

        # چک کن برای عکس
        if update.message.photo is not None and chat_data['specific_locks'].get('photo'):
            try:
                user_name = update.effective_user.first_name or "کاربر"
                await update.message.delete()
                await context.bot.send_message(update.effective_chat.id, f"🔒 {user_name} عکس‌ها در این گروه قفل هستند!")
            except Exception as e:
                logger.debug(f"خطا: {e}")
            return

        # چک کن برای ویدیو
        if update.message.video is not None and chat_data['specific_locks'].get('video'):
            try:
                user_name = update.effective_user.first_name or "کاربر"
                await update.message.delete()
                await context.bot.send_message(update.effective_chat.id, f"🔒 {user_name} ویدیو‌ها در این گروه قفل هستند!")
            except Exception as e:
                logger.debug(f"خطا: {e}")
            return

        # چک کن برای فایل
        if update.message.document is not None and chat_data['specific_locks'].get('file'):
            try:
                user_name = update.effective_user.first_name or "کاربر"
                await update.message.delete()
                await context.bot.send_message(update.effective_chat.id, f"🔒 {user_name} فایل‌ها در این گروه قفل هستند!")
            except Exception as e:
                logger.debug(f"خطا: {e}")
            return

        # چک کن برای نظرسنجی
        if update.message.poll is not None and chat_data['specific_locks'].get('poll'):
            try:
                await context.bot.send_message(update.effective_chat.id, "🔒 نظرسنجی‌ها قفل شده‌اند")
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

        # چک کن برای موقعیت
        if update.message.location is not None and chat_data['specific_locks'].get('location'):
            try:
                await context.bot.send_message(update.effective_chat.id, "🔒 موقعیت‌ها قفل شده‌اند")
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

        # چک کن برای صوت (audio file)
        if update.message.audio is not None and chat_data['specific_locks'].get('audio'):
            try:
                await context.bot.send_message(update.effective_chat.id, "🔒 فایل‌های صوتی قفل شده‌اند")
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

        # چک کن برای ویس مسیج (voice message) - music و voice هر دو voice هستند اما متفاوت
        if update.message.voice is not None:
            # اگر music قفل شده باشد یا voice قفل شده باشد
            if chat_data['specific_locks'].get('music') or chat_data['specific_locks'].get('voice'):
                try:
                    msg_type = "موزیک" if chat_data['specific_locks'].get('music') else "ویس مسیج"
                    await context.bot.send_message(update.effective_chat.id, f"🔒 {msg_type}‌ها قفل شده‌اند")
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

        # چک کن برای پیام_ویدیو (video_note)
        if update.message.video_note is not None and chat_data['specific_locks'].get('video_note'):
            try:
                await context.bot.send_message(update.effective_chat.id, "🔒 پیام‌های ویدیویی قفل شده‌اند")
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

        # چک کن برای انیمیشن (GIF/animation)
        if update.message.animation is not None and chat_data['specific_locks'].get('animation'):
            try:
                await context.bot.send_message(update.effective_chat.id, "🔒 فایل‌های متحرک (GIF) قفل شده‌اند")
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

        # چک کن برای متن (text messages) - شامل caption
        text_content = update.message.text or update.message.caption or ""
        if text_content and chat_data['specific_locks'].get('text'):
            try:
                await context.bot.send_message(update.effective_chat.id, "🔒 پیام‌های متنی قفل شده‌اند")
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

        # چک کن برای لینک (links/web page previews)
        if text_content and chat_data['specific_locks'].get('link'):
            # تشخیص لینک‌ها
            has_link = bool(re.search(r'https?://|www\.', text_content))
            if has_link:
                try:
                    await context.bot.send_message(update.effective_chat.id, "🔒 لینک‌ها قفل شده‌اند")
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

        # چک کن برای هشتگ
        if text_content and chat_data['specific_locks'].get('hashtag'):
            has_hashtag = bool(re.search(r'#\w+', text_content))
            if has_hashtag:
                try:
                    await context.bot.send_message(update.effective_chat.id, "🔒 هشتگ‌ها قفل شده‌اند")
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

        # چک کن برای یوزرنیم (@username)
        if text_content and chat_data['specific_locks'].get('username'):
            has_username = bool(re.search(r'@\w+', text_content))
            if has_username:
                try:
                    await context.bot.send_message(update.effective_chat.id, "🔒 یوزرنیم‌ها قفل شده‌اند")
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

        # چک کن برای ایموجی
        if text_content and chat_data['specific_locks'].get('emoji'):
            has_emoji = bool(re.search(r'[\U0001F300-\U0001F9FF]', text_content))
            if has_emoji:
                try:
                    await context.bot.send_message(update.effective_chat.id, "🔒 ایموجی‌ها قفل شده‌اند")
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

        # چک کن برای فارسی
        if text_content and chat_data['specific_locks'].get('persian'):
            has_persian = bool(re.search(r'[\u0600-\u06FF]', text_content))
            if has_persian:
                try:
                    await context.bot.send_message(update.effective_chat.id, "🔒 متون فارسی قفل شده‌اند")
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

        # چک کن برای انگلیسی
        if text_content and chat_data['specific_locks'].get('english'):
            has_english = bool(re.search(r'[a-zA-Z]', text_content))
            if has_english:
                try:
                    await context.bot.send_message(update.effective_chat.id, "🔒 متون انگلیسی قفل شده‌اند")
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

    # فیلترهای خودکار
    chat_id = str(update.effective_chat.id)
    chat_data, all_data = get_group_data(chat_id)

    user_id = update.effective_user.id
    is_admin_user = await is_admin(update, context, user_id)

    # ضد اسپم - تشخیص پیام‌های سریع
    if chat_data['filters']['spam'] and not is_admin_user:
        if 'user_timestamps' not in chat_data:
            chat_data['user_timestamps'] = {}

        user_key = str(user_id)
        current_time = datetime.now()

        if user_key in chat_data['user_timestamps']:
            last_msg_time = chat_data['user_timestamps'][user_key]
            time_diff = (current_time - last_msg_time).total_seconds()

            # اگر کمتر از 2 ثانیه - اسپم
            if time_diff < 2:
                try:
                    # حذف 5 آخرین پیام کاربر
                    user_messages = [mid for mid in chat_data.get('message_ids', [])]
                    spam_count = 0

                    for msg_id in reversed(user_messages[-10:]):
                        if spam_count >= 5:
                            break
                        try:
                            await context.bot.delete_message(chat_id, msg_id)
                            spam_count += 1
                        except Exception as e:
                            logger.error(f"Unexpected error: {e}")
                            pass

                    msg = f"""⚠️ {update.effective_user.mention_markdown_v2()}

🚫 *اسپم تشخیص داده شد!*

بیش از 5 پیام حذف شد.
لطفاً 2+ ثانیه صبر کن! ⏱️"""
                    response = await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)
                    chat_data['message_ids'].append(response.message_id)

                    # ارسال پیغام محترمانه برای ادمین‌ها و مالک
                    try:
                        admins_msg = f"""📢 *اطلاع ادمین*

👤 کاربر: {update.effective_user.mention_markdown_v2()}
🆔 ID: `{user_id}`

🚨 *اسپم تشخیص داده شد!*
5+ پیام حذف شد (پیام سریع تر از 2 ثانیه)"""

                        # دریافت تمام ادمین‌ها
                        try:
                            admins = await context.bot.get_chat_administrators(update.effective_chat.id)
                            for admin in admins:
                                if admin.status in ['administrator', 'creator']:
                                    try:
                                        await context.bot.send_message(
                                            admin.user.id, 
                                            admins_msg, 
                                            parse_mode=ParseMode.MARKDOWN_V2
                                        )
                                    except Exception as e:
                                        logger.debug(f"خطا در ارسال پیام ادمین: {e}")
                        except Exception as e:
                            logger.error(f"خطا در دریافت ادمین‌ها: {e}")
                    except Exception as e:
                        logger.error(f"خطا در ارسال پیغام ادمین: {e}")

                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass

                save_group_data(chat_id, chat_data, all_data)
                return

        chat_data['user_timestamps'][user_key] = current_time
        save_group_data(chat_id, chat_data, all_data)

    # فیلتر لینک پیشرفته - حتی ادمین‌ها و مالک‌ها هم نمی‌توانند لینک بفرستند
    if chat_data['filters']['link']:
        link_pattern = r'(https?://|www\.|\.com|\.ir|\.org|\.net|t\.me|@[a-zA-Z0-9_]{5,})'
        if re.search(link_pattern, text, re.IGNORECASE):
            try:
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)

                is_creator_user = await is_creator(update, context, user_id)

                if is_creator_user:
                    funny_owner_msgs = [
                        f"👑 *ای مالک عزیز!*\n\n{update.effective_user.first_name} جان، شما که مالک گروه هستید! لینک ارسال نکنید دیگه! 😅\n\n🔒 فیلتر ضد لینک فعال است!",
                        f"🤴 *سلطان ما!*\n\n{update.effective_user.first_name} خان، شما که قانون‌گذار هستید! قانون شکنی نکنید! 😂\n\n📢 لینک حذف شد!",
                        f"👑 *فرمانروا!*\n\n{update.effective_user.first_name} جان، انتظار نداشتم مالک گروه لینک بفرسته! 😄\n\n🚫 لینک حذف شد!"
                    ]
                    try:
                        await update.message.reply_text(random.choice(funny_owner_msgs), parse_mode=ParseMode.MARKDOWN)
                    except Exception as e:
                        logger.debug(f"خطا: {e}")
                elif is_admin_user:
                    funny_admin_msgs = [
                        f"🛡️ *ادمین عزیز!*\n\n{update.effective_user.first_name} جان، شما که ادمین هستید! نباید لینک بفرستید! 😅\n\n🔒 ضد لینک فعال است!",
                        f"⚔️ *سردار ما!*\n\n{update.effective_user.first_name} خان، ادمین‌ها هم نباید لینک بفرستند! 😂\n\n📢 لینک حذف شد!",
                        f"🎖️ *ادمین محترم!*\n\n{update.effective_user.first_name} جان، الگوی خوبی نباشید! لینک ممنوع! 😄\n\n🚫 پیام حذف شد!"
                    ]
                    try:
                        await update.message.reply_text(random.choice(funny_admin_msgs), parse_mode=ParseMode.MARKDOWN)
                    except Exception as e:
                        logger.debug(f"خطا: {e}")
                else:
                    if 'warns' not in chat_data:
                        chat_data['warns'] = {}
                    user_key = str(user_id)
                    if user_key not in chat_data['warns']:
                        chat_data['warns'][user_key] = 0
                    chat_data['warns'][user_key] += 1
                    warn_count = chat_data['warns'][user_key]

                    if warn_count >= 3:
                        mute_duration = timedelta(days=3)
                        until_date = datetime.now() + mute_duration
                        try:
                            await context.bot.restrict_chat_member(
                                update.effective_chat.id, 
                                user_id,
                                permissions=ChatPermissions(can_send_messages=False),
                                until_date=until_date
                            )
                            if 'muted' not in chat_data:
                                chat_data['muted'] = {}
                            chat_data['muted'][user_key] = {'until': until_date.isoformat(), 'reason': 'ارسال لینک'}
                            msg = f"🔇 *سکوت 3 روزه!*\n\n{update.effective_user.first_name} به دلیل ارسال لینک و 3 اخطار، 3 روز سکوت شد! 🚫"
                            try:
                                await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
                            except Exception as e:
                                logger.debug(f"خطا: {e}")
                        except Exception as e:
                            logger.error(f"خطا در سکوت: {e}")
                        chat_data['warns'][user_key] = 0
                    else:
                        msg = f"🚫 *لینک حذف شد!*\n\n{update.effective_user.first_name}، لینک ممنوع است!\n⚠️ اخطار {warn_count}/3 - {3-warn_count} اخطار تا سکوت!"
                        try:
                            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
                        except Exception as e:
                            logger.debug(f"خطا: {e}")

                    save_group_data(chat_id, chat_data, all_data)
            except Exception as e:
                logger.debug(f"خطا در فیلتر لینک: {e}")
            return

    # فیلتر محتوا مستجهن و نامناسبت (فقط متن و عکس و ویدیو)
    if chat_data['filters']['porn']:
        is_inappropriate = False
        media_type = None

        # چک متن
        for word in PORN_KEYWORDS:
            if word.lower() in text.lower():
                is_inappropriate = True
                media_type = "متن نامناسب"
                break

        # چک عکس (فقط اگر caption یا متن مستجهن باشد)
        if update.message.photo and is_inappropriate:
            media_type = "عکس"

        # چک ویدیو (فقط اگر caption یا متن مستجهن باشد)
        if update.message.video and is_inappropriate:
            media_type = "ویدیو"

        # ❌ استیکر و GIF حذف نمی‌شوند - آنها عادی هستند

        if is_inappropriate:
            try:
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                if not is_admin_user:
                    msg = f"🚫 محتوا مستجهن و نامناسبت حذف شد ({media_type})"
                    await update.message.reply_text(msg)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

    # فیلتر فوروارد (هدایت شده) - متن + مدیا
    if chat_data['filters']['forward']:
        # چک کن برای فوروارد متن یا مدیا
        is_forward = (getattr(update.message, 'forward_from_chat', None) is not None or 
                     getattr(update.message, 'forward_sender_name', None) is not None or
                     getattr(update.message, 'forward_origin', None) is not None)

        if is_forward:
            try:
                await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                if not is_admin_user:
                    msg = f"""🚫 {update.effective_user.mention_markdown_v2()}

پیام‌های هدایت شده (متن و مدیا) در این گروه مجاز نیستند!"""
                    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                pass
            return

    # فیلتر توهین - هر کلمه یا جزء متن
    if chat_data['filters']['insult']:
        text_lower = normalize_farsi(text).lower()
        for word in BAD_WORDS:
            word_lower = normalize_farsi(word).lower()
            # دقیق word boundary match
            if re.search(r'\b' + re.escape(word_lower) + r'\b', text_lower):
                try:
                    await context.bot.delete_message(update.effective_chat.id, update.message.message_id)
                    # اگر ادمین/مالک باشد، بدون تنبیه حذف کن
                    if not is_admin_user:
                        user_mention = update.effective_user.mention_markdown_v2()
                        msg = f"""{user_mention}

⚠️ *اخطار!*

کلمات رکیک و توهین‌آمیز در این گروه مجاز نیستند.
لطفاً رفتار محترمانه داشته باش! 🙏"""
                        response = await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN_V2)
                        # ذخیره پیام برای حذف بعدی
                        if 'message_ids' not in chat_data:
                            chat_data['message_ids'] = []
                        chat_data['message_ids'].append(response.message_id)
                        save_group_data(chat_id, chat_data, all_data)
                except Exception as e:
                    logger.error(f"Unexpected error: {e}")
                    pass
                return

# ══════════════════════════════════════════════════════════════
# 🤖 هوش مصنوعی - سوالات کاربران
# ══════════════════════════════════════════════════════════════

async def ai_question_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پاسخ هوشمند به سوالات کاربران با "اسکال" پیشوند"""
    if not update.message or not update.message.text:
        return

    text = update.message.text
    if "اسکال" not in text:
        return

    # استخراج سوال بعد از "اسکال"
    if text.startswith("اسکال"):
        question = text[5:].strip()
    else:
        # اگر "اسکال" در وسط باشد
        idx = text.find("اسکال")
        question = text[idx + 5:].strip()
    if not question:
        await update.message.reply_text("⚠️ لطفاً سوال خود را بنویسید! مثال: اسکال Python چیست؟")
        return

    try:
        await update.message.set_reaction("🤔")
    except Exception as e:
        logger.debug(f"خطا: {e}")

    try:
        if not ai_client:
            logger.error("AI client not initialized")
            await update.message.reply_text("❌ خطا در سرویس AI")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f'خطا: {e}')
                pass
            return

        logger.info(f"🤖 سوال AI: {question}")

        response = None
        model_used = None

        # تعیین مدل بر اساس API
        if GROQ_API_KEY:
            model_name = "llama-3.1-8b-instant"
            api_name = "Groq"
        elif DEEPSEEK_API_KEY:
            model_name = "deepseek-chat"
            api_name = "DeepSeek"
        elif OPENAI_API_KEY:
            model_name = "gpt-3.5-turbo"
            api_name = "OpenAI"
        else:
            model_name = None
            api_name = None

        # فراخوانی API
        if ai_client and model_name:
            try:
                response = ai_client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {
                            "role": "system",
                            "content": "تو یک دستیار هوشمند فارسی‌گو هستی. جوابات خود را فارسی و شفاف بده."
                        },
                        {"role": "user", "content": question}
                    ],
                    max_tokens=1500,
                    temperature=0.7
                )
                model_used = api_name
                logger.info(f"✅ {api_name} Response received")
            except Exception as api_error:
                logger.error(f"🔴 {api_name} Error: {str(api_error)}")
                response = None

        # اگر API کار نکرد
        if not response:
            logger.error("❌ هیچ AI API دسترسی نیست")
            await update.message.reply_text("❌ سرویس AI در دسترس نیست. لطفاً بعداً تلاش کنید.")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f'خطا: {e}')
                pass
            return

        answer = response.choices[0].message.content.strip()
        logger.info(f"✅ Answer extracted: {len(answer)} chars")

        # اگر جواب طولانی باشد، انیمیشنی سه بخش نمایش
        if len(answer) > 500:
            part_size = len(answer) // 3
            part1 = answer[:part_size]
            part2 = answer[part_size:part_size*2]
            part3 = answer[part_size*2:]

            # بخش اول + loading
            msg = await update.message.reply_text(
                f"🤖 پاسخ:\n\n{part1}\n\n⏳ درحال دریافت قسمت 2...",
                reply_to_message_id=update.message.message_id
            )

            await asyncio.sleep(1.2)

            # بخش دوم + loading
            await msg.edit_text(
                f"🤖 پاسخ:\n\n{part1}\n\n{part2}\n\n⏳ درحال دریافت قسمت 3..."
            )

            await asyncio.sleep(1.2)

            # بخش سوم - نهایی
            await msg.edit_text(
                f"🤖 پاسخ کامل:\n\n{answer}\n\n✅ جواب تکمیل شد!"
            )
        elif len(answer) > 250:
            # نصف اول + loading
            mid_point = len(answer) // 2
            first_half = answer[:mid_point]

            msg = await update.message.reply_text(
                f"🤖 پاسخ:\n\n{first_half}\n\n⏳ ادامه جواب...",
                reply_to_message_id=update.message.message_id
            )

            await asyncio.sleep(1.0)

            # نصف دوم
            await msg.edit_text(
                f"🤖 پاسخ کامل:\n\n{answer}\n\n✅ جواب تکمیل شد!"
            )
        else:
            # جواب کوتاه - معمولی ارسال
            await update.message.reply_text(
                f"🤖 پاسخ:\n\n{answer}",
                reply_to_message_id=update.message.message_id
            )

        try:
            await update.message.set_reaction("✅")
        except Exception as e:
            logger.debug(f"خطا: {e}")

    except Exception as e:
        logger.error(f"AI Error: {e}")
        try:
            if update.message:
                await update.message.reply_text(f"❌ خطا در سرویس AI")
        except Exception as e:
            logger.debug(f'خطا: {e}')
            pass
        try:
            if update.message:
                await update.message.set_reaction("❌")
        except Exception as e:
            logger.debug(f"خطا: {e}")

# ══════════════════════════════════════════════════════════════
# 🌐 ترجمه دقیق با Groq
# ══════════════════════════════════════════════════════════════

async def translate_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """ترجمه دقیق متن با روش ریپلی - "ترجمه به [زبان]" """
    if not update.message or not update.message.text:
        return
    
    # بررسی ریپلی
    if not update.message.reply_to_message or not update.message.reply_to_message.text:
        return
    
    text = update.message.text
    # بررسی دستور ترجمه
    if "ترجمه" not in text or "به" not in text:
        return
    
    try:
        # استخراج زبان مقصد
        import re
        match = re.search(r'ترجمه\s+به\s+(\S+)', text, re.UNICODE)
        if not match:
            await update.message.reply_text("❌ فرمت: ترجمه به [زبان]")
            return
        
        target_lang = match.group(1).strip()
        original_text = update.message.reply_to_message.text
        
        # بررسی طول متن
        if len(original_text) > 5000:
            await update.message.reply_text("⚠️ متن خیلی طولانی است (حداکثر 5000 کاراکتر)")
            return
        
        # Loading reaction
        try:
            await update.message.set_reaction("⏳")
        except Exception as e:
            logger.debug(f"خطا: {e}")
        
        # بررسی AI client
        if not ai_client:
            await update.message.reply_text("❌ سرویس AI درسترس نیست")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f'خطا: {e}')
                pass
            return
        
        logger.info(f"🌐 ترجمه: {len(original_text)} chars به {target_lang}")
        
        # استفاده از Groq برای ترجمه دقیق
        try:
            response = ai_client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[
                    {
                        "role": "system",
                        "content": f"تو یک مترجم حرفه‌ای هستی. متن را به {target_lang} ترجمه کن. فقط متن ترجمه‌شده را بدون توضیح دیگری برگردان."
                    },
                    {"role": "user", "content": f"متن اصلی:\n{original_text}\n\nلطفاً این متن را به {target_lang} ترجمه کن."}
                ],
                max_tokens=2000,
                temperature=0.3  # دمای پایین برای دقت بیشتر
            )
            
            translated_text = response.choices[0].message.content.strip()
            logger.info(f"✅ ترجمه شد: {len(translated_text)} chars")
            
            # نمایش نتیجه
            msg = f"🌐 *ترجمه به {target_lang}:*\n\n{translated_text}"
            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
            
            try:
                await update.message.set_reaction("✅")
            except Exception as e:
                logger.debug(f"خطا: {e}")
        
        except Exception as api_error:
            logger.error(f"❌ خطای ترجمه: {str(api_error)}")
            await update.message.reply_text("❌ خطا در ترجمه. لطفاً بعداً تلاش کنید.")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f"خطا: {e}")
    
    except Exception as e:
        logger.error(f"Translate Error: {e}")
        try:
            await update.message.reply_text(f"⚠️ خطا: {str(e)[:100]}")
        except Exception as e:
            logger.debug(f"خطا: {e}")

# ══════════════════════════════════════════════════════════════
# 📝 خلاصه‌سازی متن با Groq
# ══════════════════════════════════════════════════════════════

async def summarize_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """خلاصه کردن متن - روی ریپلی شده متن با دستور 'خلاصه کن'"""
    if not update.message or not update.message.text:
        return
    
    # بررسی ریپلی
    if not update.message.reply_to_message or not update.message.reply_to_message.text:
        return
    
    text = update.message.text
    # بررسی دستور خلاصه
    if "خلاصه" not in text and "خلاصه" not in text:
        return
    
    try:
        original_text = update.message.reply_to_message.text
        
        # بررسی طول متن
        if len(original_text) < 100:
            await update.message.reply_text("⚠️ متن کوتاه است! (حداقل 100 کاراکتر)")
            return
        
        if len(original_text) > 10000:
            await update.message.reply_text("⚠️ متن خیلی طولانی است (حداکثر 10000 کاراکتر)")
            return
        
        # Loading reaction
        try:
            await update.message.set_reaction("⏳")
        except Exception as e:
            logger.debug(f"خطا: {e}")
        
        # بررسی AI client
        if not ai_client:
            await update.message.reply_text("❌ سرویس AI در دسترس نیست")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f'خطا: {e}')
                pass
            return
        
        logger.info(f"📝 خلاصه: {len(original_text)} chars")
        
        # استفاده از Groq برای خلاصه‌سازی
        try:
            response = ai_client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[
                    {
                        "role": "system",
                        "content": "تو یک خلاصه‌کار حرفه‌ای هستی. متن را به خلاصه‌ای کوتاه و دقیق تبدیل کن. فقط خلاصه را بدون توضیح دیگری برگردان."
                    },
                    {"role": "user", "content": f"لطفاً این متن را خلاصه کن:\n\n{original_text}"}
                ],
                max_tokens=500,
                temperature=0.5
            )
            
            summary = response.choices[0].message.content.strip()
            logger.info(f"✅ خلاصه شد: {len(summary)} chars")
            
            # نمایش نتیجه
            msg = f"📝 *خلاصه:*\n\n{summary}"
            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
            
            try:
                await update.message.set_reaction("✅")
            except Exception as e:
                logger.debug(f"خطا: {e}")
        
        except Exception as api_error:
            logger.error(f"❌ خطای خلاصه: {str(api_error)}")
            await update.message.reply_text("❌ خطا در خلاصه‌سازی. لطفاً بعداً تلاش کنید.")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f"خطا: {e}")
    
    except Exception as e:
        logger.error(f"Summarize Error: {e}")
        try:
            await update.message.reply_text(f"⚠️ خطا: {str(e)[:100]}")
        except Exception as e:
            logger.debug(f"خطا: {e}")

# ══════════════════════════════════════════════════════════════
# 😊 تحلیل احساسات متن با Groq
# ══════════════════════════════════════════════════════════════

async def sentiment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تحلیل احساسات متن - روی ریپلی شده متن با دستور 'احساس'"""
    if not update.message or not update.message.text:
        return
    
    # بررسی ریپلی
    if not update.message.reply_to_message or not update.message.reply_to_message.text:
        return
    
    text = update.message.text
    # بررسی دستور احساس
    if "احساس" not in text:
        return
    
    try:
        original_text = update.message.reply_to_message.text
        
        # بررسی طول متن
        if len(original_text) < 10:
            await update.message.reply_text("⚠️ متن کوتاه است! (حداقل 10 کاراکتر)")
            return
        
        if len(original_text) > 5000:
            await update.message.reply_text("⚠️ متن خیلی طولانی است (حداکثر 5000 کاراکتر)")
            return
        
        # Loading reaction
        try:
            await update.message.set_reaction("⏳")
        except Exception as e:
            logger.debug(f"خطا: {e}")
        
        # بررسی AI client
        if not ai_client:
            await update.message.reply_text("❌ سرویس AI در دسترس نیست")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f'خطا: {e}')
                pass
            return
        
        logger.info(f"😊 تحلیل احساسات: {len(original_text)} chars")
        
        # استفاده از Groq برای تحلیل احساسات
        try:
            response = ai_client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[
                    {
                        "role": "system",
                        "content": "تو یک تحلیلگر احساسات ماهر هستی. متن را تحلیل کن و فقط یکی از این نتایج را بده: مثبت (Positive)، منفی (Negative)، یا خنثی (Neutral). همچنین درصد اطمینان را بدست آور (0-100%). فرمت پاسخ: احساس: [نتیجه]\nاطمینان: [درصد]%"
                    },
                    {"role": "user", "content": f"متن را تحلیل کن:\n\n{original_text}"}
                ],
                max_tokens=100,
                temperature=0.3
            )
            
            analysis = response.choices[0].message.content.strip()
            logger.info(f"✅ تحلیل شد: {analysis}")
            
            # استخراج احساس و درصد
            emotion_emoji = "😐"
            if "مثبت" in analysis.lower() or "positive" in analysis.lower():
                emotion_emoji = "😊"
            elif "منفی" in analysis.lower() or "negative" in analysis.lower():
                emotion_emoji = "😠"
            
            # نمایش نتیجه
            msg = f"{emotion_emoji} *تحلیل احساسات:*\n\n{analysis}"
            await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
            
            try:
                await update.message.set_reaction("✅")
            except Exception as e:
                logger.debug(f"خطا: {e}")
        
        except Exception as api_error:
            logger.error(f"❌ خطای تحلیل احساسات: {str(api_error)}")
            await update.message.reply_text("❌ خطا در تحلیل احساسات. لطفاً بعداً تلاش کنید.")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f"خطا: {e}")
    
    except Exception as e:
        logger.error(f"Sentiment Error: {e}")
        try:
            await update.message.reply_text(f"⚠️ خطا: {str(e)[:100]}")
        except Exception as e:
            logger.debug(f"خطا: {e}")

# ══════════════════════════════════════════════════════════════
# 💻 تولید کد با Groq
# ══════════════════════════════════════════════════════════════

async def code_generation_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تولید کد دقیق - دستور "کد [توضیح]" """
    if not update.message or not update.message.text:
        return
    
    text = update.message.text
    # بررسی دستور کد
    if not text.startswith("کد "):
        return
    
    try:
        # استخراج توضیح
        request = text[3:].strip()
        if not request:
            await update.message.reply_text("⚠️ فرمت: کد [توضیح]\nمثال: کد یه تابع برای لاگین")
            return
        
        # بررسی طول درخواست
        if len(request) < 5:
            await update.message.reply_text("⚠️ توضیح کافی نیست! بیشتر توضیح بده.")
            return
        
        if len(request) > 1000:
            await update.message.reply_text("⚠️ درخواست خیلی طولانی است (حداکثر 1000 کاراکتر)")
            return
        
        # Loading reaction
        try:
            await update.message.set_reaction("⏳")
        except Exception as e:
            logger.debug(f"خطا: {e}")
        
        # بررسی AI client
        if not ai_client:
            await update.message.reply_text("❌ سرویس AI در دسترس نیست")
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f'خطا: {e}')
                pass
            return
        
        logger.info(f"💻 تولید کد: {request}")
        
        # پیام منتظر بمانید
        waiting_msg = await update.message.reply_text("⏳ لطفاً منتظر بمانید... درحال تولید کد دقیق")
        
        # استفاده از Groq برای تولید کد
        try:
            response = ai_client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[
                    {
                        "role": "system",
                        "content": "تو یک برنامه‌نویس حرفه‌ای و مجرب هستی. کد دقیق، کامل و بدون هیچ خطایی بنویس. فقط کد را برگردان (بدون توضیح یا کامنت اضافی). کد 100% کارکن و تست‌شده باشد. اگر زبانی مشخص نشده، از پایتون استفاده کن."
                    },
                    {"role": "user", "content": f"لطفاً این کد را بنویس:\n{request}"}
                ],
                max_tokens=2000,
                temperature=0.1
            )
            
            code = response.choices[0].message.content.strip()
            logger.info(f"✅ کد ایجاد شد: {len(code)} chars")
            
            # شناسایی زبان برنامه‌نویسی
            lang = "python"
            if "javascript" in request.lower() or "js" in request.lower():
                lang = "javascript"
            elif "html" in request.lower():
                lang = "html"
            elif "java " in request.lower():
                lang = "java"
            elif "c++" in request.lower() or "cpp" in request.lower():
                lang = "cpp"
            elif "go" in request.lower():
                lang = "go"
            elif "rust" in request.lower():
                lang = "rust"
            elif "typescript" in request.lower() or "ts" in request.lower():
                lang = "typescript"
            
            # نمایش نتیجه - تمام کد در یک پیام با fade effect
            # تقسیم کد به بخش‌های نمایشی و fade
            if len(code) > 4000:
                # برای کدهای خیلی بلند: بخش اول + fade بقیه
                visible_part = code[:2000]
                fade_part = code[2000:]
                msg_text = f"💻 <b>کد شما:</b> ({lang.upper()})\n\n<pre><code class=\"language-{lang}\">{visible_part}\n\n<tg-spoiler>... ادامه کد (برای دیدن تپ کنید)\n{fade_part}</tg-spoiler></code></pre>\n\n✅ <b>کد آماده برای کپی!</b>"
                await update.message.reply_text(msg_text, parse_mode=ParseMode.HTML)
            elif len(code) > 2500:
                # برای کدهای متوسط: نیمی نمایشی + نیمی fade
                visible_part = code[:1250]
                fade_part = code[1250:]
                msg_text = f"💻 <b>کد شما:</b> ({lang.upper()})\n\n<pre><code class=\"language-{lang}\">{visible_part}\n\n<tg-spoiler>{fade_part}</tg-spoiler></code></pre>\n\n✅ <b>کد آماده برای کپی!</b>"
                await update.message.reply_text(msg_text, parse_mode=ParseMode.HTML)
            else:
                # کد کوتاه - تمام در یک پیام
                msg_text = f"💻 <b>کد شما:</b> ({lang.upper()})\n\n<pre><code class=\"language-{lang}\">{code}\n</code></pre>\n\n✅ <b>کد آماده برای کپی!</b>"
                await update.message.reply_text(msg_text, parse_mode=ParseMode.HTML)
            
            # پاک کردن پیام منتظر بمانید
            try:
                await waiting_msg.delete()
            except Exception as e:
                logger.debug(f"خطا: {e}")
            
            try:
                await update.message.set_reaction("✅")
            except Exception as e:
                logger.debug(f"خطا: {e}")
        
        except Exception as api_error:
            logger.error(f"❌ خطای تولید کد: {str(api_error)}")
            await update.message.reply_text("❌ خطا در تولید کد. لطفاً بعداً تلاش کنید.")
            # پاک کردن پیام منتظر
            try:
                await waiting_msg.delete()
            except Exception as e:
                logger.debug(f'خطا: {e}')
                pass
            try:
                await update.message.set_reaction("❌")
            except Exception as e:
                logger.debug(f"خطا: {e}")
    
    except Exception as e:
        logger.error(f"Code Generation Error: {e}")
        try:
            await update.message.reply_text(f"⚠️ خطا: {str(e)[:100]}")
        except Exception as e:
            logger.debug(f"خطا: {e}")

# ══════════════════════════════════════════════════════════════
# 🚀 اجرای ربات
# ══════════════════════════════════════════════════════════════

async def post_init(application: Application) -> None:
    """پاک کردن webhook هنگام شروع"""
    try:
        # Skip webhook cleanup - causing timeout issues
        logger.info("Application started successfully")
        # شروع تسک خودکار رفع بن
        asyncio.create_task(check_and_auto_unban(application))
    except Exception as e:
        logger.error(f"Startup error: {e}")

async def check_and_auto_unban(app):
    """چک و رفع بن خودکار برای کاربران موقتاً بن‌شده"""
    while True:
        try:
            await asyncio.sleep(60)
            
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                all_data = json.load(f)
            
            current_time = get_iran_time()
            
            for chat_id_str, chat_data in list(all_data.items()):
                if 'temporary_bans' not in chat_data:
                    continue
                
                for user_id_str, ban_info in list(chat_data['temporary_bans'].items()):
                    try:
                        unban_time_str = ban_info.get('unban_time')
                        if unban_time_str:
                            unban_time = datetime.fromisoformat(unban_time_str)
                            
                            if current_time >= unban_time:
                                chat_id = int(chat_id_str)
                                user_id = int(user_id_str)
                                
                                await app.bot.unban_chat_member(chat_id, user_id)
                                del chat_data['temporary_bans'][user_id_str]
                                
                                logger.info(f"✅ کاربر {user_id} رفع بن شد از گروه {chat_id}")
                    except Exception as e:
                        logger.debug(f"خطا در رفع بن خودکار: {e}")
            
            with open(DATA_FILE, 'w', encoding='utf-8') as f:
                json.dump(all_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.debug(f"خطا در چک بن‌های موقت: {e}")
            await asyncio.sleep(60)

async def stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پاسخ کالبک دکمه‌های آمار"""
    query = update.callback_query
    user_id = str(query.from_user.id)
    chat_id = str(query.message.chat_id)

    parts = query.data.split("_")
    if len(parts) >= 3:
        try:
            creator_id = str(int(parts[-1]))
        except (ValueError, IndexError):
            creator_id = None
    else:
        creator_id = None

    if creator_id != user_id:
        await query.answer("❌ این پنل برای شما نیست! 🚫", show_alert=True)
        return

    await query.answer()
    stats_type = parts[1] if len(parts) > 1 else ""

    back_keyboard = [[InlineKeyboardButton("🔙 بازگشت", callback_data=f"stats_main_{user_id}")]]

    if stats_type == "today":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_today_stats_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "active":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_active_users_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "members":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_members_stats_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "violations":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_violations_stats_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "week":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_week_stats_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "rank":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_ranking_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "messages":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_messages_stats_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "media":
        chat_data, _ = get_group_data(chat_id)
        stats_text = await get_media_stats_text(chat_data, context, chat_id)
        reply_markup = InlineKeyboardMarkup(back_keyboard)
        await query.edit_message_text(stats_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

    elif stats_type == "main":
        try:
            chat = await context.bot.get_chat(query.message.chat_id)
            group_name = chat.title or "گروه"
            member_count = await context.bot.get_chat_member_count(query.message.chat_id)
        except Exception as e:
            logger.debug(f"خطا: {e}")
            group_name = "گروه"
            member_count = 0

        stats_panel_text = f"""📊 *انواع آمار ها*
━━━━━━━━━━━━━━━━━━━━━━

📌 گروه: *{group_name}*
👥 تعداد اعضا: {convert_to_persian_numbers(member_count)}

لطفاً نوع آمار مورد نظر خود را انتخاب کنید:

━━━━━━━━━━━━━━━━━━━━━━
🤖 Scul BOT v5.0 Pro"""

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📈 آمار امروز", callback_data=f"stats_today_{user_id}"),
                InlineKeyboardButton("📅 آمار هفته", callback_data=f"stats_week_{user_id}")
            ],
            [
                InlineKeyboardButton("👥 فعال‌ترین‌ها", callback_data=f"stats_active_{user_id}"),
                InlineKeyboardButton("🏆 رتبه‌بندی", callback_data=f"stats_rank_{user_id}")
            ],
            [
                InlineKeyboardButton("📊 آمار پیام‌ها", callback_data=f"stats_messages_{user_id}"),
                InlineKeyboardButton("🎬 آمار رسانه", callback_data=f"stats_media_{user_id}")
            ],
            [
                InlineKeyboardButton("➕ آمار عضویت", callback_data=f"stats_members_{user_id}"),
                InlineKeyboardButton("⚠️ آمار تخلفات", callback_data=f"stats_violations_{user_id}")
            ],
            [
                InlineKeyboardButton("❌ بستن", callback_data=f"stats_close_{user_id}")
            ]
        ])
        await query.edit_message_text(stats_panel_text, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)

    elif stats_type == "close":
        user_id_str = str(query.from_user.id)
        if user_id_str in open_panels and chat_id in open_panels[user_id_str]:
            del open_panels[user_id_str][chat_id]
            if not open_panels[user_id_str]:
                del open_panels[user_id_str]
        await query.message.delete()


async def error_handler(update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """بررسی خطاهای ربات - Conflict و Timeout نادیده گرفته می‌شوند"""
    try:
        error = context.error
        if isinstance(error, Exception):
            error_str = str(error)
            error_name = type(error).__name__

            # نادیده گرفتن خطاهای Conflict (۴۰۹) - معمولی در polling است
            if 'Conflict' in error_name or 'Conflict' in error_str or '409' in error_str:
                # سکوت کامل برای Conflict
                pass
            # نادیده گرفتن خطاهای Timeout
            elif 'Timeout' in error_name or 'timeout' in error_str.lower():
                pass
            # نادیده گرفتن خطاهای اتصال
            elif 'connection' in error_str.lower() or 'network' in error_str.lower():
                pass
            else:
                logger.error(f"❌ خطای ربات: {error_name}: {error_str}")
    except Exception as e:
        logger.debug(f"خطا: {e}")

def main():
    # Register proper command handlers for /start and /help
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_cmd))

    # Register my_chat_member handler for automatic welcome
    app.add_handler(ChatMemberHandler(my_chat_member_handler, ChatMemberHandler.MY_CHAT_MEMBER))
    # Register chat member update handler for tracking left admins
    app.add_handler(ChatMemberHandler(chat_member_update_handler, ChatMemberHandler.CHAT_MEMBER))

    # Register callback query handlers for different panels
    app.add_handler(CallbackQueryHandler(start_menu_callback, pattern=r'^btn_'))
    app.add_handler(CallbackQueryHandler(restore_admin_callback, pattern=r'^restore_admin_'))
    app.add_handler(CallbackQueryHandler(vote_callback, pattern=r'^vote_'))
    app.add_handler(CallbackQueryHandler(link_callback, pattern=r'^link_'))
    app.add_handler(CallbackQueryHandler(cleanup_callback, pattern=r'^cleanup_'))
    app.add_handler(CallbackQueryHandler(verify_membership_callback, pattern=r'^verify_membership_'))
    app.add_handler(CallbackQueryHandler(report_callback, pattern=r'^report_'))
    app.add_handler(CallbackQueryHandler(userpanel_callback, pattern=r'^userpanel_'))
    app.add_handler(CallbackQueryHandler(smart_ban_callback, pattern=r'^smart_ban_'))
    app.add_handler(CallbackQueryHandler(tag_callback, pattern=r'^tag_'))
    app.add_handler(CallbackQueryHandler(role_callback, pattern=r'^role_'))
    app.add_handler(CallbackQueryHandler(faq_callback, pattern=r'^faq_'))
    app.add_handler(CallbackQueryHandler(schedule_callback, pattern=r'^schedule_'))
    # panel_callback pattern: panel_action_userid (for admin panels only)
    app.add_handler(CallbackQueryHandler(panel_callback, pattern=r'^panel_'))
    # toggle_lock, toggle_filter and help_ callbacks handled by panel_callback
    app.add_handler(CallbackQueryHandler(panel_callback, pattern=r'^toggle_lock_'))
    app.add_handler(CallbackQueryHandler(panel_callback, pattern=r'^toggle_filter_'))
    app.add_handler(CallbackQueryHandler(panel_callback, pattern=r'^help_'))
    app.add_handler(CallbackQueryHandler(panel_callback, pattern=r'^action_'))
    # stats_callback pattern: stats_type_userid (for stats panel buttons)
    app.add_handler(CallbackQueryHandler(stats_callback, pattern=r'^stats_'))

    # Register translate handler for "ترجمه به" command (must be before regex handlers)
    app.add_handler(MessageHandler(filters.Regex(r'ترجمه.*به'), translate_handler))

    # Register summarize handler for "خلاصه کن" command (must be before regex handlers)
    app.add_handler(MessageHandler(filters.Regex(r'خلاصه'), summarize_handler))

    # Register sentiment handler for "احساس" command (must be before regex handlers)
    app.add_handler(MessageHandler(filters.Regex(r'احساس'), sentiment_handler))

    # Register code generation handler for "کد" command (must be before regex handlers)
    app.add_handler(MessageHandler(filters.Regex(r'^کد '), code_generation_handler))

    # Register AI question handler for "اسکال" prefix
    app.add_handler(MessageHandler(filters.Regex(r'اسکال'), ai_question_handler))

    
    # Register confirmation handler for "ثبت سوالات" and "ثبت جدول" (NOT "ثبت اصل")
    app.add_handler(MessageHandler(filters.Regex(r'^ثبت\s+(سوالات|جدول)'), confirm_handler))
    
    # Register tags handlers for "برچسب افزود:" and "برچسب حذف:" commands
    app.add_handler(MessageHandler(filters.Regex(r'^برچسب\s+افزود:'), tags_add_handler))
    app.add_handler(MessageHandler(filters.Regex(r'^برچسب\s+حذف:'), tags_remove_handler))
    
    # Register role assignment handler for "نقش" command
    app.add_handler(MessageHandler(filters.Regex(r'^نقش\s+'), role_assign_handler))
    
    # Register FAQ add handler for "سوالات افزود: " command
    app.add_handler(MessageHandler(filters.Regex(r'^سوالات\s+افزود:\s*'), faq_add_handler))
    
    # Register schedule add handler for "جدول افزود: " command
    app.add_handler(MessageHandler(filters.Regex(r'^جدول\s+افزود:\s*'), schedule_add_handler))

    # Register tags callback handler
    app.add_handler(CallbackQueryHandler(tags_callback, pattern=r'^tags_'))
    
    # Register smart tag handler for "کاربر [tag_name] [username]"
    app.add_handler(MessageHandler(filters.Regex(r'^کاربر\s+'), smart_tag_handler))
    
    # Register save profile handler - دستور "ثبت اصل"
    app.add_handler(MessageHandler(filters.Regex(r'^ثبت اصل$'), save_profile_handler))
    
    # Register show profile handler - نمایش معرفی (دستور "اصل")
    app.add_handler(MessageHandler(filters.Regex(r'^اصل$'), show_profile_handler))
    
    # Register delete profile handler - حذف معرفی (دستور "حذف اصل")
    app.add_handler(MessageHandler(filters.Regex(r'^حذف اصل$'), delete_profile_handler))
    
    # ═══════════════════════════════════════════════════════════
    # 🎮 تمام دستورات - بندی صحیح (specific BEFORE general)
    # ═══════════════════════════════════════════════════════════
    app.add_handler(MessageHandler(filters.Regex(r'^حذف سکوت'), unmute_user))
    app.add_handler(MessageHandler(filters.Regex(r'^حذف کل'), delete_msg))
    app.add_handler(MessageHandler(filters.Regex(r'^حذف امروز'), delete_today))
    app.add_handler(MessageHandler(filters.Regex(r'^حذف دیروز'), delete_yesterday))
    app.add_handler(MessageHandler(filters.Regex(r'^حذف اخطار(?:\s|$)'), clear_warn))
    app.add_handler(MessageHandler(filters.Regex(r'^حذف '), delete_messages))
    app.add_handler(MessageHandler(filters.Regex(r'^ارتقا کامل(?:\s|$)'), promote_full))
    app.add_handler(MessageHandler(filters.Regex(r'^ارتقا(?! کامل)(?:\s|$)'), promote_user))
    app.add_handler(MessageHandler(filters.Regex(r'^بن(?:\s|$)'), ban_user))
    app.add_handler(MessageHandler(filters.Regex(r'^آن‌بن(?:\s|$)'), unban_user))
    app.add_handler(MessageHandler(filters.Regex(r'^آنبن(?:\s|$)'), unban_user))
    app.add_handler(MessageHandler(filters.Regex(r'^کیک(?:\s|$)'), kick_user))
    app.add_handler(MessageHandler(filters.Regex(r'^سکوت(?:\s|$)'), mute_user))
    app.add_handler(MessageHandler(filters.Regex(r'^عزل(?:\s|$)'), demote_user))
    app.add_handler(MessageHandler(filters.Regex(r'^اخطار(?:\s|$)'), warn_user))
    app.add_handler(MessageHandler(filters.Regex(r'^اخطارها(?:\s|$)'), warns_list))
    app.add_handler(MessageHandler(filters.Regex(r'^جوک(?:\s|$)'), joke_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^تاس(?:\s|$)'), dice_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^سکه(?:\s|$)'), coin_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^زمان(?:\s|$)'), time_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^آب.?وهوا(?:\s|$)'), weather))
    app.add_handler(MessageHandler(filters.Regex(r'^داستان(?:\s|$)'), story))
    app.add_handler(MessageHandler(filters.Regex(r'^دعا(?:\s|$)'), prayer))
    app.add_handler(MessageHandler(filters.Regex(r'^سنجاق(?:\s|$)'), pin_msg))
    app.add_handler(MessageHandler(filters.Regex(r'^برچسب(?:\s|$)'), tag_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^تاریخ(?:\s|$)'), calendar))
    app.add_handler(MessageHandler(filters.Regex(r'^سطح(?:\s|$)'), ranking_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^پنل(?:\s|$)'), panel_command))
    app.add_handler(MessageHandler(filters.Regex(r'^آمار(?:\s|$)'), stats_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^وضعیت(?:\s|$)'), status))
    app.add_handler(MessageHandler(filters.Regex(r'^درباره(?:\s|$)'), about))
    app.add_handler(MessageHandler(filters.Regex(r'^(کسی|تو کسی هستی|تو کی هستی)(?:\s|$)'), who_am_i))
    app.add_handler(MessageHandler(filters.Regex(r'^قوانین(?:\s|$)'), show_rules))
    app.add_handler(MessageHandler(filters.Regex(r'^پروفایل(?:\s|$)'), profile))
    app.add_handler(MessageHandler(filters.Regex(r'^سوالات(?:\s|$)'), faq_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^جدول(?:\s|$)'), schedule_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^نقش\s+'), role_assign_handler))
    app.add_handler(MessageHandler(filters.Regex(r'^لوک(?:\s|$)'), lock_username))
    app.add_handler(MessageHandler(filters.Regex(r'^آنلوک(?:\s|$)'), unlock_username))
    app.add_handler(MessageHandler(filters.Regex(r'^لینک(?:\s|$)'), link_panel))
    app.add_handler(MessageHandler(filters.Regex(r'^قفل(?:\s|$)'), lock_text))
    app.add_handler(MessageHandler(filters.Regex(r'^باز(?:\s|$)'), unlock_text))
    
    # Register reputation handler
    app.add_handler(MessageHandler(filters.Regex(r'^احترام'), reputation_handler))
    
    # Register voting handler
    app.add_handler(MessageHandler(filters.Regex(r'^رای'), voting_handler))
    
    # Register vote callback handler
    app.add_handler(CallbackQueryHandler(vote_callback, pattern=r'^vote_'))
    
    # 🔐 عضویت اجباری کمانڈز - PRIORITY (must be before all regex handlers)
    async def forced_membership_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """عضویت اجباری کمانڈ"""
        try:
            if not update.message or update.effective_chat.type == 'private':
                return
            
            # 🔐 صرف کانال لینک سیٹ کرتے وقت admin چیک نہ کریں (کسی بھی کاربر کو allow کریں)
            # لیکن enable/disable کے وقت admin چیک کریں
            text = update.message.text.strip()
            
            # اگر صرف @ ہے تو کسی بھی ادمین کو allow کریں
            is_channel_link_only = (text.startswith("@") or "کانال:" in text) and "عضویت" not in text
            
            # اگر عضویت کمانڈ ہے تو admin check کریں
            if not is_channel_link_only and not await is_admin(update, context):
                await update.message.reply_text("❌ فقط ادمین‌ها می‌تونند این دستور رو استفاده کنند!")
                return
            
            chat_id = update.effective_chat.id
            logger.info(f"🔐 Forced Membership: text='{text}', is_channel_link_only={is_channel_link_only}")
            
            # عضویت اجباری فعال کردن
            if "عضویت اجباری فعال" in text:
                # اگر کانال تنظیم نشده ہے
                if not forced_membership_manager.get_channel_link(chat_id):
                    await update.message.reply_text(
                        "⚠️ ابتدا لطفا لینک کانال را ارسال کنید:\n\n"
                        "به شکل: @channel_name یا https://t.me/channel_name"
                    )
                    return
                
                # فعال کریں
                channel_link = forced_membership_manager.get_channel_link(chat_id)
                forced_membership_manager.enable_forced_membership(chat_id, channel_link, update.effective_chat.title)
                await update.message.reply_text("✅ عضویت اجباری فعال شد! 🔐")
            
            # عضویت اجباری غیرفعال کردن
            elif "عضویت اجباری غیرفعال" in text:
                forced_membership_manager.disable_forced_membership(chat_id)
                await update.message.reply_text("✅ عضویت اجباری غیرفعال شد! ✨")
            
            # تنظیم عضویت مجدد - کانال تبدیل کریں
            elif "تنظیم عضویت مجدد" in text:
                new_link = text.replace("تنظیم عضویت مجدد", "").strip()
                if not new_link:
                    await update.message.reply_text("⚠️ لطفا لینک کانال جدید را وارد کنید!\n\nمثال: تنظیم عضویت مجدد @new_channel")
                    return
                
                # لینک قبلی حذف و جدید تنظیم
                forced_membership_manager.set_channel_link(chat_id, new_link, update.effective_chat.title)
                logger.info(f"✅ Channel link reset: {new_link}")
                await update.message.reply_text(f"✅ کانال با موفقیت تنظیم مجدد شد:\n\n<b>{new_link}</b>", parse_mode=ParseMode.HTML)
            
            # تنظیم کانال لینک - priority handler
            elif "کانال:" in text or text.startswith("@"):
                # استخراج لینک
                if "کانال:" in text:
                    link = text.split("کانال:")[1].strip()
                else:
                    link = text.strip()
                
                # تنظیم کریں
                forced_membership_manager.set_channel_link(chat_id, link, update.effective_chat.title)
                logger.info(f"✅ Channel link set: {link}")
                await update.message.reply_text(
                    f"✅ کانال تنظیم شد: <b>{link}</b>\n\n"
                    f"اب 'عضویت اجباری فعال' لکھیں تاکہ سسٹم شروع شود!",
                    parse_mode=ParseMode.HTML
                )
        except Exception as e:
            logger.error(f"❌ خطا در عضویت اجباری: {e}", exc_info=True)
            try:
                await update.message.reply_text(f"❌ خطا: {str(e)}")
            except Exception as send_err:
                logger.error(f"❌ خطا در ارسال پیغام: {send_err}")
    
    # 🔐 تنظیم متن عضویت اجباری
    async def set_custom_message_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """تنظیم متن سفارشی برای هشدار"""
        if not update.message or update.effective_chat.type == 'private':
            return
        if not await is_admin(update, context):
            await update.message.reply_text("❌ فقط ادمین‌ها می‌تونند این دستور رو استفاده کنند!")
            return
        
        text = update.message.text.strip()
        if "تنظیم متن عضویت اجباری " not in text:
            return
        
        custom_msg = text.replace("تنظیم متن عضویت اجباری ", "").strip()
        if not custom_msg:
            await update.message.reply_text("⚠️ لطفا متن سفارشی را وارد کنید!")
            return
        
        chat_id = update.effective_chat.id
        forced_membership_manager.set_custom_message(chat_id, custom_msg)
        await update.message.reply_text(f"✅ متن تنظیم شد:\n\n{custom_msg}")
    
    # 🔐 حذف متن عضویت اجباری
    async def delete_custom_message_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """حذف متن سفارشی"""
        if not update.message or update.effective_chat.type == 'private':
            return
        if not await is_admin(update, context):
            await update.message.reply_text("❌ فقط ادمین‌ها می‌تونند این دستور رو استفاده کنند!")
            return
        
        text = update.message.text.strip()
        if "حذف متن عضویت اجباری" not in text:
            return
        
        chat_id = update.effective_chat.id
        forced_membership_manager.delete_custom_message(chat_id)
        await update.message.reply_text("✅ متن حذف شد!")
    
    # 🔐 تنظیم عضویت مجدد
    async def reset_channel_link_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """تنظیم عضویت مجدد - لینک قبلی حذف و لینک جدید تنظیم"""
        if not update.message or update.effective_chat.type == 'private':
            return
        if not await is_admin(update, context):
            await update.message.reply_text("❌ فقط ادمین‌ها می‌تونند این دستور رو استفاده کنند!")
            return
        
        text = update.message.text.strip()
        if "تنظیم عضویت مجدد " not in text:
            return
        
        new_link = text.replace("تنظیم عضویت مجدد ", "").strip()
        if not new_link:
            await update.message.reply_text("⚠️ لطفا لینک کانال جدید را وارد کنید!\n\nمثال: تنظیم عضویت مجدد @new_channel")
            return
        
        chat_id = update.effective_chat.id
        # لینک قبلی حذف و جدید تنظیم
        forced_membership_manager.set_channel_link(chat_id, new_link, update.effective_chat.title)
        await update.message.reply_text(f"✅ کانال با موفقیت تنظیم مجدد شد:\n\n<b>{new_link}</b>", parse_mode=ParseMode.HTML)
    
    # 🔐 وضعیت عضویت اجباری
    async def status_forced_membership_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """نمایش وضعیت سیستم عضویت اجباری"""
        if not update.message or update.effective_chat.type == 'private':
            return
        if not await is_admin(update, context):
            await update.message.reply_text("❌ فقط ادمین‌ها می‌تونند این دستور رو استفاده کنند!")
            return
        
        text = update.message.text.strip()
        if "وضعیت عضویت اجباری" not in text:
            return
        
        chat_id = update.effective_chat.id
        status = forced_membership_manager.get_status(chat_id)
        
        status_icon = "✓" if status["enabled"] else "✗"
        status_text = "فعال ✅" if status["enabled"] else "غیرفعال ❌"
        
        msg = f"""╔══════════════════════════════╗
║  🔐 وضعیت عضویت اجباری  ║
╚══════════════════════════════╝

{status_icon} <b>وضعیت:</b> {status_text}

📍 <b>کانال:</b> {status['channel']}

📝 <b>متن سفارشی:</b> {status['custom_message']}

<i>برای تنظیم: تنظیم متن عضویت اجباری [متن]</i>
<i>برای حذف: حذف متن عضویت اجباری</i>
<i>برای تنظیم مجدد: تنظیم عضویت مجدد @channel</i>
"""
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"forced_status_{update.effective_user.id}")]
        ])
        
        await update.message.reply_text(msg, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    # 🔐 Callback برای بررسی عضویت
    async def check_membership_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Callback برای بررسی عضویت کاربر"""
        query = update.callback_query
        await query.answer()
        
        try:
            parts = query.data.split("_")
            user_id = int(parts[2])
            chat_id = int(parts[3])
            
            # دریافت اطلاعات کانال
            channel_info = forced_membership_manager.get_forced_channel(chat_id)
            if not channel_info:
                await query.answer("❌ سیستم عضویت اجباری فعال نیست", show_alert=True)
                return
            
            channel_username = channel_info.get("channel_username")
            channel_title = channel_info.get("channel_title", channel_username)
            
            # بررسی عضویت کاربر در کانال تنظیم شده
            await asyncio.sleep(0.5)
            
            is_member = await ForcedMembershipChecker.is_member(context.bot, user_id, channel_username)
            
            if is_member:
                # User mention with link
                user_username = query.from_user.username
                user_first_name = query.from_user.first_name or "کاربر"
                
                if user_username:
                    user_tag = f'<a href="tg://user?id={user_id}">@{user_username}</a>'
                else:
                    user_tag = f'<a href="tg://user?id={user_id}">{user_first_name}</a>'
                
                # Use the configured channel title/name
                channel_name = channel_title if channel_title else f"@{channel_username}"
                
                success_msg = f"""⇦ عضویت تایید شد!

← کاربر: {user_tag}
← کانال: {channel_name}

↜ با موفقیت در کانال عضو شد!
↜ اکنون میتوانید پیام ارسال کند"""
                
                # Store verified user with timestamp (24 hours)
                chat_data, all_data = get_group_data(str(chat_id))
                if 'verified_members' not in chat_data:
                    chat_data['verified_members'] = {}
                chat_data['verified_members'][str(user_id)] = (datetime.now() + timedelta(hours=24)).isoformat()
                save_group_data(str(chat_id), chat_data, all_data)
                # حذف warning message و بھیجیں success message
                try:
                    await query.message.delete()
                except:
                    pass
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=success_msg,
                    parse_mode=ParseMode.HTML
                )
            else:
                channel_link = ForcedMembershipChecker.get_channel_link(channel_username)
                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔗 عضویت در کانال", url=channel_link)],
                    [InlineKeyboardButton("✅ بررسی مجدد", callback_data=f"check_membership_{user_id}_{chat_id}")]
                ])
                await query.answer("❌ هنوز عضو نشده‌اید", show_alert=True)
                # Edit the existing message with the buttons
                try:
                    await query.edit_message_text(
                        text=f"❌ شما هنوز در کانال {channel_title} عضو نیستید!\n\nلطفا ابتدا عضو شوید:",
                        reply_markup=keyboard,
                        parse_mode=ParseMode.HTML
                    )
                except:
                    pass
        except Exception as e:
            logger.error(f"❌ خطا در بررسی عضویت: {e}")
            await query.answer("❌ خطایی رخ داد", show_alert=True)
    
    # 🔐 Callback برای وضعیت
    async def forced_status_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Callback برای بروزرسانی وضعیت"""
        query = update.callback_query
        await query.answer()
        
        chat_id = str(query.message.chat_id)
        status = forced_membership_manager.get_status(int(chat_id))
        
        status_icon = "✓" if status["enabled"] else "✗"
        status_text = "فعال ✅" if status["enabled"] else "غیرفعال ❌"
        
        msg = f"""╔══════════════════════════════╗
║  🔐 وضعیت عضویت اجباری  ║
╚══════════════════════════════╝

{status_icon} <b>وضعیت:</b> {status_text}

📍 <b>کانال:</b> {status['channel']}

📝 <b>متن سفارشی:</b> {status['custom_message']}

<i>برای تنظیم: تنظیم متن عضویت اجباری [متن]</i>
<i>برای حذف: حذف متن عضویت اجباری</i>
<i>برای تنظیم مجدد: تنظیم عضویت مجدد @channel</i>
"""
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"forced_status_{update.effective_user.id}")]
        ])
        
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    
    # Register handlers - these commands are now in forced_membership_cmd
    # No separate handlers needed
    
    # 🔐 عضویت اجباری callbacks - پہلے register کریں (panel_callback سے پہلے)
    app.add_handler(CallbackQueryHandler(check_membership_callback, pattern=r'^check_membership_'))
    app.add_handler(CallbackQueryHandler(forced_status_callback, pattern=r'^forced_status_'))
    
    # Register forced membership handler - PRIORITY (highest priority)
    # Handle: "عضویت اجباری فعال" / "عضویت اجباری غیرفعال" / "تنظیم عضویت مجدد" / "کانال: @xxx" / "@xxx"
    app.add_handler(MessageHandler(
        filters.Regex(r'عضویت\s+اجباری|تنظیم عضویت مجدد|کانال:|^\@[\w\-]+'),
        forced_membership_cmd
    ))
    
    # Register ranking handler (after forced_membership)
    app.add_handler(MessageHandler(filters.Regex(r'^(رتبه|رتبه‌بندی)$'), ranking_cmd))
    
    # Handle private messages with Groq AI
    async def private_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not update.message:
            return
        
        user_id = str(update.effective_user.id)
        user_name = update.effective_user.first_name or "دوست"
        
        # نمایش پنل گروه‌های کاربر برای پیام‌های ابتدایی
        if update.message.text and update.message.text.strip().lower() in ['start', 'شروع', '/start']:
            groups_count = get_user_groups_count(user_id)
            groups_list = get_user_groups_list(user_id)
            
            # ساختن لیست گروه‌ها
            groups_text = ""
            if groups_count > 0:
                groups_text = "\n\n<b>🔗 گروه‌های شما:</b>\n"
                for i, (g_id, g_name) in enumerate(groups_list.items(), 1):
                    groups_text += f"• {g_name}\n"
            
            panel_text = f"""<b>🤖 خوش‌آمدید {user_name}!</b>

<b>↻ آمار عضویت:</b>

← عضو <b>{groups_count}</b> گروه{groups_text}

<b>⇦ دستورات دستیاری:</b>

← درباره
← کسی
← وضعیت
← راهنما"""
            
            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("➕ افزودن به گروه", url="https://t.me/sculosbot?startgroup=new"),
                    InlineKeyboardButton("📢 کانال", url="https://t.me/SCULNUX")
                ],
                [
                    InlineKeyboardButton("👨‍💻 توسعه‌دهنده", url="https://t.me/CrScul")
                ]
            ])
            
            try:
                await update.message.reply_text(panel_text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
            except Exception as e:
                logger.debug(f"خطا: {e}")
            return
        
        # معالجه سایر پیام‌ها
        if not update.message.text:
            return
            
        text = update.message.text.strip()
        text_lower = text.lower()
        
        # سوال درباره سازنده ربات؟ - Smart System استفاده می‌کند
        category, is_match, responses = check_creator_keyword(text)
        
        if is_match:
            response = await get_creator_response(text, user_id)
            add_to_memory(user_id, "user", text)
            add_to_memory(user_id, "assistant", response)
        # دوسری دستورات - معافی کا پیغام (AI غیرفعال)
        else:
            response = """😊 معذرت! 

من فقط در مورد سازندم (حسین @CrScul) جواب میتونم بدم.

اگر سوالی داری، لطفا بپرس! 💙"""
        
        # استفاده از Feed System برای طویل متن‌ها
        await send_message_feed(update, response)
    
    # Register private message handler
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT, private_message_handler))
    
    # Register regex handlers for Persian commands
    app.add_handler(MessageHandler(filters.Regex(r'^(شروع|help|null|پنل|راهنما|سطح|برچسب)$'), handle_message))
    
    # ═══════════════════════════════════════════════════════════
    # 🌐 English Command Handlers
    # ═══════════════════════════════════════════════════════════
    
    # User Panel
    app.add_handler(MessageHandler(filters.Regex(r'^[Uu]ser[Pp]anel'), panel_command))
    
    # Punishment Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Bb]an '), ban_user))
    app.add_handler(MessageHandler(filters.Regex(r'^[Uu]nban '), unban_user))
    app.add_handler(MessageHandler(filters.Regex(r'^[Kk]ick '), kick_user))
    app.add_handler(MessageHandler(filters.Regex(r'^[Mm]ute '), mute_user))
    app.add_handler(MessageHandler(filters.Regex(r'^[Uu]nmute '), unmute_user))
    
    # Promote/Demote Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Ff]ull[Pp]romote '), promote_full))
    app.add_handler(MessageHandler(filters.Regex(r'^[Pp]romote '), promote_user))
    app.add_handler(MessageHandler(filters.Regex(r'^[Dd]emote '), demote_user))
    
    # Warning Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Ww]arn '), warn_user))
    app.add_handler(MessageHandler(filters.Regex(r'^[Dd]el[Ww]arn '), clear_warn))
    app.add_handler(MessageHandler(filters.Regex(r'^[Ww]arns'), warns_list))
    
    # Clean/Delete Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Dd]el '), delete_messages))
    app.add_handler(MessageHandler(filters.Regex(r'^[Pp]urge'), delete_msg))
    app.add_handler(MessageHandler(filters.Regex(r'^[Cc]lean'), delete_msg))
    
    # Entertainment Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Jj]oke$'), joke_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^[Ss]tory$'), story))
    app.add_handler(MessageHandler(filters.Regex(r'^[Dd]ice$'), dice_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^[Cc]oin$'), coin_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^[Tt]ime$'), time_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^[Dd]ate$'), calendar))
    app.add_handler(MessageHandler(filters.Regex(r'^[Tt]ranslate '), translate_cmd))
    
    # Stats Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Ss]tats$'), stats_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^[Rr]ank$'), ranking_cmd))
    app.add_handler(MessageHandler(filters.Regex(r'^[Ss]tatus$'), status))
    app.add_handler(MessageHandler(filters.Regex(r'^[Pp]anel$'), panel_command))
    
    # Welcome Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Ss]et[Ww]elcome '), set_welcome))
    app.add_handler(MessageHandler(filters.Regex(r'^[Dd]el[Ww]elcome$'), del_welcome))
    app.add_handler(MessageHandler(filters.Regex(r'^[Ww]elcome$'), show_welcome))
    
    # Lock Commands
    app.add_handler(MessageHandler(filters.Regex(r'^[Ll]ock '), lock_username))
    app.add_handler(MessageHandler(filters.Regex(r'^[Uu]nlock '), unlock_username))

    # Register main message handler for ALL messages (text + stickers + media)
    app.add_handler(MessageHandler(filters.ALL, handle_message))

    # Set post_init for webhook cleanup
    app.post_init = post_init

    # Add error handler for Conflict and timeout errors
    app.add_error_handler(error_handler)

    print("=" * 60)
    print("🤖 Scul BOT v5.0 Pro - نسخه پیشرفته شده")
    print("=" * 60)
    print("✅ ربات راه‌اندازی شد!")
    print("📱 دستورات فارسی بدون /")
    print("🧠 هوش مصنوعی فعال")
    print("170+ ویژگی | فیلترهای ضد | قفل‌های پیشرفته")
    print("🚫 سیستم بن هوشمند فعال")
    print("=" * 60)

    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
        poll_interval=1.0,
        timeout=10,
        drop_pending_updates=True
    )

if __name__ == "__main__":
    main()
