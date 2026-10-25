import pandas as pd

from tools.backtest_csv import read_ohlcv, run_backtest


def test_read_ohlcv_accepts_iso_timestamp_and_sorts(tmp_path):
    path = tmp_path / "candles.csv"
    pd.DataFrame({
        "timestamp": ["2026-01-01T01:00:00Z", "2026-01-01T00:00:00Z"],
        "open": [1.0, 1.0], "high": [1.1, 1.1], "low": [0.9, 0.9],
        "close": [1.0, 1.0], "volume": [100, 100],
    }).to_csv(path, index=False)
    df = read_ohlcv(str(path))
    assert len(df) == 2
    assert df["timestamp"].is_monotonic_increasing
    assert "rsi14" in df.columns


def test_backtest_empty_for_short_history():
    rows = []
    for i in range(30):
        rows.append({"timestamp": pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=i),
                     "open": 1.0, "high": 1.01, "low": 0.99, "close": 1.0, "volume": 100.0})
    one_h = pd.DataFrame(rows)
    four_h = one_h.copy()
    btc = one_h.copy()
    result = run_backtest(one_h, four_h, btc, {"strategy": {"min_bars": 80}}, horizon=24)
    assert result.empty
