import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.data.mexc_client import MexcClient
from src.strategy.signal_engine import SignalEngine
from src.models import SignalStatus
from src.config import config


def analyze_symbol(symbol: str):
    symbol = symbol.upper().strip()
    if not symbol.endswith('/USDT'):
        if symbol.endswith('USDT'):
            symbol = symbol.replace('USDT', '') + '/USDT'
        else:
            symbol = symbol + '/USDT'

    client = MexcClient()

    # 1. Fetch 4H macro closed candles
    df_4h = client.fetch_closed_ohlcv(symbol, timeframe="4h", limit=100, allow_gaps=True)

    # 2. Fetch 1H intermediate confirmation closed candles
    df_1h = client.fetch_closed_ohlcv(symbol, timeframe="1h", limit=150, allow_gaps=True)

    # 3. Fetch 15M entry closed candles
    df_15m = client.fetch_closed_ohlcv(symbol, timeframe="15m", limit=config.backtest.evaluation_candles + 100, allow_gaps=True)

    if df_15m is None or len(df_15m) < 50:
        return {
            "symbol": symbol,
            "status": "ERROR",
            "error": f"Could not fetch sufficient closed candles from MEXC for {symbol}"
        }

    res = SignalEngine.evaluate_symbol(
        symbol=symbol,
        df_entry=df_15m,
        df_conf=df_1h,
        df_macro=df_4h,
        run_backtest=True,
    )

    last_candle = df_15m.iloc[-1]
    current_price = float(last_candle['close'])

    output = {
        "symbol": res.symbol,
        "timeframe": "15m",
        "timestamp": res.timestamp,
        "status": res.status.value,
        "strategy_path": res.strategy_path.value,
        "current_price": current_price,
        "decision_reason": res.decision_reason,
        "signal_hash": res.signal_hash,
        "macro_context": {
            "macro_4h_trend": res.context.macro_4h_trend.value if res.context else "UNKNOWN",
            "conf_1h_trend": res.context.conf_1h_trend.value if res.context else "UNKNOWN",
            "entry_15m_trend": res.context.entry_15m_trend.value if res.context else "UNKNOWN",
            "macro_aligned": res.context.macro_aligned if res.context else False,
        } if res.context else None,
        "pre_breakout": {
            "accumulation_score": res.pre_breakout.accumulation_evidence_score if res.pre_breakout else None,
            "is_watch_candidate": res.pre_breakout.is_watch_candidate if res.pre_breakout else False,
            "exhaustion_passed": res.pre_breakout.exhaustion.is_exhausted if res.pre_breakout else False,
            "compression_passed": res.pre_breakout.compression.is_compressed if res.pre_breakout else False,
            "compression_ratio": res.pre_breakout.compression.compression_ratio if res.pre_breakout else 1.0,
            "absorption_passed": res.pre_breakout.absorption.is_absorbed if res.pre_breakout else False,
            "structure_shift": res.pre_breakout.structure_shift if res.pre_breakout else False,
        } if res.pre_breakout else None,
        "score": {
            "total": res.score.total_score,
            "order_block": res.score.order_block_score,
            "structure": res.score.structure_score,
            "liquidity": res.score.liquidity_score,
            "volume": res.score.volume_score,
            "rsi": res.score.rsi_score,
            "breakout": res.score.breakout_score,
            "rr": res.score.rr_score,
        },
        "order_block": {
            "high": res.order_block.ob_high if res.order_block else None,
            "low": res.order_block.ob_low if res.order_block else None,
            "mid": res.order_block.ob_mid if res.order_block else None,
            "type": res.order_block.ob_type.value if res.order_block else None,
            "status": res.order_block.ob_status.value if res.order_block else None,
            "volume_ratio": res.order_block.volume_ratio if res.order_block else None,
            "strength": res.order_block.displacement_score if res.order_block else None,
            "structure_level": res.order_block.structure_level if res.order_block else None,
        } if res.order_block else None,
        "levels": {
            "entry_low": res.levels.entry_zone_low if res.levels else None,
            "entry_high": res.levels.entry_zone_high if res.levels else None,
            "stop_loss": res.levels.stop_loss if res.levels else None,
            "stop_distance_pct": res.levels.stop_distance_pct if res.levels else None,
            "tp1": res.levels.tp1 if res.levels else None,
            "tp2": res.levels.tp2 if res.levels else None,
            "tp3": res.levels.tp3 if res.levels else None,
            "rr_tp1": res.levels.rr_tp1 if res.levels else None,
            "position_size_usdt": res.levels.position_size_usdt if res.levels else None,
            "confirmation_level": res.levels.confirmation_level if res.levels else None,
            "invalidation_level": res.levels.invalidation_level if res.levels else None,
        } if res.levels else None,
        "indicators": {
            "volume_ratio": res.volume.volume_ratio if res.volume else 0.0,
            "volume_acceleration": res.volume.volume_acceleration if res.volume else 1.0,
            "volume_confirmed": res.volume.is_volume_confirmed if res.volume else False,
            "rsi_divergence": res.rsi_divergence.valid if res.rsi_divergence else False,
            "market_structure": res.market_structure.trend.value if res.market_structure else "UNKNOWN",
            "bos_detected": res.market_structure.has_bullish_bos if res.market_structure else False,
            "choch_detected": res.market_structure.has_bullish_choch if res.market_structure else False,
            "liquidity_sweep": res.liquidity.has_sweep if res.liquidity else False,
            "liquidity_confirmed": res.liquidity.confirmed if res.liquidity else False,
        },
        "backtest": {
            "candles": res.backtest.candles_evaluated if res.backtest else None,
            "trades": res.backtest.total_trades if res.backtest else None,
            "win_rate_pct": res.backtest.win_rate_pct if res.backtest else None,
            "profit_factor": res.backtest.profit_factor if res.backtest else None,
            "expectancy_r": res.backtest.expectancy_r if res.backtest else None,
            "max_drawdown_pct": res.backtest.max_drawdown_pct if res.backtest else None,
            "passed_gate": res.backtest.passed_gate if res.backtest else False,
            "oos_passed": res.backtest.is_out_of_sample_passed if res.backtest else False,
            "rejection_reason": res.backtest.rejection_reason if res.backtest else None,
        } if res.backtest else None
    }
    return output


if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else 'BTC/USDT'
    result = analyze_symbol(target)
    print(json.dumps(result, indent=2))
