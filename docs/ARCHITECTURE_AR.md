# Deliverable 2 — بنية النظام الجديدة

## 1. هيكل المشروع

```text
.
├── .github/workflows/
│   ├── ci.yml                  # Compile + Ruff + Pytest (Python 3.10–3.12)
│   └── scanner.yml             # تشغيل كل ساعة + تشغيل يدوي + حفظ SQLite State
├── config/settings.json        # إعدادات صارمة لكل الوحدات
├── scanner/
│   ├── __init__.py
│   ├── config.py               # تحميل والتحقق من الإعدادات والأسرار
│   ├── models.py               # Enums وDataclasses (Regime, Stage, Grade, Action, Plan)
│   ├── exchange.py             # MEXC Spot REST client (Read-only)
│   ├── data_quality.py         # تنظيف الشموع وفحص الجودة (Gaps/Stale/Unclosed/OHLC)
│   ├── indicators.py           # مؤشرات رقمية دقيقة (Wilder/EMA seeded/...)
│   ├── structure.py            # Pivots, BOS, CHoCH, Levels, Zones, Sweeps
│   ├── liquidity.py            # Order Book metrics + Liquidity proxy تاريخي
│   ├── features.py             # FeatureEngine متعدد الأطر الزمنية (Causal)
│   ├── regime.py               # RegimeEngine لتصنيف السوق بخمس حالات
│   ├── strategy.py             # تصنيف Stage + Timeframe alignment
│   ├── risk.py                 # TradePlan وNet Risk/Reward بعد التكاليف
│   ├── scoring.py              # تسعة عوامل + عائلات أدلة + أوزان حسب النظام
│   ├── classifier.py           # Grades/Actions + Hard Gates
│   ├── outcomes.py             # تتبع نتائج الإشارات المرسلة (Forward outcomes)
│   ├── state.py                # SQLite: signals, outcomes, scan_runs, dedup
│   ├── telegram.py             # تنسيق عربي + إرسال آمن مع Retry
│   ├── universe.py             # تصفية أزواج USDT السائلة
│   ├── runner.py               # المشغّل الرئيسي
│   ├── backtest.py             # محاكاة تاريخية + مقاييس + Walk-Forward + Monte Carlo
│   └── legacy_adapter.py       # تشغيل استراتيجية src القديمة للمقارنة فقط
├── tools/
│   ├── fetch_history.py        # تنزيل بيانات MEXC التاريخية الحقيقية
│   └── run_backtest.py         # تشغيل Backtest للجديد والقديم + تقارير JSON/CSV
├── tests/
│   ├── test_quant_*.py         # 43 اختبارًا جديدًا (Golden/Invariant/Causal/Integration)
│   └── test_*.py               # اختبارات النظام القديم (تبقى كما هي)
├── docs/                       # تقارير التدقيق والهندسة والاستراتيجية والاختبار
├── backup/                     # نسخة احتياطية من النظام قبل التعديل
├── reports/                    # نتائج Backtest الفعلية (JSON/CSV/تقرير)
├── src/                        # النظام القديم — خط أساس فقط، غير مستخدم في التشغيل
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

## 2. دور كل Module

| Module | المسؤولية | ما لا يفعله |
|---|---|---|
| `exchange.py` | جلب Tickers وKlines وDepth وaggTrades من MEXC العام | لا يرسل أوامر ولا يستخدم مفاتيح تداول |
| `data_quality.py` | إزالة الصفوف غير الصالحة، فحص Gaps وStale وUnclosed وZero Volume | لا يملأ الشموع الناقصة ولا يصنع قيمًا |
| `indicators.py` | حسابات رياضية خالصة مع Warm-up واضح (NaN) | لا يقرأ إعدادات ولا ملفات |
| `structure.py` | Swing Pivots مؤكدة زمنيًا، HH/HL/LH/LL، BOS، CHoCH، Levels، Zones، Sweep | لا ينظر إلى شمعة لم تُغلق |
| `liquidity.py` | Spread, Depth, Imbalance, Slippage من Order Book، وProxy تاريخي للـ Backtest | الـ Proxy ليس Order Book حقيقيًا ويُوسم بذلك |
| `features.py` | بناء Snapshot واحد لكل لحظة قرار من 1D/4H/1H/15M/5M | لا يقرأ أي شمعة `close_time > asof_ms` |
| `regime.py` | تصنيف السوق إلى 5 حالات + تفاصيل القرار | لا يعدّل الإشارة بنفسه |
| `strategy.py` | تحديد Stage ومدى توافق الأطر الزمنية | Stage ليس توصية شراء |
| `risk.py` | Entry/Invalidation/TP1-3 وحساب Net RR بعد الرسوم والانزلاق | لا ينفذ صفقات |
| `scoring.py` | 9 عوامل، أوزان، عائلات أدلة، Caps، Penalties | Score ليس احتمال ربح |
| `classifier.py` | Grade A/B/C/WATCHLIST/NO_TRADE وAction BUY/WATCHLIST/NO_TRADE وبوابات صريحة | لا يتجاوز أي بوابة لإصدار إشارة |
| `state.py` | حفظ كل إشارة ونتيجتها، منع التكرار بفترة Cooldown، سجل التشغيل | لا يعتمد على ملف JSON بسيط |
| `telegram.py` | تنسيق الرسالة العربية وتمييز BUY عن WATCHLIST، وإرسال آمن | لا يسجل التوكن في الأخطاء |
| `outcomes.py` | حساب MFE/MAE ونتيجة الإشارات المرسلة بعد 24/72/168 ساعة | ليس Backtest ولا يثبت الربحية |
| `runner.py` | تنسيق الدورة الكاملة: Universe → Data → Features → Regime → Decision → State → Telegram | لا يولد إشارة إن لم تُستوفَ الشروط |
| `backtest.py` | محاكاة الدخول التالي، Stop/TP، التكاليف، التقسيم الزمني، Monte Carlo | لا يستخدم بيانات مستقبلية في القرار |

## 3. تدفق البيانات (Data Flow)

```text
MEXC Public REST
   │  /ticker/24hr + /exchangeInfo
   ▼
Universe Filter ──► top_n USDT pairs (volume, spread, exclusions)
   │
   ├──► Benchmarks: BTC/USDT + ETH/USDT (1H + 4H)
   │         └──► RegimeEngine (asof_ms) ──► STRONG_BULL/BULL/SIDEWAYS/BEAR/STRONG_BEAR
   │
   ▼ (لكل رمز)
Fetch 1D + 4H + 1H closed candles
   │
   ▼
Clean + Quality Gate (Gaps, Stale, Unclosed, Zero Volume, History)
   │  فشل → Reject + سبب
   ▼
FeatureEngine (1D,4H,1H) → Pre-screen Stage
   │  NO_SETUP/LATE/PUMP → إيقاف مبكر (توفير طلبات)
   ▼
Fetch 15M + 5M + Depth + aggTrades (للإعدادات المرشحة فقط)
   │
   ▼
FeatureEngine كامل → Snapshot(asof_ms) باستخدام الشموع المغلقة فقط
   │
   ▼
Strategy Stage + Alignment ──► Risk Plan ──► Scoring ──► Hard Gates ──► Grade/Action
   │
   ├── NO_TRADE → لا إشارة
   ├── WATCHLIST → رسالة مراقبة مميزة (بدون اعتبارها إشارة شراء)
   └── BUY (A/B فقط + كل البوابات) → Dedup (SQLite) → Telegram
                                              │
                                              ▼
                                     record_signal + mark_sent
                                              │
                                              ▼
                                outcomes.py في التشغيلات اللاحقة
```

## 4. تدفق اتخاذ القرار (Signal Workflow)

1. **Data Admissibility:** لا تدخل أي شمعة غير مغلقة أو غير صالحة إلى الحساب.
2. **Point-in-Time Snapshot:** `FeatureEngine.snapshot(asof_ms)` يختار آخر شمعة `close_time <= asof_ms` لكل إطار.
3. **Stage:** تصنيف المرحلة:
   - `EARLY_ACCUMULATION`
   - `EARLY_REVERSAL`
   - `PRE_BREAKOUT`
   - `CONFIRMED_BREAKOUT`
   - `LATE_EXTENSION` / `PUMP_RISK` / `NO_SETUP`
4. **Plan:** Invalidation من الدعم المؤكد مع حدود ATR، وأهداف من المقاومة/مضاعفات R، ثم Net RR بعد التكاليف.
5. **Score:** 9 عوامل موزونة بأوزان تختلف حسب Market Regime.
6. **Coverage:** تُحسب "عائلات الأدلة المستقلة" الست؛ إذا كانت أقل من 4 عائلات قوية يُمنع BUY، مع Caps على Score.
7. **Hard Gates:** أي فشل يحوّل الإعداد إلى `WATCHLIST` أو `NO_TRADE`، ولا يُرسل BUY.
8. **Dedup:** Cooldown 24 ساعة لأي BUY لنفس الرمز، و6 ساعات لرسائل WATCHLIST لنفس الرمز والمرحلة.
9. **Telegram:** لا تُعلَّم الإشارة كمرسلة إلا إذا أعاد Telegram `HTTP 200` و`ok=true`.
10. **Outcomes:** في التشغيلات التالية تُحدَّث نتائج الإشارات المرسلة فقط.

## 5. إدارة الحالة (State Management)

- ملف SQLite: `data/scanner.db` (يمكن تغييره بـ `--db`).
- الجداول:
  - `signals`: كل إعداد (BUY/WATCHLIST) مع Stage/Grade/Score/Regime/Entry/Stop/Targets/RR/Reasons.
  - `outcomes`: نتيجة كل إشارة عند 24/72/168 ساعة (Return %, MFE %, MAE %, Exit Reason).
  - `scan_runs`: ملخص كل دورة تشغيل.
- منع التكرار يعتمد على `sent=1` و`created_ts`، وليس على رقم الشمعة.
- WAL mode + `wal_checkpoint(TRUNCATE)` قبل الإغلاق لتسهيل نسخ الملف في GitHub Actions.
- في GitHub Actions: `actions/cache/restore` ثم `actions/cache/save` بمفتاح فريد لكل محاولة تشغيل، مع رفع Artifact دائم 30 يومًا.

## 6. معالجة الأخطاء

- **Exchange:** Retry على 429/5xx/Timeout/Connection فقط، مع احترام `Retry-After` وExponential Backoff + Jitter. أخطاء 4xx الأخرى لا تُعاد. رمز 418 يوقف الطلب فورًا. Circuit Breaker بعد 12 فشلًا.
- **Per-symbol isolation:** فشل رمز واحد لا يوقف الدورة؛ يُسجل الخطأ ويُستمر.
- **Benchmark failure:** إذا غاب BTC، يصبح Regime = UNKNOWN، وبوابة UNKNOWN تمنع BUY تلقائيًا.
- **Telegram:** إعادة محاولة على 429/5xx/Network، وفحص `ok=true`، ولا تُعلَّم الإشارة مرسلة عند الفشل.
- **State:** كل العمليات داخل SQLite transactions.

## 7. الأمان

- لا توجد مفاتيح MEXC ولا Endpoint تنفيذ أوامر.
- `TELEGRAM_BOT_TOKEN` و`TELEGRAM_CHAT_ID` من GitHub Secrets أو `.env` محلي غير متعقب.
- الرسائل والأخطاء لا تطبع التوكن.
- تم حذف `delete-files.yml` و`unzip.yml` لأنهما خطران أمنيان.
- `.env` و`data/history` و`data/*.db` مستثناة من Git.
