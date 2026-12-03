import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function evaluate(page: Page, agent: string) {
  await page.goto("/#/evaluations");
  await page.getByLabel("Agent version").selectOption(agent);
  await page.getByLabel("Dataset").selectOption("incident-dev");
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await expect(page.getByTestId("progress")).toContainText("16 of 16 trials finished");
  return new URLSearchParams(page.url().split("?")[1]).get("run")!;
}

test("empty states explain what to do", async ({ page }) => {
  await page.goto("/#/compare");
  await expect(page.getByText("Choose a baseline and a candidate.")).toBeVisible();
  await page.goto("/#/failures");
  await expect(page.getByText("Choose a run to see its unsuccessful cases.")).toBeVisible();
});

test("evaluate, compare, investigate and export, matching the API", async ({ page, request }) => {
  const baseline = await evaluate(page, "scripted-basic");
  const candidate = await evaluate(page, "scripted-careful");

  const run = await (await request.get(`/api/v1/runs/${baseline}`)).json();
  await page.goto(`/#/evaluations?run=${baseline}`);
  await expect(page.getByTestId("progress")).toContainText(`${run.summary.passed}/${run.summary.trials} passed`);
  await expect(page.getByText("rule-based, not an LLM").first()).toBeVisible();

  await page.getByRole("link", { name: "Compare", exact: true }).click();
  await page.getByLabel("Baseline run").selectOption(baseline);
  await page.getByLabel("Candidate run").selectOption(candidate);
  const result = await (await request.get(`/api/v1/compare?baseline=${baseline}&candidate=${candidate}`)).json();
  await expect(page.getByTestId("verdict")).toHaveText("Improvement");
  expect(result.verdict).toBe("improvement");
  await expect(page.getByText(`+${(result.difference * 100).toFixed(1)} pts`).first()).toBeVisible();

  const improved = result.cases.find((c: { change: string }) => c.change === "improved").case_id;
  await page.getByRole("button", { name: `Open ${improved} in baseline` }).click();
  await expect(page.getByRole("heading", { name: new RegExp(improved) })).toBeVisible();
  await expect(page.getByText("Why it did not pass")).toBeVisible();
  const first = page.locator("details").first();
  await first.locator("summary").press("Enter");
  await expect(first.getByText("Arguments")).toBeVisible();

  await page.goto(`/#/evaluations?run=${baseline}`);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export JSON" }).click();
  expect((await download).suggestedFilename()).toBe(`run-${baseline}.json`);
  const exported = await (await request.get(`/api/v1/runs/${baseline}/export`)).json();
  expect(exported.summary.passed).toBe(run.summary.passed);
});

test("errors are shown, not swallowed", async ({ page }) => {
  await page.goto("/#/failures?run=run_missing");
  await expect(page.getByRole("alert")).toContainText("no run run_missing");
});

for (const theme of ["light", "dark"]) {
  test(`no serious accessibility violations, ${theme}, and no sideways scroll on mobile`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.addInitScript((t) => localStorage.setItem("art-theme", t), theme);
    const runs = await (await page.request.get("/api/v1/runs")).json();
    const [candidate, baseline] = [runs[0].run_id, runs[1].run_id];
    for (const hash of [`evaluations?run=${baseline}`, `compare?baseline=${baseline}&candidate=${candidate}`, `failures?run=${baseline}`]) {
      await page.goto(`/#/${hash}`);
      await page.waitForLoadState("networkidle").catch(() => {});
      await expect(page.locator("main h2").first()).toBeVisible();
      const scan = await new AxeBuilder({ page }).analyze();
      const serious = scan.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
      expect(serious.map((v) => `${v.id}: ${v.nodes[0].target}`)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    }
  });
}
