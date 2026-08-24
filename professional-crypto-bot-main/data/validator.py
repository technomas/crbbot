"""Small compatibility validator backed by Phase 6 normalization."""
from .validation import normalize_candles, DataQualityError


class DataValidator:
    def validate_klines(self, rows, symbol=None, timeframe=None, min_candles=1):
        try:
            candles = normalize_candles(rows)
            errors = [] if len(candles) >= min_candles else [f"need {min_candles} candles"]
            return not errors, errors
        except DataQualityError as exc:
            return False, [str(exc)]

    def validate_ticker(self, ticker, symbol=None):
        valid = isinstance(ticker, dict) and float(ticker.get("lastPrice", 0) or 0) > 0
        return valid, [] if valid else ["invalid ticker"]


DEFAULT_VALIDATOR = DataValidator()