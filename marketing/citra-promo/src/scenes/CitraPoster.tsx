import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import { C, F } from '../theme';
import {
  EditorialHeadline,
  FountainPenRedline,
  PaperWorld,
  SolvaCard,
} from '../components/EditorialPrimitives';
import { CITATIONS, HEADLINES_EN, THESIS_DOC } from './sceneData';

/**
 * Dedicated 1-frame web poster composition (`1920×1080`, rendered at `1.333×` -> `2560×1440`).
 * Designed specifically for `CitraFilm.tsx`:
 * - Clean archival `#FAF8F3` paper without an outer floral frame (avoids double borders inside `<SolvaPainterlyFrame>`).
 * - Upper third (`y: 10%–29%`) holds CITRA mark + editorial tagline.
 * - Dead center (`y: 35%–63%`) stays completely serene & unobstructed for the centered dark Play pill.
 * - Lower third (`y: 66%–92%`) anchors the iconic thesis excerpt with vermilion-circled `[3] Kowalski, M. (2024)`.
 */
export const CitraPoster: React.FC = () => {
  const vaswani = CITATIONS[0];
  const devlin = CITATIONS[1];
  const kowalski = CITATIONS[2];

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <PaperWorld grainOpacity={0.018} vignetteStrength={0.055}>
        {/* Fine architectural paper hairline margin (no double floral frame) */}
        <div
          aria-hidden="true"
          style={{
            position: 'absolute',
            inset: 38,
            borderRadius: 18,
            border: `1px solid ${C.line}`,
            pointerEvents: 'none',
          }}
        />

        {/* Upper Third (`y: 10%–28%`): Official CITRA mark + tagline */}
        <div
          style={{
            position: 'absolute',
            left: 0,
            right: 0,
            top: 94,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 18,
            }}
          >
            <Img
              src={staticFile('brand/citra-logo.png')}
              style={{
                width: 62,
                height: 62,
                objectFit: 'contain',
                display: 'block',
              }}
            />
            <span
              style={{
                fontFamily: F.display,
                fontSize: 48,
                fontWeight: 400,
                lineHeight: 1,
                letterSpacing: '-0.025em',
                color: C.ink,
              }}
            >
              {HEADLINES_EN.brandMark}
            </span>
          </div>

          <div style={{ marginTop: 22 }}>
            <EditorialHeadline
              text={HEADLINES_EN.posterTagline}
              mode="cut"
              startSec={-1}
              fontSize={62}
              weight={300}
              color={C.ink}
              align="center"
            />
          </div>

          <div
            style={{
              width: 110,
              height: 2,
              backgroundColor: C.forest,
              opacity: 0.45,
              marginTop: 22,
            }}
          />
        </div>

        {/* Dead Center (`y: 35%–63%`): Intentionally calm breathing space for `CitraFilm.tsx`'s Play pill */}

        {/* Lower Third (`y: 66%–92%`): Iconic Forensic Bibliography Excerpt */}
        <div
          style={{
            position: 'absolute',
            left: 190,
            right: 190,
            top: 716,
          }}
        >
          <SolvaCard
            radius={22}
            elevation="lg"
            padding="24px 36px"
            style={{
              backgroundColor: 'rgba(255, 253, 249, 0.96)',
              border: `1px solid ${C.lineStrong}`,
            }}
          >
            {/* Compact Thesis Strip Header */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                paddingBottom: 12,
                marginBottom: 12,
                borderBottom: `1px solid ${C.line}`,
                fontFamily: F.mono,
                fontSize: 16,
                color: C.muted,
              }}
            >
              <span>
                {THESIS_DOC.filename} · {THESIS_DOC.institution} · {THESIS_DOC.totalReferences} References
              </span>
              <span style={{ color: C.forest, fontWeight: 600 }}>
                15+ Scholarly Libraries · Neuro-Symbolic Audit
              </span>
            </div>

            {/* Quiet Contrast Context Rows (`[1]` Verified + `[2]` Repaired) */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 14 }}>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  fontSize: 20,
                  padding: '4px 6px',
                }}
              >
                <span style={{ fontFamily: F.serif, color: C.inkSoft }}>
                  <strong style={{ fontFamily: F.sans, color: C.ink }}>{vaswani.shortLabel}</strong> · {vaswani.title}
                </span>
                <span
                  style={{
                    fontFamily: F.mono,
                    fontSize: 15,
                    fontWeight: 700,
                    color: C.forest,
                    backgroundColor: C.mint,
                    padding: '4px 12px',
                    borderRadius: 7,
                    flexShrink: 0,
                  }}
                >
                  VERIFIED
                </span>
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  fontSize: 20,
                  padding: '4px 6px',
                }}
              >
                <span style={{ fontFamily: F.serif, color: C.inkSoft }}>
                  <strong style={{ fontFamily: F.sans, color: C.ink }}>
                    {devlin.refNumber} Devlin et al. ({devlin.repairedYear})
                  </strong>{' '}
                  · {devlin.title}
                </span>
                <span
                  style={{
                    fontFamily: F.mono,
                    fontSize: 15,
                    fontWeight: 700,
                    color: C.forest,
                    backgroundColor: C.mint,
                    padding: '4px 12px',
                    borderRadius: 7,
                    flexShrink: 0,
                  }}
                >
                  REPAIRED · NAACL-HLT
                </span>
              </div>
            </div>

            {/* Focal Hero Row: Vermilion-circled `[3] Kowalski, M. (2024)` */}
            <div
              style={{
                backgroundColor: '#FDF7F6',
                border: '1.5px solid rgba(184, 50, 39, 0.36)',
                borderRadius: 14,
                padding: '18px 24px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 24,
              }}
            >
              <div style={{ fontFamily: F.serif, fontSize: 23, lineHeight: 1.45, color: C.ink }}>
                <span style={{ fontFamily: F.sans, fontWeight: 700 }}>{kowalski.shortLabel}. </span>
                <span style={{ position: 'relative', display: 'inline-block' }}>
                  {kowalski.title}.
                  <span
                    style={{
                      position: 'absolute',
                      left: '-1%',
                      right: '-1%',
                      top: '12%',
                      height: '76%',
                      pointerEvents: 'none',
                    }}
                  >
                    <FountainPenRedline
                      width={620}
                      height={30}
                      variant="strike"
                      progress={1}
                      color={C.vermilion}
                      strokeWidth={3.2}
                      style={{ width: '100%', height: '100%' }}
                    />
                  </span>
                </span>{' '}
                <span
                  style={{
                    position: 'relative',
                    display: 'inline-block',
                    padding: '0 8px',
                    marginLeft: 4,
                  }}
                >
                  <span style={{ fontFamily: F.mono, fontSize: 21, color: C.ink }}>
                    doi:{kowalski.doi}
                  </span>
                  <span
                    style={{
                      position: 'absolute',
                      left: -14,
                      right: -14,
                      top: -10,
                      bottom: -10,
                      pointerEvents: 'none',
                    }}
                  >
                    <FountainPenRedline
                      width={310}
                      height={50}
                      variant="oval"
                      progress={1}
                      color={C.vermilion}
                      strokeWidth={3.4}
                      style={{ width: '100%', height: '100%' }}
                    />
                  </span>
                </span>
              </div>

              <div
                style={{
                  fontFamily: F.mono,
                  fontSize: 18,
                  fontWeight: 700,
                  color: C.vermilion,
                  backgroundColor: C.vermilionSoft,
                  border: `1.5px solid ${C.vermilion}`,
                  borderRadius: 10,
                  padding: '10px 18px',
                  whiteSpace: 'nowrap',
                  flexShrink: 0,
                }}
              >
                0 / 15+ scholarly libraries · Fabricated DOI
              </div>
            </div>
          </SolvaCard>
        </div>
      </PaperWorld>
    </AbsoluteFill>
  );
};
