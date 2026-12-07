import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import {
  FILM_ASSET_VERSION,
  FILM_MEDIA_BASE,
  FILM_VARIANTS,
  SolvaFilmSection,
  TEASER_VARIANTS,
  pickVariant,
} from './CitraFilm';

describe('CitraFilm 90s · 120fps hybrid ladder & landing section', () => {
  it('points to /media/citra-film-v2 and provides both 120fps high-tier and 60fps fallback variants', () => {
    expect(FILM_MEDIA_BASE).toBe('/media/citra-film-v2');
    expect(FILM_VARIANTS.every((v) => v.src.startsWith('/media/citra-film-v2/'))).toBe(true);
    expect(FILM_VARIANTS.some((v) => v.fps === 120 && v.width === 2560)).toBe(true);
    expect(FILM_VARIANTS.some((v) => v.fps === 120 && v.width === 1920)).toBe(true);
    expect(FILM_VARIANTS.some((v) => v.fps === 60 && v.width === 1920)).toBe(true);
    expect(FILM_VARIANTS.some((v) => v.fps === 60 && v.width === 1280)).toBe(true);
  });

  it('appends ?v=<FILM_ASSET_VERSION> cache-busting queries to variants, fallback stream, posters, and subtitle tracks', () => {
    const suffix = `?v=${FILM_ASSET_VERSION}`;
    expect(FILM_ASSET_VERSION).toBe('v4');
    expect(FILM_VARIANTS.every((v) => v.src.endsWith(suffix))).toBe(true);
    expect(TEASER_VARIANTS.every((v) => v.src.endsWith(suffix))).toBe(true);

    const playStub = vi
      .spyOn(HTMLMediaElement.prototype, 'play')
      .mockImplementation(() => Promise.resolve());
    try {
      render(<SolvaFilmSection lang="en" />);
      fireEvent.click(screen.getByTestId('citra-film-play'));
      const video = screen.getByLabelText('Watch the CITRA film') as HTMLVideoElement;
      expect(video.getAttribute('src')).toBe(
        `${FILM_MEDIA_BASE}/film-1080p.h264.mp4${suffix}`,
      );
      for (const track of Array.from(video.querySelectorAll('track'))) {
        expect(track.getAttribute('src')).toMatch(new RegExp(`\\?v=${FILM_ASSET_VERSION}$`));
      }
    } finally {
      playStub.mockRestore();
    }

    const citraFilmSource = fs.readFileSync(path.resolve(__dirname, './CitraFilm.tsx'), 'utf8');
    for (const poster of [
      'poster-1280.avif',
      'poster-2560.avif',
      'poster-1280.webp',
      'poster-2560.webp',
      'poster-1280.jpg',
    ]) {
      expect(citraFilmSource).toContain(`filmAssetUrl('${poster}')`);
    }
  });

  it('probes MediaCapabilities with actual variant framerate (120 vs 60) and falls back cleanly on 60Hz decoders', async () => {
    const origCreate = document.createElement.bind(document);
    const createSpy = vi.spyOn(document, 'createElement').mockImplementation(((tag: string) => {
      const el = origCreate(tag);
      if (tag === 'video') {
        Object.defineProperty(el, 'canPlayType', {
          value: () => 'probably',
        });
      }
      return el;
    }) as typeof document.createElement);

    const seenFramerates: number[] = [];
    const origMc = navigator.mediaCapabilities;
    Object.defineProperty(navigator, 'mediaCapabilities', {
      configurable: true,
      value: {
        decodingInfo: vi.fn(async (cfg: { video: { framerate: number } }) => {
          seenFramerates.push(cfg.video.framerate);
          const is120 = cfg.video.framerate === 120;
          return {
            supported: true,
            smooth: !is120,
            powerEfficient: !is120,
          };
        }),
      },
    });

    try {
      const chosen = await pickVariant(FILM_VARIANTS, 1920);
      expect(seenFramerates).toContain(120);
      expect(seenFramerates).toContain(60);
      expect(chosen.fps).toBe(60);
      expect(chosen.width).toBe(1920);
      expect(chosen.src).toBe(`${FILM_MEDIA_BASE}/film-1080p.av1.mp4?v=${FILM_ASSET_VERSION}`);
    } finally {
      createSpy.mockRestore();
      Object.defineProperty(navigator, 'mediaCapabilities', {
        configurable: true,
        value: origMc,
      });
    }
  });

  it('renders updated 90-second / 1:30 · 120fps bilingual labels and mounts v2 fallback stream on play', () => {
    const playStub = vi
      .spyOn(HTMLMediaElement.prototype, 'play')
      .mockImplementation(() => Promise.resolve());

    try {
      const { unmount } = render(<SolvaFilmSection lang="vi" />);
      expect(screen.getByText(/90 giây/i)).toBeTruthy();
      expect(screen.getByText(/1:30/)).toBeTruthy();

      fireEvent.click(screen.getByTestId('citra-film-play'));
      const video = screen.getByLabelText('Xem phim giới thiệu CITRA') as HTMLVideoElement;
      expect(video.getAttribute('src')).toContain('/media/citra-film-v2/');
      unmount();

      render(<SolvaFilmSection lang="en" />);
      expect(screen.getByText(/90-second film/i)).toBeTruthy();
      expect(screen.getByTestId('citra-film-section').textContent).toMatch(/ninety seconds/i);
    } finally {
      playStub.mockRestore();
    }
  });

  it('ships every citra-film-v2 video stream, teaser, and responsive poster non-empty on disk and removes citra-film-v1', () => {
    const publicDir = path.resolve(__dirname, '../../../public');
    expect(fs.existsSync(path.join(publicDir, 'media/citra-film-v1'))).toBe(false);

    const expectedAssets = [
      ...FILM_VARIANTS.map((v) => v.src),
      ...TEASER_VARIANTS.map((v) => v.src),
      `${FILM_MEDIA_BASE}/poster-2560.avif`,
      `${FILM_MEDIA_BASE}/poster-2560.webp`,
      `${FILM_MEDIA_BASE}/poster-1280.avif`,
      `${FILM_MEDIA_BASE}/poster-1280.webp`,
      `${FILM_MEDIA_BASE}/poster-1280.jpg`,
    ];

    for (const rel of expectedAssets) {
      const cleanRel = rel.split('?')[0].replace(/^\//, '');
      const abs = path.join(publicDir, cleanRel);
      expect(fs.existsSync(abs), `missing asset: ${abs}`).toBe(true);
      expect(fs.statSync(abs).size, `empty asset: ${abs}`).toBeGreaterThan(10_000);
    }
  });

  it('mounts toggleable vi and en WebVTT subtitle tracks on play, defaulting vi on when lang="vi" and all tracks off when lang="en"', () => {
    const playStub = vi
      .spyOn(HTMLMediaElement.prototype, 'play')
      .mockImplementation(() => Promise.resolve());

    const assertTracks = (video: HTMLVideoElement, expectViDefault: boolean) => {
      const tracks = Array.from(video.querySelectorAll('track'));
      expect(tracks).toHaveLength(2);

      const viTrack = tracks.find((t) => t.getAttribute('srclang') === 'vi');
      const enTrack = tracks.find((t) => t.getAttribute('srclang') === 'en');
      expect(viTrack).toBeTruthy();
      expect(enTrack).toBeTruthy();

      expect(viTrack!.getAttribute('src')).toBe(
        `/media/citra-film-v2/subtitles-vi.vtt?v=${FILM_ASSET_VERSION}`,
      );
      expect(viTrack!.getAttribute('kind')).toBe('subtitles');
      expect(viTrack!.getAttribute('label')).toBe('Tiếng Việt');
      expect(viTrack!.hasAttribute('default')).toBe(expectViDefault);
      expect(viTrack!.default).toBe(expectViDefault);

      expect(enTrack!.getAttribute('src')).toBe(
        `/media/citra-film-v2/subtitles-en.vtt?v=${FILM_ASSET_VERSION}`,
      );
      expect(enTrack!.getAttribute('kind')).toBe('subtitles');
      expect(enTrack!.getAttribute('label')).toBe('English');
      expect(enTrack!.hasAttribute('default')).toBe(false);
      expect(enTrack!.default).toBe(false);
    };

    try {
      const { unmount } = render(<SolvaFilmSection lang="vi" />);
      fireEvent.click(screen.getByTestId('citra-film-play'));
      assertTracks(screen.getByLabelText('Xem phim giới thiệu CITRA') as HTMLVideoElement, true);
      unmount();

      render(<SolvaFilmSection lang="en" />);
      fireEvent.click(screen.getByTestId('citra-film-play'));
      assertTracks(screen.getByLabelText('Watch the CITRA film') as HTMLVideoElement, false);
    } finally {
      playStub.mockRestore();
    }
  });

  it('ships valid, non-overlapping v4 cinema-paced WebVTT subtitle files for both vi and en on disk', () => {
    const publicDir = path.resolve(__dirname, '../../../public');
    const timelinePath = path.resolve(
      __dirname,
      '../../../../marketing/citra-promo/src/v4/timeline.v4.json',
    );
    // Fallback for isolated web checkouts; must track shot 18's resolveAt in marketing/citra-promo/src/v4/timeline.v4.json.
    let shot18ResolveAt = 88.722752;
    let lowerThirdTypeWindows: Array<{ id: number; start: number; end: number }> = [
      { id: 3, start: 6.28797, end: 9.940143 },
      { id: 15, start: 69.940143, end: 74.114057 },
      { id: 16, start: 74.114057, end: 77.76623 },
    ];
    if (fs.existsSync(timelinePath)) {
      const timeline = JSON.parse(fs.readFileSync(timelinePath, 'utf8')) as {
        shots: Array<{ id: number; start: number; end: number; resolveAt?: number }>;
      };
      const shot18 = timeline.shots.find((s) => s.id === 18);
      if (typeof shot18?.resolveAt === 'number') {
        shot18ResolveAt = shot18.resolveAt;
      }
      const tracked = [3, 15, 16]
        .map((id) => timeline.shots.find((s) => s.id === id))
        .filter((s): s is { id: number; start: number; end: number } => Boolean(s));
      if (tracked.length === 3) {
        lowerThirdTypeWindows = tracked.map(({ id, start, end }) => ({ id, start, end }));
      }
    }

    const parseVttSec = (stamp: string): number => {
      const m = /^(?:(\d{2}):)?(\d{2}):(\d{2}\.\d{3})$/.exec(stamp);
      expect(m, `invalid WebVTT timestamp: "${stamp}"`).not.toBeNull();
      const hours = Number(m![1] ?? '0');
      const mins = Number(m![2]);
      const secs = Number(m![3]);
      expect(mins).toBeLessThan(60);
      expect(secs).toBeLessThan(60);
      return hours * 3600 + mins * 60 + secs;
    };

    for (const rel of ['media/citra-film-v2/subtitles-vi.vtt', 'media/citra-film-v2/subtitles-en.vtt']) {
      const abs = path.join(publicDir, rel);
      expect(fs.existsSync(abs), `missing subtitle file: ${abs}`).toBe(true);
      const raw = fs.readFileSync(abs, 'utf8').replace(/\r\n/g, '\n').trim();
      expect(raw.length).toBeGreaterThan(0);
      expect(raw.startsWith('WEBVTT\n\n')).toBe(true);

      const blocks = raw
        .slice('WEBVTT'.length)
        .trim()
        .split(/\n{2,}/)
        .filter((b) => !b.startsWith('NOTE'));
      expect(blocks.length).toBeGreaterThanOrEqual(12);

      const decodeVttEntities = (s: string) =>
        s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>');

      let prevEnd = 0;
      const parsedCues: Array<{ start: number; end: number; settings: string; rendered: string }> = [];
      for (const block of blocks) {
        const lines = block.split('\n').map((l) => l.trimEnd());
        const timingIdx = lines[0]?.includes('-->') ? 0 : 1;
        const timingLine = lines[timingIdx] ?? '';
        const match = /^(\S+)\s+-->\s+(\S+)(?:\s+(.*))?$/.exec(timingLine);
        expect(match, `invalid cue timing line in ${rel}: "${timingLine}"`).not.toBeNull();

        const start = parseVttSec(match![1]);
        const end = parseVttSec(match![2]);
        const settings = (match![3] ?? '').trim();
        expect(start).toBeGreaterThanOrEqual(0);
        expect(end).toBeLessThanOrEqual(90);
        expect(start).toBeLessThan(end);
        expect(prevEnd).toBeLessThanOrEqual(start);
        prevEnd = end;

        const textLines = lines.slice(timingIdx + 1).filter((l) => l.trim().length > 0);
        expect(textLines.length).toBeGreaterThanOrEqual(1);
        expect(textLines.length).toBeLessThanOrEqual(2);
        for (const textLine of textLines) {
          expect(textLine.length, `cue line too long in ${rel}: "${textLine}"`).toBeLessThanOrEqual(46);
          expect(
            textLine,
            `unescaped ampersand in WebVTT cue in ${rel}: "${textLine}"`,
          ).not.toMatch(/(?<!&amp;|&lt;|&gt;)&(?!amp;|lt;|gt;)/);
        }

        const rendered = textLines.map(decodeVttEntities).join(' ');
        const cps = rendered.length / (end - start);
        expect(
          cps,
          `cue reading speed ${cps.toFixed(2)} cps exceeds 17 cps in ${rel} [${start}..${end}]: "${rendered}"`,
        ).toBeLessThanOrEqual(17);
        parsedCues.push({ start, end, settings, rendered });
      }

      // Cues overlapping burned-in lower-third / bottom-25% type (Shots 3, 15, 16) must lift via top line: setting
      for (const win of lowerThirdTypeWindows) {
        const overlapping = parsedCues.filter((c) => c.end > win.start && c.start < win.end);
        expect(overlapping.length, `expected cue inside shot ${win.id} in ${rel}`).toBeGreaterThanOrEqual(1);
        for (const cue of overlapping) {
          const lineMatch = /\bline:(\d+(?:\.\d+)?)%/.exec(cue.settings);
          expect(
            lineMatch,
            `cue in shot ${win.id} [${cue.start}..${cue.end}] in ${rel} missing top line:% setting (got "${cue.settings}")`,
          ).not.toBeNull();
          expect(
            Number(lineMatch![1]),
            `cue in shot ${win.id} in ${rel} should sit near top (line <= 15%), got ${lineMatch![1]}%`,
          ).toBeLessThanOrEqual(15);
        }
      }

      // Ensure cues describing delayed UI reveals do not appear before those UI panels fade in
      for (const cue of parsedCues) {
        if (/Crossref|OpenAlex/i.test(cue.rendered)) {
          expect(cue.start, `Shot 8 UI cue premature in ${rel}`).toBeGreaterThanOrEqual(28.72);
        }
        if (/Filter Issues|Lọc Vấn đề/i.test(cue.rendered)) {
          expect(cue.start, `Shot 9 Issues cue premature in ${rel}`).toBeGreaterThanOrEqual(36.02);
        }
        if (/\bNOT FOUND\b/.test(cue.rendered) || /Logic trace|Chuỗi suy luận/i.test(cue.rendered)) {
          expect(cue.start, `Shot 11 logicTrace cue premature in ${rel}`).toBeGreaterThanOrEqual(50.63);
        }
        if (/Devlin/i.test(cue.rendered)) {
          expect(cue.start, `Shot 12 fixFormat cue premature in ${rel}`).toBeGreaterThanOrEqual(56.89);
        }
        if (/Phạm Huy|Trần Linh|Nguyễn Minh Anh/i.test(cue.rendered)) {
          expect(cue.start, `Shot 13 teacherClass cue premature in ${rel}`).toBeGreaterThanOrEqual(62.63);
        }
      }

      expect(prevEnd, `last cue in ${rel} must end at or before shot 18 resolveAt`).toBeLessThanOrEqual(
        shot18ResolveAt,
      );

      const cueBody = blocks
        .flatMap((b) => {
          const ls = b.split('\n');
          const idx = ls[0]?.includes('-->') ? 0 : 1;
          return ls.slice(idx + 1);
        })
        .join('\n');

      expect(cueBody).toContain('47');
      expect(cueBody).toContain('[23]');
      expect(cueBody).toContain('Smith &amp; Nguyen');
      expect(cueBody).toContain('10.9999');
      expect(cueBody).toContain('citra.io.vn');
      expect(cueBody).not.toMatch(/Kowalski|thesis_2026\.pdf|57[.,]33%|99[.,]96%/);

      if (rel.endsWith('subtitles-vi.vtt')) {
        expect(cueBody).toContain('99,67%');
        expect(cueBody).toContain('120.000');
        expect(cueBody).toContain('18.000');
        expect(cueBody).toContain('6.480');
        expect(cueBody).not.toMatch(/\b\d+\.\d+%/);
        expect(cueBody).not.toMatch(/\b\d{1,3},\d{3}\b/);
      } else {
        expect(cueBody).toContain('99.67%');
        expect(cueBody).toContain('120,000');
        expect(cueBody).toContain('18,000');
        expect(cueBody).toContain('6,480');
      }
    }
  });

  it('syncs active video.textTracks mode live when lang toggles mid-playback without remounting video', () => {
    const origCreate = document.createElement.bind(document);
    const createSpy = vi.spyOn(document, 'createElement').mockImplementation(((tag: string) => {
      const el = origCreate(tag);
      if (tag === 'video') {
        const tracks = [
          { language: 'vi', mode: 'disabled' as TextTrackMode },
          { language: 'en', mode: 'disabled' as TextTrackMode },
        ];
        Object.defineProperty(el, 'textTracks', {
          configurable: true,
          value: tracks,
        });
      }
      return el;
    }) as typeof document.createElement);

    const playStub = vi
      .spyOn(HTMLMediaElement.prototype, 'play')
      .mockImplementation(() => Promise.resolve());

    try {
      const { rerender } = render(<SolvaFilmSection lang="vi" />);
      fireEvent.click(screen.getByTestId('citra-film-play'));

      const video = screen.getByLabelText('Xem phim giới thiệu CITRA') as HTMLVideoElement;
      expect(video.textTracks[0].mode).toBe('showing');
      expect(video.textTracks[1].mode).toBe('disabled');

      rerender(<SolvaFilmSection lang="en" />);
      expect(screen.getByLabelText('Watch the CITRA film')).toBe(video);
      expect(video.textTracks[0].mode).toBe('disabled');
      expect(video.textTracks[1].mode).toBe('disabled');

      rerender(<SolvaFilmSection lang="vi" />);
      expect(screen.getByLabelText('Xem phim giới thiệu CITRA')).toBe(video);
      expect(video.textTracks[0].mode).toBe('showing');
      expect(video.textTracks[1].mode).toBe('disabled');
    } finally {
      playStub.mockRestore();
      createSpy.mockRestore();
    }
  });

  it('serves /media/*.vtt with text/vtt and charset=utf-8 before the immutable /media/ block in both Nginx configs', () => {
    const webRoot = path.resolve(__dirname, '../../..');
    for (const confName of ['nginx.conf', 'nginx.prod.conf']) {
      const conf = fs.readFileSync(path.join(webRoot, confName), 'utf8');
      expect(conf, `${confName} gzip_types missing text/vtt`).toMatch(/gzip_types[\s\S]*?\btext\/vtt\b/);

      const vttIdx = conf.search(/location\s+~\*\s+\^\/media\/\.\*\\\.vtt\$/);
      const mediaIdx = conf.search(/location\s+~\s+\^\/\(assets\|fonts\|solva\|media\)\//);
      expect(vttIdx, `${confName} missing .vtt location block`).toBeGreaterThan(-1);
      expect(mediaIdx, `${confName} missing generic /media/ location block`).toBeGreaterThan(-1);
      expect(vttIdx, `${confName} .vtt location must precede generic /media/ block`).toBeLessThan(mediaIdx);

      const vttSection = conf.slice(vttIdx, mediaIdx);
      expect(vttSection).toMatch(/types\s*\{\s*text\/vtt\s+vtt;\s*\}/);
      expect(vttSection).toContain('default_type text/vtt;');
      expect(vttSection).toContain('charset utf-8;');
      expect(vttSection).toContain('charset_types text/vtt;');
      expect(vttSection).toContain('add_header X-Content-Type-Options "nosniff" always;');
      expect(vttSection).toContain('add_header Content-Security-Policy $citra_csp always;');
      expect(vttSection).toContain('try_files $uri =404;');
      if (confName === 'nginx.prod.conf') {
        expect(vttSection).toContain(
          'add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;',
        );
      }
    }
  });
});
