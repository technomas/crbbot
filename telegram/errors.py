
class TelegramError(RuntimeError):
    """Base Telegram delivery error."""

class TelegramTransientError(TelegramError):
    """Retryable Telegram/network error."""

class TelegramPermanentError(TelegramError):
    """Non-retryable Telegram configuration/API error."""
