"""
سیستم مدیریت پایگاه داده - Database Manager
اتصال به PostgreSQL و API برای ذخیره و بازیابی داده‌های حقیقی
"""

import json
import os
from typing import Dict, List, Optional, Any
from datetime import datetime

class DatabaseManager:
    """مدیریت پایگاه داده و اتصالات خارجی"""
    
    def __init__(self, db_type: str = "json"):
        """
        db_type: 'json' (محلی) یا 'postgres' (PostgreSQL)
        """
        self.db_type = db_type
        self.data = self._load_database()
    
    def _load_database(self) -> Dict:
        """بارگذاری پایگاه داده"""
        if self.db_type == "json":
            if os.path.exists("database.json"):
                try:
                    with open("database.json", "r", encoding="utf-8") as f:
                        return json.load(f)
                except:
                    return {}
        return {}
    
    def _save_database(self):
        """ذخیره پایگاه داده"""
        if self.db_type == "json":
            try:
                with open("database.json", "w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"❌ خطا در ذخیره: {e}")
    
    def save_user_data(self, user_id: str, data: Dict):
        """ذخیره داده‌های کاربر"""
        user_id = str(user_id)
        if "users" not in self.data:
            self.data["users"] = {}
        
        self.data["users"][user_id] = {
            **data,
            "updated_at": datetime.now().isoformat()
        }
        self._save_database()
    
    def get_user_data(self, user_id: str) -> Optional[Dict]:
        """دریافت داده‌های کاربر"""
        user_id = str(user_id)
        if "users" not in self.data:
            return None
        return self.data["users"].get(user_id)
    
    def save_chat_data(self, chat_id: str, data: Dict):
        """ذخیره داده‌های گروه"""
        chat_id = str(chat_id)
        if "chats" not in self.data:
            self.data["chats"] = {}
        
        self.data["chats"][chat_id] = {
            **data,
            "updated_at": datetime.now().isoformat()
        }
        self._save_database()
    
    def get_chat_data(self, chat_id: str) -> Optional[Dict]:
        """دریافت داده‌های گروه"""
        chat_id = str(chat_id)
        if "chats" not in self.data:
            return None
        return self.data["chats"].get(chat_id)
    
    def save_stat(self, stat_name: str, value: Any):
        """ذخیره آماری"""
        if "stats" not in self.data:
            self.data["stats"] = {}
        
        self.data["stats"][stat_name] = {
            "value": value,
            "timestamp": datetime.now().isoformat()
        }
        self._save_database()
    
    def get_stat(self, stat_name: str) -> Optional[Any]:
        """دریافت آماری"""
        if "stats" not in self.data:
            return None
        stat = self.data["stats"].get(stat_name)
        return stat["value"] if stat else None
    
    def get_all_users(self) -> List[Dict]:
        """دریافت تمام کاربران"""
        if "users" not in self.data:
            return []
        return list(self.data["users"].values())
    
    def get_all_chats(self) -> List[Dict]:
        """دریافت تمام گروه‌ها"""
        if "chats" not in self.data:
            return []
        return list(self.data["chats"].values())
    
    def delete_user_data(self, user_id: str):
        """حذف داده‌های کاربر"""
        user_id = str(user_id)
        if "users" in self.data and user_id in self.data["users"]:
            del self.data["users"][user_id]
            self._save_database()
    
    def get_database_stats(self) -> Dict:
        """دریافت آمار پایگاه داده"""
        return {
            "total_users": len(self.data.get("users", {})),
            "total_chats": len(self.data.get("chats", {})),
            "total_stats": len(self.data.get("stats", {})),
            "database_type": self.db_type
        }


# مثیل عمومی از DatabaseManager
db_manager = DatabaseManager(db_type="json")


def save_user_info(user_id: str, name: str, username: str = None):
    """ذخیره اطلاعات کاربر"""
    db_manager.save_user_data(user_id, {
        "name": name,
        "username": username,
        "first_seen": datetime.now().isoformat()
    })


def get_user_info(user_id: str) -> Optional[Dict]:
    """دریافت اطلاعات کاربر"""
    return db_manager.get_user_data(user_id)


def track_message_count(user_id: str):
    """ردیابی تعداد پیام‌های کاربر"""
    user_data = db_manager.get_user_data(user_id)
    if user_data:
        user_data["message_count"] = user_data.get("message_count", 0) + 1
        db_manager.save_user_data(user_id, user_data)
