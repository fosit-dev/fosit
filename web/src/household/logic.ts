// The parts of a household test that need no screen: the inputs as the engine wants them, the plan file, the plan
// check and the words of the tables. Same fields as the command line (skill/fosit/scripts/fosit_cli.py:
// _size_cfg, cmd_household_plan, cmd_household_read), so a plan from the app and one from the command line match.
import { addDays } from "../lib/dates";
import { hashCommitment } from "../lib/plan";
import { num, pct } from "../lib/format";
import { gradeLabel } from "../read/text";
import type { Check, Interval } from "../read/types";
import type { Basis, HouseholdCommitment, HouseholdDesign, HouseholdPlan, HouseholdResult, SizeResult } from "./types";

/** What the person types on the plan screen. Shares are in percent, as people say them. */
export type PlanForm = {
  design: HouseholdDesign; name: string; advertiser: string; currency: string; testStart: string; weeks: number; cooldown: number;
  households: number | null; rateKind: "weekly" | "test"; ratePct: number | null; reachPct: number | null; reachedRatePct: number | null;
  controlPct: number; segments: string; basis: Basis; target: number | null; confirmed: boolean;
};

export const initialForm = (design: HouseholdDesign, testStart: string): PlanForm => ({
  design, name: "", advertiser: "", currency: "USD", testStart, weeks: 4, cooldown: 7, households: null, rateKind: "weekly",
  ratePct: null, reachPct: null, reachedRatePct: null, controlPct: 20, segments: "", basis: "planned_mde", target: null, confirmed: false,
});

const share = (p: number | null) => (p == null ? null : p / 100);

/** The config of api.household_size, or null when the person has not given the households and the buying rate. */
export function sizeConfig(f: PlanForm): Record<string, number | null> | null {
  if (!f.households || !(f.households > 0) || !f.ratePct || !(f.ratePct > 0) || f.ratePct >= 100) return null;
  return {
    households: f.households,
    baseline_rate: f.rateKind === "test" ? share(f.ratePct) : null,
    weekly_rate: f.rateKind === "weekly" ? share(f.ratePct) : null,
    weeks: f.weeks + f.cooldown / 7,                 // purchases count through the cooldown
    reach: f.reachPct ? share(f.reachPct) : null,
    reached_rate: f.reachedRatePct ? share(f.reachedRatePct) : null,
    control_share: f.controlPct / 100,
  };
}

export const planDates = (f: Pick<PlanForm, "testStart" | "weeks" | "cooldown">) => {
  const end = addDays(f.testStart, f.weeks * 7 - 1);
  return { test_start: f.testStart, test_end: end, cooldown_end: addDays(end, f.cooldown) };
};

/** The config of api.household_commitment. The engine rounds the numbers and builds the commitment. */
export function planConfig(f: PlanForm, sizing: SizeResult | null): Record<string, unknown> {
  const d = planDates(f);
  return {
    design: f.design, test_name: f.name.trim(), advertiser_label: f.advertiser.trim() || null, currency: f.currency,
    ...d, control_share: f.controlPct / 100,
    segments: f.segments.split(",").map((x) => x.trim()).filter(Boolean),
    basis: f.basis,
    min_lift: f.basis === "min_lift" && f.target ? f.target / 100 : null,
    target_icpa: f.basis === "target_icpa" ? f.target : null,
    households: f.households, baseline_rate: sizing?.baseline_rate ?? null, reach: f.reachPct ? f.reachPct / 100 : null,
    blocking_confirmed: true,
  };
}

/** What stops the lock, in the order of the screen. */
export function planProblems(f: PlanForm, sizing: SizeResult | null): string[] {
  const p: string[] = [];
  if (!f.name.trim()) p.push("Give the test a name.");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(f.testStart)) p.push("Choose the first day of the ads.");
  if (!(f.controlPct > 0 && f.controlPct < 100)) p.push("The control share must be between 0% and 100%.");
  if (f.basis !== "planned_mde" && !(f.target && f.target > 0)) p.push(f.basis === "min_lift" ? "Enter the smallest lift that matters." : "Enter the most that you can pay for one extra buyer.");
  if (f.basis === "planned_mde" && !sizing) p.push("Give the number of households and the share that buys. Or set the smallest lift that matters.");
  if (!f.confirmed) p.push("Ask the vendor, then tick the box.");
  return p;
}

export async function lockHouseholdPlan(commitment: HouseholdCommitment, sizing: SizeResult | null, madeWith: string): Promise<HouseholdPlan> {
  return {
    fosit_plan_version: "1.0", commitment,
    hash: { algorithm: "SHA-256", canonicalization: "RFC8785", value: await hashCommitment(commitment as unknown as Record<string, unknown>) },
    appendix: { note: "Sizing diagnostics. Not part of the fingerprint; safe to delete before sharing.", sizing, made_with: madeWith },
  };
}

export const isHouseholdPlan = (p: unknown): p is HouseholdPlan => {
  const x = p as HouseholdPlan | null;
  return x?.fosit_plan_version === "1.0" && !!x.commitment && !!x.hash?.value && x.commitment.design?.unit === "household";
};

/** The plan check of a read. plan_ok: false = not the plan from before the test; null = cannot say; true = it is. */
export type PlanMatch = { plan_ok: boolean | null; check: Check };

export async function planMatch(plan: HouseholdPlan | null, fingerprint: string): Promise<PlanMatch> {
  const check = (status: Check["status"], detail: string): Check => ({ id: "plan_match", title: "Plan match", status, detail, blocking: status === "fail" });
  if (!plan) return { plan_ok: null, check: check("warn", "No plan was locked before this test. Every result is a direction at most.") };
  const h = await hashCommitment(plan.commitment as unknown as Record<string, unknown>);
  if (h !== plan.hash.value) return { plan_ok: false, check: check("fail", "The plan file was edited after it was locked. This is NOT THE PRE-REGISTERED ANALYSIS.") };
  const g = fingerprint.replace(/\s+/g, "").toLowerCase();
  if (!g) return { plan_ok: null, check: check("warn", "No fingerprint given. Paste the one from the pre-launch email to prove the plan wasn't changed.") };
  const ok = g.length === 64 ? h === g : h.startsWith(g);
  if (!ok) return { plan_ok: false, check: check("fail", "Does NOT match the pre-launch fingerprint: NOT THE PRE-REGISTERED ANALYSIS.") };
  return { plan_ok: true, check: g.length === 64 ? check("pass", "Exactly the plan fingerprinted before launch.") : check("warn", "Matches the short code only.") };
}

export type OtherChanges = { answer: "unanswered" | "none" | "changed"; note: string };

export function otherChangesCheck(o: OtherChanges): Check {
  const base = { id: "other_changes", title: "Other changes", blocking: false };
  if (o.answer === "none") return { ...base, status: "pass", detail: "Confirmed: the two groups were treated the same in every other way." };
  if (o.answer === "changed") return { ...base, status: "warn", detail: `Reported: ${o.note || "(no description)"}` };
  return { ...base, status: "warn", detail: "Not confirmed. Ask the vendor if the two groups got the same targeting, bids and frequency limits, and if any other campaign treated them differently." };
}

// ---- the words of the tables (core/fosit/audience_report.py: HEAD, SEG_HEAD, _rows, _segment_rows) ----

export const VIEW_NAMES = { all: "All households", reached: "Households with an ad opportunity" } as const;
export const DESIGN_NAMES: Record<HouseholdDesign, string> = { household_holdout: "Household holdout", ghost_bidding: "Ghost bidding" };
export const HEAD = ["Comparison", "Households (ads / control)", "Purchase rate (ads / control)", "Extra buyers", "Range", "Lift", "Range"];
export const SEG_HEAD = ["Segment", "Rate with ads", "Rate without ads", "Extra buyers per 10,000 households", "Lift", "Range", "Evidence"];

export function span(iv: Interval | undefined | null, f: (x: number | null) => string): string {
  if (!iv) return "–";
  const [lo, hi] = iv;
  if (lo == null && hi == null) return "not defined";
  if (hi == null) return `at least ${f(lo)}`;
  if (lo == null) return `up to ${f(hi)}`;
  return `${f(lo)} to ${f(hi)}`;
}

export function viewRows(r: HouseholdResult): string[][] {
  const key = String(r.decision_level);
  return (["all", "reached"] as const).flatMap((name) => {
    const v = r.views[name];
    if (!v) return [];
    const iv = v.intervals[key];
    return [[VIEW_NAMES[name] + (name === r.primary_view ? " (the result)" : ""),
      `${num(v.test.households)} / ${num(v.control.households)}`, `${pct(v.test.rate, 2)} / ${pct(v.control.rate, 2)}`,
      num(v.incremental), span(iv?.incremental, (x) => num(x)), pct(v.lift), span(iv?.lift, (x) => pct(x))]];
  });
}

export function segmentRows(r: HouseholdResult): string[][] {
  const key = String(r.decision_level);
  return r.segments.map((s) => [s.segment + (s.planned ? "" : " (not in the plan)"), pct(s.test.rate, 2), pct(s.control.rate, 2),
    `${s.per_10000 >= 0 ? "+" : "-"}${num(Math.abs(s.per_10000))}`, pct(s.lift), span(s.intervals[key]?.lift, (x) => pct(x)), gradeLabel(s.evidence)]);
}

/** A report's Markdown as blocks, for the plan page on screen. The engine writes only headings, paragraphs and lists. */
export type MdBlock = { kind: "h1" | "h2" | "p"; text: string } | { kind: "ul"; items: string[] };
export function mdBlocks(md: string): MdBlock[] {
  const out: MdBlock[] = [];
  for (const raw of md.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const last = out[out.length - 1];
    if (line.startsWith("## ")) out.push({ kind: "h2", text: line.slice(3) });
    else if (line.startsWith("# ")) out.push({ kind: "h1", text: line.slice(2) });
    else if (line.startsWith("- ")) {
      if (last?.kind === "ul") last.items.push(line.slice(2));
      else out.push({ kind: "ul", items: [line.slice(2)] });
    } else out.push({ kind: "p", text: line });
  }
  return out;
}
