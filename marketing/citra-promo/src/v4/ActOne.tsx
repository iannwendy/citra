import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import captures from './captures.json';
import { COPY } from './copy';
import { EASE, lerp } from './camera';
import { BEAT_SEC, EIGHTH_SEC, beat } from './cues';
import { V4_COLORS } from './fonts';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import { Drift, prog, shotAt, shotById } from './shotKit';

/**
 * Act I — "Looks real." (0 – 16.72 s) · Night · music intro.
 * Shots 1 and 3 are the real demo-thesis reference page (PyMuPDF, 300 dpi) emerging from darkness
 * with shallow depth of field; shots 2, 4, 5 are keynote type on the Night stage.
 */

const PAGE = captures.pdfRefPage;
const REF23 = PAGE.focus.ref23;
const DOI = PAGE.focus.ref23Doi;

type PaperCam = { sx: number; sy: number; mag: number; rotX: number; rotY: number; ox: number; oy: number };

const lerpCam = (a: PaperCam, b: PaperCam, u: number): PaperCam => ({
  sx: lerp(a.sx, b.sx, u),
  sy: lerp(a.sy, b.sy, u),
  mag: lerp(a.mag, b.mag, u),
  rotX: lerp(a.rotX, b.rotX, u),
  rotY: lerp(a.rotY, b.rotY, u),
  ox: lerp(a.ox, b.ox, u),
  oy: lerp(a.oy, b.oy, u),
});

/**
 * The real reference page as a physical sheet in a dark room: 3D-tilted, pivoting on the focus
 * point, a sharp elliptical focal plane over a blurred copy (shallow depth of field), warm
 * low-key exposure. `doiGlow` recolours the fabricated DOI's ink vermilion (lighten blend:
 * only dark ink takes the colour; paper stays paper).
 */
const PaperMacro: React.FC<{
  cam: PaperCam;
  opacity: number;
  doiGlow?: number;
  focalMask: string;
  frameMask?: string;
}> = ({ cam, opacity, doiGlow = 0, focalMask, frameMask }) => {
  const transform = [
    `translate3d(${(960 + cam.ox).toFixed(2)}px, ${(540 + cam.oy).toFixed(2)}px, 0)`,
    `rotateX(${cam.rotX.toFixed(3)}deg)`,
    `rotateY(${cam.rotY.toFixed(3)}deg)`,
    `scale(${cam.mag.toFixed(5)})`,
    `translate3d(${(-cam.sx).toFixed(2)}px, ${(-cam.sy).toFixed(2)}px, 0)`,
  ].join(' ');

  const sheet = (blur: number) => (
    <AbsoluteFill style={{ perspective: 1500, perspectiveOrigin: '50% 50%' }}>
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
            blur > 0
              ? `blur(${blur}px) brightness(0.74) sepia(0.08)`
              : 'brightness(0.86) sepia(0.07) contrast(1.04)',
        }}
      >
        <Img src={staticFile(PAGE.path)} style={{ width: PAGE.width, height: PAGE.height, display: 'block' }} />
        {doiGlow > 0 && (
          <>
            <div
              style={{
                position: 'absolute',
                left: DOI.x - 90,
                top: DOI.y - 60,
                width: DOI.w + 180,
                height: DOI.h + 120,
                background: 'radial-gradient(closest-side, rgba(200,55,45,0.22), rgba(200,55,45,0))',
                mixBlendMode: 'multiply',
                opacity: doiGlow,
              }}
            />
            <div
              style={{
                position: 'absolute',
                left: DOI.x - 6,
                top: DOI.y - 4,
                width: DOI.w + 12,
                height: DOI.h + 8,
                backgroundColor: V4_COLORS.vermilion,
                mixBlendMode: 'lighten',
                opacity: doiGlow,
              }}
            />
          </>
        )}
      </div>
    </AbsoluteFill>
  );

  return (
    <AbsoluteFill
      style={{
        opacity,
        WebkitMaskImage: frameMask,
        maskImage: frameMask,
      }}
    >
      {sheet(7)}
      <AbsoluteFill style={{ WebkitMaskImage: focalMask, maskImage: focalMask }}>{sheet(0)}</AbsoluteFill>
      {/* low-key falloff: the sheet emerges from the Night stage, never a flat white card */}
      <AbsoluteFill
        style={{
          background:
            'radial-gradient(ellipse 62% 58% at 50% 46%, rgba(13,13,11,0) 38%, rgba(13,13,11,0.62) 74%, rgba(13,13,11,0.94) 100%)',
        }}
      />
    </AbsoluteFill>
  );
};

const Shot1: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(1);
  const u = EASE.drift(prog(t, s.start, s.end));
  // lateral drift right → left across the serif reference lines [16]–[18]
  const cam = lerpCam(
    { sx: 760, sy: 1470, mag: 0.98, rotX: 9, rotY: -12, ox: 0, oy: 10 },
    { sx: 1560, sy: 1540, mag: 1.08, rotX: 7, rotY: -8, ox: 0, oy: 0 },
    u,
  );
  // Lift luminance immediately on frame 0 so the opening frame already hints at the printed sheet (Item 12)
  const opacity = lerp(0.42, 1, EASE.land(prog(t, 0, 1.25)));
  return (
    <Stage variant="night">
      <PaperMacro
        cam={cam}
        opacity={opacity}
        focalMask="radial-gradient(ellipse 44% 30% at 50% 50%, #000 52%, rgba(0,0,0,0) 100%)"
      />
    </Stage>
  );
};

const Shot2: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(2);
  return (
    <Stage variant="night">
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 1 }} to={{ s: 1.045 }}>
        <KineticType
          lines={COPY[2]}
          tSec={t}
          start={s.start - 0.06}
          wordStepSec={0.18}
          revealDurSec={0.32}
          fontSize={156}
          letterSpacing="-0.035em"
        />
      </Drift>
    </Stage>
  );
};

const Shot3: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(3);
  const u = EASE.drift(prog(t, s.start, s.end - 0.25));
  const ref23Center = { x: REF23.x + REF23.w / 2, y: REF23.y + REF23.h / 2 };
  const doiCenter = { x: DOI.x + DOI.w / 2, y: DOI.y + DOI.h / 2 };
  // push 1.0 → 1.6× from the [23] entry toward its DOI
  const cam = lerpCam(
    { sx: ref23Center.x, sy: ref23Center.y - 10, mag: 0.84, rotX: 7, rotY: -7, ox: 0, oy: -120 },
    { sx: doiCenter.x - 60, sy: doiCenter.y - 6, mag: 1.34, rotX: 4, rotY: -3, ox: 0, oy: -150 },
    u,
  );
  const glow = EASE.drift(prog(t, beat(15), beat(17)));
  return (
    <Stage variant="night">
      <PaperMacro
        cam={cam}
        opacity={EASE.land(prog(t, s.start, s.start + 0.35))}
        doiGlow={glow}
        focalMask="radial-gradient(ellipse 50% 26% at 50% 36%, #000 50%, rgba(0,0,0,0) 100%)"
        frameMask="linear-gradient(to bottom, #000 0%, #000 50%, rgba(0,0,0,0) 76%)"
      />
      <KineticType
        lines={COPY[3]}
        tSec={t}
        start={beat(14)}
        wordStepSec={0.14}
        revealDurSec={0.24}
        placement="lowerThird"
        fontSize={96}
        style={{ paddingBottom: 92 }}
      />
    </Stage>
  );
};

const Shot4: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(4);
  return (
    <Stage variant="night">
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 1 }} to={{ s: 1.035 }}>
        <KineticType
          lines={COPY[4]}
          tSec={t}
          start={s.start}
          mode="scaleIn"
          revealDurSec={0.55}
          fontSize={128}
          emphasis={{ word: 'never', color: V4_COLORS.vermilion }}
        />
      </Drift>
    </Stage>
  );
};

const Shot5: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(5);
  return (
    <Stage variant="night">
      <Drift tSec={t} start={s.start} end={s.end} from={{ x: 0 }} to={{ x: -26 }}>
        <AbsoluteFill style={{ justifyContent: 'center', paddingLeft: 168 }}>
          <KineticType
            lines={COPY[5]}
            tSec={t}
            start={s.start + EIGHTH_SEC}
            mode="lines"
            lineStepSec={2 * BEAT_SEC}
            revealDurSec={0.5}
            placement="inline"
            align="left"
            fontSize={116}
            lineHeight={1.12}
          />
        </AbsoluteFill>
      </Drift>
    </Stage>
  );
};

export const ActOne: React.FC<{ tSec: number }> = ({ tSec }) => {
  switch (shotAt(tSec).id) {
    case 1:
      return <Shot1 t={tSec} />;
    case 2:
      return <Shot2 t={tSec} />;
    case 3:
      return <Shot3 t={tSec} />;
    case 4:
      return <Shot4 t={tSec} />;
    default:
      return <Shot5 t={tSec} />;
  }
};
