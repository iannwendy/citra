import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { EASE, clamp01, lerp } from '../camera';
import { V4_COLORS, V4_FONTS, ensureV4Fonts } from '../fonts';

export type CounterProps = {
  value: number | string;
  label: string;
  tSec?: number;
  start?: number;
  lockAt: number;
  from?: number;
  fontSize?: number;
  labelSize?: number;
  color?: string;
  labelColor?: string;
  align?: 'center' | 'left';
  placement?: 'center' | 'inline';
  style?: React.CSSProperties;
};

type ParsedValue = {
  targetStr: string;
  prefix: string;
  numericTarget: number;
  decimals: number;
  useCommas: boolean;
  suffix: string;
};

function parseCounterValue(value: number | string): ParsedValue {
  const targetStr = typeof value === 'number' ? value.toLocaleString('en-US') : value;
  const match = /^([^0-9-]*)([-+]?[\d,]+(?:\.\d+)?)(.*)$/.exec(targetStr.trim());
  if (!match) {
    return {
      targetStr,
      prefix: '',
      numericTarget: 0,
      decimals: 0,
      useCommas: false,
      suffix: '',
    };
  }
  const [, prefix, numRaw, suffix] = match;
  const useCommas = numRaw.includes(',');
  const cleanNum = numRaw.replace(/,/g, '');
  const dotIdx = cleanNum.indexOf('.');
  const decimals = dotIdx >= 0 ? cleanNum.length - dotIdx - 1 : 0;
  const numericTarget = Number.parseFloat(cleanNum);

  return {
    targetStr,
    prefix,
    numericTarget: Number.isFinite(numericTarget) ? numericTarget : 0,
    decimals,
    useCommas,
    suffix,
  };
}

function formatAnimatedNumber(
  parsed: ParsedValue,
  current: number,
  locked: boolean,
): string {
  if (locked) return parsed.targetStr;
  const fixed = current.toFixed(parsed.decimals);
  const [intPart, fracPart] = fixed.split('.');
  const formattedInt = parsed.useCommas
    ? Number.parseInt(intPart, 10).toLocaleString('en-US')
    : intPart;
  return `${parsed.prefix}${formattedInt}${parsed.decimals > 0 ? `.${fracPart}` : ''}${parsed.suffix}`;
}

/**
 * Giant Keynote proof numeral (>= 220px default) with tabular fixed-width digit slots
 * that count smoothly from `start` and lock crisply on `lockAt`.
 */
export const Counter: React.FC<CounterProps> = ({
  value,
  label,
  tSec,
  start = 0,
  lockAt,
  from,
  fontSize = 240,
  labelSize = 40,
  color = V4_COLORS.ivory,
  labelColor = 'rgba(244, 241, 234, 0.74)',
  align = 'center',
  placement = 'center',
  style,
}) => {
  ensureV4Fonts();

  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const timeSec = tSec ?? frame / fps;

  const parsed = parseCounterValue(value);
  const span = Math.max(1e-4, lockAt - start);
  const rawU = clamp01((timeSec - start) / span);
  const eased = EASE.land(rawU);
  const locked = timeSec >= lockAt;

  const startNum = from ?? 0;
  const currentNum = lerp(startNum, parsed.numericTarget, eased);
  const displayStr = formatAnimatedNumber(parsed, currentNum, locked);

  // Subtle settle on entry (and when target === 0 with no countdown)
  const enterOpacity = rawU <= 0 ? 0 : clamp01(rawU / 0.18);
  const numScale =
    parsed.numericTarget === 0 && from === undefined
      ? lerp(0.88, 1.0, eased)
      : lerp(0.975, 1.0, clamp01(rawU / 0.35));

  const labelRaw = clamp01((timeSec - (start + span * 0.22)) / Math.max(0.24, span * 0.55));
  const labelEase = EASE.land(labelRaw);
  const labelOpacity = labelRaw <= 0 ? 0 : clamp01(labelRaw / 0.45);
  const labelY = lerp(14, 0, labelEase);

  const tokens = Array.from(displayStr);

  const body = (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: align === 'left' ? 'flex-start' : 'center',
        gap: Math.round(fontSize * 0.1),
        ...(placement === 'inline' ? style : undefined),
      }}
    >
      <div
        style={{
          display: 'inline-flex',
          alignItems: 'baseline',
          fontFamily: V4_FONTS.display,
          fontSize,
          fontWeight: 400,
          lineHeight: 0.96,
          letterSpacing: '-0.03em',
          color,
          fontVariantNumeric: 'tabular-nums',
          fontFeatureSettings: '"tnum" 1, "lnum" 1',
          transform: `scale(${numScale.toFixed(5)})`,
          transformOrigin: align === 'left' ? 'left center' : 'center center',
          opacity: enterOpacity,
        }}
      >
        {tokens.map((ch, idx) => {
          const isDigit = ch >= '0' && ch <= '9';
          if (!isDigit) {
            return (
              <span key={idx} style={{ display: 'inline-block' }}>
                {ch}
              </span>
            );
          }
          return (
            <span
              key={idx}
              style={{
                display: 'inline-block',
                width: '0.62em',
                textAlign: 'center',
              }}
            >
              {ch}
            </span>
          );
        })}
      </div>

      <div
        style={{
          fontFamily: V4_FONTS.sans,
          fontSize: labelSize,
          fontWeight: 500,
          lineHeight: 1.25,
          letterSpacing: '-0.005em',
          color: labelColor,
          textAlign: align,
          transform: `translate3d(0, ${labelY.toFixed(2)}px, 0)`,
          opacity: labelOpacity,
        }}
      >
        {label}
      </div>
    </div>
  );

  if (placement === 'inline') {
    return body;
  }

  return (
    <AbsoluteFill
      style={{
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        alignItems: align === 'left' ? 'flex-start' : 'center',
        padding: '0 120px',
        pointerEvents: 'none',
        ...style,
      }}
    >
      {body}
    </AbsoluteFill>
  );
};
