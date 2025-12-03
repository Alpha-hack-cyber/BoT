"""
نظام پیام‌های زمان‌بندی‌شده - Scul BOT v5.0 Pro
Scheduled Messages System
"""

from datetime import datetime, time, timedelta


class ScheduledMessage:

    def __init__(self,
                 msg_id,
                 chat_id,
                 text,
                 schedule_time,
                 repeat_type='once'):
        self.msg_id = msg_id
        self.chat_id = chat_id
        self.text = text
        self.schedule_time = schedule_time  # "HH:MM" یا datetime
        self.repeat_type = repeat_type  # once, daily, weekly
        self.created_at = datetime.now()
        self.last_sent = None
        self.active = True


class SchedulerManager:

    def __init__(self, chat_data):
        self.chat_data = chat_data
        if 'scheduled_messages' not in chat_data:
            chat_data['scheduled_messages'] = {}

    def add_scheduled_message(self,
                              text: str,
                              schedule_time: str,
                              repeat_type: str = 'once') -> tuple:
        """افزودن پیام زمان‌بندی‌شده"""
        msg_id = len(self.chat_data['scheduled_messages'])
        self.chat_data['scheduled_messages'][str(msg_id)] = {
            'text': text,
            'schedule_time': schedule_time,
            'repeat_type': repeat_type,
            'created_at': datetime.now().isoformat(),
            'last_sent': None,
            'active': True,
            'id': msg_id
        }
        return True, f"پیام #{msg_id} برای ساعت {schedule_time} برنامه‌ریزی شد"

    def get_scheduled_message(self, msg_id: str) -> dict:
        """دریافت پیام"""
        return self.chat_data['scheduled_messages'].get(str(msg_id), None)

    def delete_scheduled_message(self, msg_id: str) -> tuple:
        """حذف پیام"""
        if str(msg_id) in self.chat_data['scheduled_messages']:
            del self.chat_data['scheduled_messages'][str(msg_id)]
            return True, f"پیام #{msg_id} حذف شد"
        return False, "پیام یافت نشد"

    def get_all_scheduled_messages(self) -> list:
        """تمام پیام‌های برنامه‌ریزی‌شده"""
        return list(self.chat_data['scheduled_messages'].values())

    def get_active_scheduled_messages(self) -> list:
        """پیام‌های فعال"""
        return [
            msg for msg in self.chat_data['scheduled_messages'].values()
            if msg.get('active', True)
        ]

    def check_due_messages(self) -> list:
        """بررسی پیام‌های کناری"""
        current_time = datetime.now().strftime("%H:%M")
        due_messages = []

        for msg in self.get_active_scheduled_messages():
            if msg['schedule_time'] <= current_time:
                due_messages.append(msg)

        return due_messages

    def toggle_scheduled_message(self, msg_id: str) -> tuple:
        """فعال/غیرفعال کردن"""
        if str(msg_id) not in self.chat_data['scheduled_messages']:
            return False, "پیام یافت نشد"

        msg = self.chat_data['scheduled_messages'][str(msg_id)]
        msg['active'] = not msg['active']
        status = "فعال" if msg['active'] else "غیرفعال"
        return True, f"پیام #{msg_id} {status} شد"

    def update_last_sent(self, msg_id: str):
        """به‌روز‌رسانی آخرین ارسال"""
        if str(msg_id) in self.chat_data['scheduled_messages']:
            self.chat_data['scheduled_messages'][str(
                msg_id)]['last_sent'] = datetime.now().isoformat()
