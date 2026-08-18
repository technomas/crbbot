"""
==============================================================================
Crypto Signal Bot - Telegram Sender
==============================================================================
إرسال الرسائل عبر Telegram Bot API باستخدام HTTP مباشرة

لماذا HTTP مباشرة بدلاً من python-telegram-bot؟
- البوت يعمل عبر GitHub Actions (مهام مجدولة) وليس عملية طويلة
- نحتاج فقط إرسال الرسائل، وليس استقبالها
- أبسط وأسرع وأقل اعتماديات

الاستخدام:
    sender = TelegramSender()
    sender.send_signal(result)
==============================================================================
"""

import os
import time
import requests
import logging
from typing import Optional, List

from strategy.scoring import SignalResult
from .formatter import SignalFormatter

logger = logging.getLogger(__name__)


class TelegramSenderError(Exception):
    """خطأ في إرسال Telegram"""
    pass


class TelegramSender:
    """
    مرسل رسائل Telegram
    
    الاستخدام:
        sender = TelegramSender()
        
        # اختبار الاتصال
        if sender.test_connection():
            sender.send_signal(result)
    """
    
    BASE_URL = "https://api.telegram.org"
    
    def __init__(
        self,
        bot_token: Optional[str] = None,
        chat_id: Optional[str] = None,
        formatter: Optional[SignalFormatter] = None,
        timeout: int = 30,
        max_retries: int = 3,
        delay_between_messages: float = 1.0,
    ):
        """
        تهيئة المرسل
        
        Args:
            bot_token: توكن البوت (من @BotFather). إذا None، يقرأ من البيئة
            chat_id: معرف القناة/المجموعة. إذا None، يقرأ من البيئة
            formatter: منسق الرسائل
            timeout: مهلة الطلب بالثواني
            max_retries: عدد المحاولات
            delay_between_messages: تأخير بين الرسائل (لتجنب Rate Limit)
        """
        self.bot_token = bot_token or os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")
        self.formatter = formatter or SignalFormatter()
        self.timeout = timeout
        self.max_retries = max_retries
        self.delay = delay_between_messages
        
        if not self.bot_token:
            logger.warning("⚠️ TELEGRAM_BOT_TOKEN not set")
        
        if not self.chat_id:
            logger.warning("⚠️ TELEGRAM_CHAT_ID not set")
        
        logger.info("📱 TelegramSender initialized")
    
    @property
    def is_configured(self) -> bool:
        """هل المرسل مهيأ بشكل صحيح؟"""
        return bool(self.bot_token and self.chat_id)
    
    @property
    def _api_url(self) -> str:
        return f"{self.BASE_URL}/bot{self.bot_token}"
    
    # ─────────────────────────────────────────────────────────────────────
    # Low-level API
    # ─────────────────────────────────────────────────────────────────────
    
    def _call_api(
        self,
        method: str,
        payload: dict,
    ) -> dict:
        """
        استدعاء Telegram API
        
        Args:
            method: اسم الدالة (sendMessage, getMe, ...)
            payload: البيانات
        
        Returns:
            استجابة API
        
        Raises:
            TelegramSenderError: في حالة الفشل
        """
        if not self.bot_token:
            raise TelegramSenderError("TELEGRAM_BOT_TOKEN not configured")
        
        url = f"{self._api_url}/{method}"
        last_error = None
        
        for attempt in range(self.max_retries):
            try:
                response = requests.post(
                    url,
                    json=payload,
                    timeout=self.timeout,
                )
                
                data = response.json()
                
                if response.status_code == 200 and data.get("ok"):
                    return data
                
                # خطأ من Telegram
                error_desc = data.get("description", f"HTTP {response.status_code}")
                
                # Rate Limit (429)
                if response.status_code == 429:
                    retry_after = data.get("parameters", {}).get("retry_after", 5)
                    logger.warning(f"⏰ Telegram rate limit. Waiting {retry_after}s")
                    time.sleep(retry_after)
                    continue
                
                raise TelegramSenderError(f"Telegram API error: {error_desc}")
            
            except requests.exceptions.RequestException as e:
                last_error = str(e)
                logger.warning(f"⚠️ Request error (attempt {attempt + 1}): {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** (attempt + 1))
        
        raise TelegramSenderError(f"Failed after {self.max_retries} attempts: {last_error}")
    
    def send_message(
        self,
        text: str,
        parse_mode: str = "HTML",
        disable_notification: bool = False,
        chat_id: Optional[str] = None,
    ) -> bool:
        """
        إرسال رسالة نصية
        
        Args:
            text: نص الرسالة (HTML)
            parse_mode: HTML أو MarkdownV2
            disable_notification: إرسال بدون صوت
            chat_id: معرف بديل (اختياري)
        
        Returns:
            True إذا نجح الإرسال
        """
        target_chat = chat_id or self.chat_id
        
        if not target_chat:
            raise TelegramSenderError("TELEGRAM_CHAT_ID not configured")
        
        # تقسيم الرسائل الطويلة
        parts = self.formatter.split_message(text)
        
        for i, part in enumerate(parts):
            payload = {
                "chat_id": target_chat,
                "text": part,
                "parse_mode": parse_mode,
                "disable_web_page_preview": True,
                "disable_notification": disable_notification,
            }
            
            self._call_api("sendMessage", payload)
            
            # تأخير بين الأجزاء
            if i < len(parts) - 1:
                time.sleep(self.delay)
        
        logger.info(f"📤 Message sent to {target_chat} ({len(parts)} part(s))")
        return True
    
    # ─────────────────────────────────────────────────────────────────────
    # High-level Methods
    # ─────────────────────────────────────────────────────────────────────
    
    def send_signal(self, result: SignalResult) -> bool:
        """إرسال إشارة كاملة"""
        message = self.formatter.format_signal(result)
        return self.send_message(message)
    
    def send_watchlist(self, result: SignalResult) -> bool:
        """إرسال إشارة مراقبة"""
        message = self.formatter.format_watchlist(result)
        return self.send_message(message)
    
    def send_no_trade(self, symbol: str, score: float, reason: str = "") -> bool:
        """إرسال NO TRADE"""
        message = self.formatter.format_no_trade(symbol, score, reason)
        return self.send_message(message)
    
    def send_error(self, symbol: str, error: str) -> bool:
        """إرسال رسالة خطأ"""
        message = self.formatter.format_error(symbol, error)
        return self.send_message(message)
    
    def send_daily_summary(self, results: List[SignalResult]) -> bool:
        """إرسال ملخص يومي"""
        message = self.formatter.format_daily_summary(results)
        return self.send_message(message)
    
    def send_test(self) -> bool:
        """إرسال رسالة اختبار"""
        message = self.formatter.format_test()
        return self.send_message(message)
    
    # ─────────────────────────────────────────────────────────────────────
    # Diagnostics
    # ─────────────────────────────────────────────────────────────────────
    
    def test_connection(self) -> bool:
        """
        اختبار الاتصال بالـ Bot API
        
        Returns:
            True إذا نجح الاتصال
        """
        if not self.bot_token:
            logger.error("❌ TELEGRAM_BOT_TOKEN not set")
            return False
        
        try:
            data = self._call_api("getMe", {})
            bot_info = data.get("result", {})
            logger.info(f"✅ Connected as @{bot_info.get('username', 'unknown')}")
            return True
        except Exception as e:
            logger.error(f"❌ Connection failed: {e}")
            return False
    
    def get_chat_info(self) -> Optional[dict]:
        """جلب معلومات القناة/المجموعة"""
        if not self.chat_id:
            return None
        
        try:
            data = self._call_api("getChat", {"chat_id": self.chat_id})
            return data.get("result")
        except Exception as e:
            logger.error(f"❌ Failed to get chat info: {e}")
            return None


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 70)
    print("📱 Telegram Sender - Test")
    print("=" * 70)
    
    sender = TelegramSender()
    
    if not sender.is_configured:
        print("\n⚠️ Telegram not configured!")
        print("   Set environment variables:")
        print("   - TELEGRAM_BOT_TOKEN")
        print("   - TELEGRAM_CHAT_ID")
        print("\n💡 To get a token:")
        print("   1. Open Telegram and search @BotFather")
        print("   2. Send /newbot and follow instructions")
        print("   3. Copy the token")
        print("   4. For chat_id: add bot to channel, send a message,")
        print("      then visit: https://api.telegram.org/bot<TOKEN>/getUpdates")
    else:
        print("\n✅ Telegram is configured")
        
        # اختبار الاتصال
        if sender.test_connection():
            print("✅ Connection successful!")
            
            # إرسال رسالة اختبار (اختياري - أزل التعليق للتجربة)
            # sender.send_test()
            # print("✅ Test message sent!")
        else:
            print("❌ Connection failed!")
    
    print("\n" + "=" * 70)
