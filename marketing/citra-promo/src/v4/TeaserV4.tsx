import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import captures from './captures.json';
import { V4_COLORS } from './fonts';
import { Stage } from './primitives/Stage';

const PAGE = captures.pdfRefPage;
const DOI = PAGE.focus.ref23Doi;
const REF23 = PAGE.focus.ref23;

/**
 * `CitraTeaser` — 4.0 s seamless loop (120 f @ 30 fps) built from the Act I dark-room
 * reference sheet macro: a warm spotlight sweeps softly across the [23] entry and illuminates
 * the fabricated red `10.9999` DOI while the center Play-pill band stays calm and dim.
 * All terms are strictly periodic in w = 2π·frame/durationInFrames with slow drift
 * so frame 0 ≈ frame 119 (TEASER_LOOP: MAD < 2.0, center spatial std < 12).
 */
export const TeaserV4: React.FC = () => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const w = (2 * Math.PI * frame) / durationInFrames;

  const refCx = REF23.x + REF23.w / 2;
  const doiCx = DOI.x + DOI.w / 2;
  const sx = 0.45 * refCx + 0.55 * doiCx - 110 + 34 * Math.sin(w);
  const sy = DOI.y - 54 + 8 * Math.cos(w);
  const mag = 1.12 + 0.02 * Math.cos(w);
  const rotX = 5 + 1.0 * Math.sin(w);
  const rotY = -4 + 1.8 * Math.cos(w);

  // Sweeping optical spotlight across the [23] reference onto the glowing red 10.9999 DOI
  const spotX = 56 + 20 * Math.sin(w);
  const spotY = 21 + 2.5 * Math.cos(2 * w);
  const doiGlow = 0.5 + 0.5 * (0.5 - 0.5 * Math.cos(w));

  const focalMask = `radial-gradient(ellipse 38% 21% at ${spotX.toFixed(2)}% ${spotY.toFixed(2)}%, #000 38%, rgba(0,0,0,0.45) 70%, rgba(0,0,0,0) 100%)`;

  const transform = [
    `translate3d(960px, 225px, 0)`,
    `rotateX(${rotX.toFixed(3)}deg)`,
    `rotateY(${rotY.toFixed(3)}deg)`,
    `scale(${mag.toFixed(5)})`,
    `translate3d(${(-sx).toFixed(2)}px, ${(-sy).toFixed(2)}px, 0)`,
  ].join(' ');

  const renderSheet = (blurPx: number) => (
    <AbsoluteFill style={{ perspective: 1500, perspectiveOrigin: '50% 45%' }}>
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: PAGE.width,
          height: PAGE.height,
          transformOrigin: '0 0',
          transform,
          filter:
            blurPx > 0
              ? `blur(${blurPx}px) brightness(0.46) sepia(0.08)`
              : 'brightness(0.84) sepia(0.06) contrast(1.06)',
        }}
      >
        <Img src={staticFile(PAGE.path)} style={{ width: PAGE.width, height: PAGE.height, display: 'block' }} />
        <div
          style={{
            position: 'absolute',
            left: DOI.x - 110,
            top: DOI.y - 70,
            width: DOI.w + 220,
            height: DOI.h + 140,
            background: 'radial-gradient(closest-side, rgba(200,55,45,0.28), rgba(200,55,45,0))',
            mixBlendMode: 'multiply',
            opacity: doiGlow,
          }}
        />
        <div
          style={{
            position: 'absolute',
            left: DOI.x - 8,
            top: DOI.y - 5,
            width: DOI.w + 16,
            height: DOI.h + 10,
            backgroundColor: V4_COLORS.vermilion,
            mixBlendMode: 'lighten',
            opacity: doiGlow,
          }}
        />
      </div>
    </AbsoluteFill>
  );

  return (
    <Stage variant="night" grain={0}>
      {renderSheet(8)}
      <AbsoluteFill style={{ WebkitMaskImage: focalMask, maskImage: focalMask }}>
        {renderSheet(0)}
      </AbsoluteFill>
      {/* Dim, calm Night-stage corridor behind the center Play pill (y = 35..65%) + smooth bottom falloff */}
      <AbsoluteFill
        style={{
          background:
            'linear-gradient(to bottom, rgba(13,13,11,0.08) 0%, rgba(13,13,11,0.08) 26%, rgba(13,13,11,0.94) 37%, rgba(13,13,11,0.95) 63%, rgba(13,13,11,0.84) 78%, rgba(13,13,11,0.94) 100%)',
        }}
      />
      <AbsoluteFill
        style={{
          background:
            'radial-gradient(ellipse 76% 68% at 50% 34%, rgba(13,13,11,0) 48%, rgba(13,13,11,0.78) 100%)',
        }}
      />
    </Stage>
  );
};
