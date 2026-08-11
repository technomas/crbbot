# professional-crypto-bot
# 🤖 Crypto Signal Bot

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Status: Development](https://img.shields.io/badge/Status-Development-orange.svg)](./docs/ROADMAP.md)

> بوت Telegram احترافي لإرسال إشارات شراء SPOT للعملات الرقمية على منصة MEXC، مع نظام تقييم متعدد العوامل يجمع بين التحليل الفني، بيانات المشتقات، ومعنويات السوق.

---

## ⚠️ تحذير مخاطر مهم

> **هذا المشروع أداة تعليمية وتحليلية، وليس نصيحة مالية.**
>
> - التداول في العملات الرقمية ينطوي على مخاطر عالية
> - الأداء السابق لا يضمن النتائج المستقبلية
> - لا تستثمر أكثر مما تتحمل خسارته
> - استخدم إدارة رأس مال صارمة

---

## ✨ الميزات الرئيسية

### 🎯 نظام تقييم متعدد العوامل (22 عاملاً)
- ✅ **Market Regime**: حالة البيتكوين ومعنويات السوق
- ✅ **Trend Alignment**: محاذاة 5 أطر زمنية (15M → 1D)
- ✅ **Structural Triggers**: BOS، Liquidity Sweep، Demand Zones
- ✅ **Momentum**: RSI، MACD، Divergences
- ✅ **Volume Analysis**: RVOL، OBV، Volume Spikes
- ✅ **Derivatives**: Open Interest، Funding Rate، Liquidations
- ✅ **Risk Metrics**: ATR-based R:R، Resistance Distance
- ✅ **Coin Quality**: Liquidity، Spread، Listing Age

### 🔒 نظام انتقائية عالي (High Selectivity)
- إرسال إشارات **فقط** عند توفر جميع الشروط الإلزامية
- Score ≥ 80 شرط ضروري **وليس كافٍ**
- احترام Cooldown بين الإشارات
- Market Regime Filter (BULL/BEAR/SIDEWAYS/HIGH_VOLATILITY)

### 🏗️ بنية احترافية
- **Python** + **GitHub Actions** (تشغيل مجاني 24/7)
- **Multi-Timeframe Analysis** مع أوزان ديناميكية
- **Backtesting Engine** مع مقاييس أداء شاملة
- **Paper Trading Mode** قبل التشغيل الحقيقي

---

## 📊 كيف يعمل؟
1. جمع البيانات (MEXC + CoinGecko + Alternative.me)       │
├─────────────────────────────────────────────────────────────┤
│  2. تحديد Market Regime (BTC Trend + Fear & Greed)         │
├─────────────────────────────────────────────────────────────┤
│  3. فحص الشروط الإلزامية (Mandatory Gates)                 │
├─────────────────────────────────────────────────────────────┤
│  4. تقييم 22 عاملاً (Signal Scoring)                        │
├─────────────────────────────────────────────────────────────┤
│  5. حساب المستويات (Entry, SL, TP1, TP2, TP3)              │
├─────────────────────────────────────────────────────────────┤
│  6. اتخاذ القرار (Score ≥ 80 + All Gates) → Send Signal   │
---

## 🚀 البدء السريع

### المتطلبات
- Python 3.10 أو أحدث
- حساب Telegram (لإنشاء Bot)
- GitHub account (للتشغيل المجاني عبر Actions)

### التثبيت

```bash
# 1. استنساخ المستودع
git clone https://github.com/yourusername/crypto-signal-bot.git
cd crypto-signal-bot

# 2. إنشاء بيئة افتراضية
python -m venv venv
source venv/bin/activate  # Linux/Mac
# أو
venv\Scripts\activate     # Windows

# 3. تثبيت المكتبات
pip install -r requirements.txt

# 4. إنشاء ملف البيئة
cp .env.example .env
# عدّل .env وأضف Telegram Token الخاص بك

# 5. اختبار النظام
python main.py --test
```

---

## 📖 الاستخدام

```bash
# تشغيل الاختبار الذاتي
python main.py --test

# عرض الإعدادات الحالية
python main.py --show-config

# تشغيل البوت في وضع المراقبة
python main.py

# وضع Backtesting
python main.py --backtest

# وضع Paper Trading
python main.py --paper
```

---

## 🗺️ خارطة الطريق (Roadmap)

| المرحلة | الوصف | الحالة |
|---------|-------|--------|
| 1 | تصميم الاستراتيجية | ✅ مكتملة |
| 2 | نظام Signal Scoring | ✅ مكتملة |
| 3 | Multi-Timeframe Framework | 🔄 قيد التنفيذ |
| 4 | Data Layer Architecture | ⏳ قادمة |
| 5 | MEXC Integration | ⏳ قادمة |
| 6 | Technical Indicators | ⏳ قادمة |
| 7 | Strategy Engine | ⏳ قادمة |
| 8 | Risk Management | ⏳ قادمة |
| 9 | Backtesting Engine | ⏳ قادمة |
| 10 | Telegram Integration | ⏳ قادمة |
| 11 | Full Integration | ⏳ قادمة |
| 12 | GitHub Setup | ⏳ قادمة |
| 13 | GitHub Actions | ⏳ قادمة |
| 14 | cron-job.org Setup | ⏳ قادمة |
| 15 | Paper Trading | ⏳ قادمة |
| 16 | Final Optimization | ⏳ قادمة |

---

## 📁 هيكل المشروع

```
crypto-signal-bot/
├── main.py                    # نقطة الدخول الرئيسية
├── config.py                  # Global config wrapper
├── requirements.txt           # المكتبات المطلوبة
├── .env.example               # مثال للمتغيرات البيئية
├── README.md                  # هذا الملف
├── .gitignore                 # ملفات Git المستبعدة
│
├── config/                    # إعدادات الاستراتيجية
│   ├── __init__.py
│   └── settings.py
│
├── strategy/                  # منطق الاستراتيجية
│   ├── __init__.py
│   └── scoring.py             # محرك التقييم
│
├── data/                      # طبقة البيانات (قادم)
├── indicators/                # المؤشرات الفنية (قادم)
├── backtest/                  # محرك Backtesting (قادم)
├── telegram/                  # بوت Telegram (قادم)
├── storage/                   # تخزين البيانات (قادم)
│
├── logs/                      # سجلات النظام
├── cache/                     # تخزين مؤقت
└── .github/                   # إعدادات GitHub Actions
    └── workflows/
```

---

## 🔒 الأمان

- ✅ **لا توجد مفاتيح API في الكود** - كلها في `.env`
- ✅ **GitHub Secrets** لحماية المتغيرات الحساسة
- ✅ **Webhook Secret** لمنع الوصول غير المصرح
- ✅ **Rate Limiting** تلقائي لتجنب الحظر
- ✅ **Error Handling** شامل لمنع التسريبات

---

## 🤝 المساهمة

المساهمات مرحب بها! يرجى:

1. عمل Fork للمشروع
2. إنشاء Branch للميزة (`git checkout -b feature/amazing-feature`)
3. الالتزام بالـ Commit (`git commit -m 'Add amazing feature'`)
4. الدفع للـ Branch (`git push origin feature/amazing-feature`)
5. فتح Pull Request

---

## 📜 الترخيص

MIT License - انظر ملف [LICENSE](LICENSE) للتفاصيل.

---

## 📞 التواصل

- **GitHub Issues**: للإبلاغ عن الأخطاء وطلب الميزات
- **Discussions**: للنقاشات العامة والأسئلة

---

<div align="center">

**⭐ إذا أعجبك المشروع، لا تنسَ إعطاءه نجمة ⭐**

*صُنع بـ ❤️ لمجتمع التداول العربي*

</div>
```
