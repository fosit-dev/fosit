// Shapes of a test with households (core/fosit/audience.py, METHODOLOGY §20), as core/fosit/api.py returns them.
import type { Check, Evidence, EvidenceNote, Interval, Verdict } from "../read/types";

export type HouseholdDesign = "household_holdout" | "ghost_bidding";
export type View = "all" | "reached";
export type Basis = "planned_mde" | "min_lift" | "target_icpa";

/** api.household_size: what the test can see for one control share. mde: the smallest lift for a firm result;
 *  mde_directional: the smallest lift for a direction (§20.4). */
export type Sizing = {
  households: number; control_share: number; baseline_rate: number; test_households: number; control_households: number;
  expected_buyers: { test: number; control: number };
  all: { mde: number | null; mde_directional: number | null; holdout_needs_on_reached?: number | null };
  reached: { mde: number | null; mde_directional: number | null; rate?: number } | null;
  reach?: number | null; too_few_buyers: boolean;
};
export type SizeResult = { chosen: Sizing; table: Sizing[]; baseline_rate: number };

/** The locked part of a household-test plan. The engine builds it (api.household_commitment); the app only hashes it. */
export type HouseholdCommitment = {
  tool: { name: "FOSIT"; version: string; core_sha256: string };
  created_at: string; test_name: string; advertiser_label?: string; currency: string;
  design: { type: HouseholdDesign; unit: "household"; assignment: "random"; control_share: number; primary_view: View };
  kpi: { primary: "buyers"; secondary: string[] };
  dates: { test_start: string; test_end: string; cooldown_end: string };
  segments: string[];
  method: { estimator: string; interval: string; alpha: number; report_levels: number[] };
  decision: { meaningful_effect_basis: Basis; planned_mde_lift?: number; min_lift?: number; target_icpa?: number };
  vendor_blocking_confirmed: true;
  sizing?: { households: number; baseline_rate: number; reach?: number };
};

export type HouseholdPlan = {
  fosit_plan_version: "1.0";
  commitment: HouseholdCommitment;
  hash: { algorithm: "SHA-256"; canonicalization: "RFC8785"; value: string };
  appendix?: { note: string; sizing: SizeResult | null; made_with?: string };
};

export type Arm = { households: number; buyers: number; rate: number; revenue?: number | null };
export type ViewResult = {
  test: Arm; control: Arm; expected?: number; incremental: number; lift: number | null; p_value?: number;
  intervals: Record<string, { rate_diff?: Interval; incremental: Interval; lift: Interval }>;
  revenue?: { incremental: number; basis: string; intervals: Record<string, Interval> } | null;
};
export type SegmentResult = ViewResult & { segment: string; planned: boolean; verdict: Verdict; evidence: Evidence; per_10000: number };

/** api.household_load */
export type LoadResult = {
  ok: boolean; issues: import("../components/Issues").Issue[]; level: DataLevel;
  counts: Partial<Record<View, { test: Arm; control: Arm }>> | null; segments: string[];
};
export type DataLevel = "summary" | "households" | "logs";

/** core/fosit/audience_report.py::answer. pill: the engine's words for the badge. */
export type HouseholdAnswer = { verdict: Verdict; pill: string; headline: string; detail: string; action: string; evidence: EvidenceNote; notes: string[] };

/** api.household_read */
export type HouseholdResult = {
  ok: boolean; errors?: string[]; kind?: "audience"; design: HouseholdDesign; data_level: DataLevel; primary_view: View;
  interim: boolean; read_on?: string; decision_level: number; levels: number[]; control_share: number;
  views: Partial<Record<View, ViewResult>>;
  verdict: Verdict; verdict_reason?: string; meaningful_effect?: number | null; meaningful_basis_kind?: string | null;
  evidence: Evidence; segments: SegmentResult[]; segments_note?: string | null;
  money: { spend?: number | null; attributed?: number | null; icpa?: number | null; iroas?: number | null; break_even_margin?: number | null;
    incremental_share?: number | null; intervals: Record<string, { icpa?: Interval; iroas?: Interval; break_even_margin?: Interval; incremental_share?: Interval }> };
  checks: Check[]; window: { start: string | null; end: string | null }; pre_registered: boolean; csv: string;
  summary?: HouseholdAnswer;
};
