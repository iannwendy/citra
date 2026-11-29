import React, { useId } from 'react';
import {
  AbsoluteFill,
  Img,
  getInputProps,
  random,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { evolvePath } from '@remotion/paths';
import { C, F } from '../theme';
import {
  type CurveRole,
  type Point2D,
  assertSentientSafe,
  clamp,
  clamp01,
  cursorPressScale,
  easeRole,
  lerp,
  parseOdometerTokens,
  progress as progressCurve,
  quadBezier2D,
  quantizeClock,
} from './motionKit';

function isGrainEnabled(): boolean {
  try {
    const props = getInputProps() as { grain?: boolean } | undefined;
    return props?.grain !== false;
  } catch {
    return true;
  }
}

/**
 * Primary archival warm-paper stage (`#FAF8F3`) with directional upper-left desk key light
 * (`#FFFDF9` -> `#F4EFE4`) and subtle 24Hz organic grain (skipped when `grain: false`).
 * Also supports the single matte book-print charcoal contrast plate (`variant="charcoal"`).
 */
export type PaperWorldProps = {
  children?: React.ReactNode;
  variant?: 'paper' | 'charcoal';
  grainOpacity?: number;
  vignetteStrength?: number;
  keyLightShiftX?: number;
  keyLightShiftY?: number;
  style?: React.CSSProperties;
};

export const PaperWorld: React.FC<PaperWorldProps> = ({
  children,
  variant = 'paper',
  grainOpacity,
  vignetteStrength,
  keyLightShiftX = 0,
  keyLightShiftY = 0,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const showGrain = isGrainEnabled();

  const stepFrames = Math.max(1, Math.round(fps / 24));
  const grainBucket = Math.floor(frame / stepFrames);
  const gx = Math.floor(random(`paper-gx-${grainBucket}`) * 256);
  const gy = Math.floor(random(`paper-gy-${grainBucket}`) * 256);

  const isCharcoal = variant === 'charcoal';
  const resolvedGrainOpacity = grainOpacity ?? (isCharcoal ? 0.02 : 0.026);
  const resolvedVignette = vignetteStrength ?? (isCharcoal ? 0.24 : 0.065);

  const backgroundImage = isCharcoal
    ? `radial-gradient(118% 108% at ${22 + keyLightShiftX}% ${18 + keyLightShiftY}%, rgba(255, 253, 249, 0.045) 0%, transparent 56%, rgba(0, 0, 0, ${resolvedVignette}) 100%)`
    : [
        `linear-gradient(138deg, rgba(255, 253, 249, 0.54) 0%, rgba(250, 248, 243, 0) 46%, rgba(229, 223, 209, 0.34) 100%)`,
        `radial-gradient(125% 115% at ${18 + keyLightShiftX}% ${14 + keyLightShiftY}%, ${C.paper} 0%, ${C.ivory} 48%, ${C.paperShade} 86%, ${C.sand} 100%)`,
      ].join(', ');

  return (
    <AbsoluteFill
      style={{
        backgroundColor: isCharcoal ? C.charcoal : C.ivory,
        backgroundImage,
        overflow: 'hidden',
        ...style,
      }}
    >
      {children}
      {!isCharcoal && resolvedVignette > 0 && (
        <AbsoluteFill
          style={{
            background: `radial-gradient(135% 115% at 45% 42%, transparent 62%, rgba(28, 27, 24, ${resolvedVignette}) 100%)`,
            pointerEvents: 'none',
          }}
        />
      )}
      {showGrain && resolvedGrainOpacity > 0 && (
        <AbsoluteFill
          style={{
            backgroundImage: `url(${staticFile('brand/noise.png')})`,
            backgroundSize: '256px 256px',
            backgroundPosition: `${gx}px ${gy}px`,
            opacity: resolvedGrainOpacity,
            mixBlendMode: isCharcoal ? 'screen' : 'multiply',
            pointerEvents: 'none',
          }}
        />
      )}
    </AbsoluteFill>
  );
};

export type BotanicalPainting = 'hero-bg.png' | 'pricing-floral.png';

export type BotanicalMatProps = {
  painting: BotanicalPainting;
  children?: React.ReactNode;
  /** Ivory outer mat margin in px (48-64px museum frame). */
  matPadding?: number;
  radius?: number;
  driftDir?: 1 | -1;
  /** Optional controlled [0, 1] parallax progress; defaults to local composition progress. */
  driftProgress?: number;
  veilOpacity?: number;
  outerBackground?: string;
  style?: React.CSSProperties;
  frameStyle?: React.CSSProperties;
};

/**
 * Restrained museum-framed botanical artwork (`hero-bg.png` or `pricing-floral.png`)
 * with generous archival ivory mat, delicate warm hairline, and gentle 1.2% parallax drift.
 */
export const BotanicalMat: React.FC<BotanicalMatProps> = ({
  painting,
  children,
  matPadding = 56,
  radius = 24,
  driftDir = 1,
  driftProgress,
  veilOpacity = 0.1,
  outerBackground = 'transparent',
  style,
  frameStyle,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const t = clamp01(driftProgress ?? frame / Math.max(1, durationInFrames - 1));

  // Total 1.2% horizontal parallax amplitude centered inside scale(1.04) edge bleed
  const driftX = (t - 0.5) * 1.2 * driftDir;
  const driftY = (t - 0.5) * -0.7 * driftDir;
  const safePadding = clamp(matPadding, 48, 64);

  return (
    <AbsoluteFill
      style={{
        boxSizing: 'border-box',
        padding: safePadding,
        backgroundColor: outerBackground,
        ...style,
      }}
    >
      <div
        style={{
          position: 'relative',
          width: '100%',
          height: '100%',
          overflow: 'hidden',
          borderRadius: radius,
          border: `1px solid ${C.line}`,
          boxShadow: [
            `0 1px 2px ${C.shadowSubtle}`,
            `0 18px 42px -18px ${C.shadowSoft}`,
            `0 36px 76px -28px ${C.shadowDeep}`,
          ].join(', '),
          ...frameStyle,
        }}
      >
        <Img
          src={staticFile(`brand/${painting}`)}
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            objectFit: 'cover',
            transform: `translate3d(${driftX.toFixed(3)}%, ${driftY.toFixed(3)}%, 0) scale(1.04)`,
          }}
        />
        {veilOpacity > 0 && (
          <AbsoluteFill
            style={{
              backgroundColor: `rgba(250, 248, 243, ${veilOpacity})`,
              pointerEvents: 'none',
            }}
          />
        )}
        <AbsoluteFill
          style={{
            boxShadow: 'inset 0 0 0 1px rgba(255, 253, 249, 0.36)',
            borderRadius: radius,
            pointerEvents: 'none',
          }}
        />
        <div
          style={{
            position: 'relative',
            width: '100%',
            height: '100%',
          }}
        >
          {children}
        </div>
      </div>
    </AbsoluteFill>
  );
};

export type CursorSegment = {
  from: Point2D;
  via: Point2D;
  to: Point2D;
  startSec: number;
  durationSec: number;
  role?: CurveRole;
};

export type EditorialCursorProps = {
  segments?: readonly CursorSegment[];
  clickTimes?: readonly number[];
  x?: number;
  y?: number;
  angleDeg?: number;
  scale?: number;
  visibleRangeSec?: readonly [number, number];
  timeSec?: number;
  /** Pointer height in px (~50px = 4.6% of 1080p height). */
  sizePx?: number;
  opacity?: number;
};

/**
 * Root-layer physical macOS pointer (~50px tall, immune to camera scaling).
 * Travels along quadratic Bezier arcs with ±5° velocity lean and 2f click press squash.
 * Zero click ripple rings, zero `will-change`.
 */
export const EditorialCursor: React.FC<EditorialCursorProps> = ({
  segments = [],
  clickTimes = [],
  x: explicitX,
  y: explicitY,
  angleDeg: explicitAngle,
  scale: explicitScale,
  visibleRangeSec,
  timeSec,
  sizePx = 50,
  opacity = 1,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = timeSec ?? frame / fps;

  let visOpacity = opacity;
  if (visibleRangeSec) {
    const [inSec, outSec] = visibleRangeSec;
    if (t < inSec || t > outSec) return null;
    const enterAlpha = easeRole('land', clamp01((t - inSec) / 0.14));
    const exitAlpha = easeRole('leave', clamp01((outSec - t) / 0.12));
    visOpacity *= Math.min(enterAlpha, exitAlpha);
  }
  if (visOpacity <= 0.005) return null;

  let posX = explicitX ?? 0;
  let posY = explicitY ?? 0;
  let leanDeg = explicitAngle ?? 0;

  if (explicitX === undefined || explicitY === undefined) {
    if (segments.length === 0) return null;
    let activeSeg = segments[0];
    for (let i = 0; i < segments.length; i++) {
      if (t >= segments[i].startSec) {
        activeSeg = segments[i];
      }
    }
    if (t < activeSeg.startSec) {
      posX = explicitX ?? activeSeg.from.x;
      posY = explicitY ?? activeSeg.from.y;
      leanDeg = explicitAngle ?? 0;
    } else {
      const u = progressCurve(t, activeSeg.startSec, activeSeg.durationSec, activeSeg.role ?? 'land');
      const pt = quadBezier2D(activeSeg.from, activeSeg.via, activeSeg.to, u);
      posX = explicitX ?? pt.x;
      posY = explicitY ?? pt.y;
      leanDeg = explicitAngle ?? pt.angleDeg;
    }
  }

  const press = cursorPressScale(t, clickTimes);
  const finalScale = explicitScale ?? press.cursorScale;

  // Classic macOS pointer geometry in viewBox 0 0 32 38 with exact hotspot at (4, 2)
  const svgHeight = sizePx;
  const svgWidth = sizePx * (32 / 38);
  const hotspotX = 4 * (sizePx / 38);
  const hotspotY = 2 * (sizePx / 38);
  const pointerD = 'M 4 2 L 4 31 L 10.5 24.5 L 15 34.5 L 19.2 32.6 L 14.8 22.8 L 24.5 22.8 Z';

  return (
    <div
      aria-hidden="true"
      style={{
        position: 'absolute',
        left: posX - hotspotX,
        top: posY - hotspotY,
        width: svgWidth,
        height: svgHeight,
        opacity: visOpacity,
        transformOrigin: `${hotspotX}px ${hotspotY}px`,
        transform: `rotate(${leanDeg.toFixed(2)}deg) scale(${finalScale.toFixed(4)})`,
        pointerEvents: 'none',
        zIndex: 90,
      }}
    >
      <svg
        width={svgWidth}
        height={svgHeight}
        viewBox="0 0 32 38"
        fill="none"
        style={{ display: 'block', overflow: 'visible' }}
      >
        {/* Soft vector contact shadow */}
        <path
          d={pointerD}
          transform="translate(1.2, 2.2)"
          fill="rgba(28, 27, 24, 0.20)"
          stroke="rgba(28, 27, 24, 0.08)"
          strokeWidth={1.6}
          strokeLinejoin="round"
        />
        {/* Crisp warm-paper outline + charcoal body */}
        <path
          d={pointerD}
          fill={C.ink}
          stroke={C.paper}
          strokeWidth={2.3}
          strokeLinejoin="round"
        />
      </svg>
    </div>
  );
};

export type FountainPenRedlineProps = {
  width?: number;
  height?: number;
  variant?: 'both' | 'oval' | 'strike';
  /** Normalized progress [0, 1]; when omitted, computed from `startSec` and `durationSec`. */
  progress?: number;
  startSec?: number;
  durationSec?: number;
  color?: string;
  strokeWidth?: number;
  style?: React.CSSProperties;
};

/**
 * Hand-drawn vermilion fountain-pen oval loop + organic strikethrough evolved via
 * `@remotion/paths` (`evolvePath`) on a strict 12fps quantized clock (`quantizeClock`).
 */
export const FountainPenRedline: React.FC<FountainPenRedlineProps> = ({
  width = 420,
  height = 96,
  variant = 'both',
  progress: controlledProgress,
  startSec = 0,
  durationSec = 0.9,
  color = C.vermilion,
  strokeWidth = 3.6,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rawProgress =
    controlledProgress !== undefined
      ? clamp01(controlledProgress)
      : durationSec <= 0
        ? frame / fps >= startSec
          ? 1
          : 0
        : clamp01((frame / fps - startSec) / durationSec);

  const steps =
    controlledProgress !== undefined
      ? 12
      : Math.max(1, Math.round(Math.max(0, durationSec) * 12));
  const q = quantizeClock(rawProgress, steps);

  const px = (nx: number) => (nx * width).toFixed(2);
  const py = (ny: number) => (ny * height).toFixed(2);

  // Hand-drawn oval loop with subtle asymmetry and natural pen-lift tail
  const ovalPath = [
    `M ${px(0.42)} ${py(0.1)}`,
    `C ${px(0.14)} ${py(0.12)}, ${px(0.02)} ${py(0.32)}, ${px(0.03)} ${py(0.56)}`,
    `C ${px(0.04)} ${py(0.84)}, ${px(0.28)} ${py(0.95)}, ${px(0.55)} ${py(0.93)}`,
    `C ${px(0.84)} ${py(0.91)}, ${px(0.98)} ${py(0.68)}, ${px(0.97)} ${py(0.45)}`,
    `C ${px(0.96)} ${py(0.16)}, ${px(0.66)} ${py(0.06)}, ${px(0.26)} ${py(0.16)}`,
  ].join(' ');

  // Mid-belly nib pressure pass covering lower-left -> lower-right curve
  const ovalBellyPath = [
    `M ${px(0.03)} ${py(0.56)}`,
    `C ${px(0.04)} ${py(0.84)}, ${px(0.28)} ${py(0.95)}, ${px(0.55)} ${py(0.93)}`,
    `C ${px(0.84)} ${py(0.91)}, ${px(0.98)} ${py(0.68)}, ${px(0.97)} ${py(0.45)}`,
  ].join(' ');

  // Slight bowed diagonal fountain-pen strikethrough
  const strikePath = `M ${px(0.02)} ${py(0.6)} C ${px(0.32)} ${py(0.49)}, ${px(0.66)} ${py(0.47)}, ${px(0.98)} ${py(0.39)}`;
  const strikeBellyPath = `M ${px(0.22)} ${py(0.54)} C ${px(0.44)} ${py(0.49)}, ${px(0.66)} ${py(0.47)}, ${px(0.82)} ${py(0.43)}`;

  let ovalT = 0;
  let strikeT = 0;
  if (variant === 'oval') {
    ovalT = easeRole('heavy', q);
  } else if (variant === 'strike') {
    strikeT = easeRole('heavy', q);
  } else {
    ovalT = easeRole('heavy', clamp01(q / 0.52));
    strikeT = easeRole('heavy', clamp01((q - 0.56) / 0.44));
  }

  const ovalBellyT = clamp01((ovalT - 0.23) / 0.52);
  const strikeBellyT = clamp01((strikeT - 0.2) / 0.6);

  const ovalMain = ovalT > 0.001 ? evolvePath(ovalT, ovalPath) : null;
  const ovalBelly = ovalBellyT > 0.001 ? evolvePath(ovalBellyT, ovalBellyPath) : null;
  const strikeMain = strikeT > 0.001 ? evolvePath(strikeT, strikePath) : null;
  const strikeBelly = strikeBellyT > 0.001 ? evolvePath(strikeBellyT, strikeBellyPath) : null;

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      fill="none"
      aria-hidden="true"
      style={{
        display: 'block',
        overflow: 'visible',
        pointerEvents: 'none',
        ...style,
      }}
    >
      {ovalBelly && (
        <path
          d={ovalBellyPath}
          stroke={color}
          strokeWidth={strokeWidth * 1.32}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray={ovalBelly.strokeDasharray}
          strokeDashoffset={ovalBelly.strokeDashoffset}
          opacity={0.26}
          transform="translate(0.5, 0.7)"
        />
      )}
      {ovalMain && (
        <path
          d={ovalPath}
          stroke={color}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray={ovalMain.strokeDasharray}
          strokeDashoffset={ovalMain.strokeDashoffset}
          opacity={0.94}
        />
      )}
      {strikeBelly && (
        <path
          d={strikeBellyPath}
          stroke={color}
          strokeWidth={strokeWidth * 1.3}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray={strikeBelly.strokeDasharray}
          strokeDashoffset={strikeBelly.strokeDashoffset}
          opacity={0.26}
          transform="translate(0.4, 0.6)"
        />
      )}
      {strikeMain && (
        <path
          d={strikePath}
          stroke={color}
          strokeWidth={strokeWidth * 0.96}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray={strikeMain.strokeDasharray}
          strokeDashoffset={strikeMain.strokeDashoffset}
          opacity={0.95}
        />
      )}
    </svg>
  );
};

export type EditorialHeadlineMode = 'cut' | 'trackIn' | 'words';

export type EditorialHeadlineProps = {
  text: string;
  mode?: EditorialHeadlineMode;
  startSec?: number;
  durationSec?: number;
  fontSize?: number;
  weight?: 300 | 400;
  color?: string;
  accentColor?: string;
  align?: 'left' | 'center' | 'right';
  lineHeight?: number;
  maxWidth?: number;
  style?: React.CSSProperties;
};

const CLAUSE_PAUSE_RE = /[.,;—!?]$/;

/**
 * Sentient display typography enforcing `assertSentientSafe(text)` (Latin-only safety).
 * Supports crisp `'cut'`, `'trackIn'` (letter-spacing contraction), and `'words'` (whole-word
 * speech cadence via baseline mask clip). Zero generic fade-up-24px, zero blur-in, zero caret typing.
 */
export const EditorialHeadline: React.FC<EditorialHeadlineProps> = ({
  text,
  mode = 'trackIn',
  startSec = 0,
  durationSec = 0.36,
  fontSize = 72,
  weight = 300,
  color = C.ink,
  accentColor = C.forest,
  align = 'left',
  lineHeight = 1.06,
  maxWidth,
  style,
}) => {
  assertSentientSafe(text);

  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;

  const baseStyle: React.CSSProperties = {
    fontFamily: F.display,
    fontSize,
    fontWeight: weight,
    lineHeight,
    letterSpacing: '-0.03em',
    color,
    textAlign: align,
    maxWidth,
    margin: 0,
    ...style,
  };

  if (mode === 'cut') {
    const visible = t >= startSec;
    return (
      <div style={{ ...baseStyle, opacity: visible ? 1 : 0 }}>
        {renderSegmentedLines(text, accentColor)}
      </div>
    );
  }

  if (mode === 'trackIn') {
    const raw = durationSec <= 0 ? (t >= startSec ? 1 : 0) : clamp01((t - startSec) / durationSec);
    const eased = easeRole('land', raw);
    const trackingEm = lerp(0.01, -0.03, eased);
    const opacity = raw <= 0 ? 0 : clamp01(raw / 0.28);

    return (
      <div
        style={{
          ...baseStyle,
          letterSpacing: `${trackingEm.toFixed(4)}em`,
          opacity,
        }}
      >
        {renderSegmentedLines(text, accentColor)}
      </div>
    );
  }

  // mode === 'words': whole-word masked baseline cadence with natural punctuation breath
  const lines = text.split('\n');
  let cursorDelay = 0;

  return (
    <div style={baseStyle}>
      {lines.map((line, lineIdx) => {
        const wordTokens = tokenizeWordsWithAccents(line);
        return (
          <div key={lineIdx}>
            {wordTokens.map((tok, wordIdx) => {
              const wordStart = startSec + cursorDelay;
              const isClauseEnd = CLAUSE_PAUSE_RE.test(tok.plain);
              cursorDelay += isClauseEnd ? 0.22 : 0.085;

              const wordRaw = clamp01((t - wordStart) / 0.16);
              const wordEase = easeRole('land', wordRaw);
              const wordOpacity = wordRaw <= 0 ? 0 : clamp01(wordRaw / 0.35);
              const yPct = (1 - wordEase) * 105;

              return (
                <React.Fragment key={wordIdx}>
                  <span
                    style={{
                      display: 'inline-block',
                      overflow: 'hidden',
                      verticalAlign: 'bottom',
                      paddingBottom: '0.08em',
                      marginBottom: '-0.08em',
                    }}
                  >
                    <span
                      style={{
                        display: 'inline-block',
                        transform: `translate3d(0, ${yPct.toFixed(2)}%, 0)`,
                        opacity: wordOpacity,
                      }}
                    >
                      {tok.segments.map((seg, segIdx) => (
                        <span key={segIdx} style={seg.accent ? { color: accentColor } : undefined}>
                          {seg.text}
                        </span>
                      ))}
                    </span>
                  </span>
                  {wordIdx < wordTokens.length - 1 ? ' ' : ''}
                </React.Fragment>
              );
            })}
          </div>
        );
      })}
    </div>
  );
};

function tokenizeWordsWithAccents(
  line: string,
): Array<{ plain: string; segments: Array<{ text: string; accent: boolean }> }> {
  const words = line.trim().length === 0 ? [] : line.trim().split(/\s+/);
  let inAccent = false;
  return words.map((raw) => {
    const parts = raw.split('*');
    const segments: Array<{ text: string; accent: boolean }> = [];
    parts.forEach((part, idx) => {
      if (part.length > 0) {
        segments.push({ text: part, accent: inAccent });
      }
      if (idx < parts.length - 1) {
        inAccent = !inAccent;
      }
    });
    return {
      plain: segments.map((s) => s.text).join(''),
      segments,
    };
  });
}

function renderSegmentedLines(text: string, accentColor: string): React.ReactNode {
  const lines = text.split('\n');
  return lines.map((line, lineIdx) => {
    const parts = line.split(/(\*[^*]+\*)/g);
    return (
      <React.Fragment key={lineIdx}>
        {parts.map((part, partIdx) => {
          if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
            return (
              <span key={partIdx} style={{ color: accentColor }}>
                {part.slice(1, -1)}
              </span>
            );
          }
          return <React.Fragment key={partIdx}>{part}</React.Fragment>;
        })}
        {lineIdx < lines.length - 1 && <br />}
      </React.Fragment>
    );
  });
}

const DIGIT_REEL = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '0', '1', '2', '3', '4', '5', '6', '7', '8', '9'] as const;

export type OdometerValueProps = {
  value: string;
  progress?: number;
  startSec?: number;
  durationSec?: number;
  fontSize?: number;
  fontFamily?: string;
  fontWeight?: number;
  color?: string;
  letterSpacing?: string;
  style?: React.CSSProperties;
};

/**
 * Fixed-width vertical-clip stepped numeric readout powered by `parseOdometerTokens`.
 * Every digit rolls vertically inside a `1ch` overflow-hidden slot while `.` `,` `%` stay pinned
 * with zero horizontal jitter.
 */
export const OdometerValue: React.FC<OdometerValueProps> = ({
  value,
  progress: controlledProgress,
  startSec = 0,
  durationSec = 0.72,
  fontSize = 48,
  fontFamily = F.mono,
  fontWeight = 600,
  color = C.ink,
  letterSpacing = '-0.02em',
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const rawProgress =
    controlledProgress !== undefined
      ? clamp01(controlledProgress)
      : durationSec <= 0
        ? frame / fps >= startSec
          ? 1
          : 0
        : clamp01((frame / fps - startSec) / durationSec);

  const tokens = parseOdometerTokens(value);
  const digitCount = tokens.reduce((acc, tok) => acc + (tok.kind === 'digit' ? 1 : 0), 0);
  const perDigitDelay = digitCount > 1 ? Math.min(0.05, 0.3 / (digitCount - 1)) : 0;
  const maxDelay = Math.max(0, (digitCount - 1) * perDigitDelay);
  const activeSpan = Math.max(0.2, 1 - maxDelay);

  let digitOrder = 0;

  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'baseline',
        fontFamily,
        fontSize,
        fontWeight,
        color,
        letterSpacing,
        fontVariantNumeric: 'tabular-nums',
        fontFeatureSettings: '"tnum" 1',
        lineHeight: 1.12,
        ...style,
      }}
    >
      {tokens.map((tok, idx) => {
        if (tok.kind === 'static') {
          return (
            <span
              key={idx}
              style={{
                display: 'inline-block',
                whiteSpace: 'pre',
                lineHeight: '1.12em',
              }}
            >
              {tok.char}
            </span>
          );
        }

        const delay = digitOrder * perDigitDelay;
        digitOrder += 1;
        const localU = clamp01((rawProgress - delay) / activeSpan);
        const eased = easeRole('land', localU);
        const targetRow = tok.value === 0 ? 10 : tok.value;
        const offsetEm = eased * targetRow * 1.12;

        return (
          <span
            key={idx}
            style={{
              display: 'inline-block',
              width: '1ch',
              height: '1.12em',
              lineHeight: '1.12em',
              overflow: 'hidden',
              textAlign: 'center',
              verticalAlign: 'bottom',
              position: 'relative',
            }}
          >
            <span
              style={{
                display: 'flex',
                flexDirection: 'column',
                transform: `translate3d(0, -${offsetEm.toFixed(4)}em, 0)`,
              }}
            >
              {DIGIT_REEL.map((d, rowIdx) => (
                <span
                  key={rowIdx}
                  style={{
                    display: 'block',
                    height: '1.12em',
                    lineHeight: '1.12em',
                  }}
                >
                  {d}
                </span>
              ))}
            </span>
          </span>
        );
      })}
    </span>
  );
};

export type SolvaCardProps = {
  children?: React.ReactNode;
  radius?: number;
  padding?: number | string;
  elevation?: 'sm' | 'md' | 'lg';
  strongBorder?: boolean;
  style?: React.CSSProperties;
};

const ELEVATION_SHADOWS: Record<'sm' | 'md' | 'lg', string> = {
  sm: [
    `0 1px 2px ${C.shadowSubtle}`,
    `0 6px 16px -6px ${C.shadowSoft}`,
    `0 16px 34px -16px ${C.shadowDeep}`,
  ].join(', '),
  md: [
    `0 1px 2px ${C.shadowSubtle}`,
    `0 12px 28px -10px ${C.shadowSoft}`,
    `0 32px 64px -24px ${C.shadowDeep}`,
  ].join(', '),
  lg: [
    `0 2px 4px ${C.shadowSubtle}`,
    `0 20px 44px -14px ${C.shadowSoft}`,
    `0 48px 92px -28px ${C.shadowDeep}`,
  ].join(', '),
};

/**
 * Elevated `#FFFDF9` Solva paper card with crisp `1px` warm hairline border
 * and 3-layer warm charcoal contact shadow. Zero purple chrome, zero `will-change`.
 */
export const SolvaCard: React.FC<SolvaCardProps> = ({
  children,
  radius = 16,
  padding,
  elevation = 'md',
  strongBorder = false,
  style,
}) => (
  <div
    style={{
      backgroundColor: C.paper,
      border: `1px solid ${strongBorder ? C.lineStrong : C.line}`,
      borderRadius: radius,
      boxShadow: ELEVATION_SHADOWS[elevation],
      padding,
      boxSizing: 'border-box',
      ...style,
    }}
  >
    {children}
  </div>
);

export type CardinalMotionBlurProps = {
  /** Horizontal blur stdDeviation in px (>0 strictly during rapid horizontal whips). */
  bx?: number;
  /** Vertical blur stdDeviation in px (>0 strictly during rapid vertical whips). */
  by?: number;
  filterId?: string;
  children: React.ReactNode;
  style?: React.CSSProperties;
};

/**
 * Axis-aligned SVG `<feGaussianBlur stdDeviation="bx by">` wrapper strictly for rapid
 * cardinal whip transitions. Renders a plain transparent wrapper with zero filter overhead
 * when `bx === 0 && by === 0`.
 */
export const CardinalMotionBlur: React.FC<CardinalMotionBlurProps> = ({
  bx = 0,
  by = 0,
  filterId,
  children,
  style,
}) => {
  const reactId = useId();
  const safeBx = Number.isFinite(bx) ? Math.max(0, bx) : 0;
  const safeBy = Number.isFinite(by) ? Math.max(0, by) : 0;

  if (safeBx <= 0.05 && safeBy <= 0.05) {
    return <div style={{ width: '100%', height: '100%', ...style }}>{children}</div>;
  }

  const resolvedId = filterId ?? `cardinal-blur-${reactId.replace(/:/g, '_')}`;

  return (
    <>
      <svg
        width={0}
        height={0}
        aria-hidden="true"
        style={{
          position: 'absolute',
          width: 0,
          height: 0,
          overflow: 'hidden',
          pointerEvents: 'none',
        }}
      >
        <defs>
          <filter id={resolvedId} x="-12%" y="-12%" width="124%" height="124%">
            <feGaussianBlur
              in="SourceGraphic"
              stdDeviation={`${safeBx.toFixed(2)} ${safeBy.toFixed(2)}`}
            />
          </filter>
        </defs>
      </svg>
      <div
        style={{
          width: '100%',
          height: '100%',
          ...style,
          filter: `url(#${resolvedId})`,
        }}
      >
        {children}
      </div>
    </>
  );
};
