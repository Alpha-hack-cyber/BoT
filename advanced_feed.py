"""
نظام Feed پیشرفته - Advanced Feed System
ارسال فیلم، صوت، فایل، و محتوای پیچیده
"""

import os
import asyncio
from typing import Optional, List
from datetime import datetime

class AdvancedFeed:
    """سیستم پیشرفته برای ارسال محتوای مختلف"""
    
    @staticmethod
    async def send_video(update, video_path: str, caption: str = None):
        """ارسال فیلم"""
        try:
            if os.path.exists(video_path):
                with open(video_path, 'rb') as video:
                    await update.message.reply_video(
                        video=video,
                        caption=caption,
                        supports_streaming=True
                    )
            else:
                await update.message.reply_text(f"❌ فایل ویدیو یافت نشد: {video_path}")
        except Exception as e:
            await update.message.reply_text(f"❌ خطا در ارسال ویدیو: {str(e)[:100]}")
    
    @staticmethod
    async def send_audio(update, audio_path: str, title: str = None, performer: str = None):
        """ارسال صوت"""
        try:
            if os.path.exists(audio_path):
                with open(audio_path, 'rb') as audio:
                    await update.message.reply_audio(
                        audio=audio,
                        title=title,
                        performer=performer
                    )
            else:
                await update.message.reply_text(f"❌ فایل صوتی یافت نشد: {audio_path}")
        except Exception as e:
            await update.message.reply_text(f"❌ خطا در ارسال صوت: {str(e)[:100]}")
    
    @staticmethod
    async def send_document(update, file_path: str, filename: str = None):
        """ارسال فایل"""
        try:
            if os.path.exists(file_path):
                with open(file_path, 'rb') as doc:
                    await update.message.reply_document(
                        document=doc,
                        filename=filename or os.path.basename(file_path)
                    )
            else:
                await update.message.reply_text(f"❌ فایل یافت نشد: {file_path}")
        except Exception as e:
            await update.message.reply_text(f"❌ خطا در ارسال فایل: {str(e)[:100]}")
    
    @staticmethod
    async def send_gallery(update, image_paths: List[str]):
        """ارسال گالری تصاویر"""
        try:
            if not image_paths:
                await update.message.reply_text("❌ هیچ تصویری انتخاب نشده!")
                return
            
            from telegram import InputMediaPhoto
            
            media_group = []
            for path in image_paths:
                if os.path.exists(path):
                    media_group.append(InputMediaPhoto(media=open(path, 'rb')))
            
            if media_group:
                await update.message._bot.send_media_group(
                    chat_id=update.effective_chat.id,
                    media=media_group
                )
            else:
                await update.message.reply_text("❌ هیچ تصویر معتبری یافت نشد")
        except Exception as e:
            await update.message.reply_text(f"❌ خطا در ارسال گالری: {str(e)[:100]}")
    
    @staticmethod
    async def send_complex_message(update, content_type: str, content_data: dict):
        """ارسال پیام پیچیده (متن + فایل + ...)"""
        try:
            if content_type == "text_video":
                await update.message.reply_text(content_data.get("text", ""))
                await asyncio.sleep(0.5)
                await AdvancedFeed.send_video(update, content_data.get("video_path"), content_data.get("caption"))
            
            elif content_type == "text_audio":
                await update.message.reply_text(content_data.get("text", ""))
                await asyncio.sleep(0.5)
                await AdvancedFeed.send_audio(update, content_data.get("audio_path"), content_data.get("title"))
            
            elif content_type == "gallery":
                await AdvancedFeed.send_gallery(update, content_data.get("image_paths", []))
            
            elif content_type == "document_list":
                for doc_info in content_data.get("documents", []):
                    await AdvancedFeed.send_document(update, doc_info.get("path"), doc_info.get("name"))
                    await asyncio.sleep(0.3)
        except Exception as e:
            await update.message.reply_text(f"❌ خطا در ارسال محتوای پیچیده: {str(e)[:100]}")
    
    @staticmethod
    async def send_grouped_content(update, content_list: List[dict]):
        """ارسال محتوای گروه‌بندی شده با تأخیر"""
        for i, content in enumerate(content_list):
            content_type = content.get("type", "text")
            
            if content_type == "text":
                await update.message.reply_text(content.get("value"))
            elif content_type == "video":
                await AdvancedFeed.send_video(update, content.get("path"), content.get("caption"))
            elif content_type == "audio":
                await AdvancedFeed.send_audio(update, content.get("path"), content.get("title"))
            elif content_type == "document":
                await AdvancedFeed.send_document(update, content.get("path"), content.get("name"))
            
            # تأخیر بین فایل‌ها
            if i < len(content_list) - 1:
                await asyncio.sleep(0.5)


# توابع کمکی
async def send_media(update, media_type: str, file_path: str, **kwargs):
    """ارسال محتوا - تابع کمکی"""
    if media_type == "video":
        await AdvancedFeed.send_video(update, file_path, kwargs.get("caption"))
    elif media_type == "audio":
        await AdvancedFeed.send_audio(update, file_path, kwargs.get("title"), kwargs.get("performer"))
    elif media_type == "document":
        await AdvancedFeed.send_document(update, file_path, kwargs.get("filename"))
