// The locked plan: types, construction, hashing and verification.
// Spec: schema/locked_plan.schema.json and docs/PREREGISTRATION.md.

import { canonicalize, type Json } from "./jcs";
import { sha256Hex } from "./hash";
import { addDays, daysBetween } from "./dates";

// ---- results coming back from the Python core (core/fosit/api.py::find_designs) ----

export type PowerCurve = {
  test_days: number;
  pre_days?: number;
  windows: number;
  points: { effect: number; power: number }[];
  mde: number | null;
  /** How far `mde` can move with this few windows: [low, high], high null when the tested lifts do not reach it (§10.1 step 6). */
  mde_range?: [number, number | null] | null;
  false_positive_rate?: number | null;
  calibration_flag?: boolean;
  baseline_daily?: number;
  baseline_test_total?: number;
  /** True when the design could not be sized and the simulation had less history than the plan uses (§10.1): the real test is often far more sensitive. */
  history_short?: boolean;
  note: string;
  money?: { mde_units: number | null; detectable_icpa: number | null; detectable_iroas: number | null };
};

export type DesignResult = {
  cells: string[][];
  control: string[];
  shares: number[];
  control_share: number;
  balance: Record<string, number>;
  balance_score: number;
  fit_screen: number[];
  fit: number[];
  pre_fit?: number[];               // in-sample fit over the whole pre-period, what Read checks (absent before FOSIT 0.2)
  share_in_test: number;
  power: { cells: { cell_index: number; curves: PowerCurve[] }[] } | null;
};

export type FindResult = {
  designs: DesignResult[];
  fit_period?: "day" | "week";      // how the search judged twin fit (§9.3)
  donor_scale?: "cell_level" | null; // the twin the search scored and sized (§4.6); the lock copies it into the plan
  funnel: Record<string, number>;
  /** Geo cells: markets that are too large for any test group, so they never get the test ads (METHODOLOGY §9.2). */
  too_large?: { limit: number; share: number; markets: { geo_id: string; name?: string; share: number }[]; note: string | null } | null;
  best_failing: DesignResult[];
  settings: { selection: Record<string, unknown>; power: Record<string, unknown> };
};

// ---- the plan itself ----

export type Kpi = "orders" | "revenue";

export type Commitment = {
  tool: { name: "FOSIT"; version: string; core_sha256: string };
  created_at: string;
  test_name: string;
  advertiser_label?: string;
  currency: string;
  geo: { unit: "cbsa" | "state" | "custom"; mapping_name: string; mapping_sha256: string };
  kpi: { primary: Kpi; secondary: Kpi[]; aggregation: "daily" | "weekly" };
  dates: { pre_start: string; pre_end: string; test_start: string; test_end: string; cooldown_end: string };
  design?: Design;                  // absent in plans from FOSIT 0.1 (= geo_cells)
  cells: { id: string; label: string; geo_ids: string[]; budget: number }[];
  control: { geo_ids: string[] };
  excluded: { geo_ids: string[]; reasons?: Record<string, string> };
  method: {
    estimator: "ridge_ascm" | "crossover_twfe";
    fixed_effects: boolean;
    lambda_selection: "cv_1se" | "none";
    inference: "conformal" | "randomization";
    permutations: { kind: "moving_block" | "iid" | "balanced_schedules"; n?: number; seed?: number };
    placebo_calibration?: { n: number };   // METHODOLOGY.md §5.6; absent in plans from FOSIT 0.1
    test_statistic: "abs_sum" | "abs_tau";
    alpha: number;
    report_levels: number[];
    head_to_head: "joint_conformal_projection" | "none";
    donor_min_nonzero_share: number;
    donor_scale?: "cell_level";            // METHODOLOGY.md §4.6, geo cells; absent = control markets as they are
    seed: number;
  };
  thresholds: {
    pre_fit_nrmse_max: Record<string, Record<string, number>>;
    pre_fit_period?: "day" | "week";    // METHODOLOGY.md §9.3; absent = day
    leakage_warn_share: number;
    spend_share_tolerance_pp: number;
    min_budget_delivery: number;
    power_target: number;
  };
  decision: {
    primary_metric: "delta_icpa" | "delta_iroas" | "delta_incremental_per_1000" | "cell_lift";
    meaningful_effect_basis: "target_icpa" | "breakeven_iroas" | "planned_mde";
    target_icpa?: number;
    breakeven_iroas?: number;
    planned_mde_lift?: Record<string, number>;
  };
  assignment: {
    method: "stratified_random_search";
    candidates_searched: number;
    design_rank: number;
    label_assignment: "user" | "coin_flip";
    coin_flip_result?: Record<string, string>;
  };
  vendor_targeting_confirmed: { cell_id: string; confirmed: true }[];
  data_fingerprint: { kpi_history_sha256: string; rows: number; geos: number; first_date: string; last_date: string };
};

/** METHODOLOGY.md §13: a national holdout's control is the holdout; its one cell is every other market,
 *  or (§13.7) several cells split those markets between vendors. */
export type Design =
  | { type: "geo_cells" }
  | { type: "national_holdout"; ads_before_test: "off" | "always_on" }
  // §14: half A = the cell's markets, half B = the control list; schedule = which half has the ads in each block
  | { type: "crossover"; block_days: number; washout_days: number; schedule: string; planning_half_life: number };

export const isHoldout = (c: Pick<Commitment, "design">) => c.design?.type === "national_holdout";

/** Geo cells: how the plan uses its control markets when it builds a twin (METHODOLOGY §4.6). The words finish
 *  "... control markets, " in the plan PDF, the report and the Read page. */
export function controlScaleText(c: Pick<Commitment, "method">): string {
  return c.method.donor_scale === "cell_level"
    ? "each scaled to the cell's average sales before the test"
    : "used at their own sales level";
}

/** A crossover plan's assumed half-life of the ads' effect, in days (METHODOLOGY §14.3); null for other designs.
 * Same rule as core/fosit/explain.py::fade_days. Plans locked before the field existed get the app's value for their blocks. */
export function fadeHalfLife(c: Pick<Commitment, "design">): number | null {
  const d = c.design;
  if (d?.type !== "crossover") return null;
  return d.planning_half_life ?? (d.block_days >= 28 ? 7 : 3);
}

/** One sentence on what that assumption means for the result. */
export const fadeSentence = (h: number) =>
  `The test assumes that the ads' effect fades by half within about ${h} days after the ads stop. A longer effect makes the result too low, and the range can miss the true number.`;
export const isCrossoverPlan = (c: Pick<Commitment, "design">) => c.design?.type === "crossover";

/** The crossover schedule as dated blocks, for the lock screen, the email and the PDF. */
export function scheduleRows(c: Commitment): { block: number; start: string; end: string; on: "A" | "B" }[] {
  if (c.design?.type !== "crossover") return [];
  const { block_days: L, schedule } = c.design;
  return schedule.split("").map((on, b) => ({
    block: b + 1, start: addDays(c.dates.test_start, b * L), end: addDays(c.dates.test_start, (b + 1) * L - 1), on: on as "A" | "B",
  }));
}

/** A fair random crossover schedule, each half on in exactly half the blocks (browser crypto; the plan locks it). */
export function randomSchedule(blocks: number): string {
  const order = Array.from({ length: blocks }, (_, i) => i);
  for (let i = blocks - 1; i > 0; i--) {
    const j = crypto.getRandomValues(new Uint32Array(1))[0] % (i + 1);
    [order[i], order[j]] = [order[j], order[i]];
  }
  const aOn = new Set(order.slice(0, blocks / 2));
  return Array.from({ length: blocks }, (_, b) => (aOn.has(b) ? "A" : "B")).join("");
}

export type LockedPlan = {
  fosit_plan_version: "1.0";
  commitment: Commitment;
  hash: { algorithm: "SHA-256"; canonicalization: "RFC8785"; value: string };
  appendix?: Record<string, unknown>;
};

/** Round to a schema-safe decimal (see SCHEMA.md §6: numbers stay within [0.0001, 1e15)). */
export const round = (x: number, digits: number) => {
  const r = Math.round(x * 10 ** digits) / 10 ** digits;
  return Math.abs(r) < 1e-4 && r !== 0 ? 0.0001 * Math.sign(r) : r;
};

export type PlanInputs = {
  testName: string;
  advertiserLabel: string;
  currency: string;
  geoUnit: "cbsa" | "state" | "custom";
  mappingName: string;
  mappingSha256: string;
  primaryKpi: Kpi;
  secondaryKpis: Kpi[];
  labels: string[];                 // index = market-set index in the design
  budgets: number[];                // index = market-set index
  testStart: string;
  testDays: number;
  cooldownDays: number;
  preDays: number;
  design: DesignResult;
  fitPeriod?: "day" | "week";       // from the search; locked so Read judges fit the same way
  donorScale?: "cell_level" | null; // from the search; locked so Read builds the twin the plan was sized with (§4.6)
  designType?: Design;              // default geo_cells
  designRank: number;
  candidatesSearched: number;
  excluded: Record<string, string>;
  permutations: "moving_block" | "iid";
  alpha: number;
  seed: number;
  decisionBasis: "target_icpa" | "breakeven_iroas" | "planned_mde";
  targetIcpa?: number;
  breakevenIroas?: number;
  coinFlip?: number[] | null;       // coinFlip[setIndex] = cell index the set was assigned to
  plannedMde?: (number | null)[];   // index = market-set index; locked so "no detectable lift" can't be redefined later
  dataFingerprint: Commitment["data_fingerprint"];
  toolVersion: string;
  coreSha256: string;
  createdAt: string;
};

const sorted = (xs: string[]) => [...xs].sort();

/** Turn wizard inputs plus the chosen design into the plan's hashed commitment. */
export function buildCommitment(p: PlanInputs): Commitment {
  const n = p.design.cells.length;
  const order = p.coinFlip ?? Array.from({ length: n }, (_, i) => i);
  // cell k receives market set s where order[s] = k
  const cells = Array.from({ length: n }, (_, k) => {
    const s = order.indexOf(k);
    return { id: `cell_${k + 1}`, label: p.labels[k], geo_ids: sorted(p.design.cells[s]), budget: round(p.budgets[k], 2) };
  });
  const kpis: Kpi[] = [p.primaryKpi, ...p.secondaryKpis.filter((k) => k !== p.primaryKpi)];
  const fitByCell: Record<string, Record<string, number>> = {};
  cells.forEach((c, k) => {
    // §9.3: 1.5x the worse of the forecast fit and the in-sample fit Read will recompute, capped at 15%
    const fit = Math.max(p.design.fit[order.indexOf(k)], p.design.pre_fit?.[order.indexOf(k)] ?? 0);
    const limit = round(Math.max(Math.min(1.5 * fit, 0.15), 0.0001), 4);
    fitByCell[c.id] = Object.fromEntries(kpis.map((kpi) => [kpi, limit]));
  });
  const preEnd = addDays(p.testStart, -1);
  const testEnd = addDays(p.testStart, p.testDays - 1);
  const c: Commitment = {
    tool: { name: "FOSIT", version: p.toolVersion, core_sha256: p.coreSha256 },
    created_at: p.createdAt,
    test_name: p.testName.trim(),
    currency: p.currency,
    geo: { unit: p.geoUnit, mapping_name: p.mappingName, mapping_sha256: p.mappingSha256 },
    kpi: { primary: p.primaryKpi, secondary: kpis.slice(1), aggregation: "daily" },
    dates: {
      pre_start: addDays(preEnd, -(p.preDays - 1)),
      pre_end: preEnd,
      test_start: p.testStart,
      test_end: testEnd,
      cooldown_end: addDays(testEnd, p.cooldownDays),
    },
    design: p.designType ?? { type: "geo_cells" },
    cells,
    control: { geo_ids: sorted(p.design.control) },
    excluded: { geo_ids: sorted(Object.keys(p.excluded)), reasons: { ...p.excluded } },
    method: p.designType?.type === "crossover"
      ? {
          estimator: "crossover_twfe",
          fixed_effects: true,
          lambda_selection: "none",
          inference: "randomization",
          permutations: { kind: "balanced_schedules" },
          test_statistic: "abs_tau",
          alpha: p.alpha,
          report_levels: [0.9, 0.95],
          head_to_head: "none",
          donor_min_nonzero_share: 0.5,
          seed: p.seed,
        }
      : {
          estimator: "ridge_ascm",
          fixed_effects: true,
          lambda_selection: "cv_1se",
          inference: "conformal",
          permutations: p.permutations === "iid" ? { kind: "iid", n: 1000, seed: p.seed } : { kind: "moving_block" },
          placebo_calibration: { n: 40 },
          test_statistic: "abs_sum",
          alpha: p.alpha,
          report_levels: [0.9, 0.95],
          head_to_head: "joint_conformal_projection",
          donor_min_nonzero_share: 0.5,
          ...(p.donorScale === "cell_level" && (p.designType?.type ?? "geo_cells") === "geo_cells" ? { donor_scale: "cell_level" as const } : {}),
          seed: p.seed,
        },
    thresholds: {
      pre_fit_nrmse_max: fitByCell,
      ...(p.fitPeriod === "week" ? { pre_fit_period: "week" as const } : {}),
      leakage_warn_share: 0.05,
      spend_share_tolerance_pp: 5,
      min_budget_delivery: 0.9,
      power_target: 0.8,
    },
    decision: {
      primary_metric: n === 1 ? "cell_lift" : p.primaryKpi === "orders" ? "delta_icpa" : "delta_iroas",
      meaningful_effect_basis: p.decisionBasis,
      ...(p.decisionBasis === "target_icpa" && p.targetIcpa ? { target_icpa: round(p.targetIcpa, 2) } : {}),
      ...(p.decisionBasis === "breakeven_iroas" && p.breakevenIroas ? { breakeven_iroas: round(p.breakevenIroas, 4) } : {}),
      ...(p.plannedMde?.some((m) => m)
        ? { planned_mde_lift: Object.fromEntries(cells.flatMap((cell, k) => {
            const m = p.plannedMde![order.indexOf(k)];
            return m ? [[cell.id, round(m, 4)]] : [];
          })) }
        : {}),
    },
    assignment: {
      method: "stratified_random_search",
      candidates_searched: p.candidatesSearched,
      design_rank: p.designRank,
      label_assignment: p.coinFlip ? "coin_flip" : "user",
      ...(p.coinFlip ? { coin_flip_result: Object.fromEntries(p.coinFlip.map((k, s) => [`market_set_${s + 1}`, `cell_${k + 1}`])) } : {}),
    },
    vendor_targeting_confirmed: cells.map((cell) => ({ cell_id: cell.id, confirmed: true as const })),
    data_fingerprint: p.dataFingerprint,
  };
  if (p.advertiserLabel.trim()) c.advertiser_label = p.advertiserLabel.trim();
  if (!Object.keys(p.excluded).length) delete c.excluded.reasons;
  return c;
}

/** Cross-field rules from SCHEMA.md §6. Returns human-readable problems (empty = valid). */
export function validateCommitment(c: Commitment): string[] {
  const problems: string[] = [];
  const d = c.dates;
  if (!(d.pre_start < d.pre_end && d.pre_end < d.test_start && d.test_start <= d.test_end && d.test_end <= d.cooldown_end))
    problems.push("Dates must run pre-period → test → cooldown, in order.");
  const seen = new Map<string, string>();
  const lists: [string, string[]][] = [
    ...c.cells.map((cell) => [cell.label, cell.geo_ids] as [string, string[]]),
    ["control", c.control.geo_ids],
    ["excluded", c.excluded.geo_ids],
  ];
  for (const [name, ids] of lists) {
    if (ids.join("\n") !== sorted(ids).join("\n")) problems.push(`${name}: geo list must be sorted.`);
    for (const g of ids) {
      if (seen.has(g)) problems.push(`Market ${g} is in both ${seen.get(g)} and ${name}.`);
      seen.set(g, name);
    }
  }
  const labels = c.cells.map((x) => x.label.trim());
  if (new Set(labels).size !== labels.length || labels.some((l) => !l)) problems.push("Cell labels must be unique and non-empty.");
  if (c.vendor_targeting_confirmed.length !== c.cells.length) problems.push("Every cell's targeting must be confirmed.");
  if (isHoldout(c) && !c.control.geo_ids.length) problems.push("A national holdout needs held-out markets.");
  if (c.design?.type === "crossover") {
    const x = c.design;
    const days = daysBetween(c.dates.test_start, c.dates.test_end) + 1;
    if (c.cells.length !== 1) problems.push("A crossover has one campaign cell (half A) and a control list (half B).");
    if (x.schedule.length * x.block_days !== days) problems.push("The crossover schedule must cover the test exactly, block by block.");
    if (x.schedule.split("A").length - 1 !== x.schedule.length / 2) problems.push("Each half must have the ads in half the blocks.");
  }
  const walk = (v: unknown, path: string) => {
    if (typeof v === "number" && v !== 0 && !Number.isInteger(v) && (Math.abs(v) < 1e-4 || Math.abs(v) >= 1e15))
      problems.push(`${path}: number out of the hash-safe range.`);
    else if (v && typeof v === "object") Object.entries(v).forEach(([k, x]) => walk(x, `${path}.${k}`));
  };
  walk(c, "commitment");
  return problems;
}

export async function hashCommitment(c: Commitment): Promise<string> {
  return sha256Hex(canonicalize(c as unknown as Json));
}

export async function lockPlan(c: Commitment, appendix?: Record<string, unknown>): Promise<LockedPlan> {
  const problems = validateCommitment(c);
  if (problems.length) throw new Error(problems.join(" "));
  const plan: LockedPlan = {
    fosit_plan_version: "1.0",
    commitment: c,
    hash: { algorithm: "SHA-256", canonicalization: "RFC8785", value: await hashCommitment(c) },
  };
  if (appendix) plan.appendix = appendix;
  return plan;
}

/** Self-consistency check used at read time (PREREGISTRATION.md, "The ritual" step 4). */
export async function verifyPlan(plan: LockedPlan, anchorHash?: string) {
  const recomputed = await hashCommitment(plan.commitment);
  return {
    recomputed,
    selfConsistent: recomputed === plan.hash.value,
    matchesAnchor: anchorHash ? recomputed === anchorHash.replace(/\s+/g, "").toLowerCase() : null,
  };
}
