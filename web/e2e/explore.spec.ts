// "Find your test": the interview, the recommendation, and the start of the recommended test.
// The questions and every sentence of advice come from the engine (core/fosit/explore.py); the test reads the answers'
// words from the file that the build wrote from the engine, so it holds no copy of them either.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page, type Request } from "@playwright/test";

type Question = { id: string; ask: string; multi: boolean; options: { id: string; label: string }[] };
const EXPLORE: { first_round: string[]; questions: Question[] } =
  JSON.parse(readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "public", "fosit-explore.json"), "utf8"));
const question = (id: string) => EXPLORE.questions.find((q) => q.id === id)!;
const label = (id: string, option: string) => question(id).options.find((o) => o.id === option)!.label;

/** Answer the first round: one tap for each question. */
async function firstRound(page: Page, answers: Record<string, string>) {
  for (const [k, id] of EXPLORE.first_round.entries()) {
    await expect(page.getByRole("heading", { name: question(id).ask })).toBeVisible();
    await expect(page.getByTestId("progress")).toHaveText(`Question ${k + 1} of ${EXPLORE.first_round.length}`);
    await page.getByRole("button", { name: label(id, answers[id]) }).click();
  }
}

test("four answers give one recommended test, and the Plan wizard opens on it", async ({ page, baseURL }) => {
  const origin = new URL(baseURL!).origin;
  const requests: Request[] = [];
  page.on("request", (r) => requests.push(r));
  await page.goto("/");
  await page.getByRole("button", { name: "Find your test" }).first().click();
  await expect(page.getByRole("heading", { name: "Find your test" })).toBeVisible();
  // the first question shows at once, and a second question has a way back
  await expect(page.getByRole("heading", { name: question(EXPLORE.first_round[0]).ask })).toBeVisible();
  await firstRound(page, { decision: "scale", size: "l", footprint: "national", ads_now: "on_everywhere" });

  const rec = page.getByTestId("recommendation");
  await expect(rec).toBeVisible({ timeout: 240_000 });
  await expect(rec.getByRole("heading", { name: "The test that fits" })).toBeVisible();
  const best = rec.getByTestId("test-geo_heavy_up");
  await expect(best).toBeVisible();
  // what to expect is always said: a firm result is possible, or a direction at most
  await expect(best.locator(".expect")).toHaveText(/A firm result is possible|A direction at most/);
  await expect(best.getByText("Why it fits")).toBeVisible();
  await expect(best.getByText("What you give up")).toBeVisible();
  await expect(page.getByText(/Tests that cannot work, and why/)).toBeVisible();
  await page.screenshot({ path: "test-results/x1-recommendation.png", fullPage: true });

  // start the recommended test: the wizard opens on a test in a few markets that raises the spend
  await expect(rec.locator(".fit-test.best")).toHaveAttribute("data-testid", "test-geo_heavy_up");
  await rec.getByRole("button", { name: "Plan this test →" }).click();
  await expect(page.getByRole("heading", { name: "Plan a test" })).toBeVisible();
  await expect(page.getByTestId("preset-note")).toContainText('From "Find your test"');
  await expect(page.getByRole("button", { name: /Ads in a few markets/ })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("change-heavy_up")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("The other markets keep their usual ads.").first()).toBeVisible();
  await page.getByRole("button", { name: "Continue →" }).click();
  await expect(page.getByLabel("Planned change in spend")).toBeVisible();
  await expect(page.getByRole("heading", { name: "The usual spend" })).toBeVisible();

  expect(requests.filter((r) => !/^(data|blob):/.test(r.url()) && new URL(r.url()).origin !== origin).map((r) => r.url())).toEqual([]);
  expect(requests.filter((r) => !["GET", "HEAD"].includes(r.method())).map((r) => r.url())).toEqual([]);
});

test.describe("on a phone in dark mode", () => {
  test.use({ viewport: { width: 390, height: 844 }, colorScheme: "dark", hasTouch: true });
  test("a small local business gets a household test, with the keyboard, and the screen fits", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Find your test" }).first().click();
    // keys 1 to 9 answer a question, and Back returns to it
    const q1 = question(EXPLORE.first_round[0]);
    await expect(page.getByRole("heading", { name: q1.ask })).toBeFocused();
    await page.keyboard.press(String(q1.options.findIndex((o) => o.id === "prove") + 1));
    await expect(page.getByRole("heading", { name: question(EXPLORE.first_round[1]).ask })).toBeVisible();
    await page.getByRole("button", { name: "← Back" }).click();
    await expect(page.getByRole("button", { name: label(q1.id, "prove") })).toHaveAttribute("aria-pressed", "true");
    await firstRound(page, { decision: "prove", size: "xs", footprint: "local", ads_now: "on_everywhere" });
    const rec = page.getByTestId("recommendation");
    await expect(rec).toBeVisible({ timeout: 240_000 });
    await expect(rec.locator(".fit-test.best")).toHaveAttribute("data-testid", /test-(household_holdout|ghost_bidding)/);
    await expect(rec.locator(".fit-test.best").getByText("Do first")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: "test-results/x2-mobile.png", fullPage: true });
    // more questions make it sharper; the recommendation stays on screen and runs again after each answer
    await page.getByTestId("sharpen").click();
    await expect(page.getByTestId("progress")).toHaveText(/Question 1 of \d+ more/);
    await expect(rec).toBeVisible();
    await page.locator(".question .option").first().click();
    const next = page.locator(".question").getByRole("button", { name: "Next →" });
    if (await next.isVisible().catch(() => false)) await next.click();
    await expect(page.getByText("Finding the test that fits…")).toHaveCount(0);
    await expect(rec).toBeVisible();
    await expect(rec.getByRole("heading", { name: /The test that fits|No test fits yet/ })).toBeVisible();
    const stop = page.getByRole("button", { name: "Stop here" });
    if (await stop.isVisible().catch(() => false)) await stop.click();
    await expect(page.getByTestId("progress")).toHaveCount(0);
    await page.getByText(/^Your answers \(5\)$/).click();
    await page.getByRole("button", { name: "Start again" }).click();
    await firstRound(page, { decision: "prove", size: "xs", footprint: "local", ads_now: "on_everywhere" });
    await expect(rec.locator(".fit-test.best")).toHaveAttribute("data-testid", /test-(household_holdout|ghost_bidding)/, { timeout: 60_000 });
    await rec.getByRole("button", { name: "Set up this test →" }).click();
    await expect(page.getByRole("heading", { name: "A test with households" })).toBeVisible();
    // the way out for a person who knows the test they want
    await page.getByRole("button", { name: "Find your test" }).first().click();
    await page.getByRole("button", { name: "Skip, I know which test I want" }).click();
    await expect(page.getByRole("heading", { name: "Plan a test" })).toBeVisible();
  });
});
