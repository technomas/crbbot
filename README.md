# MEXC Spot Explosion Scanner — Quantitative Rebuild (v3)

نظام تحليل كمي **للقراءة فقط** لسوق MEXC Spot (أزواج USDT). يبحث عن إعدادات مبكرة محتملة (تجميع، انعكاس، قبل اختراق) واختراقات مؤكدة، ثم يرسل تنبيهات Telegram. **لا ينفذ أي أوامر ولا يحتاج مفاتيح MEXC.**

> **تنبيه:** `Signal Score` هو ترتيب متعدد العوامل وليس احتمال ربح. لا يوجد تحويل للنتيجة إلى Win Probability. راجع [حدود الاستراتيجية](docs/STRATEGY_AR.md#8-حدود-الاستراتيجية-الصريحة).
>
> **نتيجة الاختبار التاريخي الحالية غير ناجحة:** 18 صفقة، Win Rate 16.67%، Profit Factor 0.41، Expectancy -2.36%، وصفقة واحدة فقط في OOS. لذلك يبقى `runtime.allow_send=false` ولا يُنصح بتفعيل الإرسال قبل تحسين الاستراتيجية والتحقق منها على Holdout جديد. التفاصيل في [تقرير الاختبار](docs/TESTING_REPORT_AR.md).

## ما الجديد؟

- نظام جديد في `scanner/`، مع الاحتفاظ بـ `src/` القديم كخط أساس للمقارنة فقط.
- 5 أطر زمنية: `1D`, `4H`, `1H`, `15M` (إلزامي للشراء) و`5M` (اختياري).
- مؤشرات دقيقة: Wilder RSI/ATR/ADX، EMA بـ SMA seed، RVOL بـ Quote Volume، CMF، OBV، MACD، Bollinger، VWAP.
- بنية سوق Point-in-Time: Pivots مؤكدة، HH/HL، BOS، CHoCH، Levels، Zones، Sweeps، Volume Profile.
- Market Regime بخمس حالات، ويؤثر في الأوزان والحدود والبوابات.
- Score من 9 عوامل في 6 عائلات أدلة مستقلة، مع Caps ومنع تضخيم الأدلة المترابطة.
- Grades: `A`, `B`, `C`, `WATCHLIST`, `NO_TRADE`؛ Actions: `BUY`, `WATCHLIST`, `NO_TRADE`.
- Risk Plan مع Net RR بعد الرسوم والانزلاق.
- حالة SQLite (`signals`, `outcomes`, `scan_runs`) ومنع تكرار بفترة Cooldown.
- Backtest تاريخي حقيقي من MEXC + Walk-Forward + Out-of-Sample + Monte Carlo + اختبارات حساسية/إزالة عوامل.
- GitHub Actions: فحص كل ساعة + CI + حماية الأسرار.
- حُذفت Workflows الحذف وفك الضغط ذات صلاحيات الكتابة؛ التشغيل المجدول أصبح Dry Run.

## التقارير

- [Deliverable 1 — تقرير التدقيق](docs/AUDIT_REPORT_AR.md)
- [Deliverable 2 — البنية الجديدة](docs/ARCHITECTURE_AR.md)
- [Deliverable 3 — الاستراتيجية الجديدة](docs/STRATEGY_AR.md)
- [تقرير الاختبار والأداء السابق](docs/TESTING_REPORT_AR.md)
- [تقرير تدقيق الكود بعد الإصلاح](docs/CODE_AUDIT_REPORT_AR.md)
- [تقرير الحسابات المالية](docs/FINANCIAL_CALCULATIONS_REPORT_AR.md)
- [تقرير الاستراتيجية الكمية](docs/QUANTITATIVE_STRATEGY_REPORT_AR.md)
- [تقرير التحقق من Backtest](docs/BACKTEST_VALIDATION_REPORT_AR.md)
- [سجل الإصلاحات](docs/REPAIR_CHANGELOG_AR.md)

## التثبيت

Python 3.10–3.12 (تم التحقق محليًا على 3.10.22 و3.12.3، وCI يغطي 3.10/3.11/3.12).

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m compileall -q scanner src tests tools
ruff check scanner tests tools
pytest -q
```

## التشغيل المحلي (Dry Run)

الوضع الافتراضي لا يرسل أي رسالة Telegram، حتى لو مررت `--send`، لأن `runtime.allow_send=false` في `config/settings.json`.

```bash
python -m scanner.runner --dry-run --max-symbols 5
python -m scanner.runner --symbols BTC/USDT,ETH/USDT --dry-run
```

مخرجات التشغيل:

- ملخص `[UNIVERSE]`, `[MARKET]`, `[SUMMARY]`، وأسباب الرفض.
- رسائل Dry-Run كاملة للمرشحين.
- `data/scanner.db` (SQLite) و`data/decisions.jsonl`.

## تفعيل إرسال Telegram

1. أنشئ Bot عبر BotFather واحصل على Token، وحدد Chat ID.
2. أضف `TELEGRAM_BOT_TOKEN` و`TELEGRAM_CHAT_ID` في GitHub Secrets (أو `.env` محلي غير متعقب).
3. الإرسال معطل افتراضياً. لا تغيّر `runtime.allow_send` إلى `true` إلا بعد اعتماد نتائج اختبار مستقلة وفهم مخاطر الإرسال.
4. عند اعتماد الإرسال مستقبلاً، يكون التشغيل اليدوي مع `confirm_send=true` فقط، أو محلياً:

```bash
python -m scanner.runner --send
```

**قفلان مستقلان:** `runtime.allow_send=true` في الإعدادات + `--send`. التشغيل المجدول لا يمرر `--send` مطلقاً، ويبقى Dry Run حتى لو تغيرت الإعدادات؛ الإرسال اليدوي يحتاج إلى تأكيد صريح.

رسالة `WATCHLIST` تبدأ بـ `👀 مراقبة فقط — WATCHLIST (ليست إشارة شراء)` وتختلف بوضوح عن `🟢 إشارة شراء مؤكدة — BUY SIGNAL`.

## GitHub Actions

- `.github/workflows/scanner.yml`:
  - يعمل كل ساعة بوضع Dry Run فقط: `cron: "0 * * * *"`.
  - تشغيل يدوي مع `confirm_send` و`max_symbols`؛ الإرسال يتطلب أيضاً قفل الإعدادات.
  - `permissions: contents: read` فقط.
  - يستعيد `data/scanner.db` من Cache ثم يحفظه بعد التشغيل، ويرفع Artifact لمدة 30 يومًا.
- `.github/workflows/ci.yml`: Compile + Ruff + Pytest على Python 3.10/3.11/3.12.
- ملاحظة: Cache في GitHub Actions ليس قاعدة بيانات دائمة؛ قد تفقد حالة منع التكرار عند حذف الكاش. لا تعتمد عليه كتخزين دائم للإنتاج.

## تشغيل Backtest

```bash
python tools/fetch_history.py --days 240 --warmup-days 135 --top 16
python tools/run_backtest.py --history data/history --out reports --oos-days 45 --systems new --workers 2
python tools/run_backtest.py --history data/history --out reports --oos-days 45 --systems legacy --workers 2
python tools/run_research.py --history data/history --out reports/research_results.json --symbols 5 --days 45 --workers 2
python tools/write_test_report.py --results reports/backtest_results.json --research reports/research_results.json --out docs/TESTING_REPORT_AR.md
```

- `fetch_history.py` ينزّل شموع MEXC الحقيقية إلى `data/history/` (غير متعقبة في Git).
- `run_backtest.py` يشغّل الاستراتيجية الجديدة والقديمة على نفس البيانات ونفس نموذج التنفيذ والتكاليف.
- النتائج التفصيلية في `reports/backtest_results.json` وملفات CSV.

## إعدادات مهمة

| Key | Default | المعنى |
|---|---|---|
| `universe.top_n` | 80 | عدد الأزواج الأعلى في Quote Volume التي تُفحص |
| `universe.min_quote_volume_24h` | 1,000,000 | حد السيولة الأدنى |
| `strategy.min_rvol_breakout` | 1.5 | RVOL المطلوب للاختراق المؤكد |
| `risk.min_rr_net_buy` | 1.5 | أدنى Net RR بعد التكاليف |
| `risk.min_rr_net_a` | 1.8 | أدنى Net RR لتصنيف A |
| `scoring.grades` | A=82, B=72, C=62, W=48 | حدود التصنيف |
| `runtime.allow_send` | false | القفل الرئيسي للإرسال |
| `runtime.max_signals_per_run` | 5 | أقصى BUY في الدورة |
| `state.buy_cooldown_hours` | 24 | منع تكرار BUY لنفس الرمز |

## بنية سريعة

```text
scanner/      النظام الجديد (exchange, data_quality, indicators, structure, liquidity,
              features, regime, strategy, risk, scoring, classifier, outcomes, state,
              telegram, universe, runner, backtest, legacy_adapter)
tools/        fetch_history, run_backtest, run_research, write_test_report
src/          النظام القديم — Baseline فقط
tests/        اختبارات الوحدة والتكامل والـ Causality
docs/         التقارير العربية
backup/       نسخة احتياطية من النظام قبل التعديل
reports/      نتائج Backtest الفعلية
```

## قيود يجب معرفتها

- الـ Backtest يستخدم Liquidity Proxy من الشموع، وليس Order Book تاريخيًا.
- Universe قائمة حالية لأعلى الأزواج سيولة؛ يوجد Survivorship Bias جزئي.
- Stop/TP داخل نفس الشمعة يُحسم بـ Stop-First (متحفظ).
- `Score` ليس احتمال ربح، ولم تتم معايرته إحصائيًا كـ Probability.
- النظام لا ينفذ صفقات ولا يقدم نصيحة مالية.
