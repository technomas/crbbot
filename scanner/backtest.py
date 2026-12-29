"""Historical backtesting, metrics, walk-forward, Monte Carlo, and research helpers.

Execution model:
* Signal evaluated on closed 1h bar at its close.
* Entry at the next 1h bar open with configured slippage + fee.
* Stop and TP1 are checked on subsequent bars. If both are touched in the same
  bar, the stop is assumed first (conservative; intra-bar path is unknown).
* A gap through the stop fills at the open; a gap through the target fills at the open.
* Time exit at the close of the horizon bar.
* Costs: fee + slippage on entry and on exit.
"""

from __future__ import annotations

import copy
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from scanner.classifier import evaluate_setup
from scanner.config import Config
from scanner.data_quality import clean_ohlcv
from scanner.exchange import tf_ms
from scanner.features import FeatureEngine
from scanner.models import Action
from scanner.regime import RegimeEngine

OHLCV_COLS = ["ts", "open", "high", "low", "close", "volume", "quote_volume", "close_time"]


@dataclass
class BacktestTrade:
    symbol: str
    system: str
    signal_ts: int
    entry_ts: int
    exit_ts: int
    entry: float
    stop: float
    target: float
    exit_price: float
    exit_reason: str
    stage: str
    grade: str
    score: float
    regime: str
    hold_hours: int
    net_return_pct: float
    gross_return_pct: float
    r_multiple: float
    mfe_pct: float
    mae_pct: float
    fwd_72h_net_pct: float | None
    risk_pct: float
    target_rr_gross: float
    target_rr_net: float


def clone_config(cfg: Config, overrides: dict[str, Any] | None = None) -> Config:
    raw = copy.deepcopy(cfg.raw)
    for dotted, value in (overrides or {}).items():
        parts = dotted.split(".")
        node = raw
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = value
    return Config(raw)


def load_dataset(history_dir: str | Path) -> tuple[dict[str, Any], dict[str, dict[str, pd.DataFrame]], dict[str, dict[str, pd.DataFrame]]]:
    history_dir = Path(history_dir)
    import json
    meta = json.loads((history_dir / "dataset_meta.json").read_text(encoding="utf-8"))
    symbols = list(meta["universe"]["symbols"])
    data: dict[str, dict[str, pd.DataFrame]] = {}
    for symbol in symbols:
        frames: dict[str, pd.DataFrame] = {}
        ok = True
        for tf in ("1d", "4h", "1h", "15m"):
            path = history_dir / f"{symbol.replace('/', '_')}_{tf}.csv"
            if not path.is_file():
                ok = False
                break
            df = pd.read_csv(path)
            cleaned, _ = clean_ohlcv(df, tf)
            if cleaned.empty:
                ok = False
                break
            frames[tf] = cleaned
        if ok:
            data[symbol] = frames
    benchmarks: dict[str, dict[str, pd.DataFrame]] = {"btc": {}, "eth": {}}
    for key, sym in (("btc", meta.get("benchmark_symbol", "BTC/USDT")), ("eth", meta.get("secondary_symbol", "ETH/USDT"))):
        for tf in ("1h", "4h"):
            path = history_dir / f"{sym.replace('/', '_')}_{tf}.csv"
            if path.is_file():
                df = pd.read_csv(path)
                benchmarks[key][tf], _ = clean_ohlcv(df, tf)
    return meta, data, benchmarks


def _quality_ok(engine: FeatureEngine, tf: str, asof_ms: int, cfg: Config) -> bool:
    idx = engine._idx(tf, asof_ms)
    if idx < 0:
        return False
    a = engine._arrays.get(tf) or {}
    if a.get("empty"):
        return False
    min_bars = cfg.integer(f"quality.min_bars.{tf}")
    if idx + 1 < min_bars:
        return False
    step = tf_ms(tf)
    ts = a["ts"][:idx + 1]
    expected = ((int(asof_ms) + 1) // step) * step - step
    if int(ts[-1]) != expected:
        return False
    win_ts = ts[-min_bars:]
    if np.any(np.diff(win_ts) != step):
        return False
    vol = a["v"][idx + 1 - min_bars:idx + 1]
    if float((vol <= 0).mean()) > cfg.num("quality.max_zero_volume_ratio"):
        return False
    return True


def _simulate(df1: pd.DataFrame, signal_idx: int, stop: float, target: float, cfg: Config,
              horizon_h: int) -> dict[str, Any] | None:
    """Simulate a long spot trade using next-bar-open execution.

    The signal is known only after its candle closes. Entry therefore occurs
    at the next candle open. If that opening price has already crossed either
    planned level, the setup is skipped rather than inventing an executable
    trade. On later candles, gaps fill at the open. If stop and target are both
    touched intrabar, stop is assumed first because OHLC data cannot reveal
    the intrabar path.
    """
    if signal_idx < 0 or horizon_h < 1 or stop <= 0 or target <= stop:
        return None
    required = {"ts", "open", "high", "low", "close"}
    if not required.issubset(df1.columns) or signal_idx + 1 >= len(df1):
        return None

    o = df1["open"].to_numpy(float)
    h = df1["high"].to_numpy(float)
    l = df1["low"].to_numpy(float)
    c = df1["close"].to_numpy(float)
    ts = df1["ts"].to_numpy(np.int64)
    n = len(df1)
    e = signal_idx + 1

    fee = cfg.num("risk.fee_pct") / 100.0
    slip = cfg.num("risk.slippage_pct") / 100.0
    if not (0 <= fee < 1 and 0 <= slip < 1):
        return None

    # Buy-side slippage is adverse; fees are applied multiplicatively.
    raw_entry = float(o[e])
    fill = raw_entry * (1.0 + slip)
    entry_cost = fill * (1.0 + fee)
    if not all(math.isfinite(x) and x > 0 for x in (raw_entry, fill, entry_cost)):
        return None

    # A gap at entry cannot be filled at the old planned price. If the market
    # opens beyond the stop or target, this setup is no longer executable.
    if raw_entry <= stop or raw_entry >= target or fill <= stop or fill >= target:
        return None

    # Risk is measured from the actual cost basis to net stop proceeds.
    stop_sell_fill = stop * (1.0 - slip)
    stop_proceeds = stop_sell_fill * (1.0 - fee)
    risk_unit = entry_cost - stop_proceeds
    if risk_unit <= 0:
        return None

    end_idx = min(n - 1, e + horizon_h - 1)
    exit_price: float | None = None
    exit_reason = ""
    exit_idx = end_idx
    for j in range(e, end_idx + 1):
        bar_open = float(o[j])
        bar_high = float(h[j])
        bar_low = float(l[j])
        bar_close = float(c[j])
        if not all(math.isfinite(x) and x > 0 for x in (bar_open, bar_high, bar_low, bar_close)):
            return None

        if j > e and bar_open <= stop:
            exit_price, exit_reason, exit_idx = bar_open, "GAP_STOP", j
            break
        if j > e and bar_open >= target:
            exit_price, exit_reason, exit_idx = bar_open, "GAP_TARGET", j
            break

        # Conservative intrabar ordering: stop first if both levels are touched.
        if bar_low <= stop:
            exit_price, exit_reason, exit_idx = stop, "STOP", j
            break
        if bar_high >= target:
            exit_price, exit_reason, exit_idx = target, "TARGET", j
            break
        if j == end_idx:
            exit_price = bar_close
            exit_reason = "HORIZON" if e + horizon_h - 1 < n else "END_OF_DATA"
            exit_idx = j
            break

    if exit_price is None:
        return None

    # Sell-side slippage and fees are applied in execution order.
    net_exit = exit_price * (1.0 - slip) * (1.0 - fee)
    net_return = (net_exit / entry_cost - 1.0) * 100.0
    gross_return = (exit_price / fill - 1.0) * 100.0
    r_mult = (net_exit - entry_cost) / risk_unit
    highs = h[e:exit_idx + 1]
    lows = l[e:exit_idx + 1]
    mfe = (float(highs.max()) / fill - 1.0) * 100.0
    mae = (float(lows.min()) / fill - 1.0) * 100.0

    fwd72 = None
    if e + 71 < n:
        future_sell = float(c[e + 71]) * (1.0 - slip) * (1.0 - fee)
        fwd72 = (future_sell / entry_cost - 1.0) * 100.0

    target_sell = target * (1.0 - slip) * (1.0 - fee)
    target_rr_net = (target_sell - entry_cost) / risk_unit
    target_rr_gross = (target - fill) / max(fill - stop, 1e-12)
    return {
        "entry_ts": int(ts[e]), "exit_ts": int(ts[exit_idx]), "exit_idx": exit_idx,
        "signal_idx": signal_idx, "entry": fill, "exit_price": exit_price, "exit_reason": exit_reason,
        "hold_hours": int(exit_idx - e + 1), "net_return_pct": float(net_return),
        "gross_return_pct": float(gross_return), "r_multiple": float(r_mult),
        "mfe_pct": float(mfe), "mae_pct": float(mae), "fwd_72h_net_pct": fwd72,
        "risk_pct": float(risk_unit / entry_cost * 100.0),
        "target_rr_gross": float(target_rr_gross), "target_rr_net": float(target_rr_net),
    }


def _fwd72(df1: pd.DataFrame, signal_idx: int, cfg: Config) -> float | None:
    e = signal_idx + 1
    o = df1["open"].to_numpy(float)
    c = df1["close"].to_numpy(float)
    if e + 71 >= len(df1):
        return None
    fee = cfg.num("risk.fee_pct") / 100.0
    slip = cfg.num("risk.slippage_pct") / 100.0
    entry_cost = float(o[e]) * (1 + slip) * (1 + fee)
    exit_proceeds = float(c[e + 71]) * (1 - slip) * (1 - fee)
    return float((exit_proceeds / entry_cost - 1.0) * 100.0)


def run_backtest(dataset: dict[str, dict[str, pd.DataFrame]], benchmarks: dict[str, dict[str, pd.DataFrame]],
                 cfg: Config, meta: dict[str, Any], *, system: str = "new",
                 eval_start_ms: int | None = None, eval_end_ms: int | None = None,
                 symbols: list[str] | None = None, max_symbols: int = 0) -> dict[str, Any]:
    horizon_h = cfg.integer("risk.backtest_horizon_hours")
    step = tf_ms("1h")
    eval_start = int(eval_start_ms if eval_start_ms is not None else meta["eval_start_ms"])
    eval_end = int(eval_end_ms if eval_end_ms is not None else meta["end_ms"])
    regime_engine = RegimeEngine(benchmarks.get("btc", {}).get("4h"), benchmarks.get("eth", {}).get("4h"), cfg)
    selected = [s for s in dataset if (not symbols or s in symbols)]
    if max_symbols and max_symbols > 0:
        selected = selected[:max_symbols]

    trades: list[BacktestTrade] = []
    signal_events: list[dict[str, Any]] = []
    diagnostics: dict[str, Any] = {"symbols": [], "evaluations": 0, "quality_skips": 0, "stages": {}, "actions": {}, "buy_signals": 0}
    for symbol in selected:
        frames = dataset[symbol]
        df1 = frames["1h"]
        ts1 = df1["ts"].to_numpy(np.int64)
        last_signal_ts = int(ts1[-1]) - horizon_h * step
        start_i = int(np.searchsorted(ts1, eval_start, side="left"))
        end_i = int(np.searchsorted(ts1, min(eval_end, last_signal_ts), side="right"))
        if end_i <= start_i:
            continue
        engine = FeatureEngine(frames, benchmarks, cfg, source="backtest") if system == "new" else None
        legacy = None
        if system == "legacy":
            from scanner.legacy_adapter import LegacyEvaluator
            legacy = LegacyEvaluator(frames, benchmarks, symbol)
        busy_until_idx = -1
        last_entry_ts = -10**18
        cooldown = cfg.num("state.buy_cooldown_hours") * 3_600_000 if system == "new" else 0.0
        sym_trades = 0
        for idx in range(start_i, end_i):
            signal_ts = int(ts1[idx])
            asof = signal_ts + step - 1
            if system == "new":
                if not all(_quality_ok(engine, tf, asof, cfg) for tf in ("1d", "4h", "1h", "15m")):
                    diagnostics["quality_skips"] += 1
                    continue
                diagnostics["evaluations"] += 1
                feat = engine.snapshot(asof, symbol=symbol)
                if not feat.get("valid"):
                    continue
                regime, regime_detail = regime_engine.regime_at(asof)
                decision = evaluate_setup(feat, regime, cfg, symbol=symbol, regime_detail=regime_detail)
                stage = decision.stage.value
                action = decision.action.value
                diagnostics["stages"][stage] = diagnostics["stages"].get(stage, 0) + 1
                diagnostics["actions"][action] = diagnostics["actions"].get(action, 0) + 1
                if decision.action != Action.BUY or decision.plan is None:
                    continue
                diagnostics["buy_signals"] += 1
                fwd = _fwd72(df1, idx, cfg)
                signal_events.append({"symbol": symbol, "ts": signal_ts, "stage": stage, "grade": decision.grade.value,
                                      "score": decision.score.final, "fwd_72h_net_pct": fwd, "regime": regime.value})
                if idx <= busy_until_idx or signal_ts - last_entry_ts < cooldown:
                    continue
                plan = decision.plan
                sim = _simulate(df1, idx, plan.invalidation, plan.targets["TP1"], cfg, horizon_h)
                if sim is None:
                    continue
                trade = BacktestTrade(
                    symbol=symbol, system="new", signal_ts=signal_ts, entry_ts=sim["entry_ts"], exit_ts=sim["exit_ts"],
                    entry=sim["entry"], stop=plan.invalidation, target=plan.targets["TP1"], exit_price=sim["exit_price"],
                    exit_reason=sim["exit_reason"], stage=stage, grade=decision.grade.value,
                    score=decision.score.final, regime=regime.value, hold_hours=sim["hold_hours"],
                    net_return_pct=sim["net_return_pct"], gross_return_pct=sim["gross_return_pct"],
                    r_multiple=sim["r_multiple"], mfe_pct=sim["mfe_pct"], mae_pct=sim["mae_pct"],
                    fwd_72h_net_pct=sim["fwd_72h_net_pct"], risk_pct=sim["risk_pct"],
                    target_rr_gross=sim["target_rr_gross"], target_rr_net=sim["target_rr_net"],
                )
                trades.append(trade)
                busy_until_idx = sim["exit_idx"]
                last_entry_ts = signal_ts
                sym_trades += 1
            else:
                diagnostics["evaluations"] += 1
                decision = legacy.evaluate(asof)
                if decision is None:
                    continue
                diagnostics["buy_signals"] += 1
                fwd = _fwd72(df1, idx, cfg)
                stage = decision.state
                regime = decision.regime.value
                signal_events.append({"symbol": symbol, "ts": signal_ts, "stage": stage, "grade": "LEGACY",
                                      "score": None, "fwd_72h_net_pct": fwd, "regime": regime})
                if idx <= busy_until_idx:
                    continue
                stop = float(decision.invalidation_price)
                target = float(decision.targets.get("ATR_2R") or 0.0)
                sim = _simulate(df1, idx, stop, target, cfg, horizon_h)
                if sim is None:
                    continue
                trade = BacktestTrade(
                    symbol=symbol, system="legacy", signal_ts=signal_ts, entry_ts=sim["entry_ts"], exit_ts=sim["exit_ts"],
                    entry=sim["entry"], stop=stop, target=target, exit_price=sim["exit_price"],
                    exit_reason=sim["exit_reason"], stage=stage, grade="LEGACY",
                    score=float(decision.score.final) if decision.score else 0.0, regime=regime,
                    hold_hours=sim["hold_hours"], net_return_pct=sim["net_return_pct"],
                    gross_return_pct=sim["gross_return_pct"], r_multiple=sim["r_multiple"],
                    mfe_pct=sim["mfe_pct"], mae_pct=sim["mae_pct"], fwd_72h_net_pct=sim["fwd_72h_net_pct"],
                    risk_pct=sim["risk_pct"], target_rr_gross=sim["target_rr_gross"], target_rr_net=sim["target_rr_net"],
                )
                trades.append(trade)
                busy_until_idx = sim["exit_idx"]
                sym_trades += 1
        diagnostics["symbols"].append({"symbol": symbol, "trades": sym_trades, "bars": int(end_i - start_i)})
    diagnostics["universe_used"] = selected
    return {"trades": trades, "signal_events": signal_events, "diagnostics": diagnostics}


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def _daily_curve(trades: list[BacktestTrade]) -> tuple[list[float], list[float]]:
    if not trades:
        return [], []
    by_day: dict[str, float] = {}
    for tr in trades:
        day = pd.to_datetime(tr.exit_ts, unit="ms", utc=True).strftime("%Y-%m-%d")
        by_day[day] = by_day.get(day, 1.0) * (1.0 + tr.net_return_pct / 100.0)
    days = sorted(by_day)
    idx = pd.date_range(days[0], days[-1], freq="D").strftime("%Y-%m-%d")
    eq = 1.0
    # Start the curve at 1.0 so a loss on the first day also counts as drawdown.
    curve: list[float] = [1.0]
    rets: list[float] = []
    for day in idx:
        r = by_day.get(day, 1.0) - 1.0
        rets.append(r)
        eq *= (1.0 + r)
        curve.append(eq)
    return curve, rets


def compute_metrics(trades: list[BacktestTrade]) -> dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "win_rate_pct": None, "loss_rate_pct": None, "profit_factor": None,
                "expectancy_pct": None, "avg_return_pct": None, "median_return_pct": None,
                "max_drawdown_pct": None, "sharpe": None, "mae_pct_avg": None, "mae_pct_worst": None,
                "mfe_pct_avg": None, "avg_hold_hours": None, "gross_profit_pct": 0.0, "gross_loss_pct": 0.0,
                "r_multiple_avg": None, "exit_targets": 0, "exit_stops": 0, "exit_horizon": 0, "exit_gaps": 0}
    returns = np.asarray([t.net_return_pct for t in trades], dtype=float)
    wins = returns > 0
    gross_profit = float(returns[wins].sum())
    gross_loss = float(-returns[~wins].sum())
    if gross_loss > 0:
        profit_factor: float | None = gross_profit / gross_loss
    else:
        profit_factor = None
    curve, daily = _daily_curve(trades)
    if curve:
        arr = np.asarray(curve)
        peaks = np.maximum.accumulate(arr)
        dd = (arr / peaks - 1.0)
        max_dd = float(-dd.min() * 100.0)
    else:
        max_dd = 0.0
    if len(daily) >= 2 and np.std(daily, ddof=1) > 0:
        sharpe = float(np.mean(daily) / np.std(daily, ddof=1) * math.sqrt(365.0))
    else:
        sharpe = None
    reasons = pd.Series([t.exit_reason for t in trades]).value_counts().to_dict()
    return {
        "trades": n,
        "win_rate_pct": float(wins.mean() * 100.0),
        "loss_rate_pct": float((~wins).mean() * 100.0),
        "profit_factor": profit_factor,
        "expectancy_pct": float(returns.mean()),
        "avg_return_pct": float(returns.mean()),
        "median_return_pct": float(np.median(returns)),
        "max_drawdown_pct": round(max_dd, 3),
        "sharpe": None if sharpe is None else round(sharpe, 3),
        "mae_pct_avg": float(np.mean([t.mae_pct for t in trades])),
        "mae_pct_worst": float(np.min([t.mae_pct for t in trades])),
        "mfe_pct_avg": float(np.mean([t.mfe_pct for t in trades])),
        "avg_hold_hours": float(np.mean([t.hold_hours for t in trades])),
        "gross_profit_pct": gross_profit,
        "gross_loss_pct": gross_loss,
        "r_multiple_avg": float(np.mean([t.r_multiple for t in trades])),
        "exit_targets": int(reasons.get("TARGET", 0) + reasons.get("GAP_TARGET", 0)),
        "exit_stops": int(reasons.get("STOP", 0) + reasons.get("GAP_STOP", 0)),
        "exit_horizon": int(reasons.get("HORIZON", 0) + reasons.get("END_OF_DATA", 0)),
        "exit_gaps": int(reasons.get("GAP_TARGET", 0) + reasons.get("GAP_STOP", 0)),
        "exit_reasons": {str(k): int(v) for k, v in reasons.items()},
    }


def signal_event_metrics(events: list[dict[str, Any]]) -> dict[str, Any]:
    vals = [e["fwd_72h_net_pct"] for e in events if e.get("fwd_72h_net_pct") is not None]
    if not vals:
        return {"signals": len(events), "evaluable": 0, "positive_rate_pct": None, "avg_fwd_72h_net_pct": None, "median_fwd_72h_net_pct": None}
    arr = np.asarray(vals, dtype=float)
    return {
        "signals": len(events), "evaluable": len(arr),
        "positive_rate_pct": float((arr > 0).mean() * 100.0),
        "avg_fwd_72h_net_pct": float(arr.mean()),
        "median_fwd_72h_net_pct": float(np.median(arr)),
    }


def breakdown(trades: list[BacktestTrade], key: str) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[BacktestTrade]] = {}
    for tr in trades:
        groups.setdefault(str(getattr(tr, key)), []).append(tr)
    return {k: compute_metrics(v) for k, v in sorted(groups.items())}


def walk_forward(trades: list[BacktestTrade], split_ts: int, end_ts: int, n_windows: int = 3) -> list[dict[str, Any]]:
    window = max(1, (end_ts - split_ts) // n_windows)
    out = []
    for i in range(n_windows):
        lo = split_ts + i * window
        hi = split_ts + (i + 1) * window if i < n_windows - 1 else end_ts + 1
        subset = [t for t in trades if lo <= t.signal_ts < hi]
        m = compute_metrics(subset)
        m["window"] = i + 1
        m["start_ts"] = lo
        m["end_ts"] = hi
        out.append(m)
    return out


def monte_carlo(trades: list[BacktestTrade], n_sims: int = 3000, seed: int = 42) -> dict[str, Any]:
    if len(trades) < 5:
        return {"simulations": 0, "note": "too few trades for meaningful bootstrap"}
    rng = np.random.default_rng(seed)
    returns = np.asarray([t.net_return_pct for t in trades], dtype=float)
    n = len(returns)
    exp = np.empty(n_sims)
    pf = np.empty(n_sims)
    dd = np.empty(n_sims)
    for i in range(n_sims):
        sample = rng.choice(returns, size=n, replace=True)
        exp[i] = sample.mean()
        gp = sample[sample > 0].sum()
        gl = -sample[sample <= 0].sum()
        pf[i] = gp / gl if gl > 0 else (float("inf") if gp > 0 else 0.0)
        eq = np.cumprod(1.0 + sample / 100.0)
        peak = np.maximum.accumulate(eq)
        dd[i] = float(-(eq / peak - 1.0).min() * 100.0)
    finite_pf = pf[np.isfinite(pf)]
    return {
        "simulations": n_sims, "trades_per_sim": n,
        "expectancy_pct_p05": float(np.percentile(exp, 5)),
        "expectancy_pct_p50": float(np.percentile(exp, 50)),
        "expectancy_pct_p95": float(np.percentile(exp, 95)),
        "probability_positive_expectancy_pct": float((exp > 0).mean() * 100.0),
        "profit_factor_p05": float(np.percentile(finite_pf, 5)) if finite_pf.size else None,
        "profit_factor_p50": float(np.percentile(finite_pf, 50)) if finite_pf.size else None,
        "max_drawdown_pct_p50": float(np.percentile(dd, 50)),
        "max_drawdown_pct_p95": float(np.percentile(dd, 95)),
        "note": "IID bootstrap of closed-trade returns; ignores serial correlation and regime shifts",
    }


def trades_to_frame(trades: list[BacktestTrade]) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame(columns=list(BacktestTrade.__dataclass_fields__.keys()))
    df = pd.DataFrame([asdict(t) for t in trades])
    for col in ("signal_ts", "entry_ts", "exit_ts"):
        df[col + "_utc"] = pd.to_datetime(df[col], unit="ms", utc=True)
    return df
