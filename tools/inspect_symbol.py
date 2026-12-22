"""Diagnostic CLI: run the full data+math pipeline on one symbol. No Telegram, no orders.

    python -m tools.inspect_symbol --symbol BTC/USDT
    python -m tools.inspect_symbol --symbol ARB/USDT --book --flow
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from qscan.config import load_config
from qscan.data_quality import assess
from qscan.exchange import MEXCClient, MEXCError
from qscan.features import build_features
from qscan.market_context import btc_context
from qscan.microstructure import order_book_metrics, trade_flow_metrics


def main() -> int:
    p = argparse.ArgumentParser(description="Inspect one MEXC spot symbol (read-only)")
    p.add_argument("--symbol", required=True)
    p.add_argument("--config", default="config/settings.json")
    p.add_argument("--book", action="store_true", help="also fetch order book metrics")
    p.add_argument("--flow", action="store_true", help="also fetch taker-flow metrics")
    p.add_argument("--json", action="store_true", help="emit raw JSON")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        cfg = load_config(args.config)
        client = MEXCClient(cfg)
        now = client.now_ms()
        lim = cfg.int("exchange.kline_limit")
        btc = cfg.str("context.btc_symbol")

        d1 = client.klines(args.symbol, "1h", lim)
        d4 = client.klines(args.symbol, "4h", lim)
        b1 = client.klines(btc, "1h", lim)
        b4 = client.klines(btc, "4h", lim)
    except (MEXCError, Exception) as exc:
        print(f"[FATAL] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    q1 = assess(d1, "1h", now, cfg, is_signal_tf=True)
    q4 = assess(d4, "4h", now, cfg, is_signal_tf=False)
    qb = assess(b1, "1h", now, cfg, is_signal_tf=False)
    ctx = btc_context(b4, b1, cfg)

    report = {
        "symbol": args.symbol,
        "quality_1h": q1.as_dict(),
        "quality_4h": q4.as_dict(),
        "quality_btc_1h": qb.as_dict(),
        "market_context": ctx,
        "features": None,
        "rejected": [],
    }
    if not q1.ok:
        report["rejected"].append(f"1h: {'; '.join(q1.reasons)}")
    if not q4.ok:
        report["rejected"].append(f"4h: {'; '.join(q4.reasons)}")

    if q1.ok and q4.ok:
        book = flow = None
        if args.book:
            try:
                book = order_book_metrics(client.depth(args.symbol),
                                          cfg.num("micro.book_band_pct"),
                                          cfg.num("micro.probe_notional_usd"))
            except MEXCError as exc:
                report["rejected"].append(f"book unavailable: {exc}")
        if args.flow:
            flow = trade_flow_metrics(client.agg_trades(args.symbol),
                                      cfg.num("micro.large_trade_quantile"),
                                      cfg.int("micro.min_trade_coverage_s"))
        report["features"] = build_features(d1, d4, b1 if qb.ok else None, cfg, book, flow)

    if args.json:
        print(json.dumps(report, indent=2, default=str))
        return 0 if not report["rejected"] else 1

    print(f"\n=== {args.symbol} ===")
    print(f"1h bars={q1.n_bars} gaps={q1.gap_bars} stale={q1.stale_bars} ok={q1.ok}")
    print(f"4h bars={q4.n_bars} gaps={q4.gap_bars} ok={q4.ok}")
    print(f"BTC regime={ctx['regime']} risk_mult={ctx['risk_multiplier']} "
          f"ret24={ctx.get('btc_ret_24h_pct')} ({ctx.get('btc_ret_24h_in_atr')} ATR)")
    for r in report["rejected"]:
        print(f"  [REJECT] {r}")
    f = report["features"]
    if f:
        keys = ["close", "atr_pct", "rsi", "adx", "efficiency_ratio", "rvol", "rvol_z",
                "bb_width_percentile", "squeeze_bars", "clv", "cmf", "absorption_score",
                "effort_percentile", "result_atr", "resistance", "resistance_touches",
                "support", "headroom_pct", "extension_from_swing_atr", "dist_to_resistance_atr",
                "above_avwap", "avwap_z", "inside_value_area", "rs_vs_btc_pct", "beta_btc"]
        for k in keys:
            print(f"  {k:28s} = {f.get(k)}")
        print(f"  structure = {f['structure']}")
        print(f"  sweep     = {f['sweep']}")
        if f.get("book"):
            print(f"  book      = spread={f['book']['spread_pct']:.4f}% "
                  f"impact={f['book']['buy_impact_pct']}% full_fill={f['book']['full_fill']}")
        if f.get("flow"):
            print(f"  flow      = taker_buy={f['flow']['taker_buy_ratio']:.3f} "
                  f"large_net={f['flow']['large_net_usd']:.0f} USD")
    return 0 if not report["rejected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
