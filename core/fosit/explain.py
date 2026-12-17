"""Plain-language answers, and the interactive HTML pages for plans and results.

Everything a reader sees first is written here once, so the web app, the agent skill and the HTML file all say the
same thing. The words follow ASD-STE100 (Simplified Technical English) rules: short sentences, active voice, one
instruction per sentence, one word for one meaning ("extra orders", "twin", "range"). See docs/UX_FLOW.md §Writing.
Nothing here computes a statistic: it only words what read.py and the plan already hold.
"""

from __future__ import annotations

import html
import json
import math
from datetime import date, timedelta
from importlib import resources

SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "ILS": "₪", "CAD": "CA$", "AUD": "A$", "JPY": "¥"}
LEVELS = ("brief", "guided", "full")


def day(s: str) -> str:
    """'2026-09-07' -> 'Sep 7, 2026'."""
    d = date.fromisoformat(s)
    return f"{d:%b} {d.day}, {d.year}"


def money(x, cur: str = "USD") -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "–"
    sym = SYMBOLS.get(cur, cur + " ")
    sign = "-" if x < 0 else ""
    return f"{sign}{sym}{abs(x):,.0f}" if abs(x) >= 100 else f"{sign}{sym}{abs(x):,.2f}"


def num(x) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "–"
    return f"{x:,.0f}"


def amount(kpi: str, x, cur: str) -> str:
    return money(x, cur) if kpi == "revenue" else num(x)


def extra(kpi: str, x, cur: str) -> str:
    """'1,240 extra orders' or '$52,000 of extra revenue'."""
    return f"{money(x, cur)} of extra revenue" if kpi == "revenue" else f"{num(x)} extra orders"


def span(iv, f) -> str:
    if not iv or (iv[0] is None and iv[1] is None):
        return "not defined"
    lo, hi = iv
    if hi is None:
        return f"{f(lo)} or more"
    if lo is None:
        return f"up to {f(hi)}"
    return f"{f(lo)} to {f(hi)}"


# ---------------------------------------------------------------- the crossover's fade assumption (§14.3, §14.5)

# How low a crossover's estimate is even when its fade assumption holds (all extra orders, no noise; §14.5).
OWN_ASSUMPTION_SHORTFALL = {14: 20, 28: 25}


def fade_days(c: dict) -> float | None:
    """A crossover plan's assumed half-life of the ads' effect, in days; None for other designs."""
    x = c.get("design", {})
    if x.get("type") != "crossover":
        return None
    h = x.get("planning_half_life")
    if h is None:      # plans locked before the field existed: what the app assumes for this block length
        h = 7 if int(x.get("block_days", 14)) >= 28 else 3
    return float(h)


def fade_note(c: dict) -> str | None:
    """The assumption every crossover result rests on, said plainly (ASD-STE100 style)."""
    h = fade_days(c)
    if h is None:
        return None
    low = OWN_ASSUMPTION_SHORTFALL.get(int(c["design"].get("block_days", 14)), 20)
    return (f"This test assumes that the ads' effect fades by half within about {h:g} days after the ads stop. "
            f"Even then, the extra orders shown are about {low}% too low. "
            "If the effect lasts longer, the true number is higher still, and the range can miss it.")


def carryover_table(r: dict, assumed: float | None = None) -> dict | None:
    """§14.5: how low a crossover's number reads for four fade times, as a small table in plain words. The factors are
    the design's arithmetic with no noise (`crossover.carryover_rows`). FOSIT shows them and corrects nothing."""
    rows = (r.get("carryover") or {}).get("rows")
    if not rows:
        return None
    assumed = r["carryover"].get("planning_half_life") or assumed       # plans locked before the field: what the app assumes
    days = lambda h: f"{h:g} day" + ("" if h == 1 else "s")
    return {"title": "If the ads' effect lasts longer",
            "intro": ("FOSIT cannot measure how long the ads' effect lasts. "
                      "This table shows how far below the truth the extra sales read, with no noise, for four fade times. "
                      "It uses this plan's own schedule, so it can differ a little from the average in the note above."),
            "head": ["The effect fades by half in", "The number shown is too low by"],
            "rows": [{"fade": days(x["half_life"]) + (" (this plan assumes it)" if assumed and x["half_life"] == assumed else ""),
                      "low": f"about {max(0.0, -x['shortfall']):.0%}"} for x in rows],
            "outro": "FOSIT does not correct the number. The low end of the range stays safe: the truth is seldom below it."}


# ---------------------------------------------------------------- the answer

TARGET_KINDS = ("target_icpa", "breakeven_iroas")


def early_reason(planned_end: str) -> str:
    """§8: why an early read has no verdict."""
    return (f"This is an early read: the plan ends on {planned_end}. FOSIT gives a verdict when the data covers the plan. "
            "A look before the end finds an effect by chance more often.")


def basis_kind(cell: dict) -> str | None:
    """What a cell's result was compared with: a money target the plan locked, or only the planned sensitivity (§8).

    Results made before the field existed carry the same fact in words."""
    kind = cell.get("meaningful_basis_kind")
    if kind:
        return kind
    note = cell.get("meaningful_basis") or ""
    return "target_icpa" if "target iCPA" in note else "breakeven_iroas" if "break-even" in note else "planned_mde" if note else None


LOWER_SPEND = ("cut", "pause")
CHANGE_WORDS = {"heavy_up": "The extra spend on {x}", "other": "The new approach in {x}"}
CUT_PILLS = {"negative": {"label": "Sales dropped", "tone": "bad"},
             "no_detectable_lift": {"label": "No drop of the size you set", "tone": "good"},
             "positive": {"label": "Sales rose: check", "tone": "neutral"},
             "inconclusive": {"label": "The test cannot tell", "tone": "neutral"}}


def change_kind(c: dict) -> str:
    """§21: what the test changes in its markets. "launch" for every plan without the field."""
    return ((c.get("design") or {}).get("intervention") or {}).get("type", "launch")


def evidence_note(cell: dict, r: dict, lower: bool = False) -> dict | None:
    """§19: the grade of a result, with its short name and what it means, for the answer."""
    from . import evidence
    ev = cell.get("evidence")
    if not ev:
        return None         # a result made before grades existed
    up, down = ("more sales with less spend", "fewer sales with less spend") if lower else ("extra sales", "fewer sales")
    return {"grade": ev["grade"], "lean": ev.get("lean"), "label": evidence.label(ev), "capped": bool(ev.get("capped")), "why_none": ev.get("why_none"),
            "reasons": ev.get("reasons", []), "sentence": evidence.sentence(ev, up, down, r["decision_level"])}


def _cut_answer(cell: dict, r: dict, c: dict) -> dict:
    """§21.3: the answer for a test that lowered the spend, or stopped it. The numbers are shown as a drop."""
    kpi, cur = r["primary_kpi"], c["currency"]
    key, lp, label = str(r["decision_level"]), f"{r['decision_level']:.0%}", cell["label"]
    m = cell["kpis"][kpi]
    cut = m.get("cut") or {}
    civ = (cut.get("intervals") or {}).get(key, {})
    drop = lambda x: amount(kpi, x, cur)
    target = c["decision"].get("target_icpa") if kpi == "orders" else None
    ev = evidence_note(cell, r, lower=True)
    v = cell["verdict"]
    base = {"id": cell["id"], "label": label, "verdict": v, "evidence": ev, "pill": CUT_PILLS.get(v)}
    if r.get("interim"):
        return {**base, "verdict": "inconclusive", "pill": None, "headline": f"{label}: it is too early to tell.",
                "detail": f"So far, the {lp} range of the change in sales is {span(m['intervals'][key]['incremental'], drop)}.", "action": ""}
    detail = [f"The {lp} range of the drop is {span(civ.get('lost'), drop)}."]
    limit, by_limit = cell.get("meaningful_effect"), cell.get("meaningful_basis_kind") == "max_drop"
    action = ""
    if v == "negative":
        headline = f"{label}: sales dropped by about {drop(cut.get('lost'))} when the spend went down."
        if by_limit and limit:
            lo, hi = civ.get("lost") or [None, None]
            detail.append(f"The limit in your plan is {drop(limit)}. " + (
                "Even the low end of the drop is above it." if lo is not None and lo > limit else
                "The whole range is below it." if hi is not None and hi <= limit else "The drop can be below or above it."))
        per = cut.get("saved_per_lost")
        if per:
            piv = civ.get("saved_per_lost") or [None, None]
            detail.append(f"Each lost order had cost about {money(per, cur)} of spend (range {span(piv, lambda x: money(x, cur))}).")
            if target and piv[0] is not None and piv[0] > target:
                action = (f"The orders that you lost cost more than your target of {money(target, cur)} each, even at the low end. "
                          "The lower spend pays off. Keep it.")
            elif target and piv[1] is not None and piv[1] < target:
                action = (f"The orders that you lost cost less than your target of {money(target, cur)} each. "
                          "The spend was worth it. Put it back.")
            elif target:
                action = (f"The cost of the lost orders can be above or below your target of {money(target, cur)}. "
                          "Do not cut more on this result alone.")
            else:
                action = (f"Compare {money(per, cur)} per lost order with the value of one order to you. "
                          "If an order is worth more than that, put the spend back.")
        else:
            action = "The ads that you cut were bringing sales. Add the usual spend and the spend file to see what each lost order had cost."
    elif v == "no_detectable_lift":
        headline = (f"{label}: the test found no drop of the size that you set as the limit." if by_limit else
                    f"{label}: the test found no drop of the size that it was built to see.")
        if not by_limit:
            base["pill"] = {"label": "No large drop found", "tone": "neutral"}
        if limit:
            detail.append(f"The test rules out a drop of {drop(limit)} or more. A smaller drop is possible.")
        action = ("The lower spend looks safe at the limit that you set. Keep it, and watch your sales." if by_limit else
                  "The plan set no limit for an acceptable drop, so the test cannot say that the lower spend is safe. "
                  "It found no drop of the size that it was built to see.")
    elif v == "positive":
        headline = f"{label}: sales were higher with less spend."
        action = "Check the data and what else changed in these markets before you act. Sales seldom rise when ads stop."
    elif any(not f["ok"] for f in cell.get("fit_checks", []) if f["kpi"] == kpi):
        headline = f"{label}: the test cannot give an answer."
        detail = ["Before the test, the twin did not follow these markets closely enough."]
        action = "Do not use this result to decide. An analyst can look at the fit chart with you."
    elif ev and ev["grade"] == "directional" and ev["lean"] == "down":
        base["pill"] = {"label": "Points to a drop, not proof", "tone": "neutral"}
        headline = f"{label}: the result points to a drop in sales, but it is not proof."
        detail.append(ev["sentence"])
        action = "Do not cut more on this result. Run the test longer, or in more markets, to see if the drop is real."
    else:
        headline = f"{label}: the test cannot tell if the lower spend is safe."
        detail.append("The range includes zero, and also a drop larger than the limit." if limit else "The range includes zero.")
        action = "No drop found is not proof that the lower spend is safe. Run the test longer, or in more markets."
    return {**base, "headline": headline, "detail": " ".join(detail), "action": action}


CAPPED_ACTION = ("Use this result to choose the next step, for example a test with a plan that is locked first. "
                 "Do not decide a budget on it alone.")


def _ceiling(out: dict, ev: dict | None, label: str) -> dict:
    """§19.1: a result with a ceiling. It keeps its numbers, and its words stop short of proof: a direction says "the numbers
    point to", and a result with no direction says so. Its action never tells the person to scale, cut or keep."""
    if not ev or not ev["capped"]:
        return out
    if ev["grade"] == "directional":
        out["pill"] = {"label": "Direction only", "tone": "neutral"}
        out["detail"] = f"{out['detail']} {ev['sentence']}"
        for old, new in ((f"{label} caused about", f"{label}: the numbers point to about"),      # "caused" is a claim of proof
                         (f"{label} did not cause", f"{label}: the numbers point to not"),
                         (f"{label}: sales dropped by about", f"{label}: the numbers point to a drop of about"),
                         (f"{label}: sales were higher", f"{label}: the numbers point to higher sales")):
            out["headline"] = out["headline"].replace(old, new, 1)
    else:
        out["pill"] = {"label": ev["label"], "tone": "neutral"}
        out["headline"] = f"{label}: the result has no direction to read."
        out["detail"] = ev["sentence"]
    out["action"] = CAPPED_ACTION
    return out


def _cell_answer(cell: dict, r: dict, c: dict) -> dict:
    kind = r.get("change") or change_kind(c)
    if kind in LOWER_SPEND:
        out = _cut_answer(cell, r, c)
        return out if r.get("interim") else _ceiling(out, out.get("evidence"), cell["label"])
    out = _launch_answer(cell, r, c)
    ev = evidence_note(cell, r)
    out["evidence"] = ev
    fit_failed = any(not f["ok"] for f in cell.get("fit_checks", []) if f["kpi"] == r["primary_kpi"])
    if ev and ev["grade"] == "directional" and out["verdict"] == "inconclusive" and not r.get("interim") and not fit_failed:
        # §19: no firm answer, but the result points one way. Say so, and say that it is not proof.
        up = ev["lean"] == "up"
        label = cell["label"]
        out["pill"] = {"label": "Points up, not proof" if up else "Points down, not proof", "tone": "neutral"}
        out["headline"] = f"{label}: the result points to {'extra' if up else 'fewer'} sales, but it is not proof."
        out["detail"] = f"{out['detail']} {ev['sentence']}"
        out["action"] = ("Keep the spend as it is, and do not scale on this result. A longer test or a larger budget can turn "
                         "the direction into proof." if up else
                         "Check the data and where the ads ran. Then run a longer test before you decide.")
    elif not r.get("interim"):
        out = _ceiling(out, ev, cell["label"])
    if kind in CHANGE_WORDS:        # §21: the test measured a change in spend or in approach, not the ads as a whole
        who = CHANGE_WORDS[kind].format(x=cell["label"])
        for old, new in ((f"{cell['label']} caused", f"{who} caused"), (f"{cell['label']} did not cause", f"{who} did not cause"),
                         (f"{cell['label']}: the numbers point", f"{who}: the numbers point")):
            out["headline"] = out["headline"].replace(old, new, 1)
        if kind == "heavy_up":
            out["detail"] = out["detail"].replace("One extra order cost about", "One extra order cost, in extra spend, about")
            out["action"] = out["action"].replace(f"Keep {cell['label']}.", "Raise the spend in more markets, in steps.")
            out["note"] = "This result is about the extra spend. It does not show what the usual spend brings."
    return out


def _launch_answer(cell: dict, r: dict, c: dict) -> dict:
    kpi, cur = r["primary_kpi"], c["currency"]
    key = str(r["decision_level"])
    lp = f"{r['decision_level']:.0%}"
    m = cell["kpis"][kpi]
    iv = m["intervals"][key]
    label = cell["label"]
    target = c["decision"].get("target_icpa") if kpi == "orders" else c["decision"].get("breakeven_iroas")
    has_target = basis_kind(cell) in TARGET_KINDS      # a target the result was really compared with, not only one in the plan
    unused_target = not has_target and c["decision"].get("meaningful_effect_basis") in TARGET_KINDS    # locked, but no spend (§8)
    v = cell["verdict"]
    detail = [f"The {lp} range is {span(iv['incremental'], lambda x: amount(kpi, x, cur))}."]
    action = ""
    if r.get("interim"):        # §8: an early read has no verdict. `summary` adds the date and the only action: wait.
        return {"id": cell["id"], "label": label, "verdict": "inconclusive", "headline": f"{label}: it is too early to tell.",
                "detail": f"So far, the {lp} range is {span(iv['incremental'], lambda x: amount(kpi, x, cur))}.", "action": ""}
    if v == "positive":
        headline = f"{label} caused about {extra(kpi, m['incremental'], cur)}."
        if kpi == "orders" and m.get("icpa"):
            detail.append(f"One extra order cost about {money(m['icpa'], cur)} "
                          f"(range {span(iv.get('icpa'), lambda x: money(x, cur))}).")
            hi = (iv.get("icpa") or [None, None])[1]
            lo = (iv.get("icpa") or [None, None])[0]
            if target:
                if hi is not None and hi <= target:
                    action = f"Keep {label}. Even the high end of the cost per extra order is below your target of {money(target, cur)}."
                elif lo is not None and lo > target:
                    action = (f"One extra order from {label} costs more than your target of {money(target, cur)}. "
                              "Lower the price or improve the campaign before you spend more.")
                else:
                    action = (f"The cost per extra order can be above or below your target of {money(target, cur)}. "
                              f"Do not scale {label} on this result alone.")
            else:
                # Extra orders are not yet a profit. With no target, show the return in revenue when the result has it.
                rev = cell["kpis"].get("revenue") or {}
                rev_iv = (rev.get("intervals") or {}).get(key, {}).get("iroas")
                action = f"Compare {money(m['icpa'], cur)} per extra order with the value of one order to you."
                if rev.get("iroas") is not None and rev_iv:
                    detail.append(f"Each 1 {cur} of spend brought about {rev['iroas']:.2f} {cur} of extra revenue "
                                  f"(range {span(rev_iv, lambda x: f'{x:.2f}')}).")
                    if rev_iv[1] is not None and rev_iv[1] < 1:
                        action = ("The extra revenue is less than the spend, even at the high end of its range. "
                                  f"Compare {money(m['icpa'], cur)} per extra order with the value of one order to you.")
                    elif rev["iroas"] < 1:
                        action = ("At the best estimate, the extra revenue is less than the spend. "
                                  f"Compare {money(m['icpa'], cur)} per extra order with the value of one order to you.")
        elif kpi == "revenue" and m.get("iroas") is not None:
            detail.append(f"Each 1 {cur} of spend brought about {m['iroas']:.2f} {cur} of extra revenue "
                          f"(range {span(iv.get('iroas'), lambda x: f'{x:.2f}')}).")
            lo, hi = iv.get("iroas") or [None, None]
            if not target:
                action = f"{label} pays back if {m['iroas']:.2f} per 1 {cur} is more than your break-even."
            elif lo is not None and lo >= target:
                action = f"Keep {label}. Even the low end of the return is above your break-even of {target:.2f}."
            elif hi is not None and hi < target:
                action = (f"The return from {label} is below your break-even of {target:.2f}. "
                          "Lower the price or improve the campaign before you spend more.")
            else:
                action = (f"The return can be above or below your break-even of {target:.2f}. "
                          f"Do not scale {label} on this result alone.")
        elif unused_target:
            action = "Load the spend file. Then FOSIT can compare this result with the target in your plan."
        else:
            action = "Add the spend file to see the cost per extra order."
    elif v == "negative":
        headline = f"{label}: sales were lower with the ads."
        action = "Check the data and where the ads ran before you act on this result. Ads seldom reduce sales."
    elif v == "no_detectable_lift" and has_target:
        headline = f"{label} did not cause enough extra sales to pay off."
        if cell.get("meaningful_effect"):
            detail.append(f"The test rules out {amount(kpi, cell['meaningful_effect'], cur)} or more, "
                          f"the amount needed to pay off.")
        action = f"Do not spend more on {label} in this form. Change the offer, the creative or the audience, or stop it."
        if fade_days(c) is not None:     # a crossover misses part of any effect that outlasts its assumption (§14.5)
            action = (f"Do not spend more on {label} in this form. Before you stop it, find out how long its effect lasts. "
                      f"This test misses part of an effect that lasts longer than about {fade_days(c):g} days.")
    elif v == "no_detectable_lift":
        # The plan set no money target, so the test can rule out a size of effect, not a profit (§8).
        headline = f"{label}: the test found no effect of the size it was built to see."
        if cell.get("meaningful_effect"):
            detail.append(f"The test rules out {amount(kpi, cell['meaningful_effect'], cur)} or more. A smaller effect is possible.")
        action = f"The plan set no target, so the test cannot say if {label} pays off."
        if unused_target:     # only in results made before 2026-12: such a read is now inconclusive (§8)
            action = "Load the spend file. Then FOSIT can compare this result with the target in your plan."
        floor = (iv.get("icpa") or [None, None])[0] if kpi == "orders" else None
        ceiling = (iv.get("iroas") or [None, None])[1] if kpi == "revenue" else None
        if fade_days(c) is not None:     # the crossover's estimate is low by design, so a cost floor from it would be too high (§14.5)
            action = (f"Before you decide on {label}, find out how long its effect lasts. "
                      f"This test misses part of an effect that lasts longer than about {fade_days(c):g} days.")
        elif floor:
            action = (f"If the ads work at all, one extra order cost about {money(floor, cur)} or more. "
                      "Compare that with the value of one order to you.")
        elif ceiling is not None and ceiling > 0:
            action = (f"At most, each 1 {cur} of spend brought about {ceiling:.2f} {cur} of extra revenue. "
                      "Compare that with your break-even.")
    else:
        fit_failed = any(not f["ok"] for f in cell.get("fit_checks", []) if f["kpi"] == kpi)
        if fit_failed:
            headline = f"{label}: the test cannot give an answer."
            detail = ["Before the test, the twin did not follow these markets closely enough."]
            action = "Do not use this result to decide. An analyst can look at the fit chart with you."
        elif unused_target:
            # The plan locked a target, and the read has no spend to apply it. FOSIT does not judge by another threshold (§8).
            headline = f"{label}: the test cannot tell without the spend file."
            detail.append("The range includes zero. Your plan set a target, and FOSIT needs the spend to use it.")
            action = "Load the spend file. Then FOSIT can compare this result with the target in your plan."
        else:
            headline = f"{label}: the test cannot tell yet."
            detail.append("The range includes zero, and also effects large enough to pay off." if has_target
                          else "The range includes zero, and also effects of a useful size.")
            action = "Do not decide on this result alone. A longer test or a larger budget can give a clear answer."
    return {"id": cell["id"], "label": label, "verdict": v, "headline": headline, "detail": " ".join(detail), "action": action}


MARKETS_NOTE = ("The vendors ran in different markets, so each result is the vendor together with its markets. "
                "FOSIT balanced the markets to keep the comparison fair.")


def _h2h_answer(h: dict, r: dict, c: dict) -> dict:
    key = str(r["decision_level"])
    cur = c["currency"]
    a, b = h["a_label"], h["b_label"]
    name = r["primary_metric"] if r["primary_metric"] in h["metrics"] else "delta_incremental_per_1000"
    m = h["metrics"].get(name)
    if not m or not m["intervals"].get(key):
        m = h["metrics"].get("delta_incremental_per_1000")
        name = "delta_incremental_per_1000"
    if not m:                                       # a fair comparison is per 1,000 of spend, so it needs the spend file (§7.1)
        return {"headline": f"FOSIT needs the spend file to compare {a} and {b}.",
                "detail": "A fair comparison is per 1,000 of spend.", "winner": None}
    if not m["intervals"].get(key):                 # a range with no end that the test can find (§7.2 step 5)
        return {"headline": f"The test cannot tell if {a} or {b} is better.",
                "detail": "The difference between them has no range that the test can measure.", "winner": None}
    lo, hi = m["intervals"][key]
    lower_is_better = name in ("delta_icpa", "ratio_icpa")
    null = m.get("null", 0.0)
    if m["distinguishable"]:
        a_better = (hi < null) if lower_is_better else (lo > null)
        win, lose = (a, b) if a_better else (b, a)
        what = {"delta_icpa": "a lower cost per extra order", "ratio_icpa": "a lower cost per extra order",
                "delta_iroas": f"more extra revenue per 1 {cur}"}.get(name, f"more extra sales per 1,000 {cur}")
        return {"headline": f"{win} did better than {lose}: {what}.",
                "detail": "Chance alone seldom gives a difference this large.", "winner": win}
    return {"headline": f"The test cannot tell if {a} or {b} is better.",
            "detail": "Their ranges overlap. Do not pick a vendor on this result alone.", "winner": None}


def too_large_note(too_large: dict | None, names: dict | None = None) -> str | None:
    """§9.2, §15: the markets that a geo-cells test never gives the ads to, in plain words. One sentence per idea."""
    markets = (too_large or {}).get("markets") or []
    if not markets:
        return None
    names = names or {}
    who = [names.get(m["geo_id"], m["geo_id"]) for m in markets]
    limit = f"{too_large['limit']:.1%}".replace(".0%", "%")
    if len(who) == 1:
        return (f"{who[0]} never gets the test ads. It has {markets[0]['share']:.0%} of your sales, "
                f"and one market in a test group can have {limit} at most. The result does not show how the ads work there.")
    shown = who if len(who) <= 4 else who[:3] + [f"{len(who) - 3} more"]
    listed = ", ".join(shown[:-1]) + " and " + shown[-1]
    return (f"{listed} never get the test ads. Each has more than {limit} of your sales, the most for one market in a test group. "
            f"Together they have {too_large['share']:.0%} of your sales. The result does not show how the ads work there.")


def season_note(season: dict | None, kpi: str = "orders", design: str = "geo_cells", donor_scale: str | None = None) -> str | None:
    """§10.2, §5.7: what a season in the test's weeks does to the planning figures, in plain words. None when there is
    nothing to say: the test's weeks looked like the weeks before them a year ago, or the file cannot tell and the
    test is not in the year-end holidays.

    donor_scale: the plan's method.donor_scale, or the planner's answer. A geo-cells twin on control markets as they
    are moves with a season (§5.7), and the note says so; with the markets at the cell's level it does not (§4.6)."""
    s = season or {}
    idx = s.get("index") or None          # an index of 0 (no sales in those weeks last year) says nothing usable
    geo = design == "geo_cells" and donor_scale != "cell_level"
    if idx is not None and s.get("notable"):
        up = idx > 1
        change = f"{abs(idx - 1):.0%} {'higher' if up else 'lower'}"
        if kpi == "orders":
            money = (f"If that happens again, the highest cost per extra order that the test can see is about "
                     f"{abs(1 - 1 / idx):.0%} {'lower' if up else 'higher'} than shown.")
        else:
            money = (f"If that happens again, the lowest return that the test can see is about "
                     f"{abs(idx - 1):.0%} {'higher' if up else 'lower'} than shown.")
        out = (f"A year ago, sales in the weeks of the test were {change} than in the 4 weeks that match the end of your file. "
               f"The money figures here use your last 4 weeks of sales. {money}")
        if geo:         # §5.7: on raw control markets the estimate moves with a market-wide change that the history does not have
            out += f" A {'rise' if up else 'fall'} in all markets during the test can also move the result {'up' if up else 'down'} a little."
        return out
    if idx is None and s.get("holiday"):
        out = ("The test runs in the year-end holidays, when sales are often higher. "
               "The money figures here use your last 4 weeks of sales, so they can be off. "
               "With more than a year of sales in the file, FOSIT can measure the difference.")
        if geo:
            out += " A rise in all markets during the test can also move the result up a little."
        return out
    return None


def many_cells_note(r: dict) -> str | None:
    """§8: with three or more cells, luck has more chances to give one "positive". FOSIT states it and does not adjust."""
    n = len(r["cells"])
    if n < 3 or r.get("interim"):
        return None
    one = (1 - r["decision_level"]) / 2
    pairs = n * (n - 1) // 2
    return (f"This test has {n} vendors. By luck alone, each has about a {one:.0%} chance to read positive, "
            f"so the chance that at least one does is up to {min(1.0, n * one):.0%}. "
            f"Each of the {pairs} comparisons between two vendors has about a {2 * one:.0%} chance to show a difference by luck. "
            "FOSIT does not adjust the ranges for this.")


def summary(r: dict, c: dict) -> dict:
    """The answer first: one headline, one detail and one action per cell, plus the vendor comparison."""
    out = {"cells": [_cell_answer(cell, r, c) for cell in r["cells"]], "head_to_head": None, "notes": [],
           "carryover": carryover_table(r, fade_days(c))}
    pairs = [h for h in r.get("head_to_head", []) if h["kpi"] == r["primary_kpi"]]
    lower = (r.get("change") or change_kind(c)) in LOWER_SPEND
    if lower:
        pairs = []          # §21.3: a test that lowers the spend has no "which vendor is better" to answer
    if len(pairs) == 1:
        out["head_to_head"] = _h2h_answer(pairs[0], r, c)
    if r.get("interim"):
        # An early look is not the test (§11.1): the numbers show, but no cell gets an action and no vendor is named the winner.
        end = day(r["window"]["planned_end"])
        out["notes"].append(f"This is an early read. The test ends on {end}. The numbers can change.")
        for cell in out["cells"]:
            cell["action"] = f"Do not decide yet. Read the results again after {end}."
        if out["head_to_head"]:
            a, b = pairs[0]["a_label"], pairs[0]["b_label"]
            out["head_to_head"] = {"headline": f"It is too early to compare {a} and {b}.",
                                   "detail": f"Read the results again after {end}.", "winner": None}
    if out["head_to_head"]:                 # METHODOLOGY §7.3: every report that compares cells carries this sentence
        out["head_to_head"]["caveat"] = MARKETS_NOTE
    elif r.get("head_to_head") and not lower:   # three or more cells: no single comparison answer, so it goes with the notes
        out["notes"].append(MARKETS_NOTE)
    if many_cells_note(r):
        out["notes"].append(many_cells_note(r))
    if fade_note(c):
        out["notes"].append(fade_note(c))
    return out


# ---------------------------------------------------------------- page data

def design_kind(c: dict) -> str:
    t = c.get("design", {}).get("type", "geo_cells")
    if t == "national_holdout":
        return "split" if len(c["cells"]) > 1 else "holdout"
    return "crossover" if t == "crossover" else "cells"


def _shares(c: dict, appendix: dict | None) -> tuple[list, float | None]:
    d = (appendix or {}).get("design") or {}
    shares = d.get("shares")
    if not shares or len(shares) != len(c["cells"]):
        return [None] * len(c["cells"]), None
    rest = d.get("holdout_share")
    if rest is None:
        rest = max(0.0, 1.0 - sum(shares))
    return shares, rest


def groups(c: dict, appendix: dict | None, names: dict | None) -> list[dict]:
    names = names or {}
    nm = lambda ids: [names.get(g, g) for g in ids]
    shares, rest = _shares(c, appendix)
    kind = design_kind(c)
    out = []
    if kind == "crossover":
        cell = c["cells"][0]
        out.append({"id": cell["id"], "label": "Half A", "role": "half", "share": shares[0], "n": len(cell["geo_ids"]),
                    "markets": nm(cell["geo_ids"]), "budget": cell["budget"]})
        out.append({"id": "control", "label": "Half B", "role": "half", "share": rest, "n": len(c["control"]["geo_ids"]),
                    "markets": nm(c["control"]["geo_ids"])})
        return out
    for k, cell in enumerate(c["cells"]):
        out.append({"id": cell["id"], "label": cell["label"], "role": "ads", "share": shares[k], "n": len(cell["geo_ids"]),
                    "markets": nm(cell["geo_ids"]), "budget": cell["budget"]})
    usual = change_kind(c) != "launch"
    out.append({"id": "control", "label": "No-ads holdout" if kind in ("holdout", "split") else
                "Control (usual ads, no change)" if usual else "Control (no test ads)",
                "role": "holdout" if kind in ("holdout", "split") else "control", "share": rest,
                "n": len(c["control"]["geo_ids"]), "markets": nm(c["control"]["geo_ids"])})
    return out


def schedule_rows(c: dict) -> list[dict]:
    x = c.get("design", {})
    if x.get("type") != "crossover":
        return []
    start = date.fromisoformat(c["dates"]["test_start"])
    L, W = int(x["block_days"]), int(x["washout_days"])
    return [{"block": b + 1, "start": (start + timedelta(days=b * L)).isoformat(),
             "end": (start + timedelta(days=(b + 1) * L - 1)).isoformat(), "on": on, "washout_days": W}
            for b, on in enumerate(x["schedule"])]


def checklist(c: dict) -> list[dict]:
    """Who does what, in imperative sentences (STE: one instruction per sentence)."""
    d = c["dates"]
    kind = design_kind(c)
    you = ["Send the plan file, this page and the fingerprint to every vendor before the test starts.",
           "Get a written answer from every vendor that it can target exactly its markets.",
           "Keep prices, promotions and other media the same in all markets during the test.",
           "Write down each change that happens in only some markets."]
    read = [f"After {day(d['cooldown_end'])}, export daily sales by market from {day(d['pre_start'])} to {day(d['cooldown_end'])}.",
            "Get daily spend and impressions by market from each vendor.",
            "Load the plan, the sales file and the spend file on the Read page."]
    out = [{"who": "You (the advertiser)", "items": you}]
    if kind == "crossover":
        cell = c["cells"][0]
        out.append({"who": "The vendor", "items": [
            f"Run the ads only in the half that the schedule shows, from {day(d['test_start'])} to {day(d['test_end'])}.",
            "Move the ads to the other half on the first day of each block.",
            "Keep the budget per day the same in every block.",
            "After the test, send daily spend and impressions by market."]})
    else:
        when = f"from {day(d['test_start'])} to {day(d['test_end'])}"
        for cell in c["cells"]:
            n = len(cell["geo_ids"])
            items = {"heavy_up": [f"Raise the spend only in your {n} markets, {when}.",
                                  "Keep the spend in all other markets as it was."],
                     "cut": [f"Lower the spend only in your {n} markets, {when}.", "Keep the spend in all other markets as it was."],
                     "pause": [f"Stop the ads only in your {n} markets, {when}.", "Keep the ads in all other markets as they were."],
                     "other": [f"Run the new approach only in your {n} markets, {when}.",
                               "Keep the old approach, and the same spend, in all other markets."],
                     }.get(change_kind(c), [f"Run ads only in your {n} markets, {when}.", "Run no ads in other markets."])
            items.append("After the test, send daily spend and impressions by market.")
            out.append({"who": cell["label"] if len(c["cells"]) > 1 or kind == "cells" else "The vendor", "items": items})
        if kind in ("holdout", "split"):
            out.append({"who": "Everyone", "items": [
                f"Run no CTV in the {len(c['control']['geo_ids'])} held-out markets from {day(d['test_start'])} to {day(d['cooldown_end'])}."]})
    out.append({"who": "When the test ends", "items": read})
    return out


def one_line(c: dict, appendix: dict | None = None) -> str:
    """The plan in two or three short sentences."""
    d = c["dates"]
    kind = design_kind(c)
    labels = [x["label"] for x in c["cells"]]
    who = " and ".join(labels) if len(labels) <= 2 else ", ".join(labels[:-1]) + " and " + labels[-1]
    shares, rest = _shares(c, appendix)
    held = f" ({rest:.0%} of sales)" if rest is not None else ""
    if kind == "crossover":
        weeks = int(c["design"]["block_days"]) // 7
        return (f"Two halves of the country take turns with the ads, every {weeks} weeks, from {day(d['test_start'])} to {day(d['test_end'])}. "
                "Each half has the ads in half of the blocks. FOSIT compares the two halves in each block. "
                f"The test assumes that the ads' effect fades by half within about {fade_days(c):g} days.")
    if kind == "holdout":
        return (f"{who} runs everywhere except {len(c['control']['geo_ids'])} held-out markets{held}, from {day(d['test_start'])} "
                f"to {day(d['test_end'])}. FOSIT compares the held-out markets with their twin. Read the results after {day(d['cooldown_end'])}.")
    if kind == "split":
        return (f"{who} split the country. {len(c['control']['geo_ids'])} markets{held} get no CTV. The ads run from "
                f"{day(d['test_start'])} to {day(d['test_end'])}. Read the results after {day(d['cooldown_end'])}.")
    change = change_kind(c)
    if change != "launch":
        n = sum(len(x["geo_ids"]) for x in c["cells"])
        what = {"heavy_up": "The spend goes up", "cut": "The spend goes down", "pause": "The ads stop"}.get(change, "A new approach runs")
        limit = (c.get("design", {}).get("intervention") or {}).get("max_drop")
        return (f"{what} in {n} test markets, from {day(d['test_start'])} to {day(d['test_end'])} ({who}). "
                f"{len(c['control']['geo_ids'])} control markets{held} keep their usual ads. FOSIT compares the test markets with their twin. "
                + (f"The largest drop in sales that the plan accepts is {float(limit):.0%}. " if limit else "")
                + f"Read the results after {day(d['cooldown_end'])}.")
    return (f"{who} {'each run' if len(labels) > 1 else 'runs'} ads only in {'their own' if len(labels) > 1 else 'its'} markets, "
            f"from {day(d['test_start'])} to {day(d['test_end'])}. {len(c['control']['geo_ids'])} markets{held} get no test ads. "
            f"Read the results after {day(d['cooldown_end'])}.")


def sensitivity(c: dict, appendix: dict | None) -> list[dict]:
    """What the test can see, per cell, from the planning simulation (§10). Not part of the fingerprint."""
    out = []
    planned = c["decision"].get("planned_mde_lift") or {}
    by_label = {m.get("label"): m for m in (appendix or {}).get("mde", [])}
    for cell in c["cells"]:
        m = by_label.get(cell["label"], {})
        out.append({"label": "The campaign" if design_kind(c) == "crossover" else cell["label"], "budget": cell["budget"],
                    "mde": m.get("mde", planned.get(cell["id"])), "mde_range": m.get("mde_range"),
                    "history_short": bool(m.get("history_short")), "detectable_icpa": m.get("detectable_icpa"),
                    "baseline_test_total": m.get("baseline_test_total"), "points": m.get("points") or []})
    return out


def _base(c: dict, kind: str, level: str, names: dict | None) -> dict:
    return {"kind": kind, "level": level if level in LEVELS else "guided", "title": c["test_name"],
            "advertiser": c.get("advertiser_label") or "", "currency": c["currency"], "kpi": c["kpi"]["primary"],
            "design": design_kind(c), "change": change_kind(c), "lookback": bool(c.get("lookback")),
            "dates": c["dates"], "unit": c["geo"]["unit"], "fade_half_life": fade_days(c),
            "fade_note": fade_note(c)}


def season_from(c: dict, appendix: dict | None) -> str | None:
    return season_note((appendix or {}).get("season"), c["kpi"]["primary"], c.get("design", {}).get("type", "geo_cells"),
                       c["method"].get("donor_scale"))


def too_large_from(appendix: dict | None, names: dict | None) -> str | None:
    t = ((appendix or {}).get("design") or {}).get("too_large")
    return too_large_note(t, {**{m["geo_id"]: m["name"] for m in (t or {}).get("markets", []) if m.get("name")}, **(names or {})})


def plan_payload(plan: dict, names: dict | None = None, read_url: str | None = None, level: str = "guided") -> dict:
    c = plan["commitment"]
    appendix = plan.get("appendix")
    p = _base(c, "plan", level, names)
    p.update({"fingerprint": plan["hash"]["value"], "one_line": one_line(c, appendix), "groups": groups(c, appendix, names),
              "schedule": schedule_rows(c), "block_days": c.get("design", {}).get("block_days"),
              "washout_days": c.get("design", {}).get("washout_days"), "checklist": checklist(c),
              "sensitivity": sensitivity(c, appendix), "read_url": read_url or "", "too_large_note": too_large_from(appendix, names),
              "season_note": season_from(c, appendix),
              "decision": c["decision"], "method": c["method"], "thresholds": c["thresholds"],
              "ads_before": c.get("design", {}).get("ads_before_test"), "excluded": len(c["excluded"]["geo_ids"]),
              "engine": c["tool"].get("core_sha256", "")})
    return p


def results_payload(plan: dict, result: dict, names: dict | None = None, checks: list | None = None,
                    level: str = "guided", plan_ok: bool | None = None) -> dict:
    """checks: the full honesty-check list as the person saw it (the UI adds plan match and other changes)."""
    c = plan["commitment"]
    p = _base(c, "results", level, names)
    cells = []
    for cell in result["cells"]:
        m = cell["kpis"][result["primary_kpi"]]
        early = result["interim"] and "provisional_verdict" not in cell      # an early read made before early reads lost their verdict
        cells.append({"id": cell["id"], "label": cell["label"], "verdict": "inconclusive" if early else cell["verdict"],
                      "reason": early_reason(result["window"]["planned_end"]) if early else cell["verdict_reason"],
                      "n": cell["n_geos"], "spend": cell.get("spend"), "budget": cell["budget"],
                      "meaningful": cell.get("meaningful_effect"), "basis": basis_kind(cell), "evidence": cell.get("evidence"),
                      "spend_change": cell.get("spend_change"), "kpis": {
                          k: {kk: v[kk] for kk in ("incremental", "lift", "icpa", "iroas", "per_1000", "p_value", "observed",
                                                   "counterfactual", "pre_fit_nrmse", "pre_fit_limit", "pre_fit_period",
                                                   "intervals", "spend", "simple_check", "cut") if kk in v}
                          for k, v in cell["kpis"].items()},
                      "series": m["series"]})
    comparisons = result["head_to_head"]
    if result["interim"]:       # an early read made before early reads lost their comparison: show none (§8)
        comparisons = [h if all("provisional_distinguishable" in m for m in h["metrics"].values()) else
                       {**h, "metrics": {k: {**m, "provisional_distinguishable": m.get("distinguishable"), "distinguishable": None}
                                         for k, m in h["metrics"].items()}} for h in comparisons]
    p.update({"fingerprint": plan["hash"]["value"], "summary": summary(result, c),
              "groups": groups(c, plan.get("appendix"), names), "schedule": schedule_rows(c),
              "too_large_note": too_large_from(plan.get("appendix"), names),
              "block_days": c.get("design", {}).get("block_days"), "washout_days": c.get("design", {}).get("washout_days"),
              "interim": result["interim"], "window": result["window"], "decision_level": result["decision_level"],
              "levels": result["levels"], "cells": cells, "head_to_head": comparisons,
              "checks": checks if checks is not None else result["checks"], "plan_ok": plan_ok,
              "decision": c["decision"], "method": c["method"], "permutations": result.get("permutations"),
              "engine": c["tool"].get("core_sha256", "")})
    return p


def designs_payload(found: dict, labels: list, budgets: list, currency: str, kpi: str, title: str = "Candidate designs",
                    kind: str = "cells", level: str = "guided") -> dict:
    """The planner's top designs, to compare (the skill's `plan` step)."""
    designs = []
    for d in found.get("designs", [])[:5]:
        sens = []
        for k, pc in enumerate((d.get("power") or {}).get("cells", [])):
            sens.append({"label": labels[k] if k < len(labels) else f"Cell {k + 1}", "budget": budgets[k] if k < len(budgets) else None,
                         "curves": [{"test_days": cv["test_days"], "mde": cv.get("mde"), "mde_range": cv.get("mde_range"),
                                     "history_short": bool(cv.get("history_short")),
                                     "detectable_icpa": (cv.get("money") or {}).get("detectable_icpa"),
                                     "baseline_test_total": cv.get("baseline_test_total"), "points": cv.get("points") or []}
                                    for cv in pc["curves"]]})
        designs.append({"shares": d["shares"], "control_share": d.get("control_share"), "n_cells": [len(x) for x in d["cells"]],
                        "n_control": len(d["control"]), "fit": d["fit"], "balance_score": d["balance_score"], "sensitivity": sens})
    return {"kind": "designs", "level": level if level in LEVELS else "guided", "title": title, "currency": currency, "kpi": kpi,
            "design": kind, "labels": labels, "budgets": budgets, "designs": designs, "fit_period": found.get("fit_period"),
            "funnel": found.get("funnel", {})}


# ---------------------------------------------------------------- render

def _clean(obj):
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if hasattr(obj, "item"):          # numpy scalars
        return _clean(obj.item())
    return obj


def render(payload: dict) -> str:
    """One self-contained HTML file: no network requests, works offline, prints cleanly."""
    text = resources.files("fosit").joinpath("templates", "page.html").read_text(encoding="utf-8")
    data = json.dumps(_clean(payload), separators=(",", ":"), ensure_ascii=False)
    data = data.replace("</", "<\\/").replace("<!--", "<\\!--")
    title = html.escape(f"{payload['title']} · FOSIT")
    return text.replace("__FOSIT_TITLE__", title).replace("/*__FOSIT_DATA__*/null", data)
