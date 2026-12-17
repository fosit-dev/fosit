import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { buildCommitment, changeKind, checkPlan, hashCommitment, lockPlan, planOk, usualByShare, validateCommitment, verifyPlan, type DesignResult, type LockedPlan, type PlanInputs } from "../src/lib/plan";

const HERE = dirname(fileURLToPath(import.meta.url));
const fixture: LockedPlan = JSON.parse(readFileSync(join(HERE, "..", "..", "tests", "fixtures", "plan_example.fosit-plan.json"), "utf8"));
// A plan for less spend, built by the command line's build_commitment and hashed by its plan_hash (Python json.dumps
// with sorted keys). `appendix.parity_inputs` holds what went in, before any rounding.
const cutFixture = JSON.parse(readFileSync(join(HERE, "fixtures", "geo_cut_plan.fosit-plan.json"), "utf8")) as LockedPlan & {
  appendix: { parity_inputs: {
    change: "cut"; labels: string[]; budgets: number[]; currency: string; kpi: "orders" | "revenue"; kpis: ("orders" | "revenue")[]; unit: "cbsa";
    test_start: string; weeks: number; cooldown_days: number; pre_days: number;
    design: { cells: string[][]; control: string[]; fit: number[]; pre_fit: number[]; shares: number[] };
    mde: number[]; usual_spend_national: number; max_drop: number; basis: "target_icpa"; target: number; coin: number[]; seed: number;
    candidates: number; rank: number; excluded: Record<string, string>; advertiser: string; name: string; fingerprint: PlanInputs["dataFingerprint"];
  } };
};

const design: DesignResult = {
  cells: [["41740", "12060", "19100"], ["16980", "47900", "38060"]],
  control: ["35620", "31080", "14460"],
  shares: [0.08, 0.081], control_share: 0.8, balance: { share: 0.01 }, balance_score: 0.01,
  fit_screen: [0.05, 0.06], fit: [0.0541, 0.065], share_in_test: 0.161, power: null,
};

const inputs = (over: Partial<PlanInputs> = {}): PlanInputs => ({
  testName: "Test", advertiserLabel: "", currency: "USD", geoUnit: "cbsa", mappingName: "m", mappingSha256: "a".repeat(64),
  primaryKpi: "orders", secondaryKpis: ["revenue"], labels: ["Vendor A", "Vendor B"], budgets: [50000, 50000],
  testStart: "2026-11-30", testDays: 28, cooldownDays: 7, preDays: 175, design, designRank: 1, candidatesSearched: 2000,
  excluded: { "26420": "promo" }, permutations: "moving_block", alpha: 0.1, seed: 7, decisionBasis: "planned_mde",
  coinFlip: null, toolVersion: "0.1.0", coreSha256: "0".repeat(64), createdAt: "2026-11-02T12:00:00Z",
  dataFingerprint: { kpi_history_sha256: "b".repeat(64), rows: 10, geos: 7, first_date: "2026-05-04", last_date: "2026-11-01" },
  ...over,
});

describe("locked plan", () => {
  it("hashes the shared fixture exactly like the documented Python one-liner", async () => {
    expect(await hashCommitment(fixture.commitment)).toBe(fixture.hash.value);
    expect((await verifyPlan(fixture, fixture.hash.value.toUpperCase())).matchesAnchor).toBe(true);
  });

  it("builds a valid, sorted commitment with dates derived from the start date", () => {
    const c = buildCommitment(inputs());
    expect(validateCommitment(c)).toEqual([]);
    expect(c.dates).toEqual({ pre_start: "2026-06-08", pre_end: "2026-11-29", test_start: "2026-11-30", test_end: "2026-12-27", cooldown_end: "2027-01-03" });
    expect(c.cells[0].geo_ids).toEqual(["12060", "19100", "41740"]);
    expect(c.thresholds.pre_fit_nrmse_max.cell_1.orders).toBe(0.0812);
    expect(c.decision.primary_metric).toBe("delta_icpa");
  });

  it("coin flip swaps market sets but keeps labels and budgets with their cells", () => {
    const c = buildCommitment(inputs({ coinFlip: [1, 0], budgets: [60000, 40000] }));
    expect(c.cells[0]).toMatchObject({ label: "Vendor A", budget: 60000, geo_ids: ["16980", "38060", "47900"] });
    const withMde = buildCommitment(inputs({ coinFlip: [1, 0], plannedMde: [0.05, 0.08] }));
    expect(withMde.decision.planned_mde_lift).toEqual({ cell_1: 0.08, cell_2: 0.05 });
    expect(c.assignment.coin_flip_result).toEqual({ market_set_1: "cell_2", market_set_2: "cell_1" });
  });

  it("detects tampering and overlapping markets", async () => {
    const plan = await lockPlan(buildCommitment(inputs()));
    const tampered = structuredClone(plan);
    tampered.commitment.cells[0].geo_ids.push("99999");
    const v = await verifyPlan(tampered, plan.hash.value);
    expect(v.selfConsistent).toBe(false);
    expect(v.matchesAnchor).toBe(false);
    const bad = buildCommitment(inputs({ design: { ...design, control: [...design.control, "41740"] } }));
    expect(validateCommitment(bad).join(" ")).toMatch(/41740/);
  });

  it("an attacker who also recomputes the internal hash is still caught by the anchor", async () => {
    const plan = await lockPlan(buildCommitment(inputs()));
    const forged = structuredClone(plan);
    forged.commitment.dates.test_end = "2027-01-10";
    forged.hash.value = await hashCommitment(forged.commitment);
    const v = await verifyPlan(forged, plan.hash.value);
    expect(v.selfConsistent).toBe(true);
    expect(v.matchesAnchor).toBe(false);
  });
});

// METHODOLOGY §21: a test that changes the spend. Same fields and rounding as the command line (build_commitment).
describe("a plan that changes the spend", () => {
  const iv = (c: ReturnType<typeof buildCommitment>) => (c.design?.type === "geo_cells" ? c.design.intervention : undefined);

  it("writes no field for a launch, so older plans and new launch plans hash the same", () => {
    expect(buildCommitment(inputs()).design).toEqual({ type: "geo_cells" });
    expect(buildCommitment(inputs({ intervention: { type: "launch", usualBySet: [100, 100], maxDrop: 0.05 } })).design).toEqual({ type: "geo_cells" });
  });

  it("locks what changes, the usual spend of each cell and the largest drop", () => {
    const c = buildCommitment(inputs({ intervention: { type: "cut", usualBySet: usualByShare(1_000_000, design.shares), maxDrop: 0.03456 } }));
    expect(iv(c)).toEqual({ type: "cut", usual_spend: { cell_1: 80000, cell_2: 81000 }, max_drop: 0.0346 });
    expect(validateCommitment(c)).toEqual([]);
    expect(changeKind(c)).toBe("cut");
  });

  it("keeps the usual spend with the market set when the coin flip moves it to another cell", () => {
    const c = buildCommitment(inputs({ coinFlip: [1, 0], intervention: { type: "heavy_up", usualBySet: [1234.567, 2000] } }));
    expect(c.cells[0].geo_ids).toEqual(["16980", "38060", "47900"]);          // cell_1 has market set 2
    expect(iv(c)).toEqual({ type: "heavy_up", usual_spend: { cell_1: 2000, cell_2: 1234.57 } });
  });

  it("leaves out a usual spend that the person did not give, and a limit that does not belong", () => {
    expect(iv(buildCommitment(inputs({ intervention: { type: "pause", usualBySet: null } })))).toEqual({ type: "pause" });
    expect(iv(buildCommitment(inputs({ intervention: { type: "other", usualBySet: [null, 0] } })))).toEqual({ type: "other" });
    expect(iv(buildCommitment(inputs({ intervention: { type: "heavy_up", usualBySet: [500, null], maxDrop: 0.05 } })))).toEqual({ type: "heavy_up", usual_spend: { cell_1: 500 } });
  });

  it("is geo cells only: a holdout or a crossover plan never gets the field", () => {
    const c = buildCommitment(inputs({ labels: ["Campaign"], budgets: [50000], design: { ...design, cells: [design.cells[0]], shares: [0.9], fit: [0.05], fit_screen: [0.05] },
      designType: { type: "national_holdout", ads_before_test: "off" }, intervention: { type: "cut", usualBySet: [100] } }));
    expect(c.design).toEqual({ type: "national_holdout", ads_before_test: "off" });
    expect(changeKind(c)).toBe("launch");
  });

  it("rejects a limit outside 0 to 100%, and a usual spend for a cell that the plan does not have", () => {
    const c = buildCommitment(inputs({ intervention: { type: "cut", usualBySet: [100, 100], maxDrop: 0.03 } }));
    const bad = structuredClone(c);
    if (bad.design?.type === "geo_cells") bad.design.intervention = { type: "heavy_up", max_drop: 0.03, usual_spend: { cell_9: 5 } };
    expect(validateCommitment(bad).join(" ")).toMatch(/largest acceptable drop.*cell_9/s);
  });

  it("shares a national usual spend by share of sales, to the cent", () => {
    expect(usualByShare(250000, [0.0812, 0.1])).toEqual([20300, 25000]);
    expect(usualByShare(1000, [0.33333])).toEqual([333.33]);
  });

  // The same plan from the app and from the command line must have the same fingerprint. The fixture is the command
  // line's output; the app builds its commitment from the same inputs, as StepLock does (the usual spend of all
  // markets shared out by share of sales, the coin flip, the limit for the drop).
  it("builds the commitment of the command line, field for field, and hashes it to the same SHA-256", async () => {
    const i = cutFixture.appendix.parity_inputs;
    const c = cutFixture.commitment;
    const built = buildCommitment({
      testName: i.name, advertiserLabel: i.advertiser, currency: i.currency, geoUnit: i.unit, mappingName: c.geo.mapping_name, mappingSha256: c.geo.mapping_sha256,
      primaryKpi: i.kpi, secondaryKpis: i.kpis.filter((k) => k !== i.kpi), labels: i.labels, budgets: i.budgets,
      testStart: i.test_start, testDays: i.weeks * 7, cooldownDays: i.cooldown_days, preDays: i.pre_days,
      design: { ...design, cells: i.design.cells, control: i.design.control, fit: i.design.fit, pre_fit: i.design.pre_fit, shares: i.design.shares },
      intervention: { type: i.change, usualBySet: usualByShare(i.usual_spend_national, i.design.shares), maxDrop: i.max_drop },
      designRank: i.rank, candidatesSearched: i.candidates, excluded: i.excluded, permutations: "moving_block", alpha: 0.1, seed: i.seed,
      decisionBasis: i.basis, targetIcpa: i.target, coinFlip: i.coin, plannedMde: i.mde, dataFingerprint: i.fingerprint,
      toolVersion: c.tool.version, coreSha256: c.tool.core_sha256, createdAt: c.created_at,
    });
    expect(c.design).toEqual({ type: "geo_cells", intervention: { type: "cut", usual_spend: { cell_1: 32440.04, cell_2: 32120.04 }, max_drop: 0.03 } });
    expect(built).toEqual(c);
    expect(validateCommitment(built)).toEqual([]);
    expect(await hashCommitment(c)).toBe(cutFixture.hash.value);          // JCS here, json.dumps there
    expect(await hashCommitment(built)).toBe(cutFixture.hash.value);
  });

  it("changes the fingerprint when what the test changes is different", async () => {
    const a = await hashCommitment(buildCommitment(inputs()));
    const b = await hashCommitment(buildCommitment(inputs({ intervention: { type: "cut", usualBySet: null } })));
    expect(a).not.toBe(b);
  });
});

// The plan check is part of the read: the engine caps every result when the plan does not match (METHODOLOGY §19.1).
// The app decides it before the read, with the rule of the command line (cmd_read).
describe("the plan check that the read gets", () => {
  it("is true for the fingerprint or its short code, false for another one, and null when none was pasted", async () => {
    const plan = await lockPlan(buildCommitment(inputs()));
    const h = plan.hash.value;
    expect(planOk(await checkPlan(plan, h.toUpperCase().replace(/(.{4})/g, "$1 ")))).toBe(true);
    expect(await checkPlan(plan, h.slice(0, 8))).toMatchObject({ matchesAnchor: true, shortOnly: true });
    expect(planOk(await checkPlan(plan, h.slice(0, 8)))).toBe(true);
    expect(planOk(await checkPlan(plan, h.slice(0, 20)))).toBe(true);
    expect(planOk(await checkPlan(plan, "0".repeat(64)))).toBe(false);
    expect(planOk(await checkPlan(plan, "0".repeat(8)))).toBe(false);
    expect(planOk(await checkPlan(plan, ""))).toBeNull();
    expect(planOk(await checkPlan(plan, h.slice(0, 5)))).toBeNull();          // too short to be a fingerprint
  });

  it("is false for a plan file that was edited after it was locked, whatever was pasted", async () => {
    const plan = await lockPlan(buildCommitment(inputs()));
    const edited = structuredClone(plan);
    edited.commitment.dates.test_end = "2026-12-20";
    for (const pasted of ["", plan.hash.value, await hashCommitment(edited.commitment)]) expect(planOk(await checkPlan(edited, pasted))).toBe(false);
  });
});
