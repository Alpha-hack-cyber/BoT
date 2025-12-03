"""
نظام سوالات متداول - Scul BOT v5.0 Pro
FAQ System
"""

class FAQManager:
    def __init__(self, chat_data):
        self.chat_data = chat_data
        if 'faq' not in chat_data:
            chat_data['faq'] = {}
    
    def add_faq(self, question: str, answer: str) -> tuple:
        """افزودن سوال و جواب"""
        faq_id = len(self.chat_data['faq'])
        self.chat_data['faq'][str(faq_id)] = {
            'question': question,
            'answer': answer,
            'id': faq_id
        }
        return True, f"سوال #{faq_id} ثبت شد"
    
    def get_faq(self, faq_id: str) -> dict:
        """دریافت یک سوال"""
        return self.chat_data['faq'].get(str(faq_id), None)
    
    def delete_faq(self, faq_id: str) -> tuple:
        """حذف سوال"""
        if str(faq_id) in self.chat_data['faq']:
            del self.chat_data['faq'][str(faq_id)]
            return True, f"سوال #{faq_id} حذف شد"
        return False, "سوال یافت نشد"
    
    def get_all_faqs(self) -> list:
        """تمام سوالات"""
        return list(self.chat_data['faq'].values())
    
    def search_faq(self, keyword: str) -> list:
        """جستجو در سوالات"""
        results = []
        for faq in self.chat_data['faq'].values():
            if keyword.lower() in faq['question'].lower():
                results.append(faq)
        return results
    
    def update_faq(self, faq_id: str, question: str = None, answer: str = None) -> tuple:
        """ویرایش سوال"""
        if str(faq_id) not in self.chat_data['faq']:
            return False, "سوال یافت نشد"
        
        if question:
            self.chat_data['faq'][str(faq_id)]['question'] = question
        if answer:
            self.chat_data['faq'][str(faq_id)]['answer'] = answer
        
        return True, f"سوال #{faq_id} به‌روز شد"
