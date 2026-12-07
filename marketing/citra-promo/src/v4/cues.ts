/**
 * Beat-locked cue sheet for film v4 (pure TS — imported by the Acts and by node:test).
 * The analysed grid (src/v4/beatgrid.json) is a strict 115 BPM pulse starting at 0.0271 s;
 * every in-shot event below is expressed as a beat index so cuts, clicks and locks stay on the music.
 */
export const BPM = 115;
export const BEAT0 = 0.0271;
export const BEAT_SEC = 60 / BPM;
export const EIGHTH_SEC = BEAT_SEC / 2;

export const beat = (n: number): number => BEAT0 + n * BEAT_SEC;

/**
 * Retimes a real capture so two of its real events (ms into the capture) land on two cue times.
 * Returns the playbackRate and the film time at which capture time 0 plays.
 */
export function retimeSequence(opts: {
  aMs: number;
  aAt: number;
  bMs: number;
  bAt: number;
}): { rate: number; start: number } {
  const rate = (opts.bMs - opts.aMs) / 1000 / (opts.bAt - opts.aAt);
  const start = opts.aAt - opts.aMs / 1000 / rate;
  return { rate, start };
}

// --- Shot 7 · New Check: the real drop (frame 46, 1.53 s) on b45, the real Start Check click on b49.
export const UPLOAD_SEQ = retimeSequence({ aMs: 1530, aAt: beat(45), bMs: 3039, bAt: beat(49) });

// --- Shot 8 · Processing: 97 frames (frame 0 is a stray /upload frame). Live ticking spans
// frames 1–62, the page scrolls to the final state at frame 63. Half speed stretches the real
// ticking across the type beat; the camera then pushes into the library row.
export const PROCESSING_SEQ = { start: beat(52), rate: 0.5, startFrame: 1 } as const;

// --- Shot 9 · Report (starts on the drop, b64).
// reportOverview has no native ring animation after frame 3 → all motion is camera.
// reportIssues frame 0 is pixel-identical to the overview's final state, so the swap is seamless.
// Real events in reportIssues: Issues filter click = frame 15 (0.5 s), [7] select = frame 58,
// [23] select = frame 98. The snap-zoom (0.3 s) hides a skip past the [7] detour.
const SNAP_END = beat(72);
const SNAP_START = SNAP_END - 0.3;
const SNAP_MID = (SNAP_START + SNAP_END) / 2;
const ISSUES_B_FRAME = 78;
export const REPORT_SEQ = {
  overviewFrame: 3,
  swapAt: beat(69),
  filterClickAt: beat(70),
  issuesAStart: beat(70) - 15 / 30,
  snapStart: SNAP_START,
  snapEnd: SNAP_END,
  snapMid: SNAP_MID,
  ref23ClickAt: beat(73),
  issuesBFrame: ISSUES_B_FRAME,
  issuesBStart: beat(73) - (98 - ISSUES_B_FRAME) / 30,
} as const;

// --- Shot 10 · Night interstitial "Not found. Anywhere." (3 beats) then the [23] verdict macro.
export const INTERSTITIAL = { start: beat(80), end: beat(83) } as const;

// --- Shot 12 · Fix & Format: type "Fixed in one click." cleanly on Day stage until beat(109),
// then cut to the filtered [7] + [23] state (frame 62+) with focus locked onto [7].
export const FIX_SEQ = { startFrame: 62, start: beat(109), popAt: beat(109) } as const;

// --- Sound design: subtle, only on real clicks + one low hit on "never published".
export type SfxCue = {
  id: string;
  shot: number;
  t: number;
  src: 'audio/sfx_click.wav' | 'audio/sfx_low_hit.wav';
  volume: number;
};

export const SFX_CUES: SfxCue[] = [
  { id: 'never-published-low-hit', shot: 4, t: beat(19), src: 'audio/sfx_low_hit.wav', volume: 0.5 },
  { id: 'upload-start-check', shot: 7, t: beat(49), src: 'audio/sfx_click.wav', volume: 0.3 },
  { id: 'report-issues-filter', shot: 9, t: REPORT_SEQ.filterClickAt, src: 'audio/sfx_click.wav', volume: 0.28 },
  { id: 'report-select-ref23', shot: 9, t: REPORT_SEQ.ref23ClickAt, src: 'audio/sfx_click.wav', volume: 0.3 },
  { id: 'fix-format-open', shot: 12, t: FIX_SEQ.popAt, src: 'audio/sfx_click.wav', volume: 0.26 },
];

// --- Shot 17 · Montage: 6 beat-locked cuts from 6 already-introduced real captures, 6 different camera moves.
export type MontageMove = 'push' | 'pull' | 'tilt' | 'lateral' | 'vertical' | 'settle';
export const MONTAGE: Array<{ start: number; capture: string; move: MontageMove }> = [
  { start: beat(149), capture: 'uploadDrop', move: 'push' },
  { start: beat(151), capture: 'processing', move: 'pull' },
  { start: beat(153), capture: 'reportIssues', move: 'tilt' },
  { start: beat(155), capture: 'logicTrace', move: 'vertical' },
  { start: beat(157), capture: 'fixFormat', move: 'lateral' },
  { start: beat(159), capture: 'teacherClass', move: 'settle' },
];
