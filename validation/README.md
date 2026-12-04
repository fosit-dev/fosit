# Validation against GeoLift

FOSIT's statistics are written from the papers (docs/METHODOLOGY.md §17). This folder checks them against
Meta's open-source [GeoLift](https://github.com/facebookincubator/GeoLift-Legacy) (R; the repository was renamed to `GeoLift-Legacy` in December 2026), run as an **external
reference only**. No GeoLift or augsynth code is copied into FOSIT.

| File | What it does |
|---|---|
| `make_cases.py` | Writes deterministic synthetic cases (`cases/<name>/data.csv`, `case.json`): null effects, 10% and 20% lifts, a single-geo test |
| `run_geolift.R` | Runs `GeoLift::GeoLift()` with FOSIT's settings (Ridge, fixed effects, `stat_test = "Total"`, `conformal_type = "block"`, α = 0.10) and writes JSON |
| `compare.py` | Runs FOSIT on the same cases two ways: **matched** (GeoLift's λ and GeoLift's test statistic, gating) and **defaults** (each tool's own, informational, scored against the truth). Writes `out/report.md` and exits non-zero if a matched comparison is outside the METHODOLOGY.md §12 tolerances |

CI: `.github/workflows/validation.yml` pins GeoLift and augsynth to exact commits.

The GeoLift comparison covers the geo-cells estimator only. The other designs are checked by FOSIT's own simulations on synthetic data with a known truth:

| File | What it checks |
|---|---|
| `calibration_study.py` | Coverage, false positives and power of geo cells, the national holdout and the vendor split, with or without placebo calibration and the weekly fit gate (METHODOLOGY §5.6, §9.3, §13). A plan the planner cannot size is counted and read with no effect only; `--out` saves one row per read |
| `selection_study.py` | Is the planned sensitivity too good, because the design is picked and sized on the same weeks (§10.1)? Reads fresh data at the planned MDE with the design ranked first and with another sized design; `--power-target 0.9` shows what a planning margin buys; `--unit state` runs it on the 51 states |
| `sizing_study.py` | When the planner cannot size a design (§10.1): how often that happens by length of sales history, and what a real read does with those plans (`--read`) |
| `crossover_study.py` | Halves taking turns (§14.5): honesty with no effect, power and coverage at the planned lift, and what a wrong answer to "how long do the ads keep working?" does (`--half-life` above the planning half-life) |
| `stress_study.py` | Geo cells when the test period is not like the history (§5.7): a holiday-style surge, a decline, and lasting level steps in a tenth of the markets. Paired by seed (one plan serves the base arm and every arm that changes only the test window), so 200 panels take minutes. `--coverage` calibrates the ranges; `--grid-scan` counts comparisons whose region reached the first grid's edge (§7.2); `--donor-scale cell_level` plans and reads with the candidate twin of §4.6 (so does `calibration_study.py`). Runs in CI on manual dispatch only |

Run locally (needs R ≥ 4.1 with GeoLift installed):

```bash
python validation/make_cases.py validation/cases
Rscript validation/run_geolift.R validation/cases validation/out/geolift block
python validation/compare.py validation/cases validation/out/geolift validation/out/report.md
```

Note: GeoLift's own default is `conformal_type = "iid"`. FOSIT defaults to moving-block permutations because
iid permutations under-cover when daily residuals are autocorrelated (METHODOLOGY.md §5.5), so the harness
runs GeoLift with `"block"` to compare like with like.
