// Screenshots and a walkthrough video of a running public instance seeded with the recorded
// experiment. The script presses "Run evaluation" itself for the rule-based runs.
// Usage: node capture.mjs http://127.0.0.1:8890 ../docs/media
import { chromium } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [base, out] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const runs = await (await fetch(`${base}/api/v1/runs`)).json();
const byVersion = (v) => runs.find((r) => r.manifest.agent_version === v && r.manifest.dataset_id.startsWith("incident-heldout"));
const [v1, v2] = [byVersion("v1"), byVersion("v2")];
const cmp = await (await fetch(`${base}/api/v1/compare?baseline=${v1.run_id}&candidate=${v2.run_id}`)).json();
const detail = await (await fetch(`${base}/api/v1/runs/${v1.run_id}`)).json();
const fixed = cmp.cases.find((c) => c.change === "improved")?.case_id;
const failed = detail.trials.find((t) => t.status === "failed" && (!fixed || t.case_id === fixed));
const urls = {
  compare: `/#/compare?baseline=${v1.run_id}&candidate=${v2.run_id}`,
  failure: `/#/failures?run=${v1.run_id}&trial=${failed.trial_id}`,
};
const browser = await chromium.launch({ channel: "chrome" });
const open = async (page, url) => {
  await page.goto(base + url);
  await page.locator("main h2").first().waitFor();
  await page.waitForTimeout(800);
};
const page = await browser.newPage({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 });
// A genuine rule-based evaluation, started through the interface.
await open(page, "/#/evaluations");
await page.getByRole("button", { name: "Run evaluation" }).click();
await page.getByText("16 of 16 trials finished").waitFor();
await page.waitForTimeout(800);
// Scroll so the outcomes and some failed trials, with their reasons, are both visible.
await page.getByText("Trial outcomes").evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + scrollY - 90));
await page.screenshot({ path: `${out}/evaluations.png` });
for (const [name, url] of Object.entries(urls)) {
  await open(page, url);
  await page.screenshot({ path: `${out}/${name}.png` });
}
await open(page, urls.compare);
await page.getByRole("heading", { name: "Case by case" }).evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + scrollY - 30));
await page.screenshot({ path: `${out}/compare-cases.png`, clip: { x: 0, y: 0, width: 1280, height: 520 } });
await open(page, urls.failure);
await page.locator("details").filter({ hasText: "search_logs" }).first().locator("summary").click();
await page.getByRole("heading", { name: "Checks" }).evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + scrollY - 30));
await page.screenshot({ path: `${out}/tool-evidence.png` });
const phone = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
await open(phone, urls.failure);
await phone.screenshot({ path: `${out}/mobile.png` });
const thumb = await browser.newPage({ viewport: { width: 1200, height: 750 }, deviceScaleFactor: 2 });
await open(thumb, urls.compare);
await thumb.screenshot({ path: `${out}/thumbnail.png` });
const social = await browser.newPage({ viewport: { width: 1280, height: 640 } });
await open(social, urls.compare);
await social.screenshot({ path: `${out}/social-preview.png` });

// Walkthrough with plain captions, about 80 seconds.
const context = await browser.newContext({ viewport: { width: 1280, height: 720 } });
const film = await context.newPage();
// Frames of the live app, timestamped, assembled with the system ffmpeg.
const dir = mkdtempSync(join(tmpdir(), "art-frames-"));
const frames = [];
let filming = true;
// Started after the first page has loaded: a screenshot of a blank page can hang for 30 s.
const roll = async () => {
  while (filming) {
    const path = join(dir, `${String(frames.length).padStart(5, "0")}.jpg`);
    const at = Date.now();
    try { await film.screenshot({ path, type: "jpeg", quality: 85 }); frames.push({ path, at }); }
    catch { /* the page was navigating */ }
    await new Promise((r) => setTimeout(r, 150));
  }
};
const say = async (text, seconds) => {
  await film.evaluate((t) => {
    let el = document.getElementById("caption");
    if (!el) {
      el = document.body.appendChild(document.createElement("div"));
      el.id = "caption";
      el.style.cssText = "position:fixed;left:0;right:0;bottom:0;padding:14px 24px;background:#111;color:#fff;font:18px/1.4 system-ui;z-index:99;text-align:center";
    }
    el.textContent = t;
  }, text);
  await film.waitForTimeout(seconds * 1000);
};
const scroll = async (px) => {
  for (let i = 0; i < 20; i++) { await film.mouse.wheel(0, px / 20); await film.waitForTimeout(60); }
};
const run = async (agent) => {
  await film.getByLabel("Agent version").selectOption(agent);
  await film.getByRole("button", { name: "Run evaluation" }).click();
  await film.getByRole("heading", { name: new RegExp(`${agent} on`) }).waitFor();
};
await open(film, "/#/evaluations");
const camera = roll();
await say("Agent Regression Tester: did a change to a tool-calling agent break something that worked?", 5);
await say("Try it with two rule-based agents. These are not language models.", 4);
await run("scripted-basic");
await say("16 cases run now. Each trial passes or fails on fixed checks.", 5);
await run("scripted-careful");
await say("Then the second version: it retries failed tools and checks deployments.", 4);
await film.getByRole("button", { name: "Compare with scripted-basic" }).click();
await film.getByTestId("verdict").waitFor();
await say("Compare the same cases. This difference is built into the two programs.", 6);
await say("Next: recorded runs of a real language model, 32 held-out cases, 3 trials each.", 5);
await open(film, urls.compare);
await say("Real model, two prompts: 55.2% against 62.5%.", 6);
await say("The 95% interval includes zero, so an improvement is not established.", 8);
await scroll(700);
await say("Each case is marked regressed, improved or unchanged, and links to its evidence.", 6);
await open(film, urls.failure);
await say("Open a failure: the task, what was expected, and what the agent answered.", 8);
await scroll(500);
await say("Each deterministic check says what it expected and what it observed.", 8);
await scroll(600);
await film.locator("details").filter({ hasText: "search_logs" }).first().locator("summary").click();
await say("The recorded tool calls, arguments and results are the evidence. No hidden reasoning is shown.", 9);
await scroll(300);
await say("Synthetic incidents, one small model: see the README for limits.", 6);
filming = false;
await camera;
const list = frames.map((f, i) => `file '${f.path}'\nduration ${((frames[i + 1]?.at ?? f.at + 500) - f.at) / 1000}`).join("\n");
writeFileSync(join(dir, "list.txt"), `${list}\n`);
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", join(dir, "list.txt"),
  "-vf", "fps=10,format=yuv420p", "-c:v", "libx264", "-crf", "28", "-movflags", "+faststart", `${out}/walkthrough.mp4`]);
rmSync(dir, { recursive: true });
await context.close();
await browser.close();
console.log({ failed: failed.trial_id, fixed });
