# Deliverable 3 — الاستراتيجية الكمية الجديدة

> هذا المستند يشرح ما يفعله الكود فعليًا في `scanner/`. لا توجد مؤشرات مضافة للاستعراض، ولا تُستخدم أي عتبة لمؤشر واحد كإشارة شراء مستقلة.

## 1. المبدأ العام

القرار يمر بأربع طبقات مستقلة:

1. **Stage:** ما نوع الإعداد؟ (تجميع مبكر / انعكاس مبكر / قبل اختراق / اختراق مؤكد / متأخر / خطر ضخ).
2. **Plan:** أين الدخول والإبطال والأهداف؟ وما Net RR بعد الرسوم والانزلاق؟
3. **Score:** 9 عوامل في 6 عائلات أدلة مستقلة.
4. **Hard Gates:** شروط إلزامية؛ إذا فشل أي منها لا يوجد BUY.

**NO SETUP = NO SIGNAL.** و**Score ليس احتمال نجاح.** لا يوجد تحويل لـ Win Probability لأن ذلك يحتاج معايرة مستقلة على بيانات تاريخية كافية، وهي غير متاحة.

## 2. الأطر الزمنية واستخدامها

| Timeframe | Purpose | الاستخدام الفعلي في الكود |
|---|---|---|
| `1D` | الاتجاه والسياق التاريخي | `bias_1d` عبر Close/EMA50/EMA200 + Structure Trend؛ إلزامي |
| `4H` | البنية، التجميع، بداية الانعكاس | Pivots/Levels/CHoCH/BOS، Range/ATR Contraction، Volume Dry-up، Absorption، VCP، Volume Profile |
| `1H` | التأكيد، الزخم، الحجم، الاختراق | RVOL، CMF، OBV، MACD، RSI، ADX، Levels، Sweep، Anchored VWAP، RS |
| `15M` | توقيت الدخول والتأكيد | Bias, RVOL → إلزامي لإشارة BUY |
| `5M` | تأكيد إضافي اختياري | Bias اختياري؛ لا يمنع إلا كتحذير |

**قاعدة الإغلاق:** يُستخدم فقط ما يحقق `close_time <= asof_ms`. الشمعة الحالية غير المكتملة لا تدخل في الحساب.

## 3. المؤشرات والصيغ الرياضية

### 3.1 المتوسطات والمؤشرات

- **EMA (SMA-seeded):**
  `EMA_n[0] = SMA(close, n)` ثم `EMA[t] = α·close[t] + (1-α)·EMA[t-1]` حيث `α = 2/(n+1)`. القيم قبل التسخين NaN.
- **Wilder RSI:**
  `gain = max(Δclose,0)`, `loss = max(-Δclose,0)`، ثم `avg_gain = RMA(gain, n)` و`avg_loss = RMA(loss, n)` حيث `RMA[t] = RMA[t-1] + (1/n)(x[t]-RMA[t-1])`.
  `RSI = 100 - 100/(1 + avg_gain/avg_loss)`، مع حالات حدودية: بلا خسائر → 100، بلا أرباح → 0، بلا حركة → 50. أول قيمة صالحة عند `t = n`، وما قبلها NaN.
- **True Range:** `TR = max(High-Low, |High-PrevClose|, |Low-PrevClose|)`.
- **ATR (Wilder):** `ATR = RMA(TR, 14)`، وليس SMA.
- **ADX:** `+DM`, `-DM`, ثم `+DI = 100·RMA(+DM)/ATR`, `-DI = 100·RMA(-DM)/ATR`, `DX = 100·|+DI - -DI|/(+DI + -DI)`, `ADX = RMA(DX, 14)`.
- **Bollinger:** Middle = SMA20، Upper/Lower = Middle ± 2·StdPop(20)، Width = `(Upper-Lower)/Middle×100`.
- **MACD:** `EMA12 - EMA26`, Signal = `EMA9(MACD)`, Hist = `MACD - Signal`.
- **OBV:** تراكم Volume (Quote) بإشارة تغير Close.
- **CMF(20):** `Σ(MFM×Volume) / Σ(Volume)` حيث `MFM = ((Close-Low)-(High-Close))/(High-Low)`.
- **MFI(14):** تدفق نقدي موجب/سالب على Typical Price × Volume.
- **VWAP:** Rolling 20 على Typical Price × Quote Volume، و**Anchored VWAP** من آخر Swing Low مؤكد.
- **Volume Profile:** توزيع حجم الشمعة بالتساوي على مدى `High-Low`، مع POC وValue Area 70%.
- **RVOL:** `QuoteVolume[t] / median(QuoteVolume[t-20..t-1])`، أي أن الشمعة الحالية مستبعدة من الأساس.

### 3.2 بنية السوق (Point-in-Time)

- **Fractal Pivot** عند `i` يتأكد فقط عند `i+k` (`k=3`). لذلك `confirmed_idx = i+k`، وأي Pivot لا يُستخدم قبل تأكيده.
- **HH/HL/LH/LL** من آخر ثلاثة Swing Highs وLows مؤكدة.
- **Trend:** `UP` إذا HH+HL، `DOWN` إذا LH+LL، وإلا `RANGE`.
- **BOS Up:** إغلاق فوق آخر Swing High مؤكد. **BOS Down:** إغلاق تحت آخر Swing Low.
- **CHoCH Up:** BOS Up في سياق هبوطي/عرضي (LH أو LL أو Trend=DOWN). **CHoCH Down:** العكس.
- **Levels:** تجميع Pivots في مجموعات بمسافة `0.35×ATR`، مع Touches وRecency Strength. Resistance = أقرب Level فوق Close، Support = أقرب Level تحته.
- **Prior Resistance:** أقرب Level كان فوق Close السابق ثم أصبح Close الحالي فوقه (مرجع الاختراق).
- **Supply/Demand Zones:** نطاق حول أقرب Level (`±0.35 ATR` تقريبًا) للاستخدام كسياق، وليس كأمر تنفيذ.
- **Liquidity Sweep / Spring:** كسر Low لمستوى دعم ثم إغلاق فوقه، مع RVOL ≥ 1.2 وعدم كسر المستوى لاحقًا.
- **Absorption:** `Effort% × (1 - clip(|نتيجة الحركة|/1.5 ATR,0,1)) × موقع الإغلاق`، أي جهد حجم مرتفع مع نتيجة سعرية محدودة. هذا **وصف سلوكي** ولا يثبت وجود "حيتان" أو مؤسسات.

### 3.3 Relative Strength

- لكل فترة `p ∈ {24, 72, 168}` ساعة:
  `RS_p = (ln(Close_coin[t]/Close_coin[t-p]) - ln(Close_BTC[t]/Close_BTC[t-p])) × 100`
- تُحسب أيضًا `RS_ETH_24` و`RS_ETH_72` بعد محاذاة Timestamps تطابقًا تامًا.
- إذا لم تتطابق Timestamps أو لم يوجد إغلاق عند `t`، تكون القيمة `None` ولا تُستبدل بصفر.

### 3.4 Liquidity (لقطة لحظية)

من `/api/v3/depth`:

- `Spread% = (BestAsk - BestBid) / Mid × 100`.
- `Bid/Ask Depth` = مجموع `Price×Qty` داخل ±1% من أفضل سعر.
- `Imbalance = (BidDepth - AskDepth)/(BidDepth + AskDepth)`.
- **Market-Buy Probe** بقيمة 1000$: تنفيذ تدريجي على مستويات Ask؛
  `Buy Impact% = (BuyVWAP/BestAsk - 1)×100` (تأثير نقي)،
  `Execution Cost% = (BuyVWAP/Mid - 1)×100` (تأثير + نصف Spread)، وهو المستخدم كتقدير Slippage.
- `full_fill` يوضح هل الكتاب يغطي المبلغ كاملًا. لا يوجد Sentinel مثل 999.

**تحذير:** Order Book لقطة حالية؛ يمكن سحب الأوامر، ولذلك لا يُستنتج منه نية المؤسسات. وفي الـ Backtest لا يوجد Order Book تاريخي؛ يُستخدم Proxy من Quote Volume وRange صريح وموسوم `source="proxy"`.

### 3.5 Market Regime

`RegimeEngine` يحسب لكل من BTC وETH (4H):

- `score = 1.5·sign(Close - EMA50) + 1.0·sign(EMA50 - EMA200) + 0.5·sign(Close - EMA200) + 1.5·clip(Ret24_ATR / 1.5, -1, 1)`
- ثم `score ×= (0.75 + 0.5×clip(ADX/36,0,1))`.
- `Ret24_ATR = (Close[t] - Close[t-6]) / ATR14` لأن 6 شموع 4H = 24 ساعة.
- `composite = 0.65×BTC + 0.35×ETH` إذا توفر ETH.
- التصنيف: `≥2.4 STRONG_BULL`، `≥0.8 BULL`، `≤-2.4 STRONG_BEAR`، `≤-0.8 BEAR`، غير ذلك `SIDEWAYS`. غياب BTC → `UNKNOWN`.

**تأثير Regime ليس معلوماتيًا فقط:**

- يغيّر مضاعفات أوزان العوامل في Score (جدول 4.3).
- يغيّر الحد الأدنى المطلوب للـ Score وNet RR.
- يفرض حدًا أدنى لـ RS مقابل BTC في BEAR/STRONG_BEAR.
- `UNKNOWN` يمنع BUY.

## 4. مراحل الإعداد (Stages)

تُطبَّق بالترتيب التالي:

1. **PUMP_RISK:** RVOL ≥ 4 وRange ≥ 8% وRun-up ≥ 25% → NO_TRADE.
2. **LATE_EXTENSION:** Run-up من آخر Swing Low مؤكد > 35%، أو Close فوق Prior Resistance بأكثر من 2.5 ATR → NO_TRADE.
3. **CONFIRMED_BREAKOUT:**
   - Close > Prior Resistance،
   - `(Close - PriorResistance)/ATR ≥ 0.15`،
   - RVOL ≥ 1.5،
   - Close Location في الشمعة `(Close-Low)/(High-Low) ≥ 0.60`.
4. **EARLY_REVERSAL:**
   - سياق انتقالي: Trend 4H ليس UP أو CHoCH Up أو 1D ليس BULL،
   - 4H: CHoCH Up أو (Higher Low + Bias غير BEAR + إغلاق فوق EMA)،
   - 1H: (CHoCH Up أو Higher Low) + Close فوق EMA20،
   - Bias 1H ليس BEAR، والامتداد من Swing Low ≤ 4 ATR.
5. **PRE_BREAKOUT:**
   - Resistance موجودة والمسافة إليها ≤ 2.5 ATR و≤ 4%،
   - Higher Low على 4H،
   - انكماش Range أو ATR على 4H (Ratio ≤ 0.95)،
   - Volume Dry-up ≤ 0.95 أو Absorption ≥ 0.40،
   - Bias 4H و1H ليس BEAR.
6. **EARLY_ACCUMULATION:**
   - (Range Contraction ≤ 0.85 أو ATR Contraction ≤ 0.90) على 4H،
   - Higher Low على 4H،
   - (Volume Dry-up ≤ 0.85 أو Absorption ≥ 0.45 أو Sweep موجود)،
   - Run-up ≤ 20%،
   - Close قريب من Support (≤ 2 ATR) أو داخل Value Area أو Bias 4H = NEUTRAL.
7. **NO_SETUP** لغير ذلك.

## 5. تسجيل العوامل (Scoring)

### 5.1 العوامل التسعة

| Factor | ما يقيسه | مدخلات مستقلة رئيسية |
|---|---|---|
| `structure` | جودة البنية | HH/HL على 4H، CHoCH/BOS، Bias 1D/4H، موقع 1H من EMA |
| `accumulation` | أدلة قاعدة/تجميع | Range/ATR Contraction، Volume Dry-up، Absorption، Sweep، VCP، Higher Low |
| `volume` | قوة الحجم والتدفق | RVOL (Quote)، Percentile، CMF، OBV Slope، RVOL 4H، RVOL 15M، Taker Flow إن وجد |
| `relative_strength` | القوة النسبية | RS مقابل BTC (24/72/168) وETH (72)، مع مكافأة استمرارية |
| `liquidity` | جودة السيولة | Spread، Depth، Slippage، Imbalance (أو Proxy موسوم في Backtest) |
| `momentum` | الزخم | MACD Hist وSlope، RSI Slope، DI Spread، ADX، Momentum Acceleration، 15M، VWAP |
| `breakout_quality` | جودة الاختراق/الإعداد | RVOL، Close Location، Touches، Headroom، Upper Wick، بعد الاختراق عن المقاومة، Bias 4H، RS، CMF |
| `risk_reward` | جودة الدخول | Net RR إلى TP1، Stop Distance/ATR، بعد السعر عن EMA20 (مطاردة) |
| `regime` | توافق المرحلة مع السوق | Matrix Stage × Regime + تعديل RS في BEAR/STRONG_BEAR |

### 5.2 الأوزان الأساسية

| Factor | Weight |
|---|---:|
| structure | 0.16 |
| accumulation | 0.12 |
| volume | 0.13 |
| relative_strength | 0.12 |
| liquidity | 0.10 |
| momentum | 0.10 |
| breakout_quality | 0.11 |
| risk_reward | 0.09 |
| regime | 0.07 |

الأوزان ليست "محسوبة إحصائيًا" ولا مُحسّنة على بيانات الاختبار. هي **First Principles Priors** مبنية على دور كل عامل في الإعداد، ثم تُضرب في مضاعفات Regime وتُعاد الـ Normalization. تم اختبار حساسية النتائج وتأثير إزالة العوامل في التقرير الخامس.

### 5.3 مضاعفات الأوزان حسب Regime

| Regime | Structure | Accumulation | Volume | RS | Liquidity | Momentum | Breakout | Risk/Reward | Regime |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| STRONG_BULL | 0.90 | 0.80 | 1.00 | 0.90 | 1.00 | 1.00 | 1.20 | 1.00 | 1.00 |
| BULL | 1.00 | 0.95 | 1.00 | 0.95 | 1.00 | 1.00 | 1.10 | 1.00 | 1.00 |
| SIDEWAYS | 1.00 | 1.25 | 1.00 | 1.00 | 1.00 | 0.90 | 0.80 | 1.00 | 1.00 |
| BEAR | 0.90 | 1.15 | 1.00 | 1.30 | 1.00 | 0.90 | 0.75 | 1.00 | 1.10 |
| STRONG_BEAR | 0.80 | 1.00 | 1.00 | 1.50 | 1.10 | 0.80 | 0.60 | 1.00 | 1.30 |
| UNKNOWN | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |

### 5.4 منع تضخيم الأدلة المترابطة

- تُجمع العوامل في **6 عائلات أدلة**:
  1. `trend_structure` = structure
  2. `demand_base` = accumulation
  3. `volume_flow` = volume
  4. `relative_strength` = relative_strength
  5. `trigger` = max(momentum, breakout_quality)
  6. `risk_regime` = min(risk_reward, regime)
- عدد العائلات التي درجتها ≥ 50 يُسمى `evidence_families`.
- إذا كانت العائلات ≤ 2 → `Score ≤ 60`. إذا كانت = 3 → `Score ≤ 76`. إذا كانت ≥ 4 لا يوجد Cap.
- **BUY يتطلب ≥ 4 عائلات** و**≥ 4 عوامل فردية ≥ 50**.
- هذا يمنع سيناريو "RSI + Volume + MACD كلها تقيس نفس الشيء" من إنتاج Score عالٍ.

### 5.5 التصنيفات

| Grade | Score | المعنى |
|---|---|---|
| A | ≥ 82 | فرصة قوية (لكن ليست احتمال ربح) |
| B | ≥ 72 | فرصة جيدة |
| C | ≥ 62 | مرشح Watchlist |
| WATCHLIST | ≥ 48 | يحتاج تأكيدًا إضافيًا |
| NO_TRADE | < 48 أو لا إعداد | لا صفقة |

### 5.6 بوابات BUY الإلزامية

لا يوجد `BUY` إلا إذا تحققت **كل** الشروط:

1. Stage ∈ {Early Accumulation, Early Reversal, Pre-Breakout, Confirmed Breakout}.
2. Grade Provisional ∈ {A, B} و`Score ≥ 72 + min_buy_score_add(regime)`:
   - SIDEWAYS +2، BEAR +4، STRONG_BEAR +6، UNKNOWN يمنع.
3. `evidence_families ≥ 4` و`factors_above_50 ≥ 4`.
4. Plan موجود وNet RR ≥ `1.5 + min_rr_add(regime)`؛ وإذا Grade=A فكذلك ≥ 1.80.
5. Relative Strength متاح (`rs_valid`). في BEAR: RS72 > 0؛ في STRONG_BEAR: RS72 ≥ 4؛ مع +0.25 RR في BEAR و+0.5 في STRONG_BEAR.
6. Liquidity:
   - Live: Order Book حقيقي مطلوب، Spread ≤ 0.6%، Depth ≥ 3000$، Slippage ≤ 0.5%، Full Fill.
   - Backtest: Proxy موسوم، وبنفس حدود Spread/Depth/Slippage التقديرية.
7. Alignment (15M إلزامي):
   - Confirmed Breakout: 1D ≠ BEAR، 4H ≠ BEAR، 1H ≠ BEAR، 15M ≠ BEAR، لا يوجد تعارض.
   - Early Reversal: 4H ≠ BEAR، 1H ≠ BEAR، 15M ≠ BEAR، مع CHoCH/Higher Low على 4H.
   - Pre-Breakout: 4H ≠ BEAR، 1H ≠ BEAR، 15M ≠ BEAR.
   - Early Accumulation: 1H ≠ BEAR، 15M ≠ BEAR.
8. لا تعارض بين 4H و1H و15M.
9. Confirmed Breakout: Headroom (إذا كانت Resistance العليا معروفة) ≥ 4%.
10. Telegram Credentials موجودة وقت الإرسال الفعلي.

إذا فشل أي شرط: الإعداد يبقى `WATCHLIST` (إن كان Score ≥ 48) أو `NO_TRADE`. **لا يُرسل BUY أبدًا عند فشل بوابة.**

## 6. خطة الصفقة (Risk Engine)

- `ATR` من 1H.
- `structural_stop = Support - 0.25×ATR` إذا كان Support تحت Close، وإلا `Close - 1×ATR`.
- `stop_distance = clip(Close - structural_stop, 0.60×ATR, 2.50×ATR)`.
- `Invalidation = Close - stop_distance`.
- `Risk = Close - Invalidation`.
- **TP1:** أقرب Resistance عليا ضمن نطاق `(0.5R, 3R)`؛ وإلا `Close + 2.0R`.
- **TP2:** `max(Close + 3.0R, TP1 + 0.5R)`.
- **TP3:** `max(Close + 5.0R, TP2 + 0.5R)`.
- **Net RR:**
  - `EntryCost = Entry × (1 + fee + slippage)`
  - `ExitProceeds = Target × (1 - fee - slippage)`
  - `StopProceeds = Stop × (1 - fee - slippage)`
  - `NetRR = (ExitProceeds - EntryCost) / (EntryCost - StopProceeds)`
- الرسوم والانزلاق الافتراضيان: 0.10% + 0.15% لكل جهة، أي ما يقارب 0.5% ذهابًا وإيابًا.

## 7. لماذا هذه العوامل؟

- **Structure:** يمنع الشراء في اتجاه هابط بلا دليل تحول بنيوي، ويميز الاختراق الحقيقي من الحركة العشوائية.
- **Accumulation:** يبحث عن ضغط تقلب وجفاف بيع/امتصاص؛ لا يثبت "تجميع مؤسسات" بل يصف سلوكًا سعريًا وحجميًا.
- **Volume:** RVOL بـ Quote Volume وCMF/OBV تقيس مشاركة فعلية، لا مجرد زيادة عدد الصفقات.
- **Relative Strength:** الأصل القوي وسط سوق ضعيف أهم من أصل يرتفع فقط لأن السوق يرتفع.
- **Liquidity:** إشارة جميلة على زوج غير سائل قد تكون غير قابلة للتنفيذ؛ لذلك Depth/Slippage بوابة.
- **Momentum:** يستخدم Slopes وHistogram وDI Spread بدل "RSI<30 = BUY" أو "RSI>70 = SELL".
- **Breakout Quality:** يفصل الاختراق المدعوم بحجم وإغلاق قوي عن اختراق بفتيل علوي أو حجم ضعيف.
- **Risk/Reward:** يرفض الإعدادات التي تكون فيها المسافة إلى الهدف أقل من المخاطرة بعد التكاليف، حتى لو كان الشكل الفني جميلًا.
- **Regime:** نفس الإعداد لا يتصرف بنفس الطريقة في سوق صعودي قوي وسوق هبوطي قوي؛ لذلك يغير الأوزان والحدود.

## 8. حدود الاستراتيجية الصريحة

- لا توجد بيانات Order Book تاريخية كاملة؛ الـ Backtest يستخدم Proxy للسيولة.
- Universe التاريخي مأخوذ من قائمة أعلى أزواج سيولة **حاليًا**؛ لذلك يوجد Survivorship Bias جزئي (الأزواج المحذوفة غير ممثلة).
- Volume Delta/Taker Flow متاح Live فقط عبر aggTrades ولا يدخل في Backtest.
- لا يمكن التأكد من ترتيب Stop/TP داخل نفس الشمعة؛ يُستخدم **Stop-First** كافتراض متحفظ.
- Score ليس احتمال ربح، ولا يوجد Calibration مستقل.
- النتائج التاريخية ليست ضمانًا للمستقبل.
