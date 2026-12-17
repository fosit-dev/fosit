// Read a household test (the command line's household-read): an optional locked plan, one of three kinds of data,
// and the answer with its evidence grade (METHODOLOGY §19, §20). With no plan, every result is a direction at most.
import { useEffect, useMemo, useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { IssueList } from "../components/Issues";
import { pretty, todayUtc } from "../lib/dates";
import { downloadText, slug } from "../lib/download";
import { money, num, pct } from "../lib/format";
import { groupHash, shortCode } from "../lib/hash";
import { useLevel } from "../lib/level";
import { EvidenceBadge } from "../read/ReadResults";
import type { Check } from "../read/types";
import { callPython } from "../worker/client";
import { DESIGN_NAMES, HEAD, SEG_HEAD, isHouseholdPlan, otherChangesCheck, planMatch, segmentRows, span, viewRows, type OtherChanges, type PlanMatch } from "./logic";
import type { DataLevel, HouseholdDesign, HouseholdPlan, HouseholdResult, LoadResult } from "./types";

const LEVELS: { id: DataLevel; title: string; text: string; files: { key: string; label: string; cols: string; optional?: boolean }[] }[] = [
  { id: "summary", title: "Counts for each group", text: "One row for each group. The vendor counts the households and the buyers.",
    files: [{ key: "summary", label: "Summary file", cols: "group, households, buyers; optional: segment, revenue, reached_households, reached_buyers" }] },
  { id: "households", title: "One row for each household", text: "Each household with its group and what it bought. FOSIT counts.",
    files: [{ key: "households", label: "Household file", cols: "household_id, group, and orders or buyer or revenue; optional: segment, reached" }] },
  { id: "logs", title: "Exposure and purchase logs", text: "The raw logs. FOSIT matches purchases to households with an ad or a ghost ad.",
    files: [{ key: "exposures", label: "Exposure log", cols: "household_id, date, type (ad or ghost)" }, { key: "purchases", label: "Purchase log", cols: "household_id, date; optional: revenue" },
      { key: "assignment", label: "Assignment file", cols: "household_id, group; every household in the test", optional: true }] },
];

const TONE = { positive: "ok", negative: "warn", no_detectable_lift: "neutral", inconclusive: "neutral" } as const;

export function HouseholdReadTab({ initialPlan, design: firstDesign }: { initialPlan: HouseholdPlan | null; design: HouseholdDesign }) {
  const { level } = useLevel();
  const [plan, setPlan] = useState<HouseholdPlan | null>(initialPlan);
  const [planName, setPlanName] = useState(initialPlan ? "the plan you just locked" : "");
  const [planError, setPlanError] = useState<string | null>(null);
  const [anchor, setAnchor] = useState(initialPlan?.hash.value ?? "");
  const [match, setMatch] = useState<PlanMatch | null>(null);
  const [design, setDesign] = useState<HouseholdDesign>(firstDesign);            // used only with no plan
  const [controlPct, setControlPct] = useState<number | null>(null);
  const [dataLevel, setDataLevel] = useState<DataLevel>("summary");
  const [files, setFiles] = useState<Record<string, { name: string; text: string }>>({});
  const [window_, setWindow] = useState({ start: "", ads_end: "", end: "" });   // the logs, with no plan
  const [loaded, setLoaded] = useState<LoadResult | null>(null);
  const [spend, setSpend] = useState<number | null>(null);
  const [attributed, setAttributed] = useState<number | null>(null);
  const [other, setOther] = useState<OtherChanges>({ answer: "unanswered", note: "" });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<HouseholdResult | null>(null);

  const c = plan?.commitment ?? null;
  useEffect(() => { let live = true; planMatch(plan, anchor).then((m) => { if (live) setMatch(m); }); return () => { live = false; }; }, [plan, anchor]);
  const reset = () => { setResult(null); setError(null); setOther({ answer: "unanswered", note: "" }); };
  const spec = LEVELS.find((l) => l.id === dataLevel)!;
  const haveFiles = spec.files.every((x) => x.optional || files[x.key]);
  const win = c ? { start: c.dates.test_start, end: c.dates.cooldown_end, ads_end: c.dates.test_end } : { start: window_.start || null, end: window_.end || null, ads_end: window_.ads_end || null };

  const loadPlan = async (file: File) => {
    try {
      const p = JSON.parse(await file.text());
      if (p?.commitment && p.commitment.design?.unit !== "household") throw new Error("This plan is a test with markets. Read it on the Read results screen.");
      if (!isHouseholdPlan(p)) throw new Error("This doesn't look like a FOSIT plan file (*.fosit-plan.json).");
      setPlan(p); setPlanName(file.name); setPlanError(null); setAnchor(""); setLoaded(null); reset();
    } catch (e) { setPlanError(e instanceof Error ? e.message : String(e)); }
  };

  const choose = async (key: string, file: File | undefined) => {
    if (!file) return;
    const text = new TextDecoder().decode(await file.arrayBuffer()).replace(/^﻿/, "");
    setFiles((prev) => ({ ...prev, [key]: { name: file.name, text } }));
    setLoaded(null); reset();
  };

  /** Check the data, then read the test. The data stays in the engine of this page; nothing is sent. */
  const run = async () => {
    reset();
    setBusy("Checking the data…");
    try {
      const payload = Object.fromEntries(spec.files.map((x) => [x.key, files[x.key]?.text ?? null]));
      const info = await callPython<LoadResult>("household_load", { level: dataLevel, files: payload, window: dataLevel === "logs" ? win : null });
      setLoaded(info);
      if (!info.ok) return;
      setBusy("Reading the test…");
      const m = await planMatch(plan, anchor);
      setMatch(m);
      const out = await callPython<HouseholdResult>("household_read", {
        commitment: c, options: { design: c ? null : design, control_share: c || controlPct == null ? null : controlPct / 100, spend, attributed, today: todayUtc(), plan_ok: m.plan_ok },
      });
      if (!out.ok) setError(`FOSIT cannot read this test: ${(out.errors ?? []).join(" ")}`);
      else setResult(out);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); }
  };

  const checks: Check[] = useMemo(() => (result && match ? [match.check, ...result.checks, otherChangesCheck(other)] : []), [result, match, other]);
  const a = result?.summary;
  // An early read has no grade to give. The engine names it "Too early to tell"; it is never shown as "Only noise" (§19).
  const showGrade = !!result && (!result.interim || (result.evidence?.why_none === "early" && a?.evidence.label !== "Only noise"));
  const title = c?.test_name || "Household test";
  const cur = c?.currency ?? "USD";
  const key = result ? String(result.decision_level) : "";
  const m = result?.money;
  const miv = m?.intervals[key] ?? {};

  return (
    <>
      <section className="card">
        <h2>1 · The locked plan</h2>
        <div className="row">
          <label className="btn btn-primary">Choose plan file (.fosit-plan.json)
            <input type="file" accept=".json,application/json" className="sr-only" data-testid="household-plan-file" onChange={(e) => { const x = e.target.files?.[0]; if (x) void loadPlan(x); e.target.value = ""; }} />
          </label>
          {plan && <button type="button" className="btn-ghost" onClick={() => { setPlan(null); setPlanName(""); setAnchor(""); reset(); }}>Read with no plan</button>}
        </div>
        {planError && <div className="callout err" role="alert">{planError}</div>}
        {!plan && (
          <>
            <div className="callout warn" style={{ marginTop: 14 }} data-testid="no-plan">
              <strong>No plan was locked before this test.</strong> FOSIT can still read the data. Every result is then a direction at most. It is not proof.
            </div>
            <div className="grid-2">
              <div className="field"><label htmlFor="hr-design">The kind of test</label>
                <select id="hr-design" value={design} onChange={(e) => { setDesign(e.target.value as HouseholdDesign); reset(); }}>
                  <option value="household_holdout">{DESIGN_NAMES.household_holdout}</option><option value="ghost_bidding">{DESIGN_NAMES.ghost_bidding}</option>
                </select></div>
              <div className="field"><label htmlFor="hr-share">Share of households that was to get no ads (%) <span className="hint">(optional)</span></label>
                <input id="hr-share" type="number" min={1} max={99} value={controlPct ?? ""} onChange={(e) => { setControlPct(e.target.value ? Number(e.target.value) : null); reset(); }} />
                <span className="hint">FOSIT uses it to check that the split is the planned one.</span></div>
            </div>
          </>
        )}
        {plan && c && (
          <div style={{ marginTop: 14 }}>
            <p><strong>{c.test_name}</strong>{c.advertiser_label ? ` · ${c.advertiser_label}` : ""} <span className="muted small">({planName})</span></p>
            <p className="small">{DESIGN_NAMES[c.design.type]} · {pct(c.design.control_share, 0)} of households get no ads · ads {pretty(c.dates.test_start)} – {pretty(c.dates.test_end)}, purchases count to {pretty(c.dates.cooldown_end)}</p>
            <div className="field" style={{ marginTop: 10 }}>
              <label htmlFor="hr-anchor">Paste the fingerprint from your pre-launch email<InfoTip term="planMatch" /></label>
              <input id="hr-anchor" type="text" value={anchor} onChange={(e) => { setAnchor(e.target.value); setResult(null); }} placeholder="64 characters (spaces are fine)" spellCheck={false} />
              {plan === initialPlan && <span className="hint">Filled in from the plan you just locked. When you come back after the test, load the plan file and paste the fingerprint from your email.</span>}
            </div>
            <p className="small">This file's fingerprint: <code>{groupHash(plan.hash.value)}</code> (short code {shortCode(plan.hash.value)})</p>
            {match && match.check.status !== "pass" && <div className={`callout ${match.check.status === "fail" ? "err" : "warn"} small`}>{match.check.detail}</div>}
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="hr-data">
        <h2 id="hr-data">2 · Your data</h2>
        <div className="choice-grid" role="group" aria-label="Kind of data">
          {LEVELS.map((l) => (
            <button key={l.id} type="button" className="choice" aria-pressed={dataLevel === l.id} onClick={() => { setDataLevel(l.id); setLoaded(null); reset(); }}>
              <strong>{l.title}</strong><span className="muted small">{l.text}</span>
            </button>
          ))}
        </div>
        <div className="grid-2" style={{ marginTop: 14 }}>
          {spec.files.map((x) => (
            <div key={x.key}>
              <h3 style={{ marginBottom: 4 }}>{x.label}{x.optional ? <span className="hint"> (optional)</span> : null}</h3>
              <p className="small muted" style={{ marginTop: 0 }}>Columns: {x.cols}.</p>
              <label className="btn">Choose file
                <input type="file" accept=".csv,text/csv" className="sr-only" data-testid={`household-${x.key}`} disabled={!!busy} onChange={(e) => { void choose(x.key, e.target.files?.[0]); e.target.value = ""; }} />
              </label>
              {files[x.key] && <span className="small" style={{ marginLeft: 8 }}>{files[x.key].name}</span>}
            </div>
          ))}
        </div>
        {dataLevel === "logs" && !c && (
          <div className="grid-3" style={{ marginTop: 14 }}>
            {([["start", "First day of the ads"], ["ads_end", "Last day of the ads"], ["end", "Last day that purchases count"]] as const).map(([k, label]) => (
              <div className="field" key={k}><label htmlFor={`hr-${k}`}>{label}</label>
                <input id={`hr-${k}`} type="date" value={window_[k]} onChange={(e) => { setWindow({ ...window_, [k]: e.target.value }); reset(); }} /></div>
            ))}
          </div>
        )}
        <h3>Money <span className="hint">(optional)</span></h3>
        <div className="grid-2">
          <div className="field"><label htmlFor="hr-spend">What the ads cost during the test ({cur})</label>
            <input id="hr-spend" type="number" min={0} value={spend ?? ""} onChange={(e) => { setSpend(e.target.value ? Number(e.target.value) : null); reset(); }} />
            <span className="hint">The media cost, or the commission that you paid. FOSIT then shows the cost of one extra buyer.</span></div>
          <div className="field"><label htmlFor="hr-attr">Buyers that the vendor's report credits to the ads</label>
            <input id="hr-attr" type="number" min={0} value={attributed ?? ""} onChange={(e) => { setAttributed(e.target.value ? Number(e.target.value) : null); reset(); }} />
            <span className="hint">FOSIT compares this count with the extra buyers that the test finds.</span></div>
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn-primary" disabled={!haveFiles || !!busy} onClick={run}>Read the test</button>
          {busy && <span className="muted small" aria-live="polite">⏳ {busy}</span>}
        </div>
        {loaded && <div style={{ marginTop: 10 }}><IssueList issues={loaded.issues}
          ok={loaded.ok && loaded.counts ? Object.entries(loaded.counts).map(([v, g]) => `${v === "reached" ? "Households with an ad opportunity" : "All households"}: ${num(g!.test.households)} with ads, ${num(g!.control.households)} in control`) : []} /></div>}
        {error && <div className="callout err" role="alert">{error}</div>}
      </section>

      {result && a && (
        <>
          {match?.plan_ok === false && <p className="watermark">NOT THE PRE-REGISTERED ANALYSIS</p>}
          <section className="card" aria-labelledby="hr-checks">
            <h2 id="hr-checks">3 · Honesty checks</h2>
            {level === "brief" && <p>{checks.filter((ch) => ch.status === "pass").length} of {checks.length} checks passed.{checks.some((ch) => ch.status !== "pass") ? " Read these:" : ""}</p>}
            <div className="check-tiles">
              {checks.filter((ch) => level !== "brief" || ch.status !== "pass").map((ch) => (
                <div key={ch.id} className={`check-tile ${ch.status}`}>
                  <strong>{ch.status === "pass" ? "✓" : ch.status === "warn" ? "!" : "✕"} {ch.title}</strong>
                  <span className="small">{ch.detail}</span>
                </div>
              ))}
            </div>
            <fieldset style={{ border: 0, padding: 0, marginTop: 16 }}>
              <legend style={{ fontWeight: 600 }}>Besides the ads, did the vendor treat the two groups differently? (targeting, bids, frequency limits, another campaign)</legend>
              <label className="check"><input type="radio" name="hh-other" checked={other.answer === "none"} onChange={() => setOther({ answer: "none", note: "" })} /><span>No, the two groups were treated the same</span></label>
              <label className="check"><input type="radio" name="hh-other" checked={other.answer === "changed"} onChange={() => setOther({ ...other, answer: "changed" })} /><span>Yes, something differed</span></label>
              {other.answer === "changed" && <input type="text" aria-label="What differed" placeholder="What differed? (goes into the report)" value={other.note} onChange={(e) => setOther({ ...other, note: e.target.value })} />}
            </fieldset>
          </section>

          <section className="card" aria-labelledby="hr-answer" data-testid="household-answer">
            <h2 id="hr-answer">The answer</h2>
            {!plan && <div className="callout warn">No plan was locked before this test. This result is a direction at most. Do not show it as proof.</div>}
            <div className="answer-row">
              <div>
                <span className={`verdict verdict-${a.evidence.capped || a.evidence.grade !== "firm" ? "neutral" : TONE[a.verdict]}`}>{a.pill}</span>{" "}
                {showGrade && <EvidenceBadge ev={a.evidence} />}
                <div className="head">{a.headline}</div>
                <p className="muted" style={{ margin: "4px 0" }}>{a.detail}</p>
                {showGrade && !a.detail.includes(a.evidence.sentence) && (a.evidence.grade !== "firm" || level !== "brief") && (
                  <p className={`small grade-say grade-say-${a.evidence.grade}`} style={{ margin: "4px 0" }}>{a.evidence.sentence}</p>
                )}
                {a.action && <div className="todo"><strong>What to do:</strong> {a.action}</div>}
              </div>
            </div>
            {a.notes.length > 0 && <ul className="plain-list small">{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          </section>

          {level !== "brief" && (
            <section className="card" aria-labelledby="hr-numbers">
              <h2 id="hr-numbers">The numbers ({pct(result.decision_level, 0)} ranges)</h2>
              <p className="small muted">{DESIGN_NAMES[result.design]} · data: {result.data_level}{result.window.start && result.window.end ? ` · ${result.window.start} to ${result.window.end}` : ""}</p>
              <div className="table-wrap"><table>
                <thead><tr>{HEAD.map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
                <tbody>{viewRows(result).map((row) => <tr key={row[0]}>{row.map((x, i) => <td key={i}>{x}</td>)}</tr>)}</tbody>
              </table></div>
              {m && (m.icpa != null || m.iroas != null || m.incremental_share != null) && (
                <div className="table-wrap" style={{ marginTop: 12 }}><table>
                  <thead><tr><th>Money</th><th>Estimate</th><th>Range</th></tr></thead>
                  <tbody>
                    {m.icpa != null && <tr><td>Cost of one extra buyer</td><td>{money(m.icpa, cur, 2)}</td><td>{span(miv.icpa, (x) => money(x, cur, 2))}</td></tr>}
                    {m.iroas != null && <tr><td>Extra revenue for each 1 {cur} of cost</td><td>{m.iroas.toFixed(2)}</td><td>{span(miv.iroas, (x) => (x == null ? "–" : x.toFixed(2)))}</td></tr>}
                    {m.break_even_margin != null && <tr><td>Share of each sale that you must keep to break even</td><td>{pct(m.break_even_margin, 0)}</td><td>{span(miv.break_even_margin, (x) => pct(x, 0))}</td></tr>}
                    {m.incremental_share != null && <tr><td>Extra buyers as a share of the vendor's count</td><td>{pct(m.incremental_share, 0)}</td><td>{span(miv.incremental_share, (x) => pct(x, 0))}</td></tr>}
                  </tbody>
                </table></div>
              )}
              {result.segments.length > 0 && (
                <>
                  <h3>Segments</h3>
                  <div className="table-wrap"><table>
                    <thead><tr>{SEG_HEAD.map((h) => <th key={h}>{h}</th>)}</tr></thead>
                    <tbody>{segmentRows(result).map((row) => <tr key={row[0]}>{row.map((x, i) => <td key={i}>{x}</td>)}</tr>)}</tbody>
                  </table></div>
                </>
              )}
            </section>
          )}

          <section className="card">
            <h2>Export</h2>
            <p className="small muted">The report is one HTML file. It works offline and sends no data.</p>
            <div className="row">
              <button className="btn-primary" data-testid="household-report" onClick={async () => downloadText(await callPython<string>("household_html", { result: { ...result, checks }, commitment: c, title }), `${slug(title)}-report.html`, "text/html")}>Download report (HTML)</button>
              <button onClick={() => downloadText(result.csv, `${slug(title)}-results.csv`, "text/csv")}>Results (CSV)</button>
              <button onClick={() => downloadText(JSON.stringify({ ...result, checks }, null, 1), `${slug(title)}-results.json`)}>Results (JSON)</button>
            </div>
          </section>
        </>
      )}
    </>
  );
}
