"""
==============================================================================
Crypto Signal Bot - Signal Storage & Cooldown
==============================================================================
تخزين الإشارات في SQLite + إدارة الـ Cooldown

الميزات:
- حفظ جميع الإشارات (حتى المرفوضة) للسجل والتقييم
- تتبع حالة الإشارة (PENDING / WIN / LOSS)
- Cooldown لمنع تكرار الإشارات
- إحصائيات الأداء

ملاحظة: على GitHub Actions، سيتم حفظ data/state/ عبر actions/cache
==============================================================================
"""

import os
import sqlite3
import json
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List, Dict, Optional

from strategy.scoring import SignalResult, SignalDecision

logger = logging.getLogger(__name__)


class SignalStore:
    """
    مخزن الإشارات (SQLite)
    
    الاستخدام:
        store = SignalStore()
        store.save_signal(result, sent=True)
        history = store.get_history("BTCUSDT")
    """
    
    def __init__(self, db_path: str = "data/state/signals.db"):
        """
        Args:
            db_path: مسار قاعدة البيانات
        """
        self.db_path = db_path
        
        # إنشاء المجلد
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        
        # إنشاء الجداول
        self._init_db()
        
        logger.info(f"💾 SignalStore initialized at {db_path}")
    
    def _connect(self) -> sqlite3.Connection:
        """إنشاء اتصال"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    def _init_db(self) -> None:
        """إنشاء الجداول"""
        conn = self._connect()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    score REAL,
                    decision TEXT,
                    market_regime TEXT,
                    entry_price REAL,
                    stop_loss REAL,
                    tp1 REAL,
                    tp2 REAL,
                    tp3 REAL,
                    rr_tp2 REAL,
                    status TEXT DEFAULT 'PENDING',
                    sent INTEGER DEFAULT 0,
                    reasons TEXT,
                    created_at TEXT
                )
            """)
            
            # فهرس على symbol للبحث السريع
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_symbol 
                ON signals(symbol)
            """)
            
            conn.commit()
        finally:
            conn.close()
    
    def save_signal(self, result: SignalResult, sent: bool = False) -> int:
        """
        حفظ إشارة
        
        Args:
            result: نتيجة التقييم
            sent: هل تم إرسالها لـ Telegram؟
        
        Returns:
            id السجل
        """
        conn = self._connect()
        try:
            cursor = conn.execute("""
                INSERT INTO signals (
                    timestamp, symbol, score, decision, market_regime,
                    entry_price, stop_loss, tp1, tp2, tp3, rr_tp2,
                    status, sent, reasons, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                result.timestamp.isoformat(),
                result.symbol,
                result.total_score,
                result.decision.value,
                result.market_regime.value if result.market_regime else None,
                result.entry_price,
                result.stop_loss,
                result.take_profit_1,
                result.take_profit_2,
                result.take_profit_3,
                result.risk_reward_tp2,
                "PENDING",
                1 if sent else 0,
                json.dumps(result.reasons[:10]),
                datetime.now(timezone.utc).isoformat(),
            ))
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()
    
    def mark_sent(self, symbol: str) -> None:
        """تعليم آخر إشارة للعملة كـ مُرسلة"""
        conn = self._connect()
        try:
            conn.execute("""
                UPDATE signals SET sent = 1
                WHERE id = (
                    SELECT id FROM signals 
                    WHERE symbol = ? 
                    ORDER BY id DESC LIMIT 1
                )
            """, (symbol,))
            conn.commit()
        finally:
            conn.close()
    
    def get_last_sent(self, symbol: str) -> Optional[Dict]:
        """جلب آخر إشارة مُرسلة لعملة"""
        conn = self._connect()
        try:
            row = conn.execute("""
                SELECT * FROM signals 
                WHERE symbol = ? AND sent = 1
                ORDER BY id DESC LIMIT 1
            """, (symbol,)).fetchone()
            
            return dict(row) if row else None
        finally:
            conn.close()
    
    def get_history(self, symbol: Optional[str] = None, limit: int = 50) -> List[Dict]:
        """جلب سجل الإشارات"""
        conn = self._connect()
        try:
            if symbol:
                rows = conn.execute("""
                    SELECT * FROM signals WHERE symbol = ?
                    ORDER BY id DESC LIMIT ?
                """, (symbol, limit)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT * FROM signals ORDER BY id DESC LIMIT ?
                """, (limit,)).fetchall()
            
            return [dict(r) for r in rows]
        finally:
            conn.close()
    
    def get_stats(self) -> Dict:
        """إحصائيات عامة"""
        conn = self._connect()
        try:
            total = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
            sent = conn.execute("SELECT COUNT(*) FROM signals WHERE sent=1").fetchone()[0]
            buys = conn.execute(
                "SELECT COUNT(*) FROM signals WHERE decision IN ('BUY','STRONG_BUY','VERY_STRONG_BUY')"
            ).fetchone()[0]
            
            return {
                "total_signals": total,
                "sent_signals": sent,
                "buy_signals": buys,
            }
        finally:
            conn.close()


class CooldownManager:
    """
    مدير الـ Cooldown
    
    القواعد:
    - لا إرسال إشارة لنفس العملة خلال cooldown_hours (12h)
    - بعد خسارة، لا إرسال خلال cooldown_after_loss_hours (24h)
    """
    
    def __init__(
        self,
        store: SignalStore,
        cooldown_hours: int = 12,
        cooldown_after_loss_hours: int = 24,
    ):
        self.store = store
        self.cooldown_hours = cooldown_hours
        self.cooldown_after_loss_hours = cooldown_after_loss_hours
    
    def can_send(self, symbol: str) -> Tuple[bool, str]:
        """
        فحص إمكانية الإرسال
        
        Returns:
            (can_send, reason)
        """
        last = self.store.get_last_sent(symbol)
        
        if not last:
            return True, "No previous signal"
        
        # حساب الوقت المنقضي
        try:
            last_time = datetime.fromisoformat(last["timestamp"])
            
            # التعامل مع timezone
            if last_time.tzinfo is None:
                last_time = last_time.replace(tzinfo=timezone.utc)
            
            elapsed = datetime.now(timezone.utc) - last_time
        except Exception:
            return True, "Cannot parse last time"
        
        # فحص الخسارة
        if last["status"] == "LOSS":
            if elapsed < timedelta(hours=self.cooldown_after_loss_hours):
                return False, f"Loss cooldown ({self.cooldown_after_loss_hours}h)"
        
        # فحص الـ Cooldown العادي
        if elapsed < timedelta(hours=self.cooldown_hours):
            remaining = self.cooldown_hours - (elapsed.total_seconds() / 3600)
            return False, f"Cooldown active ({remaining:.1f}h remaining)"
        
        return True, "Cooldown expired"
    
    def record(self, symbol: str) -> None:
        """تسجيل إرسال إشارة (يتم عبر mark_sent)"""
        self.store.mark_sent(symbol)


# استيراد Tuple
from typing import Tuple


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 70)
    print("💾 Signal Storage - Test")
    print("=" * 70)
    
    store = SignalStore()
    cooldown = CooldownManager(store)
    
    # إنشاء إشارة وهمية
    from strategy.scoring import MarketData, ScoringEngine
    
    test_data = MarketData(
        symbol="TESTUSDT",
        current_price=100.0,
        open_24h=98.0,
        high_24h=101.0,
        low_24h=97.0,
        volume_24h=1000.0,
        quote_volume_24h=100_000_000.0,
    )
    
    engine = ScoringEngine()
    result = engine.evaluate_signal(test_data)
    
    # حفظ
    signal_id = store.save_signal(result, sent=False)
    print(f"\n✅ Saved signal id={signal_id}")
    
    # فحص cooldown (لا يوجد سابق → مسموح)
    can, reason = cooldown.can_send("TESTUSDT")
    print(f"✅ Can send (no previous): {can} ({reason})")
    
    # تعليم كمرسلة
    store.mark_sent("TESTUSDT")
    
    # فحص cooldown الآن (يوجد سابق → مرفوض)
    can, reason = cooldown.can_send("TESTUSDT")
    print(f"⏰ Can send (after send): {can} ({reason})")
    
    # إحصائيات
    stats = store.get_stats()
    print(f"\n📊 Stats: {stats}")
    
    print("\n" + "=" * 70)
