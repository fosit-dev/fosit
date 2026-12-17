"""The answer of a household test in plain words, as Markdown and as one HTML file (METHODOLOGY.md §20).

Same order as every FOSIT report: the answer first, then what to do, then the numbers, then the checks. Sentences are
short and use one word for one thing (Simplified Technical English), so a reader who is in a hurry, or who reads
English as a second language, gets the same message.
"""

from __future__ import annotations

from html import escape

from . import evidence
from .explain import money, num, span

DESIGN_NAMES = {"household_holdout": "Household holdout", "ghost_bidding": "Ghost bidding"}
VIEW_NAMES = {"all": "All households", "reached": "Households with an ad opportunity"}
PILLS = {"positive": "The ads caused extra buyers", "no_detectable_lift": "No effect of a useful size",
         "inconclusive": "The test cannot tell", "negative": "Fewer buyers with the ads: check"}


def _pct(x, d: int = 1) -> str:
    return "–" if x is None else f"{100 * x:.{d}f}%"


def buyers(x) -> str:
    return "–" if x is None else f"{num(x)} extra buyers"


def answer(r: dict, c: dict | None = None) -> dict:
    """One headline, the detail, what to do, and the grade (§19) for a household test."""
    c = c or {}
    cur = c.get("currency", "USD")
    v = r["views"][r["primary_view"]]
    key, lp = str(r["decision_level"]), f"{r['decision_level']:.0%}"
    iv = v["intervals"][key]
    m = r["money"]
    miv = m["intervals"].get(key, {})
    ev = r["evidence"]
    note = {"grade": ev["grade"], "lean": ev.get("lean"), "label": evidence.label(ev), "capped": bool(ev.get("capped")),
            "reasons": ev.get("reasons", []),
            "sentence": evidence.sentence(ev, "more buyers with the ads", "fewer buyers with the ads", r["decision_level"])}
    who = "households that the ads reached" if r["primary_view"] == "reached" else "households in the ads group"
    target = (c.get("decision") or {}).get("target_icpa")
    verdict = r["verdict"]
    detail = [f"The {lp} range is {span(iv['incremental'], num)} extra buyers ({span(iv['lift'], lambda x: _pct(x))})."]
    pill, action = PILLS[verdict], ""
    if r.get("interim"):
        return {"verdict": "inconclusive", "pill": "Too early", "headline": "It is too early to tell.",
                "detail": f"So far, the {lp} range is {span(iv['incremental'], num)} extra buyers.",
                "action": f"Do not decide yet. Read the results again after {r['window']['end']}.", "evidence": note, "notes": []}
    if verdict == "positive":
        headline = f"The ads caused about {buyers(v['incremental'])} among {who} ({_pct(v['lift'])} more)."
        if m.get("icpa"):
            detail.append(f"One extra buyer cost about {money(m['icpa'], cur)} (range {span(miv.get('icpa'), lambda x: money(x, cur))}).")
        if m.get("iroas") is not None:
            detail.append(f"Each 1 {cur} of cost brought about {m['iroas']:.2f} {cur} of extra revenue "
                          f"(range {span(miv.get('iroas'), lambda x: f'{x:.2f}')}).")
        hi = (miv.get("icpa") or [None, None])[1]
        lo = (miv.get("icpa") or [None, None])[0]
        if target and m.get("icpa"):
            action = (f"Keep the ads. Even the high end of the cost per extra buyer is below your target of {money(target, cur)}."
                      if hi is not None and hi <= target else
                      f"One extra buyer costs more than your target of {money(target, cur)}. Lower the price or improve the campaign."
                      if lo is not None and lo > target else
                      f"The cost per extra buyer can be above or below your target of {money(target, cur)}. Do not scale on this result alone.")
        elif m.get("break_even_margin") and m["break_even_margin"] >= 1:
            action = ("At the best estimate, the extra revenue is less than the cost of the ads. The ads brought buyers, and "
                      "they did not pay for themselves in this test, unless a buyer is worth more than this first purchase.")
        elif m.get("break_even_margin"):
            action = (f"The ads pay off if you keep more than {_pct(m['break_even_margin'], 0)} of each sale as profit. "
                      "Compare that with your margin.")
        elif m.get("icpa"):
            action = f"Compare {money(m['icpa'], cur)} per extra buyer with the value of one buyer to you."
        else:
            action = "Add the cost of the ads to see the cost per extra buyer."
    elif verdict == "negative":
        headline = "The ads group bought less than the control group."
        action = ("Check that the groups were split at random, and that purchases are matched the same way in both groups, "
                  "before you act on this result. Ads seldom reduce sales.")
    elif verdict == "no_detectable_lift":
        headline = "The test found no effect of a useful size."
        if r.get("meaningful_effect"):
            detail.append(f"The test rules out {buyers(r['meaningful_effect'])} or more. A smaller effect is possible.")
        action = ("Do not spend more on these ads in this form. Change the audience, the creative or the offer, or stop them."
                  if r.get("meaningful_basis_kind") in ("target_icpa", "min_lift") else
                  "The plan set no target, so the test cannot say if the ads pay off. It found no effect of the size that it was built to see.")
    elif ev["grade"] == "directional":
        up = ev["lean"] == "up"
        pill = "Points up, not proof" if up else "Points down, not proof"
        headline = f"The result points to {'extra' if up else 'fewer'} buyers, but it is not proof."
        action = ("Keep the spend as it is, and do not scale on this result. A longer test, or more households, can turn the "
                  "direction into proof." if up else "Check the split and the purchase matching. Then run a longer test before you decide.")
    else:
        headline = "The test cannot tell yet."
        detail.append("The range includes zero, and also effects of a useful size.")
        action = "Do not decide on this result alone. A longer test, or more households, can give a clear answer."
    if ev["grade"] != "firm" or ev.get("capped"):
        detail.append(note["sentence"])
        if ev.get("capped"):
            pill = "Direction only"
            # "caused" is a claim of proof; a result with a ceiling only points
            headline = headline.replace("The ads caused about", "The numbers point to about", 1)
    notes = []
    if m.get("incremental_share") is not None and m.get("attributed"):
        notes.append(f"The vendor's report attributed {num(m['attributed'])} purchases to the ads. The test finds about "
                     f"{num(v['incremental'])} extra buyers: {_pct(m['incremental_share'], 0)} of that count "
                     f"(range {span(miv.get('incremental_share'), lambda x: _pct(x, 0))}).")
    if r["primary_view"] == "reached" and "all" in r["views"]:
        notes.append("FOSIT compared only households with an ad opportunity: real ads in the ads group, ghost ads in the "
                     "control group. The comparison of all households is in the table, and it is less sharp.")
    if r["design"] == "ghost_bidding" and r["primary_view"] == "all":
        notes.append("FOSIT compared the whole groups, as in a holdout test. The data did not let it compare only the "
                     "households with an ad opportunity.")
    rev = v.get("revenue")
    if rev and rev.get("basis") == "buyers_x_average_order":
        notes.append("Extra revenue here is extra buyers times the average order. With revenue for each household, FOSIT gives "
                     "it a range of its own.")
    if r.get("segments_note"):
        notes.append(r["segments_note"])
    return {"verdict": verdict, "pill": pill, "headline": headline, "detail": " ".join(detail), "action": action,
            "evidence": note, "notes": notes}


def _rows(r: dict) -> list[list[str]]:
    key = str(r["decision_level"])
    out = []
    for name, v in r["views"].items():
        iv = v["intervals"][key]
        out.append([VIEW_NAMES[name] + (" (the result)" if name == r["primary_view"] else ""),
                    f"{num(v['test']['households'])} / {num(v['control']['households'])}",
                    f"{_pct(v['test']['rate'], 2)} / {_pct(v['control']['rate'], 2)}", num(v["incremental"]),
                    span(iv["incremental"], num), _pct(v["lift"]), span(iv["lift"], lambda x: _pct(x))])
    return out


def _segment_rows(r: dict) -> list[list[str]]:
    key = str(r["decision_level"])
    return [[s["segment"] + ("" if s["planned"] else " (not in the plan)"), _pct(s["test"]["rate"], 2), _pct(s["control"]["rate"], 2),
             f"{s['per_10000']:+,.0f}", _pct(s["lift"]), span(s["intervals"][key]["lift"], lambda x: _pct(x)),
             evidence.label(s["evidence"])] for s in r["segments"]]


HEAD = ["Comparison", "Households (ads / control)", "Purchase rate (ads / control)", "Extra buyers", "Range", "Lift", "Range"]
SEG_HEAD = ["Segment", "Rate with ads", "Rate without ads", "Extra buyers per 10,000 households", "Lift", "Range", "Evidence"]


def markdown(r: dict, c: dict | None = None, title: str | None = None) -> str:
    a = r.get("summary") or answer(r, c)
    lp = f"{r['decision_level']:.0%}"
    table = lambda head, rows: "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(x) + " |" for x in rows])
    out = [f"# {title or (c or {}).get('test_name') or DESIGN_NAMES[r['design']]}", "",
           f"{DESIGN_NAMES[r['design']]} · data: {r['data_level']} · evidence: **{a['evidence']['label']}**", "", "## The answer", "",
           f"**{a['headline']}** {a['detail']}", "", f"**What to do:** {a['action']}", ""]
    out += [f"- {n}" for n in a["notes"]] + ([""] if a["notes"] else [])
    out += [f"## The numbers ({lp} ranges)", "", table(HEAD, _rows(r)), ""]
    if r["segments"]:
        out += ["## Segments", "", table(SEG_HEAD, _segment_rows(r)), ""]
    out += ["## Checks", ""] + [f"- {'✓' if ch['status'] == 'pass' else '!'} **{ch['title']}** {ch['detail']}" for ch in r["checks"]]
    return "\n".join(out) + "\n"


CSS = ("body{font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;color:#16181d}"
       "h1{font-size:26px}h2{font-size:19px;margin-top:32px}.pill{display:inline-block;padding:2px 10px;border-radius:99px;"
       "background:#eef0f4;font-size:13px;font-weight:600;margin-right:6px}.good{background:#dff5e3}.bad{background:#fde2e0}"
       ".head{font-size:20px;font-weight:650;margin:10px 0 4px}.todo{background:#f6f7f9;border-radius:8px;padding:10px 14px}"
       "table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #e3e6ec}"
       ".muted{color:#5b6270}.wrap{overflow-x:auto}li{margin:4px 0}"
       "@media (prefers-color-scheme:dark){body{background:#111318;color:#e8eaee}.pill,.todo{background:#232730}"
       "th,td{border-color:#2c313b}.muted{color:#a0a7b4}.good{background:#1d3b26}.bad{background:#4a2320}}")


def html(r: dict, c: dict | None = None, title: str | None = None) -> str:
    """One self-contained page: no script, no outside file, nothing sent anywhere."""
    a = r.get("summary") or answer(r, c)
    e = escape
    tone = "good" if r["verdict"] == "positive" and not r["evidence"].get("capped") else "bad" if r["verdict"] == "negative" else ""
    table = lambda head, rows: ("<div class='wrap'><table><thead><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr></thead><tbody>"
                                + "".join("<tr>" + "".join(f"<td>{e(x)}</td>" for x in row) + "</tr>" for row in rows) + "</tbody></table></div>")
    name = title or (c or {}).get("test_name") or DESIGN_NAMES[r["design"]]
    parts = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>{e(name)}</title><style>{CSS}</style></head><body>",
             f"<h1>{e(name)}</h1><p class='muted'>{e(DESIGN_NAMES[r['design']])} · FOSIT · this file sends no data</p>",
             f"<h2>The answer</h2><span class='pill {tone}'>{e(a['pill'])}</span><span class='pill'>Evidence: {e(a['evidence']['label'])}</span>",
             f"<div class='head'>{e(a['headline'])}</div><p class='muted'>{e(a['detail'])}</p>",
             f"<div class='todo'><b>What to do:</b> {e(a['action'])}</div>" if a["action"] else ""]
    if a["notes"]:
        parts.append("<ul>" + "".join(f"<li class='muted'>{e(n)}</li>" for n in a["notes"]) + "</ul>")
    parts.append(f"<h2>The numbers ({r['decision_level']:.0%} ranges)</h2>" + table(HEAD, _rows(r)))
    if r["segments"]:
        parts.append("<h2>Segments</h2>" + table(SEG_HEAD, _segment_rows(r)))
    parts.append("<h2>Checks</h2><ul>" + "".join(
        f"<li>{'✓' if ch['status'] == 'pass' else '!'} <b>{e(ch['title'])}.</b> {e(ch['detail'])}</li>" for ch in r["checks"]) + "</ul>")
    parts.append("<p class='muted'>Method: METHODOLOGY.md §19 and §20 in the FOSIT repository.</p></body></html>")
    return "".join(parts)


# ---------------------------------------------------------------- the plan on one page (§20.6)

HOW = {"household_holdout": "A random share of households gets no ads. After the test, FOSIT compares the share of households "
                            "that bought in the two groups. The gap is what the ads caused.",
       "ghost_bidding": "A random share of households gets no ads. For those households the vendor logs each ad that it would "
                        "have shown (a ghost ad). FOSIT compares households that saw an ad with households that would have seen "
                        "one. Households that the ads never reach are left out, so the result is sharper."}


def plan_sections(c: dict, fingerprint: str = "") -> list[tuple[str, list[str]]]:
    """The locked household-test plan in plain words: (heading, lines). One source for the Markdown and HTML pages."""
    d, dates, dec, kind = c["design"], c["dates"], c["decision"], c["design"]["type"]
    lp = f"{1 - c['method']['alpha']:.0%}"
    ghost = kind == "ghost_bidding"
    basis = dec["meaningful_effect_basis"]
    matters = (f"a lift of {_pct(dec['min_lift'])} or more" if basis == "min_lift" else
               f"a cost per extra buyer of {dec['target_icpa']:,.2f} {c['currency']} or less" if basis == "target_icpa" else
               f"the lift that the test was sized to see, {_pct(dec.get('planned_mde_lift'))}")
    plan = [f"Ads run from {dates['test_start']} to {dates['test_end']}. Purchases count to {dates['cooldown_end']}.",
            f"{_pct(1 - d['control_share'], 0)} of households get the ads. {_pct(d['control_share'], 0)} get no ads (the control group). "
            "The vendor puts each household in a group at random.",
            "Measure: the share of households that buy. Revenue is the second measure.",
            ("FOSIT compares households with an ad opportunity in the two groups. The comparison of all households is a check."
             if ghost else "FOSIT compares all households in the two groups."),
            f"The decision uses the {lp} range. What matters: {matters}."]
    if c.get("segments"):
        plan.append("Segments named before the test: " + ", ".join(c["segments"]) + ". Other segments are a direction at most.")
    if c.get("sizing"):
        z = c["sizing"]
        plan.append(f"Sizing: {z['households']:,.0f} households, {_pct(z['baseline_rate'], 2)} of them buy with no ads"
                    + (f", the ads reach {_pct(z['reach'], 0)}" if z.get("reach") else "") + "."
                    + (f" The test can see a lift of about {_pct(dec['planned_mde_lift'])} or more." if dec.get("planned_mde_lift") else ""))
    vendor = ["Put households in the two groups at random, one time, before the first ad. Keep the list.",
              f"Show no test ads to the control group until {dates['cooldown_end']}, on every device of the household.",
              "Keep the two groups the same in every other way: the same targeting, the same bids, the same frequency limits."]
    if ghost:
        vendor.append("Log a ghost ad each time a control household would have got an ad. Use the same rules as for a real ad.")
    vendor.append("After the test, send the counts for each group: households, buyers and revenue"
                  + (", and the same for households with an ad opportunity." if ghost else "."))
    you = ["Send this plan and its fingerprint to the vendor by email before the first ad. That email is the proof that the plan came first.",
           "Agree with the vendor how purchases are matched to households. The match must work the same way in the two groups.",
           f"Read the results after {dates['cooldown_end']}. A look before that date gives no verdict."]
    head = [HOW[kind]]
    if fingerprint:
        head += [f"Fingerprint (SHA-256): {fingerprint}", f"Short code: {fingerprint[:8].upper()}"]
    return [(DESIGN_NAMES[kind], head), ("The plan", plan), ("What the vendor does", vendor), ("What you do", you)]


def plan_markdown(c: dict, fingerprint: str = "") -> str:
    out = [f"# Locked plan: {c['test_name']}", ""]
    for k, (title, lines) in enumerate(plan_sections(c, fingerprint)):
        out += [f"## {title}", ""] + ([lines[0], ""] + [f"- {x}" for x in lines[1:]] if k == 0 else [f"- {x}" for x in lines]) + [""]
    return "\n".join(out)


def plan_html(c: dict, fingerprint: str = "") -> str:
    """The locked plan as one self-contained page: no script, nothing sent anywhere."""
    e = escape
    parts = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>{e(c['test_name'])}</title><style>{CSS}</style></head><body><h1>Locked plan: {e(c['test_name'])}</h1>"
             "<p class='muted'>FOSIT · this file sends no data</p>"]
    for k, (title, lines) in enumerate(plan_sections(c, fingerprint)):
        body = (f"<p>{e(lines[0])}</p>" + "".join(f"<p class='muted' style='word-break:break-all'>{e(x)}</p>" for x in lines[1:]) if k == 0
                else "<ul>" + "".join(f"<li>{e(x)}</li>" for x in lines) + "</ul>")
        parts.append(f"<h2>{e(title)}</h2>{body}")
    parts.append("<p class='muted'>Method: METHODOLOGY.md §20 in the FOSIT repository.</p></body></html>")
    return "".join(parts)
