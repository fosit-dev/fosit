"""JSON-in / JSON-out entry points for the web worker (Pyodide).

Everything here is a thin wrapper around the statistical modules; it holds the
loaded panel between calls so large data crosses the JS/Python boundary once.
All inputs and outputs are plain dicts/lists/numbers/strings.
"""

from __future__ import annotations

import csv
import math
from importlib import resources

import numpy as np

from . import (__version__, ascm, audience, audience_report, conformal, crossover, explain, explore, holdout, lookback,
               orders, placebo, power, selection, synthetic)
from .estimate import at_cell_level
from .panel import Panel, load_kpi_history

_state: dict = {}


def _clean(obj):
    """Make numpy scalars / non-finite floats JSON-safe (inf/nan -> None)."""
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def version() -> dict:
    return {"fosit_core": __version__, "numpy": np.__version__}


def geo_attributes(unit: str) -> list[dict]:
    """Shipped attributes for 'cbsa' or 'state' (see core/fosit/geo_data/README.md)."""
    name = {"cbsa": "cbsa_attributes.csv", "state": "state_attributes.csv"}[unit]
    text = resources.files("fosit").joinpath("geo_data", name).read_text(encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    for r in rows:
        r["population"] = int(r["population"]) if r.get("population") else None
        r["treatment_eligible"] = r.get("treatment_eligible", "true") == "true"
    return rows


def load_history(csv_text: str, geo_unit: str = "custom") -> dict:
    """Validate KPI history (SCHEMA.md §1). Keeps the panel for later calls."""
    valid = None
    attrs = []
    if geo_unit in ("cbsa", "state"):
        attrs = geo_attributes(geo_unit)
        valid = {r["geo_id"] for r in attrs}
    panel, issues = load_kpi_history(csv_text, valid)
    _state["panel"] = panel
    _state["attributes"] = {r["geo_id"]: r for r in attrs}
    out = {"ok": panel is not None, "summary": None, "geos": [], "issues": [i.to_dict() for i in issues]}
    if panel is not None:
        kpi = "orders" if "orders" in panel.kpis else "revenue"
        mat = panel.kpis[kpi]
        totals = mat.sum(axis=1)
        share = totals / totals.sum() if totals.sum() > 0 else totals
        names = {g: a.get("geo_name", g) for g, a in _state["attributes"].items()}
        out["summary"] = {**panel.summary(), "daily_totals": mat.sum(axis=0).round(2).tolist(), "chart_kpi": kpi}
        out["geos"] = sorted(({"geo_id": g, "name": names.get(g, g), "share": float(sh)}
                              for g, sh in zip(panel.geos, share)), key=lambda r: -r["share"])
    return _clean(out)


def sample_history(end: str, seed: int = 2026) -> str:
    """CSV text of clearly-synthetic sample data on real CBSA codes, ending on `end` (YYYY-MM-DD)."""
    return synthetic.sample_cbsa_history(geo_attributes("cbsa"), end, seed=seed).to_csv(index=False, lineterminator="\n")


def aggregate_orders(csv_text: str, geo_unit: str, mapping_text: str | None = None) -> dict:
    """Order-level export -> KPI-history CSV text (SCHEMA.md §2), for load_history."""
    if mapping_text:
        zip_map, issues = orders.user_zip_map(mapping_text)
        if zip_map is None:
            return _clean({"ok": False, "csv": None, "issues": [i.to_dict() for i in issues]})
    else:
        zip_map = orders.shipped_zip_map(geo_unit)
    long, issues = orders.aggregate_orders(csv_text, zip_map)
    return _clean({"ok": long is not None, "csv": long.to_csv(index=False, lineterminator="\n") if long is not None else None,
                   "issues": [i.to_dict() for i in issues]})


def design_chart(cells: list, control: list, kpi: str = "orders", pre_days: int = 84, holdout_days: int = 28,
                 design: str = "geo_cells", donor_scale: str | None = None) -> dict:
    """Each cell's average daily KPI vs its twin over the planning window (§9.3 holdout fit), for charts.

    For a national holdout (§13) the one series is the holdout's sales index (1 = its average) vs its twin.
    donor_scale: for geo cells, find_designs()["donor_scale"], so the chart shows the twin that the search scored (§4.6)."""
    panel = _panel()
    n = min(pre_days, panel.n_days)
    cols = np.arange(panel.n_days - n, panel.n_days)
    mat = panel.kpis[kpi][:, cols]
    rows_ok = (mat != 0).mean(axis=1) >= 0.5
    n_fit = n - holdout_days
    if design == "crossover":   # §14: the two halves' weekly sales, each indexed to its own average
        wk = (n // 7) * 7
        a = mat[panel.rows(cells[0]), -wk:].sum(axis=0).reshape(-1, 7).sum(axis=1)
        b = mat[panel.rows(control), -wk:].sum(axis=0).reshape(-1, 7).sum(axis=1)
        return _clean({"dates": [d.strftime("%Y-%m-%d") for d in panel.dates[cols][-wk:][::7]], "fit_end": int(len(a)),
                       "cells": [{"observed": (a / a.mean()).round(4).tolist(), "twin": (b / b.mean()).round(4).tolist()}]})
    if design == "national_holdout":
        charts = []
        for cell in cells:   # one twin of the holdout per cell, from that cell's markets (§13.7)
            campaign = [r for r in panel.rows(cell) if rows_ok[r]]
            y1, Y0 = holdout.index_rows(mat, panel.rows(control), campaign, n_fit)
            fit = ascm.fit(y1, Y0, n_fit)
            charts.append({"observed": y1.round(4).tolist(), "twin": fit.counterfactual.round(4).tolist()})
        return _clean({"dates": [d.strftime("%Y-%m-%d") for d in panel.dates[cols]], "fit_end": int(n_fit), "cells": charts})
    donors = [g for g in control if rows_ok[panel.rows([g])[0]]]
    out = []
    for cell in cells:
        y1 = mat[panel.rows(cell)].mean(axis=0)
        Y0 = mat[panel.rows(donors)]
        fit = ascm.fit(y1, at_cell_level(y1, Y0, n_fit) if donor_scale == "cell_level" else Y0, n_fit)
        out.append({"observed": y1.round(3).tolist(), "twin": fit.counterfactual.round(3).tolist()})
    return _clean({"dates": [d.strftime("%Y-%m-%d") for d in panel.dates[cols]], "fit_end": int(n_fit), "cells": out})


def _panel() -> Panel:
    if _state.get("panel") is None:
        raise RuntimeError("Load KPI history first.")
    return _state["panel"]


# §9.3: below this many orders a day in the smallest group a design can have, counting noise alone makes a daily
# fit error above 5% (1/sqrt(400)), half the gate, so fit is judged on weekly totals instead.
SMALL_GROUP_ORDERS = 400

# §4.6: the twin a new geo-cells plan is searched, sized and read with: each donor at the cell's level. A caller asks
# find_designs for it (the app, the skill and the validation studies do) and locks the planner's answer. A caller that
# does not ask gets raw donors: a client from before §4.6 cannot lock method.donor_scale, and its plan must still be
# sized on the twin it will be read with. Plans without the field are read on raw donors, as they were planned.
DONOR_SCALE = "cell_level"


def choose_fit_period(panel: Panel, requested: str, share_min: float, shortest_test: int) -> str:
    """"day" or "week" for the fit gate. "auto" looks at orders (if the file has them) in the smallest group allowed."""
    if requested in ("day", "week"):
        return requested if requested == "day" or shortest_test % 7 == 0 else "day"
    if "orders" not in panel.kpis or shortest_test % 7:
        return "day"
    per_day = float(panel.kpis["orders"][:, -min(84, panel.n_days):].sum(axis=0).mean())
    return "week" if share_min * per_day < SMALL_GROUP_ORDERS else "day"


def find_crossover(config: dict, progress=None) -> dict:
    """§14: balanced halves for a geo crossover, with each test length's sensitivity. config: kpi, block_days (7|14|28),
    durations (days, an even number of blocks each, at least 6), seed, excluded, balance_max, budgets ([total]), alpha,
    power_target, half_life (days the ads' effect takes to fade by half; planning assumption)."""
    panel = _panel()
    attrs = _state.get("attributes", {})
    L = int(config.get("block_days", 14))
    durations = [int(d) for d in config.get("durations", (L * 8, L * 12))]
    blocks = tuple(d // L for d in durations)
    if any(d % L or (d // L) % 2 or d // L < 6 for d in durations):
        raise ValueError("Each test length must be an even number of blocks, at least 6 (with 4, chance alone can't be ruled out).")
    pop = {g: a["population"] for g, a in attrs.items() if a.get("population")} or config.get("population")
    cfg = crossover.CrossoverConfig(
        kpi=config.get("kpi", "orders"), block_days=L, n_blocks=blocks, alpha=float(config.get("alpha", 0.10)),
        power_target=float(config.get("power_target", 0.80)), balance_max=float(config.get("balance_max", 0.10)),
        seed=int(config.get("seed", 0)), excluded=set(config.get("excluded", [])),
        not_eligible={g for g, a in attrs.items() if not a.get("treatment_eligible", True)}, population=pop,
        power_designs=int(config.get("power_designs", 5)),
        half_life=float(config.get("half_life", crossover.PLANNING_HALF_LIFE)))
    budget = float((config.get("budgets") or [0])[0])
    out = crossover.find_halves(panel, cfg, budget, progress)
    out["aggregation"] = "daily"
    return _clean(out)


def find_designs(config: dict, progress=None) -> dict:
    """Market selection (§9) then power simulation (§10) on the best designs. A crossover (§14) goes to find_crossover.

    config keys (all optional except budgets): n_cells, kpi, pre_days, durations,
    cooldown_days, share_min, share_max, min_control_share, balance_max, fit_max,
    n_candidates, seed, excluded, alpha, statistic, permutations ("moving_block"|"iid"),
    power_target, power_designs (how many designs get a power simulation),
    budgets (list, one per cell), placebos (placebo cells per power curve, §5.6; 0 = off),
    design ("geo_cells" | "national_holdout": then share_min/share_max bound the holdout's
    share and every other market goes to one of the n_cells cells, §13),
    fit_period ("day" | "week" | "auto", default auto: judge twin fit on weekly totals when the
    smallest group would sell under SMALL_GROUP_ORDERS orders a day, §9.3),
    donor_scale (geo cells only, §4.6. "cell_level", the value of DONOR_SCALE: the search scores, and the power
    simulation sizes, each twin with its donors at the cell's level; new plans ask for this. Absent or "none": the twin
    of FOSIT before that, on raw donors, so a caller that does not know the option keeps one twin from plan to read).

    The result's "donor_scale" says which twin was used ("cell_level", or None). A plan made from the result must lock
    it as method.donor_scale, so the read builds the same twin; None means the plan has no such field. A caller that
    asked for "cell_level" and gets no such answer is talking to an older engine and must not lock the result.
    """
    if config.get("design") == "crossover":
        return find_crossover(config, progress)
    panel = _panel()
    attrs = _state.get("attributes", {})
    durations = tuple(int(d) for d in config.get("durations", (21, 28, 42, 56)))
    pop = {g: a["population"] for g, a in attrs.items() if a.get("population")} or config.get("population")
    holdout = config.get("design", "geo_cells") == "national_holdout"
    n_cells_cfg = int(config.get("n_cells", 1 if holdout else 2))
    share_min = float(config.get("share_min", (0.10 if n_cells_cfg == 1 else 0.15) if holdout else 0.03))
    fit_period = choose_fit_period(panel, config.get("fit_period", "auto"), share_min, min(durations))
    asked = config.get("donor_scale") or "none"
    if asked not in ("cell_level", "none"):
        raise ValueError(f"donor_scale must be 'cell_level' or 'none', not {asked!r}")
    donor_scale = "cell_level" if asked == "cell_level" and not holdout else None   # a holdout indexes its series (§13.3)
    sel_cfg = selection.SelectionConfig(
        n_cells=int(config.get("n_cells", 1 if holdout else 2)), kpi=config.get("kpi", "orders"), holdout=holdout,
        pre_days=min(int(config.get("pre_days", 84)), panel.n_days), test_days=min(durations),
        share_min=share_min, fit_period=7 if fit_period == "week" else 1,
        share_max=float(config.get("share_max", (0.20 if n_cells_cfg == 1 else 0.25) if holdout else 0.15)),
        min_control_share=float(config.get("min_control_share", 0.5)),
        balance_max=float(config.get("balance_max", 0.10)), fit_max=float(config.get("fit_max", 0.10)),
        n_candidates=int(config.get("n_candidates", 2000)), seed=int(config.get("seed", 0)),
        min_holdout_geos=int(config.get("min_holdout_geos", 10)),
        excluded=set(config.get("excluded", [])),
        not_eligible={g for g, a in attrs.items() if not a.get("treatment_eligible", True)},
        population=pop, scale_donors=donor_scale == "cell_level",
    )
    selector = selection.MarketSelector(panel, sel_cfg)
    found = selector.run(progress)
    designs = found["designs"]
    perms = conformal.Permutations(config.get("permutations", "moving_block"), seed=int(config.get("seed", 0)))
    cooldown = int(config.get("cooldown_days", 7))
    pow_cfg = power.PowerConfig(
        kpi=sel_cfg.kpi, pre_days=sel_cfg.pre_days, durations=durations, adaptive_pre=True, holdout=holdout,
        cooldown_days=cooldown, alpha=float(config.get("alpha", 0.10)),
        statistic=config.get("statistic", "abs_sum"), permutations=perms,
        power_target=float(config.get("power_target", 0.80)),
        placebos=int(config.get("placebos", placebo.N_PLACEBOS)), seed=int(config.get("seed", 0)),
        scale_donors=donor_scale == "cell_level",
    )
    budgets = [float(b) for b in config.get("budgets", [])] or [0.0] * sel_cfg.n_cells
    n_power = int(config.get("power_designs", 5))
    for i, d in enumerate(designs[:n_power]):
        cells = power.PowerSimulator(panel, d.cells, d.control, pow_cfg).run(
            (lambda p, i=i: progress({**p, "design": i + 1, "designs": min(n_power, len(designs))})) if progress else None)
        for c in cells:
            for curve in c["curves"]:
                curve["money"] = power.money(curve, budgets[c["cell_index"]], sel_cfg.kpi)
        d.power = {"cells": cells}

    def rank_key(d: selection.Design):
        if not d.power:
            return (2, math.inf, max(d.fit))
        flagged = any(cv["calibration_flag"] for c in d.power["cells"] for cv in c["curves"])
        primary = [cv for c in d.power["cells"] for cv in c["curves"] if cv["test_days"] == durations[0]]
        worst = max((cv["mde"] if cv["mde"] is not None else math.inf) for cv in primary)
        return (1 if flagged else 0, worst, max(d.fit))

    designs.sort(key=rank_key)
    too_large = None
    if not holdout:         # geo cells: the markets that never get the test ads (§9.2). In a holdout every large market has the ads.
        from . import explain
        too_large = selector.too_large()
        names = {g: a.get("geo_name") or g for g, a in attrs.items()}
        for m in too_large["markets"]:
            m["name"] = names.get(m["geo_id"], m["geo_id"])
        too_large["note"] = explain.too_large_note(too_large, names)
    return _clean({"designs": [d.to_dict() for d in designs], "funnel": found["funnel"], "too_large": too_large,
                   "best_failing": [d.to_dict() for d in found["best_failing"]], "fit_period": fit_period,
                   "donor_scale": donor_scale,
                   "settings": {"selection": {k: v for k, v in vars(sel_cfg).items()
                                              if k not in ("excluded", "not_eligible", "population")},
                                "power": {**{k: v for k, v in vars(pow_cfg).items() if k != "permutations"},
                                          "permutations": vars(perms)}}})


def season_check(test_start: str, test_days: int, kpi: str = "orders", design: str = "geo_cells",
                 donor_scale: str | None = None) -> dict:
    """Is the test in a different season from the last 4 weeks of history, which the money figures use (§10.2)?
    Returns power.season's numbers and `note`: the plain sentence for the planner, or None when there is nothing to say.
    donor_scale: find_designs()["donor_scale"], the twin the plan will lock (§4.6); it decides what the note says about
    a season's effect on a geo-cells result."""
    from . import explain

    out = power.season(_panel(), kpi, test_start, int(test_days))
    out["note"] = explain.season_note(out, kpi, design, donor_scale)
    return _clean(out)


# ---- Read module (METHODOLOGY.md §6-§8, §11) ----

def load_spend(csv_text: str, commitment: dict) -> dict:
    """Validate the spend & delivery file against the locked plan (SCHEMA.md §3). Keeps it for run_read."""
    from .spend import load_spend as _load

    d = commitment["dates"]
    data, issues = _load(csv_text, commitment["cells"], d["test_start"], d["cooldown_end"])
    _state["spend"] = data
    summary = None
    if data is not None:
        by = data.rows.groupby("cell_id").agg(spend=("spend", "sum"), impressions=("impressions", "sum"))
        summary = {cid: {"spend": float(r.spend), "impressions": float(r.impressions)} for cid, r in by.iterrows()}
        summary["_dates"] = {"first": data.rows["date"].min().strftime("%Y-%m-%d") if len(data.rows) else None,
                             "last": data.rows["date"].max().strftime("%Y-%m-%d") if len(data.rows) else None}
    return _clean({"ok": data is not None, "issues": [i.to_dict() for i in issues], "summary": summary})


def clear_spend() -> dict:
    _state["spend"] = None
    return {"ok": True}


def run_read(commitment: dict, plan_hash: str, today: str, appendix: dict | None = None, progress=None,
             plan_ok: bool | None = None) -> dict:
    """Per-cell results, head-to-head and data-based honesty checks, using only the plan's settings.

    plan_ok: False when the plan file was changed after it was locked, or does not match the fingerprint from before the
    test. Every result is then a direction at most (METHODOLOGY.md §19.1). None when no fingerprint was given."""
    from .read import run_read as _run

    out = _run(_panel(), commitment, _state.get("spend"), today, appendix, plan_hash, progress, plan_ok)
    if out.get("ok"):
        out["summary"] = explain.summary(out, commitment)
    return out


def plan_html(plan: dict, names: dict | None = None, read_url: str | None = None, level: str = "guided") -> str:
    """The locked plan as one interactive HTML file: the design's anatomy, timeline, checklist and sensitivity."""
    return explain.render(explain.plan_payload(plan, names, read_url, level))


def results_html(plan: dict, result: dict, names: dict | None = None, checks: list | None = None,
                 level: str = "guided", plan_ok: bool | None = None) -> str:
    """The results as one interactive HTML file: the answer, a value slider, annotated charts and every check."""
    return explain.render(explain.results_payload(plan, result, names, checks, level, plan_ok))


# ---- Exploration (METHODOLOGY.md §18) ----

def explore_questions() -> list:
    """The interview: every question with its answers, in the order to ask them."""
    return explore.QUESTIONS


def explore_first_round() -> list:
    """The ids of the questions to ask first: enough for a first recommendation (§18.2)."""
    return list(explore.FIRST_ROUND)


def explore_recommend(answers: dict) -> dict:
    """The test that fits the answers, the alternatives, and what cannot work with the reason."""
    return _clean(explore.recommend(answers))


# ---- Look back (§22) ----

def lookback_plan(config: dict) -> dict:
    """The settings a look back will use, in the shape of a plan's commitment (not locked). Load the spend file against it."""
    return _clean(lookback.commitment(_panel(), config))


def lookback_read(config: dict, today: str, progress=None) -> dict:
    """Read markets that already differed, with no locked plan. Every result is a direction at most (§19, §22).
    Returns the Read module's result, with `commitment` (the settings used) and `lookback_note`."""
    from .read import run_read as _run

    c = lookback.commitment(_panel(), config)
    out = _run(_panel(), c, _state.get("spend"), today, None, "", progress)
    if out.get("ok"):
        out["summary"] = explain.summary(out, c)
        out["summary"]["notes"].insert(0, lookback.NOTE)
    out["commitment"] = c
    out["lookback_note"] = lookback.NOTE
    return _clean(out)


# ---- Household tests (§20) ----

def household_size(config: dict) -> dict:
    """What a household test can see before it runs (§20.4). config: households, baseline_rate (or weekly_rate and
    weeks), optional reach, reached_rate, control_share, alpha, power. Returns one sizing, and the table over the
    usual control shares."""
    rate = config.get("baseline_rate")
    if rate is None:
        rate = audience.window_rate(float(config["weekly_rate"]), float(config.get("weeks", 4)))
    args = (float(config["households"]), float(rate), config.get("reach") or None, config.get("reached_rate") or None,
            float(config.get("alpha", 0.10)), float(config.get("power", 0.80)))
    share = float(config.get("control_share", 0.20))
    return _clean({"chosen": audience.size(args[0], share, *args[1:]), "table": audience.sizing_table(*args),
                   "baseline_rate": rate})


def household_commitment(config: dict, tool: dict, created_at: str) -> dict:
    """The locked part of a household-test plan (§20.6). The caller fingerprints it like any plan."""
    return _clean(audience.commitment(config, tool, created_at))


def household_load(level: str, files: dict, window: dict | None = None) -> dict:
    """Load household-test data at one of three levels (SCHEMA.md §8) and keep it for household_read.

    level "summary": files = {summary}. "households": files = {households}. "logs": files = {exposures, purchases,
    assignment?}, and window = {start, end, ads_end} (the plan's test_start, cooldown_end and test_end)."""
    w = window or {}
    if level == "summary":
        data, issues = audience.load_summary(files["summary"])
    elif level == "households":
        data, issues = audience.load_households(files["households"])
    elif level == "logs":
        data, issues = audience.load_logs(files["exposures"], files["purchases"], files.get("assignment"),
                                          w.get("start"), w.get("end"), w.get("ads_end"))
    else:
        raise ValueError("level must be 'summary', 'households' or 'logs'")
    _state["household"] = data
    counts = None
    if data is not None:
        counts = {v: {g: arm.to_dict() for g, arm in data.arms[(v, audience.EVERYONE)].items()} for v in audience.VIEWS if data.has(v)}
    return _clean({"ok": data is not None, "issues": [i.to_dict() for i in issues], "level": level, "counts": counts,
                   "segments": data.segments("reached" if data.has("reached") else "all") if data else []})


def household_read(commitment: dict | None = None, options: dict | None = None) -> dict:
    """Read a household test (§20). options: design, control_share (used with no plan), spend, attributed, today,
    plan_ok. Adds `summary`: the answer in plain words."""
    if _state.get("household") is None:
        raise RuntimeError("Load the household-test data first.")
    o = options or {}
    out = audience.read(_state["household"], commitment, design=o.get("design"), control_share=o.get("control_share"),
                        spend=o.get("spend"), attributed=o.get("attributed"), today=o.get("today"), plan_ok=o.get("plan_ok"))
    if out.get("ok"):
        out["summary"] = audience_report.answer(out, commitment)
    return out


def household_plan_markdown(commitment: dict, fingerprint: str = "") -> str:
    """The locked household-test plan in plain words (§20.6)."""
    return audience_report.plan_markdown(commitment, fingerprint)


def household_plan_html(commitment: dict, fingerprint: str = "") -> str:
    return audience_report.plan_html(commitment, fingerprint)


def household_markdown(result: dict, commitment: dict | None = None, title: str | None = None) -> str:
    return audience_report.markdown(result, commitment, title)


def household_html(result: dict, commitment: dict | None = None, title: str | None = None) -> str:
    """The household-test report as one HTML file that works offline and sends no data."""
    return audience_report.html(result, commitment, title)
