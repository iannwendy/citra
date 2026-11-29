import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import timeline from '../timeline.json';
import { C, F } from '../theme';
import {
  type Point2D,
  type Rect,
  clamp01,
  cursorPressScale,
  lerp,
  morphRect,
  progress,
  reactSec,
} from '../components/motionKit';
import {
  EditorialCursor,
  EditorialHeadline,
  FountainPenRedline,
  PaperWorld,
  SolvaCard,
} from '../components/EditorialPrimitives';
import {
  AUTO_HEAL_DIFFS,
  CITATIONS,
  HEADLINES_EN,
  REMEDIATION_FORMATS,
  THESIS_DOC,
} from './sceneData';
import type { MovementProps } from './Movement1Opening';

type BeatDef = (typeof timeline.beats)[number];

function getBeat(id: string): BeatDef {
  const beat = timeline.beats.find((b) => b.id === id);
  if (!beat) {
    throw new Error(`Missing beat "${id}" in timeline.json`);
  }
  return beat;
}

const BEAT_4_1 = getBeat('4.1');
const BEAT_4_2 = getBeat('4.2');
const BEAT_4_3 = getBeat('4.3');
const BEAT_4_4 = getBeat('4.4');

const CLICK_AUTO_HEAL = timeline.foley.clicks[3]; // 52.2s
const AUTO_HEAL_RESOLVE = timeline.foley.autoHealResolve; // 60.2s

// Beat 4.2 Solva Auto-Remediation Studio (`80% W` = 1536px)
const STUDIO_RECT: Rect = { x: 192, y: 150, w: 1536, h: 780 };

// Beat 4.3 Dual Repair Cards (`1.85×` isolated scale, text >= 30px)
const DEVLIN_CARD_RECT: Rect = { x: 200, y: 195, w: 1520, h: 320 };
const KOWALSKI_CARD_RECT: Rect = { x: 200, y: 550, w: 1520, h: 320 };

// Beat 4.4 Tactile `thesis_2026_healed.docx` Card (`68% W` = 1306px), centered at (960, 540).
// Carry handoff to Movement V (`63.15–63.50s`): morphs cleanly into left-column-constrained `HEALED_CARRY_FROM`
// (`x: 203, w: 814`), staying strictly left of Beat 5.1's central gutter (`x = 1047`).
const DOCX_CARD_RECT: Rect = { x: 307, y: 200, w: 1306, h: 680 };
const DOCX_LEFT_COL_EXIT_RECT: Rect = { x: 203, y: 342, w: 814, h: 162 };

// Right-edge target of `Auto-Heal .DOCX` button inside Beat 4.2 Studio footer (`x:1384..1684, y:842..906`)
const AUTO_HEAL_BTN_TARGET: Point2D = { x: 1656, y: 882 };
const BEAT_4_2_CURSOR_SEG = {
  from: { x: 1120, y: 410 } satisfies Point2D,
  via: { x: 1410, y: 630 } satisfies Point2D,
  to: AUTO_HEAL_BTN_TARGET,
  startSec: BEAT_4_2.start + 0.25, // 50.25s
  durationSec: 1.65, // arrives 51.90s, parks 0.30s before 52.20s click
  role: 'land' as const,
};

const CHARCOAL_PLATE_TEXT = `${HEADLINES_EN.remediationLine1}\n${HEADLINES_EN.remediationLine2}`;

/**
 * Movement IV — One-Click Auto-Remediation (`48.0s – 63.5s`).
 * Beat 4.1 (`48.0–50.0s`): Matte book-print charcoal `#181715` plate (zero glow/grid), crisp Sentient
 *                         line `"Every verified source repaired. / Every fabricated one removed."`
 *                         Hard cut on `50.0s` into Beat 4.2.
 * Beat 4.2 (`50.0–54.4s`): Warm ivory Solva Auto-Remediation Studio (`80% W`, zero purple modal!):
 *                         format pills (`APA 7th` active · `IEEE` · `Harvard · TDTU` · `BibTeX`),
 *                         Row #1 `[2] Devlin -> Auto-Repair`, Row #2 `[3] Kowalski -> Remove Fabricated`.
 *                         Cursor clicks `Auto-Heal .DOCX` (`52.2s`, 2f press squash + 1f button depress).
 * Beat 4.3 (`54.4–59.6s`): `1.85×` isolated dual repair choreography (`>= 30px`):
 *                         `[2] Devlin` flips in place (fixed left anchor) into emerald
 *                         `2019 · NAACL-HLT · doi:10.18653/v1/N19-1423`; `[3] Kowalski` receives
 *                         12Hz vermilion strikethrough + `Removed — Fabricated Source`.
 * Beat 4.4 (`59.6–63.5s`): Both rows fold (`morphRect`) into `thesis_2026_healed.docx` (`68% W`)
 *                         settling on `foley.autoHealResolve` (`60.2s`), then smoothly shrinking
 *                         (`1.0 -> 0.42`) across `62.95–63.5s` around `(960, 540)` for Movement V.
 */
export const Movement4AutoHeal: React.FC<MovementProps> = ({ tSec }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = tSec ?? frame / fps;

  // Hard cut entry at 48.0s; 0.04s handoff headroom past 63.5s
  if (t < BEAT_4_1.start || t >= BEAT_4_4.end + 0.02) {
    return null;
  }

  const timeOffset = t - frame / fps;

  // --- Beat 4.1: Matte Book-Print Charcoal Plate (`48.0s – 50.0s`) ---
  if (t < BEAT_4_2.start) {
    const plateProgress = clamp01((t - BEAT_4_1.start) / (BEAT_4_2.start - BEAT_4_1.start));
    const charcoalLightX = lerp(-2, 3, plateProgress);
    const charcoalLightY = lerp(-1, 2, plateProgress);
    const plateDriftScale = lerp(0.988, 1.014, plateProgress);
    const plateDriftY = lerp(6, -6, plateProgress);

    return (
      <AbsoluteFill style={{ overflow: 'hidden' }}>
        <PaperWorld
          variant="charcoal"
          keyLightShiftX={charcoalLightX}
          keyLightShiftY={charcoalLightY}
        >
          <AbsoluteFill
            style={{
              alignItems: 'center',
              justifyContent: 'center',
              padding: '0 140px',
              transform: `translate3d(0, ${plateDriftY.toFixed(2)}px, 0) scale(${plateDriftScale.toFixed(4)})`,
              transformOrigin: '50% 50%',
            }}
          >
            <EditorialHeadline
              text={CHARCOAL_PLATE_TEXT}
              mode="words"
              startSec={BEAT_4_1.start - 0.16 - timeOffset}
              fontSize={76}
              weight={300}
              color={C.charcoalInk}
              align="center"
              lineHeight={1.2}
              maxWidth={1420}
            />
          </AbsoluteFill>
        </PaperWorld>
      </AbsoluteFill>
    );
  }

  // --- Beats 4.2 -> 4.4 on Warm Archival Paper (`50.0s – 63.5s`) ---
  const paperSpan = BEAT_4_4.end - BEAT_4_2.start;
  const lightX = lerp(-2, 4, clamp01((t - BEAT_4_2.start) / paperSpan));
  const lightY = lerp(0, 3, clamp01((t - BEAT_4_2.start) / paperSpan));

  const pressState = cursorPressScale(t, [CLICK_AUTO_HEAL]);
  const btnPressScale = pressState.pressedIdx === 0 ? pressState.targetScale : 1;
  const btnActivated = t >= CLICK_AUTO_HEAL + 0.03;

  // Beat 4.2 Studio (`50.0–54.4s`) -> continuous subtle drift settling at (scale 1, y 0) for 52.2s click
  const showStudio = t <= BEAT_4_3.start + 0.28;
  const studioSettleScale = lerp(0.97, 1.0, progress(t, BEAT_4_2.start, 0.28, 'land'));
  const studioPreDriftU = clamp01(
    (t - (BEAT_4_2.start + 0.15)) / (CLICK_AUTO_HEAL - 0.28 - (BEAT_4_2.start + 0.15)),
  );
  const studioPostDriftU = clamp01(
    (t - (CLICK_AUTO_HEAL + 0.15)) / (BEAT_4_3.start - 0.55 - (CLICK_AUTO_HEAL + 0.15)),
  );
  const studioDriftScale = lerp(0.986, 1.0, studioPreDriftU) * lerp(1.0, 1.018, studioPostDriftU);
  const studioDriftY = lerp(8, 0, studioPreDriftU) + lerp(0, -8, studioPostDriftU);
  const studioPushOutU = progress(t, BEAT_4_3.start - 0.55, 0.62, 'leave');
  const studioPushScale = lerp(1.0, 1.18, studioPushOutU);
  const studioOpacity = 1 - clamp01((studioPushOutU - 0.45) / 0.55);
  const healQueueBarU = progress(t, CLICK_AUTO_HEAL + 0.10, 1.45, 'heavy');

  // Beats 4.3 & 4.4 Dual Repair Cards -> Morph Fold into `thesis_2026_healed.docx`
  const showDualAndDocx = t >= BEAT_4_3.start - 0.16;
  const dualEnterU = progress(t, BEAT_4_3.start - 0.12, 0.36, 'land');
  const dualEnterScale = lerp(0.88, 1.0, dualEnterU);

  // Beat 4.3 -> 4.4 fold (`59.45–60.17s` landing cleanly onto `60.2s` autoHealResolve)
  const foldU = progress(t, BEAT_4_4.start - 0.15, 0.72, 'land');
  const activeDevlinRect = morphRect(DEVLIN_CARD_RECT, DOCX_CARD_RECT, foldU);
  const activeKowalskiRect = morphRect(KOWALSKI_CARD_RECT, DOCX_CARD_RECT, foldU);

  // Beat 4.3 live dual repair choreography timings
  const devlinFlipU = progress(t, BEAT_4_3.start + 0.90, 0.52, 'snap'); // 55.30 -> 55.82s
  const devlinRepaired = t >= BEAT_4_3.start + 0.96;
  const kowalskiStrikeStart = BEAT_4_3.start + 2.05; // 56.45s
  const kowalskiStrikeDur = 0.85; // completes at 57.30s
  const kowalskiRemovedU = progress(t, BEAT_4_3.start + 3.25, 0.26, 'snap'); // locks 57.65s
  const kowalskiRemoved = t >= BEAT_4_3.start + 3.25;

  // Interior opacities during `morphRect` fold + left-column exit carry
  const diffInteriorAlpha = 1 - clamp01((foldU - 0.10) / 0.34);
  const docxInteriorAlpha = clamp01((foldU - 0.42) / 0.42);
  const sealResolveU = progress(t, AUTO_HEAL_RESOLVE, 0.30, 'snap');

  // Beat 4.4 remains full-size until `63.15s`, then morphs cleanly (`63.15–63.50s`)
  // into left-column `DOCX_LEFT_COL_EXIT_RECT` (`x: 203, w: 814`) matching `HEALED_CARRY_FROM` in Video.tsx.
  const carryShrinkStart = BEAT_4_4.end - 0.35; // 63.15s
  const carryShrinkU = progress(t, carryShrinkStart, 0.35, 'land');
  const beat43DriftU = clamp01(
    (t - (BEAT_4_3.start + 0.35)) / (BEAT_4_4.start - 0.15 - (BEAT_4_3.start + 0.35)),
  );
  const beat43DriftScale = lerp(1.0, 1.016, beat43DriftU * (1 - foldU));
  const beat43DriftY = lerp(6, -6, beat43DriftU) * (1 - foldU);
  const docxReadU = clamp01(
    (t - (AUTO_HEAL_RESOLVE + 0.20)) / (carryShrinkStart - (AUTO_HEAL_RESOLVE + 0.20)),
  );
  const docxReadScale = lerp(1.0, 1.024, docxReadU);
  const docxReadY = lerp(0, -10, docxReadU) * (1 - carryShrinkU);
  const carryShrinkScale = lerp(docxReadScale, 1.0, carryShrinkU);
  const activeDualDriftY = beat43DriftY + docxReadY;
  const activeUnifiedCardRect = morphRect(activeDevlinRect, DOCX_LEFT_COL_EXIT_RECT, carryShrinkU);
  const docxCompactRowAlpha = clamp01((carryShrinkU - 0.35) / 0.50);
  const docxFullContentAlpha = docxInteriorAlpha * (1 - clamp01(carryShrinkU / 0.55));

  const devlin = CITATIONS[1];
  const kowalski = CITATIONS[2];
  const devlinDiff = AUTO_HEAL_DIFFS[0];
  const kowalskiDiff = AUTO_HEAL_DIFFS[1];

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <PaperWorld keyLightShiftX={lightX} keyLightShiftY={lightY}>
        {/* Beat 4.2: Warm Ivory Solva Auto-Remediation Studio (`80% W`, ZERO purple!) */}
        {showStudio && studioOpacity > 0.005 && (
          <div
            style={{
              position: 'absolute',
              left: STUDIO_RECT.x,
              top: STUDIO_RECT.y,
              width: STUDIO_RECT.w,
              height: STUDIO_RECT.h,
              opacity: studioOpacity,
              transform: `translate3d(0, ${studioDriftY.toFixed(2)}px, 0) scale(${(
                studioSettleScale *
                studioDriftScale *
                studioPushScale
              ).toFixed(4)})`,
              transformOrigin: '50% 54%',
            }}
          >
            <SolvaCard
              radius={24}
              elevation="lg"
              style={{
                width: '100%',
                height: '100%',
                overflow: 'hidden',
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              {/* Clean Solva Workspace Header Bar */}
              <div
                style={{
                  height: 76,
                  padding: '0 40px',
                  borderBottom: `1px solid ${C.line}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  flexShrink: 0,
                  boxSizing: 'border-box',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                  <Img
                    src={staticFile('brand/citra-logo.png')}
                    style={{ width: 28, height: 28, objectFit: 'contain' }}
                  />
                  <span
                    style={{
                      fontFamily: F.display,
                      fontSize: 23,
                      fontWeight: 400,
                      letterSpacing: '-0.02em',
                      color: C.ink,
                    }}
                  >
                    CITRA
                  </span>
                  <span style={{ color: C.lineStrong, fontSize: 20 }}>·</span>
                  <span
                    style={{
                      fontFamily: F.sans,
                      fontSize: 19,
                      fontWeight: 500,
                      color: C.muted,
                    }}
                  >
                    Auto-Remediation Studio
                  </span>
                </div>

                <div
                  style={{
                    fontFamily: F.mono,
                    fontSize: 18,
                    fontWeight: 600,
                    color: C.inkSoft,
                    backgroundColor: C.sand,
                    border: `1px solid ${C.line}`,
                    padding: '8px 18px',
                    borderRadius: 10,
                  }}
                >
                  {THESIS_DOC.filename} · 2 Actions Queued
                </div>
              </div>

              {/* Studio Body */}
              <div
                style={{
                  flex: 1,
                  padding: '28px 44px',
                  display: 'flex',
                  flexDirection: 'column',
                  boxSizing: 'border-box',
                  minHeight: 0,
                }}
              >
                {/* Citation Style Format Pills */}
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    marginBottom: 24,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span
                      style={{
                        fontFamily: F.sans,
                        fontSize: 19,
                        fontWeight: 600,
                        color: C.muted,
                        marginRight: 6,
                      }}
                    >
                      Target Format
                    </span>
                    {REMEDIATION_FORMATS.map((fmt, idx) => {
                      const active = idx === 0; // APA 7th active
                      return (
                        <span
                          key={fmt}
                          style={{
                            fontFamily: F.sans,
                            fontSize: 19,
                            fontWeight: active ? 700 : 500,
                            color: active ? C.ivory : C.inkSoft,
                            backgroundColor: active ? C.ink : C.ivory,
                            border: `1px solid ${active ? C.ink : C.lineStrong}`,
                            borderRadius: 999,
                            padding: '9px 22px',
                          }}
                        >
                          {fmt}
                        </span>
                      );
                    })}
                  </div>

                  <span
                    style={{
                      fontFamily: F.mono,
                      fontSize: 17,
                      color: C.muted,
                    }}
                  >
                    12 Styles Supported
                  </span>
                </div>

                {/* Two Explicit Remediation Rows */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
                  {AUTO_HEAL_DIFFS.map((item, idx) => {
                    const rowEnterU = progress(
                      t,
                      BEAT_4_2.start + 0.14 + reactSec(idx),
                      0.28,
                      'land',
                    );
                    const isRepair = item.action === 'repair';
                    const accentBg = isRepair ? C.mint : C.vermilionSoft;
                    const accentColor = isRepair ? C.forest : C.vermilion;
                    const accentBorder = isRepair
                      ? 'rgba(46, 98, 74, 0.34)'
                      : 'rgba(184, 50, 39, 0.34)';

                    return (
                      <div
                        key={item.citationId}
                        style={{
                          opacity: rowEnterU,
                          transform: `translate3d(0, ${((1 - rowEnterU) * 12).toFixed(2)}px, 0)`,
                          backgroundColor: C.ivory,
                          border: `1.5px solid ${btnActivated ? accentBorder : C.lineStrong}`,
                          borderRadius: 16,
                          padding: '24px 30px',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: 24,
                        }}
                      >
                        <div style={{ minWidth: 0 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                            <span
                              style={{
                                fontFamily: F.mono,
                                fontSize: 18,
                                fontWeight: 700,
                                color: C.muted,
                                backgroundColor: C.sand,
                                padding: '5px 12px',
                                borderRadius: 8,
                              }}
                            >
                              #{idx + 1}
                            </span>
                            <span
                              style={{
                                fontFamily: F.sans,
                                fontSize: 30,
                                fontWeight: 700,
                                color: C.ink,
                                letterSpacing: '-0.015em',
                              }}
                            >
                              {item.shortLabel}
                            </span>
                          </div>

                          <div
                            style={{
                              fontFamily: F.mono,
                              fontSize: 20,
                              color: C.muted,
                              marginTop: 10,
                            }}
                          >
                            {isRepair
                              ? `${item.beforeText}  →  ${item.afterText}`
                              : `${kowalski.venue} · doi:${kowalski.doi} · ${kowalski.dbConsensus}`}
                          </div>
                        </div>

                        <div
                          style={{
                            fontFamily: F.sans,
                            fontSize: 22,
                            fontWeight: 700,
                            color: accentColor,
                            backgroundColor: accentBg,
                            border: `1.5px solid ${accentBorder}`,
                            borderRadius: 12,
                            padding: '12px 24px',
                            flexShrink: 0,
                          }}
                        >
                          {item.actionLabel}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Progress hairline activated immediately after 52.2s click */}
                <div
                  style={{
                    marginTop: 'auto',
                    width: '100%',
                    height: 6,
                    borderRadius: 999,
                    backgroundColor: C.sand,
                    overflow: 'hidden',
                    opacity: btnActivated ? 1 : 0.45,
                  }}
                >
                  <div
                    style={{
                      width: `${(healQueueBarU * 100).toFixed(2)}%`,
                      height: '100%',
                      backgroundColor: C.forest,
                      borderRadius: 999,
                    }}
                  />
                </div>
              </div>

              {/* Explicit 112px Footer Bar with `Auto-Heal .DOCX` Click Target at (1534, 874) */}
              <div
                style={{
                  height: 112,
                  padding: '0 44px',
                  borderTop: `1px solid ${C.line}`,
                  backgroundColor: C.paper,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  flexShrink: 0,
                  boxSizing: 'border-box',
                }}
              >
                <div
                  style={{
                    fontFamily: F.sans,
                    fontSize: 20,
                    color: C.muted,
                  }}
                >
                  23 verified citations preserved · 1 metadata repair · 1 fabricated removal
                </div>

                <div
                  style={{
                    width: 300,
                    height: 64,
                    borderRadius: 14,
                    backgroundColor: btnActivated ? C.forest : C.ink,
                    color: C.ivory,
                    fontFamily: F.sans,
                    fontSize: 23,
                    fontWeight: 700,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 10,
                    transform: `scale(${btnPressScale.toFixed(4)})`,
                    transformOrigin: '50% 50%',
                    boxShadow: `0 10px 24px -10px ${C.shadowDeep}`,
                  }}
                >
                  <span>{btnActivated ? 'Applying Repairs...' : 'Auto-Heal .DOCX'}</span>
                </div>
              </div>
            </SolvaCard>
          </div>
        )}

        {/* Beats 4.3 & 4.4: Dual Live Repair Cards -> Morph Fold (`morphRect`) into `thesis_2026_healed.docx` */}
        {showDualAndDocx && dualEnterU > 0.005 && (
          <>
            {/* Bottom Card (`[3] Kowalski`) — folds upward behind Top Card into DOCX_CARD_RECT */}
            {foldU < 0.72 && (
              <div
                style={{
                  position: 'absolute',
                  left: activeKowalskiRect.x,
                  top: activeKowalskiRect.y,
                  width: activeKowalskiRect.w,
                  height: activeKowalskiRect.h,
                  opacity: dualEnterU * (1 - clamp01((foldU - 0.22) / 0.45)),
                  transform: `translate3d(0, ${beat43DriftY.toFixed(2)}px, 0) scale(${(
                    dualEnterScale * beat43DriftScale
                  ).toFixed(4)})`,
                  transformOrigin: '50% 50%',
                }}
              >
                <SolvaCard
                  radius={lerp(22, 26, foldU)}
                  elevation="lg"
                  style={{
                    width: '100%',
                    height: '100%',
                    overflow: 'hidden',
                    position: 'relative',
                    border: `1.5px solid ${
                      kowalskiRemoved && foldU < 0.35
                        ? 'rgba(184, 50, 39, 0.44)'
                        : C.lineStrong
                    }`,
                  }}
                >
                  {/* Beat 4.3 Bottom Card Interior: [3] Kowalski Vermilion Strike + Removal */}
                  {diffInteriorAlpha > 0.01 && (
                    <div
                      style={{
                        position: 'absolute',
                        inset: 0,
                        padding: '32px 46px',
                        boxSizing: 'border-box',
                        opacity: diffInteriorAlpha,
                        display: 'flex',
                        flexDirection: 'column',
                        justifyContent: 'space-between',
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: 20,
                        }}
                      >
                        <div
                          style={{
                            fontFamily: F.sans,
                            fontSize: 34,
                            fontWeight: 700,
                            color: C.ink,
                            letterSpacing: '-0.02em',
                          }}
                        >
                          {kowalski.shortLabel}
                        </div>

                        <span
                          style={{
                            fontFamily: F.sans,
                            fontSize: 22,
                            fontWeight: 700,
                            color: C.vermilion,
                            backgroundColor: C.vermilionSoft,
                            border: `1.5px solid ${C.vermilion}`,
                            borderRadius: 10,
                            padding: '8px 22px',
                            transform: `scale(${(
                              kowalskiRemoved ? lerp(1.16, 1.0, kowalskiRemovedU) : 1
                            ).toFixed(4)})`,
                            flexShrink: 0,
                          }}
                        >
                          {kowalskiRemoved ? kowalskiDiff.tag : kowalski.statusBadge}
                        </span>
                      </div>

                      {/* Struck-through fabricated paper title via 12Hz FountainPenRedline */}
                      <div>
                        <span
                          style={{
                            position: 'relative',
                            display: 'inline-block',
                            fontFamily: F.serif,
                            fontSize: 32,
                            color: C.inkSoft,
                            opacity: kowalskiRemoved ? 0.52 : 1,
                          }}
                        >
                          {kowalski.title}
                          <span
                            style={{
                              position: 'absolute',
                              left: '-1%',
                              right: '-1%',
                              top: '10%',
                              height: '80%',
                              pointerEvents: 'none',
                            }}
                          >
                            <FountainPenRedline
                              width={880}
                              height={42}
                              variant="strike"
                              startSec={kowalskiStrikeStart - timeOffset}
                              durationSec={kowalskiStrikeDur}
                              color={C.vermilion}
                              strokeWidth={4.2}
                              style={{ width: '100%', height: '100%' }}
                            />
                          </span>
                        </span>
                      </div>

                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: 20,
                        }}
                      >
                        <span
                          style={{
                            fontFamily: F.mono,
                            fontSize: 24,
                            color: C.muted,
                            textDecoration: kowalskiRemoved ? 'line-through' : 'none',
                            opacity: kowalskiRemoved ? 0.55 : 0.9,
                          }}
                        >
                          {kowalski.venue} · doi:{kowalski.doi}
                        </span>

                        <span
                          style={{
                            fontFamily: F.mono,
                            fontSize: 22,
                            fontWeight: 700,
                            color: C.vermilion,
                          }}
                        >
                          {kowalski.dbConsensus} · Purged
                        </span>
                      </div>
                    </div>
                  )}
                </SolvaCard>
              </div>
            )}

            {/* Single Unified Morphing Card (`[2] Devlin` -> `thesis_2026_healed.docx` -> left-column handoff) */}
            <div
              style={{
                position: 'absolute',
                left: activeUnifiedCardRect.x,
                top: activeUnifiedCardRect.y,
                width: activeUnifiedCardRect.w,
                height: activeUnifiedCardRect.h,
                opacity: dualEnterU,
                transform: `translate3d(0, ${activeDualDriftY.toFixed(2)}px, 0) scale(${(
                  dualEnterScale *
                  beat43DriftScale *
                  carryShrinkScale
                ).toFixed(4)})`,
                transformOrigin: '50% 50%',
              }}
            >
              <SolvaCard
                radius={lerp(22, 26, foldU)}
                elevation="lg"
                style={{
                  width: '100%',
                  height: '100%',
                  overflow: 'hidden',
                  position: 'relative',
                  border: `1.5px solid ${
                    docxInteriorAlpha > 0.35
                      ? 'rgba(46, 98, 74, 0.34)'
                      : devlinRepaired && foldU < 0.35
                        ? 'rgba(46, 98, 74, 0.38)'
                        : C.lineStrong
                  }`,
                }}
              >
                {/* Beat 4.3 Top Card Interior: [2] Devlin In-Place Flip (Fixed Left Anchor) */}
                {diffInteriorAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      padding: '32px 46px',
                      boxSizing: 'border-box',
                      opacity: diffInteriorAlpha,
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'space-between',
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 20,
                      }}
                    >
                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 34,
                          fontWeight: 700,
                          color: C.ink,
                          letterSpacing: '-0.02em',
                        }}
                      >
                        {devlin.refNumber} Devlin, Chang, Lee &amp; Toutanova
                      </div>

                      <span
                        style={{
                          fontFamily: F.mono,
                          fontSize: 21,
                          fontWeight: 700,
                          color: devlinRepaired ? C.forest : C.ochre,
                          backgroundColor: devlinRepaired ? C.mint : C.ochreSoft,
                          border: `1.5px solid ${
                            devlinRepaired
                              ? 'rgba(46, 98, 74, 0.42)'
                              : 'rgba(179, 107, 20, 0.42)'
                          }`,
                          borderRadius: 10,
                          padding: '8px 20px',
                          flexShrink: 0,
                        }}
                      >
                        {devlinRepaired ? 'AUTO-REPAIRED' : 'YEAR DRIFT'}
                      </span>
                    </div>

                    <div
                      style={{
                        fontFamily: F.serif,
                        fontSize: 29,
                        color: C.inkSoft,
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                      }}
                    >
                      {devlin.title}
                    </div>

                    {/* Fixed Left Anchor + 2D Vertical Slot Flip (zero 3D tilt!) */}
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 14,
                      }}
                    >
                      <span
                        style={{
                          fontFamily: F.sans,
                          fontSize: 30,
                          fontWeight: 600,
                          color: C.ink,
                          flexShrink: 0,
                        }}
                      >
                        {devlin.refNumber} Devlin et al. ·
                      </span>

                      <div
                        style={{
                          position: 'relative',
                          height: 60,
                          overflow: 'hidden',
                          display: 'inline-flex',
                          alignItems: 'center',
                        }}
                      >
                        {/* Outgoing ochre draft metadata */}
                        <div
                          style={{
                            position: 'absolute',
                            left: 0,
                            top: 0,
                            height: 60,
                            display: 'inline-flex',
                            alignItems: 'center',
                            transform: `translate3d(0, ${(-devlinFlipU * 110).toFixed(2)}%, 0)`,
                            opacity: 1 - clamp01(devlinFlipU / 0.65),
                            whiteSpace: 'nowrap',
                          }}
                        >
                          <span
                            style={{
                              fontFamily: F.mono,
                              fontSize: 30,
                              fontWeight: 700,
                              color: C.ochre,
                              backgroundColor: C.ochreSoft,
                              border: '1px solid rgba(179, 107, 20, 0.36)',
                              borderRadius: 10,
                              padding: '8px 20px',
                            }}
                          >
                            {devlinDiff.beforeText}
                          </span>
                        </div>

                        {/* Incoming emerald canonical metadata */}
                        <div
                          style={{
                            position: 'relative',
                            height: 60,
                            display: 'inline-flex',
                            alignItems: 'center',
                            transform: `translate3d(0, ${((1 - devlinFlipU) * 110).toFixed(2)}%, 0)`,
                            opacity: clamp01((devlinFlipU - 0.15) / 0.65),
                            whiteSpace: 'nowrap',
                          }}
                        >
                          <span
                            style={{
                              fontFamily: F.mono,
                              fontSize: 30,
                              fontWeight: 700,
                              color: C.forest,
                              backgroundColor: C.mint,
                              border: '1.5px solid rgba(46, 98, 74, 0.42)',
                              borderRadius: 10,
                              padding: '8px 20px',
                            }}
                          >
                            {devlinDiff.afterText}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {/* Beat 4.4 Interior: Resolved Tactile `thesis_2026_healed.docx` (`68% W`, fixed inner stage) */}
                {docxFullContentAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      left: '50%',
                      top: '50%',
                      width: DOCX_CARD_RECT.w,
                      height: DOCX_CARD_RECT.h,
                      transform: 'translate(-50%, -50%)',
                      padding: '44px 52px',
                      boxSizing: 'border-box',
                      opacity: docxFullContentAlpha,
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'space-between',
                    }}
                  >
                    {/* Tactile DOCX Header */}
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 24,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: 20 }}>
                        <DocxBadge />
                        <div>
                          <div
                            style={{
                              fontFamily: F.mono,
                              fontSize: 38,
                              fontWeight: 700,
                              color: C.ink,
                              letterSpacing: '-0.02em',
                            }}
                          >
                            {THESIS_DOC.healedFilename}
                          </div>
                          <div
                            style={{
                              fontFamily: F.serif,
                              fontSize: 24,
                              color: C.muted,
                              marginTop: 4,
                            }}
                          >
                            {THESIS_DOC.title}
                          </div>
                        </div>
                      </div>

                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 20,
                          fontWeight: 700,
                          color: C.forest,
                          backgroundColor: C.mint,
                          border: '1px solid rgba(46, 98, 74, 0.32)',
                          padding: '10px 20px',
                          borderRadius: 10,
                          flexShrink: 0,
                        }}
                      >
                        APA 7th · READY
                      </div>
                    </div>

                    {/* Emerald Seal settled cleanly on `foley.autoHealResolve` (60.2s) */}
                    <div
                      style={{
                        backgroundColor: C.mint,
                        border: '1.5px solid rgba(46, 98, 74, 0.42)',
                        borderRadius: 16,
                        padding: '26px 32px',
                        display: 'flex',
                        alignItems: 'center',
                        gap: 20,
                        opacity: clamp01(sealResolveU / 0.35),
                        transform: `scale(${lerp(1.08, 1.0, sealResolveU).toFixed(4)})`,
                        transformOrigin: '50% 50%',
                      }}
                    >
                      <EmeraldSealGlyph />
                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 29,
                          fontWeight: 700,
                          color: C.forest,
                          letterSpacing: '-0.015em',
                        }}
                      >
                        {THESIS_DOC.healedSummary.summaryLine}
                      </div>
                    </div>

                    {/* 4 Crisp Summary Audit Chips */}
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: '1fr 1fr',
                        gap: '14px 18px',
                      }}
                    >
                      {[
                        {
                          label: `${THESIS_DOC.healedSummary.verified} Verified Sources`,
                          detail: 'Confirmed across 15+ libraries',
                          color: C.forest,
                          bg: '#F4F9F6',
                          border: 'rgba(46, 98, 74, 0.25)',
                        },
                        {
                          label: `${THESIS_DOC.healedSummary.repaired} Metadata Repaired`,
                          detail: '[2] Devlin · 2019 · NAACL-HLT',
                          color: C.forest,
                          bg: '#F4F9F6',
                          border: 'rgba(46, 98, 74, 0.25)',
                        },
                        {
                          label: `${THESIS_DOC.healedSummary.removed} Fabricated Removed`,
                          detail: '[3] Kowalski · doi:10.9999/fake.2024',
                          color: C.vermilion,
                          bg: '#FDF7F6',
                          border: 'rgba(184, 50, 39, 0.25)',
                        },
                        {
                          label: 'Audit Log Included',
                          detail: 'Crossref + ACL Anthology provenance',
                          color: C.inkSoft,
                          bg: C.ivory,
                          border: C.lineStrong,
                        },
                      ].map((chip, idx) => {
                        const chipU = progress(
                          t,
                          AUTO_HEAL_RESOLVE + 0.12 + reactSec(idx),
                          0.28,
                          'land',
                        );
                        return (
                          <div
                            key={chip.label}
                            style={{
                              opacity: chipU,
                              transform: `translate3d(0, ${((1 - chipU) * 10).toFixed(2)}px, 0)`,
                              backgroundColor: chip.bg,
                              border: `1px solid ${chip.border}`,
                              borderRadius: 12,
                              padding: '16px 22px',
                              display: 'flex',
                              flexDirection: 'column',
                              gap: 4,
                            }}
                          >
                            <span
                              style={{
                                fontFamily: F.sans,
                                fontSize: 22,
                                fontWeight: 700,
                                color: chip.color,
                              }}
                            >
                              {chip.label}
                            </span>
                            <span
                              style={{
                                fontFamily: F.mono,
                                fontSize: 17,
                                color: C.muted,
                              }}
                            >
                              {chip.detail}
                            </span>
                          </div>
                        );
                      })}
                    </div>

                    {/* Subtle provenance footer */}
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        paddingTop: 14,
                        borderTop: `1px solid ${C.line}`,
                        fontFamily: F.sans,
                        fontSize: 19,
                        color: C.muted,
                      }}
                    >
                      <span>
                        {THESIS_DOC.author} · {THESIS_DOC.institution}
                      </span>
                      <span style={{ fontFamily: F.mono, fontWeight: 600, color: C.forest }}>
                        Export Verified
                      </span>
                    </div>
                  </div>
                )}

                {/* Compact Left-Column Carry Card morphing in during `63.15–63.50s` */}
                {docxCompactRowAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      padding: '20px 26px',
                      boxSizing: 'border-box',
                      backgroundColor: '#F4F9F6',
                      opacity: docxCompactRowAlpha,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 18,
                    }}
                  >
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 25,
                          fontWeight: 700,
                          color: C.ink,
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                        }}
                      >
                        {THESIS_DOC.healedFilename}
                      </div>
                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 20,
                          color: C.muted,
                          marginTop: 6,
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                        }}
                      >
                        {THESIS_DOC.author} · 23 Verified · 1 Repaired · 1 Removed
                      </div>
                    </div>
                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 19,
                        fontWeight: 700,
                        color: C.forest,
                        backgroundColor: C.mint,
                        padding: '8px 16px',
                        borderRadius: 9,
                        whiteSpace: 'nowrap',
                        flexShrink: 0,
                      }}
                    >
                      CIS 94.2 · HEALED
                    </div>
                  </div>
                )}
              </SolvaCard>
            </div>
          </>
        )}
      </PaperWorld>

      {/* Root-layer physical cursor for Beat 4.2 `Auto-Heal .DOCX` click (zero ripple rings) */}
      <EditorialCursor
        segments={[BEAT_4_2_CURSOR_SEG]}
        clickTimes={[CLICK_AUTO_HEAL]}
        visibleRangeSec={[BEAT_4_2_CURSOR_SEG.startSec - 0.04, BEAT_4_2.end - 0.35]}
        timeSec={t}
        sizePx={50}
      />
    </AbsoluteFill>
  );
};

const DocxBadge: React.FC = () => (
  <div
    style={{
      width: 62,
      height: 68,
      borderRadius: 12,
      backgroundColor: C.mint,
      border: '1.5px solid rgba(46, 98, 74, 0.38)',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      fontFamily: F.mono,
      fontSize: 16,
      fontWeight: 700,
      color: C.forest,
      flexShrink: 0,
    }}
  >
    DOCX
  </div>
);

const EmeraldSealGlyph: React.FC = () => (
  <svg width="36" height="36" viewBox="0 0 36 36" fill="none" aria-hidden="true" style={{ flexShrink: 0 }}>
    <circle cx="18" cy="18" r="16" fill={C.forest} />
    <path
      d="M11 18.4L15.6 23L25.2 13.4"
      stroke={C.paper}
      strokeWidth="2.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);
