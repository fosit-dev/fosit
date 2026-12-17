// A test with households (METHODOLOGY §20): a random part of the households gets no ads. Two steps on one screen:
// size and lock the plan before the test, and read the results after it. Nothing here needs sales by market.
import { useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { HouseholdPlanTab } from "./HouseholdPlan";
import { HouseholdReadTab } from "./HouseholdRead";
import type { HouseholdDesign, HouseholdPlan } from "./types";

export type { HouseholdDesign } from "./types";

export function HouseholdModule({ design, tab: firstTab = "plan" }: { design: HouseholdDesign; tab?: "plan" | "read" }) {
  const [tab, setTab] = useState<"plan" | "read">(firstTab);
  const [plan, setPlan] = useState<HouseholdPlan | null>(null);        // the plan locked in this session, for the read
  const tabs = [["plan", "1 · Size and lock the plan"], ["read", "2 · Read the results"]] as const;
  return (
    <div>
      <h1 style={{ fontSize: "1.8rem" }}>A test with households<InfoTip term="household" /></h1>
      <p className="muted">A random part of the households gets no ads. After the test, FOSIT compares the share of households that bought in the two groups. Everything stays in this browser.</p>
      <div className="tabs" role="tablist" aria-label="Steps of a household test">
        {tabs.map(([id, name]) => (
          <button key={id} type="button" role="tab" id={`hh-tab-${id}`} aria-selected={tab === id} aria-controls={`hh-panel-${id}`} onClick={() => setTab(id)}>{name}</button>
        ))}
      </div>
      <div role="tabpanel" id={`hh-panel-${tab}`} aria-labelledby={`hh-tab-${tab}`}>
        {tab === "plan"
          ? <HouseholdPlanTab design={design} locked={plan} onLocked={setPlan} onRead={() => setTab("read")} />
          : <HouseholdReadTab initialPlan={plan} design={design} />}
      </div>
    </div>
  );
}
