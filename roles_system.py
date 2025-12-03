"""
نظام نقش‌های پیشرفته - Scul BOT v5.0 Pro
Advanced Roles System
"""

ROLES = {
    'مدیر_کل': {
        'name': 'مدیر کل',
        'emoji': '👑',
        'permissions': [
            'ban', 'unban', 'warn', 'mute', 'unmute', 'kick', 
            'promote', 'demote', 'delete', 'lock', 'unlock',
            'pin', 'unpin', 'manage_filters', 'manage_roles',
            'manage_faq', 'manage_scheduled', 'view_stats'
        ]
    },
    'مدیر_محتوا': {
        'name': 'مدیر محتوا',
        'emoji': '📝',
        'permissions': [
            'delete', 'lock', 'unlock', 'manage_filters',
            'manage_faq', 'view_stats'
        ]
    },
    'مدیر_اعضا': {
        'name': 'مدیر اعضا',
        'emoji': '👥',
        'permissions': [
            'ban', 'unban', 'warn', 'mute', 'unmute', 'kick',
            'promote', 'demote', 'view_stats'
        ]
    },
    'ادمین': {
        'name': 'ادمین',
        'emoji': '⚙️',
        'permissions': [
            'ban', 'unban', 'warn', 'mute', 'kick', 'delete'
        ]
    }
}

class RoleManager:
    def __init__(self, chat_data):
        self.chat_data = chat_data
        if 'roles' not in chat_data:
            chat_data['roles'] = {}
        if 'user_roles' not in chat_data:
            chat_data['user_roles'] = {}
    
    def assign_role(self, user_id: str, role: str):
        """نقش اختصاص دهید به کاربر"""
        if role not in ROLES:
            return False, f"نقش '{role}' موجود نیست"
        self.chat_data['user_roles'][str(user_id)] = role
        return True, f"نقش {ROLES[role]['name']} به کاربر اختصاص داده شد"
    
    def get_role(self, user_id: str) -> str:
        """دریافت نقش کاربر"""
        return self.chat_data['user_roles'].get(str(user_id), 'عضو')
    
    def has_permission(self, user_id: str, permission: str) -> bool:
        """بررسی اجازه"""
        role = self.get_role(user_id)
        if role not in ROLES:
            return False
        return permission in ROLES[role]['permissions']
    
    def get_all_users_with_role(self, role: str) -> list:
        """تمام کاربران با نقش معین"""
        return [uid for uid, r in self.chat_data['user_roles'].items() if r == role]
    
    def remove_role(self, user_id: str):
        """حذف نقش"""
        if str(user_id) in self.chat_data['user_roles']:
            del self.chat_data['user_roles'][str(user_id)]
            return True
        return False

def get_role_info(role: str):
    """اطلاعات نقش"""
    return ROLES.get(role, None)
