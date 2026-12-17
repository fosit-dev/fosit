"""Exploration: a short interview that finds the test that fits the business (METHODOLOGY.md §18).

Before any data is loaded, the advertiser answers a few questions with one tap each: the decision the test is for,
the size and shape of the business, what the vendors can do, what leadership thinks about the media spend, what the
person thinks, and how much proof is needed. `recommend` turns the answers into one recommended test, the
alternatives, and the tests that cannot work with the reason for each.

The rules are plain and fixed in this file, so the app, the command line and the skill give the same advice. They
choose a *design*; they never change how a design is analysed. Each piece of advice says what kind of answer to
expect: a firm result, or a direction only (§19). The aim is to always find something that works, and to say
honestly how strong it will be.
"""

from __future__ import annotations

QUESTIONS = [
    {"id": "decision", "ask": "Which decision is this test for?", "multi": False, "options": [
        {"id": "prove", "label": "Do the ads bring sales that I would not get anyway?"},
        {"id": "compare", "label": "Which vendor is better?"},
        {"id": "scale", "label": "Will more spend bring more sales?"},
        {"id": "cut", "label": "Can I spend less, or stop, without losing sales?"},
        {"id": "change", "label": "Does a new targeting, creative or frequency work better?"},
        {"id": "audience", "label": "Which audiences need the ads to buy?"},
        {"id": "past", "label": "What did a campaign that already ran bring?"}]},
    {"id": "size", "ask": "How many orders does the business get on a normal day, in all markets?", "multi": False, "options": [
        {"id": "xs", "label": "Under 50"}, {"id": "s", "label": "50 to 100"}, {"id": "m", "label": "100 to 400"},
        {"id": "l", "label": "400 to 2,000"}, {"id": "xl", "label": "More than 2,000"}]},
    {"id": "footprint", "ask": "Where do the sales come from?", "multi": False, "options": [
        {"id": "national", "label": "Many markets across the country"},
        {"id": "regional", "label": "A few regions"},
        {"id": "local", "label": "One city or one market"}]},
    {"id": "ads_now", "ask": "Do these ads run now?", "multi": False, "options": [
        {"id": "off", "label": "No, this is a launch"},
        {"id": "on_everywhere", "label": "Yes, in all markets"},
        {"id": "on_some", "label": "Yes, in some markets only"},
        {"id": "ended", "label": "They ran before and stopped"}]},
    {"id": "vendor_can", "ask": "What can the vendor do? Choose all that apply.", "multi": True, "options": [
        {"id": "geo", "label": "Show ads only in the markets I list (states or ZIP codes)"},
        {"id": "households", "label": "Keep a random share of households without the ads"},
        {"id": "ghost", "label": "Log the ads it would have shown to those households (ghost ads)"},
        {"id": "unknown", "label": "I do not know yet"}]},
    {"id": "data", "ask": "Which sales data can you get? Choose all that apply.", "multi": True, "options": [
        {"id": "geo_sales", "label": "Daily sales by market, or orders with ZIP codes"},
        {"id": "national_only", "label": "Daily totals only"},
        {"id": "household", "label": "Purchases matched to the households that the vendor reaches"}]},
    {"id": "risk", "ask": "During the test, what can the business accept?", "multi": False, "options": [
        {"id": "most_off", "label": "No ads in most markets for a few weeks"},
        {"id": "some_off", "label": "No ads in 10% to 20% of markets or households"},
        {"id": "none_off", "label": "No ads off anywhere: I can only add spend or move it"}]},
    {"id": "time", "ask": "How long can the test run?", "multi": False, "options": [
        {"id": "short", "label": "4 weeks or less"}, {"id": "medium", "label": "6 to 8 weeks"},
        {"id": "long", "label": "3 months or more"}]},
    {"id": "leadership", "ask": "What does leadership think about this media spend?", "multi": False, "options": [
        {"id": "believes", "label": "It works. They want to spend more"},
        {"id": "doubts", "label": "They want proof before they spend more"},
        {"id": "cuts", "label": "They want to cut it"},
        {"id": "divided", "label": "They do not agree with each other"}]},
    {"id": "own_view", "ask": "What do you think yourself: do these ads bring sales that you would not get anyway?", "multi": False,
     "options": [{"id": "works", "label": "Yes, I think they do"}, {"id": "doubt", "label": "I doubt it"},
                 {"id": "unsure", "label": "I do not know"}]},
    {"id": "proof", "ask": "How strong must the answer be?", "multi": False, "options": [
        {"id": "audit", "label": "A number that finance can check"},
        {"id": "direction", "label": "A clear direction is enough"},
        {"id": "any", "label": "Anything better than the vendor's own report"}]},
]

QUESTION_IDS = [q["id"] for q in QUESTIONS]
FIRST_ROUND = ("decision", "size", "footprint", "ads_now")      # enough for a first recommendation (§18.2)

# What each test is, in one line, and where FOSIT runs it.
DESIGNS = {
    "geo_cells": {"name": "Geo cells", "family": "geo", "ceiling": "firm",
                  "how": "Each vendor runs ads only in its own small set of markets. The other markets get no test ads.",
                  "run": "plan --design cells"},
    "national_holdout": {"name": "National holdout", "family": "geo", "ceiling": "firm",
                         "how": "The campaign runs everywhere except in 10% to 20% of the country.",
                         "run": "plan --design holdout"},
    "vendor_split": {"name": "Vendor split", "family": "geo", "ceiling": "firm",
                     "how": "The vendors split the country, and about 20% of the country gets no ads.",
                     "run": "plan --design split"},
    "crossover": {"name": "Halves take turns", "family": "geo", "ceiling": "firm",
                  "how": "Two halves of the country take turns with the ads, every 2 or 4 weeks.",
                  "run": "plan --design crossover"},
    "geo_heavy_up": {"name": "Spend more in some markets", "family": "geo", "ceiling": "firm",
                     "how": "The spend goes up in a small set of markets. The other markets stay as they are.",
                     "run": "plan --design cells --change heavy_up"},
    "geo_cut": {"name": "Spend less in some markets", "family": "geo", "ceiling": "firm",
                "how": "The spend goes down, or stops, in a small set of markets. The other markets stay as they are.",
                "run": "plan --design cells --change cut"},
    "geo_change": {"name": "New approach in some markets", "family": "geo", "ceiling": "firm",
                   "how": "A new targeting, creative or frequency runs in a small set of markets. The other markets stay as they are.",
                   "run": "plan --design cells --change other"},
    "household_holdout": {"name": "Household holdout", "family": "household", "ceiling": "firm",
                          "how": "A random share of households gets no ads. FOSIT compares the purchase rates of the two groups.",
                          "run": "household-plan --design holdout"},
    "ghost_bidding": {"name": "Ghost bidding", "family": "household", "ceiling": "firm",
                      "how": "A random share of households gets no ads, and the vendor logs the ads it would have shown. "
                             "FOSIT compares only households that the ads reach.",
                      "run": "household-plan --design ghost"},
    "retro": {"name": "Look back at markets that differed", "family": "geo", "ceiling": "directional",
              "how": "The ads already ran in some markets and not in others. FOSIT compares those markets with a twin.",
              "run": "lookback"},
}

# The decisions each test can answer. A test that does not answer the decision is never recommended for it.
ANSWERS = {"geo_cells": {"prove", "compare"}, "national_holdout": {"prove", "cut"}, "vendor_split": {"compare"},
           "crossover": {"prove", "cut"}, "geo_heavy_up": {"scale"}, "geo_cut": {"cut"}, "geo_change": {"change"},
           "household_holdout": {"prove", "cut", "audience"}, "ghost_bidding": {"prove", "cut", "audience"}, "retro": {"past"}}

SIZE_RANK = {"xs": 0, "s": 1, "m": 2, "l": 3, "xl": 4}
NOT_LOCKED = "The markets and dates were not locked before the campaign, so the result is a direction at most."


def _one(answers: dict, key: str) -> str | None:
    v = answers.get(key)
    if isinstance(v, (list, tuple, set)):
        return next(iter(v), None)
    return v or None


def _many(answers: dict, key: str) -> set:
    v = answers.get(key)
    if v is None or v == "":
        return set()
    return set(v) if isinstance(v, (list, tuple, set)) else {x.strip() for x in str(v).split("+") if x.strip()}


class _Case:
    """One candidate test while the rules look at it."""

    def __init__(self, design: str):
        self.design = design
        self.score = 0
        self.why: list[str] = []        # why it fits
        self.gives_up: list[str] = []   # what the business accepts to run it
        self.blocked: list[str] = []    # why it cannot run
        self.first: list[str] = []      # what to settle before it can run
        self.expect = DESIGNS[design]["ceiling"]
        self.expect_why = ""
        self.also = False               # the rules found a second use for this test, outside its usual decisions

    def fit(self, points: int, why: str) -> None:
        self.score += points
        self.why.append(why)

    def direction_only(self, why: str) -> None:
        self.expect, self.expect_why = "directional", why


def _geo_rules(c: _Case, a: dict) -> None:
    """What every test with markets needs (§2, §3)."""
    can, data, foot = _many(a, "vendor_can"), _many(a, "data"), _one(a, "footprint")
    if can and "geo" not in can:
        if "unknown" in can:
            c.first.append("Ask each vendor if it can show ads only in a list of markets (states or ZIP codes).")
        else:
            c.blocked.append("The vendor cannot show ads only in the markets you list.")
    if data and "geo_sales" not in data:
        c.blocked.append("This test needs daily sales by market. An order export with ZIP codes is enough.")
    if foot == "local":
        c.blocked.append("All sales come from one market, so there are no markets to compare.")
    elif foot == "regional":
        c.first.append("With few markets, use your own market list and expect wide ranges.")


def _size_rules(c: _Case, a: dict, floor: str = "m") -> None:
    """Market tests need enough orders in each group of markets (§9.3, §14.1)."""
    size = _one(a, "size")
    if size is None:
        return
    if SIZE_RANK[size] < SIZE_RANK[floor]:
        c.blocked.append("With under about 100 orders a day, no group of markets is large enough to show an effect.")
    elif size == "m":
        c.direction_only("At 100 to 400 orders a day, this test sees only large effects (about 25% or more in 4 weeks). "
                         "Expect a direction unless the budget is large for your sales.")
    else:
        c.fit(1, "The business has enough orders for a test with markets.")


def _household_rules(c: _Case, a: dict, need_ghost: bool = False) -> None:
    can, data, risk = _many(a, "vendor_can"), _many(a, "data"), _one(a, "risk")
    if can and "households" not in can and "ghost" not in can:
        if "unknown" in can:
            c.first.append("Ask the vendor if it can keep a random share of households without the ads.")
        else:
            c.blocked.append("The vendor cannot keep a random share of households without the ads.")
    if need_ghost and can and "ghost" not in can:
        if "unknown" in can:
            c.first.append("Ask the vendor if it can log the ads that it would have shown (ghost ads).")
        else:
            c.blocked.append("The vendor cannot log the ads that it would have shown (ghost ads).")
    if data and "household" not in data:
        c.first.append("The vendor, or you, must match purchases to households. Ask for the match rate in each group.")
    if risk == "none_off":
        c.blocked.append("This test keeps some households without the ads, and you said that no ads can go off.")
    if _one(a, "footprint") == "local":
        c.fit(2, "It works in one market, where a test with markets cannot.")
    if _one(a, "size") in ("xs", "s"):
        c.first.append("Check the sizing first: each group needs at least 30 buyers, and a useful test needs many more.")


def _cases(a: dict) -> list[_Case]:
    decision, ads, risk, time = _one(a, "decision"), _one(a, "ads_now"), _one(a, "risk"), _one(a, "time")
    size = _one(a, "size")
    out = []

    c = _Case("geo_cells")
    _geo_rules(c, a), _size_rules(c, a)
    if decision == "compare":
        c.fit(3, "Each vendor gets its own markets, so the comparison is clean.")
    elif decision == "prove":
        c.fit(2, "It shows what the ads bring in the markets that get them.")
    if ads in ("off", "ended"):
        c.fit(2, "The ads do not run now, so most markets can stay without them.")
    elif ads in ("on_everywhere", "on_some"):
        if risk == "most_off":
            c.gives_up.append("The ads go off in most markets for the test.")
        elif risk:
            c.blocked.append("This test needs most markets without the ads, and the ads run now.")
        else:
            c.first.append("This test needs most markets without the ads. Decide if the business can accept that.")
    if decision in ("scale", "cut", "change", "audience", "past"):
        c.score -= 2
    out.append(c)

    c = _Case("national_holdout")
    _geo_rules(c, a), _size_rules(c, a)
    if decision == "prove":
        c.fit(3, "The campaign keeps running in most of the country while the test measures it.")
    elif decision == "cut":
        c.fit(2, "It shows what the business loses when the ads stop, in a small part of the country.")
    else:
        c.score -= 2
    if ads == "on_some":
        c.blocked.append("Before the test the ads must be on everywhere or off everywhere. They ran in some markets only. "
                         "Run them everywhere, or nowhere, for 8 weeks first.")
    elif ads == "on_everywhere":
        c.fit(2, "The ads already run everywhere, and only the held-out markets change.")
    if risk == "none_off":
        c.blocked.append("This test keeps 10% to 20% of the country without the ads, and you said that no ads can go off.")
    elif risk:
        c.gives_up.append("About 10% to 20% of the country gets no ads during the test.")
    if _one(a, "footprint") == "regional":
        c.blocked.append("A holdout needs at least 10 held-out markets, and the sales come from a few regions.")
    out.append(c)

    c = _Case("vendor_split")
    _geo_rules(c, a), _size_rules(c, a)
    if decision == "compare":
        c.fit(3, "Both vendors run at scale, and the test still shows which one works.")
        if ads in ("on_everywhere", "on_some") and risk != "most_off":
            c.fit(1, "Most of the country keeps its ads.")
    else:
        c.score -= 3
    if ads == "on_some":
        c.blocked.append("Before the test the ads must be on everywhere or off everywhere. They ran in some markets only.")
    if risk == "none_off":
        c.blocked.append("This test keeps about 20% of the country without the ads, and you said that no ads can go off.")
    elif risk:
        c.gives_up.append("About 20% of the country gets no ads during the test.")
    out.append(c)

    c = _Case("crossover")
    _geo_rules(c, a)
    if size in ("xs", "s", "m"):
        c.fit(3, "It is built for a small business: each market is compared with itself, so chance matters less.")
        if size == "xs":
            c.direction_only("Under 50 orders a day, this test sees only effects of about 16% or more in 16 weeks. Expect a direction.")
    elif size:
        c.score -= 3
        c.first.append("At your size a test with separate markets is sharper and shorter.")
    if decision == "prove":
        c.fit(2, "It measures one campaign.")
    elif decision == "cut":
        c.fit(1, "It shows what the business loses when the ads stop: each half goes without them half of the time.")
    else:
        c.score -= 2
    if time in ("short", "medium"):
        c.blocked.append("This test needs 16 weeks or more.")
    elif time == "long":
        c.fit(1, "The test can run for the 16 weeks or more that it needs.")
    if risk == "none_off":
        c.blocked.append("Half of the country has no ads at any time, and you said that no ads can go off.")
    elif risk:
        c.gives_up.append("Half of the country has no ads at any time. Each half has them half of the time.")
    c.first.append("Find out how long the ads keep working after they stop. If it is more than a week, the result reads too low.")
    out.append(c)

    for design, wanted, why in (
            ("geo_heavy_up", "scale", "It answers the question directly: what does more spend bring?"),
            ("geo_cut", "cut", "It answers the question directly: what does the business lose with less spend?"),
            ("geo_change", "change", "The new approach runs next to the old one, in the same weeks.")):
        c = _Case(design)
        _geo_rules(c, a), _size_rules(c, a)
        if decision == wanted:
            c.fit(4, why)
        elif design == "geo_heavy_up" and decision == "prove" and risk == "none_off" and ads in ("on_everywhere", "on_some"):
            c.fit(3, "No ads go off. The spend goes up in some markets, and the other markets stay as they are.")
            c.also = True
            c.first.append("This shows what more spend brings. It does not show what today's spend brings.")
        else:
            c.score -= 3
        if ads == "off":
            c.blocked.append("The ads do not run yet, so there is no spend to change. Use a launch test.")
        elif ads == "ended":
            c.blocked.append("The ads stopped, so there is no spend to change. Use a launch test.")
        if design == "geo_cut":
            if risk == "none_off":
                c.blocked.append("This test lowers the spend in some markets, and you said that no ads can go off.")
            else:
                c.gives_up.append("Sales can drop in the test markets (3% to 15% of your sales) during the test.")
                c.first.append("Agree on the largest drop in sales that the business accepts. FOSIT locks it in the plan.")
        if design == "geo_heavy_up":
            c.gives_up.append("The extra spend in the test markets can cost more than it brings.")
        out.append(c)

    c = _Case("household_holdout")
    _household_rules(c, a)
    if decision in ("prove", "cut"):
        c.fit(3, "Chance makes the two groups alike, so the result needs no twin and no history.")
    elif decision == "audience":
        c.fit(1, "It can compare audiences if they are named before the test.")
    else:
        c.score -= 2
    if _one(a, "risk") in ("some_off", "most_off"):
        c.gives_up.append("A share of households (often 10% to 20%) gets no ads during the test.")
    out.append(c)

    c = _Case("ghost_bidding")
    _household_rules(c, a, need_ghost=True)
    if decision == "audience":
        c.fit(4, "It compares only households that the ads reach, so it can show which audiences need the ads.")
    elif decision in ("prove", "cut"):
        c.fit(2, "It is sharper than a holdout when the ads reach a small part of the households.")
    else:
        c.score -= 2
    if _one(a, "risk") in ("some_off", "most_off"):
        c.gives_up.append("A share of households (often 10% to 20%) gets no ads during the test.")
    out.append(c)

    c = _Case("retro")
    _geo_rules(c, a)
    c.direction_only(NOT_LOCKED)
    if decision == "past":
        c.fit(4, "It uses data that you already have.")
    elif ads == "on_some":
        c.fit(2, "The ads already run in some markets only. FOSIT can read that now, before a planned test.")
        c.also = True
    elif ads == "ended":
        c.fit(1, "If the campaign ran in some markets only, FOSIT can read it now.")
        c.also = True
    else:
        c.score -= 3
    if ads in ("on_everywhere", "off"):
        c.blocked.append("The ads must have run in some markets and not in others. "
                         + ("They run in all markets." if ads == "on_everywhere" else "They did not run yet."))
    c.first.append("It works only if the ads ran in some markets and not in others, and nothing else changed in those markets.")
    out.append(c)
    return out


def _brief(a: dict) -> dict:
    """What the people around the test need from it (§18.3): how strong the answer must be, and what to agree first."""
    lead, own, proof, decision = _one(a, "leadership"), _one(a, "own_view"), _one(a, "proof"), _one(a, "decision")
    need = "direction" if proof in ("direction", "any") and lead in (None, "believes") else "firm"
    advice = []
    if lead == "doubts":
        advice.append("Leadership wants proof. Lock a target in the plan (a cost per extra order, or a return), so the test "
                      "can also say \"does not pay\".")
    elif lead == "cuts":
        advice.append("Leadership wants to cut. Lock a target in the plan. A test with no target can never say that the cut is right.")
    elif lead == "divided":
        advice.append("Leadership does not agree. Before the test, write down what each result will change, and get both "
                      "sides to accept it.")
    elif lead == "believes" and need == "direction":
        advice.append("Leadership already believes in the ads. A direction is enough to continue, but do not show it as proof.")
    if own and lead and ((own == "doubt" and lead == "believes") or (own == "works" and lead in ("doubts", "cuts"))):
        advice.append("You and leadership expect different results. Lock the plan and send its fingerprint to them before the "
                      "test, so nobody can say later that the test was set up to win.")
    if own == "works" and lead in (None, "believes"):
        advice.append("Everybody expects a good result. Decide now which result would make you change the spend, "
                      "or the test changes nothing.")
    if proof == "audit":
        advice.append("Finance must be able to check the number. Use a locked plan, and keep the fingerprint email.")
    if decision == "cut" and need != "firm":
        need = "firm"
    return {"need": need, "advice": advice}


def recommend(answers: dict) -> dict:
    """The test that fits the answers, the alternatives, and what cannot work (§18.2).

    answers: question id -> option id (a list, or ids joined with "+", for a question with several answers). Missing
    answers are allowed: the rules use what they have, and `missing` lists the questions that are still open."""
    a = {k: v for k, v in (answers or {}).items() if k in QUESTION_IDS and v not in (None, "", [], ())}
    unknown = sorted(k for k in (answers or {}) if k not in QUESTION_IDS)
    for q in QUESTIONS:
        ids = {o["id"] for o in q["options"]}
        got = _many(a, q["id"]) if q["id"] in a else set()
        if got - ids:
            raise ValueError(f"{q['id']}: unknown answer {sorted(got - ids)}. Use one of {sorted(ids)}.")
    brief = _brief(a)
    rows = []
    decision = _one(a, "decision")
    for c in _cases(a):
        answers_it = decision is None or decision in ANSWERS[c.design] or c.also
        if not answers_it:
            c.score = min(c.score, 0)
        status = "no" if c.blocked else "yes" if c.score > 0 else "possible"
        d = DESIGNS[c.design]
        expect_why = c.expect_why or ("With a locked plan and enough data, this test can give a firm result."
                                      if c.expect == "firm" else "")
        rows.append({"design": c.design, "name": d["name"], "family": d["family"], "how": d["how"], "run": d["run"],
                     "status": status, "score": c.score, "answers_decision": answers_it, "why": c.why, "gives_up": c.gives_up, "first": c.first,
                     "blocked": c.blocked, "expect": c.expect, "expect_why": expect_why})
    # A firm answer first when the people need one; otherwise the best fit, whatever its strength.
    rank = lambda r: (0 if r["status"] == "yes" else 1, 1 if (brief["need"] == "firm" and r["expect"] != "firm") else 0,
                      -r["score"], len(r["first"]))
    open_rows = sorted((r for r in rows if r["status"] != "no" and r["score"] > 0), key=rank)
    best = open_rows[0] if open_rows else None
    out = {"answers": a, "unknown_answers": unknown, "missing": [q for q in QUESTION_IDS if q not in a],
           "ready": all(q in a for q in FIRST_ROUND), "brief": brief, "recommended": best,
           "alternatives": open_rows[1:3], "ruled_out": [r for r in rows if r["status"] == "no" and r["blocked"]],
           "gap": None, "nothing_fits": None, "nearest": None}
    if best and brief["need"] == "firm" and best["expect"] != "firm":
        out["gap"] = ("You need a firm answer, and this test is likely to give a direction only. A larger budget, a longer "
                      "test or more markets can close the gap. If none is possible, run it and report it as a direction.")
    # The nearest test that is not open: fewest things in the way, and a thing the business can change (time, what
    # goes off) before a thing it cannot (its size).
    near = sorted((r for r in rows if r["answers_decision"] and r not in open_rows and (r["blocked"] or r["first"])),
                  key=lambda r: (len(r["blocked"]), any("orders a day" in b for b in r["blocked"]), -r["score"]))
    if not best and out["ready"]:
        out["nearest"] = near[0] if near else None
        out["nothing_fits"] = _nothing(a, out["nearest"])
    elif best and out["gap"]:
        firm = [r for r in near if r["expect"] == "firm"]
        out["nearest"] = firm[0] if firm else None
    return out


def _nothing(a: dict, nearest: dict | None = None) -> str:
    """§18.4: when no test fits, say what is missing and name the nearest test. Do not invent a test."""
    if _one(a, "decision") == "past" or _one(a, "ads_now") == "ended":
        return ("FOSIT cannot measure a campaign that ran in every market at the same time: nothing ran next to it to "
                "compare with. Hold out some markets or households in the next flight.")
    can = _many(a, "vendor_can")
    if can and not can & {"geo", "households", "ghost", "unknown"}:
        return "The vendor must be able to target markets or hold out households. Without one of the two, no test is possible."
    if nearest:
        return (f"No test fits these answers yet. The nearest is \"{nearest['name']}\". What stands in the way: "
                + " ".join(nearest["blocked"] or nearest["first"]))
    return ("No test fits these answers yet. The fastest ways out: a vendor that can hold out a random share of households, "
            "daily sales by market, or a longer test.")
