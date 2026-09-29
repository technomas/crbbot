"""Structured logging module for the MEXC SPOT Signal Scanner."""

from __future__ import annotations
import logging
import sys
from typing import Optional


def setup_logger(name: str = "mexc_scanner", level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(level)
        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)
    return logger


logger = setup_logger()


def log_symbol_evaluation(
    symbol: str,
    status: str,
    score: float,
    reason: str,
    win_rate: Optional[float] = None,
    trades: Optional[int] = None,
    profit_factor: Optional[float] = None,
) -> None:
    bt_info = ""
    if win_rate is not None:
        bt_info = f" | BT: {trades} trades, WR={win_rate:.1f}%, PF={profit_factor:.2f}"
    logger.info(
        f"[{symbol:12s}] Status: {status:10s} | Score: {score:4.1f}/100{bt_info} | Reason: {reason}"
    )
