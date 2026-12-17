# FOSIT: Free Open-Source Incrementality Tool

**Don't trust any vendor. Including us. Check the math.**

**Try it in your browser:** [adte.com/advertisers/incrementality-tool](https://www.adte.com/advertisers/incrementality-tool) (hosted by ADTE, the CTV platform that built FOSIT; no sign-up, and your files stay on your computer).

FOSIT helps advertisers plan and read **incrementality tests** for CTV and other media you can't click: tests with markets (geo-lift) and tests with households (holdout, ghost bidding). It tells you how many orders and how much revenue each vendor *actually caused*, what each extra order cost (iCPA), and the return per dollar (iROAS), with honest uncertainty. Every result has a grade: **firm**, **a direction only**, or **only noise**. A direction is useful and is never shown as proof.

🔒 **Your data never leaves this browser.** All computation runs on your machine (Python via Pyodide, in a Web Worker). Nothing is uploaded, and a CI test fails if the app ever sends user data over the network.

> **Status:** pre-release (0.2.0). **One independent review so far** (December 2026, on synthetic data): it raised 14 issues, and what changed and what is still open is in the [review record](docs/REVIEW.md). The changes made after it have not been reviewed again. Plan and Read are implemented for four designs (geo cells, national holdout, vendor split, halves taking turns) and tested end to end on synthetic data with a known truth ([`/examples`](examples), `tests/`, `validation/`). The geo-cells estimator is cross-checked against Meta's GeoLift in CI: the same estimates and p-values with matched settings (METHODOLOGY §12). The other designs rest on FOSIT's own simulations, and so does the step that brings control markets to a cell's size before a geo-cells twin is built (§4.6). Known limitations: [METHODOLOGY §15](docs/METHODOLOGY.md#15-known-limitations).

## Why this exists

You own a restaurant. A flyer guy offers: *"Pay me $5 for every new customer who walks in holding my flyer."* Business looks great, until you step outside and see him handing flyers to people **already walking through your front door**. You weren't buying new customers. You were paying a toll on the ones you had.

Attribution reports often work like that flyer guy. Meanwhile CTV has the opposite problem: nobody clicks a TV, so click-based reports undercount it. FOSIT measures what matters, the customers who came in **because** of the ad, so you can invest in media like an investor and bring your CFO numbers that hold up.

## How it works

0. **Find the test that fits:** answer a few short questions (which decision, how large the business is, what the vendor can do, what leadership thinks, what you think). FOSIT names the one test that fits, says if you can expect a firm result or a direction only, and says why the other tests cannot work ([METHODOLOGY §18](docs/METHODOLOGY.md#18-exploration-find-the-test-that-fits)). When no test fits, it says so.
1. **Plan: answer a few questions in plain words, each with a picture (*Brief*, *Guided* or *Full* decides how many questions and how much terminology), and upload daily sales by market. FOSIT searches for fair splits of markets, one per vendor plus a shared no-ads control group. It shows how small a lift each design can detect, then **locks** the plan with a SHA-256 fingerprint you send to everyone before launch.
2. **Run:** each vendor targets only its own markets.
3. **Read:** upload sales through the end of the test and each vendor's spend and delivery. FOSIT builds a statistical twin of each cell from the control markets (augmented synthetic control), reports lift, iCPA, and iROAS with confidence ranges, compares the vendors head-to-head, and runs six honesty checks on every report. It starts with **the answer in plain words** and what to do, at the detail you pick (*Brief* for leaders, *Guided* for marketers, *Full* for analysts), and exports an **interactive HTML report** with pictures of how the test works and a slider for the value of one extra order, next to the PDF.

**Don't want to switch CTV off in most of the country?** A **national holdout** keeps one campaign running everywhere except about a tenth of the country, and measures what it drives from the markets left dark ([METHODOLOGY §13](docs/METHODOLOGY.md#13-national-holdout)). Or let **vendors split the country**, say 40% each, with a no-CTV group of about 20% as the yardstick ([§13.7](docs/METHODOLOGY.md#137-several-vendors-split-the-country)). **Small business?** Two halves of the country can **take turns** having the ads, which works down to about 50 orders a day ([§14](docs/METHODOLOGY.md#14-geo-crossover-for-small-advertisers)).

**Ads already run and cannot go off?** Raise the spend in some markets, lower it, or change the approach there, and FOSIT reads the change ([§21](docs/METHODOLOGY.md#21-tests-that-change-the-spend-more-less-a-pause-a-new-approach)). A test that lowers the spend must set the largest drop in sales the business accepts: "no drop found" is not "the cut is safe". **One market only, or a vendor that can hold out households?** A **household holdout** or **ghost bidding** compares purchase rates of two random groups, with no twin and no sales history ([§20](docs/METHODOLOGY.md#20-household-tests-random-holdout-and-ghost-bidding)). **The campaign already ran in some markets only?** A **look back** reads it, as a direction at most ([§22](docs/METHODOLOGY.md#22-look-back-markets-that-already-differed)).

**Firm, a direction, or noise.** A result is *firm* when the plan's 90% range decides it and the plan was locked first. It is *a direction only* when the 80% range points one way: with no real effect that happens by chance about 1 time in 10, and the report says so. Otherwise it is *only noise* ([§19](docs/METHODOLOGY.md#19-evidence-grades-firm-a-direction-only-or-only-noise)).

**Prefer to let Claude do it?** The [FOSIT skill](skill/README.md) lets Claude plan, lock and read tests for you with the same engine.

## Principles

1. **Vendor-neutral:** cells are user-labelled. Every cell runs the same code path. No vendor names in code or defaults.
2. **Client-side only:** no backend and no analytics inside the tool.
3. **Pre-registration:** the plan is locked and hashed before launch and checked at read time.
4. **Transparent and reproducible:** every number links to its method. "Inconclusive" is a first-class result. The core is validated against Meta's GeoLift (R) in CI.
5. **Apache 2.0.**

## Documentation

- [METHODOLOGY.md](docs/METHODOLOGY.md): the statistics, in plain English and in full
- [SCHEMA.md](docs/SCHEMA.md): input and output file formats
- [PREREGISTRATION.md](docs/PREREGISTRATION.md): how plans are locked, hashed, and verified
- [UX_FLOW.md](docs/UX_FLOW.md): screens and copy
- [CHANGELOG.md](docs/CHANGELOG.md)

## Repository layout

```
/core         Python: data prep, ASCM, conformal inference, market selection, power simulation, checks, the interview, household tests
/web          React app (Plan and Read modules), static build, embeddable via iframe
/schema       CSV specs (Frictionless Table Schema) + JSON Schema for the locked plan + validators
/validation   R harness that runs GeoLift on the same datasets
/examples     synthetic datasets (two-vendor scenario, null-effect scenario)
/tests        unit, coverage-simulation, end-to-end and privacy tests
/docs         methodology, schemas, pre-registration, UX, changelog
```

## Roadmap (beyond v1)

New designs follow the existing ones in `core/fosit/`: planning in `selection.py`, `power.py` and `crossover.py`; reading in `read.py`, `estimate.py`, `holdout.py` and `crossover.py`; one entry point for the app in `api.py`.

- **Rotation designs:** swap markets between cells in a second wave so head-to-head comparisons separate vendor from market
- Time-series-only reads without controls (clearly labelled as weaker evidence)
- Marketing mix modelling (MMM) calibrated with FOSIT experiment results
- Spillover-aware designs (commuting-zone buffers)
- More geo units (non-US)

## Who built this

FOSIT is built and maintained by [ADTE](https://www.adte.com), a CTV advertising platform, under a dedicated organization. Yes, we sell CTV. That's exactly why the tool never knows which vendor is which, runs the same code for every cell, locks the plan before launch, and puts every line of its math in public, so you don't have to take our word for anything. See [SECURITY.md](SECURITY.md) to report a privacy issue and [CONTRIBUTING.md](CONTRIBUTING.md) to help.

### Contributors

- **Gili Avieli** and **Noam Leibovich** (ADTE): the test designs behind the household tests (random holdout, ghost bidding with exposure logs), the tests that change the spend (heavy-up, budget cut, pause, new approach), the before-and-after check against control markets, and the rule that a test which lowers the spend must set the largest drop in sales the business accepts ([METHODOLOGY §20 and §21](docs/METHODOLOGY.md#20-household-tests-random-holdout-and-ghost-bidding)).

Contributions are credited here and in the [CHANGELOG](docs/CHANGELOG.md).

## License

[Apache License 2.0](LICENSE).
