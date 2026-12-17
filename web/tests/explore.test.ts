import { describe, expect, it } from "vitest";
import { EXPECT, answerLabel, isAnswered, nextFirst, nextMore, startFor, startLabel } from "../src/explore/logic";
import type { DesignId, Question } from "../src/explore/types";
import { groupLabels, lookbackChecks, lookbackConfig, lookbackProblems, parseIds, type LookbackForm } from "../src/lookback/logic";
import { presetState } from "../src/plan/state";

const start = (design: DesignId, answers = {}) => startFor({ design, name: "A test" }, answers);

describe("the interview", () => {
  it("asks the first round in order, then the open questions in the engine's order", () => {
    const first = ["decision", "size", "footprint", "ads_now"];
    expect(nextFirst(first, {})).toBe("decision");
    expect(nextFirst(first, { decision: "prove", size: "m" })).toBe("footprint");
    expect(nextFirst(first, { decision: "prove", size: "m", footprint: "national", ads_now: "off" })).toBeNull();
    expect(isAnswered({ data: [] }, "data")).toBe(false);
    const order = ["decision", "size", "vendor_can", "data", "budget"];
    expect(nextMore(order, ["budget", "data", "vendor_can"], [])).toBe("vendor_can");
    expect(nextMore(order, ["budget", "data", "vendor_can"], ["vendor_can", "data"])).toBe("budget");
    expect(nextMore(order, [], [])).toBeNull();
  });

  it("shows an answer in the words of its question", () => {
    const q: Question = { id: "data", ask: "Which data?", multi: true, options: [{ id: "a", label: "Sales by market" }, { id: "b", label: "Household logs" }] };
    expect(answerLabel(q, { data: ["a", "b"] })).toBe("Sales by market; Household logs");
    expect(answerLabel(q, { data: "b" })).toBe("Household logs");
    expect(answerLabel(q, {})).toBe("");
  });

  it("opens the Plan wizard on the test type, and on what the test changes", () => {
    expect(start("geo_cells", { decision: "compare" })).toMatchObject({ screen: "plan", preset: { template: "two_vendor", change: "launch" } });
    expect(start("geo_cells", { decision: "prove" })).toMatchObject({ screen: "plan", preset: { template: "single", change: "launch" } });
    expect(start("geo_heavy_up")).toMatchObject({ screen: "plan", preset: { template: "single", change: "heavy_up" } });
    expect(start("geo_cut")).toMatchObject({ screen: "plan", preset: { template: "single", change: "cut" } });
    expect(start("geo_change")).toMatchObject({ screen: "plan", preset: { template: "single", change: "other" } });
    expect(start("crossover")).toMatchObject({ screen: "plan", preset: { template: "crossover", change: "launch" } });
    expect(start("vendor_split")).toMatchObject({ screen: "plan", preset: { template: "vendor_split" } });
    expect(start("national_holdout", { ads_now: "on_everywhere" })).toMatchObject({ screen: "plan", preset: { template: "national_holdout", adsBeforeTest: "always_on" } });
  });

  it("sends a household test and a look back to their own screens", () => {
    expect(start("household_holdout")).toEqual({ screen: "household", design: "household_holdout" });
    expect(start("ghost_bidding")).toEqual({ screen: "household", design: "ghost_bidding" });
    expect(start("retro")).toEqual({ screen: "lookback" });
    expect(startLabel({ design: "retro", family: "geo" })).toMatch(/Look back/);
    expect(startLabel({ design: "ghost_bidding", family: "household" })).toMatch(/Set up/);
    expect(startLabel({ design: "geo_cut", family: "geo" })).toMatch(/Plan this test/);
  });

  it("never calls a direction a firm result", () => {
    expect(EXPECT.firm.label).toBe("A firm result is possible");
    expect(EXPECT.directional).toEqual({ label: "A direction at most", tone: "warn" });
  });

  it("presets the wizard: only a test in a few markets can change the spend", () => {
    const cut = presetState({ template: "single", change: "cut", name: "Spend less in some markets" });
    expect(cut).toMatchObject({ template: "single", nCells: 1, change: "cut", labels: ["Campaign"] });
    const holdout = presetState({ template: "national_holdout", change: "cut", adsBeforeTest: "always_on", name: "x" });
    expect(holdout).toMatchObject({ template: "national_holdout", change: "launch", adsBeforeTest: "always_on" });
    expect(presetState(null)).toMatchObject({ template: "two_vendor", change: "launch" });
  });
});

describe("look back", () => {
  const group = (ids: string[], label = "Test markets", usualSpend: number | null = null) => ({ label, ids, usualSpend });
  const form = (over: Partial<LookbackForm> = {}): LookbackForm => ({ name: "", unit: "state", groups: [group(["CA", "TX"])], testStart: "2026-09-01",
    testEnd: "2026-09-28", cooldown: 7, kpi: "orders", currency: "USD", change: "launch", maxDropPct: null, excluded: [], ...over });

  it("reads pasted market ids", () => {
    expect(parseIds("CA, TX\nFL;CA\n")).toEqual(["CA", "TX", "FL"]);
    expect(parseIds("geo_id\n35620\n31080\n")).toEqual(["35620", "31080"]);
    expect(parseIds("  ")).toEqual([]);
  });

  it("builds the engine's inputs as the command line does", () => {
    expect(lookbackConfig(form(), "c".repeat(64), "2026-12-01T10:00:00Z")).toEqual({
      cells: [{ label: "Test markets", geo_ids: ["CA", "TX"] }], test_start: "2026-09-01", test_end: "2026-09-28", cooldown_days: 7, control: null,
      excluded: [], kpi: "orders", currency: "USD", unit: "state", name: "Look back", change: "launch", usual_spend: {}, max_drop: null, seed: 0,
      core_sha256: "c".repeat(64), created_at: "2026-12-01T10:00:00Z" });
    const cut = lookbackConfig(form({ change: "cut", maxDropPct: 3, groups: [group(["CA", "TX"], "West", 40000)] }), "c", "t");
    expect(cut).toMatchObject({ change: "cut", usual_spend: { West: 40000 }, max_drop: 0.03 });
    // a limit for the drop belongs to a test that lowers the spend
    expect(lookbackConfig(form({ change: "heavy_up", maxDropPct: 3, groups: [group(["CA"], " ", 10)] }), "c", "t")).toMatchObject({ usual_spend: { "Test markets": 10 }, max_drop: null });
    // a launch has no usual spend to compare with
    expect(lookbackConfig(form({ groups: [group(["CA"], "West", 10)] }), "c", "t")).toMatchObject({ usual_spend: {} });
  });

  it("takes more than one group of markets, as `--group` does on the command line", () => {
    const two = form({ change: "heavy_up", groups: [group(["CA", "TX"], "Vendor A", 5000), group(["FL"], "Vendor B"), group(["NY"], "")] });
    expect(lookbackConfig(two, "c", "t")).toMatchObject({
      cells: [{ label: "Vendor A", geo_ids: ["CA", "TX"] }, { label: "Vendor B", geo_ids: ["FL"] }, { label: "Group 3", geo_ids: ["NY"] }],
      usual_spend: { "Vendor A": 5000 } });
    expect(groupLabels(two.groups)).toEqual(["Vendor A", "Vendor B", "Group 3"]);
    const known = new Set(["CA", "TX", "FL", "NY", "WA", "OR"]);
    expect(lookbackProblems(two, known)).toEqual([]);
    expect(lookbackProblems(form({ groups: [group(["CA"], "A"), group([], "B")] }), known)).toEqual(['"B" has no markets. Add its markets, or remove the group.']);
    expect(lookbackProblems(form({ groups: [group(["CA"], "A"), group(["TX"], "a ")] }), known)).toEqual(["Give each group its own name."]);
    expect(lookbackProblems(form({ groups: [group(["CA", "TX"], "A"), group(["TX"], "B")] }), known)).toEqual(["A market can be in one group only: TX."]);
  });

  it("needs markets with the change, markets without it, and dates in order", () => {
    const known = new Set(["CA", "TX", "FL", "NY"]);
    expect(lookbackProblems(form(), known)).toEqual([]);
    expect(lookbackProblems(form({ groups: [group([])] }), known)[0]).toMatch(/Name the markets/);
    expect(lookbackProblems(form({ groups: [group(["CA", "ZZ"])] }), known).join(" ")).toMatch(/1 of these markets are not in the sales file: ZZ/);
    expect(lookbackProblems(form({ groups: [group([...known])] }), known).join(" ")).toMatch(/must stay without the change/);
    expect(lookbackProblems(form({ testEnd: "2026-08-01" }), known).join(" ")).toMatch(/after the first day/);
  });

  it("never claims a plan match: the first check says that no plan was locked", () => {
    const checks = lookbackChecks("This is a look back.", [{ id: "data", title: "Data", status: "pass", detail: "ok" }], { answer: "unanswered", note: "" });
    expect(checks.map((c) => c.id)).toEqual(["no_plan", "data", "shocks"]);
    expect(checks[0]).toMatchObject({ status: "warn", title: "No locked plan", detail: "This is a look back." });
    expect(checks.some((c) => /plan match/i.test(c.title))).toBe(false);
    expect(checks[2].status).toBe("warn");
    expect(lookbackChecks("n", [], { answer: "none", note: "" })[1].status).toBe("pass");
  });
});
