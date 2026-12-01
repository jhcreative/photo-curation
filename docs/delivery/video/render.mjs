// The screencast's render (V1): a take (record.mjs's recording and log) and beats.json in; the EDL, the caption
// frames, the MP4, the captions (SRT) and the stills out. All the judgement lives in beats.json and the EDL it becomes
// (edl.json); everything after it is mechanism, so a caption fix re-renders without a reshoot:
//   PW_DIR=... FONTS=... node render.mjs <take-dir> <out-dir>
// Adapted from fde-poc's app/frontend/video/render.mjs for one recording instead of five: one sync flash pair gives
// the recording's clock; the frame is the recording (1920 × 954) over a 126 px caption band. Silent: no music, no voice.
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

const [takeArg, outArg] = process.argv.slice(2);
if (!takeArg || !outArg) throw new Error("usage: node render.mjs <take-dir> <out-dir>");
const env = (k) => { const v = process.env[k]; if (!v) throw new Error(`${k} is not set`); return v; };
const { chromium } = createRequire(resolve(env("PW_DIR")) + "/")("playwright");
const FONTS = resolve(env("FONTS"));
const TAKE = resolve(takeArg), OUT = resolve(outArg);
const FRAMES = join(OUT, "frames"), STILLS = join(OUT, "stills");
mkdirSync(FRAMES, { recursive: true });
mkdirSync(STILLS, { recursive: true });
const script = JSON.parse(readFileSync(new URL("./beats.json", import.meta.url), "utf8"));
const take = JSON.parse(readFileSync(join(TAKE, "events.json"), "utf8"));
const W = 1920, H = 1080, BAND = 126, FPS = 30;
const VH = H - BAND;
const NAME = "photo-curation-demo";

// 1. Sync: the frames where the recording goes from the white flash to black.
function darkFrames(file) {
  const out = execFileSync("ffmpeg", ["-hide_banner", "-nostats", "-i", file, "-vf", "scale=64:-1,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"], { encoding: "utf8", maxBuffer: 1 << 28, stdio: ["ignore", "pipe", "ignore"] });
  const frames = [];
  let t = null;
  for (const line of out.split("\n")) {
    const m = line.match(/pts_time:([\d.]+)/);
    if (m) t = Number(m[1]);
    const y = line.match(/YAVG=([\d.]+)/);
    if (y && t != null) frames.push({ t, y: Number(y[1]) });
  }
  if (frames.length < 50) throw new Error(`${file}: only ${frames.length} frames read`);
  const starts = [];
  for (let i = 1; i < frames.length; i++) if (frames[i - 1].y > 200 && frames[i - 1].y - frames[i].y > 150 && (!starts.length || frames[i].t - starts.at(-1) > 2)) starts.push(frames[i].t);
  return { starts, duration: frames.at(-1).t };
}
const flashes = take.events.filter((e) => e.type === "flash");
if (flashes.length !== 2) throw new Error(`expected 2 flashes in the log, found ${flashes.length}`);
const video = join(TAKE, take.video);
const { starts, duration } = darkFrames(video);
if (starts.length !== 2) throw new Error(`expected 2 flashes in the video, found ${starts.length} (${starts.join(", ")})`);
const zero = flashes[0].t / 1000 - starts[0]; // the wall-clock second at the recording's t=0
const drift = starts[1] - (flashes[1].t / 1000 - zero);
console.log(`sync: flashes at ${starts.map((s) => s.toFixed(2)).join(" and ")} s, drift ${Math.round(drift * 1000)} ms`);

// 2. The EDL: the story's span in the recording, the beats inside it, each with its caption.
const beatEvents = take.events.filter((e) => e.type === "beat");
const end = take.events.find((e) => e.type === "story-end");
if (!end || beatEvents.length !== script.beats.length) throw new Error("the take is incomplete");
const main = { in: beatEvents[0].t / 1000 - zero - 0.4, out: end.t / 1000 - zero + 0.3 };
const dur = +(main.out - main.in).toFixed(3);
// A caption's {files} is the file count from the take's own demo output (record.mjs logs it).
const files = take.events.find((e) => e.type === "demo-files")?.files;
const fill = (c) => { if (c.includes("{files}") && !files) throw new Error("no demo file count in the take"); return c.replaceAll("{files}", String(files)); };
const segments = beatEvents.map((e, i) => {
  const b = script.beats.find((x) => x.id === e.id);
  const s = i === 0 ? 0 : e.t / 1000 - zero - main.in;
  const t = i + 1 < beatEvents.length ? beatEvents[i + 1].t / 1000 - zero - main.in : dur;
  return { beat: b.id, start: +s.toFixed(3), end: +t.toFixed(3), caption: fill(b.caption) };
});
const open = script.cards.open, close = script.cards.close;
const edl = {
  title: open.title,
  output: { width: W, height: H, fps: FPS, codec: "h264 High, yuv420p, bt709, faststart", audio: "silent AAC (no music, no voice)" },
  music: null,
  take: { recorded: new Date(beatEvents[0].t).toISOString(), base: take.base, dsf: take.dsf, view: take.view },
  source: { file: take.video, in_s: +main.in.toFixed(3), out_s: +main.out.toFixed(3), flash_s: starts, drift_ms: Math.round(drift * 1000), duration_s: duration },
  layout: { recording: { x: 0, y: 0, w: W, h: VH }, caption_band: { y: VH, h: BAND } },
  examples: script.examples,
  cards: { open, close },
  main: { duration_s: dur },
  segments,
};
writeFileSync(join(OUT, "edl.json"), JSON.stringify(edl, null, 2));

// 3. The caption bands and the two cards, drawn in HTML and captured as frames, with the runt check (PQ-5e).
const css = `
@font-face { font-family: Fira; font-weight: 400; src: url(file://${FONTS}/fira-sans-400-latin.woff2); }
@font-face { font-family: Fira; font-weight: 500; src: url(file://${FONTS}/fira-sans-500-latin.woff2); }
* { box-sizing: border-box; margin: 0; }
html, body { background: #1c1b19; font-family: Fira, sans-serif; overflow: hidden; }
.band { width: ${W}px; height: ${BAND}px; display: flex; align-items: center; justify-content: center; padding: 0 80px; border-top: 3px solid #F7941E; }
.caption { color: #fff; font-size: 36px; line-height: 1.3; font-weight: 500; text-align: center; text-wrap: balance; max-width: 1760px; }
.card { width: ${W}px; height: ${H}px; display: flex; flex-direction: column; justify-content: center; padding: 0 200px; }
.card h1 { color: #fff; font-size: 84px; font-weight: 500; line-height: 1.1; margin-bottom: 44px; }
.card p { color: #d8d4cc; font-size: 36px; line-height: 1.45; text-wrap: balance; max-width: 1400px; font-weight: 400; }
.card .rule { width: 96px; height: 6px; background: #F7941E; margin-bottom: 40px; }
.card .link { color: #F7941E; font-size: 34px; font-weight: 500; margin-top: 56px; letter-spacing: .01em; }
`;
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const bandHtml = (c) => `<!doctype html><meta charset="utf-8"><style>${css}</style><body><div class="band"><div class="caption">${esc(c)}</div></div></body>`;
const cardHtml = (c) => `<!doctype html><meta charset="utf-8"><style>${css}</style><body><div class="card"><div class="rule"></div><h1>${esc(c.title)}</h1>${c.lines.map((l) => `<p>${esc(l)}</p>`).join("")}${c.link ? `<div class="link">${esc(c.link)}</div>` : ""}</div></body>`;

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: W, height: H } });
const runtLog = [];
let runts = 0;
async function shot(html, file, size) {
  const htmlFile = file.replace(/\.png$/, ".html");
  writeFileSync(htmlFile, html);
  await page.setViewportSize(size);
  await page.goto("file://" + htmlFile, { waitUntil: "load" });
  await page.evaluate(() => Promise.all([...document.fonts].map((f) => f.load().catch(() => {}))));
  const fonts = await page.evaluate(() => [...document.fonts].map((f) => `${f.family} ${f.weight} ${f.status}`));
  if (!fonts.length || fonts.some((f) => !f.endsWith("loaded"))) throw new Error(`fonts: ${fonts.join(", ")}`);
  const r = await page.evaluate(() => {
    // Words per rendered line, for every block; a last line of one or two words is a runt.
    const bad = [], checked = [];
    for (const el of document.querySelectorAll(".caption, .card p, .card h1, .card .link")) {
      const lines = new Map();
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        let off = 0;
        for (const w of n.textContent.split(/(\s+)/)) {
          if (w.trim()) {
            const wr = document.createRange();
            wr.setStart(n, off); wr.setEnd(n, off + w.length);
            const top = Math.round(wr.getClientRects()[0]?.top ?? 0);
            lines.set(top, (lines.get(top) ?? 0) + 1);
          }
          off += w.length;
        }
      }
      const counts = [...lines.entries()].sort((a, b) => a[0] - b[0]).map((e) => e[1]);
      checked.push(`${counts.join("+")} words`);
      if (counts.length > 1 && counts.at(-1) <= 2) bad.push(el.textContent);
      if (el.classList.contains("caption") && counts.length > 1) bad.push(`two lines: ${el.textContent}`);
    }
    return { bad, checked };
  });
  runtLog.push(`${file.split("/").pop()}: ${r.checked.join(", ")}`);
  if (!r.checked.length) throw new Error(`runt check found no text in ${file}`);
  if (r.bad.length) { runts++; console.log(`RUNT in ${file}: ${r.bad.join(" | ")}`); }
  await page.screenshot({ path: file });
}
const bandFiles = [];
for (const [i, seg] of segments.entries()) {
  const f = join(FRAMES, `band-${String(i + 1).padStart(2, "0")}-${seg.beat}.png`);
  await shot(bandHtml(seg.caption), f, { width: W, height: BAND });
  bandFiles.push(f);
}
await shot(cardHtml(open), join(FRAMES, "card-open.png"), { width: W, height: H });
await shot(cardHtml(close), join(FRAMES, "card-close.png"), { width: W, height: H });
await browser.close();
writeFileSync(join(OUT, "runt-check.txt"), runtLog.join("\n") + "\n");
console.log(`runt check: ${runtLog.length} frames checked, ${runts} with a runt or a second line`);
if (runts) throw new Error("fix the captions (beats.json) before rendering");

// 4. ffmpeg: the recording trimmed to the story, the bands under it, the cards around it.
writeFileSync(join(FRAMES, "bands.txt"), segments.map((s, i) => `file '${bandFiles[i]}'\nduration ${(s.end - s.start).toFixed(3)}`).join("\n") + `\nfile '${bandFiles.at(-1)}'\n`);
const total = open.seconds + dur + close.seconds;
const f = [
  `[0:v]trim=start=${main.in.toFixed(3)}:duration=${dur},setpts=PTS-STARTPTS,fps=${FPS},scale=${W}:${VH}:flags=lanczos,pad=${W}:${H}:0:0:color=0x1c1b19,format=yuv420p[rec]`,
  `[1:v]fps=${FPS},format=yuv420p,trim=duration=${dur},setpts=PTS-STARTPTS[bands]`,
  `[rec][bands]overlay=0:${VH}:eof_action=repeat,setsar=1[main]`,
  `[2:v]format=yuv420p,setsar=1[co]`, `[3:v]format=yuv420p,setsar=1[cc]`,
  `[co][main][cc]concat=n=3:v=1:a=0[out]`,
];
writeFileSync(join(FRAMES, "filter.txt"), f.join(";\n"));
const mp4 = join(OUT, `${NAME}.mp4`);
execFileSync("ffmpeg", ["-hide_banner", "-y", "-i", video, "-f", "concat", "-safe", "0", "-i", join(FRAMES, "bands.txt"),
  "-loop", "1", "-framerate", String(FPS), "-t", String(open.seconds), "-i", join(FRAMES, "card-open.png"),
  "-loop", "1", "-framerate", String(FPS), "-t", String(close.seconds), "-i", join(FRAMES, "card-close.png"),
  "-f", "lavfi", "-t", String(total), "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
  "-filter_complex_script", join(FRAMES, "filter.txt"), "-map", "[out]", "-map", "4:a",
  "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", process.env.CRF ?? "23", "-pix_fmt", "yuv420p", "-r", String(FPS),
  "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
  "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", mp4], { stdio: ["ignore", "ignore", "inherit"] });

// 5. Captions as data: the SRT, cards included, on the final timeline.
const ts = (s) => {
  const ms = Math.round(s * 1000), p = (x, k = 2) => String(x).padStart(k, "0");
  return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`;
};
const cues = [
  { s: 0, e: open.seconds, text: [open.title, ...open.lines, open.link].filter(Boolean).join("\n") },
  ...segments.map((s) => ({ s: s.start + open.seconds, e: s.end + open.seconds, text: s.caption })),
  { s: open.seconds + dur, e: total, text: [close.title, ...close.lines, close.link].filter(Boolean).join("\n") },
];
writeFileSync(join(OUT, `${NAME}.srt`), cues.map((c, i) => `${i + 1}\n${ts(c.s)} --> ${ts(c.e)}\n${c.text}\n`).join("\n"));

// 6. Stills from the MP4 itself: the open card (the README still), then the middle of the beats named in STILLS.
const STILL_BEATS = (process.env.STILLS ?? "dupes,picks,upscale,score").split(",");
const grab = (t, name) => {
  const mmss = `${String(Math.floor(t / 60)).padStart(2, "0")}${String(Math.floor(t % 60)).padStart(2, "0")}`;
  const file = join(STILLS, `still-${mmss}-${name}.png`);
  execFileSync("ffmpeg", ["-hide_banner", "-loglevel", "error", "-y", "-ss", t.toFixed(3), "-i", mp4, "-frames:v", "1", file]);
  return file;
};
const stills = [grab(open.seconds / 2, "open-card")];
for (const id of STILL_BEATS) {
  const s = segments.find((x) => x.beat === id);
  if (s) stills.push(grab(open.seconds + s.start + (s.end - s.start) * (Number(process.env[`STILL_AT_${id}`]) || 0.75), id));
}
const mb = statSync(mp4).size / 1e6;
console.log(`render: ${mp4}, ${total.toFixed(1)} s, ${mb.toFixed(1)} MB; stills: ${stills.map((s) => s.split("/").pop()).join(", ")}`);
