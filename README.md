# MEXC SPOT Signal System

نظام هندسي متقدم لاكتشاف الفرص المبكرة (Early Bullish Transition) في سوق العملات الرقمية الفوري (SPOT) على منصة MEXC.
النظام لا ينفذ صفقات تلقائيًا، بل يقوم بالتحليل الهيكلي، اكتشاف السيولة، وتوليد إشارات تحليلية عالية الجودة وإرسالها عبر Telegram.

## Architecture
- **Data Layer**: Async MEXC API Client with retries and rate limit handling.
- **Scanner**: Dynamic universe selection based on liquidity and volume.
- **Analysis Engines**: (Phase 2) Market Structure, Liquidity, Volume, Momentum.
- **Strategy & Risk**: (Phase 3) Scoring, Signal Validation, Dynamic R/R calculation.

## Installation
```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill in your Telegram credentials in .env
```

## Local Execution
```bash
python run_once.py
```

## Testing
```bash
pytest tests/ -v
```

## CI/CD
- `tests.yml`: Runs unit tests on every push/PR.
- `production-scan.yml`: Runs the full scanner via `workflow_dispatch` or external cron.

## Disclaimer
هذا النظام للأغراض التحليلية والتعليمية فقط. لا يوجد ضمان للربح. تداول العملات الرقمية ينطوي على مخاطر عالية.
