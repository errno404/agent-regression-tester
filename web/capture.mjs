// Screenshots and a walkthrough video of the running app, from whatever runs it has stored.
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
  evaluations: `/#/evaluations?run=${v2.run_id}`,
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
for (const [name, url] of Object.entries(urls)) {
  await open(page, url);
  await page.screenshot({ path: `${out}/${name}.png` });
}
await open(page, urls.failure);
await page.locator("details").filter({ hasText: "search_logs" }).first().locator("summary").click();
await page.locator("details[open]").scrollIntoViewIfNeeded();
await page.screenshot({ path: `${out}/tool-evidence.png` });
const phone = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
await open(phone, urls.failure);
await phone.screenshot({ path: `${out}/mobile.png` });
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
const camera = (async () => {
  while (filming) {
    const path = join(dir, `${String(frames.length).padStart(5, "0")}.jpg`);
    const at = Date.now();
    try { await film.screenshot({ path, type: "jpeg", quality: 85 }); frames.push({ path, at }); }
    catch { /* the page was navigating */ }
    await new Promise((r) => setTimeout(r, 150));
  }
})();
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
await open(film, "/#/evaluations");
await say("Agent Regression Tester: did a change to a tool-calling agent break something that worked?", 7);
await say("These are stored runs of a real local model on 32 held-out incident cases, 3 trials each.", 7);
await open(film, urls.evaluations);
await say("A run shows outcomes with counts and denominators, plus latency and token usage.", 7);
await scroll(450);
await say("Every trial is listed with the first reason it did not pass.", 7);
await open(film, urls.compare);
await say("Compare two prompt versions: same cases, model and settings. Only the prompt differs.", 8);
await say("The 95% interval resamples cases, and is read against a 5-point regression margin.", 8);
await scroll(700);
await say("Each case is marked regressed, improved or unchanged, and links to its evidence.", 8);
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
