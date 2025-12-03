"""
أدوات الفارسية - Persian Utilities
التحقق من الفارسية والمعالجة الذكية للنصوص
"""

import re

def is_persian_text(text: str) -> bool:
    """التحقق من أن النص فارسي بشكل أساسي"""
    if not text:
        return False
    
    # الأحرف الفارسية
    persian_pattern = r'[\u0600-\u06FF]'
    # الأرقام
    digit_pattern = r'[\d]'
    # emojis
    emoji_pattern = r'[\U0001F600-\U0001F64F]|[\U0001F300-\U0001F5FF]|[\U0001F680-\U0001F6FF]|[\U0001F1E0-\U0001F1FF]'
    
    # عد الأحرف
    persian_chars = len(re.findall(persian_pattern, text))
    digits = len(re.findall(digit_pattern, text))
    emojis = len(re.findall(emoji_pattern, text))
    english_chars = len([c for c in text if c.isascii() and c.isalpha()])
    
    total_meaningful = persian_chars + digits + emojis
    
    # إذا كانت الفارسية > 70% من النص = فارسي
    if total_meaningful > 0:
        return (persian_chars / total_meaningful) > 0.7
    
    return False


def clean_persian_text(text: str) -> str:
    """تنظيف النص الفارسي"""
    if not text:
        return ""
    
    # إزالة المسافات الزائدة
    text = re.sub(r'\s+', ' ', text)
    # إزالة علامات ترقيم غير فارسية (اختياري)
    # text = re.sub(r'[^\u0600-\u06FF\d\s!?.،؟]', '', text)
    
    return text.strip()


def enforce_persian_response(response: str) -> str:
    """فرض الفارسية على الرد - إذا كان مخطوطة أو بهجة اجبره على الفارسية"""
    if not is_persian_text(response):
        # إذا كان النص ليس فارسياً بشكل كافي
        # تحقق مما إذا كان يحتوي على كلمات بالإنجليزية فقط
        if any(word in response.lower() for word in ['hello', 'hi', 'thank you', 'sorry', 'error']):
            # ترجم الردود الشائعة إلى الفارسية
            translations = {
                'hello': 'سلام',
                'hi': 'هی',
                'thank you': 'ممنون',
                'sorry': 'معذرت',
                'error': 'خطا',
            }
            for en, fa in translations.items():
                response = response.replace(en, fa)
    
    return response


def extract_persian_meaning(text: str) -> str:
    """استخراج المعنى الفارسي من النص المختلط"""
    # احتفظ بالأحرف الفارسية والأرقام والemojis فقط
    persian_pattern = r'[\u0600-\u06FF\d\s!?.،؟\U0001F300-\U0001F6FF]'
    return re.sub(r'[^' + persian_pattern[1:-1] + r']', '', text).strip()
