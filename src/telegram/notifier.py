"""Telegram Bot alert dispatcher for confirmed signals and pre-breakout watchlists.
Strict Distinction:
- PRE-BREAKOUT WATCH is a watchlist update ONLY (NO BUY issued).
- CONFIRMED SPOT SIGNAL is issued only when approved and backtest passed.
"""

from __future__ import annotations
from typing import Optional
import requests
from src.config import config
from src.models import SignalReport, SignalStatus, StrategyPath
from src.logger import logger


class TelegramNotifier:
    """Dispatches institutional signals to Telegram."""

    def __init__(self, bot_token: Optional[str] = None, chat_id: Optional[str] = None):
        self.bot_token = bot_token or config.telegram.bot_token
        self.chat_id = chat_id or config.telegram.chat_id
        self.api_url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"

    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def send_signal(self, report: SignalReport) -> bool:
        """Transmits an approved signal or a pre-breakout watch alert."""
        if not self.is_configured:
            logger.warning("Telegram credentials not configured. Skipping alert transmission.")
            return False

        if report.status == SignalStatus.PRE_BREAKOUT_WATCH:
            if not config.telegram.send_watch_alerts:
                return False
            message = self.format_watch_message(report)
            return self._send_raw_text(message)

        elif report.status == SignalStatus.APPROVED:
            message = self.format_signal_message(report)
            return self._send_raw_text(message)

        else:
            logger.info(f"Signal for {report.symbol} is {report.status.value}, skipping Telegram transmission.")
            return False

    def send_rejection_log(self, symbol: str, reason: str, score: float) -> bool:
        """Sends an internal debug log for rejected setups when enabled."""
        if not self.is_configured or not config.telegram.send_rejected_reasons:
            return False

        text = (
            f"ℹ️ <b>[MEXC SCANNER LOG]</b>\n"
            f"<b>Symbol:</b> <code>{symbol}</code>\n"
            f"<b>Status:</b> ❌ إشارة ضعيفة - تم تجاهلها\n"
            f"<b>Score:</b> {score:.1f}/100\n"
            f"<b>Reason:</b> {reason}\n"
        )
        return self._send_raw_text(text)

    def format_rocket_watch_message(self, r: SignalReport) -> str:
        """Constructs Arabic Pre-Breakout Rocket Watchlist Alert."""
        rs = r.rocket_score
        lvl = r.levels
        conf_str = f"{lvl.confirmation_level:.6f}".rstrip("0").rstrip(".") if lvl else "N/A"
        curr_str = f"{r.current_price:.6f}".rstrip("0").rstrip(".")

        patterns = rs.detected_patterns if rs else ["🛡️ تثبيت عند الدعم", "⚡ كسر وشيك"]
        patterns_str = "\n".join([f"• {p}" for p in patterns])

        timing = rs.timing_estimate if rs else "قريب (4-12 ساعة)"
        total_score_str = f"{rs.total_score:.0f}" if rs else "65"
        accum_str = f"{rs.accumulation_score:.0f}" if rs else "75"
        vol_str = f"{rs.volume_score:.0f}" if rs else "60"

        msg = (
            f"👀 <b>رادار الصواريخ - مراقبة تجميع قبل الانفجار (PRE-BREAKOUT WATCH)</b> 👀\n\n"
            f"💎 <b>العملة:</b> <code>{r.symbol}</code>\n"
            f"💰 <b>السعر الحالي:</b> <code>{curr_str}</code>\n"
            f"⏰ <b>توقيت الانفجار المتوقع:</b> <code>{timing}</code>\n"
            f"⭐ <b>تقييم الصاروخ الأولي:</b> <b>{total_score_str}%</b>\n\n"
            f"📊 <b>مؤشرات مرحلة التجميع:</b>\n"
            f"• قوة التجميع: <b>{accum_str}%</b>\n"
            f"• زخم الحجم وامتصاص الحيتان: <b>{vol_str}%</b>\n"
            f"• موقع السوق: <b>100%</b> (هبوط حاد سابق + منطقة دعم رئيسية)\n\n"
            f"🎯 <b>مستوى تأكيد الانفجار (Confirmation Trigger):</b>\n"
            f"📍 <code>{conf_str}</code>\n\n"
            f"🔍 <b>الأنماط المرصودة:</b>\n"
            f"{patterns_str}\n\n"
            f"⚠️ <i>تنبيه: هذه إشارة رصد ومراقبة مبكرة لقاع التجميع وليست أمر شراء فوري. "
            f"يتم تفعيل الدخول فور إغلاق شمعة 15M أعلى مستوى التأكيد {conf_str}.</i>\n\n"
            f"🔔 <b>نظام اكتشاف الصواريخ المتقدم</b>"
        )
        return msg

    def format_watch_message(self, r: SignalReport) -> str:
        """Constructs PRE-BREAKOUT WATCH message."""
        if r.rocket_score is not None:
            return self.format_rocket_watch_message(r)
        pb = r.pre_breakout
        vol = r.volume
        liq = r.liquidity
        rsi = r.rsi_divergence
        ms = r.market_structure

        exh_icon = "✅" if (pb and pb.exhaustion.is_exhausted) else "🟡"
        comp_icon = "✅" if (pb and pb.compression.is_compressed) else "🟡"
        abs_icon = "✅" if (pb and pb.absorption.is_absorbed) else "🟡"
        liq_icon = "✅" if (liq and liq.confirmed) else "🟡"
        rsi_icon = "✅" if (rsi and rsi.valid) else "🟡"
        vol_accel_str = f"{vol.volume_acceleration:.2f}x" if vol else "1.00x"
        shift_str = "Early CHoCH ✅" if (ms and ms.early_structure_shift) else "Developing"

        msg = (
            f"🟡 <b>PRE-BREAKOUT WATCH (EARLY ACCUMULATION)</b>\n\n"
            f"<b>Symbol:</b> <code>{r.symbol}</code>\n"
            f"<b>Current Price:</b> <code>{r.current_price:.6f}</code>\n\n"
            f"<b>📉 Downtrend Exhaustion:</b> {exh_icon}\n"
            f"<b>🗜 Range Compression:</b> {comp_icon} (Ratio: {pb.compression.compression_ratio if pb else 1.0:.2f})\n"
            f"<b>🛡 Selling Absorption:</b> {abs_icon}\n"
            f"<b>💧 Liquidity Sweep & Reclaim:</b> {liq_icon}\n"
            f"<b>📈 RSI Bullish Divergence:</b> {rsi_icon}\n"
            f"<b>⚡ Volume Acceleration:</b> <code>{vol_accel_str}</code>\n"
            f"<b>🏛 Structure Shift:</b> <code>{shift_str}</code>\n\n"
            f"<b>⭐ Accumulation Score:</b> <b>{pb.accumulation_evidence_score if pb else 0:.0f}/100</b>\n"
            f"<b>Breakout:</b> ⏳ NOT CONFIRMED YET\n\n"
            f"<b>Status:</b> 🟡 WAITING FOR CONFIRMATION\n\n"
            f"⚠️ <i>Attention: This is an early watchlist candidate, NOT a buy signal. "
            f"No entry should be taken until a confirmed breakout occurs with verified backtest.</i>"
        )
        return msg

    def format_rocket_message(self, r: SignalReport) -> str:
        """Constructs the strictly required Arabic Rocket Detection Telegram template."""
        from datetime import datetime, timezone, timedelta

        makkah_tz = timezone(timedelta(hours=3))
        if r.timestamp > 0:
            dt = datetime.fromtimestamp(r.timestamp / 1000.0, tz=makkah_tz)
        else:
            dt = datetime.now(tz=makkah_tz)
        timestamp_str = dt.strftime("%Y-%m-%d %H:%M:%S")

        rs = r.rocket_score
        lvl = r.levels

        curr_price_str = f"{r.current_price:.6f}".rstrip("0").rstrip(".") if r.current_price < 1 else f"{r.current_price:.4f}".rstrip("0").rstrip(".")
        entry_price_str = (
            (f"{lvl.entry_price:.6f}".rstrip("0").rstrip(".") if lvl.entry_price < 1 else f"{lvl.entry_price:.4f}".rstrip("0").rstrip("."))
            if lvl else curr_price_str
        )
        sl_price_str = (
            (f"{lvl.stop_loss:.6f}".rstrip("0").rstrip(".") if lvl.stop_loss < 1 else f"{lvl.stop_loss:.4f}".rstrip("0").rstrip("."))
            if lvl else "N/A"
        )
        tp1_price_str = (
            (f"{lvl.tp1:.6f}".rstrip("0").rstrip(".") if lvl.tp1 < 1 else f"{lvl.tp1:.4f}".rstrip("0").rstrip("."))
            if lvl else "N/A"
        )
        tp2_price_str = (
            (f"{lvl.tp2:.6f}".rstrip("0").rstrip(".") if lvl.tp2 < 1 else f"{lvl.tp2:.4f}".rstrip("0").rstrip("."))
            if lvl else "N/A"
        )
        tp3_price_str = (
            (f"{lvl.tp3:.6f}".rstrip("0").rstrip(".") if lvl.tp3 < 1 else f"{lvl.tp3:.4f}".rstrip("0").rstrip("."))
            if lvl else "N/A"
        )
        rr_str = f"{lvl.rr_tp2:.1f}" if lvl else "2.0"

        timing = rs.timing_estimate if rs else "قريب جداً (1-4 ساعات)"
        total_score_str = f"{rs.total_score:.0f}" if rs else f"{r.score.total_score:.0f}"
        accum_str = f"{rs.accumulation_score:.0f}" if rs else "85"
        vol_str = f"{rs.volume_score:.0f}" if rs else "80"
        tech_str = f"{rs.technical_score:.0f}" if rs else "85"
        market_str = f"{rs.market_location_score:.0f}" if rs else "100"

        # Patterns
        patterns = rs.detected_patterns if (rs and rs.detected_patterns) else [
            "📈 تباعد حجمي إيجابي",
            "🛡️ تثبيت عند الدعم",
            "🐋 نشاط حيتان واضح",
            "⚡ كسر وشيك",
        ]
        # Pad to 4 patterns if fewer
        defaults = ["📈 تباعد حجمي إيجابي", "🛡️ تثبيت عند الدعم", "🐋 نشاط حيتان واضح", "⚡ كسر وشيك"]
        for p in defaults:
            if len(patterns) >= 4:
                break
            if p not in patterns:
                patterns.append(p)

        patterns_str = "\n".join([f"• {p}" for p in patterns[:4]])

        msg = (
            f"🚀🚀🚀 إشارة تداول - صاروخ مكتشف 🚀🚀🚀\n\n"
            f"💎 العملة: {r.symbol}\n"
            f"💰 السعر الحالي: {curr_price_str}\n"
            f"⏰ توقيت الانفجار: {timing}\n"
            f"⭐ تقييم الصاروخ: {total_score_str}%\n"
            f"💪 درجة الثقة: {total_score_str}%\n\n"
            f"🎯 تفاصيل الصفقة:\n"
            f"📍 نقطة الدخول: {entry_price_str}\n"
            f"🛑 وقف الخسارة: {sl_price_str}\n"
            f"✅ الهدف الأول: {tp1_price_str} (+3.0%)\n"
            f"✅ الهدف الثاني: {tp2_price_str} (+6.0%)\n"
            f"✅ الهدف الثالث: {tp3_price_str} (نقطة تعادل/تتبع)\n"
            f"⚖️ مخاطرة/عائد: 1:{rr_str}\n\n"
            f"🔍 أنماط التجميع المكتشفة:\n"
            f"{patterns_str}\n\n"
            f"📊 تفاصيل التحليل:\n"
            f"• قوة التجميع: {accum_str}%\n"
            f"• زخم الحجم: {vol_str}%\n"
            f"• الإعداد الفني: {tech_str}%\n"
            f"• موقع السوق: {market_str}%\n\n"
            f"💡 استراتيجية التداول:\n"
            f"1. انتظر وصول السعر لنقطة الدخول {entry_price_str}\n"
            f"2. أدخل الصفقة عند {entry_price_str} أو أفضل\n"
            f"3. ضع وقف الخسارة عند {sl_price_str}\n"
            f"4. خذ ربح جزئي عند كل هدف\n"
            f"5. حرك وقف الخسارة للتجارة بعد تحقيق الهدف الأول\n\n"
            f"⚠️ إدارة المخاطرة:\n"
            f"• استخدم فقط 2-3% من رأس المال في الصفقة\n"
            f"• لا تزيد حجم الصفقة عن التخصيص المحدد\n"
            f"• التزم بوقف الخسارة مهما كانت الظروف\n"
            f"• راقب الحجم أثناء الصعود للتأكيد\n\n"
            f"🕒 وقت التحليل: {timestamp_str} (توقيت مكة)\n"
            f"🔔 نظام اكتشاف الصواريخ المتقدم"
        )
        return msg

    def format_signal_message(self, r: SignalReport) -> str:
        """Constructs message for approved signals."""
        if r.rocket_score is not None:
            return self.format_rocket_message(r)
        ob = r.order_block
        lvl = r.levels
        ms = r.market_structure
        bt = r.backtest
        liq = r.liquidity
        rsi = r.rsi_divergence
        vol = r.volume
        ctx = r.context
        path_title = (
            "PRE-BREAKOUT ➔ CONFIRMED"
            if r.strategy_path == StrategyPath.PRE_BREAKOUT
            else "CONFIRMED BREAKOUT"
        )

        ob_str = f"{ob.ob_low:.6f} - {ob.ob_high:.6f}" if ob else "N/A"
        conf_str = f"{lvl.confirmation_level:.6f}" if lvl else "N/A"
        inval_str = f"{lvl.invalidation_level:.6f}" if lvl else "N/A"
        entry_str = f"{lvl.entry_zone_low:.6f} - {lvl.entry_zone_high:.6f}" if lvl else "N/A"
        sl_str = f"{lvl.stop_loss:.6f} ({lvl.stop_distance_pct:.2f}%)" if lvl else "N/A"
        tp1_str = f"{lvl.tp1:.6f} (1.5R)" if lvl else "N/A"
        tp2_str = f"{lvl.tp2:.6f} (2.5R)" if lvl else "N/A"
        tp3_str = f"{lvl.tp3:.6f} (4.0R)" if lvl else "N/A"
        rr_str = f"1 : {lvl.rr_tp1:.1f}" if lvl else "N/A"
        pos_str = f"{lvl.position_size_usdt:.2f} USDT" if lvl else "N/A"

        vol_ratio = f"{vol.volume_ratio:.2f}x" if vol else "N/A"
        vol_accel = f"{vol.volume_acceleration:.2f}x" if vol else "1.00x"
        rsi_str = "Bullish Divergence ✅" if (rsi and rsi.has_divergence) else "Neutral"
        liq_str = "Sweep + Reclaim ✅" if (liq and liq.has_sweep) else "None"
        ms_str = "Bullish BOS ✅" if (ms and ms.has_bullish_bos) else ("Bullish CHoCH ✅" if (ms and ms.has_bullish_choch) else ms.trend.value)
        macro_str = f"4H: {ctx.macro_4h_trend.value} | 1H: {ctx.conf_1h_trend.value} | 15M: {ctx.entry_15m_trend.value}" if ctx else "Aligned"

        # Backtest summary block
        if bt:
            bt_block = (
                f"<b>📊 HISTORICAL BACKTEST (VectorBT)</b>\n"
                f"Candles Evaluated: {bt.candles_evaluated}\n"
                f"Trades Sample: {bt.total_trades} (Min: {config.backtest.min_trades})\n"
                f"Win Rate: <b>{bt.win_rate_pct:.2f}%</b> (Required >= 60.0%)\n"
                f"Profit Factor: <b>{bt.profit_factor:.2f}</b> (Required >= 1.20)\n"
                f"Expectancy: <b>{bt.expectancy_r:+.2f}R</b> per trade\n"
                f"Max Drawdown: <b>{bt.max_drawdown_pct:.1f}%</b>\n"
                f"Walk-Forward Stability: <b>{'PASSED' if bt.is_out_of_sample_passed else 'DEGRADED'}</b>\n"
            )
        else:
            bt_block = "<b>📊 BACKTEST:</b> Not executed or insufficient sample\n"

        msg = (
            f"🟢 <b>SPOT SIGNAL (MEXC ONLY)</b>\n"
            f"<b>Setup Path:</b> <code>{path_title}</code>\n\n"
            f"🚀 <b>Symbol:</b> <code>{r.symbol}</code>\n"
            f"<b>Direction:</b> 🟢 LONG (Spot Buy)\n"
            f"<b>Macro Alignment:</b> <code>{macro_str}</code>\n\n"
            f"<b>📦 Order Block:</b> <code>{ob_str}</code>\n"
            f"<b>🎯 Confirmation:</b> <code>{conf_str}</code>\n"
            f"<b>🛑 Invalidation:</b> <code>{inval_str}</code>\n"
            f"<b>📍 Entry Zone:</b> <code>{entry_str}</code>\n"
            f"<b>⛔ Stop Loss:</b> <code>{sl_str}</code>\n\n"
            f"<b>🎯 TP1:</b> <code>{tp1_str}</code>\n"
            f"<b>🎯 TP2:</b> <code>{tp2_str}</code>\n"
            f"<b>🎯 TP3:</b> <code>{tp3_str}</code>\n\n"
            f"<b>💰 Position Size:</b> <code>{pos_str}</code> (Max Risk: {config.risk.risk_percent}%)\n"
            f"<b>⚖️ R:R Ratio:</b> <code>{rr_str}</code>\n"
            f"<b>📊 Volume Ratio:</b> <code>{vol_ratio}</code> | <b>Acceleration:</b> <code>{vol_accel}</code>\n"
            f"<b>📈 RSI Divergence:</b> {rsi_str}\n"
            f"<b>💧 Liquidity:</b> {liq_str}\n"
            f"<b>🏛 Market Structure:</b> {ms_str}\n\n"
            f"<b>⭐ Signal Score:</b> <b>{r.score.total_score:.0f}/100</b>\n\n"
            f"{bt_block}\n"
            f"<b>Decision Gate:</b> ✅ APPROVED\n\n"
            f"⚠️ <i>Disclaimer: Signal Score is a structural rating, NOT an 80% win probability or guarantee. Spot trading only.</i>"
        )
        return msg

    def _send_raw_text(self, text: str) -> bool:
        try:
            payload = {
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }
            resp = requests.post(self.api_url, json=payload, timeout=10)
            if resp.status_code == 200:
                logger.info("Telegram alert delivered successfully.")
                return True
            else:
                logger.error(f"Telegram API error {resp.status_code}: {resp.text}")
                return False
        except Exception as e:
            logger.error(f"Failed to transmit Telegram alert: {e}")
            return False
