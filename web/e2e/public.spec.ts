import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const finished = (page: Page) =>
  expect(page.getByTestId("progress")).toContainText("16 of 16 trials finished");

test("a visitor evaluates, compares and investigates without a language model", async ({ page, request }) => {
  const published = async () => {
    const runs = await (await request.get("/api/v1/runs")).json();
    const recorded = runs.filter((r: { temporary: boolean }) => !r.temporary);
    return Promise.all(recorded.map(async (r: { run_id: string }) =>
      (await request.get(`/api/v1/runs/${r.run_id}/export`)).json()));
  };
  const before = await published();
  expect(before).toHaveLength(2);

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Try an evaluation" })).toBeVisible();
  await expect(page.getByText("rule-based agents, not a language model")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Real LLM runs" })).toBeVisible();

  // The defaults are filled in, so the first run is one click.
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await finished(page);
  await page.getByLabel("Agent version").selectOption("scripted-careful");
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await expect(page.getByRole("heading", { name: /scripted-careful on incident-dev/ })).toBeVisible();
  await finished(page);

  await page.getByRole("button", { name: "Compare with scripted-basic" }).click();
  await expect(page.getByTestId("verdict")).toHaveText("Improvement");
  await expect(page.getByText("rule-based, not an LLM").first()).toBeVisible();

  await page.getByRole("button", { name: /Open .* in baseline/ }).first().click();
  await expect(page.getByText("Why it did not pass")).toBeVisible();
  const call = page.locator("details").first();
  await call.locator("summary").click();
  await expect(call.getByText("Arguments")).toBeVisible();

  const scan = await new AxeBuilder({ page }).analyze();
  expect(scan.violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);

  // The recorded experiment is unchanged, and visitors cannot reach a model or cancel.
  expect(await published()).toEqual(before);
  const live = await request.post("/api/v1/runs", { data: { agent: "incident-v1", dataset: "incident-dev", trials: 1 } });
  expect(live.status()).toBe(422);
  expect((await request.post(`/api/v1/runs/${before[0].run.run_id}/cancel`, { data: {} })).status()).toBe(403);
});

test("the try-it panel fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Run evaluation" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
});
