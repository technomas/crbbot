# MEXC Spot Explosion / Transition Scanner — Repaired Build

Read-only scanner for **MEXC Spot USDT pairs**. It sends informational Telegram alerts only; it does not place orders and has no exchange API keys. The system attempts to find three distinct stages: potential base/accumulation, early reversal, and confirmed breakout.

## Important limits

- `Signal score 0–100` is a heuristic ranking, **not a probability of profit**.
- “Accumulation” means a technical pattern consistent with a base; it does not prove institutional buying.
- No strategy backtest or statistical validation has been performed. A working program is not proof of signal quality or profitability.
- The project only calls public MEXC REST market-data endpoints (`ticker/24hr`, `klines`, `depth`). It never sends exchange orders.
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
python -m pip install -r 
requirements-dev.txt
python -m compileall -q src tests
python -m pytest -q
python -m src.runner --max-symbols 10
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

To send Telegram alerts, TWO independent locks must both allow it:

1. Set `runtime.allow_send` to `true` in `config/settings.json`.
2. Pass the `--send` flag explicitly: `python -m src.runner --send`.

Either lock alone is not enough. A legacy `runtime.dry_run: true`, if present,
acts as an additional kill switch. Default configuration sends nothing.

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` as environment variables or
GitHub Actions secrets. A local `.env` is optional and is git-ignored.

1. Create a Telegram bot and obtain its token and destination chat ID.
2. Set environment variables `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (or create `.env` based on `.env.example`).
3. Change `runtime.dry_run` to `false` in `config/settings.json`, **or explicitly run** `python -m src.runner --send`.
4. Never publish `.env` or bot credentials. `.env` is git-ignored.

A successful Telegram HTTP 200 is not sufficient by itself: the sender also checks Telegram's JSON `ok` field. Failed messages are not marked as sent.

## Strategy baseline

- Dynamic USDT spot ticker universe; minimum 24h quote volume is `$500,000`; no maximum volume cap; top 120 eligible pairs are checked.
- 1h candles define the setup; 4h candles define context; only candles whose close time has passed are used.
- Early setup and breakout use separate scoring weights.
- The scanner does not require every early setup to already be in an established uptrend; that would contradict the goal of detecting transition from a downtrend.
- Missing order-book data is reported and receives a conservative score; it no longer automatically blocks every early candidate. Excessive observed ticker spread remains a rejection gate.
- Duplicate fingerprint is stable `symbol + action`; the configured cooldown prevents changing candle timestamps or prices from bypassing deduplication.
- If no objectively observed higher resistance exists, headroom is marked unknown/zero rather than inventing a resistance level to improve the score.

Thresholds are an initial, unvalidated baseline. Do not interpret them as optimized or calibrated. Signal quality should be judged with logged forward outcomes / backtesting, including fees, slippage, maximum adverse excursion, target-hit ordering, and out-of-sample periods.

## GitHub Actions

- `.github/workflows/ci.yml` runs compile and tests on Python 3.10–3.12.
- `.github/workflows/scanner.yml` supports manual dispatch and an hourly Sunday–Thursday UTC schedule. Scheduled runs only occur from the repository's default branch, and GitHub may delay scheduled workflows.
- Add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` as repository Actions secrets before enabling real delivery.
- The workflow has read-only repository permissions. It does not commit code or change repository files. Cache-based state is best-effort; treat persistent deduplication across independent workflow runs as not guaranteed.
- Dangerous repository-wipe and user-input shell/unzip workflows from the original archive were removed from this repaired copy.

## Project test status

The included unit/regression suite checks scoring paths, RSI edge cases, timestamp-aligned relative strength, invalid OHLC rejection, universe percentage parsing, and state persistence. Passing unit tests does not verify live MEXC connectivity or profitability. The first local run is the live API smoke test; inspect the console diagnostics before enabling Telegram.

## Historical CSV backtest (offline, no API calls)

The project includes `tools/backtest_csv.py` to replay the scanner on local OHLCV CSVs. Each CSV must have columns `timestamp,open,high,low,close,volume`; `timestamp` is the candle **open** time in UTC (ISO-8601 or Unix seconds/milliseconds). Supply coin 1h, coin 4h, and BTC 1h datasets:

```bash
python tools/backtest_csv.py \
  --coin-1h data/ABC_1h.csv \
  --coin-4h data/ABC_4h.csv \
  --btc-1h data/BTC_1h.csv \
  --symbol ABC/USDT --horizon 24 --out reports/ABC_trades.csv
```

The replay only exposes candles after their close time, enters at the next 1h candle open, subtracts configured round-trip fee/slippage estimates, and resolves same-candle stop/target collisions as stop-first. It is a research harness, not proof of profitability. Validate many symbols, multiple market regimes, minimum trade counts, and a strictly out-of-sample period before considering any live alerting.
