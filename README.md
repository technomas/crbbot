# MEXC SPOT Quantitative Multi-Timeframe Signal Scanner & Fast Explosion Detection Engine

نظام هندسي وإحصائي متكامل لمسح أسواق **MEXC SPOT** وتوليد إشارات تداول كمية معمارية ثنائية المسار:
- **المسار الأول (Path A):** الاختراق المؤكد بعد كتلة الأوامر المؤسسية (`CONFIRMED BREAKOUT`).
- **المسار الثاني (Path B):** رصد وتجميع ما قبل الانفجار السريع (`PRE-BREAKOUT / FAST EXPLOSION WATCH`) ثم انتظار التأكيد الصريح.

التدفق الصارم متعدد الأطر الزمنية:
$$\text{4H (Macro Trend)} \longrightarrow \text{1H (Confirmation Setup)} \longrightarrow \text{15M (Entry & Execution)}$$
مع بوابة تحقق تاريخي ملزمة عبر **VectorBT** بنسبة فوز $\ge 60\%$، وفصل كامل بين **حالة المراقبة (WATCH)** و**إشارة الشراء (BUY)**.

---

## 📌 المبادئ الأساسية الصارمة (System Principles)

1. **SPOT ONLY:** ممنوع منعاً باتاً أي تعامل مع العقود الآجلة (Futures)، الرافعة المالية (Leverage)، أو التداول بالهامش (Margin).
2. **NO AUTO-TRADING:** النظام تحليلي ورقابي فقط، يرسل إشارات مدروسة ولا ينفذ صفقات مالية مباشرة.
3. **NO BINANCE / STRICTLY MEXC:** مصدر البيانات الوحيد هو منصة MEXC عبر مكتبة CCXT مع عزل الشموع غير المكتملة (Forming Candles).
4. **NO SETUP = NO SIGNAL:** دقة ونقاء الإشارة أهم بكثير من تكرارها.
5. **ZERO LOOK-AHEAD BIAS:** منع كامل لأي تسريب لبيانات الشموع المستقبلية. تأكيد القمم والقيعان مفصول زمنياً ($t_{\text{pivot}} < t_{\text{confirmation}}$)، وحساب وسيط الحجم يعتمد على $\text{Volume.shift(1)}$.
6. **WATCH $\ne$ BUY:** إشعار `PRE-BREAKOUT WATCH` هو إدراج في قائمة المراقبة المبكرة ولا يتضمن أي أمر دخول أو شراء حتى يتحقق الاختراق المؤكد مع الباكتيست.
7. **SPREAD PROTECTION:** حماية تلقائية من الفارق السعري الكبير $\le 0.60\%$ لضمان قابلية التنفيذ الفعلي في أزواج SPOT.
8. **MANDATORY BACKTEST GATE:** لا تُرسل أي إشارة مؤكدة إلا إذا اجتازت الاستراتيجية نفسها على نفس العملة في آخر 500 شمعة شروط:
   - نسبة الفوز (Win Rate) $\ge 60\%$.
   - عدد الصفقات $\ge 20$.
   - عامل الربح (Profit Factor) $\ge 1.20$.
   - التوقع الرياضي (Expectancy) $\ge +0.10R$.
   - ثبات العينة خارج التدريب (Walk-Forward OOS Win Rate $\ge 50\%$).
9. **SIGNAL DEDUPLICATION:** تشفير بصمة الإشارة (Identity Hash) لمنع تكرار إرسال نفس الإشارة في الساعات اللاحقة.

---

## 📐 التعريفات الرياضية والهندسية لمرحلة ما قبل الانفجار (Pre-Breakout Architecture)

### 1. كاشف إنهاك الاتجاه الهابط (Downtrend Exhaustion Detector)
ملف `src/strategy/exhaustion.py`:
- **Decline Magnitude:** هبوط السعر بمقدار لا يقل عن $3.0 \times ATR_{14}$ من قمة نافذة البحث (Lookback 40).
- **Momentum Deterioration:** قياس تراجع سرعة الهبوط عبر مقارنة الهبوط في النصف الثاني بالنصف الأول:
  $$\text{Momentum Ratio} = \frac{\Delta Price_{\text{recent}}}{\max(\Delta Price_{\text{earlier}}, 0.5 \times ATR)} \le 0.70$$
- **Range Contraction:** تقلص متوسط مدى الشموع الحديثة مقارنة بمتوسط الشموع في الاتجاه السابق:
  $$\text{Range Ratio} = \frac{\text{MeanRange}_{\text{recent}}}{\text{MeanRange}_{\text{trend}}} \le 0.75$$
- **Support Clustering:** استقرار القيعان واختبارها المتكرر لنطاق دعم ضيق ($\le 0.8 \times ATR$).

### 2. كاشف انضغاط النطاق والتقلب (Volatility Compression Detector)
ملف `src/strategy/compression.py`:
- حساب النطاق النسبي لكل شمعة:
  $$\text{Range Pct}_t = \frac{\text{High}_t - \text{Low}_t}{\text{Close}_t}$$
- مقارنة وسيط النطاق قصير المدى (10 شموع) بوسيط النطاق طويل المدى (30 شمعة):
  $$\text{Compression Ratio} = \frac{\text{Median}(\text{Range Pct}_{10})}{\text{Median}(\text{Range Pct}_{30})} \le 0.70$$
- النسبة $\le 0.70$ تثبت انكماش التقلب المؤسسي قبل الانفجار.

### 3. كاشف امتصاص البيع (Selling Absorption Detector)
ملف `src/strategy/absorption.py`:
- **Volume Surge:** ارتفاع الحجم مقارنة بالوسيط السابق ($\ge 1.20\times$).
- **Constrained Price Progress:** بالرغم من الحجم المرتفع، لا يتجاوز التراجع السعري عن قمة النافذة نسبة $1.5\%$، مما يثبت وجود طلبات شراء خفية (Limit Buy Orders) تمتص عروض البيع في السوق.
- **Lower Wick Rejection:** ظهور ذيول سفلية تشكل $\ge 30\%$ من مدى الشمعة.

### 4. تسارع الحجم (Volume Acceleration)
ملف `src/indicators/volume.py`:
$$\text{Volume Acceleration} = \frac{\text{Median}(\text{Volume.shift(1).rolling(10)})}{\text{Median}(\text{Volume.shift(1).rolling(50)})}$$
التسارع $\ge 1.10$ يثبت دخول سيولة تدريجية متصاعدة بدون تسريب للشمعة الحالية.

### 5. التحول الهيكلي المبكر (Early Structure Shift)
ملف `src/strategy/market_structure.py`:
- رصد تحول `Early CHoCH` واقتراب الإغلاق من قمة محورية سابقة مؤكدة بنسبة $\ge 98.5\%$ أو تسجيل قاع أعلى مؤكد ($HL$) قبل حدوث الاختراق الكامل.

---

## 🗂 هيكل المشروع (Project Tree)

```
.
├── .github/
│   └── workflows/
│       ├── tests.yml             # فحص Pytest و Ruff Linter التلقائي
│       └── production-scan.yml   # ماسح السوق الساعي الدوري عبر GitHub Actions
│
├── src/
│   ├── config.py                 # المصدر المركزي الوحيد لكافة الحدود والإعدادات
│   ├── models.py                 # نماذج البيانات وأنماط PreBreakoutSetup
│   ├── logger.py                 # نظام السجلات المتقدم
│   ├── analyze_cli.py            # أداة فحص وتحليل أي عملة فردية عبر CLI
│   ├── client_engine.ts          # محرك الفحص المباشر في المتصفح ثنائي المسار
│   │
│   ├── data/
│   │   ├── mexc_client.py        # عميل MEXC مع fetch_closed_ohlcv
│   │   ├── universe.py           # الفلترة الحركية لأسواق SPOT USDT مع حماية السبريد
│   │   ├── data_validator.py     # استبعاد الشموع الناقصة والمكررة وغير المكتملة
│   │   └── cache.py              # ذاكرة التخزين المؤقت
│   │
│   ├── indicators/
│   │   ├── volume.py             # حساب Volume Ratio و Volume Acceleration
│   │   ├── atr.py                # متوسط المدى الحقيقي (Wilder's ATR)
│   │   ├── rsi.py                # مؤشر القوة النسبية (RSI 14)
│   │   ├── divergence.py         # كشف الانفراجات الإيجابية المؤكدة زمنياً
│   │   └── structure.py          # رصد القمم والقيعان المحورية بدون تسريب مستقبلي
│   │
│   ├── strategy/
│   │   ├── exhaustion.py         # كاشف إنهاك الاتجاه الهابط
│   │   ├── compression.py        # كاشف انضغاط النطاق السعري
│   │   ├── absorption.py         # كاشف امتصاص عروض البيع
│   │   ├── pre_breakout.py       # محرك تجميع مرحلة ما قبل الانفجار (WATCH)
│   │   ├── order_block.py        # كشف كتل الأوامر المرتبطة بكسر البنية
│   │   ├── liquidity.py          # كشف وبوابة سحب السيولة والاسترداد
│   │   ├── market_structure.py   # آلة حالة بنية السوق و Early CHoCH
│   │   ├── confirmation.py       # حساب اختراق التأكيد
│   │   ├── invalidation.py       # حساب ومراقبة الإبطال الهبوطي
│   │   └── signal_engine.py      # منسق القرار ثنائي المسار
│   │
│   ├── backtest/
│   │   ├── strategy_adapter.py   # الجسر الموحد: Live Strategy == Backtest Strategy
│   │   ├── vectorbt_engine.py    # محرك الباكتيست التاريخي
│   │   ├── walk_forward.py       # فحص ثبات العينة خارج التدريب (IS vs OOS)
│   │   ├── metrics.py            # حساب Win Rate, PF, Expectancy, Drawdown
│   │   └── validation.py         # بوابة اتخاذ القرار الصارمة
│   │
│   ├── risk/
│   │   ├── position_size.py      # إدارة حجم المركز ورأس المال من config
│   │   └── levels.py             # المصدر الموحد لـ Entry, SL, TP
│   │
│   ├── telegram/
│   │   └── notifier.py           # إرسال إشعارات PRE-BREAKOUT WATCH وإشارات APPROVED
│   │
│   └── run_once.py               # المشغل الساعي للإنتاج مع منع التكرار
│
├── tests/
│   ├── test_exhaustion.py        # اختبارات إنهاك الهبوط
│   ├── test_compression.py       # اختبارات انضغاط النطاق
│   ├── test_absorption.py        # اختبارات امتصاص البيع
│   ├── test_pre_breakout.py      # اختبارات محرك ما قبل الانفجار
│   ├── test_volume.py            # اختبارات تسارع الحجم
│   ├── test_data.py              # اختبارات طبقة البيانات والشموع
│   ├── test_order_block.py       # اختبارات كتل الأوامر
│   ├── test_liquidity.py         # اختبارات سحب السيولة
│   ├── test_divergence.py        # اختبارات الانفراج الإيجابي
│   ├── test_confirmation.py      # اختبارات التأكيد
│   ├── test_invalidation.py      # اختبارات الإبطال
│   ├── test_risk.py              # اختبارات إدارة المخاطر
│   ├── test_signal_engine.py     # اختبارات محرك القرار
│   ├── test_backtest.py          # اختبارات بوابة الباكتيست
│   ├── test_no_lookahead.py      # اختبار منع التسريب المستقبلي
│   ├── test_live_backtest_parity.py # اختبار تطابق النتائج الحية والباكتيست
│   └── test_mtf.py               # اختبار حظر التعارض بين 4H و 15M
│
├── requirements.txt
├── pyproject.toml
└── unpack_project.py
```

---

## 🚀 نماذج الإشعارات والمخرجات

### 1. نموذج إشعار المراقبة المبكرة (PRE-BREAKOUT WATCH - ليست إشارة شراء):
```text
🟡 PRE-BREAKOUT WATCH (EARLY ACCUMULATION)

Symbol: MBK/USDT
Current Price: 0.145000

📉 Downtrend Exhaustion: ✅
🗜 Range Compression: ✅ (Ratio: 0.58)
🛡 Selling Absorption: ✅
💧 Liquidity Sweep & Reclaim: ✅
📈 RSI Bullish Divergence: ✅
⚡ Volume Acceleration: 1.34x
🏛 Structure Shift: Early CHoCH ✅

⭐ Accumulation Score: 82/100
Breakout: ⏳ NOT CONFIRMED YET

Status: 🟡 WAITING FOR CONFIRMATION

⚠️ Attention: This is an early watchlist candidate, NOT a buy signal. No entry should be taken until a confirmed breakout occurs with verified backtest.
```

### 2. نموذج إشارة الشراء المؤكدة (APPROVED SPOT SIGNAL):
```text
🟢 SPOT SIGNAL (MEXC ONLY)
Setup Path: PRE-BREAKOUT ➔ CONFIRMED

🚀 Symbol: MBK/USDT
Direction: 🟢 LONG (Spot Buy)
Macro Alignment: 4H: BULLISH | 1H: BULLISH | 15M: BULLISH

📦 Order Block: 0.142000 - 0.144500
🎯 Confirmation: 0.146200
🛑 Invalidation: 0.139500
📍 Entry Zone: 0.146200 - 0.146600
⛔ Stop Loss: 0.138800 (-5.06%)

🎯 TP1: 0.157300 (1.5R)
🎯 TP2: 0.164700 (2.5R)
🎯 TP3: 0.175800 (4.0R)

💰 Position Size: 197.60 USDT (Max Risk: 1.0%)
⚖️ R:R Ratio: 1 : 1.5
📊 Volume Ratio: 2.15x | Acceleration: 1.34x
📈 RSI Divergence: Bullish Divergence ✅
💧 Liquidity: Sweep + Reclaim ✅
🏛 Market Structure: Bullish BOS ✅

⭐ Signal Score: 85/100

📊 HISTORICAL BACKTEST (VectorBT)
Candles Evaluated: 500
Trades Sample: 24 (Min: 20)
Win Rate: 66.67% (Required >= 60.0%)
Profit Factor: 1.58 (Required >= 1.20)
Expectancy: +0.32R per trade
Max Drawdown: 7.2%
Walk-Forward Stability: PASSED

Decision Gate: ✅ APPROVED

⚠️ Disclaimer: Signal Score is a structural rating, NOT an 80% win probability or guarantee. Spot trading only.
```
