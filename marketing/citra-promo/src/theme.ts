import { continueRender, delayRender, staticFile } from 'remotion';
import { loadFont as loadJakarta } from '@remotion/google-fonts/PlusJakartaSans';
import { loadFont as loadMono } from '@remotion/google-fonts/JetBrainsMono';
import { loadFont as loadSerif } from '@remotion/google-fonts/SourceSerif4';
import timeline from './timeline.json';
import { sec as secBase } from './components/motionKit';

export const FPS = timeline.fps;
export const sec = (s: number) => secBase(s, FPS);

/**
 * Solva Warm Editorial v3.2 Palette — 80%+ archival paper, strict semantic ink rule,
 * one matte book-print charcoal contrast plate, zero neon/obsidian/purple accents.
 */
export const C = {
  // Primary Archival Paper World & Desk Key Light
  ivory: '#FAF8F3',
  paper: '#FFFDF9',
  paperShade: '#F4EFE4',
  sand: '#F1EDE3',
  sandDeep: '#E5DFD1',

  // Charcoal & Slate Editorial Ink
  ink: '#1C1B18',
  inkSoft: '#35342F',
  muted: '#636058',
  faint: '#949186',

  // Matte Book-Print Charcoal Contrast Plate (Beat 4.1)
  charcoal: '#181715',
  charcoalInk: '#FAF8F3',

  // Hairlines & Warm Charcoal Contact Shadows
  line: 'rgba(28, 27, 24, 0.09)',
  lineStrong: 'rgba(28, 27, 24, 0.18)',
  shadowSubtle: 'rgba(28, 27, 24, 0.05)',
  shadowSoft: 'rgba(28, 27, 24, 0.10)',
  shadowDeep: 'rgba(28, 27, 24, 0.14)',

  // Strict Semantic Ink Rule (K1)
  forest: '#2E624A',
  mint: '#E6F0EA',
  vermilion: '#B83227',
  vermilionSoft: '#FBECEB',
  ochre: '#B36B14',
  ochreSoft: '#FDF3E4',

  // Semantic Aliases
  red: '#B83227',
  redSoft: '#FBECEB',
  amber: '#B36B14',
  amberSoft: '#FDF3E4',
} as const;

const jakarta = loadJakarta('normal', {
  weights: ['400', '500', '600', '700'],
  subsets: ['latin', 'latin-ext', 'vietnamese'],
});

const mono = loadMono('normal', {
  weights: ['400', '500', '600', '700'],
  subsets: ['latin', 'latin-ext', 'vietnamese'],
});

const serif = loadSerif('normal', {
  weights: ['300', '400', '500', '600'],
  subsets: ['latin', 'latin-ext', 'vietnamese'],
});

loadSerif('italic', {
  weights: ['300', '400'],
  subsets: ['latin', 'latin-ext', 'vietnamese'],
});

export const F = {
  /** English display headlines ONLY (Sentient is Latin-only, guarded by isSentientSafe). */
  display: 'Sentient, "Source Serif 4", Georgia, serif',
  /** Clean UI controls, scholarly index labels & Vietnamese cohort metadata. */
  sans: jakarta.fontFamily,
  /** Minimal rule IDs, DOIs & numeric audit counters. */
  mono: mono.fontFamily,
  /** Thesis bibliography prose & side-by-side abstract evidence quotes. */
  serif: serif.fontFamily,
} as const;

if (typeof window !== 'undefined' && typeof FontFace !== 'undefined') {
  const handle = delayRender('Loading Sentient display font');
  const faces = [
    new FontFace('Sentient', `url(${staticFile('fonts/Sentient-Light.woff2')}) format("woff2")`, {
      weight: '300',
    }),
    new FontFace('Sentient', `url(${staticFile('fonts/Sentient-Regular.woff2')}) format("woff2")`, {
      weight: '400',
    }),
  ];
  Promise.all(faces.map((f) => f.load()))
    .then((loaded) => {
      loaded.forEach((f) => document.fonts.add(f));
      continueRender(handle);
    })
    .catch(() => continueRender(handle));
}
