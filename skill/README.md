# FOSIT skill for Claude

A [Claude skill](https://docs.claude.com/en/docs/claude-code/skills) that lets Claude find, plan, lock and read FOSIT incrementality tests for you. It starts with a fast interview (a few short questions about the decision, the size of the business, the vendor, leadership's view and your own) and names the test that fits, with an honest word on what it can give: a firm result, or a direction only. Then it checks your data, runs FOSIT's own engine, locks the plan with a fingerprint, and explains results in short, plain sentences at your level (a two-line answer for a CMO, every number for an analyst), with an interactive HTML page to share. Every number comes from the same engine as the web app; plans made with the skill and with the web app read each other.

## Install (Claude Code)

```bash
git clone https://github.com/fosit-dev/fosit
mkdir -p ~/.claude/skills && cp -R fosit/skill/fosit ~/.claude/skills/fosit
```

Or, if you were given the packaged `fosit.skill` file, install that. Then just ask, for example: *"We want two CTV vendors to split the country 40/40 with a 20% no-CTV group. Here's our daily sales by state: can you plan it?"* or *"Our CEO wants to cut the CTV budget and I think it works. How do we settle it?"*

Requirements: Python 3.12+ (or [`uv`](https://docs.astral.sh/uv/), which fetches Python itself) and internet on first use, when the skill installs FOSIT's engine (pinned version) into `~/.fosit`.

## Credits

The household tests and the spend-change tests follow test designs contributed by Gili Avieli and Noam Leibovich (ADTE).

## Privacy

The web app never uploads your data. With the skill, **Claude reads what you give it**. FOSIT only needs daily totals by market (no customer data), and the skill works from the engine's summaries rather than reading raw rows; it says so before it opens anything. If nothing may leave your machine, use the web app.

## What's inside

- `fosit/SKILL.md`: how Claude runs a test, and the rules it protects (pre-registration, "inconclusive" is allowed, vendor-neutral).
- `fosit/scripts/fosit_cli.py`: the command-line wrapper around FOSIT's engine (`explore`, `check`, `orders`, `sample`, `plan`, `lock`, `verify`, `read`, `anatomy`, and for the other tests `household-size`, `household-plan`, `household-read`, `lookback`). `plan`, `lock` and `read` also write an interactive HTML page (`designs.html`, `plan.html`, `report.html`) with pictures of how the test works, charts and sliders, and a Brief / Guided / Full switch.
- `fosit/references/`: the interview (`interview.md`), choosing a design, data formats, explaining results, writing in Simplified Technical English (`writing.md`), and text pictures of each design for the chat (`anatomy.md`).
- `fosit/evals/`: test cases (run with `claude plugin eval fosit --scaffold --allow-tools Write,Edit,Bash`).
