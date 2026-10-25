"""Conservative CSV backtest for the MEXC Spot scanner.

Input CSVs must contain timestamp, open, high, low, close, volume. Timestamp is
candle OPEN time in UTC (ISO-8601 or Unix milliseconds). No API calls are made.
The script enters at the next 1h candle open, uses stop-first intrabar handling,
and reports outcomes rather than claiming predictive certainty.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.classifier import SymbolState, classify_symbol
from src.features import add_indicators, build_feature_snapshot
from src.regime import MarketRegime, classify_btc_regime
from src.scoring import evaluate_signal


def read_ohlcv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    required = {"timestamp", "open", "high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)}")
    ts = df["timestamp"]
    if pd.api.types.is_numeric_dtype(ts):
        # Accept seconds or milliseconds; large numeric timestamps are milliseconds.
        nums = pd.to_numeric(ts, errors="coerce")
        unit = "ms" if nums.dropna().median() > 10_000_000_000 else "s"
        df["timestamp"] = pd.to_datetime(nums, unit=unit, utc=True, errors="coerce")
    else:
        df["timestamp"] = pd.to_datetime(ts, utc=True, errors="coerce")
    df = df.dropna(subset=["timestamp"]).sort_values("timestamp").drop_duplicates("timestamp")
    return add_indicators(df.reset_index(drop=True))


def run_backtest(coin_1h: pd.DataFrame, coin_4h: pd.DataFrame, btc_1h: pd.DataFrame,
                 settings: dict[str, Any], symbol: str = "COIN/USDT", horizon: int = 24) -> pd.DataFrame:
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    records: list[dict[str, Any]] = []
    cooldown_until = -1
    fee_pct = float(settings.get("risk", {}).get("fee_pct", 0.1))
    slippage_pct = float(settings.get("risk", {}).get("slippage_pct", 0.15))
    round_trip_cost_pct = 2 * (fee_pct + slippage_pct)
    min_bars = int(settings.get("strategy", {}).get("min_bars", 80))

    for i in range(min_bars - 1, len(coin_1h) - 1):
        signal_bar = coin_1h.iloc[i]
        signal_time = pd.Timestamp(signal_bar["timestamp"]) + pd.Timedelta(hours=1)
        if i < cooldown_until:
            continue
        hist_1h = coin_1h.iloc[:i + 1].copy()
        hist_4h = coin_4h.loc[coin_4h["timestamp"] + pd.Timedelta(hours=4) <= signal_time].copy()
        hist_btc = btc_1h.loc[btc_1h["timestamp"] + pd.Timedelta(hours=1) <= signal_time].copy()
        if len(hist_4h) < 50:
            continue
        regime = classify_btc_regime(hist_4h)
        feat = build_feature_snapshot(hist_1h, hist_4h, hist_btc, settings)
        if not feat.get("valid", False):
            continue
        state, _ = classify_symbol(feat, regime, settings)
        if state in (SymbolState.DOWNTREND, SymbolState.SIDEWAYS, SymbolState.INSUFFICIENT_DATA,
                     SymbolState.LATE_EXTENSION, SymbolState.PUMP_RISK):
            continue
        decision = evaluate_signal(symbol, state, feat, None, regime, settings)
        if decision.action not in ("EARLY_SETUP", "CONFIRMED_BREAKOUT"):
            continue

        entry_i = i + 1
        entry = float(coin_1h.iloc[entry_i]["open"])
        stop = float(decision.invalidation_price)
        if entry <= 0 or stop <= 0 or stop >= entry:
            continue
        # If price gaps through invalidation before a plausible entry, do not invent a fill.
        if entry <= stop:
            continue
        risk_per_unit = entry - stop
        target = entry + 2 * risk_per_unit
        exit_price = float(coin_1h.iloc[min(entry_i + horizon - 1, len(coin_1h) - 1)]["close"])
        exit_reason = "TIME_EXIT"
        exit_i = min(entry_i + horizon - 1, len(coin_1h) - 1)
        for j in range(entry_i, exit_i + 1):
            bar = coin_1h.iloc[j]
            # Conservative tie-break: if stop and target both touch in one candle, stop wins.
            if float(bar["low"]) <= stop:
                exit_price, exit_reason, exit_i = stop, "STOP", j
                break
            if float(bar["high"]) >= target:
                exit_price, exit_reason, exit_i = target, "TARGET_2R", j
                break
        gross_pct = (exit_price / entry - 1) * 100
        net_pct = gross_pct - round_trip_cost_pct
        max_favorable = max((float(coin_1h.iloc[j]["high"]) / entry - 1) * 100 for j in range(entry_i, exit_i + 1))
        max_adverse = min((float(coin_1h.iloc[j]["low"]) / entry - 1) * 100 for j in range(entry_i, exit_i + 1))
        records.append({
            "signal_time_utc": signal_time.isoformat(), "symbol": symbol,
            "action": decision.action, "state": state.value,
            "score": decision.score.final if decision.score else None,
            "entry_time_utc": pd.Timestamp(coin_1h.iloc[entry_i]["timestamp"]).isoformat(),
            "entry": entry, "stop": stop, "target_2r": target,
            "exit_time_utc": pd.Timestamp(coin_1h.iloc[exit_i]["timestamp"]).isoformat(),
            "exit": exit_price, "exit_reason": exit_reason,
            "gross_return_pct": round(gross_pct, 4), "estimated_round_trip_cost_pct": round(round_trip_cost_pct, 4),
            "net_return_pct": round(net_pct, 4), "max_favorable_excursion_pct": round(max_favorable, 4),
            "max_adverse_excursion_pct": round(max_adverse, 4), "win": net_pct > 0,
        })
        cooldown_until = i + max(1, int(float(settings.get("dedup", {}).get("window_hours", 4))))
    return pd.DataFrame(records)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coin-1h", required=True, help="Coin 1h OHLCV CSV")
    parser.add_argument("--coin-4h", required=True, help="Coin 4h OHLCV CSV")
    parser.add_argument("--btc-1h", required=True, help="BTC/USDT 1h OHLCV CSV")
    parser.add_argument("--symbol", default="COIN/USDT")
    parser.add_argument("--settings", default=str(ROOT / "config/settings.json"))
    parser.add_argument("--horizon", type=int, default=24, help="Maximum holding horizon in 1h bars")
    parser.add_argument("--out", default="backtest_trades.csv")
    args = parser.parse_args()
    settings = json.loads(Path(args.settings).read_text(encoding="utf-8"))
    trades = run_backtest(read_ohlcv(args.coin_1h), read_ohlcv(args.coin_4h), read_ohlcv(args.btc_1h),
                          settings, args.symbol, args.horizon)
    out = Path(args.out)
    trades.to_csv(out, index=False)
    print(f"Trades: {len(trades)}")
    if trades.empty:
        print("No qualifying trades. This is not evidence of a good or bad strategy; inspect data coverage and gates.")
    else:
        wins = int(trades["win"].sum())
        print(f"Win rate: {wins / len(trades) * 100:.2f}% ({wins}/{len(trades)})")
        print(f"Mean net return: {trades['net_return_pct'].mean():.4f}%")
        print(f"Median net return: {trades['net_return_pct'].median():.4f}%")
        print(f"Total net return (sum of trade returns, not compounded): {trades['net_return_pct'].sum():.4f}%")
        print("Exit reasons:", trades["exit_reason"].value_counts().to_dict())
        if len(trades) < 30:
            print("WARNING: fewer than 30 trades; statistics are too sparse for reliable conclusions.")
    print(f"Saved trades to: {out}")
    print("Caution: single-symbol results are not a production validation; use multiple symbols and out-of-sample periods.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
