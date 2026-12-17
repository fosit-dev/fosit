import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { hashCommitment } from "../src/lib/plan";
import { initialForm, isHouseholdPlan, lockHouseholdPlan, mdBlocks, otherChangesCheck, planConfig, planDates, planMatch, planProblems, segmentRows, sizeConfig, span, viewRows, type PlanForm } from "../src/household/logic";
import type { HouseholdPlan, HouseholdResult, SizeResult } from "../src/household/types";

// Made by the real command line: fosit_cli.py household-plan --design ghost --name "Fixture household test"
//   --test-start 2027-02-01 --weeks 4 --cooldown 7 --households 400000 --weekly-rate 0.004 --reach 0.3
//   --control-share 0.2 --segments "new customers,past customers" --basis min_lift --target 0.05 --confirm-blocking
const fixture: HouseholdPlan = JSON.parse(readFileSync(join(dirname(fileURLToPath(import.meta.url)), "fixtures", "household_plan.fosit-plan.json"), "utf8"));

const form = (over: Partial<PlanForm> = {}): PlanForm => ({
  ...initialForm("ghost_bidding", "2027-02-01"), name: " Fixture household test ", households: 400000, ratePct: 0.4, reachPct: 30,
  segments: "new customers, past customers", basis: "min_lift", target: 5, confirmed: true, ...over,
});

describe("household plan", () => {
  it("hashes a plan from the command line exactly as Python does", async () => {
    expect(isHouseholdPlan(fixture)).toBe(true);
    expect(await hashCommitment(fixture.commitment as unknown as Record<string, unknown>)).toBe(fixture.hash.value);
    const again = await lockHouseholdPlan(fixture.commitment, fixture.appendix?.sizing ?? null, "test");
    expect(again.hash).toEqual(fixture.hash);
    expect(again.appendix?.note).toBe(fixture.appendix?.note);
  });

  it("sends the sizing inputs of the command line: the cooldown counts as weeks, and one of the two rates is given", () => {
    expect(sizeConfig(form())).toEqual({ households: 400000, baseline_rate: null, weekly_rate: 0.004, weeks: 5, reach: 0.3, reached_rate: null, control_share: 0.2 });
    expect(sizeConfig(form({ rateKind: "test", ratePct: 2, reachPct: null, cooldown: 0 }))).toMatchObject({ baseline_rate: 0.02, weekly_rate: null, weeks: 4, reach: null });
    expect(sizeConfig(form({ households: null }))).toBeNull();
    expect(sizeConfig(form({ ratePct: 0 }))).toBeNull();
  });

  it("builds the engine's plan inputs with the same fields and dates as the command line", () => {
    const sizing = { baseline_rate: fixture.appendix!.sizing!.baseline_rate } as SizeResult;
    const cfg = planConfig(form(), sizing);
    expect(cfg).toEqual({
      design: "ghost_bidding", test_name: "Fixture household test", advertiser_label: null, currency: "USD",
      test_start: "2027-02-01", test_end: "2027-02-28", cooldown_end: "2027-03-07", control_share: 0.2,
      segments: ["new customers", "past customers"], basis: "min_lift", min_lift: 0.05, target_icpa: null,
      households: 400000, baseline_rate: sizing.baseline_rate, reach: 0.3, blocking_confirmed: true,
    });
    // the dates and the choices of the fixture are the ones this form gives
    const c = fixture.commitment;
    expect(planDates(form())).toEqual(c.dates);
    expect(c.design).toMatchObject({ type: cfg.design, control_share: cfg.control_share });
    expect(c.decision.min_lift).toBe(cfg.min_lift);
    expect(c.segments).toEqual(cfg.segments);
    expect(planConfig(form({ basis: "target_icpa", target: 40 }), null)).toMatchObject({ min_lift: null, target_icpa: 40, baseline_rate: null });
  });

  it("does not lock before the vendor confirmed, or with nothing to compare the result with", () => {
    expect(planProblems(form(), {} as SizeResult)).toEqual([]);
    expect(planProblems(form({ confirmed: false }), null).join(" ")).toMatch(/Ask the vendor/);
    expect(planProblems(form({ basis: "planned_mde", target: null }), null).join(" ")).toMatch(/smallest lift that matters/);
    expect(planProblems(form({ target: null }), null).join(" ")).toMatch(/Enter the smallest lift/);
    expect(planProblems(form({ name: " " }), null)[0]).toBe("Give the test a name.");
  });
});

describe("plan check of a household read", () => {
  it("is honest about what the fingerprint proves", async () => {
    const h = fixture.hash.value;
    expect(await planMatch(fixture, h.toUpperCase().replace(/(.{8})/g, "$1 "))).toMatchObject({ plan_ok: true, check: { status: "pass" } });
    expect(await planMatch(fixture, h.slice(0, 8))).toMatchObject({ plan_ok: true, check: { status: "warn", detail: "Matches the short code only." } });
    expect(await planMatch(fixture, "")).toMatchObject({ plan_ok: null, check: { status: "warn" } });
    expect(await planMatch(fixture, "0".repeat(64))).toMatchObject({ plan_ok: false, check: { status: "fail", blocking: true } });
    const edited = structuredClone(fixture);
    edited.commitment.design.control_share = 0.1;
    expect(await planMatch(edited, h)).toMatchObject({ plan_ok: false, check: { status: "fail" } });
  });

  it("says that a read with no plan is a direction at most", async () => {
    const m = await planMatch(null, "");
    expect(m.plan_ok).toBeNull();
    expect(m.check).toMatchObject({ status: "warn", detail: "No plan was locked before this test. Every result is a direction at most." });
  });

  it("asks about other changes, and passes only on a clear no", () => {
    expect(otherChangesCheck({ answer: "unanswered", note: "" }).status).toBe("warn");
    expect(otherChangesCheck({ answer: "none", note: "" }).status).toBe("pass");
    expect(otherChangesCheck({ answer: "changed", note: "a second campaign" })).toMatchObject({ status: "warn", detail: "Reported: a second campaign" });
  });
});

describe("tables of a household read", () => {
  const view = { test: { households: 80000, buyers: 1700, rate: 0.02125 }, control: { households: 20000, buyers: 400, rate: 0.02 }, incremental: 100, lift: 0.0625,
    intervals: { "0.9": { incremental: [-20, 220] as [number, number], lift: [-0.012, 0.14] as [number, number] } } };
  const r = { decision_level: 0.9, primary_view: "reached", views: { all: view, reached: view },
    segments: [{ ...view, segment: "new customers", planned: false, per_10000: -12.4, evidence: { grade: "none" } }] } as unknown as HouseholdResult;

  it("marks the comparison that gives the result, and never gives noise a direction", () => {
    const rows = viewRows(r);
    expect(rows.map((x) => x[0])).toEqual(["All households", "Households with an ad opportunity (the result)"]);
    expect(rows[0].slice(1)).toEqual(["80,000 / 20,000", "2.13% / 2.00%", "100", "-20 to 220", "6.3%", "-1.2% to 14.0%"]);
    expect(segmentRows(r)[0]).toEqual(["new customers (not in the plan)", "2.13%", "2.00%", "-12", "6.3%", "-1.2% to 14.0%", "Only noise"]);
    // a segment with too few buyers, or an early read, is not "only noise": its range was not judged
    const named = (why_none: string) => segmentRows({ ...r, segments: [{ ...r.segments[0], evidence: { grade: "none", why_none } }] } as unknown as HouseholdResult)[0][6];
    expect(named("unusable")).toBe("No result");
    expect(named("early")).toBe("Too early to tell");
    expect(span([null, null], String)).toBe("not defined");
  });

  it("reads the engine's plan page: headings, paragraphs and lists", () => {
    expect(mdBlocks("# Locked plan: T\n\n## Ghost bidding\n\nHow it works.\n\n- one\n- two\n\n## The plan\n\n- three\n")).toEqual([
      { kind: "h1", text: "Locked plan: T" }, { kind: "h2", text: "Ghost bidding" }, { kind: "p", text: "How it works." },
      { kind: "ul", items: ["one", "two"] }, { kind: "h2", text: "The plan" }, { kind: "ul", items: ["three"] }]);
  });
});
