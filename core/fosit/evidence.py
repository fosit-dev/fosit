"""How strong is a result: firm, a direction only, or only noise (METHODOLOGY.md §19).

A verdict (§8) is decided on the plan's range, 90% by default. Many honest tests end with a range that includes zero.
Some of those still point one way, and a business can use that if it is told plainly what it is. This module gives
every result one of three grades:

- "firm": the plan's range decides (positive, negative, or an effect of the worthwhile size ruled out), the plan was
  locked before the test, and no check stands in the way.
- "directional": no firm answer, but the 80% range is on one side of zero. A direction, not proof.
- "none": the 80% range includes zero. The result is inside the noise, and FOSIT says so.

The 80% level is fixed here, not chosen by the analyst. With no true effect, a result leans up by chance about one
time in ten, and down about one time in ten (§19.2).

A result can also have a *ceiling*: a reason why it can never be more than a direction, whatever its range says. A read
of markets that were not locked before the test, or a household test whose two groups do not match, has that ceiling.
"""

from __future__ import annotations

DIRECTIONAL_LEVEL = 0.80
FIRM_VERDICTS = ("positive", "negative", "no_detectable_lift")
GRADES = ("firm", "directional", "none")


def chance(level: float = DIRECTIONAL_LEVEL) -> str:
    """How often noise alone gives a lean to one side, in words: "1 time in 10" for the 80% range."""
    one_side = (1 - level) / 2
    return f"1 time in {round(1 / one_side):d}"


def grade(verdict: str, lean_interval, *, usable: bool = True, interim: bool = False,
          ceiling_reasons: list[str] | tuple = ()) -> dict:
    """The grade of one result (§19.1).

    verdict: the §8 verdict on the plan's range. lean_interval: (low, high) of the effect at DIRECTIONAL_LEVEL, in the
    same units and sign as the verdict's range. usable: False when a blocking check failed, so no range can be trusted
    (a twin that did not fit, too few purchases). interim: an early read (§8: no verdict, and no direction either,
    because a look before the end finds a lean by chance more often). ceiling_reasons: why this result can be a
    direction at most; empty when nothing limits it."""
    lo, hi = (lean_interval or (None, None))
    reasons = list(ceiling_reasons)
    out = {"grade": "none", "lean": None, "level": DIRECTIONAL_LEVEL, "interval": [lo, hi], "capped": False,
           "reasons": reasons, "why_none": None}
    if interim or not usable:
        out["why_none"] = "early" if interim else "unusable"      # the 80% range was not judged
        return out
    lean = "up" if lo is not None and lo > 0 else "down" if hi is not None and hi < 0 else None
    if verdict in FIRM_VERDICTS:
        if not reasons:
            out.update(grade="firm", lean="up" if verdict == "positive" else "down" if verdict == "negative" else None)
            return out
        # A firm verdict under a ceiling: the numbers stand, the claim does not. It keeps its direction.
        out.update(grade="directional", capped=True,
                   lean="up" if verdict == "positive" else "down" if verdict == "negative" else lean)
        if out["lean"] is None:          # an effect of the worthwhile size "ruled out", but not under a locked plan: no direction to give
            out["grade"] = "none"
        return out
    if lean:
        out.update(grade="directional", lean=lean)
    return out


def cap(ev: dict, reason: str) -> dict:
    """Add a ceiling after the fact (the plan did not match, something else changed in some markets): a firm result
    becomes a direction and keeps its numbers. A result that was already a direction or noise only gains the reason."""
    out = {**ev, "reasons": [*ev.get("reasons", []), reason]}
    if ev.get("grade") == "firm":
        lo, hi = ev.get("interval") or (None, None)
        lean = ev.get("lean") or ("up" if lo is not None and lo > 0 else "down" if hi is not None and hi < 0 else None)
        out.update(grade="directional" if lean else "none", lean=lean, capped=True)
    return out


def label(ev: dict) -> str:
    """The short name a report shows next to a result."""
    g = (ev or {}).get("grade")
    if g == "firm":
        return "Firm"
    if g == "directional":
        return "Direction only"
    why = (ev or {}).get("why_none")
    return "Too early to tell" if why == "early" else "No result" if why == "unusable" else "Only noise"


def sentence(ev: dict, what_up: str = "up", what_down: str = "down", plan_level: float = 0.90) -> str:
    """One or two plain sentences that say what the grade means for this result (§19.1). what_up / what_down: the words
    for the two sides, for example "more sales with the ads" and "fewer sales with the ads"."""
    g, lean = ev.get("grade"), ev.get("lean")
    side = what_up if lean == "up" else what_down
    if g == "firm":
        return f"This is a firm result: the plan's {plan_level:.0%} range decides it."
    if g == "directional" and ev.get("capped"):
        why = ev["reasons"][0] if ev.get("reasons") else "the test has a limit"
        return (f"This is a direction, not proof. The numbers point to {side}, but {why} "
                "Use it to choose the next step. Do not show it as proof.")
    if g == "directional":
        return (f"This is a direction, not proof. The {ev['level']:.0%} range points to {side}, and the plan's "
                f"{plan_level:.0%} range includes zero. With no real effect, a test points this way by chance about "
                f"{chance(ev['level'])}. Use it to choose the next step. Do not show it as proof.")
    if ev.get("why_none") == "early":
        return ("It is too early for a grade. The test has not ended, and a look before the end finds a direction by chance "
                "more often. Read the test again when it ends.")
    if ev.get("why_none") == "unusable":
        return "There is no grade: a check failed, so the range cannot be trusted. Do not read a direction into the best estimate."
    limit = f" The result also has a limit: {ev['reasons'][0]}" if ev.get("reasons") else ""
    return (f"There is no direction: the {ev.get('level', DIRECTIONAL_LEVEL):.0%} range includes zero. "
            f"The result is inside the noise. Do not read a direction into the best estimate.{limit}")
