#!/usr/bin/env node
/**
 * take.mjs: one take of the hand crop and tone editor (Henry, 2026-12-05), for the "Curated by hand" clip.
 *
 *   BASE=http://127.0.0.1:8779 node take.mjs <take-dir>
 *
 * The editor is HRH's galleries/tools/cropper.py, served by review.py from a SCRATCH COPY of the HRH repo on its own
 * port (never the real repo: Heather's covers and edits.json stay untouched; the copy's port is 8779 so it can't meet
 * John's 8771, and 8765 belongs to RockstarPhotos). The copy is staged first: the piece's cover is the machine's
 * proposed crop (galleries/_crop/proposals.json, C087) and its hand edit is taken out of the copy's edits.json, so the
 * take re-makes John's own edit of 2026-11-23 on camera (box and tone from the real edits.json).
 *
 * Capture: a 1920 x 880 CSS viewport at 2x (--force-device-scale-factor=2 plus deviceScaleFactor 2; Playwright's video
 * ignores the DSF alone), video 3840 x 1760, the house series capture (M1). A ring cursor is drawn into the page from
 * the harness side (the look of tailor demo/lib/cursor.ts), because Chromium's screencast has no OS pointer.
 * Every beat is logged to events.json in ms since the page opened (the video's clock, within a frame or two;
 * the boundary sheet measures the real in and out points).
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { chromium } from '@playwright/test';

const BASE = process.env.BASE || 'http://127.0.0.1:8779';
const SLUG = 'hammered-silver-stacked-bands';
// John's edit of this cover, 2026-11-23 15:04 (HRH galleries/_crop/edits.json): the target of the take
const JOHN = { box: [153, 61, 1223, 1159], br: 15, curve: [[120, 52], [230, 203]] };
const OUT = path.resolve(process.argv[2] || 'out/take');
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(path.join(OUT, 'raw'), { recursive: true });

const VIEW = { width: 1920, height: 880 };
const events = [];
let t0 = 0;
const log = (type, extra = {}) => { const e = { t: Date.now() - t0, type, ...extra }; events.push(e); console.log(JSON.stringify(e)); };
const ease = (p) => (p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2);

const CURSOR = () => {
  const ID = '__jhc-cursor';
  const start = () => {
    if (document.getElementById(ID)) return;
    const st = document.createElement('style');
    st.textContent = `#${ID}{position:fixed;left:0;top:0;width:28px;height:28px;margin:-14px 0 0 -14px;border-radius:50%;
      border:2px solid rgba(255,255,255,.95);background:rgba(0,0,0,.10);
      box-shadow:0 0 0 1.5px rgba(0,0,0,.55),inset 0 0 0 1.5px rgba(0,0,0,.45);pointer-events:none;z-index:2147483647;
      opacity:0;transform:translate3d(-100px,-100px,0);transition:opacity 160ms linear;}
      .${ID}-p{position:fixed;left:0;top:0;width:28px;height:28px;margin:-14px 0 0 -14px;border-radius:50%;
      border:2px solid rgba(255,255,255,.95);box-shadow:0 0 0 1.5px rgba(0,0,0,.5);pointer-events:none;z-index:2147483646;
      animation:${ID}-p 420ms ease-out forwards;}
      @keyframes ${ID}-p{from{transform:translate3d(var(--x),var(--y),0) scale(1);opacity:.85}
      to{transform:translate3d(var(--x),var(--y),0) scale(2.6);opacity:0}}`;
    document.head.appendChild(st);
    const r = document.createElement('div'); r.id = ID; document.body.appendChild(r);
    let x = -100, y = -100, down = false;
    const paint = () => { r.style.transform = `translate3d(${x}px,${y}px,0) scale(${down ? 0.72 : 1})`; };
    // the harness shows and hides the ring: on for the aim, the click or the drag; off for scrolls and holds
    window.__cursor = (on) => { r.style.opacity = on ? '1' : '0'; };
    addEventListener('pointermove', (e) => { x = e.clientX; y = e.clientY; paint(); }, true);
    addEventListener('pointerdown', (e) => { x = e.clientX; y = e.clientY; down = true; paint();
      const p = document.createElement('div'); p.className = `${ID}-p`; p.style.setProperty('--x', x + 'px'); p.style.setProperty('--y', y + 'px');
      document.body.appendChild(p); setTimeout(() => p.remove(), 500); }, true);
    addEventListener('pointerup', () => { down = false; paint(); }, true);
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', start); else start();
};

const browser = await chromium.launch({ args: ['--force-device-scale-factor=2'] });
const ctx = await browser.newContext({ viewport: VIEW, deviceScaleFactor: 2,
  recordVideo: { dir: path.join(OUT, 'raw'), size: { width: 3840, height: 1760 } } });
await ctx.addInitScript(CURSOR);
t0 = Date.now();
const page = await ctx.newPage();
const wait = (ms) => page.waitForTimeout(ms);
let mx = 960, my = 600;
async function glide(x, y, ms) { // a human move: eased, a step a frame
  const n = Math.max(2, Math.round(ms / 16)); const x0 = mx, y0 = my;
  for (let i = 1; i <= n; i++) { const p = ease(i / n); await page.mouse.move(x0 + (x - x0) * p, y0 + (y - y0) * p); await wait(16); }
  mx = x; my = y;
}
const cursor = (on) => page.evaluate((v) => window.__cursor && window.__cursor(v), on);
async function scrollTo(y, ms) { // a brisk scroll of the page itself, eased (the sheet has no control of its own for it)
  await page.evaluate(async ([to, dur]) => {
    const from = scrollY; const t = performance.now();
    const e = (p) => (p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2);
    await new Promise((res) => { const f = (n) => { const p = Math.min((n - t) / dur, 1); scrollTo(0, from + (to - from) * e(p)); p < 1 ? requestAnimationFrame(f) : res(); }; requestAnimationFrame(f); });
  }, [y, ms]);
}
const box = (sel) => page.locator(sel).boundingBox();

// ---- the contact sheet ---------------------------------------------------------------------------------------
await page.goto(`${BASE}/crop/`, { waitUntil: 'load' });
// warm-up (cut): every thumb fetched once, then back to the top
await page.evaluate(() => document.querySelectorAll('.sheet img').forEach((i) => { i.loading = 'eager'; }));
await page.waitForFunction(() => [...document.querySelectorAll('.sheet img')].every((i) => i.complete && i.naturalWidth > 0), null, { timeout: 60000 });
await page.evaluate(() => scrollTo(0, 0));
await page.mouse.move(mx, my);
await wait(1500);
log('sheet.settled');
await wait(1600); // the wide look
const tile = page.locator(`.tile[data-slug="${SLUG}"]`);
const tb = await tile.boundingBox();
const target = Math.round(tb.y + (await page.evaluate(() => scrollY)) - (VIEW.height - tb.height) / 2 + 40);
log('sheet.scroll', { to: target });
await scrollTo(target, 2400);
log('sheet.scrolled');
await wait(1300);
const tb2 = await tile.boundingBox();
log('sheet.aim', { box: tb2 });
await page.mouse.move(tb2.x + tb2.width * 0.5, tb2.y + tb2.height + 60); mx = tb2.x + tb2.width * 0.5; my = tb2.y + tb2.height + 60;
await cursor(true);
await glide(tb2.x + tb2.width * 0.5, tb2.y + tb2.height * 0.45, 700);
await wait(600);
log('sheet.click', { x: mx, y: my });
await Promise.all([page.waitForURL(`**/crop/${SLUG}`), page.mouse.click(mx, my)]);
await page.waitForFunction(() => document.getElementById('cv').width > 0);
log('editor.painted');
await cursor(false);

// ---- the editor ------------------------------------------------------------------------------------------------
await wait(2200); // two still beats on arrival, wide
const cv = await box('#cv');
const geom = await page.evaluate(() => { const c = document.getElementById('cv'); return { cw: c.width, ch: c.height }; });
const scale = cv.width / 1413;
log('editor.geometry', { cv, scale, ...geom });
const at = (bx, by) => [cv.x + bx * scale, cv.y + by * scale];
async function drag(from, to, ms, name) {
  await cursor(true);
  await glide(from[0], from[1], 650);
  await wait(250);
  log(`${name}.down`);
  await page.mouse.down();
  await glide(to[0], to[1], ms);
  await wait(120);
  await page.mouse.up();
  log(`${name}.up`);
}
// the top-left corner in to the ring, then the bottom-right: John's box, by hand
const s0 = at(0, 0); s0[0] += 2; s0[1] += 2;
const [ax, ay] = at(JOHN.box[0], JOHN.box[1]);
await drag(s0, [ax + 2, ay + 2], 1300, 'crop.nw');
await wait(700);
const s1 = at(1413, 1200); s1[0] -= 2; s1[1] -= 2;
const [bx, by] = at(JOHN.box[2], JOHN.box[3]);
await drag(s1, [bx - 2, by - 2], 1100, 'crop.se');
await cursor(false);
await wait(1300);
const after = await page.evaluate(() => document.getElementById('dims').textContent);
log('crop.done', { dims: after });

// brightness: the slider's thumb from 0 to John's 15
const br = await box('#br');
const thumbX = (v) => br.x + 8 + ((v + 100) / 200) * (br.width - 16);
await drag([thumbX(0), br.y + br.height / 2], [thumbX(JOHN.br), br.y + br.height / 2], 600, 'tone.brightness');
let bv = await page.evaluate(() => +document.getElementById('br').value);
log('tone.brightness.value', { v: bv });
while (bv !== JOHN.br) { await page.keyboard.press(bv < JOHN.br ? 'ArrowRight' : 'ArrowLeft'); bv = await page.evaluate(() => +document.getElementById('br').value); log('tone.brightness.nudge', { v: bv }); }
await wait(700);

// curves: two points pulled down from the diagonal (John's curve)
const cc = await box('#curve');
const cpt = (x, y) => [cc.x + (x / 255) * cc.width, cc.y + (1 - y / 255) * cc.height];
log('curve.geometry', { cc });
await drag(cpt(JOHN.curve[0][0], JOHN.curve[0][0]), cpt(...JOHN.curve[0]), 1100, 'curve.p1');
await wait(600);
await drag(cpt(JOHN.curve[1][0], JOHN.curve[1][0]), cpt(...JOHN.curve[1]), 900, 'curve.p2');
await wait(900);
const tone = await page.evaluate(() => JSON.stringify(tone));
log('tone.done', { tone });

// save
const sv = await box('#save');
await glide(sv.x + sv.width / 2, sv.y + sv.height / 2, 800);
await wait(400);
log('save.click');
await page.mouse.click(mx, my);
await page.waitForFunction(() => /^saved/.test(document.getElementById('status').textContent));
log('save.status', { text: await page.evaluate(() => document.getElementById('status').textContent) });
await cursor(false);
await wait(1800);

// back to every cover
const back = await box('header a[href="/crop/"]');
await cursor(true);
await glide(back.x + back.width / 2, back.y + back.height / 2, 900);
await wait(500);
log('back.click');
await Promise.all([page.waitForURL(`${BASE}/crop/`), page.mouse.click(mx, my)]);
await page.waitForLoadState('load');
log('sheet2.painted');
await cursor(false);
await page.mouse.move(1880, 14); mx = 1880; my = 14; // parked on the header's empty right end: no stray hover on a tile
await page.evaluate(() => document.querySelectorAll('.sheet img').forEach((i) => { i.loading = 'eager'; }));
await page.waitForFunction(() => [...document.querySelectorAll('.sheet img')].every((i) => i.complete && i.naturalWidth > 0), null, { timeout: 60000 });
log('sheet2.loaded');
await wait(1600);
log('sheet2.scroll', { to: target });
await scrollTo(target, 2400);
log('sheet2.scrolled', { done: await tile.evaluate((t) => t.classList.contains('done')) });
await wait(3500);
log('end');
const vpath = await page.video().path();
await ctx.close(); await browser.close();
fs.renameSync(vpath, path.join(OUT, 'take.webm'));
fs.rmSync(path.join(OUT, 'raw'), { recursive: true, force: true });
fs.writeFileSync(path.join(OUT, 'events.json'), JSON.stringify({ base: BASE, slug: SLUG, john: JOHN, viewport: VIEW, scale: 2, events }, null, 1) + '\n');
const sha = (p) => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
fs.writeFileSync(path.join(OUT, 'MANIFEST.sha256'), ['take.webm', 'events.json'].map((f) => `${sha(path.join(OUT, f))}  ${f}`).join('\n') + '\n');
console.log(`take: ${OUT}`);
