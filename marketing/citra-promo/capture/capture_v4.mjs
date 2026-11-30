// CITRA film v4 — real-UI capture (Playwright Chromium, 1440×900 @2x = 2880×1800, en-US, light).
//
// Every pixel comes from the real running CITRA app against the isolated demo DB
// (see capture/demo/README.md). Nothing is drawn or edited; only crops are applied
// and recorded in src/v4/captures.json.
//
// Usage (from marketing/citra-promo/, stack running on :8000 / :5173):
//   node capture/capture_v4.mjs                 # all non-live captures
//   node capture/capture_v4.mjs ref23Detail ... # only the listed capture ids
//   node capture/capture_v4.mjs --live          # uploadDrop + processing (adds an essay —
//                                               # restore the golden DB afterwards)
//
// Sequences are recorded as real frame sequences. CDP Page.startScreencast only delivers
// CSS-pixel (1440 px) frames, so sequences use a timed page.screenshot loop at device
// resolution under client-side time dilation: page clocks (performance.now, Date,
// requestAnimationFrame, setTimeout/setInterval) and CSS/Web Animations
// (CDP Animation.setPlaybackRate) run at RATE× speed, so a ~9 fps real screenshot loop
// yields ≥ 30 unique frames per second of UI time. Frames are then resampled onto an
// exact 30 fps grid (f0000.png …). Server-driven progress (processing page) keeps real
// wall-clock pace, so in UI time it plays as a 1/RATE× time-lapse.
import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { findForbidden } from './forbidden.mjs';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const REPO = path.resolve(ROOT, '..', '..');
const BASE = process.env.CITRA_URL || 'http://localhost:5173';
const DEMO = process.env.CITRA_DEMO_DIR || '/Users/iannwendy/Desktop/DATN/citra-film-demo';
const IDS = JSON.parse(fs.readFileSync(path.join(DEMO, 'demo_ids.json'), 'utf8'));
const PUB = path.join(ROOT, 'public');
const OUT = path.join(PUB, 'v4');
const MANIFEST = path.join(ROOT, 'src', 'v4', 'captures.json');
const PDF = path.join(DEMO, 'thesis_2026_nguyen_minh_anh.pdf');
const PY = path.join(REPO, '.venv', 'bin', 'python');

const VIEW = { width: 1440, height: 900 };
const DSF = 2;
const FPS = 30;
// Per-capture dilation (UI time runs at RATE× wall clock); chosen so the measured real
// screenshot rate / RATE ≥ 30 fps. CAPTURE_RATE overrides all.
const RATES = { reportOverview: 0.12, reportIssues: 0.12, fixFormat: 0.05, live: 0.15 };
const RATE_OF = (id) => Number(process.env.CAPTURE_RATE || RATES[id] || 0.15);
const PDF_DPI = Number(process.env.PDF_DPI || 300);
// Sidebar footer (user block + plan badge) — only cropped if it is the sole source of a hit.
const SIDEBAR_FOOTER = { x: 0, y: 832, w: 232, h: 68 };

const argv = process.argv.slice(2);
const LIVE = argv.includes('--live');
const ONLY = argv.filter((a) => !a.startsWith('--'));
const LIVE_IDS = ['uploadDrop', 'processing'];
const want = (id) => (ONLY.length ? ONLY.includes(id) : LIVE ? LIVE_IDS.includes(id) : !LIVE_IDS.includes(id));

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log('[capture_v4]', ...a);

// ---------------------------------------------------------------- manifest
const manifest = fs.existsSync(MANIFEST) ? JSON.parse(fs.readFileSync(MANIFEST, 'utf8')) : {};
function saveManifest() {
  fs.mkdirSync(path.dirname(MANIFEST), { recursive: true });
  const ordered = {};
  for (const k of ['pdfRefPage', 'upload', 'uploadDrop', 'processing', 'reportOverview', 'reportIssues',
    'ref23Detail', 'logicTrace', 'fixFormat', 'teacherClass', 'quickCheck']) if (manifest[k]) ordered[k] = manifest[k];
  fs.writeFileSync(MANIFEST, JSON.stringify(ordered, null, 2) + '\n');
}
const freshDir = (id) => { const d = path.join(OUT, id); fs.rmSync(d, { recursive: true, force: true }); fs.mkdirSync(d, { recursive: true }); return d; };

// ---------------------------------------------------------------- in-page helpers
// Time dilation hooks. Rate persists across same-tab navigations via sessionStorage.
function timeHooks() {
  const realPerfNow = performance.now.bind(performance);
  const RealDate = Date;
  const epochAtPerf0 = RealDate.now() - realPerfNow();
  let rate = Number(sessionStorage.getItem('__citraRate') || 1);
  let realBase = realPerfNow();
  let virtBase = realBase;
  const vnow = () => virtBase + (realPerfNow() - realBase) * rate;
  const vDateNow = () => epochAtPerf0 + vnow();
  window.__citraTime = {
    setRate(k) { virtBase = vnow(); realBase = realPerfNow(); rate = k; sessionStorage.setItem('__citraRate', String(k)); },
    get rate() { return rate; },
  };
  performance.now = () => vnow();
  function VDate(...args) {
    if (!new.target) return new RealDate(vDateNow()).toString();
    return args.length ? new RealDate(...args) : new RealDate(vDateNow());
  }
  VDate.prototype = RealDate.prototype;
  VDate.now = vDateNow;
  VDate.parse = RealDate.parse;
  VDate.UTC = RealDate.UTC;
  window.Date = VDate;
  const rRAF = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = (cb) => rRAF(() => cb(vnow()));
  const rST = window.setTimeout.bind(window);
  const rSI = window.setInterval.bind(window);
  window.setTimeout = (fn, d = 0, ...a) => rST(fn, (Number(d) || 0) / rate, ...a);
  window.setInterval = (fn, d = 0, ...a) => rSI(fn, (Number(d) || 0) / rate, ...a);
}

// Text actually rendered inside `clip` (CSS px): text nodes + form values + placeholders.
function visibleTextIn(clip) {
  const hit = (r) => r.width > 1 && r.height > 1 && r.right > clip.x && r.left < clip.x + clip.w && r.bottom > clip.y && r.top < clip.y + clip.h;
  const shown = (el) => {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.display === 'none' || s.visibility === 'hidden' || Number(s.opacity) === 0) return false;
    }
    return true;
  };
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const t = n.textContent.trim();
    if (!t || !n.parentElement || !shown(n.parentElement)) continue;
    const range = document.createRange();
    range.selectNodeContents(n);
    if ([...range.getClientRects()].some(hit)) out.push(t);
  }
  for (const el of document.querySelectorAll('input, textarea, select')) {
    if (!shown(el) || !hit(el.getBoundingClientRect())) continue;
    if (el.value) out.push(String(el.value));
    if (el.placeholder && !el.value) out.push(el.placeholder);
  }
  return out.join('\n');
}

// Bounding rect (CSS px) for a spec: {sel, text, within, closest, last}.
function boxOf(spec) {
  const base = spec.within ? document.querySelector(spec.within) : document;
  if (!base) return null;
  let els = [...base.querySelectorAll(spec.sel || '*')];
  if (spec.text) {
    const re = spec.text.startsWith('/') ? new RegExp(spec.text.slice(1, -1)) : null;
    els = els.filter((e) => { const t = e.innerText || e.textContent || ''; return re ? re.test(t) : t.includes(spec.text); });
    // deepest matches only
    els = els.filter((e) => !els.some((o) => o !== e && e.contains(o)));
  }
  els = els.filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
  if (!els.length) return null;
  let el = spec.last ? els[els.length - 1] : els[0];
  if (spec.closest) el = el.closest(spec.closest) || el;
  const r = el.getBoundingClientRect();
  return { x: r.x, y: r.y, w: r.width, h: r.height };
}

// ---------------------------------------------------------------- node helpers
async function newPage(ctx, rate = 1) {
  const page = await ctx.newPage();
  await page.addInitScript((k) => { if (!sessionStorage.getItem('__citraRate')) sessionStorage.setItem('__citraRate', String(k)); }, rate);
  await page.addInitScript(timeHooks);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send('Animation.enable');
  page.__cdp = cdp;
  page.__rate = rate;
  page.on('framenavigated', (f) => { if (f === page.mainFrame()) cdp.send('Animation.setPlaybackRate', { playbackRate: page.__rate }).catch(() => {}); });
  return page;
}
async function setRate(page, k) {
  page.__rate = k;
  await page.evaluate((r) => window.__citraTime && window.__citraTime.setRate(r), k);
  await page.__cdp.send('Animation.setPlaybackRate', { playbackRate: k });
}
async function makeContext(browser, role, viewport = VIEW) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: DSF, colorScheme: 'light', locale: 'en-US', timezoneId: 'Asia/Ho_Chi_Minh' });
  await ctx.addInitScript(() => {
    try { localStorage.setItem('theme', 'light'); localStorage.setItem('language', 'en'); localStorage.setItem('i18nextLng', 'en'); } catch {}
  });
  const page = await newPage(ctx);
  await page.goto(BASE + '/login', { waitUntil: 'networkidle' });
  await page.fill('#username', role === 'teacher' ? IDS.teacher_email : IDS.student_email);
  await page.fill('#password', role === 'teacher' ? IDS.teacher_password : IDS.student_password);
  await page.click('button[type=submit]');
  await page.waitForURL(/dashboard|teacher/, { timeout: 20000 });
  await sleep(1200);
  await page.close();
  return ctx;
}
async function go(page, url, settle = 2500) {
  await page.goto(BASE + url, { waitUntil: 'networkidle' }).catch(() => {});
  await sleep(settle);
}
const parkMouse = (page) => page.mouse.move(VIEW.width - 4, 4);
async function scrollMainTo(page, spec, topOffset = 96) {
  await page.evaluate(({ spec, topOffset, boxSrc }) => {
    const boxOf = new Function(`return (${boxSrc})`)();
    const main = document.querySelector('main');
    const b = boxOf(spec);
    if (main && b) main.scrollTop += b.y - topOffset;
  }, { spec, topOffset, boxSrc: boxOf.toString() });
  await sleep(700);
}
async function rectOf(page, spec) {
  return page.evaluate(({ spec, boxSrc }) => new Function(`return (${boxSrc})`)()(spec), { spec, boxSrc: boxOf.toString() });
}
// Focus rects in source pixels relative to the (cropped) image.
// Clamp a source-pixel rect to the visible image (elements may extend past the viewport).
function clampRect(r, W, H) {
  const x = Math.max(0, r.x), y = Math.max(0, r.y);
  const x2 = Math.min(W, r.x + r.w), y2 = Math.min(H, r.y + r.h);
  return x2 > x && y2 > y ? { x, y, w: x2 - x, h: y2 - y } : null;
}
async function focusRects(page, specs, crop) {
  const out = {};
  const vp = page.viewportSize();
  const W = (crop ? crop.w : vp.width) * DSF;
  const H = (crop ? crop.h : vp.height) * DSF;
  for (const [name, spec] of Object.entries(specs)) {
    const b = await rectOf(page, spec);
    if (!b) throw new Error(`focus rect "${name}" not found: ${JSON.stringify(spec)}`);
    const ox = crop ? crop.x : 0;
    const oy = crop ? crop.y : 0;
    const r = clampRect({ x: Math.round((b.x - ox) * DSF), y: Math.round((b.y - oy) * DSF), w: Math.round(b.w * DSF), h: Math.round(b.h * DSF) }, W, H);
    if (!r) throw new Error(`focus rect "${name}" is outside the captured image`);
    out[name] = r;
  }
  return out;
}
// Forbidden-string guard on what is rendered inside the capture region. Returns the crop to use.
async function guard(page, id, crop = null) {
  const vp = page.viewportSize();
  const region = crop || { x: 0, y: 0, w: vp.width, h: vp.height };
  const text = await page.evaluate(visibleTextIn, region);
  const hits = findForbidden(text);
  if (!hits.length) return crop;
  const fp = SIDEBAR_FOOTER;
  const footerText = await page.evaluate(visibleTextIn, { x: fp.x, y: vp.height - (VIEW.height - fp.y), w: fp.w, h: fp.h });
  const footerHits = findForbidden(footerText);
  if (!crop && hits.every((h) => footerHits.includes(h))) {
    const cropped = { x: fp.w, y: 0, w: vp.width - fp.w, h: vp.height };
    const rest = findForbidden(await page.evaluate(visibleTextIn, cropped));
    if (!rest.length) { log(`  ${id}: forbidden ${JSON.stringify(hits)} only in sidebar footer -> cropping sidebar`); return cropped; }
  }
  throw new Error(`ABORT ${id}: forbidden on-screen strings ${JSON.stringify(hits)}`);
}
async function still(page, id, file, { focus = {}, crop = null, note } = {}) {
  const useCrop = await guard(page, id, crop);
  const dir = freshDir(id);
  const clip = useCrop ? { x: useCrop.x, y: useCrop.y, width: useCrop.w, height: useCrop.h } : undefined;
  await page.screenshot({ path: path.join(dir, file), clip, animations: 'allow' });
  const vp = page.viewportSize();
  const w = (useCrop ? useCrop.w : vp.width) * DSF;
  const h = (useCrop ? useCrop.h : vp.height) * DSF;
  manifest[id] = { kind: 'still', path: `v4/${id}/${file}`, width: w, height: h, focus: await focusRects(page, focus, useCrop),
    ...(useCrop ? { crop: { x: useCrop.x * DSF, y: useCrop.y * DSF, w, h } } : {}), ...(note ? { note } : {}) };
  saveManifest();
  log(`✓ ${id} still ${w}×${h}`);
}

// Records a dilated screenshot sequence while `actions(vsleep, mark)` runs.
// Returns raw frames [{file, t /* UI ms */}], markers {name: UI ms}.
async function recordRaw(page, id, actions, { rate = 0.15, tailMs = 1200, maxUiMs = 60000, guardEvery = 12 } = {}) {
  const rawDir = path.join(OUT, `.raw-${id}`);
  fs.rmSync(rawDir, { recursive: true, force: true });
  fs.mkdirSync(rawDir, { recursive: true });
  await setRate(page, rate);
  const t0 = Date.now();
  const ui = () => (Date.now() - t0) * rate;
  const vsleep = (ms) => sleep(ms / rate);
  const markers = {};
  const mark = (name) => { markers[name] = ui(); };
  const frames = [];
  let done = false;
  let doneAt = Infinity;
  let failure = null;
  const act = (async () => { try { await actions(vsleep, mark); } catch (e) { failure = e; } finally { done = true; doneAt = ui(); } })();
  while (!(done && ui() >= doneAt + tailMs) && ui() < maxUiMs && !failure) {
    const t = ui();
    const file = path.join(rawDir, `r${String(frames.length).padStart(5, '0')}.png`);
    try {
      await page.screenshot({ path: file, animations: 'allow', timeout: 8000 });
    } catch (e) {
      log(`  ${id}: screenshot skipped at ${Math.round(t)} ms (${e.name})`);
      continue;
    }
    frames.push({ file, t });
    if (frames.length % guardEvery === 1) await guard(page, id);
  }
  await act;
  await guard(page, id);
  await setRate(page, 1);
  if (failure) throw failure;
  if (ui() >= maxUiMs && !done) throw new Error(`${id}: actions did not finish within ${maxUiMs} UI ms`);
  const realSec = (Date.now() - t0) / 1000;
  log(`  ${id}: ${frames.length} raw frames in ${realSec.toFixed(1)} s real (${(frames.length / realSec).toFixed(1)} fps real, ` +
    `${(frames.length / (frames.at(-1).t / 1000)).toFixed(1)} unique fps in UI time)`);
  return { frames, markers, rawDir };
}
// Resample raw frames in [fromMs, toMs) onto an exact FPS grid -> public/v4/<id>/f%04d.png.
async function writeSequence(page, id, raw, fromMs, toMs, focus = {}, extra = {}) {
  const dir = freshDir(id);
  const sel = raw.frames.filter((f) => f.t >= fromMs - 1000 / FPS && f.t < toMs);
  if (!sel.length) throw new Error(`${id}: no frames in range`);
  const n = Math.max(1, Math.round((toMs - fromMs) / (1000 / FPS)));
  const used = new Set();
  let j = 0;
  for (let i = 0; i < n; i++) {
    const t = fromMs + (i * 1000) / FPS;
    while (j + 1 < sel.length && sel[j + 1].t <= t) j++;
    fs.copyFileSync(sel[j].file, path.join(dir, `f${String(i).padStart(4, '0')}.png`));
    used.add(j);
  }
  const uniqueFps = used.size / ((toMs - fromMs) / 1000);
  manifest[id] = { kind: 'sequence', path: `v4/${id}/f%04d.png`, frames: n, fps: FPS, width: VIEW.width * DSF, height: VIEW.height * DSF,
    focus: await focusRects(page, focus, null), uniqueFps: Math.round(uniqueFps * 10) / 10, ...extra };
  saveManifest();
  log(`✓ ${id} sequence ${n} frames @${FPS} (${uniqueFps.toFixed(1)} unique fps)`);
}

// ---------------------------------------------------------------- focus specs
const F = {
  scoreRing: { sel: '[data-testid=cis-score-ring]' },
  scoreSummary: { sel: '[data-testid=report-health-summary]' },
  issuesFilter: { sel: '[data-testid=queue-filter-issues]' },
  ref23Card: { text: '[23]', within: 'main', closest: 'button, [role=button], li' },
  ref7Card: { text: '[7]', within: 'main', closest: 'button, [role=button], li' },
  detailPanel: { sel: '[data-testid=citation-detail-stage]' },
};
const PROCESSING_FOCUS = {
  libraryList: { sel: '[data-testid=live-sources-queried]' },
  stageList: { sel: '[data-testid^=pipeline-step-]', closest: 'ol, ul, [class*=space-y]' },
  progress: { sel: '[data-testid=processing-progress-percent]' },
  reasoningStream: { sel: '[data-testid=processing-reasoning-stream]' },
  statusPill: { sel: '[data-testid=processing-status-pill]' },
};

// ---------------------------------------------------------------- captures
async function capPdfRefPage() {
  const dir = freshDir('pdfRefPage');
  const py = `
import fitz, json, sys
doc = fitz.open(sys.argv[1]); dpi = int(sys.argv[3]); s = dpi / 72
for pno, page in enumerate(doc):
    hits = page.search_for('[23] Smith')
    if hits: break
else:
    raise SystemExit('[23] not found')
blocks = sorted([b for b in page.get_text('blocks') if b[6] == 0], key=lambda b: (b[1], b[0]))
start = hits[0]
nxt = page.search_for('[24] ')
stop_y = nxt[0].y0 if nxt else page.rect.y1
r23 = fitz.Rect(start)
for b in blocks:
    if b[1] >= start.y0 - 1 and b[1] < stop_y - 1:
        r23 |= fitz.Rect(b[:4])
doi = page.search_for('10.9999/jecai.2024.0317')
pix = page.get_pixmap(dpi=dpi, alpha=False)
pix.save(sys.argv[2])
sc = lambda r: {'x': round(r.x0 * s), 'y': round(r.y0 * s), 'w': round(r.width * s), 'h': round(r.height * s)}
focus = {'ref23': sc(r23)}
if doi:
    d = doi[0]
    for extra in doi[1:]: d |= extra
    focus['ref23Doi'] = sc(d)
print(json.dumps({'page': pno + 1, 'width': pix.width, 'height': pix.height, 'focus': focus, 'text': page.get_text()}))
`;
  const res = JSON.parse(execFileSync(PY, ['-c', py, PDF, path.join(dir, 'page.png'), String(PDF_DPI)], { encoding: 'utf8' }));
  const hits = findForbidden(res.text);
  if (hits.length) throw new Error(`ABORT pdfRefPage: forbidden ${JSON.stringify(hits)}`);
  manifest.pdfRefPage = { kind: 'still', path: 'v4/pdfRefPage/page.png', width: res.width, height: res.height, focus: res.focus,
    note: `PDF page ${res.page} rendered with PyMuPDF at ${PDF_DPI} dpi` };
  saveManifest();
  log(`✓ pdfRefPage page ${res.page} ${res.width}×${res.height}`);
}

async function capUpload(ctx) {
  const page = await newPage(ctx);
  await go(page, '/upload');
  await parkMouse(page);
  await still(page, 'upload', 'still.png', { focus: {
    dropZone: { sel: '#upload-file-input', closest: 'div' },
    startCheck: { sel: 'button', text: 'Start Check', last: true },
    pageTitle: { sel: 'h1', text: 'New Check' },
  } });
  await page.close();
}

async function capReport(ctx) {
  const url = `/verification/report/${IDS.essay_id}`;
  if (want('reportOverview')) {
    const page = await newPage(ctx);
    await go(page, '/dashboard', 2000);
    const raw = await recordRaw(page, 'reportOverview', async (vsleep, mark) => {
      await vsleep(300);
      mark('nav');
      // In-app (SPA) navigation from the dashboard, as a user would open the report.
      await page.locator('main').getByText('thesis_2026_nguyen_minh_anh.pdf').first().click();
      await page.waitForURL(/verification\/report\/\d+/, { timeout: 30000 });
      await page.waitForSelector('[data-testid=cis-score-ring]', { timeout: 30000 });
      await vsleep(2600);
    }, { tailMs: 600, rate: RATE_OF("reportOverview") });
    await writeSequence(page, 'reportOverview', raw, raw.markers.nav, raw.frames.at(-1).t, {
      scoreRing: F.scoreRing, scoreSummary: F.scoreSummary, ref23Card: F.ref23Card, issuesFilter: F.issuesFilter, detailPanel: F.detailPanel,
    });
    fs.rmSync(raw.rawDir, { recursive: true, force: true });
    await page.close();
  }
  if (want('reportIssues')) {
    const page = await newPage(ctx);
    await go(page, url, 3000);
    await parkMouse(page);
    const raw = await recordRaw(page, 'reportIssues', async (vsleep, mark) => {
      await vsleep(500);
      mark('issues');
      await page.click('[data-testid=queue-filter-issues]');
      await vsleep(1400);
      mark('ref7');
      await page.locator('main').getByText('Devlin et al. (2021)').first().click();
      await vsleep(1300);
      mark('ref23');
      await page.locator('main').getByText('Smith & Nguyen (2024)').first().click();
      await vsleep(300);
      await parkMouse(page);
      await vsleep(1700);
    }, { tailMs: 300, rate: RATE_OF("reportIssues") });
    await writeSequence(page, 'reportIssues', raw, 0, raw.frames.at(-1).t, {
      issuesFilter: F.issuesFilter, ref23Card: F.ref23Card, ref7Card: F.ref7Card, detailPanel: F.detailPanel,
      verdictBadge: { within: '[data-testid=citation-detail-stage]', text: 'Source Not Found' },
    }, { markersMs: Object.fromEntries(Object.entries(raw.markers).map(([k, v]) => [k, Math.round(v)])) });
    fs.rmSync(raw.rawDir, { recursive: true, force: true });
    await page.close();
  }
  if (want('ref23Detail')) {
    const page = await newPage(ctx);
    await go(page, url + '?filter=issues', 3000);
    await page.locator('main').getByText('Smith & Nguyen (2024)').first().click();
    await sleep(1200);
    await parkMouse(page);
    await sleep(600);
    await still(page, 'ref23Detail', 'still.png', { focus: {
      verdictBadge: { within: '[data-testid=citation-detail-stage]', text: 'Source Not Found' },
      summary: { within: '[data-testid=citation-detail-stage]', text: 'No matching published work', closest: 'div' },
      summaryBox: { within: '[data-testid=citation-detail-stage]', text: 'Summary:', closest: '[class*=rounded]' },
      refTitle: { within: '[data-testid=citation-detail-stage]', sel: 'h1, h2, h3', text: 'Large language models' },
      fieldTable: { within: '[data-testid=citation-detail-stage]', sel: 'table' },
      ref23Card: F.ref23Card,
    } });
    await page.close();
  }
}

async function capLogicTrace(browser) {
  // Taller viewport (same 1440 width, same @2x) so the whole trace is one still for a vertical pan.
  const vp = { width: 1440, height: 1800 };
  const ctx = await makeContext(browser, 'student', vp);
  const page = await newPage(ctx);
  await go(page, `/verification/report/${IDS.essay_id}?filter=issues&drawer=trace`, 3500);
  await page.locator('main').getByText('Smith & Nguyen (2024)').first().click();
  await sleep(1200);
  await page.click('[data-testid=inspector-tab-steps]').catch(() => {});
  await sleep(900);
  await scrollMainTo(page, { sel: '[data-testid=deep-verification-drawer]' }, 24);
  await parkMouse(page);
  await sleep(800);
  await still(page, 'logicTrace', 'still.png', { focus: {
    drawer: { sel: '[data-testid=deep-verification-drawer]' },
    step1: { within: '[data-testid=deep-verification-drawer]', text: '1. Read & link citation', closest: '[class*=rounded]' },
    step2: { within: '[data-testid=deep-verification-drawer]', text: '2. Search academic libraries', closest: '[class*=rounded]' },
    step3: { within: '[data-testid=deep-verification-drawer]', text: '3. Compare details', closest: '[class*=rounded]' },
    step4: { within: '[data-testid=deep-verification-drawer]', text: '4. Apply verification checks', closest: '[class*=rounded]' },
    finalResult: { within: '[data-testid=deep-verification-drawer]', text: '5. Final Result', closest: '[class*=rounded]' },
    ruleEvidence: { within: '[data-testid=deep-verification-drawer]', text: 'Unregistered DOI Format', closest: '[class*=rounded]' },
  }, note: 'viewport 1440×1800 @2x (taller than 900 so the full trace fits one still for the vertical pan)' });
  await page.close();
  await ctx.close();
}

async function capFixFormat(ctx) {
  const page = await newPage(ctx);
  await go(page, `/verification/report/${IDS.essay_id}`, 3000);
  await parkMouse(page);
  const modal = '[data-testid=bibliography-remediation-modal]';
  const raw = await recordRaw(page, 'fixFormat', async (vsleep, mark) => {
    await vsleep(400);
    mark('open');
    await page.getByText('Fix & Format Citations').first().click();
    await page.waitForSelector(modal, { timeout: 30000 });
    await page.getByText(/^Needs Source Verification/).waitFor({ timeout: 30000 });
    await vsleep(1600);
    mark('filter');
    await page.getByText(/^Needs Source Verification/).click();
    await vsleep(300);
    await parkMouse(page);
    await vsleep(2200);
  }, { tailMs: 400, rate: RATE_OF("fixFormat") });
  await writeSequence(page, 'fixFormat', raw, 0, raw.frames.at(-1).t, {
    // Stable test ids: the dialog box is the .t-modal child of the full-screen backdrop;
    // each bibliography entry is its own remediation-entry-card-<n>.
    modal: { sel: `${modal} .t-modal` },
    fixDiff: { sel: "[data-testid=remediation-entry-card-7]" },
    ref7Before: { within: "[data-testid=remediation-entry-card-7]", text: "MISMATCHED ENTRY IN DOCUMENT", closest: "[class*=rounded-lg]" },
    ref7After: { within: "[data-testid=remediation-entry-card-7]", text: "SUGGESTED FIX & FORMAT (APA)", closest: "[class*=rounded-lg]" },
    flaggedRow: { sel: "[data-testid=remediation-entry-card-23]" },
    filterChip: { within: modal, sel: 'button', text: 'Needs Source Verification' },
  }, { markersMs: Object.fromEntries(Object.entries(raw.markers).map(([k, v]) => [k, Math.round(v)])), note: 'focus rects = final state (filter "Needs Source Verification": [7] 2021→2019 fix + [23] flagged)' });
  fs.rmSync(raw.rawDir, { recursive: true, force: true });
  await page.close();
}

async function capQuickCheck(ctx) {
  const refs = JSON.parse(fs.readFileSync(path.join(ROOT, 'capture', 'demo', 'references.json'), 'utf8'));
  const text = [1, 7, 23].map((i) => refs.find((r) => r.index === i).apa).join('\n');
  const page = await newPage(ctx);
  await go(page, '/sandbox');
  await page.locator('textarea').first().fill(text);
  await sleep(400);
  await page.getByText('Check Citations Now').click();
  await page.getByText(/^Verified: \d/).first().waitFor({ timeout: 90000 });
  await sleep(2500);
  await scrollMainTo(page, { sel: 'textarea' }, 40);
  await page.evaluate(() => { const t = document.querySelector('textarea'); if (t) t.scrollTop = 0; });
  await parkMouse(page);
  await sleep(600);
  await still(page, 'quickCheck', 'still.png', { focus: {
    input: { sel: 'textarea' },
    summaryChips: { text: '/^Verified: \\d/', closest: 'div' },
    resultVerified: { text: '#1', closest: '[class*=rounded]' },
    resultMismatch: { text: '#2', closest: '[class*=rounded]' },
    resultNotFound: { text: '#3', closest: '[class*=rounded]' },
  }, note: 'input = demo thesis refs [1], [7], [23] pasted as user input' });
  await page.close();
}

async function capTeacher(browser) {
  const ctx = await makeContext(browser, 'teacher');
  const page = await newPage(ctx);
  await go(page, `/teacher/classes/${IDS.class_id}`, 4000);
  // Frame the class title + stats + the flagged shared-reference card (unscrolled); the STUDENTS
  // roster (shows emails) starts below the fold and is never in frame (guard() verifies).
  await page.evaluate(() => { const m = document.querySelector('main'); if (m) m.scrollTop = 0; });
  await parkMouse(page);
  await sleep(700);
  await still(page, 'teacherClass', 'still.png', { focus: {
    flaggedRow: { text: 'Shared in 3 papers', closest: '[class*=rounded-xl]' },
    flaggedPanel: { text: 'Flagged & Repeated Citations Across Papers', closest: '[class*=rounded-2xl]' },
    breakdown: { text: 'Class Citation Breakdown', closest: '[class*=rounded-2xl]' },
    className: { text: 'Đồ án Tốt nghiệp CNTT 2026', sel: 'h1, h2' },
  } });
  await page.close();
  await ctx.close();
}

async function capLive(ctx) {
  const page = await newPage(ctx);
  await go(page, '/upload', 3000);
  await parkMouse(page);
  const pdfB64 = fs.readFileSync(PDF).toString('base64');
  const name = path.basename(PDF);
  await page.evaluate(({ b64, name }) => {
    const bin = atob(b64);
    const u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    window.__demoFile = new File([u8], name, { type: 'application/pdf' });
  }, { b64: pdfB64, name });
  const dz = await rectOf(page, { sel: '#upload-file-input' });
  const fire = (type, x, y) => page.evaluate(({ type, x, y }) => {
    const dt = new DataTransfer();
    dt.items.add(window.__demoFile);
    const target = document.elementFromPoint(x, y) || document.querySelector('#upload-file-input');
    target.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: dt, clientX: x, clientY: y }));
  }, { type, x, y });
  let essayUrl = null;
  let processingFocus = {};
  const raw = await recordRaw(page, 'uploadDrop', async (vsleep, mark) => {
    await vsleep(600);
    const cx = dz.x + dz.w / 2;
    const cy = dz.y + dz.h / 2;
    mark('dragenter');
    await fire('dragenter', cx, cy);
    for (let i = 0; i < 6; i++) { await fire('dragover', cx, cy); await vsleep(150); }
    mark('drop');
    await fire('drop', cx, cy);
    await vsleep(1500);
    mark('start');
    const btn = page.locator('button', { hasText: 'Start Check' }).last();
    await btn.hover();
    await vsleep(400);
    await btn.click();
    await page.waitForURL(/verification\/processing\/\d+/, { timeout: 60000 });
    mark('processing');
    essayUrl = page.url();
    // Scroll (instant, as a user would) so the live stage list + library lookups are in frame.
    await page.waitForSelector('[data-testid^=pipeline-step-]', { timeout: 60000 });
    await page.evaluate(() => {
      const main = document.querySelector('main');
      const h = [...document.querySelectorAll('main *')].find((e) => e.children.length === 0 && e.textContent.trim() === 'Live Verification Progress');
      const card = h && (h.closest('[class*=rounded-2xl]') || h.parentElement);
      if (main && card) main.scrollTop += card.getBoundingClientRect().top - 16;
    });
    mark('scrolled');
    // processing: until the page hands over to the report (real pipeline, real wall clock).
    // Keep the latest focus measurement taken while the processing view is still on screen.
    // Exact hand-over time: SPA navigation to the report fires framenavigated.
    let reportAt = null;
    page.on("framenavigated", (f) => { if (f === page.mainFrame() && reportAt === null && /verification\/report\/\d+/.test(f.url())) { reportAt = true; mark("report"); } });
    const deadline = Date.now() + 900000;
    let lastMeasure = 0;
    while (!/verification\/report\/\d+/.test(page.url())) {
      if (Date.now() > deadline) throw new Error('processing did not finish');
      if (Date.now() - lastMeasure < 1500) { await sleep(150); continue; }
      lastMeasure = Date.now();
      try {
        const pf = {};
        for (const [k, spec] of Object.entries(PROCESSING_FOCUS)) {
          const b = await rectOf(page, spec);
          const r = b && clampRect({ x: Math.round(b.x * DSF), y: Math.round(b.y * DSF), w: Math.round(b.w * DSF), h: Math.round(b.h * DSF) }, VIEW.width * DSF, VIEW.height * DSF);
          if (r) pf[k] = r;
        }
        if (/verification\/processing/.test(page.url()) && Object.keys(pf).length) processingFocus = pf;
      } catch {}
    }
    if (reportAt === null) mark("report");
    await vsleep(800);
  }, { tailMs: 0, rate: RATE_OF("live"), maxUiMs: 900000 * RATE_OF("live") + 20000, guardEvery: 8 });
  const m = raw.markers;
  await writeSequence(page, 'uploadDrop', raw, 0, m.processing, {}, {
    markersMs: { dragenter: Math.round(m.dragenter), drop: Math.round(m.drop), start: Math.round(m.start) },
  });
  // Focus rects for uploadDrop come from the upload page; re-measure on a fresh upload page.
  const up = await newPage(ctx);
  await go(up, '/upload', 2000);
  manifest.uploadDrop.focus = await focusRects(up, {
    dropZone: { sel: '#upload-file-input', closest: 'div' },
    startCheck: { sel: 'button', text: 'Start Check', last: true },
  }, null);
  await up.close();
  const pid = essayUrl.match(/processing\/(\d+)/)[1];
  await writeSequence(page, "processing", raw, m.processing, m.report - 2000 / FPS, {}, {
    essayId: Number(pid),
    timelapse: `client UI time runs at ${RATE_OF('live')}× wall clock during capture; server events keep wall-clock pace (this run's pipeline finished in ~2 s on cached lookups, so pacing is effectively real)`,
    markersMs: { scrolled: Math.round(m.scrolled - m.processing), report: Math.round(m.report - m.processing) },
    note: 'focus rects = last processing-view state before the hand-over to the report',
  });
  manifest.processing.focus = processingFocus;
  saveManifest();
  fs.rmSync(raw.rawDir, { recursive: true, force: true });
  await page.close();
}

// ---------------------------------------------------------------- main
fs.mkdirSync(OUT, { recursive: true });
if (want('pdfRefPage')) await capPdfRefPage();
const browser = await chromium.launch();
try {
  const needStudent = ['upload', 'reportOverview', 'reportIssues', 'ref23Detail', 'fixFormat', 'quickCheck', 'uploadDrop', 'processing'].some(want);
  const student = needStudent ? await makeContext(browser, 'student') : null;
  if (want('upload')) await capUpload(student);
  if (['reportOverview', 'reportIssues', 'ref23Detail'].some(want)) await capReport(student);
  if (want('logicTrace')) await capLogicTrace(browser);
  if (want('fixFormat')) await capFixFormat(student);
  if (want('quickCheck')) await capQuickCheck(student);
  if (want('teacherClass')) await capTeacher(browser);
  if (want('uploadDrop') || want('processing')) await capLive(student);
} finally {
  await browser.close();
}
log('manifest ->', path.relative(ROOT, MANIFEST));
