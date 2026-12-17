// A test with households, and a look back: the two screens that need no locked geo plan.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Request } from "@playwright/test";
import { canonicalize } from "../src/lib/jcs";

const EXAMPLE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "examples", "two_vendor");
const SUMMARY = "group,households,buyers,revenue\ntest,80000,1800,144000\ncontrol,20000,400,32000\n";

test("a household test: size it, lock the plan, read it; with no plan the result is a direction at most", async ({ page, baseURL }) => {
  const origin = new URL(baseURL!).origin;
  const requests: Request[] = [];
  page.on("request", (r) => requests.push(r));
  await page.goto("/");
  await page.getByRole("button", { name: "a test with households" }).click();
  await expect(page.getByRole("heading", { name: "A test with households" })).toBeVisible();
  await page.getByLabel("Test name").fill("E2E household test");
  await page.getByLabel("First day of the ads").fill("2026-09-07");
  await page.getByLabel("Households in the test (both groups)").fill("100000");
  await page.getByLabel("Share of households that buy in one week (%)").fill("0.4");
  const table = page.getByTestId("sizing-table");
  await expect(table).toBeVisible({ timeout: 240_000 });
  await expect(table.locator("tbody tr")).toHaveCount(4);
  await expect(table.locator("tr.row-chosen")).toContainText("20%");
  await expect(page.getByRole("button", { name: "Lock plan" })).toBeDisabled();           // the vendor has not confirmed
  await page.getByRole("checkbox", { name: /The vendor confirmed/ }).check();
  await page.getByRole("button", { name: "Lock plan" }).click();
  const shown = (await page.getByTestId("plan-hash").innerText()).replace(/\s+/g, "");
  expect(shown).toMatch(/^[0-9a-f]{64}$/);
  await expect(page.getByRole("heading", { name: "What the vendor does" })).toBeVisible();   // the plan page, from the engine
  await page.screenshot({ path: "test-results/h1-locked.png", fullPage: true });

  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download plan file (JSON)" }).click()]);
  const plan = JSON.parse(readFileSync((await dl.path())!, "utf8"));
  expect(createHash("sha256").update(canonicalize(plan.commitment)).digest("hex")).toBe(shown);
  expect(plan.hash.value).toBe(shown);
  expect(plan.commitment.design).toMatchObject({ type: "household_holdout", unit: "household", control_share: 0.2 });
  expect(plan.commitment.dates).toEqual({ test_start: "2026-09-07", test_end: "2026-10-04", cooldown_end: "2026-10-11" });
  expect(plan.commitment.vendor_blocking_confirmed).toBe(true);
  const [page1] = await Promise.all([page.waitForEvent("download"), page.getByTestId("household-plan-html").click()]);
  expect(readFileSync((await page1.path())!, "utf8")).toContain(shown);

  // read it with the plan that was just locked
  await page.getByRole("button", { name: /Go to "Read the results" with this plan/ }).click();
  await page.getByTestId("household-summary").setInputFiles({ name: "summary.csv", mimeType: "text/csv", buffer: Buffer.from(SUMMARY) });
  await page.getByRole("button", { name: "Read the test" }).click();
  const answer = page.getByTestId("household-answer");
  await expect(answer).toBeVisible({ timeout: 240_000 });
  await expect(page.locator(".check-tile", { hasText: "Plan match" })).toContainText("Exactly the plan fingerprinted before launch.");
  await expect(answer.getByTestId("evidence")).toHaveText(/Evidence: (Firm|Direction only|Only noise)/);
  const withPlan = await answer.getByTestId("evidence").innerText();
  await expect(answer.getByText(/What to do:/)).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Purchase rate (ads / control)" })).toBeVisible();
  await page.screenshot({ path: "test-results/h2-read.png", fullPage: true });
  const [rep] = await Promise.all([page.waitForEvent("download"), page.getByTestId("household-report").click()]);
  const report = readFileSync((await rep.path())!, "utf8");
  expect(report).not.toMatch(/<script[^>]+src=|<link[^>]+href=["']?http/);

  // a wrong fingerprint is caught, and the result is marked
  await page.getByLabel(/Paste the fingerprint/).fill("0".repeat(64));
  await page.getByRole("button", { name: "Read the test" }).click();
  await expect(page.getByText("NOT THE PRE-REGISTERED ANALYSIS", { exact: true })).toBeVisible({ timeout: 120_000 });
  await expect(answer.getByTestId("evidence")).not.toHaveText(/Firm/);

  // with no plan: the same data, and never a firm result
  await page.getByRole("button", { name: "Read with no plan" }).click();
  await expect(page.getByTestId("no-plan")).toContainText("Every result is then a direction at most.");
  await page.getByRole("button", { name: "Read the test" }).click();
  await expect(answer).toBeVisible({ timeout: 120_000 });
  await expect(answer.getByTestId("evidence")).not.toHaveText(/Firm/);
  await expect(answer.getByText("No plan was locked before this test. This result is a direction at most.")).toBeVisible();
  await expect(page.locator(".check-tile.warn", { hasText: "Plan match" })).toContainText("No plan was locked before this test.");
  expect(withPlan).toMatch(/Evidence:/);

  expect(requests.filter((r) => !/^(data|blob):/.test(r.url()) && new URL(r.url()).origin !== origin).map((r) => r.url())).toEqual([]);
  expect(requests.filter((r) => !["GET", "HEAD"].includes(r.method())).map((r) => r.url())).toEqual([]);
});

test("a look back reads markets that already differed, and never shows the result as proof", async ({ page }) => {
  const plan = JSON.parse(readFileSync(join(EXAMPLE, "plan.fosit-plan.json"), "utf8"));
  const d = plan.commitment.dates;
  await page.goto("/");
  await page.getByRole("button", { name: "look back at a campaign that already ran" }).click();
  await expect(page.getByRole("heading", { name: "Look back" })).toBeVisible();
  await expect(page.getByTestId("lookback-warning")).toContainText("A look back gives a direction at most. It is never proof.");
  await page.locator("#lb-unit").selectOption(plan.commitment.geo.unit);
  await page.getByTestId("lookback-sales").setInputFiles(join(EXAMPLE, "kpi_history.csv"));
  await expect(page.getByRole("heading", { name: /The markets that got the change/ })).toBeVisible({ timeout: 240_000 });
  await page.getByLabel(/Paste the market ids/).fill(plan.commitment.cells[0].geo_ids.join(", "));
  await page.getByRole("button", { name: "Add these markets" }).click();
  await expect(page.getByTestId("lookback-count")).toContainText(`${plan.commitment.cells[0].geo_ids.length} markets got the change`);
  await page.getByLabel("First day of the change").fill(d.test_start);
  await page.getByLabel("Last day of the change").fill(d.test_end);
  await page.getByLabel("Name of the campaign or the group").fill("Vendor A");
  await page.getByRole("button", { name: "Read these markets" }).click();
  await expect(page.getByTestId("lookback-note")).toBeVisible({ timeout: 300_000 });
  await expect(page.getByTestId("lookback-note")).toContainText("A look back, not a test.");
  await expect(page.locator(".check-tile", { hasText: "No locked plan" })).toBeVisible();
  const answer = page.locator("section", { has: page.getByRole("heading", { name: "The answer" }) });
  await expect(answer).toBeVisible();
  // a look back has a ceiling: a direction at most, whatever its range says
  for (const badge of await answer.getByTestId("evidence").all()) await expect(badge).not.toHaveText(/Firm/);
  await expect(answer.getByText(/caused about/)).toHaveCount(0);
  const main = await page.locator("main").innerText();
  expect(main).not.toMatch(/Plan match|locked in the plan|fingerprinted before launch/);
  await page.screenshot({ path: "test-results/l1-lookback.png", fullPage: true });
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("lookback-report").click()]);
  const report = readFileSync((await dl.path())!, "utf8");
  expect(report).toContain('"kind":"results"');
  expect(report).not.toMatch(/<script[^>]+src=|<link[^>]+href=["']?http/);

  // two campaigns in different markets: a second group, read by itself (the command line's --group)
  const second: string[] = plan.commitment.cells[1].geo_ids;
  await page.getByTestId("lookback-add-group").click();
  await expect(page.getByTestId("lookback-group-2")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: "The answer" })).toHaveCount(0);          // the settings changed: the old read is gone
  await page.getByLabel(/Name of this group/).fill("Vendor B");
  await page.getByLabel(/Paste the market ids/).fill([...second, plan.commitment.cells[0].geo_ids[0]].join(", "));
  await expect(page.getByText(/1 of these markets are in another group already/)).toBeVisible();
  await page.getByRole("button", { name: "Add these markets" }).click();
  await expect(page.getByTestId("lookback-count")).toContainText(`Vendor B: ${second.length} markets. In all groups, ${second.length + plan.commitment.cells[0].geo_ids.length} markets got the change`);
  await page.getByRole("button", { name: "Read these markets" }).click();
  await expect(page.getByTestId("lookback-note")).toBeVisible({ timeout: 300_000 });
  await expect(answer.getByText(/^Vendor A/).first()).toBeVisible();
  await expect(answer.getByText(/^Vendor B/).first()).toBeVisible();
  for (const badge of await answer.getByTestId("evidence").all()) await expect(badge).not.toHaveText(/Firm/);
  await expect(answer.getByText(/caused about/)).toHaveCount(0);
});
