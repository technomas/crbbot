"""Tests for universe filtering."""

from src.universe import evaluate_ticker


def get_cfg():
    return {
        "quote_asset": "USDT",
        "min_volume_usd": 250000.0,
        "max_volume_usd": None,
        "max_spread_pct": 0.6,
        "min_price_usd": 0.000001,
    }


def test_accept_qualified_pair():
    ticker = {
        "symbol": "XYZ/USDT",
        "bid": 0.1000,
        "ask": 0.1002,
        "last": 0.1001,
        "quoteVolume": 500000.0,
    }

    result = evaluate_ticker(ticker, get_cfg())
    assert result.is_qualified is True


def test_reject_low_volume():
    ticker = {
        "symbol": "XYZ/USDT",
        "bid": 0.1000,
        "ask": 0.1002,
        "last": 0.1001,
        "quoteVolume": 1000.0,
    }

    result = evaluate_ticker(ticker, get_cfg())
    assert result.is_qualified is False
    assert "quote volume" in result.reason


def test_reject_stablecoin():
    ticker = {
        "symbol": "USDC/USDT",
        "bid": 1.0,
        "ask": 1.001,
        "last": 1.0,
        "quoteVolume": 5000000.0,
    }

    result = evaluate_ticker(ticker, get_cfg())
    assert result.is_qualified is False


def test_reject_high_spread():
    ticker = {
        "symbol": "XYZ/USDT",
        "bid": 1.00,
        "ask": 1.02,
        "last": 1.01,
        "quoteVolume": 500000.0,
    }

    result = evaluate_ticker(ticker, get_cfg())
    assert result.is_qualified is False
    assert "Spread" in result.reason