# MEXC Spot Explosion / Transition Scanner — Repaired Build

Read-only scanner for **MEXC Spot USDT pairs**. It sends informational Telegram alerts only; it does not place orders and has no exchange API keys. The system attempts to find three distinct stages: potential base/accumulation, early reversal, and confirmed breakout.

## Important limits

- `Signal score 0–100` is a heuristic ranking, **not a probability of profit**.
- “Accumulation” means a technical pattern consistent with a base; it does not prove institutional buying.
- No strategy backtest or statistical validation has been performed. A working program is not proof of signal quality or profitability.
- The project only calls public MEXC REST market-data endpoints (`ticker/24hr`, `klines`, `depth`). It never sends exchange orders. BTC 1h/4h market context is required by default; if it is unavailable or unclassifiable, the scanner stops rather than silently evaluating signals without it.
- Default mode is **dry run**. Candidate messages are printed to logs, not sent to Telegram, until you explicitly enable sending.

## Install (Windows / Linux)

Use Python 3.10–3.12 (recommended 3.11). Open a terminal in the project directory:

```bash
python -m venv .venv
```

Windows PowerShell:
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m compileall -q src tests
python -m pytest -q
python -m src.runner
```

Linux/macOS:
```bash
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pytest -q
python -m src.runner
```

The scanner needs internet access to the public MEXC REST API. No MEXC account/key is needed.

## Read the first run

The run prints counts for ticker universe selection, classified states, candidates, order-book failures, errors, and the most common rejection reasons. This is intentional: a zero-signal run should show where candidates were rejected instead of silently skipping every symbol. Network/API errors are shown with endpoint context, not credentials.

`python -m src.runner` uses `runtime.dry_run=true` in `config/settings.json`. It prints the complete candidate alert but does not send it.

To send Telegram alerts after reviewing dry-run output:

1. Create a Telegram bot and obtain its token and destination chat ID.
2. Set environment variables `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (or create `.env` based on `.env.example`).
3. Change `runtime.dry_run` to `false` in `config/settings.json`, **or explicitly run** `python -m src.runner --send`.
4. Never publish `.env` or bot credentials. `.env` is git-ignored.

A successful Telegram HTTP 200 is not sufficient by itself: the sender also checks Telegram's JSON `ok` field. Failed messages are not marked as sent.

## Strategy baseline

- Dynamic MEXC USDT spot ticker universe; minimum 24h quote volume is `500,000 USDT` (USD equivalent is approximate); no maximum volume cap; top 120 eligible pairs are checked.
- The strategy is explicitly calibrated for 1h signal candles and 4h context. Other timeframes are rejected by configuration validation rather than silently changing the meaning of 72-hour RS and range windows.
- Early accumulation/reversal requires at least a 12% drawdown from the prior 168 closed 1h-candle highs, plus separate structural conditions. A falling trend by itself is not an early signal.
- The breakout threshold is the actual prior 168 closed 1h-candle high. Support uses the prior 72-candle low. Overhead resistance is the nearest observed high/pivot above price; the code does not manufacture a level by adding an arbitrary percentage. Confirmed pivot highs/lows share the configured `fractal_k` confirmation window.
- Known overhead room below 8% blocks both early and breakout alerts. Headroom reaches 100/100 only at 30% room; unknown resistance receives a conservative score rather than an invented price.
- For USDT pairs, both bid and ask depth must each be at least `3,000 USDT` quote-value within 1%, and estimated slippage on the configured `1,000 USDT` quote-notional must not exceed `0.5%`. USDT is treated as a USD approximation, not asserted to be exactly USD. Missing order-book data blocks a signal by default because depth/slippage cannot be verified.
- Candle freshness is checked (maximum 120 minutes for the signal candle and 6 hours for 4h context). The last closed-candle reference price is compared with the latest ticker; if they differ by more than `3%`, the decision is rejected as a stale entry reference. Messages print both prices and the candle timestamps.
- Relative strength is measured over an elapsed 72-hour interval with matching timestamps. Large timestamp gaps invalidate the measurement; it is not silently treated as a valid 72-candle return. RSI follows Wilder smoothing, and ATR uses Wilder smoothing as well.
- Early and breakout decisions use separate, configurable weights. In a strong BTC selloff, all signal types (including breakouts) need verified relative strength above the configured minimum. The score remains a heuristic rank, not a probability.
- Cooldown deduplication is keyed by symbol + action; a new hourly candle does not bypass the configured four-hour notification window. Early and confirmed-breakout alerts have independent cooldowns.

Thresholds are an initial, unvalidated baseline. Do not interpret them as optimized or calibrated. Signal quality should be judged with logged forward outcomes / backtesting, including fees, slippage, maximum adverse excursion, target-hit ordering, and out-of-sample periods.

## GitHub Actions

- `.github/workflows/ci.yml` runs compile and tests on Python 3.10–3.12.
- `.github/workflows/scanner.yml` supports manual dispatch and an hourly Sunday–Thursday UTC schedule. It stores `scanner.log` and state as workflow artifacts. Scheduled runs only occur from the repository's default branch, and GitHub may delay scheduled workflows.
- Add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` as repository Actions secrets before enabling real delivery.
- The workflow has read-only repository permissions. It does not commit code or change repository files. Cache-based state is best-effort; treat persistent deduplication across independent workflow runs as not guaranteed.
- Dangerous repository-wipe and user-input shell/unzip workflows from the original archive were removed from this repaired copy.

## Project test status

The included unit/regression suite checks scoring paths, RSI edge cases, timestamp-aligned relative strength, invalid OHLC rejection, universe percentage parsing, and state persistence. The latest local test run for this release passed **34 tests**. Passing unit tests does not verify live MEXC connectivity or profitability. The first local run is the live API smoke test; inspect the console diagnostics before enabling Telegram. A live MEXC request could not be verified from the build environment because DNS resolution for `api.mexc.com` failed there; this does not establish that MEXC is unavailable from your machine.
