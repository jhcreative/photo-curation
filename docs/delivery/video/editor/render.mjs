#!/usr/bin/env node
/**
 * render.mjs: the editor clip's renderer (Henry, 2026-12-05). A copy of the Tailor series renderer
 * (tailor demo/images-showcase: demo/scripts/render-series-v2.mjs, the DEMO-10 machinery) with the JHC series frame
 * (frame/frame.html: top band mark + name | series, bottom band location | info, ink #1c1b19) and three window
 * components in place of the title slide: `payoff` (before and after), `cover` (a file on black) and `end-card`.
 * Everything else is the series renderer as it was: 1x only, view keys eased in-out cubic inside the window and never
 * past source pixels, the frame rendered once per band state by Chromium, two-pass linear loudnorm on the licensed
 * track's region, bitexact x264, a render.json with both hashes. The phone beat and the events cursor are dropped
 * (no phone in this film; the cursor is drawn in the take).
 *
 *   node render.mjs --edl edl.json --out out/<name>.mp4 [--work <dir>] [--keep]
 *
 * Gates: EDL tiling and 1x; source, asset and music sha256; licence present; every view inside the source and not
 * upscaled; frame faces resolved; the label clears the info by 40 px; the end card leaves x >= 1000 clear.
 */
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from '@playwright/test';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRAME = path.resolve(HERE, 'frame/frame.html');
const FFMPEG = process.env.FFMPEG_BIN || '/opt/homebrew/bin/ffmpeg';
const FPS = 30;
const GEO = {
  '16:9': { W: 1920, H: 1080, win: { x: 0, y: 88, w: 1920, h: 880 }, q: '169', gap: 40 },
};
function die(m) { console.error(`render: ${m}`); process.exit(1); }
const sha256 = (p) => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const frameOf = (ms) => Math.round((ms * FPS) / 1000);

const args = { edl: null, out: null, work: null, keep: false };
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i];
  if (a === '--edl') args.edl = process.argv[++i];
  else if (a === '--out') args.out = process.argv[++i];
  else if (a === '--work') args.work = process.argv[++i];
  else if (a === '--keep') args.keep = true;
  else die(`unknown argument ${a}`);
}
if (!args.edl || !args.out) die('usage: render-series.mjs --edl <json> --out <mp4> [--work <dir>] [--keep]');
const edlPath = path.resolve(args.edl);
const edlDir = path.dirname(edlPath);
const edl = JSON.parse(fs.readFileSync(edlPath, 'utf8'));
const geo = GEO[edl.output.aspect];
if (!geo) die(`unknown aspect ${edl.output.aspect}`);
const { win } = geo;
const winAspect = win.h / win.w;

// ---- validate ---------------------------------------------------------------------------------------------
const errors = [];
if (/"rate"\s*:/.test(JSON.stringify(edl))) errors.push('a "rate" field exists; playback is always 1x');
const v1 = edl.events.filter((e) => e.track === 'v1').sort((a, b) => a.at - b.at);
const labels = edl.events.filter((e) => e.track === 'label').sort((a, b) => a.at - b.at);
for (const e of edl.events) if (['chip', 'lower-third', 'caption', 'sticker'].includes(e.component) || e.track === 'cap') errors.push(`${e.id}: not in the series grammar (§9: labels only)`);
let cur = 0;
for (const e of v1) {
  if (e.at !== cur) errors.push(`v1 gap/overlap at ${e.id}`);
  cur += e.dur;
  if (e.type === 'component') { if (!((e.component === 'payoff' && e.params?.before && e.params?.after) || (e.component === 'cover' && e.params?.src) || (e.component === 'end-card' && e.params?.tagline && e.params?.url))) errors.push(`${e.id}: unknown component`); continue; }
  if (e.speed !== undefined || e.phone) errors.push(`${e.id}: no speed and no phone beat in this film (1x only)`);
  if (e.out - e.in !== e.dur) errors.push(`${e.id}: dur != out - in`);
  const s = edl.source.videos[e.src];
  if (!s) { errors.push(`${e.id}: unknown src`); continue; }
  const [sw, sh] = s.size;
  for (const k of e.view) {
    const kh = k.w * winAspect;
    if (k.w < win.w - 0.5) errors.push(`${e.id}: view at ${k.t} upscales (${(win.w / k.w).toFixed(3)}x)`);
    if (k.x < -0.5 || k.x + k.w > sw + 0.5 || k.y < -0.5 || k.y + kh > sh + 0.5) errors.push(`${e.id}: view at ${k.t} leaves the source`);
    if (k.t < 0 || k.t > e.dur) errors.push(`${e.id}: view key at ${k.t} outside the clip`);
  }
}
if (cur !== edl.durationMs) errors.push(`v1 ends at ${cur}, durationMs ${edl.durationMs}`);
let lc = 0;
for (const l of labels) { if (l.at !== lc) errors.push(`label track gap at ${l.id}`); lc += l.dur; if (!l.text && !v1.some((e) => e.component === 'end-card' && e.at === l.at && e.dur === l.dur)) errors.push(`${l.id}: empty label`); } // only the end card has none (the bands step aside)
if (lc !== edl.durationMs) errors.push(`label track ends at ${lc}`);
if (errors.length) die(`EDL invalid:\n  ${errors.join('\n  ')}`);
for (const [id, s] of Object.entries(edl.source.videos)) {
  const p = path.resolve(edlDir, s.path);
  if (sha256(p) !== s.sha256) die(`source ${id} sha256 mismatch`);
}
for (const [id, a] of Object.entries(edl.assets || {})) { // the payoff and cover files: real files, pinned
  if (sha256(path.resolve(edlDir, a.path)) !== a.sha256) die(`asset ${id} sha256 mismatch`);
}
const assetUrl = (id) => pathToFileURL(path.resolve(edlDir, edl.assets[id].path)).href;

// ---- band states -------------------------------------------------------------------------------------------
const totalFrames = frameOf(edl.durationMs);
const states = new Map(); const seq = [];
for (let f = 0; f < totalFrames; f++) {
  const l = labels.find((x) => f >= frameOf(x.at) && f < frameOf(x.at + x.dur));
  const ts = v1.find((x) => x.type === 'component' && f >= frameOf(x.at) && f < frameOf(x.at + x.dur));
  const comp = ts ? { kind: ts.component, ...ts.params } : null;
  const key = JSON.stringify([l.text, comp]);
  if (!states.has(key)) states.set(key, { id: states.size, label: l.text, comp: ts?.id ?? null, params: comp });
  seq.push(states.get(key).id);
}
const work = path.resolve(args.work || fs.mkdtempSync(path.join(os.tmpdir(), 'render-series-')));
fs.rmSync(work, { recursive: true, force: true });
fs.mkdirSync(path.join(work, 'states'), { recursive: true });
fs.mkdirSync(path.join(work, 'seq'), { recursive: true });
const browser = await chromium.launch();
const gate = [];
try {
  for (const s of states.values()) {
    const page = await browser.newPage({ viewport: { width: geo.W, height: geo.H }, deviceScaleFactor: 1 });
    const qs = new URLSearchParams({ series: edl.frame.series, label: s.label, info: edl.frame.info, sub: edl.frame.sub || '' });
    const c = s.params;
    if (c?.kind === 'payoff') { qs.set('payoff', '1'); qs.set('before', assetUrl(c.before)); qs.set('after', assetUrl(c.after)); qs.set('beforeCap', c.beforeCap || ''); qs.set('afterCap', c.afterCap || ''); }
    if (c?.kind === 'cover') qs.set('cover', assetUrl(c.src));
    if (c?.kind === 'end-card') { qs.set('end', '1'); qs.set('kicker', c.kicker || ''); qs.set('tagline', c.tagline); qs.set('url', c.url); }
    await page.goto(`${pathToFileURL(FRAME).href}?${qs}`);
    await page.waitForSelector('body[data-ready="1"]');
    const p = await page.evaluate(({ gap, end }) => {
      const out = [];
      for (const [fam, w] of [['Fira Sans', 500], ['Fira Sans', 600], ['Fira Sans', 700], ['Libertinus Serif', 400]]) if (!document.fonts.check(`${w} 40px "${fam}"`)) out.push(`face not loaded: ${fam} ${w}`);
      for (const i of document.images) if (i.getAttribute('src') && i.offsetParent && !(i.complete && i.naturalWidth)) out.push(`image not loaded: ${i.getAttribute('src').slice(-60)}`);
      const r = (q) => document.querySelector(q).getBoundingClientRect();
      if (end) { for (const q of ['.endcard .kicker', '.endcard .wordmark', '.endcard .url', '.endcard .rule']) if (r(q).right > 1000) out.push(`end card: ${q} crosses x 1000 (YouTube end screen)`); return out; }
      if (r('.info').left - r('.label').right < gap) out.push(`label "${document.getElementById('label').textContent}" crowds the info`);
      if (r('.series').left - r('.maker').right < gap) out.push('the series crowds the maker');
      if (r('.label').bottom > innerHeight || r('.info').right > innerWidth - 95) out.push('band text off-frame');
      return out;
    }, { gap: geo.gap, end: c?.kind === 'end-card' });
    gate.push(...p);
    await page.screenshot({ path: path.join(work, 'states', `${String(s.id).padStart(4, '0')}.png`) });
    await page.close();
  }
} finally { await browser.close(); }
if (gate.length) die(`frame gates failed:\n  ${[...new Set(gate)].join('\n  ')}`);
seq.forEach((id, f) => fs.symlinkSync(path.join(work, 'states', `${String(id).padStart(4, '0')}.png`), path.join(work, 'seq', `${String(f).padStart(6, '0')}.png`)));
console.log(`frame: ${states.size} band states over ${totalFrames} frames`);

// ---- the navigation cursor (ruling 93, M16) -----------------------------------------------------------------
// Opt-in: frame.cursorFromEvents = {<source id>: {path, sha256}} names a cursor track per desktop source (build-cursor-track.py:
// each navigation click's logged point, anchored to the source frame before its target's first visible response). The ring is drawn INTO the
// source frames before the window's zoompan, so a push-in magnifies it exactly as it magnifies the in-take overlay
// (demo/lib/cursor.ts) whose LOOK is copied here. Shown only around navigation clicks (M16: typing and scrolls carry none):
// it fades in at the aim's start on the pointer's real previous position, eases onto the target over the aim, presses on the
// frame before the response, pulses, fades; a clip draws only clicks pressed in it (or within 120 ms before its cut). Absent → no inputs or filters change: every other film renders byte-identical.
const CURSOR_LOOK = { size: 28, ringWidth: 2, ring: 'rgba(255, 255, 255, 0.95)', halo: '0 0 0 1.5px rgba(0, 0, 0, 0.55), inset 0 0 0 1.5px rgba(0, 0, 0, 0.45)',
  fill: 'rgba(0, 0, 0, 0.10)', glideMs: 110, pressScale: 0.72, pulse: { toScale: 2.6, ms: 420, colour: 'rgba(255, 255, 255, 0.95)', halo: '0 0 0 1.5px rgba(0, 0, 0, 0.5)' } };
const cursorDirs = new Map(); // v1 index -> dir of that clip's per-frame RGBA overlays
if (edl.frame.cursorFromEvents) {
  const tracks = {};
  for (const [src, t] of Object.entries(edl.frame.cursorFromEvents)) {
    const p = path.resolve(edlDir, t.path);
    if (sha256(p) !== t.sha256) die(`cursor track ${src} sha256 mismatch`);
    tracks[src] = JSON.parse(fs.readFileSync(p, 'utf8'));
  }
  const easeIO = (p) => (p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2);
  const easeOut = (x) => { // CSS ease-out, cubic-bezier(0, 0, 0.58, 1): solve x(u) by bisection, return y(u)
    let lo = 0; let hi = 1;
    for (let i = 0; i < 40; i++) { const u = (lo + hi) / 2; const bx = 3 * (1 - u) * u * u * 0.58 + u ** 3; if (bx < x) lo = u; else hi = u; }
    const u = (lo + hi) / 2; return 3 * (1 - u) ** 2 * u * 0 + 3 * (1 - u) * u * u * 1 + u ** 3;
  };
  const clamp = (v) => Math.min(Math.max(v, 0), 1);
  const stateAt = (track, s, clipIn) => { // s: source ms on the take's video clock
    let c = null;
    for (const k of track.clicks) {
      if (k.tPress < clipIn - 120) continue; // a click pressed before this clip began is not drawn in it (no remnant ring over a typing shot); a cut right after the press keeps its pulse
      const vStart = k.aimFrom ?? k.tPress - 240; const vEnd = k.tPress + CURSOR_LOOK.pulse.ms + 160;
      if (s >= vStart && s < vEnd) c = { ...k, vStart };
    }
    if (!c) return null;
    const from = c.prev ?? { x: c.x, y: c.y };
    const [m0, m1] = c.aimFrom != null ? [c.vStart + 120, Math.min(c.vStart + 600, c.tPress - 80)] : [c.tPress - CURSOR_LOOK.glideMs, c.tPress];
    const p = m1 > m0 ? (c.aimFrom != null ? easeIO(clamp((s - m0) / (m1 - m0))) : clamp((s - m0) / (m1 - m0))) : 1;
    const x = from.x + (c.x - from.x) * p; const y = from.y + (c.y - from.y) * p;
    const op = Math.min(clamp((s - c.vStart) / 120), 1 - clamp((s - c.tPress - CURSOR_LOOK.pulse.ms) / 160));
    const down = s >= c.tPress && s < c.tPress + Math.max(c.dur, 80);
    const pp = s >= c.tPress && s < c.tPress + CURSOR_LOOK.pulse.ms ? easeOut((s - c.tPress) / CURSOR_LOOK.pulse.ms) : null;
    const r = (v, q) => Math.round(v * q) / q;
    return { x: r(x / track.scale, 4), y: r(y / track.scale, 4), op: r(op, 1000), sc: down ? CURSOR_LOOK.pressScale : 1,
      ps: pp == null ? null : r(1 + (CURSOR_LOOK.pulse.toScale - 1) * pp, 1000), po: pp == null ? null : r(0.85 * (1 - pp), 1000) };
  };
  const want = new Map(); const perClip = [];
  v1.forEach((e, k) => {
    const track = e.type === 'clip' ? tracks[e.src] : null;
    if (!track) return;
    const n = frameOf(e.at + e.dur) - frameOf(e.at);
    const fr = []; let any = false;
    for (let i = 0; i < n; i++) {
      const st = stateAt(track, e.in + (i * 1000) / FPS, e.in);
      const key = st && st.op > 0 ? JSON.stringify(st) : null;
      if (key) { any = true; if (!want.has(key)) want.set(key, { id: want.size, st, vp: track.size.map((v) => v / track.scale), scale: track.scale }); }
      fr.push(key);
    }
    if (any) perClip.push({ k, fr });
  });
  if (perClip.length) {
    const cdir = path.join(work, 'cursor'); fs.mkdirSync(cdir, { recursive: true });
    const L = CURSOR_LOOK; const box = `position:fixed;left:0;top:0;width:${L.size}px;height:${L.size}px;margin:${-L.size / 2}px 0 0 ${-L.size / 2}px;border-radius:50%;pointer-events:none;`;
    const html = `<!doctype html><html><head><style>html,body{margin:0;background:transparent;overflow:hidden}
      #r{${box}border:${L.ringWidth}px solid ${L.ring};background:${L.fill};box-shadow:${L.halo};z-index:2}
      #p{${box}border:${L.ringWidth}px solid ${L.pulse.colour};box-shadow:${L.pulse.halo};z-index:1}</style></head>
      <body><div id="p"></div><div id="r"></div></body></html>`;
    const b3 = await chromium.launch();
    try {
      const groups = new Map();
      for (const w of want.values()) { const g = `${w.vp.join('x')}@${w.scale}`; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(w); }
      for (const ws of groups.values()) {
        const pg = await b3.newPage({ viewport: { width: ws[0].vp[0], height: ws[0].vp[1] }, deviceScaleFactor: ws[0].scale });
        await pg.setContent(html);
        for (const w of ws) {
          await pg.evaluate((st) => {
            const r = document.getElementById('r'); const p = document.getElementById('p');
            r.style.transform = `translate3d(${st.x}px,${st.y}px,0) scale(${st.sc})`; r.style.opacity = String(st.op);
            p.style.display = st.ps == null ? 'none' : 'block';
            if (st.ps != null) { p.style.transform = `translate3d(${st.x}px,${st.y}px,0) scale(${st.ps})`; p.style.opacity = String(st.po * st.op); }
          }, w.st);
          await pg.screenshot({ path: path.join(cdir, `s${String(w.id).padStart(5, '0')}.png`), omitBackground: true });
        }
        await pg.close();
      }
      const blank = path.join(cdir, 'blank.png');
      const bp = await b3.newPage({ viewport: { width: [...want.values()][0].vp[0], height: [...want.values()][0].vp[1] }, deviceScaleFactor: [...want.values()][0].scale });
      await bp.setContent('<html><body style="margin:0;background:transparent"></body></html>');
      await bp.screenshot({ path: blank, omitBackground: true }); await bp.close();
      for (const { k, fr } of perClip) {
        const d = path.join(cdir, `c${k}`); fs.mkdirSync(d);
        fr.forEach((key, i) => fs.symlinkSync(key ? path.join(cdir, `s${String(want.get(key).id).padStart(5, '0')}.png`) : blank, path.join(d, `${String(i).padStart(6, '0')}.png`)));
        cursorDirs.set(k, d);
      }
    } finally { await b3.close(); }
    console.log(`cursor: ${want.size} ring states over ${perClip.length} clips`);
  }
}

// ---- the window ---------------------------------------------------------------------------------------------
// keyed(): a key is a framing REACHED at its t (clip ms); the move toward it starts easeMs earlier (default: from the
// previous key). In-out cubic. (render-reel.mjs's function, unchanged.)
function keyed(keys, prop) {
  let out = String(keys[0][prop]);
  for (let i = 1; i < keys.length; i++) {
    const a = keys[i - 1]; const b = keys[i];
    const fb = frameOf(b.t);
    const fa = Math.min(fb - 1, frameOf(b.t - (b.easeMs ?? (b.t - a.t))));
    const p = `min(max((on-${fa})/${fb - fa}\\,0)\\,1)`;
    const e = `if(lt(${p}\\,0.5)\\,4*pow(${p}\\,3)\\,1-pow(-2*${p}+2\\,3)/2)`;
    out = `if(lt(on\\,${fa})\\,${out}\\,(${a[prop]}+(${b[prop]}-${a[prop]})*${e}))`;
  }
  return out;
}
const inputs = []; const chains = []; const labelsV = [];
const nIn = () => inputs.filter((x) => x === '-i').length; // input indices: a phone clip takes four inputs, not one
v1.forEach((e, k) => {
  if (e.type === 'component') {
    const st = [...states.values()].find((x) => x.comp === e.id);
    const n = frameOf(e.at + e.dur) - frameOf(e.at);
    const ii = nIn();
    inputs.push('-loop', '1', '-framerate', String(FPS), '-t', ((e.dur + 1000) / 1000).toFixed(3), '-i', path.join(work, 'states', `${String(st.id).padStart(4, '0')}.png`));
    chains.push(`[${ii}:v]trim=end_frame=${n},setpts=PTS-STARTPTS,crop=${win.w}:${win.h}:${win.x}:${win.y},format=yuv420p,setsar=1[c${k}]`);
    labelsV.push(`[c${k}]`);
    return;
  }
  const s = edl.source.videos[e.src];
  const [sw, sh] = s.size;
  // the zoompan canvas: the source, padded at the sides (9:16) so its aspect is the window's
  const cw = Math.max(sw, Math.round(sh / winAspect / 2) * 2); const padX = Math.round((cw - sw) / 2);
  const ch = Math.round(cw * winAspect / 2) * 2;
  const n = frameOf(e.at + e.dur) - frameOf(e.at);
  const ii = nIn();
  inputs.push('-ss', (e.in / 1000).toFixed(3), '-t', ((e.dur + 1000) / 1000).toFixed(3), '-i', path.resolve(edlDir, s.path));
  const keys = e.view.map((q) => ({ ...q, z: +(cw / q.w).toFixed(6), cx: q.x + padX }));
  const zp = `zoompan=z='${keyed(keys, 'z')}':x='${keyed(keys, 'cx')}':y='${keyed(keys, 'y')}':d=1:s=${win.w}x${win.h}:fps=${FPS}`;
  const pad = (cw !== sw || ch !== sh) ? `pad=${cw}:${ch}:${padX}:0:color=0x1C1B19,` : '';
  if (cursorDirs.has(k)) { // ruling 93: the ring laid into the source frames, before the push-in (absent: the graph below, verbatim)
    const ci = nIn(); inputs.push('-framerate', String(FPS), '-i', path.join(cursorDirs.get(k), '%06d.png'));
    chains.push(`[${ii}:v]fps=${FPS},trim=end_frame=${n},setpts=PTS-STARTPTS[sv${k}];[${ci}:v]trim=end_frame=${n},setpts=PTS-STARTPTS,format=rgba[cu${k}];[sv${k}][cu${k}]overlay=0:0:format=auto,format=yuv420p,${pad}${zp},setsar=1[c${k}]`);
  } else
  chains.push(`[${ii}:v]fps=${FPS},trim=end_frame=${n},setpts=PTS-STARTPTS,format=yuv420p,${pad}${zp},setsar=1[c${k}]`);
  labelsV.push(`[c${k}]`);
});
const seqIdx = nIn();
inputs.push('-framerate', String(FPS), '-i', path.join(work, 'seq', '%06d.png'));
chains.push(`${labelsV.join('')}concat=n=${labelsV.length}:v=1:a=0,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[win]`);
chains.push(`[${seqIdx}:v]format=rgb24,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[base]`);
chains.push(`[base][win]overlay=${win.x}:${win.y}:eof_action=pass:format=yuv420,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv,format=yuv420p,setsar=1[out]`);
const graphPath = path.join(work, 'graph.txt');

// ---- music ------------------------------------------------------------------------------------------------------
const m = edl.music;
if (m) {
  if (!m.licence) die('music has no licence record');
  const mp = m.path.replace(/^~(?=\/)/, os.homedir());
  if (sha256(mp) !== m.sha256) die('music sha256 mismatch');
  if (m.region.outMs - m.region.inMs !== edl.durationMs) die('music region length != durationMs');
  const L = m.loudness;
  const pre = `atrim=start=${(m.region.inMs / 1000).toFixed(6)}:duration=${(edl.durationMs / 1000).toFixed(6)},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,` +
    `afade=t=in:st=0:d=${(m.fadeInMs / 1000).toFixed(3)},afade=t=out:st=${(m.fadeOut.startMs / 1000).toFixed(6)}:d=${(m.fadeOut.durMs / 1000).toFixed(6)}`;
  const p1 = spawnSync(FFMPEG, ['-hide_banner', '-nostdin', '-i', mp, '-af', `${pre},loudnorm=I=${L.I}:TP=${L.TP}:LRA=${L.LRA}:print_format=json`, '-f', 'null', '-'], { encoding: 'utf8' });
  const j = JSON.parse(p1.stderr.slice(p1.stderr.lastIndexOf('{'), p1.stderr.lastIndexOf('}') + 1));
  console.log(`loudnorm pass 1: I ${j.input_i} LUFS, TP ${j.input_tp}, offset ${j.target_offset}`);
  inputs.push('-i', mp);
  chains.push(`[${seqIdx + 1}:a]${pre},loudnorm=I=${L.I}:TP=${L.TP}:LRA=${L.LRA}:measured_I=${j.input_i}:measured_TP=${j.input_tp}:measured_LRA=${j.input_lra}:measured_thresh=${j.input_thresh}:offset=${j.target_offset}:linear=true,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[aout]`);
} else {
  inputs.push('-f', 'lavfi', '-t', (edl.durationMs / 1000).toFixed(3), '-i', 'anullsrc=r=48000:cl=stereo');
}
fs.writeFileSync(graphPath, chains.join(';\n'));
const outPath = path.resolve(args.out);
fs.mkdirSync(path.dirname(outPath), { recursive: true });
const cmd = ['-y', '-hide_banner', '-loglevel', 'error', '-nostdin', '-threads', '1', '-filter_complex_threads', '1', ...inputs,
  '-filter_complex_script', graphPath, '-map', '[out]', '-map', m ? '[aout]' : `${seqIdx + 1}:a`,
  '-c:a', 'aac', '-b:a', m ? '192k' : '96k', '-ar', '48000', '-ac', '2',
  '-frames:v', String(totalFrames), '-c:v', 'libx264', '-profile:v', 'high', '-level', '4.0', '-preset', 'medium', '-crf', '18', '-x264-params', 'threads=1',
  '-pix_fmt', 'yuv420p', '-r', String(FPS), '-fps_mode', 'cfr',
  '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv',
  '-movflags', '+faststart', '-map_metadata', '-1', '-fflags', '+bitexact', '-flags:v', '+bitexact', '-flags:a', '+bitexact', outPath];
const t0 = Date.now();
const r = spawnSync(FFMPEG, cmd, { stdio: 'inherit' });
if (r.status !== 0) die(`ffmpeg failed (${r.status})`);
const h = sha256(outPath);
fs.writeFileSync(outPath.replace(/\.mp4$/, '.render.json'), `${JSON.stringify({ edl: path.relative(path.dirname(outPath), edlPath), edlSha256: sha256(edlPath), output: path.basename(outPath), sha256: h, frames: totalFrames, durationMs: edl.durationMs, bandStates: states.size, renderer: 'docs/delivery/video/editor/render.mjs', rendererSha256: sha256(fileURLToPath(import.meta.url)) }, null, 2)}\n`);
console.log(`wrote ${outPath} in ${((Date.now() - t0) / 1000).toFixed(1)}s\nsha256 ${h}`);
if (!args.keep) fs.rmSync(work, { recursive: true, force: true });
