import { useEffect, useState } from "react";
import { Why } from "./Why";
import { PlanWizard } from "./plan/PlanWizard";
import { ReadModule } from "./read/ReadModule";
import { InfoTip } from "./components/InfoTip";
import { CONSULT_SHORT, CONTACT_LABEL, CONTACT_URL, DISCLOSURE, REPO_URL, REVIEW_LABEL, REVIEW_URL, docUrl } from "./config";
import { VersionNote } from "./components/VersionNote";
import { initEngine } from "./worker/client";
import { INITIAL_THEME, OPEN_READ, scrollToTop } from "./embed";
import { ConsultButton } from "./components/Consult";
import type { LockedPlan } from "./lib/plan";
import { LevelProvider, LevelSwitch } from "./lib/level";
import { Explore } from "./explore/Explore";
import type { Start } from "./explore/types";
import { HouseholdModule, type HouseholdDesign } from "./household/HouseholdModule";
import { LookbackModule } from "./lookback/LookbackModule";
import type { PlanPreset } from "./plan/state";

// why -> explore (the interview) -> plan -> read, for a test with markets. A household test (METHODOLOGY §20) and a
// look back (§22) have their own screens; the interview and the Read screen lead to them.
type Screen = "why" | "explore" | "plan" | "read" | "household" | "lookback";
type Theme = "system" | "light" | "dark";

function loadTheme(): Theme {
  if (INITIAL_THEME === "dark" || INITIAL_THEME === "light") return INITIAL_THEME;
  try {
    return (localStorage.getItem("fosit-theme") as Theme) || "system";
  } catch {
    return "system";
  }
}

export function App() {
  const [screen, setScreen] = useState<Screen>(OPEN_READ ? "read" : "why");
  const [lockedPlan, setLockedPlan] = useState<LockedPlan | null>(null);
  const [sample, setSample] = useState(false);
  const [preset, setPreset] = useState<PlanPreset | null>(null);        // from the interview: the test type to plan
  const [planKey, setPlanKey] = useState(0);
  const [household, setHousehold] = useState<{ design: HouseholdDesign; tab: "plan" | "read" }>({ design: "household_holdout", tab: "plan" });
  const [theme, setTheme] = useState<Theme>(loadTheme);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "system") root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("fosit-theme", theme);
    } catch {
      /* private mode: theme just isn't remembered */
    }
  }, [theme]);

  // Load the Python engine (about 28 MB) when the person first touches the tool, not on every page view.
  // A visitor who only reads the page, and a search engine that renders it, should not pay for it.
  // It then loads in the background while they answer the first questions. A #read link loads it at once.
  useEffect(() => {
    const events = ["pointerdown", "keydown", "touchstart"] as const;
    const start = () => {
      events.forEach((e) => window.removeEventListener(e, start));
      initEngine().catch(() => undefined);
    };
    if (OPEN_READ) start();
    else events.forEach((e) => window.addEventListener(e, start, { passive: true }));
    return () => events.forEach((e) => window.removeEventListener(e, start));
  }, []);

  const go = (s: Screen, withSample = false) => {
    setSample(withSample);
    if (s === "plan") setPreset(null);
    setScreen(s);
    scrollToTop();
  };
  /** Start the test that the interview recommends. */
  const start = (to: Start) => {
    if (to.screen === "plan") {
      setSample(false);
      setPreset(to.preset);
      setPlanKey((k) => k + 1);
      setScreen("plan");
      scrollToTop();
    } else if (to.screen === "household") {
      setHousehold({ design: to.design, tab: "plan" });
      go("household");
    } else go("lookback");
  };
  const readHousehold = () => {
    setHousehold((h) => ({ ...h, tab: "read" }));
    go("household");
  };
  const readPlan = (p: LockedPlan) => {
    setLockedPlan(p);
    go("read");
  };

  return (
    <LevelProvider>
      <a className="sr-only" href="#main">Skip to content</a>
      <div className="banner" role="note">
        <div className="banner-inner">
          <span aria-hidden>🔒</span>
          <strong>Your data never leaves this browser.</strong>
          <InfoTip term="privacy" />
        </div>
      </div>
      <header className="topbar">
        <div className="topbar-inner">
          <button className="brand" onClick={() => go("why")} aria-label="FOSIT home">
            <span className="brand-mark" aria-hidden>
              <svg width="18" height="18" viewBox="0 0 32 32"><path d="M6 23l6-8 5 4 9-11" stroke="white" strokeWidth="3.5" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </span>
            <span>FOSIT <small>Free Open-Source Incrementality Tool</small></span>
          </button>
          <div className="row">
            <button className="btn-ghost small" onClick={() => go("explore")} aria-current={screen === "explore" ? "page" : undefined}>Find your test</button>
            <button className={`btn-ghost small ${screen === "plan" ? "" : ""}`} onClick={() => go("plan")} aria-current={screen === "plan" ? "page" : undefined}>Plan</button>
            <button className="btn-ghost small" onClick={() => go("read")} aria-current={screen === "read" ? "page" : undefined}>Read</button>
            <LevelSwitch />
            <ConsultButton className="small hide-narrow" label={CONSULT_SHORT} />
            <label className="sr-only" htmlFor="theme">Theme</label>
            <select id="theme" value={theme} onChange={(e) => setTheme(e.target.value as Theme)} style={{ width: "auto" }}>
              <option value="system">Auto</option>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </select>
          </div>
        </div>
      </header>
      <main id="main" className="page">
        {screen === "why" && <Why onFind={() => go("explore")} onPlan={(s) => go("plan", s)} onRead={() => go("read")}
          onHousehold={() => start({ screen: "household", design: "household_holdout" })} onLookback={() => go("lookback")} />}
        {screen === "explore" && <Explore onStart={start} onSkip={() => go("plan")} />}
        {screen === "plan" && <PlanWizard key={planKey} startWithSample={sample} preset={preset} onRead={readPlan} onFind={() => go("explore")} />}
        {screen === "read" && <ReadModule key={lockedPlan?.hash.value ?? "empty"} initialPlan={lockedPlan} onHousehold={readHousehold} onLookback={() => go("lookback")} />}
        {screen === "household" && <HouseholdModule key={`${household.design}-${household.tab}`} design={household.design} tab={household.tab} />}
        {screen === "lookback" && <LookbackModule onPlan={() => go("plan")} />}
      </main>
      <footer className="footer">
        <div className="footer-inner">
          <a href={REPO_URL} target="_blank" rel="noreferrer">GitHub repository</a>
          <a href={docUrl("METHODOLOGY.md")} target="_blank" rel="noreferrer">METHODOLOGY.md</a>
          <a href={REVIEW_URL} target="_blank" rel="noreferrer">{REVIEW_LABEL}</a>
          <span className="muted">Apache 2.0</span>
          {CONTACT_URL && <a href={CONTACT_URL} target="_blank" rel="noreferrer">{CONTACT_LABEL}</a>}
          {DISCLOSURE && <p className="disclosure">{DISCLOSURE}</p>}
          <VersionNote />
        </div>
      </footer>
    </LevelProvider>
  );
}
