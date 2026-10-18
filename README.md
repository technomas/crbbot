# MEXC Spot Uptrend Scanner

A read-only MEXC Spot market scanner that ranks potential developing/uptrend setups and can send informational alerts to Telegram. It does **not** place orders.

## Scope and limitations

- Public MEXC Spot market data only.
- No futures, leverage, margin, shorting, exchange keys, or order endpoints.
- Signal quality is a deterministic **0–100 score, not a probability of profit**.
- The initial strategy is a transparent baseline, not a validated profitable strategy.
- The scanner uses completed candles where MEXC supplies `close_time`; exchange API availability and payload compatibility must be verified in your environment.
- The current reward/risk estimate is a simplified level calculation. It does not yet subtract exchange fees/slippage from target and stop calculations and must not be treated as a backtest result.
- No live API scan or Telegram delivery is claimed by this repository-generation step.

## Requirements

Python 3.10–3.12.

```bash
python -m pip install -r requirements.txt
python -m pytest -q
```

## Configure locally

1. Copy `.env.example` to `.env` as a reference.
2. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in your shell environment. The program does not automatically load `.env`; set the variables in your terminal or use your preferred environment loader.
3. Review `config/settings.json`.
4. For a safe first run, set `runtime.dry_run` to `true`. This logs formatted candidate messages without sending them.
5. Run:

```bash
python -m src.runner
```

The scanner needs no MEXC API key. Telegram credentials are only used to send alerts.

## GitHub Actions

- `ci.yml` runs the unit tests on Python 3.10, 3.11 and 3.12.
- `scanner.yml` can be started manually and is scheduled hourly Sunday–Thursday in **UTC**.
- Add repository Actions secrets named `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
- `data/sent_signals.json` is written during a workflow run, but GitHub-hosted runners are ephemeral. Unless state is committed or stored in an external artifact/store, deduplication state will not persist between separate workflow runs. Do not grant write permissions or automate commits without deliberately choosing a persistence design.

## Strategy outline

1. Build a USDT Spot universe from exchange metadata and 24-hour quote volume.
2. Calculate EMA, RSI, ATR, rolling range, and volume features on 4H, 1H and 15M candles.
3. Classify the 4H regime and check a 1H momentum/reclaim setup with 15M refinement.
4. Score the candidate with transparent component points.
5. Apply simple extension and theoretical reward/risk checks.
6. Send a Telegram alert once per symbol/state/1H candle in the local state file.

This is a baseline implementation. It does not yet implement robust pivot-based CHoCH/BOS, point-in-time order blocks, confirmed absorption, a full dynamic-universe backtest, survivorship-bias controls, fee/slippage-adjusted trade simulation, or statistical validation. Those should be implemented and tested before using the signals for real trading decisions.

## Troubleshooting

- If the public MEXC endpoints return an error or changed response schema, the scanner logs the exception and exits/skips the affected symbol.
- If Telegram is enabled but credentials are missing, delivery fails with a configuration error.
- Keep `runtime.dry_run=true` until you have checked API compatibility, signal formatting, and workflow behavior.
