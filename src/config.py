"""
Configuration loading utilities.
Loads JSON settings and environment secrets without hardcoding credentials.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict

from dotenv import load_dotenv


def load_env() -> None:
    """Load .env file if present."""
    load_dotenv()


def load_settings(path: str = "config/settings.json") -> Dict[str, Any]:
    """Load JSON settings."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_secret(name: str, default: str = "") -> str:
    """Get secret from environment variables."""
    return os.getenv(name, default)