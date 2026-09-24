from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import Optional, List

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # MEXC API
    mexc_base_url: str = "https://api.mexc.com"
    
    # Telegram
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    
    # Scanner Parameters
    top_symbols_count: int = Field(default=100, description="Number of top symbols to analyze")
    min_24h_quote_volume: float = Field(default=1000000.0, description="Minimum 24h volume in USDT")
    
    # Timeframes
    timeframes: List[str] = Field(default=["4h", "1h", "15m", "5m"])
    
    # State
    state_file_path: str = "state/last_sent.json"

settings = Settings()
