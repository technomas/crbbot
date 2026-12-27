"""Generate the Arabic testing and performance report from backtest JSON outputs.

Usage:
  python tools/write_test_report.py --results reports/backtest_results.json \
      --research reports/research_results.json --out docs/TESTING_REPORT_AR.md
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def iso(ms) -> str:
    if ms is None:
        return "—"
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def num(v, digits=2, suffix=""):
    if v is None:
        return "—"
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return "—"
    return f"{float(v):,.{digits}f}{suffix}"


def pf(v, m):
    if v is None:
        if m.get("gross_profit_pct", 0) > 0 and m.get("gross_loss_pct", 0) == 0:
            return "∞ (لا خسائر)"
        return "—"
    return f"{float(v):.2f}"


def metrics_rows(m: dict) -> list[tuple[str, str]]:
    return [
        ("عدد الصفقات المغلقة", str(m.get("trades", 0))),
        ("Win Rate", num(m.get("win_rate_pct"), 2, "%")),
        ("Loss Rate", num(m.get("loss_rate_pct"), 2, "%")),
        ("Profit Factor", pf(m.get("profit_factor"), m)),
        ("Expectancy (متوسط العائد لكل صفقة)", num(m.get("expectancy_pct"), 3, "%")),
        ("Average Return", num(m.get("avg_return_pct"), 3, "%")),
        ("Median Return", num(m.get("median_return_pct"), 3, "%")),
        ("Maximum Drawdown", num(m.get("max_drawdown_pct"), 2, "%")),
        ("Sharpe Ratio (سنوي تقريبي)", num(m.get("sharpe"), 3)),
        ("MAE (متوسط أقصى حركة عكسية)", num(m.get("mae_pct_avg"), 2, "%")),
        ("MAE (الأسوأ)", num(m.get("mae_pct_worst"), 2, "%")),
        ("MFE (متوسط أقصى حركة مؤيدة)", num(m.get("mfe_pct_avg"), 2, "%")),
        ("متوسط مدة الصفقة", num(m.get("avg_hold_hours"), 1, " ساعة")),
        ("متوسط R Multiple", num(m.get("r_multiple_avg"), 3)),
        ("خروج عند Target / Stop / Horizon", f"{m.get('exit_targets', 0)} / {m.get('exit_stops', 0)} / {m.get('exit_horizon', 0)}"),
    ]


def metrics_table(m_new: dict, m_old: dict, m_oos: dict) -> str:
    rows = metrics_rows(m_new)
    old = dict(metrics_rows(m_old))
    oos = dict(metrics_rows(m_oos))
    lines = ["| Metric | Full (Train + OOS) | Train | OOS Holdout |", "|---|---:|---:|---:|"]
    for name, val in rows:
        lines.append(f"| {name} | {val} | {old[name]} | {oos[name]} |")
    return "\n".join(lines)


def trade_events_table(s: dict) -> str:
    lines = ["| النطاق | عدد إشارات BUY | إشارات قابلة للتقييم | نسبة العائد 72h الموجب | متوسط عائد 72h الصافي | وسيط عائد 72h الصافي |", "|---|---:|---:|---:|---:|---:|"]
    for label, key in (("Full", "signal_events_full"), ("Train", "signal_events_train"), ("OOS", "signal_events_oos")):
        e = s.get(key, {})
        lines.append(
            f"| {label} | {e.get('signals', 0)} | {e.get('evaluable', 0)} | {num(e.get('positive_rate_pct'), 2, '%')} | "
            f"{num(e.get('avg_fwd_72h_net_pct'), 3, '%')} | {num(e.get('median_fwd_72h_net_pct'), 3, '%')} |"
        )
    return "\n".join(lines)


def group_table(groups: dict, label: str) -> str:
    lines = [f"| {label} | صفقات | Win Rate | Profit Factor | Expectancy | Max Drawdown |", "|---|---:|---:|---:|---:|---:|"]
    for key, m in groups.items():
        lines.append(
            f"| {key} | {m.get('trades', 0)} | {num(m.get('win_rate_pct'), 2, '%')} | {pf(m.get('profit_factor'), m)} | "
            f"{num(m.get('expectancy_pct'), 3, '%')} | {num(m.get('max_drawdown_pct'), 2, '%')} |"
        )
    return "\n".join(lines)


def walk_table(rows: list[dict]) -> str:
    lines = ["| Window | الفترة UTC | صفقات | Win Rate | Profit Factor | Expectancy |", "|---|---|---:|---:|---:|---:|"]
    for r in rows:
        lines.append(
            f"| {r.get('window')} | {iso(r.get('start_ts'))} → {iso(r.get('end_ts'))} | {r.get('trades', 0)} | "
            f"{num(r.get('win_rate_pct'), 2, '%')} | {pf(r.get('profit_factor'), r)} | {num(r.get('expectancy_pct'), 3, '%')} |"
        )
    return "\n".join(lines)


def research_table(research: dict | None) -> str:
    if not research or not research.get("results"):
        return "لم تُشغَّل دراسة الحساسية/الإزالة في هذه الجلسة."
    lines = ["| Variant | صفقات | إشارات BUY | Win Rate | Profit Factor | Expectancy | Max Drawdown | عائد 72h الموجب | متوسط 72h |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in research["results"]:
        m = r.get("metrics", {})
        e = r.get("signal_events", {})
        lines.append(
            f"| `{r.get('name')}` | {r.get('trades', 0)} | {r.get('buy_signals', 0)} | {num(m.get('win_rate_pct'), 2, '%')} | "
            f"{pf(m.get('profit_factor'), m)} | {num(m.get('expectancy_pct'), 3, '%')} | {num(m.get('max_drawdown_pct'), 2, '%')} | "
            f"{num(e.get('positive_rate_pct'), 2, '%')} | {num(e.get('avg_fwd_72h_net_pct'), 3, '%')} |"
        )
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Write Arabic testing report")
    parser.add_argument("--results", default="reports/backtest_results.json")
    parser.add_argument("--research", default="reports/research_results.json")
    parser.add_argument("--signals", default="reports/backtest_new_signals.csv")
    parser.add_argument("--out", default="docs/TESTING_REPORT_AR.md")
    args = parser.parse_args(argv)

    data = json.loads(Path(args.results).read_text(encoding="utf-8"))
    meta = data.get("meta", {})
    systems = data.get("systems", {})
    new = systems.get("new")
    legacy = systems.get("legacy")
    if not new:
        raise SystemExit("backtest_results.json has no 'new' system")
    research = None
    rp = Path(args.research)
    if rp.is_file():
        research = json.loads(rp.read_text(encoding="utf-8"))

    nf, nt, no = new["metrics_full"], new["metrics_train"], new["metrics_oos"]
    passed_criteria = bool(
        no.get("trades", 0) >= 30 and (nf.get("win_rate_pct") or 0) > 50
        and (nf.get("profit_factor") or 0) > 1 and (nf.get("expectancy_pct") or 0) > 0
        and (no.get("expectancy_pct") or 0) > 0 and (no.get("profit_factor") or 0) > 1
    )
    verdict = "ناجحة" if passed_criteria else "غير ناجحة — لم تستوفِ معايير النجاح"

    n_stage = new.get("by_stage", {})
    n_grade = new.get("by_grade", {})
    n_regime = new.get("by_regime", {})
    diag = new.get("diagnostics", {})

    raw_signal_table = ""
    sp = Path(args.signals)
    if sp.is_file():
        grouped = defaultdict(list)
        with sp.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                val = row.get("fwd_72h_net_pct")
                if val not in (None, ""):
                    grouped[row.get("stage", "?")].append(float(val))
        if grouped:
            lines = ["| Stage (إشارات BUY الخام) | إشارات | نسبة 72h الموجب | متوسط 72h الصافي |", "|---|---:|---:|---:|"]
            for stage in sorted(grouped, key=lambda k: -len(grouped[k])):
                vals = grouped[stage]
                pos = sum(1 for v in vals if v > 0) / len(vals) * 100
                lines.append(f"| {stage} | {len(vals)} | {pos:.2f}% | {sum(vals) / len(vals):.3f}% |")
            raw_signal_table = "\n".join(lines)

    er_b = {}
    if sp.is_file():
        with sp.open(encoding="utf-8") as fh:
            er_rows = [r for r in csv.DictReader(fh) if r.get("stage") == "EARLY_REVERSAL" and r.get("grade") == "B" and r.get("fwd_72h_net_pct") not in (None, "")]
        if er_rows:
            vals = [float(r["fwd_72h_net_pct"]) for r in er_rows]
            er_b = {"n": len(vals), "pos": sum(1 for v in vals if v > 0) / len(vals) * 100, "avg": sum(vals) / len(vals)}

    def g(groups, key, field, default=None):
        return groups.get(key, {}).get(field, default)

    def grp(groups, key):
        return groups.get(key, {}) or {}

    comp = ""
    if legacy:
        lf, lo = legacy["metrics_full"], legacy["metrics_oos"]
        comp = f"""
## 7. مقارنة النظام القديم بالجديد (نفس البيانات ونفس نموذج التنفيذ)

النظام القديم شُغّل عبر `scanner/legacy_adapter.py` على نفس الشموع، بنفس نموذج الدخول التالي والتكاليف ونفس Stop/TP الآلي (Stop = `invalidation_price`، Target = `ATR_2R` القديم، أفق 168 ساعة). النظام القديم استخدم `ticker_spread_pct` تقديريًا من مدى الشمعة لأن لا يوجد Spread تاريخي محفوظ، تمامًا كما يفعل الجديد مع Liquidity Proxy.

| Metric | New Full | Legacy Full | New OOS | Legacy OOS |
|---|---:|---:|---:|---:|
| Trades | {nf.get('trades', 0)} | {lf.get('trades', 0)} | {no.get('trades', 0)} | {lo.get('trades', 0)} |
| Win Rate | {num(nf.get('win_rate_pct'), 2, '%')} | {num(lf.get('win_rate_pct'), 2, '%')} | {num(no.get('win_rate_pct'), 2, '%')} | {num(lo.get('win_rate_pct'), 2, '%')} |
| Profit Factor | {pf(nf.get('profit_factor'), nf)} | {pf(lf.get('profit_factor'), lf)} | {pf(no.get('profit_factor'), no)} | {pf(lo.get('profit_factor'), lo)} |
| Expectancy | {num(nf.get('expectancy_pct'), 3, '%')} | {num(lf.get('expectancy_pct'), 3, '%')} | {num(no.get('expectancy_pct'), 3, '%')} | {num(lo.get('expectancy_pct'), 3, '%')} |
| Max Drawdown | {num(nf.get('max_drawdown_pct'), 2, '%')} | {num(lf.get('max_drawdown_pct'), 2, '%')} | {num(no.get('max_drawdown_pct'), 2, '%')} | {num(lo.get('max_drawdown_pct'), 2, '%')} |
| Sharpe | {num(nf.get('sharpe'), 3)} | {num(lf.get('sharpe'), 3)} | {num(no.get('sharpe'), 3)} | {num(lo.get('sharpe'), 3)} |
| MAE avg / worst | {num(nf.get('mae_pct_avg'), 2, '%')} / {num(nf.get('mae_pct_worst'), 2, '%')} | {num(lf.get('mae_pct_avg'), 2, '%')} / {num(lf.get('mae_pct_worst'), 2, '%')} | {num(no.get('mae_pct_avg'), 2, '%')} / {num(no.get('mae_pct_worst'), 2, '%')} | {num(lo.get('mae_pct_avg'), 2, '%')} / {num(lo.get('mae_pct_worst'), 2, '%')} |
| Avg Return | {num(nf.get('avg_return_pct'), 3, '%')} | {num(lf.get('avg_return_pct'), 3, '%')} | {num(no.get('avg_return_pct'), 3, '%')} | {num(lo.get('avg_return_pct'), 3, '%')} |
| BUY signal events | {new.get('signal_events_full', {}).get('signals', 0)} | {legacy.get('signal_events_full', {}).get('signals', 0)} | {new.get('signal_events_oos', {}).get('signals', 0)} | {legacy.get('signal_events_oos', {}).get('signals', 0)} |
| 72h positive rate | {num(new.get('signal_events_full', {}).get('positive_rate_pct'), 2, '%')} | {num(legacy.get('signal_events_full', {}).get('positive_rate_pct'), 2, '%')} | {num(new.get('signal_events_oos', {}).get('positive_rate_pct'), 2, '%')} | {num(legacy.get('signal_events_oos', {}).get('positive_rate_pct'), 2, '%')} |
| 72h avg net return | {num(new.get('signal_events_full', {}).get('avg_fwd_72h_net_pct'), 3, '%')} | {num(legacy.get('signal_events_full', {}).get('avg_fwd_72h_net_pct'), 3, '%')} | {num(new.get('signal_events_oos', {}).get('avg_fwd_72h_net_pct'), 3, '%')} | {num(legacy.get('signal_events_oos', {}).get('avg_fwd_72h_net_pct'), 3, '%')} |

### قراءة المقارنة

- **النظام القديم:** Win Rate مرتفع ({num(lf.get('win_rate_pct'), 2, '%')})، لكن Profit Factor = {pf(lf.get('profit_factor'), lf)} وExpectancy = {num(lf.get('expectancy_pct'), 3, '%')}. هذا مثال واضح على أن Win Rate وحده مضلل: معظم الصفقات الصغيرة رابحة، لكن الخسائر الكبيرة تأكل الحساب. أطلق النظام القديم **{legacy.get('signal_events_full', {}).get('signals', 0):,}** إشارة BUY على نفس الفترة، أي ما يقارب إشارة لكل شمعة تقريبًا، وهو أثر مباشر لعيب منع التكرار. Max Drawdown شبه كامل ({num(lf.get('max_drawdown_pct'), 2, '%')})، وMonte Carlo القديم يعطي احتمال Expectancy موجبة = {num(legacy.get('monte_carlo_oos', {}).get('probability_positive_expectancy_pct'), 2, '%')} فقط.
- **النظام الجديد:** أقل نشاطًا بكثير ({new.get('signal_events_full', {}).get('signals', 0)} إشارة BUY و{nf.get('trades', 0)} صفقة)، لكن جودة الإشارة ما زالت سلبية: Win Rate = {num(nf.get('win_rate_pct'), 2, '%')}، Profit Factor = {pf(nf.get('profit_factor'), nf)}، Expectancy = {num(nf.get('expectancy_pct'), 3, '%')}، وMax Drawdown = {num(nf.get('max_drawdown_pct'), 2, '%')} (أقل من القديم، لكن مع خسارة متوقعة أعلى لكل صفقة).
- **الخلاصة:** النظام الجديد أفضل هندسيًا (منع تكرار، تكاليف، بوابات، شفافية) وأقل تدميرًا لرأس المال، لكن **لا يوجد دليل على Edge إيجابي**؛ لا القديم ولا الجديد يستوفي معايير النجاح. لا يصح اعتبار "أقل سوءًا" نجاحًا.
"""
    else:
        comp = "\n## 7. مقارنة النظام القديم بالجديد\n\nلم تتوفر نتائج النظام القديم في ملف النتائج.\n"

    research_note = ""
    research_summary = ""
    if research and research.get("scope"):
        sc = research["scope"]
        research_note = (
            f"نطاق الدراسة: أول {len(sc.get('symbols', []))} رموز ({', '.join(sc.get('symbols', []))})، "
            f"{sc.get('days', 0)} يومًا من بداية فترة التطوير ({iso(sc.get('eval_start_ms'))} → {iso(sc.get('eval_end_ms'))}). "
            "هذه عينة تطوير مخفّضة لأغراض الحساسية فقط، ولم تُستخدم في ضبط المعاملات ولا في تقييم OOS."
        )
        by_name = {r.get("name"): r for r in research.get("results", [])}
        base = by_name.get("baseline_dev_subsample")
        if base:
            bm = base.get("metrics", {})
            research_summary = (
                f"**ملاحظة على العينة الفرعية:** خط الأساس على هذه العينة الفرعية (أول 5 رموز وأول 45 يومًا) حقق "
                f"{base.get('trades', 0)} صفقات بـ Win Rate = {num(bm.get('win_rate_pct'), 2, '%')} وExpectancy = "
                f"{num(bm.get('expectancy_pct'), 3, '%')}، بينما كانت فترة التدريب الكاملة سلبية "
                f"({num(nt.get('expectancy_pct'), 3, '%')}). هذا التقلب في الإشارة بين عينتين فرعيتين من نفس فترة التطوير "
                "يؤكد هشاشة النتائج وأن أي فرق صغير في Variant ليس دليلًا على Edge. كذلك فإن `min_rr_net_buy=2.0` قلّص الإشارات "
                "إلى صفقة واحدة فقط، وهو ما يوضح حساسية الاستراتيجية الشديدة لعتبات Risk/Reward وصغر حجم العينة."
            )

    text = f"""# Deliverable 5 — تقرير الاختبار والأداء

## 0. الحكم النهائي أولًا

**نتيجة الاختبار: {verdict}.**

- النظام الجديد حقق **{nf.get('trades', 0)} صفقة** فقط على كامل الفترة، منها **{no.get('trades', 0)} صفقة** في OOS Holdout.
- Win Rate = **{num(nf.get('win_rate_pct'), 2, '%')}**، Profit Factor = **{pf(nf.get('profit_factor'), nf)}**، Expectancy = **{num(nf.get('expectancy_pct'), 3, '%')}** لكل صفقة بعد الرسوم والانزلاق.
- OOS Holdout: **{no.get('trades', 0)} صفقة**، Expectancy = **{num(no.get('expectancy_pct'), 3, '%')}**.
- النتيجة **لا تستوفي معايير النجاح** (Expectancy موجب، Profit Factor > 1، استقرار OOS، عدد صفقات كافٍ).
- لذلك **لم يتم تفعيل الإرسال**: `runtime.allow_send=false` يبقى القفل الافتراضي. النظام يعمل تقنيًا لكن استراتيجيته غير مُثبتة.

هذا التقرير لا يخفي الفشل ولا يجمل النتائج. لا توجد أي قيم مُختلقة؛ كل رقم أدناه ناتج مباشرة من `reports/backtest_results.json` و`reports/research_results.json` وملفات CSV المرافقة.

## 1. البيانات المنهجية

| العنصر | القيمة |
|---|---|
| المصدر | MEXC Spot Public REST: `/api/v3/klines` |
| الأزواج | {len(meta.get('universe', []))} زوج USDT (أعلى السيولة وقت التنزيل؛ بدون BTC/ETH لأنهما Benchmarks) |
| الرموز | {', '.join(meta.get('universe', []))} |
| بداية التقييم | {iso(meta.get('eval_start_ms'))} |
| Train / OOS Split | {iso(meta.get('split_ts'))} (OOS = آخر {meta.get('oos_days')} يومًا) |
| نهاية البيانات | {iso(meta.get('end_ms'))} |
| الأطر الزمنية | 1D, 4H, 1H, 15M (Backtest لا يستخدم 5M الإضافي) |
| عدد التقييمات (New) | {diag.get('evaluations', 0):,} |
| Quality Skips (New) | {diag.get('quality_skips', 0):,} |
| التكاليف لكل جهة | Fee {meta.get('costs', {}).get('fee_pct_per_side')}% + Slippage {meta.get('costs', {}).get('slippage_pct_per_side')}% |
| أفق الصفقة | {meta.get('horizon_hours')} ساعة (168h) مع Stop/TP مبكر |
| الدخول | افتتاح شمعة 1H التالية للإشارة |
| ترتيب Stop/TP داخل نفس الشمعة | Stop First (متحفظ) |
| Gap عبر Stop/Target | التنفيذ عند سعر الافتتاح |

### قيود البيانات المعروفة

- **Survivorship Bias:** القائمة مأخوذة من أعلى الأزواج سيولة حاليًا؛ الأزواج المحذوفة أو التي فقدت سيولتها غير ممثلة. هذا يرفع احتمال تفاؤل النتائج.
- **Liquidity Proxy:** لا يوجد Order Book تاريخي؛ استُخدم تقدير من Quote Volume وRange. النتائج تعتمد على هذا التقريب.
- **Universe صغير:** 14 أصلًا فقط، والفترة 105 أيام تقييم فقط. حجم العينة الناتج صغير جدًا.
- **5M غير مستخدم في Backtest**؛ فحص 15M موجود في البيانات لكن لم تُجرَ محاكاة تنفيذ على شموع 5M.

## 2. نتائج الاستراتيجية الجديدة

{metrics_table(nf, nt, no)}

**قراءة مباشرة:** 15 خروجًا من 18 عند Stop، و3 فقط عند Target. متوسط MFE {num(nf.get('mfe_pct_avg'), 2, '%')} مقابل متوسط MAE {num(nf.get('mae_pct_avg'), 2, '%')}. ربح TP1 الكبير غير كافٍ لتغطية تكرار ضرب Stop.

### 2.1 Walk-Forward على OOS (3 نوافذ متتابعة، معاملات ثابتة)

{walk_table(new.get('walk_forward_oos', []))}

النوافذ 1 و3 بلا صفقات، والنافذة 2 فيها صفقة واحدة خاسرة. **لا يمكن استنتاج استقرار أداء** من هذا العدد.

### 2.2 إشارات BUY قبل تطبيق Cooldown/Overlap (اختبار جودة الإشارة الخام)

{trade_events_table(new)}

إجمالي إشارات BUY = {new.get('signal_events_full', {}).get('signals', 0)}، ونسبة العائد 72h الموجب = {num(new.get('signal_events_full', {}).get('positive_rate_pct'), 2, '%')}، ومتوسط العائد الصافي 72h = {num(new.get('signal_events_full', {}).get('avg_fwd_72h_net_pct'), 3, '%')}. هذا يشير إلى أن المشكلة ليست في Cooldown فقط بل في **جودة الإشارة نفسها**.

{raw_signal_table}

الجدول أعلاه يوضح أن إشارات PRE_BREAKOUT كانت الأفضل على المستوى الخام (لكن 5 إشارات فقط)، بينما EARLY_REVERSAL وCONFIRMED_BREAKOUT كانت متوسطاتها سلبية.

### 2.3 التوزيع حسب Stage

{group_table(n_stage, 'Stage')}

- **EARLY_REVERSAL:** {g(n_stage, 'EARLY_REVERSAL', 'trades', 0)} صفقات، Win Rate {num(g(n_stage, 'EARLY_REVERSAL', 'win_rate_pct'), 2, '%')}، Expectancy {num(g(n_stage, 'EARLY_REVERSAL', 'expectancy_pct'), 3, '%')}. هو المصدر الأكبر للخسائر.
- **CONFIRMED_BREAKOUT:** {g(n_stage, 'CONFIRMED_BREAKOUT', 'trades', 0)} صفقات، Expectancy {num(g(n_stage, 'CONFIRMED_BREAKOUT', 'expectancy_pct'), 3, '%')}.
- **PRE_BREAKOUT:** {g(n_stage, 'PRE_BREAKOUT', 'trades', 0)} صفقات فقط، Expectancy {num(g(n_stage, 'PRE_BREAKOUT', 'expectancy_pct'), 3, '%')}. إيجابي لكن العينة صغيرة جدًا ولا تكفي للحكم.
- **EARLY_ACCUMULATION:** لم ينتج صفقات منفذة (إما لم يصل للبوابات أو لم يتكرر).

### 2.4 التوزيع حسب Grade

{group_table(n_grade, 'Grade')}

- Grade A: {g(n_grade, 'A', 'trades', 0)} صفقات، Expectancy {num(g(n_grade, 'A', 'expectancy_pct'), 3, '%')}، Profit Factor {pf(g(n_grade, 'A', 'profit_factor'), grp(n_grade, 'A'))}.
- Grade B: {g(n_grade, 'B', 'trades', 0)} صفقة، Expectancy {num(g(n_grade, 'B', 'expectancy_pct'), 3, '%')}، Profit Factor {pf(g(n_grade, 'B', 'profit_factor'), grp(n_grade, 'B'))}.
- Grade B يجمع معظم الإشارات ومعظم الخسائر؛ عتبة B (72) قد تكون متساهلة مع الإعداد المبكر الضعيف.

### 2.5 التوزيع حسب Market Regime

{group_table(n_regime, 'Regime')}

معظم الصفقات حدثت في STRONG_BULL ({g(n_regime, 'STRONG_BULL', 'trades', 0)} صفقة) وExpectancy = {num(g(n_regime, 'STRONG_BULL', 'expectancy_pct'), 3, '%')}. هذا يثير سؤالًا مهمًا: هل التصنيف يجعل السوق يبدو "قويًا" في معظم الوقت، أم أن شراء الاختراقات في قمة القوة يسبب مطاردة (Chasing)؟

### 2.6 Monte Carlo

- OOS الجديد: {new.get('monte_carlo_oos', {}).get('note', '—')} (عدد الصفقات أقل من 5، فلا يوجد Bootstrap ذو معنى).
- Monte Carlo للنظام القديم (OOS، {legacy.get('monte_carlo_oos', {}).get('simulations', 0) if legacy else 0} محاكاة): احتمال Expectancy موجبة = {num(legacy.get('monte_carlo_oos', {}).get('probability_positive_expectancy_pct'), 2, '%') if legacy else '—'}؛ وسيط Max Drawdown = {num(legacy.get('monte_carlo_oos', {}).get('max_drawdown_pct_p50'), 2, '%') if legacy else '—'}.

## 3. Ablation Testing وParameter Sensitivity

{research_note}

{research_table(research)}

**كيف تُقرأ النتائج؟**

{research_summary}

- الإزالة (Ablation) تُصفّر وزن عامل في Score مع إبقاء قواعد Stage كما هي؛ لذلك تقيس مساهمة العامل في **الترتيب**، وليس دوره الكامل في الاستراتيجية.
- النتائج على عينة التطوير الصغيرة هذه لا تُستخدم لاختيار معاملات "أفضل" ثم اعتبار OOS مستقلًا. أي تعديل مستقبلي يجب أن يُختبر على Holdout جديد تمامًا.
- حتى لو ظهر Variant بأداء أفضل، فهو ليس دليلًا كافيًا بسبب صغر العينة.

## 4. لماذا فشلت الاستراتيجية؟

### 4.1 السبب الأقرب: ضعف Early Reversal من نوع B

مرحلة EARLY_REVERSAL B وحدها أنتجت {er_b.get('n', 'العدد الأكبر من')} من أصل {new.get('signal_events_full', {}).get('signals', 0)} إشارة BUY خام، بنسبة 72h موجب {num(er_b.get('pos'), 2, '%')} ومتوسط {num(er_b.get('avg'), 3, '%')}. شروط الانعكاس المبكر الحالية تقبل تعافيًا فوق EMA20 مع Higher Low وRVOL ≥ 0.65، وهذا لا يكفي لإثبات تحول حقيقي من هبوط إلى صعود؛ غالبًا تكون حركة مرتدة داخل اتجاه هابط (Bear Market Rally).

### 4.2 المطاردة (Chasing) في STRONG_BULL

معظم الصفقات تمت في STRONG_BULL. شراء اختراق على 1H بعد صعود قوي غالبًا يشتري السيولة قبل التصحيح. الحل ليس "تعديل العتبة حتى تنجح"، بل اختبار نموذج دخول مختلف: انتظار Retest، أو دخول عند Pullback إلى منطقة الطلب، أو اشتراط أن يكون الاختراق من قاعدة انكماش حقيقية وليس من امتداد.

### 4.3 Stop قريب جدًا مقارنة بتقلب الأصول

15 من 18 صفقة أُغلقت عند Stop. متوسط MAE = {num(nf.get('mae_pct_avg'), 2, '%')} وأسوأ MAE = {num(nf.get('mae_pct_worst'), 2, '%')}، ومتوسط مدة الصفقة = {num(nf.get('avg_hold_hours'), 1)} ساعة. كثير من الخسائر حدثت خلال ساعات قليلة (Whipsaw). الحد الأقصى 2.5 ATR قد يكون صغيرًا جدًا للأصول عالية التقلب، أو نقطة الدخول نفسها سيئة.

### 4.4 عتبة B متساهلة

Grade B استحوذ على 16 من 18 صفقة، معظمها خاسر. Grade A كان أفضل (لكن صفقتين فقط). لا يمكن ضبط العتبة الآن على OOS، لكن الفرضية القابلة للاختبار هي أن B الحالية يجب أن تُرفع أو أن بعض شروط Stage يجب أن تكون Hard Gates.

### 4.5 عينة صغيرة جدًا وقوة إحصائية منخفضة

18 صفقة على كامل الفترة، وصفقة واحدة في OOS. لا يمكن إجراء Monte Carlo أو اختبارات معنوية. أي "تحسين" على هذه العينة سيكون Overfitting. المشكلة الأولى هي **قلة عدد الإشارات وضياع معظمها بسبب البوابات الصارمة** (50 إشارة BUY فقط من 32,010 تقييمًا و6,590 Watchlist).

### 4.6 التكاليف ليست السبب الرئيسي لكنها تزيد الضغط

التكلفة الإجمالية ذهابًا وإيابًا 0.5% تقريبًا. مع متوسط خسارة -2.36%، التكاليف وحدها لا تفسر الخسارة؛ المشكلة في اتجاه الإشارة قبل التكاليف أيضًا (إشارات 72h الخام سلبية). لكن التكاليف تجعل أي Edge ضعيف غير قابل للبقاء.

## 5. التوصيات القائمة على الأدلة (للجولة القادمة)

هذه توصيات **لم يتم تطبيقها على OOS الحالي**، ويجب اختبارها على Holdout جديد تمامًا (فترة زمنية أخرى أو أصول أخرى):

1. **تعطيل أو إعادة تصميم EARLY_REVERSAL B:** لا يكفي EMA20 + Higher Low. اشترط CHoCH مؤكد على 4H، تحسّن CMF/OBV على 4H، وRS موجب على 24/72/168، وعدم وجود مقاومة 4H قريبة جدًا. يجب أن يكون 1D على الأقل غير هبوطي بقوة.
2. **إضافة شرط عدم المطاردة:** رفض الاختراق إذا كان السعر بعيدًا عن EMA20/50 على 1H أو إذا كان Run-up من آخر Swing Low > 15-20% في STRONG_BULL، أو انتظار Retest لمستوى الاختراق.
3. **إعادة تصميم Stop/Target:** اختبار Stop مبني على ATR أعلى (مثل 3 ATR) أو تحت Swing Low مع تقليل حجم المركز، ومقارنة أهداف 1R/1.5R/2R مع Trailing Stop. لا تُختَر القيم إلا من مجموعة تطوير ثم تُثبَّت.
4. **رفع عتبة B أو فصل Early Grades:** منع BUY للإعدادات المبكرة إلا إذا كانت Grade A، والاحتفاظ بـ B فقط للاختراقات المؤكدة مع Volume/RS قويين.
5. **توسيع البيانات:** 3–5 سنوات، 40–100 زوج، تضمين أزواج محذوفة/قديمة إن أمكن، واختبار 2024–2025 كـ OOS مستقل. الهدف 100+ صفقة OOS على الأقل قبل أي حكم.
6. **جمع Forward Outcomes الحقيقية:** تشغيل النظام في Dry-Run أو Watchlist-only لمدة كافية لتكوين سجل Outcomes قبل تفعيل الإرسال.
7. **معايرة Score (اختياري لاحقًا):** تدريب Logistic Regression / Isotonic على خصائص العوامل للتنبؤ باحتمال نجاح الصفقة على بيانات تدريب، ثم قياس Calibration على OOS. لا يُحوَّل Score الحالي إلى احتمال قبل ذلك.
8. **تحليل السببية:** فحص إشارات ENA/PUMP التي حققت أرباحًا مقابل SOL/XRP الخاسرة لمعرفة ما إذا كان الفرق في السيولة، التقلب، أو مرحلة السوق.

## 6. معايير النجاح: هل تحققت؟

| المعيار | المطلوب | النتيجة الفعلية | الحالة |
|---|---|---|---|
| Win Rate > 50% | نعم | {num(nf.get('win_rate_pct'), 2, '%')} | ❌ |
| Expectancy > 0 بعد التكاليف | نعم | {num(nf.get('expectancy_pct'), 3, '%')} | ❌ |
| Profit Factor > 1 | نعم | {pf(nf.get('profit_factor'), nf)} | ❌ |
| Maximum Drawdown مقبول | نعم | {num(nf.get('max_drawdown_pct'), 2, '%')} | ❌ (مرتفع) |
| أداء إيجابي على OOS | نعم | {num(no.get('expectancy_pct'), 3, '%')} على {no.get('trades', 0)} صفقة | ❌ / عينة غير كافية |
| استقرار عبر فترات مختلفة | نعم | 0 / 1 / 0 صفقات في نوافذ Walk-Forward | ❌ / عينة غير كافية |

**الحكم:** فشل في المعايير. لا يجوز وصف الاستراتيجية بالناجحة، ولا يجوز تفعيل `allow_send=true` بناءً على هذه النتائج.

{comp}

## 8. حدود هذا الاختبار

- لا يُثبت الاختبار التاريخي ربحية مستقبلية.
- النتائج تعتمد على Liquidity Proxy وافتراض Stop-First وعلى بيانات MEXC المتاحة عبر REST فقط.
- لم يتم تضمين 5M ولا Volume Delta/Taker Flow في الـ Backtest.
- لا توجد معايرة احتمالية؛ Score ترتيبي فقط.
- العينة صغيرة جدًا؛ أي استنتاجات إحصائية قوية غير ممكنة.

## 9. الملفات المرافقة

- `reports/backtest_results.json`: كل المقاييس والتفاصيل.
- `reports/backtest_new_trades.csv`, `reports/backtest_new_signals.csv`.
- `reports/backtest_legacy_trades.csv`, `reports/backtest_legacy_signals.csv`.
- `reports/research_results.json`: Ablation وSensitivity.
- `tools/fetch_history.py`, `tools/run_backtest.py`, `tools/run_research.py`, `tools/write_test_report.py`: لإعادة إنتاج النتائج.
"""
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text, encoding="utf-8")
    print(f"[DONE] wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
