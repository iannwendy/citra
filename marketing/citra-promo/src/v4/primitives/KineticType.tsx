import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { EASE, clamp01, lerp } from '../camera';
import { V4_COLORS, V4_FONTS, assertSentientSafe, ensureV4Fonts } from '../fonts';

export type KineticTypeProps = {
  lines: string[];
  tSec?: number;
  start?: number;
  emphasis?: { word: string; color: string };
  mode?: 'words' | 'scaleIn' | 'lines';
  placement?: 'center' | 'lowerThird' | 'topLeft' | 'inline';
  fontSize?: number;
  fontWeight?: 300 | 400;
  color?: string;
  align?: 'center' | 'left' | 'right';
  wordStepSec?: number;
  lineStepSec?: number;
  revealDurSec?: number;
  lineHeight?: number;
  letterSpacing?: string;
  textShadow?: string;
  style?: React.CSSProperties;
};

const EIGHTH_BEAT_SEC = 60 / 115 / 2; // ~0.26087s @ 115 BPM
const HALF_BAR_SEC = (60 / 115) * 2; // ~1.04348s @ 115 BPM

function splitWordEmphasis(
  token: string,
  emphasis?: { word: string; color: string },
): { before: string; match: string; after: string } | null {
  if (!emphasis || !emphasis.word) return null;
  const target = emphasis.word.toLowerCase();
  const stripped = token.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');
  if (stripped.toLowerCase() === target) {
    const idx = token.toLowerCase().indexOf(target);
    if (idx >= 0) {
      return {
        before: token.slice(0, idx),
        match: token.slice(idx, idx + target.length),
        after: token.slice(idx + target.length),
      };
    }
  }
  if (token.toLowerCase() === target) {
    return { before: '', match: token, after: '' };
  }
  return null;
}

/**
 * Keynote Sentient display typography (>= 96px default) with beat-paced word emergence,
 * optional word color emphasis (e.g. vermilion "never"), and clean stage placement presets.
 */
export const KineticType: React.FC<KineticTypeProps> = ({
  lines,
  tSec,
  start = 0,
  emphasis,
  mode = 'words',
  placement = 'center',
  fontSize = 108,
  fontWeight = 400,
  color = V4_COLORS.ivory,
  align = 'center',
  wordStepSec = EIGHTH_BEAT_SEC,
  lineStepSec = HALF_BAR_SEC,
  revealDurSec = 0.28,
  lineHeight = 1.08,
  letterSpacing = '-0.028em',
  textShadow,
  style,
}) => {
  ensureV4Fonts();

  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const timeSec = tSec ?? frame / fps;

  for (const line of lines) {
    assertSentientSafe(line);
  }

  const textStyle: React.CSSProperties = {
    fontFamily: V4_FONTS.display,
    fontSize,
    fontWeight,
    lineHeight,
    letterSpacing,
    color,
    textAlign: align,
    textShadow,
    margin: 0,
  };

  let content: React.ReactNode;

  if (mode === 'scaleIn') {
    const raw = clamp01((timeSec - start) / Math.max(0.05, revealDurSec));
    const eased = EASE.land(raw);
    const scale = lerp(0.96, 1.0, eased);
    const opacity = raw <= 0 ? 0 : clamp01(raw / 0.42);

    content = (
      <div
        style={{
          ...textStyle,
          transform: `scale(${scale.toFixed(5)})`,
          transformOrigin:
            align === 'left' ? 'left center' : align === 'right' ? 'right center' : 'center center',
          opacity,
        }}
      >
        {lines.map((line, lineIdx) => {
          const tokens = line.trim().split(/\s+/).filter(Boolean);
          return (
            <div key={lineIdx}>
              {tokens.map((tok, wordIdx) => {
                const em = splitWordEmphasis(tok, emphasis);
                return (
                  <React.Fragment key={wordIdx}>
                    {em ? (
                      <>
                        {em.before}
                        <span style={{ color: emphasis!.color }}>{em.match}</span>
                        {em.after}
                      </>
                    ) : (
                      tok
                    )}
                    {wordIdx < tokens.length - 1 ? ' ' : ''}
                  </React.Fragment>
                );
              })}
            </div>
          );
        })}
      </div>
    );
  } else if (mode === 'lines') {
    content = (
      <div style={textStyle}>
        {lines.map((line, lineIdx) => {
          const lineStart = start + lineIdx * lineStepSec;
          const raw = clamp01((timeSec - lineStart) / Math.max(0.05, revealDurSec));
          const eased = EASE.land(raw);
          const yPct = (1 - eased) * 14;
          const opacity = raw <= 0 ? 0 : clamp01(raw / 0.4);
          const tokens = line.trim().split(/\s+/).filter(Boolean);

          return (
            <div
              key={lineIdx}
              style={{
                overflow: 'hidden',
                paddingBottom: '0.08em',
                marginBottom: lineIdx < lines.length - 1 ? '0.06em' : '-0.08em',
              }}
            >
              <div
                style={{
                  transform: `translate3d(0, ${yPct.toFixed(2)}%, 0)`,
                  opacity,
                }}
              >
                {tokens.map((tok, wordIdx) => {
                  const em = splitWordEmphasis(tok, emphasis);
                  return (
                    <React.Fragment key={wordIdx}>
                      {em ? (
                        <>
                          {em.before}
                          <span style={{ color: emphasis!.color }}>{em.match}</span>
                          {em.after}
                        </>
                      ) : (
                        tok
                      )}
                      {wordIdx < tokens.length - 1 ? ' ' : ''}
                    </React.Fragment>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    );
  } else {
    // Default 'words': word-by-word masked emergence paced on beats
    let nextLineOffset = 0;
    content = (
      <div style={textStyle}>
        {lines.map((line, lineIdx) => {
          const tokens = line.trim().split(/\s+/).filter(Boolean);
          const lineBase = start + nextLineOffset;
          nextLineOffset += Math.max(lineStepSec, tokens.length * wordStepSec + 0.28);

          return (
            <div
              key={lineIdx}
              style={{
                marginBottom: lineIdx < lines.length - 1 ? '0.12em' : 0,
              }}
            >
              {tokens.map((tok, wordIdx) => {
                const wordStart = lineBase + wordIdx * wordStepSec;
                const raw = clamp01((timeSec - wordStart) / Math.max(0.05, revealDurSec));
                const eased = EASE.land(raw);
                const opacity = raw <= 0 ? 0 : clamp01(raw / 0.42);
                const yPct = (1 - eased) * 14;
                const wordScale = lerp(0.985, 1.0, eased);
                const em = splitWordEmphasis(tok, emphasis);

                return (
                  <React.Fragment key={wordIdx}>
                    <span
                      style={{
                        display: 'inline-block',
                        overflow: 'hidden',
                        verticalAlign: 'bottom',
                        paddingBottom: '0.1em',
                        marginBottom: '-0.1em',
                      }}
                    >
                      <span
                        style={{
                          display: 'inline-block',
                          transform: `translate3d(0, ${yPct.toFixed(2)}%, 0) scale(${wordScale.toFixed(5)})`,
                          opacity,
                        }}
                      >
                        {em ? (
                          <>
                            {em.before}
                            <span style={{ color: emphasis!.color }}>{em.match}</span>
                            {em.after}
                          </>
                        ) : (
                          tok
                        )}
                      </span>
                    </span>
                    {wordIdx < tokens.length - 1 ? ' ' : ''}
                  </React.Fragment>
                );
              })}
            </div>
          );
        })}
      </div>
    );
  }

  if (placement === 'inline') {
    return <div style={style}>{content}</div>;
  }

  const justifyContent =
    placement === 'lowerThird'
      ? 'flex-end'
      : placement === 'topLeft'
        ? 'flex-start'
        : 'center';

  const alignItems =
    placement === 'topLeft' || align === 'left'
      ? 'flex-start'
      : align === 'right'
        ? 'flex-end'
        : 'center';

  const padding =
    placement === 'lowerThird'
      ? '0 120px 88px 120px'
      : placement === 'topLeft'
        ? '68px 88px 0 88px'
        : '0 120px';

  return (
    <AbsoluteFill
      style={{
        display: 'flex',
        flexDirection: 'column',
        justifyContent,
        alignItems,
        padding,
        pointerEvents: 'none',
        ...style,
      }}
    >
      {content}
    </AbsoluteFill>
  );
};
