"""
نظام حافظة المحادثات - Conversation Memory System ENHANCED
يحفظ السياق الكامل والحوار لكل مجموعة/مستخدم لتوفير ردود أفضل
"""

import json
import os
from typing import List, Dict, Optional
from datetime import datetime

MEMORY_FILE = "conversation_memory.json"
MAX_HISTORY = 15  # آخر 15 رسائل (بدل 10)
MAX_CONTEXT_MESSAGES = 8  # استخدام آخر 8 رسائل في السياق (بدل 5)
MAX_CHARS_PER_MESSAGE = 500  # زيادة من 200 إلى 500 (لا تقطع الرسائل كثيرا)


class ConversationMemory:
    """إدارة ذاكرة المحادثات لكل مجموعة - نسخة محسّنة"""
    
    def __init__(self):
        self.data = self._load_memory()
    
    def _load_memory(self) -> Dict:
        """تحميل ذاكرة المحادثات من JSON - مع معالجة الأخطاء الأفضل"""
        if os.path.exists(MEMORY_FILE):
            try:
                with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"❌ خطأ في تحميل الذاكرة: {e}")
                return {}
        return {}
    
    def _save_memory(self):
        """حفظ ذاكرة المحادثات إلى JSON - مع backup"""
        try:
            # Backup قديم
            if os.path.exists(MEMORY_FILE):
                try:
                    os.rename(MEMORY_FILE, MEMORY_FILE + ".bak")
                except:
                    pass
            
            with open(MEMORY_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"❌ خطأ في حفظ الذاكرة: {e}")
    
    def get_chat_memory(self, chat_id: str) -> Dict:
        """الحصول على ذاكرة مجموعة معينة"""
        chat_id = str(chat_id)
        if chat_id not in self.data:
            self.data[chat_id] = {
                "history": [],
                "context": "",
                "created_at": datetime.now().isoformat()
            }
        return self.data[chat_id]
    
    def add_message(self, chat_id: str, role: str, content: str):
        """إضافة رسالة للتاريخ - محسّنة"""
        chat_id = str(chat_id)
        memory = self.get_chat_memory(chat_id)
        
        if not content or not content.strip():
            return
        
        # إضافة الرسالة مع الحفاظ على طولها الكامل
        memory["history"].append({
            "role": role,
            "content": content[:MAX_CHARS_PER_MESSAGE],
            "timestamp": datetime.now().isoformat()
        })
        
        # الحفاظ على آخر MAX_HISTORY رسائل فقط
        if len(memory["history"]) > MAX_HISTORY:
            memory["history"] = memory["history"][-MAX_HISTORY:]
        
        memory["updated_at"] = datetime.now().isoformat()
        self._save_memory()
    
    def get_context(self, chat_id: str) -> str:
        """الحصول على السياق (التاريخ) الكامل للمحادثة - محسّن"""
        chat_id = str(chat_id)
        memory = self.get_chat_memory(chat_id)
        
        if not memory["history"] or len(memory["history"]) < 2:
            return ""
        
        # بناء السياق من آخر MAX_CONTEXT_MESSAGES رسائل
        context_lines = []
        messages_to_show = memory["history"][-MAX_CONTEXT_MESSAGES:]
        
        for msg in messages_to_show:
            role_name = "🤖 من (اسکال)" if msg["role"] == "assistant" else "👤 کاربر"
            content = msg["content"].replace("\n", " ")[:300]  # تجنب الأسطر الطويلة جدا
            context_lines.append(f"{role_name}: {content}")
        
        context = "\n".join(context_lines)
        return context if context.strip() else ""
    
    def get_full_history(self, chat_id: str) -> List[Dict]:
        """الحصول على التاريخ الكامل بدون تعديل"""
        chat_id = str(chat_id)
        memory = self.get_chat_memory(chat_id)
        return memory["history"]
    
    def clear_chat_memory(self, chat_id: str):
        """مسح ذاكرة المجموعة"""
        chat_id = str(chat_id)
        if chat_id in self.data:
            self.data[chat_id] = {
                "history": [],
                "context": "",
                "created_at": datetime.now().isoformat()
            }
            self._save_memory()
    
    def get_stats(self, chat_id: str) -> Dict:
        """الحصول على إحصائيات الذاكرة"""
        chat_id = str(chat_id)
        memory = self.get_chat_memory(chat_id)
        
        return {
            "total_messages": len(memory["history"]),
            "total_chats": len(self.data),
            "created_at": memory.get("created_at", ""),
            "updated_at": memory.get("updated_at", "")
        }


# مثيل عام من ConversationMemory
memory_manager = ConversationMemory()


def get_conversation_context(chat_id: str) -> str:
    """دالة مساعدة للحصول على السياق"""
    return memory_manager.get_context(chat_id)


def add_to_memory(chat_id: str, role: str, content: str):
    """دالة مساعدة لإضافة رسالة للذاكرة"""
    memory_manager.add_message(chat_id, role, content)


def clear_memory(chat_id: str):
    """دالة مساعدة لمسح الذاكرة"""
    memory_manager.clear_chat_memory(chat_id)


def get_full_conversation(chat_id: str) -> List[Dict]:
    """الحصول على المحادثة الكاملة"""
    return memory_manager.get_full_history(chat_id)
