# Deliverable 1 — تقرير التدقيق الشامل للنظام الحالي

## 1. نطاق التدقيق

تم تدقيق النسخة النشطة في المستودع (`src/`, `config/`, `tests/`, `.github/workflows/`). هذه النسخة تعرّف نفسها في `README.md` بأنها **Repaired Build v2.0**. توجد في تاريخ Git نسخة أقدم باسم `qscan` (مكتبة مؤشرات وبنية سوق بدون مشغّل ولا Telegram ولا Backtest)، لكنها ليست الكود الذي يعمل حاليًا، لذلك لم تُستخدم كخط أساس في المقارنة. تم حفظ نسخة احتياطية كاملة من النظام الحالي قبل أي تعديل في `backup/existing_system_20261227T192112Z.tar.gz`.

ملاحظة مهمة: وجود الكود في المستودع الحالي لا يعني أنه النسخة الأصلية الأولى. هو نسخة "مُصلحة" جزئيًا، لكن التدقيق أثبت أن بها أخطاء مؤكدة في الحسابات، والبيانات، والاستراتيجية، والتشغيل، والاختبارات.

## 2. الحكم العام

النظام الحالي **غير صالح للاعتماد عليه في توليد إشارات شراء حقيقية** للأسباب التالية:

1. **لا يوجد Backtest ولا Walk-Forward ولا Out-of-Sample.** لا توجد أي قيمة أداء تاريخية حقيقية. الاختبارات الحالية 18 اختبارًا فقط، وأكثرها يتحقق من عدم حدوث Crash وليس من صحة النتائج المالية.
2. **مؤشرات اساسية بحسابات مختلفة عن التعريف القياسي.** RSI يستخدم SMA (Cutler) بدل Wilder، وATR يستخدم SMA بدل Wilder، وEMA يبدأ من أول قيمة بدل SMA seed، وRSI يملأ فترة التسخين بالقيمة 50.
3. **حجم التداول المستخدم هو Volume بالأصل وليس Quote Volume.** الدالة `fetch_closed_ohlcv` تحتفظ بحقول OHLCV فقط وتهمل الحقل السابع `quoteVolume` القادم من MEXC. هذا يشوّه RVOL عند تغير السعر.
4. **بنية السوق غير حقيقية.** الدعم والمقاومة هما أعلى High وأدنى Low في نافذة 120 شمعة. لا توجد Swing Points مؤكدة زمنيًا، ولا BOS، ولا CHoCH، ولا اختبار اختراق كاذب، ولا مناطق عرض/طلب.
5. **مقارنة هيكل السوق غير عادلة إحصائيًا.** المقارنة بين نطاق آخر 20 شمعة ونطاق 40 شمعة سابقة تجعل "الانكماش" صحيحًا في أغلب الأحيان بسبب اختلاف طول النافذتين.
6. **النتيجة (Score) لا تستخدم الأوزان الموجودة في الإعدادات.** الأوزان مكتوبة داخل `src/scoring.py` وتتجاهل `config/settings.json`. كما أن معاملات مرتبطة (EMA، Higher High/Low، اتجاه 4H) تُجمع معًا كأنها أدلة مستقلة.
7. **منع التكرار معطوب فعليًا.** المفتاح يحتوي على رقم الشمعة، لذلك أي شمعة جديدة تُنشئ إشارة جديدة لنفس الإعداد. نافذة `window_hours` لا تمنع التكرار عبر الشموع.
8. **Workflow التشغيل سيفشل.** `scanner.yml` يمرر `--max-symbols` إلى `src.runner` الذي لا يعرف هذا الخيار. كما أن CI يشير إلى ملفات وأدوات غير موجودة (`requirements-dev.txt`, `tools/check_repo_hygiene.py`, `ruff`).
9. **Workflow الخطر ما زال موجودًا.** `delete-files.yml` و`unzip.yml` موجودان فعليًا في المستودع، ويستخدمان مدخلات المستخدم داخل Shell، ويملكان صلاحية الكتابة على المستودع.

## 3. جدول الأخطاء المكتشفة

التصنيفات المستخدمة: **Math/Calc** (رياضي وحسابي)، **Logic** (منطقي)، **Data** (بيانات)، **Strategy** (استراتيجية)، **Software** (برمجي وتنفيذي)، **State** (حالة واستمرارية)، **Testing** (اختبار وتقييم).

| File | Identified Issue | Error Category | Impact | Priority | Recommended Solution |
|---|---|---|---|---|---|
| `src/features.py` | RSI يُحسب بمتوسط SMA بسيط (Cutler) وليس Wilder RMA، ثم يُملأ الفراغ بـ 50 | Math/Calc | قيم RSI مختلفة عن التعريف القياسي، وفترة التسخين تُنتج إشارات وهمية | Critical | استخدام Wilder RMA مع SMA seed، وإبقاء التسخين NaN |
| `src/features.py` | ATR = SMA لـ True Range وليس Wilder RMA | Math/Calc | تقلبات ومسافات Stop غير دقيقة | High | استخدام RMA(TR, n) |
| `src/features.py` | EMA يبدأ من أول Close (`adjust=False`) بدون SMA seed | Math/Calc | انحياز في بداية السلسلة وتأثير على الاتجاه | Medium | استخدام EMA مع SMA seed وتجاهل فترة التسخين |
| `src/features.py` | RVOL يستخدم `volume` بالأصل بدل `quote_volume` | Data/Math | RVOL يتغير مع السعر حتى لو كان الدولار المتداول ثابتًا | High | الاحتفاظ بـ quoteVolume من MEXC واستخدامه في RVOL |
| `src/features.py` | `compute_structure_flags` يقارن نطاق 20 شمعة بنطاق 40 شمعة | Math/Logic | "Range contraction" يظهر صحيحًا في أغلب البيانات العشوائية | High | استخدام نافذتين متساويتين + ATR ratio |
| `src/features.py` | الدعم والمقاومة = max/min لنافذة 120 شمعة | Strategy | لا يمثلان Levels حقيقية ولا مناطق طلب/عرض | High | Swing pivots مؤكدة + تجميع بمستوى ATR + touches |
| `src/features.py` | `next_resistance` يُختلق كـ `resistance + max(range, 10%)` عند عدم وجود مستوى أعلى | Data/Strategy | أهداف وHeadroom مبنية على مستوى غير موجود | High | عدم اختلاق مستوى؛ إرجاع None ومعالجة ذلك في التسجيل |
| `src/features.py` | `runup_from_support_pct` يستخدم أدنى Low في النافذة | Strategy | غالبًا يكون Run-up كبيرًا أو مضللًا فيسلّم إلى رفض خاطئ | High | القياس من آخر Swing Low مؤكد |
| `src/features.py` | Relative Strength = فرق عائد 72 ساعة مع BTC فقط | Strategy | لا توجد مقارنة مع ETH أو السوق، والقيمة ترجع 0 عند غياب BTC | Medium | RS متعدد الفترات مع BTC وETH ومحاذاة Timestamps |
| `src/features.py` | `relative_strength_valid` يتحقق فقط من `len(BTC) > 72` | Logic | قد تكون القيمة 0 لأن الدمج فشل وتُعتبر صالحة | Medium | التحقق من تطابق Timestamps ووجود عوائد فعلية |
| `src/exchange.py` | `fetch_closed_ohlcv` يحذف الصفوف غير الصالحة بصمت وبدون عدّادات | Data | فقدان شموع قد يسبب Gaps غير مرئية | High | إرجاع إحصائيات الصفوف المحذوفة/غير المغلقة وفحص الجودة قبل التحليل |
| `src/exchange.py` | لا توجد Rate Limiting ولا Circuit Breaker، والـ Retry يشمل أخطاء 4xx | Software/Data | خطر حظر IP (418) وطلبات مكررة غير ضرورية | High | Token bucket + إعادة المحاولة فقط على 429/5xx + احترام Retry-After |
| `src/exchange.py` | يستخدم ساعة الجهاز المحلي في تحديد إغلاق الشمعة | Data | اختلاف ساعة الجهاز قد يدخل شمعة غير مكتملة أو يستبعد شمعة مغلقة | High | مزامنة وقت MEXC (`/api/v3/time`) واستخدام Server Time |
| `src/exchange.py` | `fetch_tickers` يضرب `priceChangePercent` في 100، بينما `universe.py` يقول إنها نسبة مئوية جاهزة والاختبار يتوقع 0.5 | Logic/Data | عقد بيانات غير متسق؛ قيمة التغير قد تتضاعف أو تُفهم خطأ | Medium | اشتقاق التغير من `lastPrice/openPrice` بوضوح، وتوحيد العقد والاختبار |
| `src/exchange.py` | لا توجد إعادة محاولات/معالجة خاصة لـ Telegram أو Depth | Software | فشل شبكي عابر يفقد إشارة أو يوقف الرمز | Medium | معالجة أخطاء منفصلة لكل Endpoint مع تسجيل |
| `src/exchange.py` | حساب Slippage يستخدم Mid ويخلط بين انتشار Bid-Ask وبين Impact | Math | تقدير تكلفة التنفيذ غير دقيق | Medium | قياس Buy Impact مقابل Best Ask، وفصل Spread عن Execution Cost |
| `src/regime.py` | أربع حالات فقط (BULL/BEAR/NEUTRAL/STRONG_BEAR) بدل خمس حالات مطلوبة | Strategy | لا يوجد تمييز بين Strong Bullish وWeak Bullish | High | تصنيف خمس حالات مع عوائد مُطبّعة بـ ATR واتجاه EMA وADX |
| `src/regime.py` | يستخدم BTC 4H فقط | Strategy/Data | لا يوجد تأكيد من ETH أو اتساع السوق | Medium | استخدام BTC + ETH ومؤشرات الاتجاه والتقلب |
| `src/scoring.py` | أوزان النقاط مكتوبة داخل الكود وتتجاهل `scoring.weights` في الإعدادات | Software/Logic | تغيير الإعدادات لا يؤثر؛ صعوبة ضبط الاستراتيجية | Critical | نقل الأوزان إلى الإعدادات واستخدامها فعليًا |
| `src/scoring.py` | تجميع أدلة مترابطة (Structure + EMA + 4H trend) كأنها مستقلة | Strategy/Math | Score مرتفع بسبب تكرار نفس الظاهرة | High | تجميع العوامل في عائلات مستقلة + شرط تغطية أدلة |
| `src/scoring.py` | `breakout_score = 85` تلقائيًا لأي Breakout، و`accumulation` قد يصل إلى 110 قبل القص | Logic | Score يعكس التصنيف لا جودة الأدلة | High | حساب جودة الاختراق من RVOL وClose Location وWick وHeadroom والعوائق |
| `src/scoring.py` | لا يوجد عامل Momentum ولا Risk/Reward حقيقي ولا Liquidity مستقلة | Strategy | غياب عوامل أساسية مطلوبة | High | إضافة العوامل التسعة وحساب RR صافي بعد الرسوم والانزلاق |
| `src/scoring.py` | أهداف الأسعار = ATR متعدد و"سيناريوهات +15%...+80%" بدون مرجع بنيوي | Strategy | أهداف غير واقعية ولا تعكس مقاومة أو سيولة | High | أهداف من المقاومة/ATR مع R multiples وسيناريوهات موسومة بوضوح |
| `src/scoring.py` | لا توجد حالة `WATCHLIST` ولا تصنيفات A/B/C/WATCHLIST/NO TRADE | Strategy | لا يمكن التفريق بين إشارة مؤكدة ومراقبة | High | إضافة Grades وActions منفصلة وبوابات صريحة |
| `src/scoring.py` | `penalties.near_resistance` موجود في الإعدادات ولا يُستخدم | Software | إعداد ميت يوهم بوجود منطق غير مطبق | Low | إزالة أو تطبيق فعلي |
| `src/classifier.py` | ثلاث حالات فقط ولا يوجد Pre-BreakoutEarly Accumulation مستقل | Strategy | لا يفرق بين التجميع المبكر والانعكاس المبكر وما قبل الاختراق | High | تصنيف مراحل: Early Accumulation / Early Reversal / Pre-Breakout / Confirmed Breakout + Late/Pump |
| `src/classifier.py` | `EARLY_REVERSAL` يتحقق من `close>EMA20` + Higher Low + RVOL 0.65 فقط | Logic | إشارات مبكرة ضعيفة جدًا في اتجاهات هابطة | High | شروط متعددة الأطر ومؤشرات بنية (CHoCH/Higher Low) واتساق زمني |
| `src/classifier.py` | `SIDEWAYS` و`DOWNTREND` يعتمدان على `range_contraction` فقط في 1H | Logic | تصنيف مبسط وغير مستقر | Medium | استخدام 4H/1D وSwing Structure |
| `src/runner.py` | لا يدعم `--max-symbols` بينما `scanner.yml` يمرره | Software | فشل تشغيل Workflow عند الطلب اليدوي | Critical | إضافة الخيار أو إزالة تمريره من Workflow |
| `src/runner.py` | لا توجد أطر 1D/15M/5M، ولا مقارنة مع ETH، ولا WATCHLIST | Strategy/Software | لا يوجد تحليل متعدد الأطر كما هو مطلوب | High | إعادة بناء المشغّل بـ FeatureEngine متعدد الأطر |
| `src/runner.py` | فشل جلب BTC يجعل `regime=UNKNOWN` و`RS=0` مع استمرار السماح بإشارات Early | Logic | إشارات غير موثوقة عند غياب سياق السوق | High | منع BUY عند UNKNOWN وجعل RS غير متاح بوابة صريحة |
| `src/runner.py` | لا يكتب `data/decisions.jsonl` مع أن Workflow يرفعه | Software | فقدان سجل القرارات والتشخيص | Medium | كتابة JSONL لكل إعداد مرشح |
| `src/runner.py` | طلبات متسلسلة بدون Rate Limit لـ 120 رمزًا | Software | زمن تشغيل طويل واحتمال Timeout للحاوية | Medium | Rate Limiter + Pre-screen قبل طلب الفريمات الإضافية وDepth |
| `src/state.py` | Dedup key = `symbol:action:candle_timestamp` | State/Logic | كل شمعة جديدة تتجاوز منع التكرار | Critical | Cooldown زمني على مستوى الرمز/الإجراء في SQLite |
| `src/state.py` | JSON فقط، بدون تاريخ إشارات ولا نتائج ولا Scan Runs | State | لا يمكن قياس أداء الإشارات الحقيقية | High | SQLite بجداول signals/outcomes/scan_runs |
| `src/state.py` | لا حماية من الكتابة المتزامنة ولا قص للسجلات القديمة | State | تلف محتمل أو تضخم الملف | Medium | SQLite + WAL + فهارس + معالجة أخطاء |
| `.github/workflows/scanner.yml` | لا يحتوي على Schedule كل ساعة (فقط workflow_dispatch) | Software | النظام لا يعمل تلقائيًا كما هو مطلوب | Critical | إضافة cron كل ساعة |
| `.github/workflows/scanner.yml` | Cache key يحتوي `run_id`، والاستعادة تعتمد على restore-keys فقط | State | حالة منع التكرار قد لا تُستعاد بشكل موثوق | High | restore ثم save بمفتاح فريد مع restore-keys ثابت |
| `.github/workflows/scanner.yml` | يمرر `--max-symbols` غير المدعوم | Software | فشل التشغيل اليدوي | Critical | إصلاح المشغّل/Workflow |
| `.github/workflows/ci.yml` | يشير إلى `requirements-dev.txt` و`tools/check_repo_hygiene.py` و`ruff` غير الموجودة | Testing/Software | CI يفشل دائمًا | High | إضافة الملفات المطلوبة أو تبسيط CI |
| `.github/workflows/delete-files.yml` | Workflow يمسح المستودع بالكامل بصلاحية كتابة | Software/Security | خطر تدمير المستودع بسبب حقن Shell عبر المدخلات | Critical | حذف الـ Workflow |
| `.github/workflows/unzip.yml` | يستخرج أرشيفًا من مدخلات المستخدم ويدفعه بصلاحية كتابة | Software/Security | حقن أوامر / تعديل مستودع غير مصرح به | Critical | حذف الـ Workflow |
| `tests/test_features.py` | اختبار RVOL يتحقق فقط من `notna` | Testing | لا يكتشف حساب RVOL الخاطئ | High | اختبار قيمة متوقعة + استبعاد الشمعة الحالية + Quote Volume |
| `tests/test_repairs.py` | اختبار `priceChangePercent` يتعارض مع تعريف `universe` | Testing/Logic | يثبت سلوكًا غير متسق بدل توثيقه | Medium | تحديث العقد والاختبار بعد توحيد التقييس |
| `tests/` | لا توجد اختبارات Backtest أو Causal Look-Ahead أو تكامل أو جودة بيانات | Testing | ثقة زائفة في النظام | High | إضافة اختبارات Golden/Invariant/Integration/Backtest |
| `config/settings.json` | لا يوجد Validation صارم للمفاتيح والمدى والقيم | Software | أخطاء إعداد تظهر متأخرة أو تُتجاهل | Medium | Config class مع تحقق صارم |
| `README.md` | يذكر أن Workflows الخطرة أُزيلت وأن Schedule كل ساعة موجود، والواقع عكسه | Software/Docs | توثيق مضلل للمشغل | Medium | تحديث README ليطابق الواقع |

## 4. تأكيد الأخطاء مقابل ما يحتاج تحققًا

### أخطاء مؤكدة من الكود الحالي

- RSI/A​​TR/EMA ليسوا بالتعريف القياسي (مثبت من الكود).
- RVOL لا يستخدم Quote Volume (مثبت من الكود).
- أوزان `scoring.weights` غير مستخدمة (مثبت من الكود).
- `--max-symbols` غير مدعوم في `src/runner.py` (مثبت من الكود).
- `scanner.yml` بدون cron (مثبت من الملف).
- CI يشير إلى ملفات غير موجودة (مثبت من الملف).
- Workflows الخطر موجودة (مثبت من الملفات).
- Dedup key يتغير مع كل شمعة (مثبت من الكود).
- اختبار `test_features.py` لا يختبر القيمة (مثبت من الكود).

### نقاط تحتاج تحققًا إضافيًا

- ما إذا كانت بعض الأزواج في MEXC ترجع `priceChangePercent` كنسبة أم كنسبة مئوية في كل الحالات؛ تم توحيد الحل باشتقاق التغير من `lastPrice/openPrice`.
- تأثير قسمة الحجم على التكرار الفعلي للإشارات في بيانات حقيقية (يتطلب Backtest، وقد تم إنجازه في النسخة الجديدة).
- أداء الاستراتيجية بعد الرسوم والانزلاق: لا يمكن الحكم عليه من الكود وحده؛ يتطلب Backtest وWalk-Forward وOut-of-Sample، وهي موجودة في التقرير الخامس.

## 5. الخلاصة

النظام الحالي يصلح كنموذج أولي (Prototype) لتشغيل API وقراءة الشموع، لكنه **لا يصلح كـ Quantitative Scanner**:
- الحسابات الأساسية غير قياسية.
- البيانات المستخدمة للحجم غير صحيحة.
- التصنيف والنتيجة غير مبنيين على أدلة مستقلة.
- لا توجد حماية حقيقية من Look-Ahead Bias أو Data Leakage في أي اختبار تاريخي.
- التشغيل التلقائي وCI ومنع التكرار لا تعمل كما هو موصوف.
- لا توجد أي نتائج Backtest يمكن الاعتماد عليها.

لذلك تم بناء نظام جديد كليًا في حزمة `scanner/` مع الحفاظ على `src/` كخط أساس للمقارنة فقط، وبدون حذف أو تعديل أي منطق قديم قبل فهمه.
