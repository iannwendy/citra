// Verify src/v4/captures.json against public/v4 and build the review grid
// (first + last frame of every capture) -> out/v4-captures-grid.jpg.
// Usage (from marketing/citra-promo/): node capture/verify_v4.mjs
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'src', 'v4', 'captures.json'), 'utf8'));
const IDS = ['pdfRefPage', 'upload', 'uploadDrop', 'processing', 'reportOverview', 'reportIssues',
  'ref23Detail', 'logicTrace', 'fixFormat', 'teacherClass', 'quickCheck'];

const pngSize = (f) => { const b = Buffer.alloc(24); const fd = fs.openSync(f, 'r'); fs.readSync(fd, b, 0, 24, 0); fs.closeSync(fd); return [b.readUInt32BE(16), b.readUInt32BE(20)]; };
const errors = [];
const tiles = [];
for (const id of IDS) {
  const e = manifest[id];
  if (!e) { errors.push(`${id}: missing from captures.json`); continue; }
  const files = e.kind === 'sequence'
    ? Array.from({ length: e.frames }, (_, i) => path.join(ROOT, 'public', e.path.replace('%04d', String(i).padStart(4, '0'))))
    : [path.join(ROOT, 'public', e.path)];
  const missing = files.filter((f) => !fs.existsSync(f));
  if (missing.length) { errors.push(`${id}: ${missing.length} missing file(s), e.g. ${missing[0]}`); continue; }
  for (const f of [files[0], files.at(-1)]) {
    const [w, h] = pngSize(f);
    if (w !== e.width || h !== e.height) errors.push(`${id}: ${path.basename(f)} is ${w}×${h}, manifest says ${e.width}×${e.height}`);
  }
  // UI captures must be ≥ 2880 px wide; the PDF page is rendered at the brief's 300 dpi (A4 = 2481 px).
  if (id !== 'pdfRefPage' && e.width < 2880) errors.push(`${id}: width ${e.width} < 2880`);
  for (const [k, r] of Object.entries(e.focus || {})) {
    if (r.x < 0 || r.y < 0 || r.x + r.w > e.width + 1 || r.y + r.h > e.height + 1) errors.push(`${id}: focus ${k} outside image ${JSON.stringify(r)}`);
  }
  if (e.kind === 'sequence' && !(e.fps >= 30)) errors.push(`${id}: fps ${e.fps} < 30`);
  tiles.push({ id, file: files[0], label: 'first' }, { id, file: files.at(-1), label: 'last' });
  console.log(`ok ${id.padEnd(15)} ${e.kind.padEnd(8)} ${e.width}×${e.height}${e.kind === 'sequence' ? ` ${e.frames}f @${e.fps} (unique ${e.uniqueFps})` : ''} focus=[${Object.keys(e.focus || {}).join(', ')}]`);
}

if (tiles.length) {
  const W = 720, H = 450, COLS = 4;
  const args = ['-y', '-loglevel', 'error'];
  for (const t of tiles) args.push('-i', t.file);
  const chains = tiles.map((t, i) => `[${i}:v]scale=${W}:${H}:force_original_aspect_ratio=decrease,pad=${W}:${H}:(ow-iw)/2:(oh-ih)/2:color=0x202020[t${i}]`);
  const layout = tiles.map((_, i) => `${(i % COLS) * W}_${Math.floor(i / COLS) * H}`).join('|');
  const filter = `${chains.join(';')};${tiles.map((_, i) => `[t${i}]`).join('')}xstack=inputs=${tiles.length}:layout=${layout}:fill=0x101010`;
  const out = path.join(ROOT, 'out', 'v4-captures-grid.jpg');
  fs.mkdirSync(path.dirname(out), { recursive: true });
  execFileSync('ffmpeg', [...args, '-filter_complex', filter, '-frames:v', '1', '-q:v', '3', out]);
  console.log('grid ->', path.relative(ROOT, out), '(4 columns, row-major: ' + tiles.map((t) => `${t.id}:${t.label}`).join(', ') + ')');
}
if (errors.length) { console.error('FAIL\n' + errors.join('\n')); process.exit(1); }
console.log('PASS');
