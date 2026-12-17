import { useEffect, useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { APP_VERSION } from "../config";
import { coreManifest } from "../lib/core";
import { addDays, pretty } from "../lib/dates";
import { downloadBlob, downloadText, slug } from "../lib/download";
import { useLevel } from "../lib/level";
import { callPython } from "../worker/client";
import { money, pct, weeks } from "../lib/format";
import { groupHash, sha256Hex, shortCode } from "../lib/hash";
import { CHANGE_BUDGET, CHANGE_NAMES, NO_LIMIT_NOTE, NO_USUAL_NOTE, buildCommitment, isLowerSpend, lockPlan, randomSchedule, scheduleRows, type LockedPlan } from "../lib/plan";
import { readLink } from "../embed";
import { ShareBar, Timeline, WhyNote, type TimelinePart } from "../components/Visuals";
import { tech, type Segment } from "../lib/words";
import { budgets, changeOf, crossoverSetup, isCrossover, isHoldout, isOneCampaign, preDays, searchKey, usualSpendBySet, type PlanState } from "./state";
import { curveFor, detectableIcpa } from "./StepFind";

type Props = { s: PlanState; set: (p: Partial<PlanState>) => void; onRead?: (plan: LockedPlan) => void };

const MAPPING_NAMES = {
  cbsa: "Census 2020 ZCTA-county + OMB July 2023 CBSA delineation (FOSIT geo_data)",
  state: "Census 2020 ZCTA-county relationship, by state (FOSIT geo_data)",
};

/** Fair coin flip using the browser's cryptographic random number generator. */
function shuffle(n: number): number[] {
  const order = Array.from({ length: n }, (_, i) => i);
  for (let i = n - 1; i > 0; i--) {
    const j = crypto.getRandomValues(new Uint32Array(1))[0] % (i + 1);
    [order[i], order[j]] = [order[j], order[i]];
  }
  return order;
}

type Season = { index: number | null; holiday: boolean; notable: boolean; last_year: string[] | null; note: string | null };

export function StepLock({ s, set, onRead }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const { level } = useLevel();
  // A search result belongs to the settings it was run with. After a change to them (test type, markets, sizes,
  // dates) its designs must not be locked: the plan would mix one search with another plan's settings. A plan that
  // is already locked stays on screen until it is unlocked.
  const stale = !!s.result && s.resultKey !== searchKey(s) && !s.locked;
  const d = !stale && s.result && s.chosen != null ? s.result.designs[s.chosen] : null;
  // Is the test in a different season from the last 4 weeks of sales, which the money figures use (METHODOLOGY §10.2)?
  const [season, setSeason] = useState<Season | null>(null);
  const designType = isCrossover(s) ? "crossover" : isHoldout(s) ? "national_holdout" : "geo_cells";
  const hasDesign = d != null;
  const donorScale = s.result?.donor_scale ?? null;      // the twin the plan will lock (METHODOLOGY §4.6)
  useEffect(() => {
    let live = true;
    setSeason(null);
    if (hasDesign && s.testStart) {
      callPython<Season>("season_check", { test_start: s.testStart, test_days: s.duration, kpi: s.primaryKpi, design: designType, donor_scale: donorScale })
        .then((x) => { if (live) setSeason(x); }).catch(() => undefined);
    }
    return () => { live = false; };
  }, [hasDesign, s.testStart, s.duration, s.primaryKpi, designType, donorScale]);
  if (stale) return <section className="card"><p>Your settings changed after the market search. Run the search again in the previous step, then lock the plan.</p></section>;
  if (!d || !s.data) return <section className="card"><p>Choose a design in the previous step first.</p></section>;
  const b = budgets(s);
  const order = s.coinFlip ?? d.cells.map((_, i) => i);
  const setFor = (cell: number) => order.indexOf(cell);
  const names = Object.fromEntries(s.data.geos.map((g) => [g.geo_id, g.name]));
  const ready = s.confirmed.every(Boolean) && s.datesFinal;
  const testEnd = addDays(s.testStart, s.duration - 1);
  const holdout = isHoldout(s);
  const one = isOneCampaign(s);
  const cross = isCrossover(s);
  const xs = crossoverSetup(s.lingering);
  const many = d.cells.length > 1;
  // METHODOLOGY §21: a test that changes the spend. The control markets keep their usual ads.
  const change = changeOf(s);
  const changed = change !== "launch";
  const usual = usualSpendBySet(s, d);                    // by market set; null = the person gave none
  const hasUsual = !!usual?.some((u) => u != null && u > 0);
  const maxDrop = isLowerSpend(change) && s.maxDropPct ? s.maxDropPct / 100 : null;
  const rest = Number.isFinite(d.control_share) ? d.control_share : Math.max(0, 1 - d.shares.reduce((a, x) => a + x, 0));
  // The picture of the plan: each name with the group of markets that it has now (after the coin, if flipped).
  const segments: Segment[] = cross
    ? [{ label: "Half A", share: d.shares[0], n: d.cells[0].length, role: "half" }, { label: "Half B", share: rest, n: d.control.length, role: "half" }]
    : [...s.labels.map((l, k): Segment => ({ label: l, share: d.shares[setFor(k)], n: d.cells[setFor(k)].length, role: "ads" })),
       { label: one ? "No ads" : holdout ? "No CTV" : changed ? "Usual ads" : "No test ads", share: rest, n: d.control.length, role: "none" }];
  const readFrom = addDays(testEnd, (cross ? 0 : s.cooldown) + 1);
  const parts: TimelinePart[] = [
    { kind: "history", t: "Past sales", from: addDays(s.testStart, -preDays(s)), to: addDays(s.testStart, -1), say: "FOSIT learns from these weeks." },
    { kind: "ads", t: cross ? "Test: halves take turns" : changed ? "The change runs" : "Ads run", from: s.testStart, to: testEnd, say: weeks(s.duration) },
    ...(!cross && s.cooldown > 0 ? [{ kind: "cool" as const, t: "Cooldown", from: addDays(testEnd, 1), to: addDays(testEnd, s.cooldown), say: changed ? "The change is over. FOSIT counts late effects." : "No test ads. FOSIT counts late orders." }] : []),
  ];

  const lock = async () => {
    setError(null);
    try {
      const core = await coreManifest();       // the engine this page was built with, or an error that asks for a reload
      const data = s.data!;
      const mappingName = s.geoUnit === "custom" ? data.mappingName ?? "Custom market IDs as provided (no ZIP mapping file)" : MAPPING_NAMES[s.geoUnit];
      const mappingSha = s.geoUnit === "custom"
        ? data.mappingSha256 ?? (await sha256Hex(data.geos.map((g) => g.geo_id).sort().join("\n")))
        : core.geo_mapping_sha256;
      const commitment = buildCommitment({
        testName: s.testName, advertiserLabel: s.advertiserLabel, currency: s.currency,
        geoUnit: s.geoUnit, mappingName, mappingSha256: mappingSha,
        primaryKpi: s.primaryKpi, secondaryKpis: data.summary.kpis.filter((k) => k !== s.primaryKpi),
        labels: s.labels.map((l) => l.trim()), budgets: b,
        testStart: s.testStart, testDays: s.duration, cooldownDays: s.cooldown, preDays: preDays(s),
        design: d, designRank: s.chosen! + 1, candidatesSearched: s.result!.funnel.generated, fitPeriod: s.result!.fit_period,
        donorScale: s.result!.donor_scale,
        designType: cross
          ? { type: "crossover", block_days: xs.blockDays, washout_days: xs.washoutDays, schedule: randomSchedule(s.duration / xs.blockDays), planning_half_life: xs.halfLife }
          : holdout ? { type: "national_holdout", ads_before_test: s.adsBeforeTest === "always_on" ? "always_on" : "off" } : { type: "geo_cells" },
        excluded: s.excluded, permutations: s.permutations, alpha: 0.1, seed: s.seed,
        decisionBasis: s.decisionBasis, targetIcpa: s.targetIcpa ?? undefined, breakevenIroas: s.breakevenIroas ?? undefined,
        coinFlip: s.coinFlip,
        ...(changed ? { intervention: { type: change, usualBySet: usual, maxDrop } } : {}),
        plannedMde: d.cells.map((_, i) => curveFor(d, i, s.duration)?.mde ?? null),
        dataFingerprint: { kpi_history_sha256: data.sha256, rows: data.rows, geos: data.summary.geos, first_date: data.summary.first_date, last_date: data.summary.last_date },
        toolVersion: APP_VERSION, coreSha256: core.sha256, createdAt: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
      });
      const appendix = {
        note: "Design diagnostics. Not part of the fingerprint; safe to delete before sharing.",
        design: { fit: d.fit, shares: d.shares, balance: d.balance, balance_score: d.balance_score, share_in_test: d.share_in_test,
          ...(s.result!.too_large?.markets.length ? { too_large: s.result!.too_large } : {}),
          ...(holdout ? { holdout_share: d.control_share } : {}) },
        ...(season?.note ? { season: { index: season.index, holiday: season.holiday, notable: season.notable, last_year: season.last_year } } : {}),
        mde: commitment.cells.map((cell, k) => {
          const cv = curveFor(d, setFor(k), s.duration);
          return { label: cell.label, test_days: s.duration, mde: cv?.mde ?? null, mde_range: cv?.mde_range ?? null, history_short: !!cv?.history_short, detectable_icpa: detectableIcpa(cv, cell.budget), windows: cv?.windows ?? 0, false_positive_rate: cv?.false_positive_rate ?? null,
            baseline_test_total: cv?.baseline_test_total ?? null, points: cv?.points ?? [] };
        }),
        search_settings: s.result!.settings,
      };
      set({ locked: await lockPlan(commitment, appendix) });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const fileBase = s.locked ? `${slug(s.testName)}-${shortCode(s.locked.hash.value).toLowerCase()}` : "";
  const planForDownload = (p: LockedPlan): LockedPlan => (s.includeDiagnostics ? p : { ...p, appendix: undefined });
  const rows = s.locked ? scheduleRows(s.locked.commitment) : [];
  const scheduleText = rows.map((r) => `  ${pretty(r.start)} – ${pretty(r.end)}: ads in half ${r.on} only`).join("\n");
  const email = s.locked && cross
    ? `Subject: Locked test plan: ${s.testName} (fingerprint ${shortCode(s.locked.hash.value)})\n\n` +
      `Hi all,\n\nAttached is the locked plan for "${s.testName}" (PDF, JSON and an interactive HTML page). The country is split into two halves (lists in the plan) that take turns having the ads, on this schedule:\n\n${scheduleText}\n\n` +
      `Plan fingerprint (SHA-256):\n${s.locked.hash.value}\n\nPlease confirm you can switch the ads between the halves on exactly these dates. When we read the results, this fingerprint is checked to show the plan wasn't changed.\n\nAfter the last block ends (${pretty(testEnd)}), read the results here: ${readLink()}\n`
    : s.locked
    ? `Subject: Locked test plan: ${s.testName} (fingerprint ${shortCode(s.locked.hash.value)})\n\n` +
      (holdout && !one
        ? `Hi all,\n\nAttached is the locked plan for "${s.testName}" (PDF, JSON and an interactive HTML page). Ads run ${pretty(s.testStart)} to ${pretty(testEnd)}, each vendor only in the markets listed for its cell. The ${d.control.length} held-out markets must get no CTV from anyone until ${pretty(addDays(testEnd, s.cooldown))}.\n\n` +
          `Plan fingerprint (SHA-256):\n${s.locked.hash.value}\n\nPlease confirm you can target exactly your cell's markets. When we read the results, this fingerprint is checked to show the plan wasn't changed.\n\nAfter the cooldown ends (${pretty(addDays(testEnd, s.cooldown))}), read the results here: ${readLink()}\n`
        : holdout
        ? `Hi all,\n\nAttached is the locked plan for "${s.testName}" (PDF, JSON and an interactive HTML page). From ${pretty(s.testStart)} to ${pretty(addDays(testEnd, s.cooldown))} the campaign runs everywhere except the ${d.control.length} held-out markets listed in the plan, which must get no ads at all.\n\n` +
          `Plan fingerprint (SHA-256):\n${s.locked.hash.value}\n\nPlease confirm you can keep every held-out market dark for those dates. When we read the results, this fingerprint is checked to show the plan wasn't changed.\n\nAfter the cooldown ends (${pretty(addDays(testEnd, s.cooldown))}), read the results here: ${readLink()}\n`
        : changed
        ? `Hi all,\n\nAttached is the locked plan for "${s.testName}" (PDF, JSON and an interactive HTML page). The change (${CHANGE_NAMES[change]}) runs ${pretty(s.testStart)} to ${pretty(testEnd)}, only in the markets listed; the control markets keep their usual ads, with no change until ${pretty(addDays(testEnd, s.cooldown))}.\n\n` +
          `Plan fingerprint (SHA-256):\n${s.locked.hash.value}\n\nPlease confirm you can target exactly your markets. When we read the results, this fingerprint is checked to show the plan wasn't changed.\n\nAfter the cooldown ends (${pretty(addDays(testEnd, s.cooldown))}), read the results here: ${readLink()}\n`
        : `Hi all,\n\nAttached is the locked plan for "${s.testName}" (PDF, JSON and an interactive HTML page). Ads run ${pretty(s.testStart)} to ${pretty(testEnd)} in the markets listed for each cell; control markets get no test ads.\n\n` +
          `Plan fingerprint (SHA-256):\n${s.locked.hash.value}\n\nPlease confirm you can target exactly your cell's markets. When we read the results, this fingerprint is checked to show the plan wasn't changed.\n\nAfter the cooldown ends (${pretty(addDays(testEnd, s.cooldown))}), read the results here: ${readLink()}\n`)
    : "";

  if (s.locked) {
    const h = s.locked.hash.value;
    return (
      <section className="card">
        <h2>🔒 Plan locked</h2>
        <p>Plan fingerprint<InfoTip term="hash" />, short code <span className="short-code">{shortCode(h)}</span></p>
        <div className="hash" data-testid="plan-hash">{groupHash(h)}</div>
        {level !== "full" && <p className="tiny">FOSIT made this code from the plan. If one detail of the plan changes, the code changes. So the code in your email proves that the plan came first.</p>}
        <h3 style={{ marginTop: 16 }}>What happens next</h3>
        <ol className="nextsteps">
          <li><strong>Today:</strong> send the files below and the fingerprint to the advertiser and every vendor.</li>
          <li><strong>Before {pretty(s.testStart)}:</strong> {cross ? "each vendor sets up the two halves and the dates on which the ads move." : holdout ? "each vendor sets up its markets and blocks the held-out markets." : changed ? "each vendor sets up the change in its markets. Nothing changes in the control markets." : "each vendor sets up its markets."}</li>
          <li><strong>{pretty(s.testStart)} to {pretty(testEnd)}:</strong> {changed ? "the change runs. The control markets keep their usual ads." : "the ads run."} Do not change the plan.</li>
          <li><strong>From {pretty(readFrom)}:</strong> come back with your sales file and the plan file. FOSIT reads the results.</li>
        </ol>
        {rows.length > 0 && (
          <div className="table-wrap" style={{ marginTop: 16 }}>
            <table aria-label="Crossover schedule">
              <thead><tr><th>Block</th><th>Dates</th><th>Ads run in</th></tr></thead>
              <tbody>{rows.map((r) => <tr key={r.block}><td>{r.block}</td><td>{pretty(r.start)} – {pretty(r.end)}</td><td>Half {r.on} only</td></tr>)}</tbody>
            </table>
            <p className="small muted">Drawn at random when you locked the plan, each half on in half the blocks. Half A = {d.cells[0].length} markets, half B = {d.control.length} markets (lists in the PDF).</p>
          </div>
        )}
        <div className="callout ok" style={{ marginTop: 16 }}>
          <strong>Now email the PDF, the JSON, the interactive plan and this fingerprint to the advertiser and every vendor, before {pretty(s.testStart)}.</strong>{" "}
          That email is your proof the plan was set in advance. FOSIT has no server, so it can't be your witness, and that's on purpose.
        </div>
        <label className="check"><input type="checkbox" checked={s.includeDiagnostics} onChange={(e) => set({ includeDiagnostics: e.target.checked })} />
          <span>{tech(level, "Include the planning details. They show each group's share of your sales.", "Include design diagnostics (shows your share of sales per cell).")} They're not part of the fingerprint, so you can leave them out of the vendors' copies.</span></label>
        <div className="row">
          <button className="btn-primary" onClick={async () => {
            const { planPdf } = await import("../lib/pdf"); // jsPDF is large: load it only when needed
            downloadBlob(planPdf(planForDownload(s.locked!), names, s.includeDiagnostics, readLink()), `${fileBase}.pdf`);
          }}>Download plan PDF</button>
          <button onClick={() => downloadText(JSON.stringify(planForDownload(s.locked!), null, 2), `${fileBase}.fosit-plan.json`)}>Download plan JSON</button>
          <button data-testid="plan-html" onClick={async () => {
            const html = await callPython<string>("plan_html", { plan: planForDownload(s.locked!), names, read_url: readLink(), level });
            downloadText(html, `${fileBase}.html`, "text/html");
          }}>Download interactive plan (HTML)</button>
          <button onClick={async () => { try { await navigator.clipboard.writeText(email); setCopied(true); } catch { setCopied(false); } }}>{copied ? "✓ Copied" : "Copy email text"}</button>
        </div>
        <details><summary>Email text</summary><pre className="small" style={{ whiteSpace: "pre-wrap" }}>{email}</pre></details>
        <div className="callout" style={{ marginTop: 16 }}>
          <strong>When the test is over</strong>, come back to <a href={readLink()} target="_top">{readLink()}</a> (it's in the email and the PDF too),
          load the plan JSON, and FOSIT reads the results.
          {onRead && <div style={{ marginTop: 8 }}><button onClick={() => onRead(s.locked!)}>Go to Read results with this plan →</button></div>}
        </div>
        <p className="small muted" style={{ marginTop: 16 }}>Need to change something? Go back and edit. Locking again creates a new plan with a new fingerprint; mention the old one in your email.</p>
        <button className="link-btn small" onClick={() => set({ locked: null })}>Unlock and edit</button>
      </section>
    );
  }

  return (
    <section className="card">
      <h2>Lock & share</h2>
      {level !== "brief" && <WhyNote>Check the plan. When you lock it, FOSIT makes a code from it. Everyone gets the code before the test starts, so nobody can change the plan later.</WhyNote>}
      <ShareBar segments={segments} />
      <Timeline parts={parts} readFrom={readFrom} />
      <div className="table-wrap" style={{ marginTop: 12 }}>
        <table>
          <thead><tr><th>{cross || one || !many ? "Campaign" : tech(level, "Vendor", "Cell")}</th><th>{changed ? "Planned change in spend" : "Budget"}</th>{changed && hasUsual && <th>Usual spend</th>}<th>Markets</th><th>{tech(level, "Share of your sales", "Share of sales")}</th><th>{tech(level, isLowerSpend(change) ? "Smallest drop in sales the test can see" : changed ? "Smallest change in sales the test can see" : "Smallest rise in sales the test can see", "Detectable lift")}</th></tr></thead>
          <tbody>
            {s.labels.map((l, k) => {
              const set_ = setFor(k);
              return (
                <tr key={k}><td>{l}</td><td>{money(b[k], s.currency)}</td>{changed && hasUsual && <td>{money(usual?.[set_] ?? null, s.currency)}</td>}<td>{d.cells[set_].length}{many ? ` (market set ${set_ + 1})` : ""}</td><td>{pct(d.shares[set_])}</td><td>{pct(curveFor(d, set_, s.duration)?.mde)}</td></tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {changed && (
        <div className="callout" data-testid="change-summary">
          <strong>What changes:</strong> {CHANGE_NAMES[change]}. The control markets keep their usual ads.
          <span className="small"> The planned change in spend is {CHANGE_BUDGET[change]}.</span>
          {maxDrop != null && <div className="small">Largest drop in sales that the business accepts: {pct(maxDrop)}</div>}
        </div>
      )}
      {changed && s.usualMode === "sets" && (
        <fieldset className="field">
          <legend style={{ fontWeight: 600 }}>Usual spend of each group of test markets, during the test dates with no test ({s.currency})</legend>
          <div className="grid-2">
            {s.labels.map((l, k) => {
              const set_ = setFor(k);
              return (
                <div key={k}>
                  <label htmlFor={`usual-${k}`} className="small">{l}{many ? ` (market set ${set_ + 1})` : ""}</label>
                  <input id={`usual-${k}`} type="number" min={0} step={100} value={s.usualBySet[set_] ?? ""}
                    onChange={(e) => { const next = d.cells.map((_, i) => s.usualBySet[i] ?? null); next[set_] = e.target.value ? Math.max(0, Number(e.target.value)) : null; set({ usualBySet: next }); }} />
                </div>
              );
            })}
          </div>
          <span className="hint">The amount stays with the group of markets when a coin flip moves the group to another name.</span>
        </fieldset>
      )}
      {changed && !hasUsual && <p className="callout warn small">The plan has no usual spend. {NO_USUAL_NOTE}</p>}
      {isLowerSpend(change) && maxDrop == null && <p className="callout warn small">The plan has no limit for the drop in sales. {NO_LIMIT_NOTE}</p>}
      <p className="small muted">{changed ? "The change runs" : "Ads"} {pretty(s.testStart)} – {pretty(testEnd)} ({weeks(s.duration)}), cooldown to {pretty(addDays(testEnd, s.cooldown))}.{" "}
        {cross ? `Halves of ${d.cells[0].length} and ${d.control.length} markets take turns every ${xs.blockDays / 7} weeks. A random draw sets the order when you lock.` : holdout ? `${d.control.length} markets held out (${pct(d.control_share)} of sales), dark until ${pretty(addDays(testEnd, s.cooldown))}.` : changed ? `${d.control.length} control markets keep their usual ads.` : tech(level, `${d.control.length} markets with no test ads.`, `${d.control.length} control markets.`)}{" "}
        {Object.keys(s.excluded).length} left out.</p>
      {season?.note && <p className="callout warn small">{season.note}</p>}

      {d.cells.length > 1 && (
        <div className="callout">
          <strong>🪙 {tech(level, "Let a coin decide which vendor gets which group of markets?", "Let a coin decide which cell gets which market set?")}</strong><InfoTip term="coinFlip" />
          <p className="small" style={{ margin: "4px 0 8px" }}>Then neither vendor can say the other got the better markets.</p>
          <div className="row">
            <button onClick={() => set({ coinFlip: shuffle(d.cells.length) })}>{s.coinFlip ? "Flip again" : "Flip the coin"}</button>
            {s.coinFlip && <button className="btn-ghost" onClick={() => set({ coinFlip: null })}>Undo: assign in order</button>}
            {s.coinFlip && <span className="small">Result: {s.labels.map((l, k) => `${l} → market set ${s.coinFlip!.indexOf(k) + 1}`).join(", ")}</span>}
          </div>
        </div>
      )}

      <h3>Before you lock</h3>
      {s.labels.map((l, k) => (
        <label key={k} className="check">
          <input type="checkbox" checked={s.confirmed[k] ?? false} onChange={(e) => set({ confirmed: s.confirmed.map((c, j) => (j === k ? e.target.checked : c)) })} />
          {cross
            ? <span><strong>{l}</strong>'s vendor(s) confirmed they can switch the ads between the two halves ({d.cells[0].length} and {d.control.length} markets) every {xs.blockDays / 7} weeks, on the dates the plan will list.</span>
            : holdout && !one
            ? <span><strong>{l}</strong>'s vendor confirmed they can target exactly these {d.cells[setFor(k)].length} markets, and nothing in the {d.control.length} held-out markets.</span>
            : holdout
            ? <span><strong>{l}</strong>'s vendor(s) confirmed they can keep all {d.control.length} held-out markets free of ads from {pretty(s.testStart)} to {pretty(addDays(testEnd, s.cooldown))}.</span>
            : changed
            ? <span><strong>{l}</strong>{many ? "" : "'s vendor"} confirmed that the change runs in exactly these {d.cells[setFor(k)].length} markets, and that the ads stay the same in every other market.</span>
            : many
            ? <span><strong>{l}</strong> confirmed that it can target exactly these {d.cells[setFor(k)].length} markets, and no others.</span>
            : <span><strong>{l}</strong>'s vendor confirmed they can target exactly these {d.cells[setFor(k)].length} markets, and no others.</span>}
        </label>
      ))}
      <label className="check">
        <input type="checkbox" checked={s.datesFinal} onChange={(e) => set({ datesFinal: e.target.checked })} />
        <span>Dates and budgets are final.</span>
      </label>
      {error && <div className="callout err">{error}</div>}
      <button className="btn-primary" disabled={!ready} onClick={lock}>Lock plan</button>
      {!ready && <p className="small muted">Tick every box to lock.</p>}
    </section>
  );
}
