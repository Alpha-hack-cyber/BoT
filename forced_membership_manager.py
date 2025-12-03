# 🔐 سیستم عضویت اجباری - مکمل
# Forced Channel Membership System - COMPLETE

import json
import os
from typing import Optional, Dict, List, Union
from datetime import datetime
from telegram.error import TelegramError, BadRequest

class ForcedMembershipManager:
    """مدیریت عضویت اجباری کانال‌های گروه"""
    
    def __init__(self, db_file: str = "forced_membership.json"):
        self.db_file = db_file
        self.data = self._load_data()
    
    def _load_data(self) -> Dict:
        """بارگذاری داده‌ها"""
        if os.path.exists(self.db_file):
            try:
                with open(self.db_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                return {}
        return {}
    
    def _save_data(self):
        """ذخیره داده‌ها"""
        try:
            with open(self.db_file, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"❌ خطا در ذخیره: {e}")
    
    def enable_forced_membership(self, chat_id: int, channel_username: str, channel_title: str = "") -> bool:
        """فعالسازی عضویت اجباری برای کانال"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data:
            self.data["groups"] = {}
        
        self.data["groups"][chat_id] = {
            "enabled": True,
            "channel_username": channel_username,
            "channel_title": channel_title,
            "custom_message": "",  # صفحه خالی برای متن سفارشی
            "created_at": datetime.now().isoformat()
        }
        
        self._save_data()
        return True
    
    def disable_forced_membership(self, chat_id: int) -> bool:
        """غیرفعال کردن عضویت اجباری"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data:
            return False
        
        if chat_id in self.data["groups"]:
            del self.data["groups"][chat_id]
            self._save_data()
            return True
        
        return False
    
    def is_enabled(self, chat_id: int) -> bool:
        """چک کردن اینکه عضویت اجباری فعال است یا نه"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data:
            return False
        
        return chat_id in self.data["groups"] and self.data["groups"][chat_id].get("enabled", False)
    
    def get_forced_channel(self, chat_id: int) -> Optional[Dict]:
        """دریافت اطلاعات کانال اجباری"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data:
            return None
        
        return self.data["groups"].get(chat_id)
    
    def set_channel_link(self, chat_id: int, channel_username: str, channel_title: str = "") -> bool:
        """تنظیم لینک کانال برای عضویت اجباری"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data:
            self.data["groups"] = {}
        
        if chat_id not in self.data["groups"]:
            self.data["groups"][chat_id] = {"enabled": False, "custom_message": ""}
        
        self.data["groups"][chat_id]["channel_username"] = channel_username
        self.data["groups"][chat_id]["channel_title"] = channel_title
        self.data["groups"][chat_id]["updated_at"] = datetime.now().isoformat()
        
        self._save_data()
        return True
    
    def get_channel_link(self, chat_id: int) -> Optional[str]:
        """دریافت لینک کانال"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data:
            return None
        
        group = self.data["groups"].get(chat_id)
        if group:
            return group.get("channel_username")
        
        return None
    
    def set_custom_message(self, chat_id: int, message: str) -> bool:
        """تنظیم متن سفارشی برای هشدار"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data or chat_id not in self.data["groups"]:
            return False
        
        self.data["groups"][chat_id]["custom_message"] = message
        self._save_data()
        return True
    
    def get_custom_message(self, chat_id: int) -> str:
        """دریافت متن سفارشی"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data:
            return ""
        
        group = self.data["groups"].get(chat_id)
        if group:
            return group.get("custom_message", "")
        
        return ""
    
    def delete_custom_message(self, chat_id: int) -> bool:
        """حذف متن سفارشی"""
        chat_id = str(chat_id)
        
        if "groups" not in self.data or chat_id not in self.data["groups"]:
            return False
        
        self.data["groups"][chat_id]["custom_message"] = ""
        self._save_data()
        return True
    
    def get_status(self, chat_id: int) -> Dict:
        """دریافت وضعیت کامل"""
        chat_id = str(chat_id)
        
        group = self.get_forced_channel(chat_id)
        if not group:
            return {
                "enabled": False,
                "channel": "تنظیم نشده",
                "custom_message": "---"
            }
        
        return {
            "enabled": group.get("enabled", False),
            "channel": group.get("channel_username", "تنظیم نشده"),
            "channel_title": group.get("channel_title", ""),
            "custom_message": group.get("custom_message", "---") or "---",
            "created_at": group.get("created_at", "")
        }

class ForcedMembershipChecker:
    """بررسی عضویت کاربر در کانال"""
    
    @staticmethod
    async def is_member(bot, user_id: int, channel_username: str) -> bool:
        """
        چک کردن اینکه کاربر عضو کانال است یا نه
        حتی اگر ربات عضو کانال نباشد
        """
        try:
            # لینک صاف کریں
            if channel_username.startswith("@"):
                channel_username = channel_username[1:]
            
            # روش 1: Direct check اگر ربات عضو باشد
            try:
                member = await bot.get_chat_member(f"@{channel_username}", user_id)
                is_member = member.status in ["member", "administrator", "creator"]
                return is_member
            except (TelegramError, BadRequest) as e:
                print(f"⚠️ روش 1 ناکام: {e}")
                pass
            
            # روش 2: alternative format
            try:
                member = await bot.get_chat_member(channel_username, user_id)
                is_member = member.status in ["member", "administrator", "creator"]
                return is_member
            except (TelegramError, BadRequest) as e:
                print(f"⚠️ روش 2 ناکام: {e}")
                pass
            
            # اگر ربات channel کو access نہیں کر سکتا تو non-member ماننا بہتر ہے
            # (یعنی message block ہو گی - زیادہ محفوظ)
            return False
        except Exception as e:
            print(f"❌ خطا در بررسی عضویت: {e}")
            return False
    
    @staticmethod
    def get_channel_link(channel_username: str) -> str:
        """تبدیل username به لینک"""
        if channel_username.startswith("@"):
            return f"https://t.me/{channel_username[1:]}"
        elif channel_username.startswith("https://"):
            return channel_username
        else:
            return f"https://t.me/{channel_username}"

# Instance
forced_membership_manager = ForcedMembershipManager()
