// A test that changes the spend (METHODOLOGY §21): the ads run everywhere, the test markets get less spend, and the
// control markets keep their usual ads. The plan locks what changes, the usual spend and the largest drop, with the
// same fields as the command line.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { canonicalize } from "../src/lib/jcs";

const FIXTURE = join(dirname(fileURLToPath(import.meta.url)), "fixtures", "canary_history.csv");

test("a plan for less spend locks the change, the usual spend and the largest drop", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Plan a test" }).first().click();
  await page.getByRole("button", { name: /Do my ads bring extra sales/ }).click();
  await expect(page.getByRole("button", { name: /Ads in a few markets/ })).toHaveAttribute("aria-pressed", "true");
  const kinds = page.getByRole("group", { name: "What does the test change in the test markets?" });
  await expect(kinds.getByRole("button")).toHaveCount(5);
  await expect(page.getByTestId("change-launch")).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("change-cut").click();
  await expect(page.getByRole("img", { name: /Usual ads: about 90% of sales/ }).first()).toBeVisible();
  await page.getByRole("button", { name: "Continue →" }).click();

  await page.getByLabel("Test name").fill("E2E spend cut");
  await page.getByLabel("Planned change in spend").fill("20000");
  await expect(page.getByText("In this test, this number is the spend that the test markets lose.")).toBeVisible();
  // no limit yet: the app says what the test then cannot say
  await expect(page.getByText(/Without a limit, the test cannot say that the lower spend is safe\./)).toBeVisible();
  await page.getByLabel(/Usual spend in all markets during the test/).fill("400000");
  await page.getByLabel(/Largest drop in sales that the business accepts/).fill("3");
  await expect(page.getByText(/Without a limit, the test cannot say/)).toHaveCount(0);
  await page.getByRole("button", { name: "Continue →" }).click();

  await page.getByLabel(/My own list of markets/).check();
  await page.getByTestId("kpi-file").setInputFiles(FIXTURE);
  await expect(page.getByText("Looks good")).toBeVisible({ timeout: 240_000 });
  await page.getByRole("button", { name: "Continue →" }).click();
  await page.getByRole("button", { name: "Continue →" }).click();
  for (const w of ["3 weeks", "6 weeks", "8 weeks"]) await page.getByRole("checkbox", { name: w }).uncheck();
  await page.getByRole("button", { name: "Continue →" }).click();
  await page.getByRole("button", { name: "Find fair market splits" }).click();
  await expect(page.getByRole("article", { name: "Design 1" })).toBeVisible({ timeout: 600_000 });
  await page.getByRole("button", { name: "Continue →" }).click();

  const summary = page.getByTestId("change-summary");
  await expect(summary).toContainText("What changes: less spend in the test markets. The control markets keep their usual ads.");
  await expect(summary).toContainText("Largest drop in sales that the business accepts: 3.0%");
  await expect(page.getByRole("columnheader", { name: "Planned change in spend" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Usual spend" })).toBeVisible();
  await page.screenshot({ path: "test-results/c1-lock.png", fullPage: true });
  for (const box of await page.getByRole("checkbox").all()) await box.check();
  await page.getByRole("button", { name: "Lock plan" }).click();
  const shown = (await page.getByTestId("plan-hash").innerText()).replace(/\s+/g, "");
  await expect(page.locator("pre")).toContainText("The change (less spend in the test markets) runs");
  await expect(page.locator("pre")).toContainText("the control markets keep their usual ads, with no change until");

  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download plan JSON" }).click()]);
  await dl.saveAs("test-results/change-plan.fosit-plan.json");
  const plan = JSON.parse(readFileSync("test-results/change-plan.fosit-plan.json", "utf8"));
  expect(createHash("sha256").update(canonicalize(plan.commitment)).digest("hex")).toBe(shown);
  const design = plan.commitment.design;
  expect(design.type).toBe("geo_cells");
  expect(design.intervention.type).toBe("cut");
  expect(design.intervention.max_drop).toBe(0.03);
  expect(Object.keys(design.intervention.usual_spend)).toEqual(["cell_1"]);
  // the national usual spend, shared out by the test markets' share of sales, to the cent
  const usual = design.intervention.usual_spend.cell_1;
  expect(usual).toBeGreaterThan(0);
  expect(usual).toBeLessThan(400000);
  expect(Math.round(usual * 100)).toBeCloseTo(usual * 100, 6);
  expect(plan.commitment.cells[0].budget).toBe(20000);

  // the interactive plan and the Read screen say what changes, in the engine's and the app's words
  await page.getByRole("button", { name: "Go to Read results with this plan →" }).click();
  await expect(page.getByText(/What changes: less spend in the test markets/)).toBeVisible();
  await expect(page.getByText(/control markets keep their usual ads/).first()).toBeVisible();
});
