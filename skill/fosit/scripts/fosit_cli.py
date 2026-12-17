#!/usr/bin/env python3
"""FOSIT from the command line: find the test that fits, then plan, lock, verify and read it, with the same engine as the web app.

    python fosit_cli.py setup
    python fosit_cli.py explore                       # the interview questions
    python fosit_cli.py explore --answer decision=prove --answer size=m [...]    # the test that fits the answers
    python fosit_cli.py check   SALES.csv --unit state
    python fosit_cli.py orders  ORDERS.csv --unit cbsa --out sales.csv [--mapping zip_to_market.csv]
    python fosit_cli.py sample  --unit state --out sample.csv [--end 2026-11-01]
    python fosit_cli.py plan    SALES.csv --unit state --design cells|holdout|split [...] --out plan_work/
    python fosit_cli.py lock    plan_work/ --choose 1 --weeks 4 --name "Q1 CTV test" --confirm-targeting [...]
    python fosit_cli.py verify  PLAN.fosit-plan.json [--fingerprint HASH]
    python fosit_cli.py read    PLAN.fosit-plan.json --sales SALES.csv [--spend SPEND.csv] --out results/ [...]
    python fosit_cli.py anatomy PLAN.fosit-plan.json [--results results/results.json] [--level brief|guided|full]

Tests that change the spend in some markets (more, less, a pause, a new approach) use `plan --change ...`.
Tests with households, not markets:

    python fosit_cli.py household-size --households 400000 --weekly-rate 0.004 --weeks 5 [--reach 0.3]
    python fosit_cli.py household-plan --design holdout|ghost --name "..." --test-start 2027-02-01 --weeks 4 [...] --confirm-blocking --out plan/
    python fosit_cli.py household-read [--plan PLAN.fosit-plan.json] --summary GROUPS.csv [--spend 20000] --out results/

A campaign that already ran in some markets and not in others (a direction at most, never proof):

    python fosit_cli.py lookback SALES.csv --unit state --test-markets CA,TX --test-start 2026-09-01 --test-end 2026-09-28 --out lookback/

Every command prints a short Markdown summary (aggregates only, never raw rows) and writes its
full output to files. plan, lock and read also write an interactive HTML page (designs.html,
plan.html, report.html): one self-contained file with the answer, schematics of how the test works,
charts to explore and a detail switch (brief for leaders, guided for marketers, full for analysts).

The engine is FOSIT's own Python core (github.com/fosit-dev/fosit), pinned
below so results are reproducible; the plan records the exact code fingerprint it ran with.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

FOSIT_REPO = "https://github.com/fosit-dev/fosit"
FOSIT_REF = os.environ.get("FOSIT_REF", "e508dd0")          # pinned engine version (a commit or tag)
HOME = Path(os.environ.get("FOSIT_ENV", Path.home() / ".fosit"))
VENV = HOME / f"venv-{FOSIT_REF}"


# ---------------------------------------------------------------------------- engine

def _venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _local_core() -> Path | None:
    """A FOSIT checkout to use instead of the pinned install (FOSIT_HOME, or the current repo)."""
    for root in filter(None, [os.environ.get("FOSIT_HOME"), os.getcwd()]):
        core = Path(root) / "core"
        if (core / "fosit" / "api.py").exists():
            return core
    return None


def _engine_ready() -> bool:
    try:
        import fosit  # noqa: F401
        import numpy, pandas, scipy  # noqa: F401,E401
        return True
    except ImportError:
        return False


def _find_python() -> list[str] | None:
    """A Python >= 3.12 to build the engine's environment with (uv can fetch one if none is installed)."""
    if sys.version_info >= (3, 12):
        return [sys.executable]
    if shutil.which("uv"):
        return ["uv"]
    for name in ("python3.14", "python3.13", "python3.12", "python3", "python"):
        exe = shutil.which(name)
        if not exe:
            continue
        out = subprocess.run([exe, "-c", "import sys; print(sys.version_info >= (3, 12))"], capture_output=True, text=True)
        if out.stdout.strip() == "True":
            return [exe]
    return None


def ensure_engine() -> None:
    """Import the engine, installing it into ~/.fosit on first use and re-running this script there."""
    local = _local_core()
    if local:
        sys.path.insert(0, str(local))
    if _engine_ready():
        return
    py = _venv_python()
    if not py.exists():
        maker = _find_python()
        if maker is None:
            sys.exit("FOSIT needs Python 3.12 or newer. Install it (or `uv`, which fetches one), then run this again.")
        HOME.mkdir(parents=True, exist_ok=True)
        print(f"Setting up FOSIT's engine ({FOSIT_REF}) in {VENV} (one time)...", file=sys.stderr)
        pkg = f"fosit-core @ git+{FOSIT_REPO}@{FOSIT_REF}#subdirectory=core"
        if maker == ["uv"]:
            subprocess.run(["uv", "venv", "--python", "3.12", str(VENV)], check=True, stdout=sys.stderr)
            subprocess.run(["uv", "pip", "install", "--python", str(py), pkg], check=True, stdout=sys.stderr)
        else:
            subprocess.run([*maker, "-m", "venv", str(VENV)], check=True, stdout=sys.stderr)
            subprocess.run([str(py), "-m", "pip", "install", "--quiet", pkg], check=True, stdout=sys.stderr)
    if Path(sys.prefix).resolve() == VENV.resolve():   # already inside the engine's environment (its python is often a symlink)
        sys.exit("The FOSIT environment exists but the engine won't import. Delete it and run `setup` again: " + str(VENV))
    os.execv(str(py), [str(py), *sys.argv])


def core_sha256() -> str:
    """Fingerprint of the engine's code: the same reproducible zip the web app publishes as fosit-core.json.

    The file types are those of web/scripts/build_core_bundle.py; tests/test_fingerprint.py holds the two together."""
    import fosit
    pkg = Path(fosit.__file__).parent
    buf = io.BytesIO()
    files = sorted((p, "fosit/" + p.relative_to(pkg).as_posix()) for p in pkg.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".csv", ".json", ".md", ".html"))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p, arc in sorted(files, key=lambda x: x[1]):
            info = zipfile.ZipInfo(arc, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3      # Python writes 0 here on Windows; the zip's bytes are the fingerprint, so fix it
            z.writestr(info, p.read_bytes())
    return hashlib.sha256(buf.getvalue()).hexdigest()


# ---------------------------------------------------------------------------- helpers

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def plan_hash(commitment: dict) -> str:
    """SHA-256 of the RFC 8785 canonical commitment (docs/PREREGISTRATION.md: this form equals RFC 8785 for FOSIT plans)."""
    return sha256_bytes(json.dumps(commitment, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())


def rnd(x: float, digits: int) -> float:
    """Schema-safe rounding: numbers in a commitment are integers or decimals with |x| in [0.0001, 1e15)."""
    r = round(float(x), digits)
    if r == int(r):
        return int(r)
    return r if abs(r) >= 1e-4 else 0.0001 * (1 if r > 0 else -1)


def pct(x, d=1):
    return "–" if x is None else f"{x * 100:.{d}f}%"


def money(x, cur="USD"):
    if x is None:
        return "–"
    sym = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "CA$", "AUD": "A$"}.get(cur, cur + " ")
    return f"{sym}{x:,.0f}" if abs(x) >= 100 else f"{sym}{x:,.2f}"


def num(x):
    return "–" if x is None else f"{x:,.0f}"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def issues_md(issues: list[dict]) -> str:
    if not issues:
        return "No issues found.\n"
    out = []
    for i in issues:
        mark = "ERROR" if i["severity"] == "error" else "warning"
        out.append(f"- **{mark}** `{i['code']}`: {i['message']}")
    return "\n".join(out) + "\n"


def load_sales(path: str, unit: str) -> dict:
    from fosit import api
    text = Path(path).read_text(encoding="utf-8-sig")
    out = api.load_history(text, unit)
    out["_sha256"] = sha256_bytes(Path(path).read_bytes())
    out["_rows"] = max(0, len(text.rstrip().splitlines()) - 1)
    return out


MAPPING_NAMES = {
    "cbsa": "Census 2020 ZCTA-county + OMB July 2023 CBSA delineation (FOSIT geo_data)",
    "state": "Census 2020 ZCTA-county relationship, by state (FOSIT geo_data)",
}


# ---------------------------------------------------------------------------- commands

def cmd_setup(a) -> None:
    import fosit, numpy
    print(f"FOSIT engine {fosit.__version__} (ref {FOSIT_REF}), numpy {numpy.__version__}, code fingerprint {core_sha256()[:16]}…")
    print(f"Engine location: {Path(fosit.__file__).parent}")


def cmd_check(a) -> None:
    out = load_sales(a.sales, a.unit)
    print(f"## Sales file check: {Path(a.sales).name}\n")
    if out["summary"]:
        s = out["summary"]
        print(f"- {s['days']} days ({s['weeks']} weeks), {s['first_date']} to {s['last_date']}")
        print(f"- {s['geos']} markets ({a.unit}); KPIs: {', '.join(s['kpis'])}")
        top = ", ".join(f"{g['name']} {pct(g['share'])}" for g in out["geos"][:5])
        print(f"- Largest markets by share of sales: {top}")
        weeks = s["days"] / 7
        print(f"- History: {'enough (12+ weeks)' if weeks >= 12 else 'short: under 12 weeks widens every range' if weeks >= 8 else 'too short: under 8 weeks, plans are unreliable'}")
    print("\n### Issues\n")
    print(issues_md(out["issues"]))
    print("Result:", "OK" if out["ok"] else "NOT USABLE until the errors above are fixed")


def cmd_orders(a) -> None:
    from fosit import api
    mapping = Path(a.mapping).read_text(encoding="utf-8-sig") if a.mapping else None
    out = api.aggregate_orders(Path(a.orders).read_text(encoding="utf-8-sig"), a.unit, mapping)
    print(f"## Order export → daily sales by market ({a.unit})\n")
    print(issues_md(out["issues"]))
    if out["ok"]:
        write(Path(a.out), out["csv"])
        print(f"Wrote {a.out}. Next: `check` it, then `plan`.")


def cmd_sample(a) -> None:
    from fosit import api, synthetic
    end = a.end or (date.today() - timedelta(days=1)).isoformat()
    if a.unit == "state":
        df = synthetic.sample_state_history(api.geo_attributes("state"), end, n_days=182, seed=a.seed)
        text = df.to_csv(index=False)
    else:
        text = api.sample_history(end, seed=a.seed)
    write(Path(a.out), text)
    print(f"Wrote synthetic sample data ({a.unit}, 26 weeks to {end}) to {a.out}. It is clearly fake: use it to try FOSIT, never as real results.")


def _design_cfg(a, summary: dict) -> dict:
    holdout = a.design in ("holdout", "split")
    n_cells = 1 if a.design in ("holdout", "crossover") else (a.cells or 2)
    labels = [x.strip() for x in a.labels.split(",")] if a.labels else (
        ["Campaign"] if a.design in ("holdout", "crossover") else [f"Cell {i + 1}" for i in range(n_cells)])
    if len(labels) != n_cells:
        sys.exit(f"--labels has {len(labels)} names but the design has {n_cells} cells.")
    split = [float(x) for x in a.split.split(",")] if a.split else [100 / n_cells] * n_cells
    if len(split) != n_cells or abs(sum(split) - 100) > 0.01:
        sys.exit("--split must give one percentage per cell, adding up to 100.")
    budgets = [round(a.budget * p / 100, 2) for p in split]
    pre_days = min(a.pre_weeks * 7, summary["days"])
    durations = sorted({int(w) * 7 for w in a.weeks.split(",")})
    block = 28 if a.lingering == "long" else 14
    if a.design == "crossover":   # §14: block length and test lengths follow how long the ads keep working
        offered = [block * 6, block * 8] if block == 28 else [block * 8, block * 12]
        # Replaying a test on past sales needs at least as much history as the test (§14.4): plan only what fits.
        durations = [d for d in offered if d <= summary["days"]] or offered[:1]
        for d in offered:
            if d not in durations:
                print(f"Note: a {d // 7}-week test needs at least {d // 7} weeks of sales history to plan; the file has "
                      f"{summary['days'] // 7}. Planning {', '.join(f'{x // 7} weeks' for x in durations)} only.", file=sys.stderr)
    excluded = {}
    for e in a.exclude or []:
        gid, _, reason = e.partition(":")
        excluded[gid.strip()] = reason.strip()
    defaults = {"cells": (0.03, 0.15), "holdout": (0.10, 0.20), "split": (0.15, 0.25), "crossover": (0.03, 0.15)}[a.design]
    if a.design == "crossover":
        return {"design": "crossover", "n_cells": 1, "kpi": a.kpi, "pre_days": pre_days, "durations": durations,
                "cooldown_days": 0, "block_days": block,
                "half_life": 7 if a.lingering == "long" else 3, "excluded": list(excluded), "seed": a.seed,
                "budgets": [a.budget], "alpha": 0.1, "_labels": labels, "_excluded": excluded, "_kind": a.design}
    return {
        "design": "national_holdout" if holdout else "geo_cells", "n_cells": n_cells, "kpi": a.kpi,
        "pre_days": pre_days, "durations": durations, "cooldown_days": a.cooldown,
        "share_min": a.share_min if a.share_min is not None else defaults[0],
        "share_max": a.share_max if a.share_max is not None else defaults[1],
        "excluded": list(excluded), "seed": a.seed, "permutations": "moving_block", "budgets": budgets, "alpha": 0.1,
        "fit_period": a.fit_period,
        "_labels": labels, "_excluded": excluded, "_kind": a.design,
    }


def cmd_plan(a) -> None:
    from fosit import api
    if a.design == "cells" and (a.cells or 2) > 6:
        sys.exit("At most 6 cells.")
    if a.design == "split" and not 2 <= (a.cells or 2) <= 4:
        sys.exit("A vendor split has 2-4 vendors.")
    if a.change != "launch" and a.design != "cells":
        sys.exit("A test that changes the spend (--change) uses --design cells: the control markets keep their usual ads.")
    loaded = load_sales(a.sales, a.unit)
    if not loaded["ok"]:
        print(issues_md(loaded["issues"]))
        sys.exit("The sales file has errors; run `check` and fix them first.")
    s = loaded["summary"]
    if a.kpi not in s["kpis"]:
        sys.exit(f"The sales file has no {a.kpi} column.")
    cfg = _design_cfg(a, s)
    call = {k: v for k, v in cfg.items() if not k.startswith("_")}
    # METHODOLOGY §4.6: ask for the twin of new plans, if this engine has it. An older engine names none; then the plan
    # is searched, sized and read on control markets as they are.
    if call.get("design") == "geo_cells" and getattr(api, "DONOR_SCALE", None):
        call["donor_scale"] = api.DONOR_SCALE
    print(f"Searching designs ({cfg['_kind']}, {cfg['n_cells']} cell(s), {len(s and loaded['geos'])} markets); this can take a few minutes...", file=sys.stderr)
    found = api.find_designs(call)
    # METHODOLOGY §10.2: is the test in a different season from the last 4 weeks of sales, which the money figures use?
    check = getattr(api, "season_check", None)
    twin = (found["donor_scale"],) if "donor_scale" in found else ()        # §4.6: the twin the plan will lock
    season = {str(days): check(a.test_start, days, call.get("kpi", "orders"), call.get("design", "geo_cells"), *twin)
              for days in cfg["durations"]} if check else {}
    out = Path(a.out)
    names = {g["geo_id"]: g["name"] for g in loaded["geos"]}
    work = {"fosit_ref": FOSIT_REF, "sales_file": str(Path(a.sales).resolve()), "unit": a.unit, "currency": a.currency,
            "test_start": a.test_start, "labels": cfg["_labels"], "budgets": cfg["budgets"], "excluded": cfg["_excluded"],
            "config": call, "kind": cfg["_kind"], "change": a.change, "kpis": s["kpis"], "names": names, "season": season,
            "fingerprint": {"kpi_history_sha256": loaded["_sha256"], "rows": loaded["_rows"], "geos": s["geos"],
                            "first_date": s["first_date"], "last_date": s["last_date"]},
            "result": found}
    write(out / "designs.json", json.dumps(work, indent=1))
    lines = [f"# Candidate designs ({cfg['_kind']}{'' if a.change == 'launch' else ', ' + CHANGE_NAMES[a.change]})", "",
             f"Searched {found['funnel'].get('generated')} random candidates → {found['funnel'].get('passed_share_and_balance')} fair → "
             f"{found['funnel'].get('passed_fit')} fit well"
             f"{' (fit judged on weekly totals: sales are small enough that day-to-day chance would swamp a daily score)' if found.get('fit_period') == 'week' else ''}. Budget {money(a.budget, a.currency)} ({', '.join(f'{l} {money(b, a.currency)}' for l, b in zip(cfg['_labels'], cfg['budgets']))}).", ""]
    if a.change != "launch":            # METHODOLOGY §21: the budget of such a test is the change, not the total
        lines += [f"This test changes the spend in the test markets ({CHANGE_NAMES[a.change]}). The control markets keep their usual "
                  "ads. The budget above is the planned change in spend: " +
                  {"heavy_up": "the extra spend on top of the usual spend.", "cut": "the spend that the test markets lose.",
                   "pause": "the usual spend of the test markets, which stops.", "other": "the spend on the new approach."}[a.change]
                  + " The cost figures below are for that change.", ""]
    if found["designs"] and (found.get("too_large") or {}).get("note"):
        lines += [found["too_large"]["note"], ""]
    for days, x in season.items():
        if found["designs"] and x.get("note"):
            lines += [f"Season, for a {int(days) // 7}-week test from {a.test_start}: {x['note']}", ""]
    if not found["designs"]:
        best = found["best_failing"][0]["fit"] if found["best_failing"] else None
        short = s["days"] < 84      # only ask for more history when there is little: 12+ weeks is plenty
        lines += ["**No design passed every check.** " + (f"The closest had a fit error of {pct(max(best))} (limit 10%). " if best else "") +
                  ("Try a wider holdout share" if cfg["_kind"] != "cells" else "Try bigger cells (--share-max)") +
                  (", more history" if short else "") + ", or fewer exclusions" +
                  ("" if cfg["_kind"] == "crossover" or cfg.get("fit_period") == "week" else ", or `--fit-period week` for small sales") + "."]
    for i, d in enumerate(found["designs"][:a.show]):
        lines.append(f"## Design {i + 1}{' (best)' if i == 0 else ''}")
        if cfg["_kind"] == "crossover":
            lines.append(f"- Half A: {len(d['cells'][0])} markets ({pct(d['shares'][0])} of sales); half B: {len(d['control'])} markets; "
                         f"the halves' ratio moves {pct(d['fit'][0])} from block to block")
            lines.append(f"- Balance gap {pct(d['balance_score'])} ({', '.join(f'{k} {pct(v)}' for k, v in d['balance'].items())})")
        else:
            held = cfg["_kind"] != "cells"
            lines.append(f"- {'Held out' if held else 'Control'}: {len(d['control'])} markets, {pct(d['control_share'])} of sales"
                         + (" (no ads)" if held else " (usual ads, no change)" if a.change != "launch" else ""))
            for c, cell in enumerate(d["cells"]):
                lines.append(f"- {cfg['_labels'][c]}: {len(cell)} markets, {pct(d['shares'][c])} of sales; fit error {pct(d['fit'][c])}")
            lines.append(f"- Balance gap {pct(d['balance_score'])} ({', '.join(f'{k} {pct(v)}' for k, v in d['balance'].items())})")
        if d["power"]:
            what = ("detectable drop (likely range) / spend saved per lost order" if a.change in ("cut", "pause") else
                    "detectable lift (likely range) / iCPA")
            rows = ["| Test length | " + " | ".join(f"{l}: {what}" for l in cfg["_labels"]) + " |",
                    "|---|" + "---|" * len(cfg["_labels"])]
            for days in cfg["durations"]:
                cells = []
                for c, pc in enumerate(d["power"]["cells"]):
                    cv = next(x for x in pc["curves"] if x["test_days"] == days)
                    icpa = cv.get("money", {}).get("detectable_icpa")
                    flag = " ⚠ fake lifts in past data" if cv.get("calibration_flag") else ""
                    lo, hi = cv.get("mde_range") or (None, None)        # METHODOLOGY §10.1 step 6
                    likely = "" if lo is None else f" ({pct(lo)} to {pct(hi)})" if hi is not None else f" ({pct(lo)} or more)"
                    unsized = "not sized (sales history too short)" if cv.get("history_short") else ">50%"     # §10.1
                    cells.append(f"{pct(cv['mde']) + likely if cv['mde'] else unsized} / {money(icpa, a.currency)}{flag}")
                rows.append(f"| {days // 7} weeks | " + " | ".join(cells) + " |")
            lines += ["", *rows]
        else:
            lines.append("- Sensitivity not simulated (only the top designs are).")
        lines.append("")
    lines += ["Detectable drop: the smallest drop in sales this design catches 80% of the time. A smaller drop can pass unseen, so "
              "set the largest drop that the business accepts (--max-drop) at this size or larger." if a.change in ("cut", "pause") else
              "Detectable lift: the smallest lift this design catches 80% of the time. Detectable iCPA: if a vendor's true "
              "cost per extra order is worse than this, the test probably won't see it.", "",
              f"Next: `lock {out} --choose N --weeks W ...` after every vendor confirms it can target its markets."
              + ("" if a.change == "launch" else " Give the usual spend (--usual-spend or --usual-spend-national)"
                 + (" and the largest drop in sales that the business accepts (--max-drop)." if a.change in ("cut", "pause") else "."))]
    write(out / "designs.md", "\n".join(lines) + "\n")
    from fosit import explain
    write(out / "designs.html", explain.render(explain.designs_payload(
        found, cfg["_labels"], cfg["budgets"], a.currency, a.kpi, title="Test options", kind=a.design, level=a.level)))
    print("\n".join(lines))
    print(f"\nInteractive comparison: {out / 'designs.html'}")


CHANGE_NAMES = {"launch": "the ads run in the test markets only", "heavy_up": "more spend in the test markets",
                "cut": "less spend in the test markets", "pause": "no ads in the test markets",
                "other": "a new targeting, creative or frequency in the test markets"}


def usual_spend_by_set(work: dict, d: dict, a) -> list | None:
    """METHODOLOGY §21.2: what each market set would get with no test, during the test. One amount for each market set,
    in the order of designs.md; or the national amount, shared out by each set's share of sales."""
    n = len(d["cells"])
    if getattr(a, "usual_spend", None):
        vals = [float(x) for x in a.usual_spend.split(",")]
        if len(vals) != n:
            sys.exit(f"--usual-spend needs {n} amounts, one for each market set in designs.md.")
        return vals
    if getattr(a, "usual_spend_national", None):
        return [round(a.usual_spend_national * share, 2) for share in d["shares"]]
    return None


def build_commitment(work: dict, d: dict, a) -> tuple[dict, dict]:
    """The plan's hashed commitment, built exactly like the web app's lib/plan.ts::buildCommitment."""
    import fosit
    with open(Path(fosit.__file__).parent / "geo_data" / "SOURCES.json") as f:
        mapping_sha = json.load(f)["outputs"]["zcta_to_geo.csv"]["sha256"]
    unit = work["unit"]
    if unit == "custom":
        mapping_name = "Custom market IDs as provided (no ZIP mapping file)"
        mapping_sha = sha256_bytes("\n".join(sorted(work["names"])).encode())
    else:
        mapping_name = MAPPING_NAMES[unit]
    n = len(d["cells"])
    days = a.weeks * 7
    if days not in work["config"]["durations"]:
        sys.exit(f"{a.weeks} weeks wasn't simulated; choose one of {[x // 7 for x in work['config']['durations']]}.")
    order = list(range(n))
    coin = None
    if a.coin_flip and n > 1:
        import secrets
        order = list(range(n))
        for i in range(n - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            order[i], order[j] = order[j], order[i]
        coin = order
    cells = []
    for k in range(n):
        s = order.index(k)
        cells.append({"id": f"cell_{k + 1}", "label": work["labels"][k], "geo_ids": sorted(d["cells"][s]), "budget": rnd(work["budgets"][k], 2)})
    kpis = [work["config"]["kpi"]] + [k for k in work["kpis"] if k != work["config"]["kpi"]]
    pre_fit = d.get("pre_fit") or [0] * n
    fit_by = {c["id"]: {kpi: rnd(max(min(1.5 * max(d["fit"][order.index(k)], pre_fit[order.index(k)]), 0.15), 0.0001), 4) for kpi in kpis}
              for k, c in enumerate(cells)}
    test_start = date.fromisoformat(work["test_start"])
    pre_end = test_start - timedelta(days=1)
    test_end = test_start + timedelta(days=days - 1)
    curves = [next(cv for cv in pc["curves"] if cv["test_days"] == days) for pc in d["power"]["cells"]] if d["power"] else [None] * n
    mde = [cv["mde"] if cv else None for cv in curves]
    holdout = work["config"]["design"] == "national_holdout"
    cross = work["config"]["design"] == "crossover"
    c = {
        "tool": {"name": "FOSIT", "version": fosit.__version__, "core_sha256": core_sha256()},
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "test_name": a.name.strip(),
        "currency": work["currency"],
        "geo": {"unit": unit, "mapping_name": mapping_name, "mapping_sha256": mapping_sha},
        "kpi": {"primary": kpis[0], "secondary": kpis[1:], "aggregation": "daily"},
        "dates": {"pre_start": (pre_end - timedelta(days=work["config"]["pre_days"] - 1)).isoformat(), "pre_end": pre_end.isoformat(),
                  "test_start": test_start.isoformat(), "test_end": test_end.isoformat(),
                  "cooldown_end": (test_end + timedelta(days=0 if cross else work["config"]["cooldown_days"])).isoformat()},
        "design": ({"type": "crossover", "block_days": work["config"]["block_days"],
                    "washout_days": {7: 2, 14: 3, 28: 5}[work["config"]["block_days"]],
                    "schedule": random_schedule(days // work["config"]["block_days"]),
                    "planning_half_life": int(work["config"]["half_life"])} if cross else
                   {"type": "national_holdout", "ads_before_test": a.ads_before} if holdout else {"type": "geo_cells"}),
        "cells": cells,
        "control": {"geo_ids": sorted(d["control"])},
        "excluded": {"geo_ids": sorted(work["excluded"]), "reasons": dict(work["excluded"])},
        "method": ({"estimator": "crossover_twfe", "fixed_effects": True, "lambda_selection": "none", "inference": "randomization",
                    "permutations": {"kind": "balanced_schedules"}, "test_statistic": "abs_tau", "alpha": 0.1,
                    "report_levels": [0.9, 0.95], "head_to_head": "none", "donor_min_nonzero_share": 0.5,
                    "seed": work["config"]["seed"]} if cross else
                   {"estimator": "ridge_ascm", "fixed_effects": True, "lambda_selection": "cv_1se", "inference": "conformal",
                    "permutations": {"kind": "moving_block"}, "placebo_calibration": {"n": 40}, "test_statistic": "abs_sum",
                    "alpha": 0.1, "report_levels": [0.9, 0.95], "head_to_head": "joint_conformal_projection",
                    "donor_min_nonzero_share": 0.5, "seed": work["config"]["seed"],
                    # METHODOLOGY §4.6: lock the twin that the search scored and sized, so the read builds the same one
                    **({"donor_scale": "cell_level"} if work["result"].get("donor_scale") == "cell_level" and not holdout else {})}),
        "thresholds": {"pre_fit_nrmse_max": fit_by, "leakage_warn_share": 0.05, "spend_share_tolerance_pp": 5,
                       "min_budget_delivery": 0.9, "power_target": 0.8,
                       **({"pre_fit_period": "week"} if work["result"].get("fit_period") == "week" else {})},
        "decision": {"primary_metric": "cell_lift" if n == 1 else ("delta_icpa" if kpis[0] == "orders" else "delta_iroas"),
                     "meaningful_effect_basis": a.basis},
        "assignment": {"method": "stratified_random_search", "candidates_searched": work["result"]["funnel"]["generated"],
                       "design_rank": a.choose, "label_assignment": "coin_flip" if coin else "user"},
        "vendor_targeting_confirmed": [{"cell_id": c_["id"], "confirmed": True} for c_ in cells],
        "data_fingerprint": work["fingerprint"],
    }
    change = work.get("change", "launch")
    if change != "launch":              # METHODOLOGY §21: what changes in the test markets; absent = the ads run there only
        iv = {"type": change}
        usual = usual_spend_by_set(work, d, a)
        if usual:                       # a market set keeps its usual spend when the coin flip moves it to another cell
            iv["usual_spend"] = {f"cell_{k + 1}": rnd(usual[order.index(k)], 2) for k in range(n) if usual[order.index(k)] > 0}
        if getattr(a, "max_drop", None):
            iv["max_drop"] = rnd(a.max_drop, 4)
        c["design"]["intervention"] = iv
    if a.basis == "target_icpa":
        c["decision"]["target_icpa"] = rnd(a.target, 2)
    if a.basis == "breakeven_iroas":
        c["decision"]["breakeven_iroas"] = rnd(a.target, 4)
    planned = {cells[k]["id"]: rnd(mde[order.index(k)], 4) for k in range(n) if mde[order.index(k)]}
    if planned:
        c["decision"]["planned_mde_lift"] = planned
    if coin:
        c["assignment"]["coin_flip_result"] = {f"market_set_{s + 1}": f"cell_{k + 1}" for s, k in enumerate(coin)}
    if a.advertiser:
        c["advertiser_label"] = a.advertiser.strip()
    if not work["excluded"]:
        del c["excluded"]["reasons"]
    appendix = {"note": "Design diagnostics. Not part of the fingerprint; safe to delete before sharing.",
                "design": {"fit": d["fit"], "pre_fit": d.get("pre_fit"), "shares": d["shares"], "balance": d["balance"],
                           "balance_score": d["balance_score"], "share_in_test": d["share_in_test"],
                           **({"too_large": work["result"]["too_large"]} if (work["result"].get("too_large") or {}).get("markets") else {}),
                           **({"holdout_share": d["control_share"]} if holdout else {})},
                "mde": [{"label": cells[k]["label"], "test_days": days, "mde": mde[order.index(k)],
                         "mde_range": (curves[order.index(k)] or {}).get("mde_range"),
                         "history_short": bool((curves[order.index(k)] or {}).get("history_short")),
                         "detectable_icpa": (curves[order.index(k)] or {}).get("money", {}).get("detectable_icpa"),
                         "baseline_test_total": (curves[order.index(k)] or {}).get("baseline_test_total"),
                         "points": (curves[order.index(k)] or {}).get("points") or []} for k in range(n)],
                "search_settings": work["result"].get("settings"), "made_with": f"FOSIT skill CLI, engine {FOSIT_REF}"}
    season = (work.get("season") or {}).get(str(days)) or {}
    if season.get("note"):
        appendix["season"] = {k: season.get(k) for k in ("index", "holiday", "notable", "last_year")}
    return c, appendix


def random_schedule(n_blocks: int) -> str:
    """A fair random crossover schedule (§14): each half has the ads in exactly half the blocks."""
    import secrets
    order = list(range(n_blocks))
    for i in range(n_blocks - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        order[i], order[j] = order[j], order[i]
    on_a = set(order[: n_blocks // 2])
    return "".join("A" if b in on_a else "B" for b in range(n_blocks))


def cmd_lock(a) -> None:
    work = json.loads((Path(a.workdir) / "designs.json").read_text())
    designs = work["result"]["designs"]
    if not designs:
        sys.exit("No designs to lock: the search found none that passed every check.")
    if not 1 <= a.choose <= len(designs):
        sys.exit(f"--choose must be between 1 and {len(designs)}.")
    if not a.confirm_targeting:
        sys.exit("Every vendor must confirm it can target exactly its markets (and keep held-out markets dark) before a plan "
                 "is locked. Ask, then pass --confirm-targeting.")
    if work["config"]["design"] == "crossover":
        a.coin_flip = False   # one campaign; the schedule is the randomization
    if work["config"]["design"] == "national_holdout" and a.ads_before not in ("off", "always_on"):
        sys.exit("A holdout plan needs --ads-before off|always_on: was the campaign off everywhere, or on everywhere, during the "
                 "history? If it ran in only some markets, FOSIT can't measure it cleanly.")
    if a.basis in ("target_icpa", "breakeven_iroas") and not a.target:
        sys.exit(f"--basis {a.basis} needs --target.")
    change = work.get("change", "launch")
    if change == "launch" and (a.usual_spend or a.usual_spend_national or a.max_drop):
        sys.exit("--usual-spend and --max-drop are for a test that changes the spend: plan it with --change.")
    if a.max_drop is not None and (change not in ("cut", "pause") or not 0 < a.max_drop < 1):
        sys.exit("--max-drop is for --change cut or pause: the largest drop in sales that the business accepts, as a share (0.03 = 3%).")
    d = designs[a.choose - 1]
    commitment, appendix = build_commitment(work, d, a)
    h = plan_hash(commitment)
    plan = {"fosit_plan_version": "1.0", "commitment": commitment,
            "hash": {"algorithm": "SHA-256", "canonicalization": "RFC8785", "value": h}, "appendix": appendix}
    out = Path(a.out or a.workdir)
    slug = "".join(ch if ch.isalnum() else "-" for ch in a.name.lower()).strip("-")[:40] or "plan"
    plan_path = out / f"{slug}-{h[:8]}.fosit-plan.json"
    write(plan_path, json.dumps(plan, indent=2))
    names = work["names"]
    dd = commitment["dates"]
    holdout = commitment["design"]["type"] == "national_holdout"
    cross = commitment["design"]["type"] == "crossover"
    iv = commitment["design"].get("intervention") or {}
    lines = [f"# Locked plan: {a.name}", "", f"**Fingerprint (SHA-256):** `{h}`  ", f"**Short code:** `{h[:8].upper()}`", "",
             f"- {'The change runs' if iv else 'Ads'} {dd['test_start']} to {dd['test_end']} ({a.weeks} weeks); cooldown to {dd['cooldown_end']}",
             f"- History used: {dd['pre_start']} to {dd['pre_end']}", ""]
    if iv:
        lines[-1:-1] = [f"- What changes: {CHANGE_NAMES[iv['type']]}. The control markets keep their usual ads.",
                        *([f"- Largest drop in sales that the business accepts: {pct(iv['max_drop'])}"] if iv.get("max_drop") else []),
                        *([f"- Usual spend with no test: " + ", ".join(
                            f"{cl['label']} {money(iv['usual_spend'].get(cl['id']), commitment['currency'])}" for cl in commitment["cells"])]
                          if iv.get("usual_spend") else [])]
        if iv["type"] in ("cut", "pause") and not iv.get("max_drop"):
            print("Note: the plan has no --max-drop. Without a limit, the test cannot say that the lower spend is safe. "
                  "It can only say that it found no drop of the size it was built to see.", file=sys.stderr)
        if not iv.get("usual_spend"):
            print("Note: the plan has no usual spend. FOSIT cannot work out the change in spend, so the report will show no cost figures.",
                  file=sys.stderr)
    season = (work.get("season") or {}).get(str(a.weeks * 7)) or {}
    if season.get("note"):
        lines += [f"**Season.** {season['note']}", ""]
    if cross:
        x = commitment["design"]
        rows = [f"| {b + 1} | {date.fromisoformat(dd['test_start']) + timedelta(days=b * x['block_days'])} to "
                f"{date.fromisoformat(dd['test_start']) + timedelta(days=(b + 1) * x['block_days'] - 1)} | half {on} ONLY |"
                for b, on in enumerate(x["schedule"])]
        lines += ["## Schedule (drawn at random when the plan was locked)", "", "| Block | Dates | Ads run in |", "|---|---|---|", *rows, "",
                  f"## Half A: {len(commitment['cells'][0]['geo_ids'])} markets (budget for the whole test "
                  f"{money(commitment['cells'][0]['budget'], commitment['currency'])})",
                  ", ".join(names.get(g, g) for g in commitment["cells"][0]["geo_ids"]), "",
                  f"## Half B: {len(commitment['control']['geo_ids'])} markets",
                  ", ".join(names.get(g, g) for g in commitment["control"]["geo_ids"])]
    if holdout:
        lines.append(f"## Held out (NO ads from {dd['test_start']} to {dd['cooldown_end']}): {len(commitment['control']['geo_ids'])} markets")
        lines.append(", ".join(names.get(g, g) for g in commitment["control"]["geo_ids"]))
    for cell in ([] if cross else commitment["cells"]):
        lines += ["", f"## {cell['label']}: {len(cell['geo_ids'])} markets, {'planned change in spend' if iv else 'budget'} {money(cell['budget'], commitment['currency'])}",
                  ", ".join(names.get(g, g) for g in cell["geo_ids"])]
    if not holdout and not cross:
        lines += ["", f"## Control ({'usual ads, no change' if iv else 'no test ads from anyone'}): {len(commitment['control']['geo_ids'])} markets",
                  ", ".join(names.get(g, g) for g in commitment["control"]["geo_ids"])]
    write(out / "plan-summary.md", "\n".join(lines) + "\n")
    who = "the held-out markets get no CTV from anyone" if holdout else "control markets get no test ads"
    if iv:
        who = "the control markets keep their usual ads, with no change"
    if cross:
        email = (f"Subject: Locked test plan: {a.name} (fingerprint {h[:8].upper()})\n\nHi all,\n\nAttached is the locked plan for "
                 f"\"{a.name}\". The country is split into two halves (lists in the summary) that take turns having the ads on the "
                 f"schedule in the summary, from {dd['test_start']} to {dd['test_end']}.\n\nPlan fingerprint (SHA-256):\n{h}\n\n"
                 f"Please confirm you can switch the ads between the halves on exactly those dates.\n"
                 + (f"\nAfter the last block ends ({dd['test_end']}), read the results here: {a.read_url}\n" if a.read_url else ""))
    else:
        email = (f"Subject: Locked test plan: {a.name} (fingerprint {h[:8].upper()})\n\nHi all,\n\nAttached is the locked plan for "
                 f"\"{a.name}\" (plan file and summary). "
                 + (f"The change ({CHANGE_NAMES[iv['type']]}) runs {dd['test_start']} to {dd['test_end']}, only in the markets listed"
                    if iv else f"Ads run {dd['test_start']} to {dd['test_end']}, each vendor only in the markets listed for it") +
                 f"; {who} until {dd['cooldown_end']}.\n\nPlan fingerprint (SHA-256):\n{h}\n\nPlease confirm you can target "
                 f"exactly your markets. When we read the results, this fingerprint is checked to show the plan wasn't changed.\n"
                 + (f"\nAfter the cooldown ends ({dd['cooldown_end']}), read the results here: {a.read_url}\n" if a.read_url else ""))
    email += "\nOpen plan.html (attached) for the plan on one page: how the test works, the dates and a checklist for each team.\n"
    write(out / "email.txt", email)
    from fosit import api
    write(out / "plan.html", api.plan_html(plan, names, a.read_url, a.level))
    print("\n".join(lines[:7]))
    if commitment["assignment"]["label_assignment"] == "coin_flip":
        flips = ", ".join(f"{commitment['cells'][int(k.split('_')[1]) - 1]['label']} got market set {s.split('_')[2]}"
                          for s, k in commitment["assignment"]["coin_flip_result"].items())
        print(f"\nCoin flip: {flips}. The market lists in plan-summary.md are the final ones; the cell names in designs.md "
              "are from before the flip.")
    print(f"\nWrote {plan_path}, {out / 'plan-summary.md'}, {out / 'plan.html'} and {out / 'email.txt'}.")
    print("Send the plan file, plan.html and the fingerprint to the advertiser and every vendor BEFORE launch: that email is the proof the plan came first.")


def cmd_verify(a) -> None:
    plan = json.loads(Path(a.plan).read_text())
    h = plan_hash(plan["commitment"])
    print(f"Recomputed fingerprint: {h}")
    print("Self-consistent:", "yes" if h == plan["hash"]["value"] else "NO: the plan file was edited after it was locked")
    if a.fingerprint:
        given = a.fingerprint.replace(" ", "").lower()
        ok = h == given if len(given) == 64 else h.startswith(given)
        print("Matches the fingerprint you gave:", "yes" if ok else "NO: this is not the plan that was sent before launch")
        if len(given) < 64 and ok:
            print("(Matched a short code only; paste the full 64-character fingerprint for a check that can't be faked.)")


VERDICT = {"positive": "✓ Positive lift", "no_detectable_lift": "– No detectable lift", "inconclusive": "? Inconclusive",
           "negative": "! Negative lift: investigate"}


def rng(iv, f):
    if not iv:
        return "–"
    lo, hi = iv
    if lo is None and hi is None:
        return "not defined"
    if hi is None:
        return f"at least {f(lo)}, no upper limit"
    if lo is None:
        return f"up to {f(hi)}"
    return f"{f(lo)} to {f(hi)}"


def cmd_read(a) -> None:
    from fosit import api
    plan = json.loads(Path(a.plan).read_text())
    c = plan["commitment"]
    if (c.get("design") or {}).get("unit") == "household":
        sys.exit("This is a household-test plan. Read it with `household-read --plan ...`.")
    h = plan_hash(c)
    loaded = api.load_history(Path(a.sales).read_text(encoding="utf-8-sig"), c["geo"]["unit"])
    problems = [i for i in loaded["issues"] if i["severity"] == "error"]
    if problems:
        print(issues_md(loaded["issues"]))
        sys.exit("The sales file has errors.")
    spend_info = None
    if a.spend:
        spend_info = api.load_spend(Path(a.spend).read_text(encoding="utf-8-sig"), c)
        if not spend_info["ok"]:
            print(issues_md(spend_info["issues"]))
            sys.exit("The spend & delivery file has errors.")
    today = a.today or date.today().isoformat()
    # §19.1: a plan that was edited, or that does not match the fingerprint from the email, gives a direction at most
    given = (a.fingerprint or "").replace(" ", "").lower()
    plan_ok = False if h != plan["hash"]["value"] else None if not given else (h == given if len(given) == 64 else h.startswith(given))
    r = api.run_read(c, h, today, plan.get("appendix"), plan_ok=plan_ok)
    if not r["ok"]:
        sys.exit("Can't read this plan with this data: " + " ".join(r["errors"]))
    out = Path(a.out)
    write(out / "results.json", json.dumps(r, indent=1))
    write(out / "results.csv", r["csv"])

    cur = c["currency"]
    lv = str(r["decision_level"])
    unit_of = lambda kpi: (lambda x: money(x, cur)) if kpi == "revenue" else num
    # honesty checks: plan match and other changes need the person, so they come from flags
    checks = []
    if h != plan["hash"]["value"]:
        checks.append(("FAIL", "Plan match", "The plan file was edited after it was locked. This is NOT THE PRE-REGISTERED ANALYSIS."))
    elif not a.fingerprint:
        checks.append(("WARN", "Plan match", "No fingerprint given. Pass the one from the pre-launch email (--fingerprint) to prove the plan wasn't changed."))
    else:
        g = a.fingerprint.replace(" ", "").lower()
        ok = h == g if len(g) == 64 else h.startswith(g)
        checks.append(("PASS" if ok and len(g) == 64 else "WARN" if ok else "FAIL", "Plan match",
                       "Exactly the plan fingerprinted before launch." if ok and len(g) == 64 else
                       "Matches the short code only." if ok else "Does NOT match the pre-launch fingerprint: NOT THE PRE-REGISTERED ANALYSIS."))
    for ch in r["checks"]:
        checks.append(({"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[ch["status"]], ch["title"], ch["detail"]))
    if a.other_changes is None:
        checks.append(("WARN", "Other changes", "Not confirmed. Ask whether any promotion, price change, stock-out or other channel differed between the test markets and the rest."))
    elif a.other_changes.strip().lower() in ("none", "no"):
        checks.append(("PASS", "Other changes", "Confirmed: nothing else changed differently across markets."))
    else:
        checks.append(("WARN", "Other changes", f"Reported: {a.other_changes}"))

    lines = report_lines(a, plan, r, h, checks, cur, lv)
    write(out / "report.md", "\n".join(lines) + "\n")
    r["all_checks"] = [{"status": s_.lower(), "title": t, "detail": d_} for s_, t, d_ in checks]
    plan_ok = not any(s_ == "FAIL" and t == "Plan match" for s_, t, _ in checks)
    write(out / "results.json", json.dumps(r, indent=1))
    write(out / "report.html", api.results_html(plan, r, geo_names(c["geo"]["unit"]), r["all_checks"], a.level, plan_ok))
    print("\n".join(lines[: lines.index("## Per cell")]))
    print(f"\nWrote {out / 'report.md'}, {out / 'report.html'} (interactive), {out / 'results.csv'} and {out / 'results.json'}.")


def report_lines(a, plan: dict, r: dict, h: str, checks: list, cur: str, lv: str, lookback: bool = False) -> list:
    """report.md for a test with markets: a locked plan, or a look back (METHODOLOGY §22)."""
    c = plan["commitment"]
    unit_of = lambda kpi: (lambda x: money(x, cur)) if kpi == "revenue" else num
    lower = r.get("change") in ("cut", "pause")
    lines = [f"# Results: {c['test_name']}", ""]
    if r["interim"]:
        lines += [f"**Early read.** The test ends on {r['window']['planned_end']}. The numbers can change, so there is no verdict yet.", ""]
    plan_ok = not any(s_ == "FAIL" and t == "Plan match" for s_, t, _ in checks)
    if not plan_ok:
        lines += ["**NOT THE PRE-REGISTERED ANALYSIS.** The plan does not match the fingerprint from before the test.", ""]
    lines += ["## The answer", ""]
    for ans in r["summary"]["cells"]:
        ev = ans.get("evidence") or {}
        pill = (ans.get("pill") or {}).get("label") or VERDICT[ans["verdict"]]       # §19, §21: the engine's own words win
        lines += [f"**{pill}. {ans['headline']}** {ans['detail']}", f"- What to do: {ans['action']}",
                  *([f"- Evidence: **{ev['label']}**" + ("" if ev["sentence"] in ans["detail"] else f". {ev['sentence']}")] if ev else []),
                  *([f"- {ans['note']}"] if ans.get("note") else []), ""]
    if r["summary"].get("head_to_head"):
        hh = r["summary"]["head_to_head"]
        lines += [f"**{hh['headline']}** {hh['detail']}" + (f" _{hh['caveat']}_" if hh.get("caveat") else ""), ""]
    for note in r["summary"].get("notes", []):
        if not note.startswith("This is an early read") and not (lookback and note == r.get("lookback_note")):   # already at the top
            lines += [f"_{note}_", ""]
    t = r["summary"].get("carryover")
    if t:           # METHODOLOGY §14.5: how low a crossover's number reads for four fade times; nothing is corrected
        lines += [f"**{t['title']}.** {t['intro']}", "", f"| {t['head'][0]} | {t['head'][1]} |", "|---|---|",
                  *[f"| {x['fade']} | {x['low']} |" for x in t["rows"]], "", t["outro"], ""]
    for hh in r["head_to_head"]:
        if hh["kpi"] != r["primary_kpi"]:
            continue
        name = r["primary_metric"] if r["primary_metric"] in hh["metrics"] and hh["metrics"][r["primary_metric"]]["intervals"].get(lv) else "delta_incremental_per_1000"
        m = hh["metrics"].get(name)
        if m:
            label = {"delta_icpa": "Difference in iCPA", "delta_iroas": "Difference in iROAS",
                     "delta_incremental_per_1000": f"Difference in incremental {hh['kpi']} per 1,000 spent"}.get(name, name)
            est = "–" if m["estimate"] is None else "{:,.2f}".format(m["estimate"])
            lines.append(f"**Head-to-head in numbers:** {label} ({hh['a_label']} minus {hh['b_label']}): "
                         f"{est} ({pct(r['decision_level'], 0)} range: "
                         f"{rng(m['intervals'].get(lv), lambda x: f'{x:,.2f}')}). "
                         + ("Too early to compare: this is an early read." if r["interim"] else
                            "Not defined: the test could not find an end of the range." if m["intervals"].get(lv) is None else
                            f"{'Distinguishable from zero' if m['distinguishable'] else 'Not distinguishable on this evidence'}."))
    lines += ["", "## Honesty checks", "", "| | Check | Detail |", "|---|---|---|"]
    lines += [f"| {s} | {t} | {d} |" for s, t, d in checks]
    lines += ["", "## Per cell", ""]
    for cell in r["cells"]:
        sc = cell.get("spend_change")
        lines.append(f"### {cell['label']} ({cell['n_geos']} markets, " + (
            f"spend {money(cell['spend'], cur)} of {money(cell['budget'], cur)})" if not sc else
            f"change in spend {money(sc.get('delta'), cur)}, planned {money(cell['budget'], cur)}; usual spend {money(sc.get('usual'), cur)})"))
        lines += ["| Measure | Estimate | 90% range | 95% range |", "|---|---|---|---|"]
        for kpi, m in cell["kpis"].items():
            f = unit_of(kpi)
            lines.append(f"| Incremental {kpi} | {f(m['incremental'])} | {rng(m['intervals']['0.9']['incremental'], f)} | {rng(m['intervals']['0.95']['incremental'], f)} |")
            lines.append(f"| Lift in {kpi} | {pct(m['lift'])} | {rng(m['intervals']['0.9']['lift'], pct)} | {rng(m['intervals']['0.95']['lift'], pct)} |")
            if kpi == "orders" and m.get("spend"):
                mf = lambda x: money(x, cur)
                lines.append(f"| iCPA | {money(m.get('icpa'), cur)} | {rng(m['intervals']['0.9'].get('icpa'), mf)} | {rng(m['intervals']['0.95'].get('icpa'), mf)} |")
            if kpi == "revenue" and m.get("spend"):
                rf = lambda x: f"{x:.2f}"
                lines.append(f"| iROAS | {m['iroas']:.2f} | {rng(m['intervals']['0.9'].get('iroas'), rf)} | {rng(m['intervals']['0.95'].get('iroas'), rf)} |")
            cut = m.get("cut")
            if lower and cut:           # METHODOLOGY §21.3: a test that lowered the spend, read as a drop
                lines.append(f"| Drop in {kpi} | {f(cut['lost'])} | {rng(cut['intervals']['0.9']['lost'], f)} | {rng(cut['intervals']['0.95']['lost'], f)} |")
                if cut.get("saved_per_lost"):
                    mf = lambda x: money(x, cur)
                    lines.append(f"| Spend saved per lost order | {money(cut['saved_per_lost'], cur)} | {rng(cut['intervals']['0.9'].get('saved_per_lost'), mf)} | "
                                 f"{rng(cut['intervals']['0.95'].get('saved_per_lost'), mf)} |")
            sd = m.get("simple_check")
            if sd:                      # §21.4: before-and-after against the control markets, as a check on the twin
                lines.append(f"| Simple check ({kpi}): before and after, against control | {f(sd['incremental'])} ({pct(sd['lift'])}) | "
                             f"{'inside the range' if sd.get('inside_range') else 'OUTSIDE the range: ask an analyst to look'} | no range of its own |")
            pl = m.get("placebo") or {}
            lines.append(f"| p-value ({kpi}) | {m['p_value']:.3f} | pre-period fit error {pct(m['pre_fit_nrmse'])} | "
                         f"placebo check: {pl.get('n', 0)} fake cells{', range widened' if (pl.get('widened') or {}).get('0.9') else ''} |")
        lines.append("")
    if r.get("design") == "crossover":
        from fosit import explain
        how = ("Two halves took turns with the ads on the locked random schedule; log sales by half and block after each "
               "washout; a randomization test against every balanced schedule, exact for \"no effect at all\". "
               + explain.fade_note(c) + " ")
    else:
        how = ("Ridge-augmented synthetic control with conformal inference"
               + (" and placebo calibration" if c["method"].get("placebo_calibration") else "") + ". ")
        if r.get("design", "geo_cells") == "geo_cells":         # METHODOLOGY §4.6: which twin the plan locked
            how += ("Control markets: " + ("each scaled to the cell's average sales before the test"
                                           if c["method"].get("donor_scale") == "cell_level" else "used at their own sales level") + ". ")
    fixed = ("No plan was locked before this campaign: FOSIT used its default settings (METHODOLOGY §22). " if lookback else
             f"Every setting was fixed in the plan (fingerprint `{h}`), engine fingerprint `{c['tool']['core_sha256'][:16]}…`. ")
    lines += ["## How this was computed", "",
              how + fixed + f"A result is \"firm\" on the plan's {pct(r['decision_level'], 0)} range, and \"a direction\" on the "
              f"{pct(r.get('directional_level', 0.8), 0)} range (§19). "
              f"Method: {FOSIT_REPO}/blob/main/docs/METHODOLOGY.md. Window {r['window']['start']} to {r['window']['end']} ({r['window']['days']} days)."]
    return lines

# ---------------------------------------------------------------------------- the interview (METHODOLOGY §18)

def _answers(a) -> dict:
    answers = {}
    if a.answers:
        text = a.answers if a.answers.lstrip().startswith("{") else Path(a.answers).read_text(encoding="utf-8")
        answers.update(json.loads(text))
    for kv in a.answer or []:
        k, sep, v = kv.partition("=")
        if not sep:
            sys.exit(f"--answer takes question=answer, for example decision=prove. Got: {kv}")
        answers[k.strip()] = v.strip()
    return answers


def _test_md(t: dict, cli: bool = True) -> list:
    """One test of the recommendation, in a few lines."""
    expect = {"firm": "a firm result is possible", "directional": "a direction at most"}.get(t["expect"], t["expect"])
    out = [f"**{t['name']}.** {t['how']}", f"- What to expect: {expect}. {t['expect_why']}".rstrip()]
    out += [f"- Why it fits: {' '.join(t['why'])}"] if t["why"] else []
    out += [f"- What you give up: {' '.join(t['gives_up'])}"] if t["gives_up"] else []
    out += [f"- Do first: {' '.join(t['first'])}"] if t["first"] else []
    out += [f"- In the way: {' '.join(t['blocked'])}"] if t["blocked"] else []
    out += [f"- Start with: `fosit_cli.py {t['run']} ...`"] if cli and not t["blocked"] else []
    return out


def cmd_explore(a) -> None:
    """The interview before any plan: the questions, or with answers the test that fits."""
    from fosit import api, explore
    questions = api.explore_questions()
    answers = _answers(a)
    if not answers:
        if a.json:
            print(json.dumps({"first_round": list(explore.FIRST_ROUND), "questions": questions}, indent=1))
            return
        print("# Find the test that fits\n")
        print(f"Ask the first {len(explore.FIRST_ROUND)} questions, then run `explore` with the answers. Ask the others to make "
              "the answer sharper. An answer is the code in `code` style; a question with several answers takes codes joined with +.\n")
        for n, q in enumerate(questions, 1):
            first = " (first round)" if q["id"] in explore.FIRST_ROUND else ""
            print(f"{n}. **{q['ask']}** `{q['id']}`{first}{' (several answers allowed)' if q['multi'] else ''}")
            for o in q["options"]:
                print(f"   - `{o['id']}` {o['label']}")
        print("\nExample: `explore --answer decision=prove --answer size=m --answer footprint=national --answer ads_now=off`")
        return
    try:
        r = api.explore_recommend(answers)
    except ValueError as e:
        sys.exit(str(e))
    if a.out:
        write(Path(a.out) / "explore.json", json.dumps(r, indent=1))
    if a.json:
        print(json.dumps(r, indent=1))
        return
    by_id = {q["id"]: q for q in questions}
    lines = ["# The test that fits", ""]
    best = r["recommended"]
    if best:
        lines += _test_md(best) + [""]
        if r["gap"]:
            lines += [f"**The gap.** {r['gap']}"] + ([f"The nearest test that can give a firm result: {r['nearest']['name']}. "
                                                       f"In the way: {' '.join(r['nearest']['blocked'] or r['nearest']['first'])}"]
                                                      if r.get("nearest") else []) + [""]
    elif r["nothing_fits"]:
        lines += [f"**No test fits yet.** {r['nothing_fits']}", ""]
        if r.get("nearest"):
            lines += ["The nearest test:", ""] + _test_md(r["nearest"], cli=False) + [""]
    else:
        lines += [f"Not enough answers yet. Ask: {', '.join(by_id[q]['ask'] for q in explore.FIRST_ROUND if q in r['missing'])}", ""]
    if r["brief"]["advice"]:
        lines += ["## For the people who decide", ""] + [f"- {x}" for x in r["brief"]["advice"]] + [""]
    if r["alternatives"]:
        lines += ["## Other tests that can work", ""]
        for t in r["alternatives"]:
            lines += _test_md(t) + [""]
    if r["ruled_out"]:
        lines += ["## Tests that cannot work, and why", ""] + [f"- **{t['name']}**: {' '.join(t['blocked'])}" for t in r["ruled_out"]] + [""]
    if r["missing"] and r["ready"]:
        lines += ["## Still open", "", "These answers can change the recommendation:", ""]
        lines += [f"- {by_id[q]['ask']} `{q}`" for q in r["missing"]] + [""]
    if a.out:
        write(Path(a.out) / "explore.md", "\n".join(lines) + "\n")
    print("\n".join(lines))


# ---------------------------------------------------------------------------- household tests (METHODOLOGY §20)

def _size_cfg(a) -> dict:
    if a.baseline_rate is None and a.weekly_rate is None:
        sys.exit("Give --baseline-rate (the share of households that buy during the test with no ads), or --weekly-rate "
                 "(the share that buys in one week).")
    weeks = getattr(a, "weeks", 4) + getattr(a, "cooldown", 0) / 7
    return {"households": a.households, "baseline_rate": a.baseline_rate, "weekly_rate": a.weekly_rate, "weeks": weeks,
            "reach": a.reach, "reached_rate": getattr(a, "reached_rate", None), "control_share": a.control_share}


def _sizing_md(z: dict) -> list:
    reach = z["chosen"].get("reach")
    head = "| Control share | Buyers expected in control | Holdout: lift for a firm result | Holdout: lift for a direction |"
    sep = "|---|---|---|---|"
    if reach:
        head += " Ghost bidding: lift for a firm result | Ghost bidding: lift for a direction |"
        sep += "---|---|"
    rows = []
    for t in z["table"]:
        row = (f"| {pct(t['control_share'], 0)} | {num(t['expected_buyers']['control'])} | {pct(t['all']['mde'])} | "
               f"{pct(t['all']['mde_directional'])} |")
        if reach:
            row += f" {pct(t['reached']['mde'])} | {pct(t['reached']['mde_directional'])} |"
        rows.append(row + (" ⚠ too few buyers" if t["too_few_buyers"] else ""))
    c = z["chosen"]
    out = [f"{num(c['households'])} households; {pct(z['baseline_rate'], 2)} of them buy during the test with no ads"
           + (f"; the ads reach {pct(reach, 0)} of households" if reach else "") + ".", "", head, sep, *rows, "",
           "Lift for a firm result: the smallest lift that the test finds 80% of the time on its 90% range. Lift for a direction: "
           "the same on the 80% range. A smaller true lift will probably show as \"only noise\"."]
    if reach:
        out += ["", f"Holdout lifts are for all households. Ghost bidding lifts are for the households that the ads reach. With a "
                    f"{pct(c['control_share'], 0)} control group, a holdout needs a lift of {pct(c['all']['holdout_needs_on_reached'])} among "
                    f"reached households, and ghost bidding needs {pct(c['reached']['mde'])}."]
    return out


def cmd_household_size(a) -> None:
    from fosit import api
    try:
        z = api.household_size(_size_cfg(a))
    except ValueError as e:
        sys.exit(str(e))
    print("\n".join(["# What a household test can see", "", *_sizing_md(z)]))


def cmd_household_plan(a) -> None:
    from fosit import api
    import fosit
    if not a.confirm_blocking:
        sys.exit("The vendor must confirm that it can keep the control households without the ads" +
                 (", and that it can log ghost ads" if a.design == "ghost" else "") + ". Ask, then pass --confirm-blocking.")
    if a.basis in ("min_lift", "target_icpa") and not a.target:
        sys.exit(f"--basis {a.basis} needs --target (min_lift: a share, 0.05 = 5%; target_icpa: a cost per extra buyer).")
    start = date.fromisoformat(a.test_start)
    end = start + timedelta(days=a.weeks * 7 - 1)
    sizing = None
    rate = None
    if a.households and (a.baseline_rate is not None or a.weekly_rate is not None):
        sizing = api.household_size(_size_cfg(a))
        rate = sizing["baseline_rate"]
    cfg = {"design": {"holdout": "household_holdout", "ghost": "ghost_bidding"}[a.design], "test_name": a.name.strip(),
           "advertiser_label": (a.advertiser or "").strip() or None, "currency": a.currency, "test_start": start.isoformat(),
           "test_end": end.isoformat(), "cooldown_end": (end + timedelta(days=a.cooldown)).isoformat(),
           "control_share": a.control_share, "segments": [x.strip() for x in (a.segments or "").split(",") if x.strip()],
           "basis": a.basis, "min_lift": a.target if a.basis == "min_lift" else None,
           "target_icpa": a.target if a.basis == "target_icpa" else None, "households": a.households, "baseline_rate": rate,
           "reach": a.reach, "blocking_confirmed": True}
    tool = {"name": "FOSIT", "version": fosit.__version__, "core_sha256": core_sha256()}
    try:
        c = api.household_commitment(cfg, tool, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    except ValueError as e:
        sys.exit(str(e))
    h = plan_hash(c)
    plan = {"fosit_plan_version": "1.0", "commitment": c, "hash": {"algorithm": "SHA-256", "canonicalization": "RFC8785", "value": h},
            "appendix": {"note": "Sizing diagnostics. Not part of the fingerprint; safe to delete before sharing.",
                         "sizing": sizing, "made_with": f"FOSIT skill CLI, engine {FOSIT_REF}"}}
    out = Path(a.out)
    slug = "".join(ch if ch.isalnum() else "-" for ch in a.name.lower()).strip("-")[:40] or "plan"
    plan_path = out / f"{slug}-{h[:8]}.fosit-plan.json"
    write(plan_path, json.dumps(plan, indent=2))
    md = api.household_plan_markdown(c, h)
    if sizing:
        md += "\n## What the test can see\n\n" + "\n".join(_sizing_md(sizing)) + "\n"
    write(out / "plan-summary.md", md)
    write(out / "plan.html", api.household_plan_html(c, h))
    dd = c["dates"]
    write(out / "email.txt",
          f"Subject: Locked test plan: {a.name} (fingerprint {h[:8].upper()})\n\nHi all,\n\nAttached is the locked plan for \"{a.name}\" "
          f"(plan file and summary). Ads run {dd['test_start']} to {dd['test_end']}. {pct(c['design']['control_share'], 0)} of households, "
          f"chosen at random, get no ads until {dd['cooldown_end']}.\n\nPlan fingerprint (SHA-256):\n{h}\n\nPlease confirm that you can "
          "keep the control households without the ads" + (" and log the ghost ads" if a.design == "ghost" else "") +
          ". When we read the results, this fingerprint is checked to show the plan wasn't changed.\n\n"
          "Open plan.html (attached) for the plan on one page.\n")
    print(md)
    if sizing and sizing["chosen"]["too_few_buyers"]:
        print("⚠ The control group is expected to have under 30 buyers. A test this small will most likely show only noise. "
              "Use a larger control share, a longer test, or more households.\n")
    print(f"Wrote {plan_path}, {out / 'plan-summary.md'}, {out / 'plan.html'} and {out / 'email.txt'}.")
    print("Send the plan file, plan.html and the fingerprint to the advertiser and the vendor BEFORE the first ad: that email is the proof the plan came first.")


def cmd_household_read(a) -> None:
    from fosit import api
    plan = json.loads(Path(a.plan).read_text()) if a.plan else None
    c = plan["commitment"] if plan else None
    if c and (c.get("design") or {}).get("unit") != "household":
        sys.exit("This plan is a test with markets. Read it with `read`.")
    text = lambda path: Path(path).read_text(encoding="utf-8-sig")
    given = [bool(a.summary), bool(a.households), bool(a.exposures or a.purchases)]
    if sum(given) != 1:
        sys.exit("Give one kind of data: --summary (counts for each group), --households (one row for each household), or "
                 "--exposures with --purchases (the logs).")
    if a.summary:
        level, files, window = "summary", {"summary": text(a.summary)}, None
    elif a.households:
        level, files, window = "households", {"households": text(a.households)}, None
    else:
        if not (a.exposures and a.purchases):
            sys.exit("The logs need --exposures and --purchases.")
        level = "logs"
        files = {"exposures": text(a.exposures), "purchases": text(a.purchases), "assignment": text(a.assignment) if a.assignment else None}
        d = (c or {}).get("dates", {})
        window = {"start": a.start or d.get("test_start"), "end": a.end or d.get("cooldown_end"), "ads_end": a.ads_end or d.get("test_end")}
    loaded = api.household_load(level, files, window)
    if not loaded["ok"]:
        print(issues_md(loaded["issues"]))
        sys.exit("The data has errors.")
    warnings = [i for i in loaded["issues"] if i["severity"] != "error"]
    # plan match: as for a test with markets, the fingerprint from the pre-launch email is the proof
    plan_ok, match = None, None
    if plan:
        h = plan_hash(c)
        if h != plan["hash"]["value"]:
            plan_ok, match = False, ("fail", "The plan file was edited after it was locked. This is NOT THE PRE-REGISTERED ANALYSIS.")
        elif not a.fingerprint:
            match = ("warn", "No fingerprint given. Pass the one from the pre-launch email (--fingerprint) to prove the plan wasn't changed.")
        else:
            g = a.fingerprint.replace(" ", "").lower()
            ok = h == g if len(g) == 64 else h.startswith(g)
            plan_ok = ok
            match = (("pass" if len(g) == 64 else "warn") if ok else "fail",
                     ("Exactly the plan fingerprinted before launch." if len(g) == 64 else "Matches the short code only.") if ok else
                     "Does NOT match the pre-launch fingerprint: NOT THE PRE-REGISTERED ANALYSIS.")
    else:
        match = ("warn", "No plan was locked before this test. Every result is a direction at most.")
    design = {"holdout": "household_holdout", "ghost": "ghost_bidding", None: None}[a.design]
    r = api.household_read(c, {"design": design, "control_share": a.control_share, "spend": a.spend, "attributed": a.attributed,
                               "today": a.today or date.today().isoformat(), "plan_ok": plan_ok})
    if not r["ok"]:
        sys.exit("Can't read this test: " + " ".join(r["errors"]))
    r["checks"] = [{"id": "plan_match", "title": "Plan match", "status": match[0], "detail": match[1], "blocking": match[0] == "fail"}] + r["checks"]
    r["checks"].append({"id": "other_changes", "title": "Other changes", "blocking": False, **(
        {"status": "warn", "detail": "Not confirmed. Ask the vendor if the two groups got the same targeting, bids and frequency limits, "
                                     "and if any other campaign treated them differently."} if a.other_changes is None else
        {"status": "pass", "detail": "Confirmed: the two groups were treated the same in every other way."}
        if a.other_changes.strip().lower() in ("none", "no") else {"status": "warn", "detail": f"Reported: {a.other_changes}"})})
    title = (c or {}).get("test_name") or a.name
    md = api.household_markdown(r, c, title)
    if warnings:
        md += "\n## Notes on the data\n\n" + issues_md(warnings)
    out = Path(a.out)
    write(out / "report.md", md)
    write(out / "report.html", api.household_html(r, c, title))
    write(out / "results.csv", r["csv"])
    write(out / "results.json", json.dumps(r, indent=1))
    print(md)
    print(f"Wrote {out / 'report.md'}, {out / 'report.html'}, {out / 'results.csv'} and {out / 'results.json'}.")


# ---------------------------------------------------------------------------- look back (METHODOLOGY §22)

def _ids(text: str) -> list:
    """Market ids from a comma-separated list, or from a file with one id on each line (a header `geo_id` is skipped)."""
    if Path(text).is_file():
        rows = [ln.split(",")[0].strip() for ln in Path(text).read_text(encoding="utf-8-sig").splitlines()]
        return [x for x in rows if x and x.lower() != "geo_id"]
    return [x.strip() for x in text.split(",") if x.strip()]


def cmd_lookback(a) -> None:
    from fosit import api
    loaded = load_sales(a.sales, a.unit)
    if not loaded["ok"]:
        print(issues_md(loaded["issues"]))
        sys.exit("The sales file has errors; run `check` and fix them first.")
    groups = []
    for g in a.group or []:
        label, sep, ids = g.partition(":")
        if not sep:
            sys.exit("--group takes Label:ID,ID,... for example \"Vendor A:CA,TX\".")
        groups.append({"label": label.strip(), "geo_ids": _ids(ids)})
    if a.test_markets:
        groups.append({"label": a.label, "geo_ids": _ids(a.test_markets)})
    if not groups:
        sys.exit("Name the markets that got the change: --test-markets ID,ID,... (or --group Label:ID,ID for each group).")
    usual = {}
    for kv in a.usual_spend or []:
        label, sep, v = kv.rpartition("=")
        usual[label.strip() if sep else groups[0]["label"]] = float(v)
    cfg = {"cells": groups, "test_start": a.test_start, "test_end": a.test_end, "cooldown_days": a.cooldown,
           "control": _ids(a.control) if a.control else None, "excluded": [e.partition(":")[0].strip() for e in a.exclude or []],
           "kpi": a.kpi, "currency": a.currency, "unit": a.unit, "name": a.name, "change": a.change, "usual_spend": usual,
           "max_drop": a.max_drop, "seed": 0, "core_sha256": core_sha256(),
           "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    try:
        c = api.lookback_plan(cfg)
        if a.spend:
            info = api.load_spend(Path(a.spend).read_text(encoding="utf-8-sig"), c)
            if not info["ok"]:
                print(issues_md(info["issues"]))
                sys.exit("The spend & delivery file has errors.")
        r = api.lookback_read(cfg, a.today or date.today().isoformat())
    except ValueError as e:
        sys.exit(str(e))
    if not r["ok"]:
        sys.exit("Can't read these markets with this data: " + " ".join(r["errors"]))
    c = r["commitment"]
    checks = [("WARN", "No locked plan", r["lookback_note"])]
    checks += [({"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[ch["status"]], ch["title"], ch["detail"]) for ch in r["checks"]]
    if a.other_changes is None:
        checks.append(("WARN", "Other changes", "Not confirmed. Ask why these markets got the change and the others did not. If the "
                       "reason is linked to sales (a store opening, a local promotion, a strong market), the result is not about the ads."))
    elif a.other_changes.strip().lower() in ("none", "no"):
        checks.append(("PASS", "Other changes", "Confirmed: nothing else changed differently across markets."))
    else:
        checks.append(("WARN", "Other changes", f"Reported: {a.other_changes}"))
    plan = {"fosit_plan_version": "1.0", "commitment": c, "hash": {"algorithm": "none", "value": ""}, "appendix": {}}
    lines = report_lines(a, plan, r, "", checks, c["currency"], str(r["decision_level"]), lookback=True)
    lines[2:2] = [f"**A look back, not a test.** {r['lookback_note']}", ""]
    out = Path(a.out)
    r["all_checks"] = [{"status": s_.lower(), "title": t, "detail": d_} for s_, t, d_ in checks]
    write(out / "report.md", "\n".join(lines) + "\n")
    write(out / "results.csv", r["csv"])
    write(out / "results.json", json.dumps(r, indent=1))
    write(out / "report.html", api.results_html(plan, r, geo_names(a.unit), r["all_checks"], a.level, True))
    print("\n".join(lines[: lines.index("## Per cell")]))
    print(f"\nWrote {out / 'report.md'}, {out / 'report.html'} (interactive), {out / 'results.csv'} and {out / 'results.json'}.")
    print("Next: plan a test with these markets in mind, and lock it before the next flight. A locked plan can give proof.")


def geo_names(unit: str) -> dict:
    from fosit import api
    return {g["geo_id"]: g["geo_name"] for g in api.geo_attributes(unit)} if unit in ("cbsa", "state") else {}


def cmd_anatomy(a) -> None:
    """One interactive HTML page: schematics of how the test works, charts and a detail switch."""
    from fosit import explain
    src = Path(a.source)
    if src.is_dir():
        work = json.loads((src / "designs.json").read_text())
        cfg = work["config"]
        kind = {"geo_cells": "cells", "crossover": "crossover"}.get(cfg["design"]) or ("split" if cfg["n_cells"] > 1 else "holdout")
        payload = explain.designs_payload(work["result"], work["labels"], work["budgets"], work["currency"], cfg["kpi"],
                                          title="Test options", kind=kind, level=a.level)
        out = Path(a.out or src / "designs.html")
    else:
        plan = json.loads(src.read_text())
        names = geo_names(plan["commitment"]["geo"]["unit"])
        if a.results:
            r = json.loads(Path(a.results).read_text())
            ok = plan_hash(plan["commitment"]) == plan["hash"]["value"]
            payload = explain.results_payload(plan, r, names, r.get("all_checks"), a.level, ok)
            out = Path(a.out or Path(a.results).parent / "report.html")
        else:
            payload = explain.plan_payload(plan, names, a.read_url, a.level)
            out = Path(a.out or src.parent / "plan.html")
    write(out, explain.render(payload))
    print(f"Wrote {out}. Open it in a browser: it works offline and sends no data.")


def main() -> None:
    p = argparse.ArgumentParser(description="FOSIT incrementality tests from the command line.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="install or check the engine")
    s = sub.add_parser("explore", help="the interview: with no answers, the questions; with answers, the test that fits")
    s.add_argument("--answer", action="append", help="question=answer, repeatable; several answers joined with +, e.g. vendor_can=geo+households")
    s.add_argument("--answers", help="the answers as JSON, or a JSON file")
    s.add_argument("--json", action="store_true", help="print JSON, not Markdown"); s.add_argument("--out")
    s = sub.add_parser("check", help="validate a daily sales-by-market file")
    s.add_argument("sales"); s.add_argument("--unit", choices=["cbsa", "state", "custom"], required=True)
    s = sub.add_parser("orders", help="turn an order export with ZIP codes into daily sales by market")
    s.add_argument("orders"); s.add_argument("--unit", choices=["cbsa", "state", "custom"], required=True)
    s.add_argument("--mapping", help="your own zip,geo_id CSV (required for --unit custom)"); s.add_argument("--out", required=True)
    s = sub.add_parser("sample", help="write clearly-synthetic sample data to try FOSIT")
    s.add_argument("--unit", choices=["cbsa", "state"], default="cbsa"); s.add_argument("--end"); s.add_argument("--seed", type=int, default=2026)
    s.add_argument("--out", required=True)
    s = sub.add_parser("plan", help="search fair designs and simulate their sensitivity")
    s.add_argument("sales"); s.add_argument("--unit", choices=["cbsa", "state", "custom"], required=True)
    s.add_argument("--design", choices=["cells", "holdout", "split", "crossover"], default="cells",
                   help="crossover: halves take turns, for small advertisers (§14)")
    s.add_argument("--lingering", choices=["short", "long"], default="short",
                   help="crossover: do the ads keep working a few days (2-week blocks) or a week or more (4-week blocks)? "
                        "If the effect lasts longer than the choice, the result is too low and its range can miss the truth "
                        "(METHODOLOGY §14.5). If unsure, choose long: the test takes longer, but the error is smaller.")
    s.add_argument("--cells", type=int, help="number of cells (cells: 1-6, default 2; split: vendors 2-4)")
    s.add_argument("--labels", help="comma-separated cell names, e.g. 'Vendor A,Vendor B'")
    s.add_argument("--budget", type=float, required=True,
                   help="total budget during the test; with --change, the planned change in spend in the test markets")
    s.add_argument("--change", choices=["launch", "heavy_up", "cut", "pause", "other"], default="launch",
                   help="what the test changes in its markets (METHODOLOGY §21). launch: the ads run there and nowhere else. "
                        "heavy_up: more spend. cut: less spend. pause: no ads. other: a new targeting, creative or frequency. "
                        "In every kind but launch, the control markets keep their usual ads (--design cells).")
    s.add_argument("--split", help="budget split per cell in percent, e.g. 50,50")
    s.add_argument("--currency", default="USD"); s.add_argument("--kpi", choices=["orders", "revenue"], default="orders")
    s.add_argument("--test-start", required=True, help="first day of ads, YYYY-MM-DD")
    s.add_argument("--weeks", default="3,4,6,8", help="test lengths to compare, in weeks")
    s.add_argument("--cooldown", type=int, default=7, choices=[0, 7, 14])
    s.add_argument("--pre-weeks", type=int, default=26, help="history to build twins from (up to what the file has)")
    s.add_argument("--exclude", action="append", help="market to leave out, as ID or ID:reason (repeatable)")
    s.add_argument("--share-min", type=float); s.add_argument("--share-max", type=float)
    s.add_argument("--seed", type=int, default=int.from_bytes(os.urandom(3), "big"))
    s.add_argument("--fit-period", choices=["auto", "day", "week"], default="auto",
                   help="judge twin fit day by day or on weekly totals (auto: weekly when sales are small)")
    s.add_argument("--show", type=int, default=5); s.add_argument("--out", required=True)
    s.add_argument("--level", choices=["brief", "guided", "full"], default="guided", help="detail shown first in designs.html")
    s = sub.add_parser("lock", help="lock a design into a pre-registered plan file")
    s.add_argument("workdir"); s.add_argument("--choose", type=int, default=1); s.add_argument("--weeks", type=int, required=True)
    s.add_argument("--name", required=True); s.add_argument("--advertiser")
    s.add_argument("--basis", choices=["planned_mde", "target_icpa", "breakeven_iroas"], default="planned_mde")
    s.add_argument("--target", type=float, help="target iCPA or break-even iROAS, with --basis")
    s.add_argument("--ads-before", choices=["off", "always_on"], help="holdout designs: campaign status during the history")
    s.add_argument("--usual-spend", help="--change tests: what each market set in designs.md would get during the test with no "
                                         "test, comma-separated")
    s.add_argument("--usual-spend-national", type=float, help="--change tests: the usual spend in all markets during the test; "
                                                              "FOSIT shares it out by each market set's share of sales")
    s.add_argument("--max-drop", type=float, help="--change cut|pause: the largest drop in sales that the business accepts, "
                                                  "as a share (0.03 = 3%%). The test must rule out a drop of this size to call the cut safe.")
    s.add_argument("--coin-flip", action="store_true", help="let a fair coin decide which cell gets which market set")
    s.add_argument("--confirm-targeting", action="store_true", help="every vendor confirmed it can target its markets")
    s.add_argument("--read-url", help="link people should use to read results later (goes into the email)")
    s.add_argument("--level", choices=["brief", "guided", "full"], default="guided", help="detail shown first in plan.html")
    s.add_argument("--out")
    s = sub.add_parser("verify", help="recompute a plan's fingerprint")
    s.add_argument("plan"); s.add_argument("--fingerprint")
    s = sub.add_parser("read", help="read the results of a locked plan")
    s.add_argument("plan"); s.add_argument("--sales", required=True); s.add_argument("--spend")
    s.add_argument("--fingerprint", help="the fingerprint from the pre-launch email")
    s.add_argument("--other-changes", help="'none', or what changed differently across markets during the test")
    s.add_argument("--today"); s.add_argument("--out", required=True)
    s.add_argument("--level", choices=["brief", "guided", "full"], default="guided",
                   help="detail shown first in report.html: brief (leaders), guided (marketers), full (analysts)")
    def sizing_args(s, need: bool) -> None:
        s.add_argument("--households", type=float, required=need, help="all households in the test (both groups)")
        s.add_argument("--baseline-rate", type=float, help="share of households that buy during the test with no ads (0.02 = 2%%)")
        s.add_argument("--weekly-rate", type=float, help="share of households that buy in one week; FOSIT works out the test's rate")
        s.add_argument("--weeks", type=int, default=4, help="weeks of ads")
        s.add_argument("--cooldown", type=int, default=7, help="days after the ads in which purchases still count")
        s.add_argument("--reach", type=float, help="share of households that the ads reach (needed to size ghost bidding)")
        s.add_argument("--control-share", type=float, default=0.2, help="share of households with no ads")
    s = sub.add_parser("household-size", help="what a household holdout or a ghost-bidding test can see, before it runs")
    sizing_args(s, True)
    s.add_argument("--reached-rate", type=float, help="purchase rate of reached households with no ads, if it differs")
    s = sub.add_parser("household-plan", help="lock a household holdout or ghost-bidding plan")
    s.add_argument("--design", choices=["holdout", "ghost"], required=True)
    s.add_argument("--name", required=True); s.add_argument("--advertiser"); s.add_argument("--currency", default="USD")
    s.add_argument("--test-start", required=True, help="first day of ads, YYYY-MM-DD")
    sizing_args(s, False)
    s.add_argument("--segments", help="segments named before the test, comma-separated (others are a direction at most)")
    s.add_argument("--basis", choices=["planned_mde", "min_lift", "target_icpa"], default="planned_mde",
                   help="what counts as a useful effect: the lift the test was sized to see, a smallest lift, or a cost per extra buyer")
    s.add_argument("--target", type=float, help="with --basis min_lift: the lift (0.05 = 5%%); with target_icpa: the cost")
    s.add_argument("--confirm-blocking", action="store_true",
                   help="the vendor confirmed it can keep the control households without the ads (and log ghost ads)")
    s.add_argument("--out", required=True)
    s = sub.add_parser("household-read", help="read a household test: a locked plan, or data with no plan (a direction at most)")
    s.add_argument("--plan", help="the locked plan; without it every result is a direction at most")
    s.add_argument("--summary", help="CSV with one row for each group: group, households, buyers [...]")
    s.add_argument("--households", help="CSV with one row for each household: household_id, group, orders [...]")
    s.add_argument("--exposures", help="exposure log: household_id, date, type (ad | ghost)")
    s.add_argument("--purchases", help="purchase log: household_id, date [, revenue]"); s.add_argument("--assignment")
    s.add_argument("--start"); s.add_argument("--end"); s.add_argument("--ads-end")
    s.add_argument("--design", choices=["holdout", "ghost"], help="with no plan: the kind of test")
    s.add_argument("--control-share", type=float, help="with no plan: the share of households that was to get no ads")
    s.add_argument("--spend", type=float, help="what the ads cost during the test (media, or the commission you paid)")
    s.add_argument("--attributed", type=float, help="buyers that the vendor's report credits to the ads, to compare")
    s.add_argument("--fingerprint", help="the fingerprint from the pre-launch email")
    s.add_argument("--other-changes", help="'none', or what differed between the two groups besides the ads")
    s.add_argument("--name", default="Household test"); s.add_argument("--today"); s.add_argument("--out", required=True)
    s = sub.add_parser("lookback", help="read markets that already differed, with no locked plan: a direction at most")
    s.add_argument("sales"); s.add_argument("--unit", choices=["cbsa", "state", "custom"], required=True)
    s.add_argument("--test-markets", help="markets that got the change: ID,ID,... or a file with one id on each line")
    s.add_argument("--label", default="Test markets")
    s.add_argument("--group", action="append", help="for several groups: Label:ID,ID,... (repeatable)")
    s.add_argument("--control", help="control markets (default: every other market)")
    s.add_argument("--exclude", action="append", help="market to leave out (repeatable)")
    s.add_argument("--test-start", required=True); s.add_argument("--test-end", required=True)
    s.add_argument("--cooldown", type=int, default=7)
    s.add_argument("--change", choices=["launch", "heavy_up", "cut", "pause", "other"], default="launch")
    s.add_argument("--usual-spend", action="append", help="Label=amount: the group's spend with no change (heavy_up, cut)")
    s.add_argument("--max-drop", type=float); s.add_argument("--spend", help="spend & delivery CSV")
    s.add_argument("--kpi", choices=["orders", "revenue"], default="orders"); s.add_argument("--currency", default="USD")
    s.add_argument("--name", default="Look back"); s.add_argument("--other-changes"); s.add_argument("--today")
    s.add_argument("--level", choices=["brief", "guided", "full"], default="guided"); s.add_argument("--out", required=True)
    s = sub.add_parser("anatomy", help="write the interactive HTML page for a plan work folder, a plan, or a plan + results")
    s.add_argument("source", help="a plan work folder (from plan), or a .fosit-plan.json file")
    s.add_argument("--results", help="results.json from read: makes the results page")
    s.add_argument("--level", choices=["brief", "guided", "full"], default="guided")
    s.add_argument("--read-url"); s.add_argument("--out")
    a = p.parse_args()
    ensure_engine()
    {"setup": cmd_setup, "check": cmd_check, "orders": cmd_orders, "sample": cmd_sample, "plan": cmd_plan,
     "lock": cmd_lock, "verify": cmd_verify, "read": cmd_read, "anatomy": cmd_anatomy, "explore": cmd_explore,
     "household-size": cmd_household_size, "household-plan": cmd_household_plan, "household-read": cmd_household_read,
     "lookback": cmd_lookback}[a.cmd](a)


if __name__ == "__main__":
    main()
