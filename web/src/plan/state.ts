import type { Issue } from "../components/Issues";
import { usualByShare, type Change, type DesignResult, type FindResult, type Kpi, type LockedPlan } from "../lib/plan";
import { nextMonday, todayUtc } from "../lib/dates";
import { defaultLabel, designInfo, isDefaultLabel } from "../lib/words";

export type GeoRow = { geo_id: string; name: string; share: number };
export type Summary = {
  first_date: string; last_date: string; days: number; weeks: number; geos: number;
  kpis: Kpi[]; totals: Record<string, number>; daily_totals: number[]; chart_kpi: Kpi;
};

export type LoadedData = {
  source: "upload" | "sample" | "orders";
  fileName: string;
  sha256: string;
  rows: number;
  summary: Summary;
  geos: GeoRow[];
  issues: Issue[];
  mappingName?: string;
  mappingSha256?: string;
};

export type Template = "two_vendor" | "single" | "custom" | "national_holdout" | "vendor_split" | "crossover";

export type PlanState = {
  template: Template;
  adsBeforeTest: "off" | "always_on" | "some" | null;   // national holdout only (METHODOLOGY.md §13.1)
  nCells: number;
  /** METHODOLOGY.md §21, geo cells only: what the test changes in its markets. "launch": the ads run there only. */
  change: Change;
  /** How the person gives the usual spend (the spend during the test with no test): one amount for all markets,
   *  shared out by share of sales; one amount for each group of markets (asked at the lock step); or not at all. */
  usualMode: "national" | "sets" | "none";
  usualNational: number | null;
  usualBySet: (number | null)[];      // index = market-set index of the chosen design
  maxDropPct: number | null;          // cut, pause: the largest drop in sales that the business accepts, in percent
  labels: string[];
  totalBudget: number;
  split: number[];              // percent per cell
  currency: string;
  testName: string;
  advertiserLabel: string;
  primaryKpi: Kpi;
  decisionBasis: "target_icpa" | "breakeven_iroas" | "planned_mde";
  targetIcpa: number | null;
  breakevenIroas: number | null;
  geoUnit: "cbsa" | "state" | "custom";
  data: LoadedData | null;
  excluded: Record<string, string>;
  shareMin: number;
  shareMax: number;
  durations: number[];          // test lengths (days) to compare
  cooldown: number;
  testStart: string;
  preWeeks: number;
  permutations: "moving_block" | "iid";
  fitPeriod: "auto" | "day" | "week";   // how the search judges twin fit (METHODOLOGY.md §9.3)
  lingering: "short" | "long";          // crossover: how long the ads keep working after they stop (§14.4)
  seed: number;
  result: FindResult | null;
  resultKey: string;            // inputs the result was computed from; stale if they change
  chosen: number | null;
  duration: number;             // the test length the user picked
  coinFlip: number[] | null;
  confirmed: boolean[];
  datesFinal: boolean;
  includeDiagnostics: boolean;
  locked: LockedPlan | null;
};

export const DURATION_OPTIONS = [21, 28, 42, 56];

const randomSeed = () => crypto.getRandomValues(new Uint32Array(1))[0] % 2_000_000_000;

export function initialState(): PlanState {
  return {
    template: "two_vendor",
    adsBeforeTest: null,
    nCells: 2,
    change: "launch",
    usualMode: "national",
    usualNational: null,
    usualBySet: [],
    maxDropPct: null,
    labels: ["Vendor A", "Vendor B"],
    totalBudget: 100000,
    split: [50, 50],
    currency: "USD",
    testName: "",
    advertiserLabel: "",
    primaryKpi: "orders",
    decisionBasis: "planned_mde",
    targetIcpa: null,
    breakevenIroas: null,
    geoUnit: "cbsa",
    data: null,
    excluded: {},
    shareMin: 0.03,
    shareMax: 0.15,
    durations: [21, 28, 42, 56],
    cooldown: 7,
    testStart: nextMonday(todayUtc(), 14),
    preWeeks: 26,
    permutations: "moving_block",
    fitPeriod: "auto",
    lingering: "short",
    seed: randomSeed(),
    result: null,
    resultKey: "",
    chosen: null,
    duration: 28,
    coinFlip: null,
    confirmed: [false, false],
    datesFinal: false,
    includeDiagnostics: true,
    locked: null,
  };
}

/** What the wizard opens with when the interview ("Find your test") starts a test with markets. `name`: the test's
 *  name in the interview, shown as a note on the first step. */
export type PlanPreset = { template: Template; change: Change; adsBeforeTest?: "off" | "always_on" | "some"; name: string };

export function presetState(preset?: PlanPreset | null): PlanState {
  const s = initialState();
  if (!preset) return s;
  const next = { ...s, ...withTemplate(s, preset.template, designInfo(preset.template).cells) };
  return { ...next, change: isCells(next) ? preset.change : "launch",
    adsBeforeTest: isHoldout(next) ? preset.adsBeforeTest ?? null : null };
}

/** Names typed by the person stay; names that FOSIT made up follow the test type ("Vendor A", "Campaign"). */
const labelsFor = (s: PlanState, n: number, template: Template, keep = true) =>
  Array.from({ length: n }, (_, i) => (keep && s.labels[i] && !isDefaultLabel(s.labels[i]) ? s.labels[i] : defaultLabel(template, i)));

export function withCells(s: PlanState, n: number, template: Template = s.template): Partial<PlanState> {
  const even = Math.floor(100 / n);
  const split = Array.from({ length: n }, (_, i) => (i === n - 1 ? 100 - even * (n - 1) : even));
  return { nCells: n, labels: labelsFor(s, n, template), split, confirmed: Array(n).fill(false), coinFlip: null };
}

/** METHODOLOGY.md §13: one campaign everywhere except a holdout, or (§13.7) vendors splitting every market that isn't held out. */
export const isHoldout = (s: Pick<PlanState, "template">) => s.template === "national_holdout" || s.template === "vendor_split";
export const isOneCampaign = (s: Pick<PlanState, "template">) => s.template === "national_holdout";

type Kind = "cells" | "campaign" | "split" | "crossover";
const kindOf = (t: Template): Kind =>
  t === "national_holdout" ? "campaign" : t === "vendor_split" ? "split" : t === "crossover" ? "crossover" : "cells";
const SHARES: Record<Kind, { shareMin: number; shareMax: number }> = {
  cells: { shareMin: 0.03, shareMax: 0.15 },       // each cell's share
  campaign: { shareMin: 0.10, shareMax: 0.20 },    // the holdout's share
  split: { shareMin: 0.15, shareMax: 0.25 },       // the holdout's share
  crossover: { shareMin: 0.03, shareMax: 0.15 },   // unused: the halves are always about 50/50
};

/** METHODOLOGY.md §14: two halves of the country take turns having the ads, for small advertisers. */
export const isCrossover = (s: Pick<PlanState, "template">) => s.template === "crossover";
/** Designs that measure one campaign (named "Campaign"), not cells per vendor. */
export const isCampaign = (s: Pick<PlanState, "template">) => s.template === "national_holdout" || s.template === "crossover";

/** Crossover block length, washout and the test lengths offered, by how long the ads keep working (§14.4). */
export const crossoverSetup = (lingering: PlanState["lingering"]) =>
  lingering === "long"
    ? { blockDays: 28, washoutDays: 5, halfLife: 7, durations: [28 * 6, 28 * 8] }
    : { blockDays: 14, washoutDays: 3, halfLife: 3, durations: [14 * 8, 14 * 12] };

/** The crossover test lengths this history can size. Replaying a test on past sales needs at least as much history as the
 * test is long (§14.4), so a 32-week test needs 32 weeks of sales. If none fits, the shortest stays (the planner says why). */
export function sizableCrossoverDurations(lingering: PlanState["lingering"], historyDays?: number): { durations: number[]; dropped: number[] } {
  const all = crossoverSetup(lingering).durations;
  if (!historyDays) return { durations: all, dropped: [] };
  const fits = all.filter((d) => d <= historyDays);
  const durations = fits.length ? fits : [all[0]];
  return { durations, dropped: all.filter((d) => !durations.includes(d)) };
}

/** Switching design kind changes what the share sliders bound (each cell vs. the holdout) and resets the names. */
export function withTemplate(s: PlanState, template: Template, cells: number): Partial<PlanState> {
  const kind = kindOf(template);
  const changed = kind !== kindOf(s.template);
  return {
    template,
    ...withCells(s, cells, template),
    ...(changed ? { labels: labelsFor(s, cells, template, false), ...SHARES[kind] } : {}),
    ...(changed && kind === "cells" ? { adsBeforeTest: null } : {}),
    ...(kind !== "cells" ? { change: "launch" as const } : {}),      // §21: only a test in a few markets can change the spend
    ...(changed && kind === "crossover"
      ? { durations: sizableCrossoverDurations(s.lingering, s.data?.summary.days).durations, duration: crossoverSetup(s.lingering).durations[0], cooldown: 0 }
      : changed && kindOf(s.template) === "crossover" ? { durations: [21, 28, 42, 56], duration: 28, cooldown: 7 } : {}),
  };
}

/** Test types where the ads run in a few markets (geo cells): the only ones that can change the spend (§21). */
export const isCells = (s: Pick<PlanState, "template">) => kindOf(s.template) === "cells";
/** What the test changes; "launch" for every test type but geo cells. */
export const changeOf = (s: Pick<PlanState, "template" | "change">): Change => (isCells(s) ? s.change : "launch");

/** §21.2: the usual spend of each market set of a design, as the plan will lock it; null when the person gave none. */
export function usualSpendBySet(s: PlanState, d: Pick<DesignResult, "cells" | "shares">): (number | null)[] | null {
  if (changeOf(s) === "launch") return null;
  if (s.usualMode === "national") return s.usualNational && s.usualNational > 0 ? usualByShare(s.usualNational, d.shares) : null;
  if (s.usualMode === "sets") return d.cells.map((_, i) => s.usualBySet[i] ?? null);
  return null;
}

export const budgets = (s: PlanState) => s.split.map((p) => Math.round((s.totalBudget * p) / 100 * 100) / 100);

/** Planned pre-period in days: as requested, capped by the history available. */
export const preDays = (s: PlanState) => Math.min(s.preWeeks * 7, s.data?.summary.days ?? s.preWeeks * 7);

/** Anything that changes the market search makes old results stale. */
export const searchKey = (s: PlanState) =>
  JSON.stringify([s.data?.sha256, s.geoUnit, s.template === "crossover" ? `crossover-${s.lingering}` : isHoldout(s), s.nCells, s.primaryKpi, s.excluded, s.shareMin, s.shareMax,
    s.durations, s.cooldown, preDays(s), s.permutations, s.fitPeriod, s.seed]);

export const STEPS = ["Goal", "Your test", "Sales data", "Markets", "Timing", "Find markets", "Lock & share"] as const;
