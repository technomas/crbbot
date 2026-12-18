"""تسليم تنبيهات Telegram: نص بسيط، أخطاء مُصنّفة، بلا تسريب بيانات اعتماد."""
from __future__ import annotations

import logging
import math
import random
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests

from src import STRATEGY_VERSION, __version__
from src.scoring import SignalDecision

log = logging.getLogger(__name__)

MAX_MESSAGE_UNITS = 4096
MAX_PARTS = 4
_TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{20,}")


def _redact(text: Any) -> str:
    """إزالة أي شكل توكن من نص السجل."""
    return _TOKEN_RE.sub("***REDACTED***", str(text))


def _units(text: str) -> int:
    """Telegram يحدّ الرسالة بوحدات UTF-16 لا بعدد الأحرف."""
    return len(text.encode("utf-16-le")) // 2


def _num(value: Any, default: float = 0.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def _split_message(text: str) -> List[str]:
    """تقسيم على حدود الأسطر مع سقف لعدد الأجزاء."""
    if _units(text) <= MAX_MESSAGE_UNITS:
        return [text]
    safe = MAX_MESSAGE_UNITS - 8
    parts: List[str] = []
    current = ""
    for line in text.split("\n"):
        candidate = f"{current}\n{line}" if current else line
        if _units(candidate) <= safe:
            current = candidate
            continue
        if current:
            parts.append(current)
        while _units(line) > safe:
            parts.append(line[:safe])
            line = line[safe:]
        current = line
    if current:
        parts.append(current)
    if len(parts) > MAX_PARTS:
        parts = parts[:MAX_PARTS]
        parts[-1] = parts[-1][: safe - 40] + "\n[تم اقتطاع بقية الرسالة]"
    return parts


def format_signal_message(
    decision: SignalDecision,
    feat: Dict[str, Any],
    liquidity: Optional[Dict[str, float]],
    pair: Any,
) -> str:
    """رسالة نصية بسيطة تُظهر المخاطرة صراحةً ولا تعرض أهدافًا وهمية."""
    entry = _num(decision.entry_price)
    stop = _num(decision.invalidation_price)
    score = decision.score
    atr_pct = _num(feat.get("atr_pct"))

    risk_pct = (entry - stop) / entry * 100.0 if entry > 0 and stop > 0 else 0.0

    volume = _num(getattr(pair, "volume_24h_usd", feat.get("volume_24h_usd", 0.0)))
    candle_close = feat.get("signal_candle_close_utc", "غير متاح")

    lines = [
        "MEXC Spot - إعداد تداول (قراءة فقط)",
        "--------------------------------",
        f"الرمز: {decision.symbol}",
        f"النوع: {decision.action} | الحالة: {decision.state}",
        f"إغلاق شمعة الإشارة: {candle_close}",
        f"وقت التقرير: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"المحرك: {__version__} | الاستراتيجية: {STRATEGY_VERSION}",
        f"حجم 24 ساعة: ${volume:,.0f}",
        "",
        "السعر والمخاطرة",
        "--------------------------------",
        f"سعر الإشارة (إغلاق): {entry:.8f}",
        f"وقف الخسارة: {stop:.8f}",
        f"مسافة الوقف: {risk_pct:.2f}% من سعر الدخول",
        f"ATR على 1 ساعة: {atr_pct:.2f}% من السعر",
    ]

    if risk_pct > 0:
        lines.append(
            f"هدف 2R يعني +{2 * risk_pct:.2f}% | هدف 3R يعني +{3 * risk_pct:.2f}%"
        )

    real_targets = {
        k: v for k, v in (decision.targets or {}).items()
        if not str(k).startswith("scenario_")
    }
    if real_targets:
        lines += ["", "أهداف محسوبة (ليست توقعات)", "--------------------------------"]
        for name, value in real_targets.items():
            v = _num(value)
            upside = (v / entry - 1) * 100.0 if entry > 0 else 0.0
            lines.append(f"{name}: {v:.8f}  ({upside:+.2f}%)")

    lines += ["", "التقييم", "--------------------------------"]
    if score is not None:
        lines.append(f"الدرجة النهائية: {score.final:.1f}/100")
        lines.append(
            f"البنية {score.structure:.0f} | التراكم {score.accumulation:.0f} | "
            f"الحجم {score.volume:.0f} | الاختراق {score.breakout:.0f}"
        )
        lines.append(
            f"القوة النسبية {score.relative_strength:.0f} | السيولة {score.liquidity:.0f} | "
            f"هامش الصعود {score.headroom:.0f} | العقوبات {score.penalties:.1f}"
        )
    else:
        lines.append("لا يوجد تقييم.")
    lines.append("الدرجة تصنيف ترتيبية وليست احتمال ربح.")

    lines += ["", "السيولة", "--------------------------------"]
    if liquidity:
        lines += [
            f"فارق السعر: {_num(liquidity.get('spread_pct')):.4f}%",
            f"عمق الشراء 1%: ${_num(liquidity.get('bid_depth_1pct_usd')):,.0f}",
            f"عمق البيع 1%: ${_num(liquidity.get('ask_depth_1pct_usd')):,.0f}",
            f"الانزلاق المقدر: {_num(liquidity.get('est_slippage_pct')):.4f}%",
        ]
    else:
        lines.append("تحذير: دفتر الأوامر غير متاح - لا توجد بيانات عمق مؤكدة.")

    if decision.reasons:
        lines += ["", "الأسباب", "--------------------------------"]
        lines += [f"- {_redact(r)}" for r in decision.reasons[:6]]

    lines += [
        "",
        "حدود هذه الرسالة",
        "--------------------------------",
        "- الاستراتيجية لم تُعاير إحصائيًا بعد.",
        "- مسافة الوقف أعلاه ناتجة عن المنطق الحالي ولم تُتحقق.",
        "- لا تستخدمها لتحديد حجم الصفقة.",
        "- ليست نصيحة مالية، ولا يوجد تنفيذ أوامر.",
    ]
    return "\n".join(lines)


def _backoff(attempt: int) -> float:
    return min(8.0, 0.5 * (2 ** attempt)) + random.uniform(0.0, 0.25)


def _send_one(url: str, text: str, chat_id: str, timeout: float, max_retries: int) -> bool:
    payload = {"chat_id": chat_id, "text": text}
    for attempt in range(max_retries + 1):
        try:
            resp = requests.post(url, json=payload, timeout=timeout)
        except requests.RequestException as exc:
            log.warning("فشل شبكة (%s) محاولة %d", type(exc).__name__, attempt + 1)
            if attempt < max_retries:
                time.sleep(_backoff(attempt))
                continue
            return False

        status = getattr(resp, "status_code", 0)
        try:
            data = resp.json()
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}

        if status == 200 and data.get("ok") is True:
            return True

        error_code = data.get("error_code")
        description = _redact(data.get("description", ""))[:200]

        if status == 429 or error_code == 429:
            wait = 1
            params = data.get("parameters")
            if isinstance(params, dict):
                try:
                    wait = int(params.get("retry_after", 1))
                except (TypeError, ValueError):
                    wait = 1
            wait = max(1, min(wait, 60))
            if attempt < max_retries:
                log.warning("حد المعدل - انتظار %s ثانية", wait)
                time.sleep(wait)
                continue
            log.error("حد المعدل استمر بعد كل المحاولات")
            return False

        if 500 <= int(status or 0) < 600:
            log.warning("خطأ خادم %s محاولة %d", status, attempt + 1)
            if attempt < max_retries:
                time.sleep(_backoff(attempt))
                continue
            return False

        log.error(
            "رفض دائم status=%s code=%s desc=%s - لن تُعاد المحاولة",
            status, error_code, description,
        )
        return False
    return False


def send_telegram(
    text: str,
    bot_token: str,
    chat_id: str,
    timeout: float = 10.0,
    max_retries: int = 2,
) -> bool:
    """نجاح فقط إذا أُرسلت كل الأجزاء. لا يُسجَّل التوكن أبدًا."""
    if not bot_token or not chat_id:
        log.error("بيانات اعتماد Telegram مفقودة - تم تخطي الإرسال")
        return False
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    for part in _split_message(text):
        if not _send_one(url, part, chat_id, timeout, max_retries):
            return False
    return True
