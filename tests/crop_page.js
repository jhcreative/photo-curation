// Runs the editor's real page script (static/crop.js) on a stub page and holds every reply until the scenario lets it
// go, so what a person does while a save is in flight can be tested. One scenario per run: node crop_page.js <crop.js> <name>
'use strict';
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const [, , script, name] = process.argv;
const tick = async () => { for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); };

function page(state) {
  const els = {}, sent = [], doc = {};
  const ctx2d = () => new Proxy({}, {
    get: (t, k) => k in t ? t[k] : k === 'getImageData' ? () => ({ data: [] }) : () => {}, set: (t, k, v) => { t[k] = v; return true; },
  });
  const el = id => ({
    id, style: {}, children: [], attrs: {}, on: {}, clientWidth: 800, clientHeight: 600, width: 0, height: 0, textContent: '', value: '',
    classList: { toggle() {} }, getContext() { return this.c2d ||= ctx2d(); }, setPointerCapture() {},
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k]; }, appendChild(c) { this.children.push(c); },
    addEventListener(k, f) { (this.on[k] ||= []).push(f); }, focus() { document.activeElement = this; },
    getBoundingClientRect() { return { left: 0, top: 0, width: this.width, height: this.height }; },
  });
  const document = {
    body: el('body'), activeElement: null, getElementById: id => els[id] ||= el(id), createElement: t => el(t), querySelectorAll: () => [],
    addEventListener(k, f) { (doc[k] ||= []).push(f); },
  };
  let image;
  const location = { hash: '', pathname: '/crop/a', href: '', reloaded: 0, reload() { this.reloaded++; } };
  const world = {
    document, location, history: { replaceState() {} }, addEventListener() {}, console, Image: function () { image = this; },
    fetch: (url, o) => new Promise(ok => sent.push({ url, body: JSON.parse(o.body), reply: (r, good = true) =>
      ok({ ok: good, text: async () => (good ? JSON.stringify(r) : r) }) })),
  };
  world.window = world;
  vm.createContext(world);
  vm.runInContext('const S=' + JSON.stringify({ slug: 'a', gallery: 'g', sha: 'x', W: 4000, H: 3000, rot: 0, tone: {}, next: 'b', prev: '', ...state }), world);
  vm.runInContext(fs.readFileSync(script, 'utf8'), world);
  image.onload();
  return {
    sent, location, els,
    get: e => JSON.parse(JSON.stringify(vm.runInContext(e, world) ?? null)),
    click: id => { document.activeElement = els[id]; els[id].onclick(); },
    down: () => els.cv.on.pointerdown.forEach(f => f({ clientX: 50, clientY: 50, pointerId: 1 })),
    key: (key, o = {}) => doc.keydown.forEach(f => f({ key, target: { tagName: 'BODY' }, preventDefault() {}, ...o })),
    reply: async (i, r, good) => { await tick(); sent[i].reply(r, good); await tick(); },
  };
}

const G = [100, 100, 3900, 2900], STORY = [500, 200, 1625, 2200], SNAPPED = [502, 204, 1618, 2188];
const start = (o = {}) => page({ box: G, story: STORY, ...o });
const okStory = { box: SNAPPED, size: [1116, 1984] }, okGallery = (story_box = STORY) => ({ size: [3800, 2800], story_box });

const scenarios = {
  async story_save_then_switch() { // N1: the reply lands in Gallery mode
    const p = start();
    p.key('s'); p.click('save'); p.key('s');
    assert.strictEqual(p.get('mode'), 'gallery');
    await p.reply(0, okStory);
    assert.deepStrictEqual(p.get('box'), G, 'the story box landed in the gallery box');
    assert.deepStrictEqual(p.get('[S.story,storySaved,sdraft]'), [SNAPPED, true, null]);
    p.click('save'); await tick();
    assert.deepStrictEqual(p.sent[1].body.box, G, 'the next Save posted the story box as the gallery crop');
    await p.reply(1, okGallery(SNAPPED));
    p.key('s');
    assert.deepStrictEqual(p.get('box'), SNAPPED);
  },
  async story_save_and_stay() {
    const p = start();
    p.key('s'); p.click('save'); await p.reply(0, okStory);
    assert.deepStrictEqual(p.get('[box,S.story,storySaved]'), [SNAPPED, SNAPPED, true]);
  },
  async story_edit_during_save() {
    const p = start();
    p.key('s'); p.click('save'); p.key('ArrowRight', { shiftKey: true });
    const moved = p.get('box');
    await p.reply(0, okStory);
    assert.deepStrictEqual(p.get('box'), moved, 'the reply overwrote a newer story edit');
    p.click('save'); p.key('ArrowRight'); const draft = p.get('box'); p.key('s');
    await p.reply(1, okStory);
    p.key('s');
    assert.deepStrictEqual(p.get('box'), draft, 'the reply dropped a newer story draft');
  },
  async gallery_edit_during_save() {
    const p = start();
    p.key('ArrowRight'); p.click('save'); p.key('ArrowRight');
    const moved = p.get('box');
    await p.reply(0, okGallery());
    assert.deepStrictEqual(p.get('box'), moved);
    p.key('s');
    assert.strictEqual(p.get('mode'), 'gallery', 'an edit made during the save counted as saved');
    p.click('save'); await p.reply(1, okGallery()); p.key('s');
    assert.strictEqual(p.get('mode'), 'story');
  },
  async no_story_mode_while_a_gallery_save_runs() { // turn, Save, turn back: the page looks clean, the server is turned
    const p = start();
    p.click('rr'); p.click('rr'); p.click('save'); p.click('rr'); p.click('rr');
    p.key('s');
    assert.strictEqual(p.get('mode'), 'gallery', 'Story mode opened on a turn the server is about to change');
    await p.reply(0, okGallery([2375, 800, 3500, 2800]));
    p.key('s');
    assert.strictEqual(p.get('mode'), 'gallery');
  },
  async saves_reach_the_server_in_order() {
    const p = start();
    p.key('ArrowRight'); p.click('save'); p.key('ArrowRight'); p.click('save'); await tick();
    assert.strictEqual(p.sent.length, 1, 'two saves in flight at once can land in either order');
    await p.reply(0, 'no space', false); // a failed save doesn't block the next
    assert.strictEqual(p.sent.length, 2);
    assert.deepStrictEqual(p.sent[1].body.box, [102, 100, 3902, 2900]);
    await p.reply(1, okGallery());
    assert.match(p.els.status.textContent, /^saved/);
  },
  async half_turn() { // H2
    const p = start(), turned = [2375, 800, 3500, 2800];
    p.key('s'); p.key('s'); p.click('rr'); p.click('rr'); p.click('save');
    assert.strictEqual((await tick(), p.sent[0].body.rot), 180);
    await p.reply(0, okGallery(turned));
    p.key('s');
    assert.deepStrictEqual(p.get('[mode,box,storySaved]'), ['story', turned, true]);
    p.click('save'); await tick();
    assert.deepStrictEqual(p.sent[1].body.box, turned, 'Story, Save posted the box from before the turn');
  },
  async quarter_turn() { // H2: the server drops the story crop
    const p = start();
    p.key('s'); p.key('s'); p.click('rr'); p.click('save'); await p.reply(0, okGallery(null));
    assert.deepStrictEqual(p.get('[S.story,storySaved,sdraft]'), [null, false, null]);
    p.key('s');
    assert.strictEqual(p.get('mode'), 'story');
    const b = p.get('box');
    assert.notDeepStrictEqual(b, STORY);
    assert.ok(b[2] <= 3000 && b[3] <= 4000 && Math.abs((b[2] - b[0]) / (b[3] - b[1]) - 9 / 16) < 1e-9, 'not a fresh 9:16 box: ' + b);
    assert.match(p.els.modenote.textContent, /Not saved yet/);
  },
  async story_reset_then_switch() {
    const p = start();
    p.key('s'); p.click('reset'); p.key('s'); await p.reply(0, {});
    assert.deepStrictEqual(p.get('box'), G, 'the reset put a story box into the gallery box');
    assert.deepStrictEqual(p.get('[S.story,storySaved,sdraft]'), [null, false, null]);
  },
  async story_edit_during_reset() {
    const p = start();
    p.key('s'); p.click('reset'); p.key('ArrowRight'); const moved = p.get('box'); await p.reply(0, {});
    assert.deepStrictEqual(p.get('[box,S.story,storySaved]'), [moved, null, false]);
  },
  async gallery_reset() {
    let p = start();
    p.click('reset'); p.key('s');
    assert.strictEqual(p.get('mode'), 'gallery');
    await p.reply(0, { story_box: STORY });
    assert.strictEqual(p.location.reloaded, 1);
    p = start();
    p.click('reset'); p.key('ArrowRight'); const moved = p.get('box'); await p.reply(0, { story_box: null });
    assert.strictEqual(p.location.reloaded, 0, 'the reload threw away an edit made during the reset');
    assert.deepStrictEqual(p.get('[box,S.story,storySaved]'), [moved, null, false]);
    p.key('s');
    assert.strictEqual(p.get('mode'), 'gallery');
    p = start(); // back at the crop the page loaded with, which the reset has just removed from the server
    p.key('ArrowRight'); p.click('reset'); p.key('ArrowLeft'); await p.reply(0, { story_box: null }); p.key('s');
    assert.strictEqual(p.get('mode'), 'gallery', 'a crop the reset removed still counted as saved');
  },
  async save_and_next() {
    let p = start();
    p.key('s'); p.click('savenext'); p.key('s'); await p.reply(0, okStory);
    assert.strictEqual(p.location.href, '/crop/b#story', 'the next photo opened in the wrong mode');
    p = start();
    p.click('savenext'); await p.reply(0, okGallery());
    assert.strictEqual(p.location.href, '/crop/b');
    for (const story of [false, true]) {
      p = start();
      if (story) p.key('s');
      p.click('savenext'); p.key('ArrowRight'); await p.reply(0, story ? okStory : okGallery());
      assert.strictEqual(p.location.href, '', 'moved on and lost an edit made during the save');
      assert.match(p.els.status.textContent, /changed since/);
    }
    p = start();
    p.click('savenext'); await p.reply(0, 'no space', false);
    assert.strictEqual(p.location.href, '');
    assert.match(p.els.status.textContent, /not saved: no space/);
  },
  async delete_key() {
    const p = start(), n = () => p.sent.filter(r => r.url === '/api/remove').length;
    p.click('save'); await p.reply(0, okGallery()); p.key('Delete'); p.key('Backspace');
    assert.strictEqual(n(), 0, 'Delete on a just-clicked button removed the photo');
    p.key('s'); p.down(); p.key('Delete');
    assert.strictEqual(n(), 0, 'Delete removed the photo in Story mode');
    p.key('s'); p.key('Backspace');
    assert.strictEqual(n(), 0);
    p.key('Delete');
    assert.strictEqual(n(), 1);
  },
};
if (!name) console.log(Object.keys(scenarios).join('\n'));
else scenarios[name]().then(() => console.log('ok ' + name), e => { console.error(e.message); process.exit(1); });
