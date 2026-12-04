// The page runs the engine it was built with, or says that the site was updated: never a silent mix of two builds.
// (A page left open while the site is updated can otherwise load a newer engine with older page code.)
import { expect, test } from "@playwright/test";

test("an engine file that is not the one the page was built with is refused", async ({ page }) => {
  await page.route("**/fosit-core.zip", (route) =>
    route.fulfill({ status: 200, contentType: "application/zip", body: Buffer.from("PK\u0003\u0004 the engine of another build") }));
  await page.goto("/");
  await page.getByRole("button", { name: "Try it with sample data" }).click();
  await expect(page.getByText(/FOSIT was updated\. Reload the page\./)).toBeVisible({ timeout: 240_000 });
  await expect(page.getByText("Looks good")).toHaveCount(0);
});

test("a page whose engine script is gone says so", async ({ page }) => {
  await page.route(/\/assets\/pyworker-[^/]*\.js/, (route) => route.fulfill({ status: 404, body: "not found" }));
  await page.goto("/");
  await page.getByRole("button", { name: "Try it with sample data" }).click();
  await expect(page.getByText(/FOSIT's engine could not start\. The site may have been updated: reload the page\./)).toBeVisible({ timeout: 60_000 });
});
