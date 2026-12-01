// The screencast's take (V1): one Chromium page, one recording, driven through beats.json on a fresh clone of this
// repo and the demo set only (demo/heather/, Heather Reilly's photographs, published with her consent). Nothing here
// changes the engine, and nothing calls a model: the eval beat re-scores the stored predictions (eval score).
//
// Terminal beats are honest: each command runs for real, in the clone, at the moment it is typed, and its output is
// printed to an HTML terminal line by line as it arrives. The one change to that output is the clone's absolute path,
// shown as the repo root (./), so no machine's home folder is in frame. Browser beats drive the real review server
// (python3 -m photocuration review) on a free localhost port; the removal and the crop are real writes in the clone.
// The examples (which duplicate group, which pick to remove, which upscale pair) are named in beats.json.
//
// It adds to each page a visible cursor (a ring that follows the real mouse events) and two sync flashes (white, then
// black, logged at the black) so render.mjs can find the recording's clock to the frame. The log is events.json.
//
// Run through take.sh. Env: CLONE (the fresh clone), TAKE_DIR (out), PORT (the review server's, already running),
// FONTS (fira-sans-400/500-latin.woff2, ibm-plex-mono-400-latin.woff2), PW_DIR (a folder with playwright installed).
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, resolve } from "node:path";

const env = (k) => { const v = process.env[k]; if (!v) throw new Error(`${k} is not set`); return v; };
const CLONE = resolve(env("CLONE")), TAKE = resolve(env("TAKE_DIR")), PORT = env("PORT"), FONTS = resolve(env("FONTS"));
const { chromium } = createRequire(resolve(env("PW_DIR")) + "/")("playwright");
const BASE = `http://127.0.0.1:${PORT}`;
const DSF = 1.5; // Playwright video ignores deviceScaleFactor; the browser flag below makes the pixels real
const VIEW = { width: 1280, height: 636 }; // 1920 × 954 recorded; render.mjs adds the 126 px caption band below
const beats = JSON.parse(readFileSync(new URL("./beats.json", import.meta.url), "utf8")).beats;
for (const f of ["fira-sans-400-latin.woff2", "ibm-plex-mono-400-latin.woff2"]) if (!existsSync(join(FONTS, f))) throw new Error(`fonts: ${f} missing in ${FONTS}`);
mkdirSync(TAKE, { recursive: true });

const events = [];
const log = (type, data = {}) => {
  const e = { t: Date.now(), type, ...data };
  events.push(e);
  console.log(`${new Date(e.t).toISOString().slice(11, 23)} ${type}${data.id ? " " + data.id : ""}`);
  return e;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// The cursor: a ring that follows the mouse events Playwright sends (as fde-poc's record.mjs).
const CURSOR = () => {
  const make = () => {
    if (document.getElementById("__video_cursor")) return;
    const d = document.createElement("div");
    d.id = "__video_cursor";
    Object.assign(d.style, {
      position: "fixed", left: "-60px", top: "-60px", width: "26px", height: "26px", marginLeft: "-13px", marginTop: "-13px",
      borderRadius: "50%", background: "rgba(247,148,30,0.30)", border: "3px solid #F7941E", zIndex: "2147483647",
      pointerEvents: "none", transition: "transform 120ms ease-out, opacity 400ms", boxSizing: "border-box",
    });
    document.documentElement.appendChild(d);
    let idle;
    addEventListener("mousemove", (e) => {
      d.style.left = e.clientX + "px"; d.style.top = e.clientY + "px"; d.style.opacity = "1";
      clearTimeout(idle); idle = setTimeout(() => { d.style.opacity = "0"; }, 2500);
    }, true);
    addEventListener("mousedown", () => { d.style.transform = "scale(0.65)"; }, true);
    addEventListener("mouseup", () => { d.style.transform = "scale(1)"; }, true);
  };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", make);
  else make();
};

// The terminal: a page with a prompt, typed commands and printed lines; it scrolls like a terminal.
const TERMINAL = `<!doctype html><meta charset="utf-8"><title>photo-curation</title><style>
@font-face { font-family: Mono; src: url(file://${FONTS}/ibm-plex-mono-400-latin.woff2); }
* { box-sizing: border-box; margin: 0; }
html, body { height: 100%; background: #1c1b19; }
#t { height: 100%; overflow: hidden; padding: 22px 26px 30px; font: 15px/1.5 Mono, monospace; color: #e8e4dc; white-space: pre-wrap; word-break: break-all; }
.p { color: #F7941E; } .c { color: #fff; } .l { padding: 0 6px; margin: 0 -6px; border-radius: 3px; transition: background 300ms; }
.l.mark { background: rgba(247,148,30,0.26); color: #fff; }
.k { display: inline-block; width: 9px; height: 18px; background: #e8e4dc; vertical-align: -3px; animation: b 1s steps(1) infinite; }
@keyframes b { 50% { opacity: 0; } }
</style><div id="t"></div><script>
const t = document.getElementById("t");
let line = null;
function prompt() { line = document.createElement("div"); line.className = "l"; line.innerHTML = '<span class="p">photo-curation $ </span><span class="c"></span><span class="k"></span>'; t.appendChild(line); bottom(); }
function bottom() { t.scrollTop = t.scrollHeight; }
window.term = {
  ready: async () => { await document.fonts.ready; await Promise.all([...document.fonts].map((f) => f.load())); prompt(); return [...document.fonts].map((f) => f.status); },
  type: async (s) => { const c = line.querySelector(".c"); for (const ch of s) { c.textContent += ch; await new Promise((r) => setTimeout(r, 30 + Math.random() * 25)); } },
  enter: () => { line.querySelector(".k").remove(); },
  print: (s) => { const d = document.createElement("div"); d.className = "l"; d.textContent = s || " "; t.appendChild(d); bottom(); },
  done: () => prompt(),
  clear: () => { t.innerHTML = ""; },
  mark: (re, scroll) => {
    const r = new RegExp(re); let first = null;
    for (const d of t.querySelectorAll(".l")) { const on = r.test(d.textContent); d.classList.toggle("mark", on); if (on && !first) first = d; }
    if (first && scroll === "to") t.scrollTo({ top: Math.max(0, first.offsetTop - 60), behavior: "smooth" });
    if (scroll === "bottom") t.scrollTo({ top: t.scrollHeight, behavior: "smooth" });
    return !!first;
  },
  size: (px) => { t.style.fontSize = px + "px"; },
  unmark: () => t.querySelectorAll(".mark").forEach((d) => d.classList.remove("mark")),
};
</script>`;
const termFile = join(TAKE, "terminal.html");
writeFileSync(termFile, TERMINAL);

const browser = await chromium.launch({ args: [`--force-device-scale-factor=${DSF}`] });
const rawDir = join(TAKE, "raw");
const ctx = await browser.newContext({
  viewport: VIEW, deviceScaleFactor: DSF, colorScheme: "light",
  recordVideo: { dir: rawDir, size: { width: VIEW.width * DSF, height: VIEW.height * DSF } },
});
await ctx.addInitScript(CURSOR);
const page = await ctx.newPage();
const mouse = { x: 640, y: 320 };
async function glide(x, y, ms = 700) {
  const steps = Math.max(8, Math.round(ms / 16));
  await page.mouse.move(x, y, { steps });
  mouse.x = x; mouse.y = y;
}
async function clickAt(x, y) { await glide(x, y); await sleep(250); await page.mouse.down(); await sleep(90); await page.mouse.up(); }
async function clickEl(loc) {
  await loc.scrollIntoViewIfNeeded();
  const b = await loc.boundingBox();
  if (!b) throw new Error("not on screen");
  await clickAt(b.x + b.width / 2, b.y + b.height / 2);
}
async function flash() {
  await page.evaluate(() => {
    const d = document.createElement("div");
    d.id = "__flash";
    Object.assign(d.style, { position: "fixed", inset: "0", background: "#fff", zIndex: "2147483646" });
    document.documentElement.appendChild(d);
  });
  await sleep(700);
  await page.evaluate(() => { document.getElementById("__flash").style.background = "#000"; });
  log("flash");
  await sleep(500);
  await page.evaluate(() => document.getElementById("__flash").remove());
}

// The terminal's command runner: type it, run it in the clone, print what it prints as it prints it.
const show = (s) => s.split(CLONE + "/").join("").split(CLONE).join(".");
async function terminal() {
  await page.goto("file://" + termFile);
  const fonts = await page.evaluate(() => window.term.ready());
  if (!fonts.length || fonts.some((f) => f !== "loaded")) throw new Error(`terminal fonts: ${fonts}`);
}
async function run(cmd, { pause = 450, pace = 45 } = {}) {
  await page.evaluate((c) => window.term.type(c), cmd);
  await sleep(pause);
  await page.evaluate(() => window.term.enter());
  const out = [];
  await new Promise((done, fail) => {
    const p = spawn("/bin/bash", ["-c", cmd], { cwd: CLONE, env: { ...process.env, PYTHONUNBUFFERED: "1", COLUMNS: "120" } });
    let buf = "", queue = Promise.resolve();
    const emit = (l) => { out.push(l); queue = queue.then(() => page.evaluate((s) => window.term.print(s), show(l))).then(() => sleep(pace)); };
    const take = (d) => { buf += d; let i; while ((i = buf.indexOf("\n")) >= 0) { emit(buf.slice(0, i)); buf = buf.slice(i + 1); } };
    p.stdout.on("data", take); p.stderr.on("data", take);
    p.on("error", fail);
    p.on("close", (code) => { if (buf) emit(buf); queue.then(() => (code === 0 ? done() : fail(new Error(`${cmd}: exit ${code}\n${out.join("\n")}`)))); });
  });
  await page.evaluate(() => window.term.done());
  writeFileSync(join(TAKE, "terminal.log"), `$ ${cmd}\n${out.join("\n")}\n`, { flag: "a" });
  return out;
}
const mark = (re, scroll) => page.evaluate(([r, s]) => window.term.mark(r, s), [re, scroll]);
const codeOf = (g, f) => {
  const want = sha(f);
  const row = readFileSync(join(CLONE, "out/galleries", g, "manifest.tsv"), "utf8").split("\n").map((l) => l.split("\t")).find((r) => r[1] === want);
  if (!row) throw new Error(`${f} is not in ${g}`);
  return row[0];
};
const sha = (f) => createHash("sha256").update(readFileSync(join(CLONE, f))).digest("hex");
async function smoothScrollTo(y, ms = 1400) {
  await page.evaluate(async ([y, ms]) => {
    const y0 = scrollY, t0 = performance.now();
    await new Promise((r) => { const f = (t) => { const k = Math.min(1, (t - t0) / ms), e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2; scrollTo(0, y0 + (y - y0) * e); k < 1 ? requestAnimationFrame(f) : r(); }; requestAnimationFrame(f); });
  }, [y, ms]);
}
const beat = (id) => { if (!beats.some((b) => b.id === id)) throw new Error(`no beat ${id}`); log("beat", { id }); };

// The story.
await page.goto("about:blank");
await sleep(800);
await flash();
await terminal();
await sleep(600);

beat("archive");
await run("ls demo/heather/eval | wc -l");
await sleep(400);
await run("ls demo/heather/old-vs-original | head -8");
await sleep(3000);

beat("demo");
const demoOut = await run("python3 -m photocuration demo", { pace: 60 });
const ingest = demoOut.map((l) => l.match(/^ingest: (\d+) files/)).find(Boolean);
if (!ingest) throw new Error("demo: no ingest line");
log("demo-files", { files: Number(ingest[1]) });
for (const b of beats) for (const q of b.demo_quotes ?? []) if (!demoOut.join("\n").includes(q)) throw new Error(`demo: "${q}" (beat ${b.id}) is not in the output`);
await sleep(1200);

beat("paired");
await mark("old versions:|paired with their original|original proposed as the keeper", "bottom");
await sleep(4800);

beat("missed");
await mark("missed:", "bottom");
await sleep(3800);

beat("dupes");
await page.goto(`${BASE}/galleries/rings/dupes`, { waitUntil: "networkidle" });
await glide(640, 120);
await sleep(1200);
for (const f of ["old-vs-original/695975b54028-old.jpg", "old-vs-original/59fa4870f7e0-original.jpg"]) {
  const fig = page.locator(`figure[data-sha="${sha("demo/heather/" + f)}"]`);
  const b = await fig.boundingBox();
  if (!b) throw new Error(`dupes: ${f} not on screen`);
  await glide(b.x + b.width / 2, b.y + b.height * 0.4, 900);
  await sleep(2200);
}
await sleep(1200);

beat("quality");
await page.goto(`${BASE}/quality.html`, { waitUntil: "networkidle" });
await glide(420, 30);
await sleep(1600);
const hd = await page.evaluate(() => document.querySelector("header").offsetHeight);
for (const h of await page.locator("#rings h3").all()) {
  const y = await h.evaluate((el) => el.getBoundingClientRect().top + scrollY);
  await smoothScrollTo(y - hd - 8, 1100);
  await sleep(1500);
}
await sleep(500);

beat("sheet");
await page.goto(`${BASE}/sheets/001.jpg`, { waitUntil: "load" });
await sleep(3000);
await clickAt(560, 250); // Chrome's image view: a click zooms to 100%
await sleep(1200);
await page.evaluate(() => window.scrollTo({ top: 0, left: 0 }));
await smoothScrollTo(500, 3500);
await sleep(1500);

beat("picks");
const pick = sha("demo/heather/eval/10546ffe9c67.jpg"); // R009, label removed in evals/jewelry/labels.tsv
await page.goto(`${BASE}/galleries/rings/`, { waitUntil: "networkidle" });
await glide(640, 300);
await sleep(2000);
await smoothScrollTo(900, 2500);
await sleep(800);
await smoothScrollTo(0, 1500);
await sleep(1200);

beat("remove");
const fig = page.locator(`figure[data-sha="${pick}"]`);
await clickEl(fig.locator("img"));
await sleep(1500);
await clickEl(page.locator("#save"));
await page.waitForLoadState("load");
await page.waitForFunction(() => /1 removed so far/.test(document.querySelector(".note")?.textContent ?? ""));
await glide(560, 110, 500);
await sleep(3000);

beat("log");
await terminal();
await sleep(400);
const removed = await run("cat out/galleries/rings/process/removed.tsv");
if (removed.length !== 2 || !removed[1].includes("10546ffe9c67")) throw new Error(`removed.tsv: ${removed.join(" | ")}`);
await sleep(600);
await run("grep -E '^id|10546ffe9c67' evals/jewelry/labels.tsv");
await mark("10546ffe9c67");
await sleep(4500);

beat("upscale");
await page.goto(`${BASE}/upscale-qc.html`, { waitUntil: "networkidle" });
await sleep(1200);
const sec = page.locator("section", { has: page.locator("h3", { hasText: "bef5bf2706b1" }) });
const uy = await sec.evaluate((el) => el.getBoundingClientRect().top + scrollY);
const uhd = await page.evaluate(() => document.querySelector("header").offsetHeight);
await smoothScrollTo(uy - uhd - 4, 1800);
await sleep(1200);
const pair = await sec.locator("img").all();
for (const im of pair) {
  const b = await im.boundingBox();
  await glide(b.x + b.width / 2, b.y + Math.min(b.height / 2, 260), 900);
  await sleep(2200);
}
await sleep(1500);

beat("crop");
await page.goto(`${BASE}/crop/`, { waitUntil: "networkidle" });
await sleep(1500);
const cropCode = codeOf("rings", "demo/heather/eval/17da7ad08831.jpg");
await clickEl(page.locator(`a[href="/crop/${cropCode}"]`));
await page.waitForURL(new RegExp(`/crop/${cropCode}$`));
await page.waitForFunction(() => document.getElementById("cv").width > 50);
await sleep(1300);
const cv = await page.locator("#cv").boundingBox();
// The crop frame starts on the whole photo: take the corners in.
const corner = async (fx, fy, tx, ty) => {
  await glide(cv.x + cv.width * fx, cv.y + cv.height * fy, 600);
  await sleep(200);
  await page.mouse.down();
  await page.mouse.move(cv.x + cv.width * tx, cv.y + cv.height * ty, { steps: 40 });
  await page.mouse.up();
  await sleep(600);
};
await corner(0.002, 0.002, 0.16, 0.14);
await corner(0.998, 0.998, 0.86, 0.88);
const br = await page.locator("#br").boundingBox();
await glide(br.x + br.width / 2, br.y + br.height / 2, 600);
await page.mouse.down();
await page.mouse.move(br.x + br.width * 0.58, br.y + br.height / 2, { steps: 25 });
await page.mouse.up();
await sleep(800);
await clickEl(page.locator("#save"));
await page.waitForFunction(() => (document.getElementById("status")?.textContent ?? "").trim().length > 0);
await sleep(3000);

beat("score");
await terminal();
await page.evaluate(() => window.term.size(12.5));
await sleep(400);
const score = await run("python3 -m photocuration eval score", { pace: 70 });
// The captions quote this table (beats.json): a take whose numbers differ from the captions is thrown away.
for (const b of beats) for (const q of b.quotes ?? []) if (!score.join("\n").includes(q)) throw new Error(`eval score: "${q}" (beat ${b.id}) is not in the table`);
await mark("^(as run|pick-v2)");
await sleep(5000);

beat("caught");
await mark("^pick-v2");
await sleep(4500);

log("story-end");
await sleep(300);
await flash();
await sleep(600);
const video = page.video();
await ctx.close();
await browser.close();
const raw = await video.path();
const dest = join(TAKE, "take.webm");
writeFileSync(dest, readFileSync(raw));
writeFileSync(join(TAKE, "events.json"), JSON.stringify({ dsf: DSF, view: VIEW, base: BASE, video: "take.webm", events }, null, 2));
console.log(`take: ${dest}`);
