// Read module end to end on the shipped two-vendor example, plus a tampered-plan check.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Request } from "@playwright/test";

const EXAMPLE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "examples", "two_vendor");

test("reads the two-vendor example: verdicts, checks, exports, and no data leaves the browser", async ({ page, baseURL }) => {
  const origin = new URL(baseURL!).origin;
  const requests: Request[] = [];
  page.on("request", (r) => requests.push(r));
  await page.goto("/");
  await page.getByRole("button", { name: "Read", exact: true }).click();
  await page.getByRole("button", { name: /Try it with the example/ }).click();
  await expect(page.getByRole("button", { name: "Run the analysis" })).toBeEnabled({ timeout: 240_000 });
  await page.getByRole("button", { name: "Run the analysis" }).click();
  await expect(page.getByRole("heading", { name: "3 · Honesty checks" })).toBeVisible({ timeout: 300_000 });
  await expect(page.getByText("The plan is exactly the one fingerprinted before launch.")).toBeVisible();
  await expect(page.getByText("Answer the question above to see the results.")).toBeVisible();
  await page.getByLabel("No, nothing else changed differently").check();
  const answer = page.locator("section", { has: page.getByRole("heading", { name: "The answer" }) });
  await expect(answer.getByText(/Vendor A caused about [\d,]+ extra orders/)).toBeVisible();
  await expect(answer.locator(".verdict").first()).toHaveText(/Positive lift/);
  await expect(answer.getByText(/What to do:/).first()).toBeVisible();
  await expect(answer.getByText("The test cannot tell if Vendor A or Vendor B is better.")).toBeVisible();
  // Brief (for leaders) hides the tables; Full (for analysts) shows the numbers section and opens the details
  await page.getByRole("radio", { name: "Brief", exact: true }).click();
  await expect(page.locator("table")).toHaveCount(0);
  await page.getByRole("radio", { name: "Full", exact: true }).click();
  await expect(page.getByRole("heading", { name: /In numbers/ })).toBeVisible();
  await page.getByRole("radio", { name: "Guided", exact: true }).click();
  await page.screenshot({ path: "test-results/r1-results.png", fullPage: true });

  const [html] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download interactive report (HTML)" }).click()]);
  const report = readFileSync((await html.path())!, "utf8");
  expect(report).toContain('"kind":"results"');
  expect(report).toContain("Vendor A caused about");
  expect(report).not.toMatch(/<script[^>]+src=|<link[^>]+href=["']?http/);   // one self-contained file: no network requests
  const [pdf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download report (PDF)" }).click()]);
  await pdf.saveAs("test-results/report.pdf");
  expect(readFileSync("test-results/report.pdf").subarray(0, 5).toString()).toBe("%PDF-");
  const [csv] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Results (CSV)" }).click()]);
  const plan = JSON.parse(readFileSync(join(EXAMPLE, "plan.fosit-plan.json"), "utf8"));
  expect(readFileSync((await csv.path())!, "utf8")).toContain(plan.hash.value);
  const [cfg] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: /Analysis config/ }).click()]);
  const config = JSON.parse(readFileSync((await cfg.path())!, "utf8"));
  expect(config.plan_check.matches_anchor).toBe(true);
  expect(config.inputs.kpi_history.sha256).toMatch(/^[0-9a-f]{64}$/);

  expect(requests.filter((r) => !/^(data|blob):/.test(r.url()) && new URL(r.url()).origin !== origin).map((r) => r.url())).toEqual([]);
  expect(requests.filter((r) => !["GET", "HEAD"].includes(r.method())).map((r) => r.url())).toEqual([]);
});

test("a plan changed after launch is caught and the report is watermarked", async ({ page }) => {
  const plan = JSON.parse(readFileSync(join(EXAMPLE, "plan.fosit-plan.json"), "utf8"));
  const original = plan.hash.value;
  const tampered = structuredClone(plan);
  tampered.commitment.dates.test_end = "2026-09-27";       // someone shortened the test after the fact
  await page.goto("/");
  await page.getByRole("button", { name: "Read", exact: true }).click();
  await page.getByTestId("plan-file").setInputFiles({ name: "plan.fosit-plan.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(tampered)) });
  await page.getByLabel(/Paste the fingerprint/).fill(original);
  await expect(page.getByText("This isn't the plan that was locked before launch.")).toBeVisible();
  await page.locator('input[type="file"][accept=".json"]').last().setInputFiles({ name: "original.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(plan)) });
  await expect(page.getByText("commitment.dates.test_end")).toBeVisible();
  await page.getByTestId("read-kpi-file").setInputFiles(join(EXAMPLE, "kpi_history.csv"));
  await expect(page.getByRole("button", { name: "Run the analysis" })).toBeEnabled({ timeout: 240_000 });
  await page.getByRole("button", { name: "Run the analysis" }).click();
  await expect(page.getByText("NOT THE PRE-REGISTERED ANALYSIS")).toBeVisible({ timeout: 300_000 });
  await expect(page.locator(".check-tile.fail")).toContainText("Plan match");
});

// METHODOLOGY §19.1: a plan that does not match its fingerprint is a ceiling, and the engine sets it. The screen, the
// HTML report and the PDF then say the same thing: a direction, not proof. A change that the person reports is a
// warning in the checks, not a ceiling.
test("a wrong fingerprint makes every result a direction at most; the right one gives the firm result back", async ({ page }) => {
  const plan = JSON.parse(readFileSync(join(EXAMPLE, "plan.fosit-plan.json"), "utf8"));
  await page.goto("/");
  await page.getByRole("button", { name: "Read", exact: true }).click();
  await page.getByRole("button", { name: /Try it with the example/ }).click();
  const run = page.getByRole("button", { name: "Run the analysis" });
  await expect(run).toBeEnabled({ timeout: 240_000 });
  const pasted = page.getByLabel(/Paste the fingerprint/);
  await pasted.fill("0".repeat(64));
  await expect(page.getByText("This isn't the plan that was locked before launch.")).toBeVisible();
  await run.click();
  await expect(page.getByText("NOT THE PRE-REGISTERED ANALYSIS").first()).toBeVisible({ timeout: 300_000 });
  await expect(page.locator(".check-tile.fail")).toContainText("Plan match");
  await page.getByLabel("No, nothing else changed differently").check();
  const answer = page.locator("section", { has: page.getByRole("heading", { name: "The answer" }) });
  await expect(answer.getByText(/Vendor A: the numbers point to about [\d,]+ extra orders/)).toBeVisible();
  await expect(answer.getByText(/caused about/)).toHaveCount(0);
  await expect(answer.locator(".verdict").first()).toHaveText(/Direction only/);
  for (const badge of await page.getByTestId("evidence").all()) await expect(badge).not.toHaveText(/Firm/);
  await expect(page.locator("main")).not.toContainText(/ drove /);
  await expect(answer.getByText(/the plan does not match the fingerprint from before the test/).first()).toBeVisible();
  const [html] = await Promise.all([page.waitForEvent("download"), page.getByTestId("report-html").click()]);
  const report = readFileSync((await html.path())!, "utf8");
  expect(report).toContain("the numbers point to about");
  expect(report).not.toContain("Vendor A caused about");
  expect(report).toContain('"plan_ok":false');

  // the plan check is part of the read: a new fingerprint takes the old result off the screen
  await pasted.fill(plan.hash.value);
  await expect(page.getByTestId("read-stale")).toBeVisible();
  await expect(page.getByRole("heading", { name: "The answer" })).toHaveCount(0);
  await run.click();
  await expect(page.getByText("The plan is exactly the one fingerprinted before launch.")).toBeVisible({ timeout: 300_000 });
  await expect(page.getByTestId("read-stale")).toHaveCount(0);
  // "something changed" is a warning, not a ceiling: the result keeps its grade, and the check says what was reported
  await page.getByLabel("Yes, something changed").check();
  await page.getByLabel("What changed").fill("a sale in two markets");
  await expect(answer.getByText(/Vendor A caused about [\d,]+ extra orders/)).toBeVisible();
  await expect(answer.getByTestId("evidence").first()).toHaveText(/Firm/);
  await expect(page.locator(".check-tile.warn", { hasText: "Other changes" })).toContainText("a sale in two markets");
});

test.describe("on a phone in dark mode", () => {
  test.use({ viewport: { width: 390, height: 844 }, colorScheme: "dark", hasTouch: true });
  test("Read results fit the screen", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Read", exact: true }).click();
    await page.getByRole("button", { name: /Try it with the example/ }).click();
    await expect(page.getByRole("button", { name: "Run the analysis" })).toBeEnabled({ timeout: 240_000 });
    await page.getByRole("button", { name: "Run the analysis" }).click();
    await page.getByLabel("No, nothing else changed differently").check({ timeout: 300_000 });
    await expect(page.getByRole("heading", { name: "The answer" })).toBeVisible();
    await page.getByRole("heading", { name: "Vendor A", exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: "test-results/r2-mobile.png" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });
});
