import { useEffect, useMemo, useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { IssueList, type Issue } from "../components/Issues";
import { APP_VERSION } from "../config";
import { BUILT_CORE_SHA256 } from "../lib/core";
import { pretty, todayUtc } from "../lib/dates";
import { diffPlans, type Change } from "../lib/diff";
import { downloadBlob, downloadText, slug } from "../lib/download";
import { money, num } from "../lib/format";
import { groupHash, sha256Hex, shortCode } from "../lib/hash";
import { CHANGE_NAMES, changeKind, checkPlan, isHoldout, planOk, type LockedPlan, type PlanCheck } from "../lib/plan";
import { useLevel } from "../lib/level";
import { callPython } from "../worker/client";
import type { Progress } from "../worker/protocol";
import { ReadResults } from "./ReadResults";
import type { Check, ReadResult } from "./types";

type Loaded = { fileName: string; sha256: string; ok: boolean; issues: Issue[]; summary?: Record<string, unknown> | null };
type Verify = PlanCheck;
type Shocks = { answer: "unanswered" | "none" | "changed"; note: string };

async function readFile(file: File): Promise<{ text: string; sha256: string }> {
  const bytes = await file.arrayBuffer();
  return { text: new TextDecoder().decode(bytes), sha256: await sha256Hex(bytes) };
}

const verify = checkPlan;

function planCheck(v: Verify | null, changes: Change[]): Check {
  if (!v) return { id: "plan_match", title: "Plan match", status: "warn", detail: "Load the locked plan." };
  if (!v.selfConsistent) return { id: "plan_match", title: "Plan match", status: "fail", detail: "The plan file was edited after it was locked: its contents no longer match its own fingerprint." };
  if (v.matchesAnchor === false) return { id: "plan_match", title: "Plan match", status: "fail",
    detail: `This plan's fingerprint doesn't match the one you pasted.${changes.length ? ` ${changes.length} field(s) differ from the original.` : " Load the original plan to see what changed."}` };
  if (v.matchesAnchor === null) return { id: "plan_match", title: "Plan match", status: "warn", detail: "Paste the fingerprint from your pre-launch email to complete this check." };
  if (v.shortOnly) return { id: "plan_match", title: "Plan match", status: "warn", detail: "Matches the short code. Paste the full 64-character fingerprint for a check that can't be faked." };
  return { id: "plan_match", title: "Plan match", status: "pass", detail: "The plan is exactly the one fingerprinted before launch." };
}

/** `initialPlan`: the plan just locked in this session (Plan → "Go to Read results"), so nobody has to reload it. */
export function ReadModule({ initialPlan, onHousehold, onLookback }: { initialPlan?: LockedPlan | null; onHousehold?: () => void; onLookback?: () => void } = {}) {
  const [householdPlan, setHouseholdPlan] = useState(false);
  const [plan, setPlan] = useState<LockedPlan | null>(initialPlan ?? null);
  const [planName, setPlanName] = useState(initialPlan ? "the plan you just locked" : "");
  const [fromSession] = useState(!!initialPlan);
  const [planError, setPlanError] = useState<string | null>(null);
  const [anchor, setAnchor] = useState(initialPlan?.hash.value ?? "");
  const [v, setV] = useState<Verify | null>(null);
  const [changes, setChanges] = useState<Change[]>([]);
  const [kpi, setKpi] = useState<Loaded | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [spend, setSpend] = useState<Loaded | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<ReadResult | null>(null);
  const [readOk, setReadOk] = useState<boolean | null>(null);           // the plan_ok that the read on screen was made with
  const [stale, setStale] = useState(false);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [shocks, setShocks] = useState<Shocks>({ answer: "unanswered", note: "" });
  const [isExample, setIsExample] = useState(false);
  const { level } = useLevel();

  useEffect(() => {
    let live = true;
    if (plan) verify(plan, anchor).then((x) => { if (live) setV(x); });
    return () => { live = false; };
  }, [plan, anchor]);

  const reset = () => { setResult(null); setStale(false); setShocks({ answer: "unanswered", note: "" }); setError(null); };

  // The plan check is part of the read: the engine caps every result when the plan does not match. So when the
  // fingerprint changes the check after a read, that read is gone, and the person runs the analysis again.
  useEffect(() => {
    if (result && v && planOk(v) !== readOk) { setResult(null); setStale(true); }
  }, [v, result, readOk]);

  const acceptPlan = (p: LockedPlan, name: string) => {
    // A household-test plan (METHODOLOGY §20) has its own screen: its data are households, not markets.
    const unit = (p?.commitment?.design as { unit?: string } | undefined)?.unit;
    setHouseholdPlan(unit === "household");
    if (unit === "household") throw new Error("This is the plan of a test with households. Read it on the household screen.");
    if (p?.fosit_plan_version !== "1.0" || !p.commitment || !p.hash?.value) throw new Error("This doesn't look like a FOSIT plan file (*.fosit-plan.json).");
    setPlan(p); setPlanName(name); setPlanError(null); setKpi(null); setSpend(null); setChanges([]); reset();
  };

  const loadPlanFile = async (file: File) => {
    try { acceptPlan(JSON.parse(await file.text()), file.name); setIsExample(false); }
    catch (e) { setPlanError(e instanceof Error ? e.message : String(e)); }
  };

  const loadOriginal = async (file: File) => {
    const orig = JSON.parse(await file.text()) as LockedPlan;
    setChanges(diffPlans(orig.commitment, plan!.commitment));
  };

  const loadKpiText = async (text: string, fileName: string, sha256: string, p: LockedPlan = plan!) => {
    setBusy("Checking your sales file…");
    try {
      const out = await callPython<{ ok: boolean; issues: Issue[]; summary: Record<string, unknown>; geos: { geo_id: string; name: string }[] }>(
        "load_history", { csv_text: text, geo_unit: p.commitment.geo.unit });
      setKpi({ fileName, sha256, ok: out.ok, issues: out.issues, summary: out.summary });
      setNames(Object.fromEntries(out.geos.map((g) => [g.geo_id, g.name])));
      reset();
    } finally { setBusy(null); }
  };

  const loadSpendText = async (text: string, fileName: string, sha256: string, p: LockedPlan = plan!) => {
    setBusy("Checking the spend file…");
    try {
      const out = await callPython<{ ok: boolean; issues: Issue[]; summary: Record<string, unknown> | null }>("load_spend", { csv_text: text, commitment: p.commitment });
      setSpend({ fileName, sha256, ok: out.ok, issues: out.issues, summary: out.summary });
      reset();
    } finally { setBusy(null); }
  };

  const EXAMPLES = {
    two_vendor: "Example: two-vendor test (synthetic)",
    national_holdout: "Example: national campaign with a state holdout (synthetic)",
    vendor_split: "Example: two vendors split the country, with a no-CTV group (synthetic)",
    crossover_small: "Example: small advertiser, halves take turns (synthetic)",
  };
  const loadExample = async (name: keyof typeof EXAMPLES) => {
    setBusy("Loading the example…");
    try {
      const base = new URL(`./examples/${name}/`, document.baseURI);
      const get = (f: string) => fetch(new URL(f, base)).then((r) => { if (!r.ok) throw new Error(`${f}: HTTP ${r.status}`); return r.text(); });
      const p = JSON.parse(await get("plan.fosit-plan.json")) as LockedPlan;
      acceptPlan(p, EXAMPLES[name]);
      setIsExample(true);
      setAnchor(p.hash.value);
      const kText = await get("kpi_history.csv");
      const sText = await get("spend_delivery.csv");
      // pass the plan explicitly: React hasn't applied setPlan yet inside this handler
      await loadKpiText(kText, "example kpi_history.csv", await sha256Hex(kText), p);
      await loadSpendText(sText, "example spend_delivery.csv", await sha256Hex(sText), p);
    } catch (e) { setPlanError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); }
  };

  const run = async () => {
    reset();
    setBusy("Running the analysis…");
    try {
      // decide the plan match before the read, from the plan and the fingerprint as they are now
      const now = await verify(plan!, anchor);
      const ok = planOk(now);
      setV(now);
      const out = await callPython<ReadResult>("run_read", { commitment: plan!.commitment, plan_hash: now.recomputed, today: todayUtc(), appendix: plan!.appendix ?? null, plan_ok: ok }, setProgress);
      if (!out.ok) setError((out.errors ?? []).join(" "));
      else { setReadOk(ok); setResult(out); }
    } catch (e) { setError(`The analysis failed: ${e instanceof Error ? e.message : String(e)}`); }
    finally { setBusy(null); setProgress(null); }
  };

  const checks: Check[] = useMemo(() => {
    if (!result) return [];
    const shockCheck: Check = shocks.answer === "none"
      ? { id: "shocks", title: "Other changes", status: "pass", detail: `You confirmed no other channel, promotion, pricing or stock change differed ${plan && isHoldout(plan.commitment) ? "between the held-out markets and the rest" : "across cells or vs. control"}.` }
      : shocks.answer === "changed"
        ? { id: "shocks", title: "Other changes", status: "warn", detail: `You reported a change: ${shocks.note || "(no description)"}` }
        : { id: "shocks", title: "Other changes", status: "warn", detail: "Waiting for your answer below." };
    return [planCheck(v, changes), ...result.checks, shockCheck];
  }, [result, v, changes, shocks, plan]);

  const mismatch = v ? !v.selfConsistent || v.matchesAnchor === false : false;
  const c = plan?.commitment;
  const change = c ? changeKind(c) : "launch";
  const canRun = plan && kpi?.ok && !busy;

  const analysisConfig = async () => {
    const core = await fetch(new URL("./fosit-core.json", document.baseURI)).then((r) => r.json()).catch(() => ({}));
    return {
      fosit_analysis_version: "1.0",
      generated_at: new Date().toISOString(),
      // the engine that ran is the one this page was built with (the worker checks the file it loads)
      tool: { name: "FOSIT", version: APP_VERSION, core_sha256: BUILT_CORE_SHA256 || core.sha256 || null },
      plan,
      plan_check: { recomputed: v?.recomputed, self_consistent: v?.selfConsistent, anchor_provided: anchor.replace(/\s+/g, "") || null, matches_anchor: v?.matchesAnchor, changes },
      inputs: { kpi_history: kpi && { file: kpi.fileName, sha256: kpi.sha256 }, spend_delivery: spend && { file: spend.fileName, sha256: spend.sha256 } },
      read_date: todayUtc(),
      external_shocks: shocks,
      how_to_rerun: "Load this plan and the input files with these SHA-256 fingerprints into the FOSIT version above (or call core/fosit/api.py: load_history, load_spend, run_read). Every analysis setting comes from the plan, so the numbers will be identical.",
    };
  };

  return (
    <div>
      <h1 style={{ fontSize: "1.8rem" }}>Read results</h1>
      <p className="muted">Load the locked plan, your sales through the end of the test, and each vendor's spend. Everything stays in this browser.</p>

      <section className="card">
        <h2>1 · The locked plan</h2>
        <div className="row">
          <label className="btn btn-primary">Choose plan file (.fosit-plan.json)
            <input type="file" accept=".json,application/json" className="sr-only" data-testid="plan-file" onChange={(e) => { const f = e.target.files?.[0]; if (f) loadPlanFile(f); e.target.value = ""; }} />
          </label>
          <button type="button" className="btn-ghost" onClick={() => loadExample("two_vendor")} disabled={!!busy}>Try it with the example (two vendors, synthetic)</button>
          <button type="button" className="btn-ghost" onClick={() => loadExample("national_holdout")} disabled={!!busy}>Try the national-holdout example (synthetic)</button>
          <button type="button" className="btn-ghost" onClick={() => loadExample("vendor_split")} disabled={!!busy}>Try the vendor-split example (synthetic)</button>
          <button type="button" className="btn-ghost" onClick={() => loadExample("crossover_small")} disabled={!!busy}>Try the small-business example (synthetic)</button>
        </div>
        {planError && <div className="callout err">{planError}{householdPlan && onHousehold && <> <button type="button" className="link-btn" onClick={onHousehold}>Open the household screen</button></>}</div>}
        {!plan && (onHousehold || onLookback) && (
          <p className="small muted" style={{ marginBottom: 0 }}>
            {onHousehold && <>A test with households? <button type="button" className="link-btn" onClick={onHousehold}>Read a household test</button>. </>}
            {onLookback && <>No plan, and the campaign already ran in some markets? <button type="button" className="link-btn" onClick={onLookback}>Look back</button>. It gives a direction at most.</>}
          </p>
        )}
        {plan && c && (
          <div style={{ marginTop: 14 }}>
            <p><strong>{c.test_name}</strong>{c.advertiser_label ? ` · ${c.advertiser_label}` : ""} <span className="muted small">({planName})</span></p>
            <p className="small">{c.design?.type === "crossover"
              ? `Halves take turns · ${c.cells[0].label}: half A ${c.cells[0].geo_ids.length} markets, half B ${c.control.geo_ids.length} markets, ${money(c.cells[0].budget, c.currency)} · schedule ${c.design.schedule} (${c.design.block_days / 7}-week blocks)`
              : isHoldout(c) && c.cells.length > 1
              ? `Vendors split the country · ${c.cells.map((x) => `${x.label}: ${x.geo_ids.length} markets, ${money(x.budget, c.currency)}`).join(" · ")} · ${c.control.geo_ids.length} markets held out (no CTV)`
              : isHoldout(c)
              ? `National holdout · ${c.cells[0].label}: ${c.cells[0].geo_ids.length} markets with ads, ${money(c.cells[0].budget, c.currency)} · ${c.control.geo_ids.length} markets held out`
              : change !== "launch"
              ? `What changes: ${CHANGE_NAMES[change]} · ${c.cells.map((x) => `${x.label}: ${x.geo_ids.length} markets, planned change in spend ${money(x.budget, c.currency)}`).join(" · ")} · ${c.control.geo_ids.length} control markets keep their usual ads`
              : `${c.cells.map((x) => `${x.label}: ${x.geo_ids.length} markets, ${money(x.budget, c.currency)}`).join(" · ")} · ${c.control.geo_ids.length} control markets`}</p>
            <p className="small">{change !== "launch" ? "The change runs" : "Ads"} {pretty(c.dates.test_start)} – {pretty(c.dates.test_end)}, cooldown to {pretty(c.dates.cooldown_end)}. Primary goal: {c.kpi.primary}.</p>
            <div className="field" style={{ marginTop: 10 }}>
              <label htmlFor="anchor">Paste the fingerprint from your pre-launch email<InfoTip term="planMatch" /></label>
              <input id="anchor" type="text" value={anchor} onChange={(e) => setAnchor(e.target.value)} placeholder="64 characters (spaces are fine)" spellCheck={false} />
              {isExample && <span className="hint">Filled in for the example. In a real test, paste it from the email you sent before launch.</span>}
              {fromSession && !isExample && <span className="hint">Filled in from the plan you just locked. When you come back after the test, load the plan JSON and paste the fingerprint from your email.</span>}
            </div>
            {v && <p className="small">This file's fingerprint: <code>{groupHash(v.recomputed)}</code> (short code {shortCode(v.recomputed)})</p>}
            {mismatch && (
              <div className="callout err">
                <strong>This isn't the plan that was locked before launch.</strong> Results will be marked "NOT THE PRE-REGISTERED ANALYSIS".
                <div style={{ marginTop: 8 }}>
                  <label className="small">Load the original plan to see exactly what changed:{" "}
                    <input type="file" accept=".json" onChange={(e) => { const f = e.target.files?.[0]; if (f) loadOriginal(f); }} /></label>
                </div>
                {changes.length > 0 && (
                  <ul className="small">{changes.map((ch) => <li key={ch.path}><code>{ch.path}</code>: {ch.before}{ch.before && ch.after ? " → " : ""}{ch.after}</li>)}</ul>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      {plan && (
        <section className="card">
          <h2>2 · Your data</h2>
          <div className="grid-2">
            <div>
              <h3>Sales by market and day</h3>
              <p className="small muted">Same format as for planning, now running through {pretty(c!.dates.cooldown_end)}.</p>
              <label className="btn">Choose sales file
                <input type="file" accept=".csv,text/csv" className="sr-only" data-testid="read-kpi-file" disabled={!!busy}
                  onChange={async (e) => { const f = e.target.files?.[0]; if (f) { const { text, sha256 } = await readFile(f); await loadKpiText(text, f.name, sha256); } e.target.value = ""; }} />
              </label>
              {kpi && <div style={{ marginTop: 10 }}><p className="small">{kpi.fileName}</p><IssueList issues={kpi.issues}
                ok={kpi.ok && kpi.summary ? [`${num(Number(kpi.summary.days))} days, ${String(kpi.summary.first_date)} to ${String(kpi.summary.last_date)}, ${num(Number(kpi.summary.geos))} markets`] : []} /></div>}
            </div>
            <div>
              <h3>Spend & delivery</h3>
              <p className="small muted">{change !== "launch"
                ? "date, cell, geo_id, impressions, spend: the spend in the test markets during the test. Optional, but without it FOSIT cannot work out the change in spend."
                : "date, cell, geo_id, impressions, spend: one file with every vendor's rows. Optional, but without it there's no iCPA, iROAS or leakage check."}</p>
              <label className="btn">Choose spend file
                <input type="file" accept=".csv,text/csv" className="sr-only" data-testid="spend-file" disabled={!!busy}
                  onChange={async (e) => { const f = e.target.files?.[0]; if (f) { const { text, sha256 } = await readFile(f); await loadSpendText(text, f.name, sha256); } e.target.value = ""; }} />
              </label>
              {spend && <div style={{ marginTop: 10 }}><p className="small">{spend.fileName}</p><IssueList issues={spend.issues}
                ok={spend.ok ? c!.cells.map((x) => { const s = (spend.summary as Record<string, { spend: number }> | null)?.[x.id]; return `${x.label}: ${money(s?.spend ?? 0, c!.currency)} spent`; }) : []} /></div>}
            </div>
          </div>
          <div className="row" style={{ marginTop: 16 }}>
            <button className="btn-primary" disabled={!canRun} onClick={run}>Run the analysis</button>
            {busy && <span className="muted small" aria-live="polite">⏳ {busy}{progress ? ` (${progress.done}/${progress.total})` : ""}</span>}
          </div>
          {error && <div className="callout err">{error}</div>}
          {stale && !busy && <div className="callout warn" data-testid="read-stale">The plan check changed after the analysis ran. Run the analysis again: the plan check is part of the result.</div>}
        </section>
      )}

      {result && plan && (
        <>
          {mismatch && <p className="watermark">NOT THE PRE-REGISTERED ANALYSIS</p>}
          <section className="card" aria-labelledby="checks">
            <h2 id="checks">3 · Honesty checks</h2>
            {level === "brief" && <p>{checks.filter((ch) => ch.status === "pass").length} of {checks.length} checks passed.{checks.some((ch) => ch.status !== "pass") ? " Read these:" : ""}</p>}
            <div className="check-tiles">
              {checks.filter((ch) => level !== "brief" || ch.status !== "pass").map((ch) => (
                <div key={ch.id} className={`check-tile ${ch.status}`}>
                  <strong>{ch.status === "pass" ? "✓" : ch.status === "warn" ? "!" : "✕"} {ch.title}
                    {ch.id === "plan_match" && <InfoTip term="planMatch" />}{ch.id === "leakage" && <InfoTip term="leakage" />}{ch.id === "shocks" && <InfoTip term="shocks" />}</strong>
                  <span className="small">{ch.detail}</span>
                </div>
              ))}
            </div>
            <fieldset style={{ border: 0, padding: 0, marginTop: 16 }}>
              <legend style={{ fontWeight: 600 }}>During the test, did anything else change differently {c && isHoldout(c) ? "between the held-out markets and the rest" : "across cells or vs. control"}? (another channel, a promotion, prices, stock-outs)<InfoTip term="shocks" /></legend>
              <label className="check"><input type="radio" name="shocks" checked={shocks.answer === "none"} onChange={() => setShocks({ answer: "none", note: "" })} /><span>No, nothing else changed differently</span></label>
              <label className="check"><input type="radio" name="shocks" checked={shocks.answer === "changed"} onChange={() => setShocks({ ...shocks, answer: "changed" })} /><span>Yes, something changed</span></label>
              {shocks.answer === "changed" && <input type="text" aria-label="What changed" placeholder="What changed, where and when? (goes into the report)" value={shocks.note} onChange={(e) => setShocks({ ...shocks, note: e.target.value })} />}
            </fieldset>
          </section>

          {shocks.answer === "unanswered" ? (
            <p className="callout">Answer the question above to see the results.</p>
          ) : (
            <>
              <ReadResults r={result} plan={plan} names={names} />
              <section className="card">
                <h2>Export</h2>
                <p className="small muted">The interactive report is one HTML file. It works offline and sends no data. Send it to people who did not run the test: it opens at the detail level you chose ({level}), and they can change it.</p>
                <div className="row">
                  <button className="btn-primary" data-testid="report-html" onClick={async () => {
                    const html = await callPython<string>("results_html", { plan, result, names, checks, level, plan_ok: readOk });
                    downloadText(html, `${slug(c!.test_name)}-report.html`, "text/html");
                  }}>Download interactive report (HTML)</button>
                  <button onClick={async () => {
                    const { reportPdf } = await import("../lib/report"); // jsPDF is large: load it only when needed
                    downloadBlob(reportPdf({ plan, result, checks, mismatch, recomputed: v!.recomputed, shocks, names }), `${slug(c!.test_name)}-report.pdf`);
                  }}>Download report (PDF)</button>
                  <button onClick={() => downloadText(result.csv, `${slug(c!.test_name)}-results.csv`, "text/csv")}>Results (CSV)</button>
                  <button onClick={async () => downloadText(JSON.stringify(await analysisConfig(), null, 2), `${slug(c!.test_name)}.fosit-analysis.json`)}>Analysis config (re-run it yourself)</button>
                </div>
              </section>
            </>
          )}
        </>
      )}
    </div>
  );
}
