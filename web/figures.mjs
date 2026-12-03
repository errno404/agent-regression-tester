// Architecture diagram and experiment charts, drawn from the committed comparison data.
// Usage: node figures.mjs ../docs/media
import { chromium } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";

const out = process.argv[2];
const read = (p) => JSON.parse(readFileSync(new URL(p, import.meta.url)));
const c = read("../experiments/comparison-heldout.json");

const page = (w, h, body) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" font-family="system-ui, sans-serif" fill="#171717"><rect width="${w}" height="${h}" fill="#fff"/>${body}</svg>`;
const text = (x, y, s, size = 14, extra = "") => `<text x="${x}" y="${y}" font-size="${size}" ${extra}>${s}</text>`;
const mid = 'text-anchor="middle"';

// Architecture
const box = (x, y, w, title, sub, dash = "") =>
  `<rect x="${x}" y="${y}" width="${w}" height="62" rx="8" fill="#fafafa" stroke="#525252" ${dash}/>` +
  text(x + w / 2, y + 27, title, 15, `${mid} font-weight="600"`) + text(x + w / 2, y + 47, sub, 12, `${mid} fill="#525252"`);
const arrow = (x1, y1, x2, y2) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#525252" marker-end="url(#a)"/>`;
const architecture = page(960, 500, `
<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#525252"/></marker></defs>
${box(60, 20, 250, "Web interface", "React: evaluate, compare, investigate")}
${box(650, 20, 250, "Command line", "art run, compare, inspect")}
${box(60, 120, 250, "HTTP API", "FastAPI, access modes, rate limits")}
${box(355, 220, 250, "Runner", "one evaluation at a time")}
${box(355, 320, 250, "Evaluator", "returns results to the runner")}
${box(355, 420, 250, "SQLite", "runs and trials")}
${box(660, 220, 240, "Agent adapter", "your code, or the example agent")}
${box(660, 320, 240, "Model and read-only tools", "or rule-based, no model")}
${box(40, 420, 250, "Temporary SQLite", "public visitor runs only", 'stroke-dasharray="5 4"')}
${arrow(185, 82, 185, 118)}${arrow(185, 182, 353, 245)}${arrow(700, 82, 575, 218)}
${arrow(480, 282, 480, 318)}
<path d="M605 270 L632 270 L632 451 L607 451" fill="none" stroke="#525252" marker-end="url(#a)"/>
${text(640, 420, "runner saves trials", 12, 'fill="#525252"')}${arrow(605, 251, 658, 251)}${arrow(780, 282, 780, 318)}
${arrow(165, 182, 165, 418)}
<path d="M310 160 L330 160 L330 451 L353 451" fill="none" stroke="#525252" marker-end="url(#a)"/>
${text(336, 405, "reads", 12, 'fill="#525252"')}
<path d="M355 270 L270 270 L270 418" fill="none" stroke="#525252" stroke-dasharray="5 4" marker-end="url(#a)"/>
${text(264, 340, "visitor runs", 12, 'text-anchor="end" fill="#525252"')}`);

// Experiment charts
const pct = (v) => `${(v * 100).toFixed(1)}%`;
const bar = (y, label, s, fill) =>
  text(20, y + 21, label) + `<rect x="150" y="${y}" width="${600 * s.success_rate}" height="30" fill="${fill}"/>` +
  text(160 + 600 * s.success_rate, y + 21, `${pct(s.success_rate)} (${s.passed}/${s.trials})`);
const pts = (v) => `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)}`;
const x = (v) => 150 + ((v + 0.25) / 0.5) * 600;
const results = page(900, 330, `
${text(20, 34, "Recorded experiment: trials passed on 32 held-out cases (real language model)", 17, 'font-weight="600"')}
${bar(60, "Original prompt", c.baseline, "#737373")}${bar(100, "New prompt", c.candidate, "#171717")}
${text(20, 176, `Difference ${pts(c.difference)} points, 95% interval ${pts(c.ci_low)} to ${pts(c.ci_high)}. Improvement is not established.`, 15)}
<line x1="150" x2="750" y1="250" y2="250" stroke="#d4d4d4"/>
<line x1="${x(0)}" x2="${x(0)}" y1="215" y2="270" stroke="#171717"/>${text(x(0), 290, "no change", 12, mid)}
<line x1="${x(-c.margin)}" x2="${x(-c.margin)}" y1="215" y2="270" stroke="#b91c1c" stroke-dasharray="4 3"/>${text(x(-c.margin), 208, "−5 point margin", 12, mid)}
<line x1="${x(c.ci_low)}" x2="${x(c.ci_high)}" y1="238" y2="238" stroke="#171717" stroke-width="5"/>
<circle cx="${x(c.difference)}" cy="238" r="7"/>
${text(20, 320, "The new prompt names the log messages the simulator writes: a simulator-specific advantage.", 12, 'fill="#525252"')}`);

const count = (k) => c.cases.filter((r) => r.change === k).length;
const groups = {};
for (const r of c.cases) {
  const name = r.case_id.replace(/^[a-z]+-\d+-/, "").replaceAll("_", " ");
  const g = (groups[name] ??= { n: 0, a: 0, b: 0 });
  g.n += 3; g.a += Math.round(r.baseline_rate * 3); g.b += Math.round(r.candidate_rate * 3);
}
const rows = Object.entries(groups);
const categories = page(900, 100 + rows.length * 54, `
${text(20, 34, `By category: ${count("improved")} cases improved, ${count("regressed")} regressed, ${count("unchanged")} unchanged`, 17, 'font-weight="600"')}
${text(20, 58, "Grey: original prompt. Black: new prompt. Passed trials out of trials.", 12, 'fill="#525252"')}
${rows.map(([name, g], i) => {
  const y = 80 + i * 54;
  return text(20, y + 25, name) +
    `<rect x="220" y="${y}" width="${(500 * g.a) / g.n}" height="18" fill="#a3a3a3"/><rect x="220" y="${y + 21}" width="${(500 * g.b) / g.n}" height="18" fill="#171717"/>` +
    text(230 + (500 * g.a) / g.n, y + 14, `${g.a}/${g.n}`, 12) + text(230 + (500 * g.b) / g.n, y + 35, `${g.b}/${g.n}`, 12);
}).join("")}`);

const browser = await chromium.launch({ channel: "chrome" });
const view = await browser.newPage({ deviceScaleFactor: 2 });
for (const [name, svg] of Object.entries({ architecture, "experiment-results": results, "experiment-categories": categories })) {
  writeFileSync(`${out}/${name}.svg`, svg);
  await view.setContent(`<body style="margin:0">${svg}</body>`);
  await view.locator("svg").screenshot({ path: `${out}/${name}.png` });
}
await browser.close();
console.log(rows);
