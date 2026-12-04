// Realistic sample (250 metro areas, 26 weeks) on a phone-sized screen in dark mode:
// checks the mobile layout and how long the market search takes in the browser.
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 }, colorScheme: "dark", hasTouch: true });

test("sample data flow works on mobile in dark mode", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try it with sample data" }).click();
  await expect(page.getByText("Looks good")).toBeVisible({ timeout: 240_000 });
  await expect(page.getByText(/synthetic sample data/)).toBeVisible();
  await page.screenshot({ path: "test-results/m1-data.png", fullPage: true });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "no horizontal page scroll on mobile").toBeLessThanOrEqual(0);

  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Continue →" }).click();
  const started = Date.now();
  await page.getByRole("button", { name: "Find fair market splits" }).click();
  await expect(page.getByRole("article", { name: "Design 1" })).toBeVisible({ timeout: 900_000 });
  console.log(`market search + power simulation took ${Math.round((Date.now() - started) / 1000)}s`);
  await page.getByRole("article", { name: "Design 1" }).getByRole("button", { name: /Show markets/ }).click();
  await page.getByRole("button", { name: /About Smallest effect the test can see/ }).first().click();
  await page.screenshot({ path: "test-results/m2-designs.png", fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

  // Lock it: a geo-cells plan carries the twin that the search scored and sized (METHODOLOGY §4.6)
  await page.getByRole("button", { name: "Continue →" }).click();
  for (const box of await page.getByLabel(/can target exactly these \d+ markets/).all()) await box.check();
  await page.getByLabel("Dates and budgets are final.").check();
  await page.getByRole("button", { name: "Lock plan" }).click();
  await expect(page.getByTestId("plan-hash")).toBeVisible();
  const [json] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download plan JSON" }).click()]);
  const plan = JSON.parse(readFileSync((await json.path())!, "utf8"));
  expect(plan.commitment.design).toEqual({ type: "geo_cells" });
  expect(plan.commitment.method.donor_scale).toBe("cell_level");

  // A search result is not locked after the settings change: the step list lets a person jump back and forth.
  await page.getByRole("button", { name: "Unlock and edit" }).click();
  const steps = page.getByRole("navigation", { name: "Plan steps" }).getByRole("button");
  const firstMarket = page.getByRole("group", { name: "Markets" }).getByRole("checkbox").first();
  await steps.nth(3).click();
  await firstMarket.check();                                      // leave one market out: another search
  await steps.nth(6).click();
  await expect(page.getByText("Your settings changed after the market search.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Lock plan" })).toHaveCount(0);
  await steps.nth(3).click();
  await firstMarket.uncheck();                                    // the settings of the search again
  await steps.nth(6).click();
  await expect(page.getByRole("button", { name: "Lock plan" })).toBeVisible();
});
