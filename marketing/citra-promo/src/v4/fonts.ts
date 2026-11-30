import { continueRender, delayRender, staticFile } from 'remotion';
import { loadFont as loadJakarta } from '@remotion/google-fonts/PlusJakartaSans';

const jakarta = loadJakarta('normal', {
  weights: ['400', '500', '600', '700'],
  subsets: ['latin'],
});

export const V4_COLORS = {
  nightBg: '#0D0D0B',
  dayBg: '#F3F1EC',
  ivory: '#F4F1EA',
  ink: '#1C1B18',
  vermilion: '#C8372D',
  green: '#1F6B4E',
} as const;

export const V4_FONTS = {
  display: 'Sentient, Georgia, serif',
  sans: jakarta.fontFamily,
} as const;

const VIETNAMESE_DIACRITIC_RE =
  /[ăâđêôơưĂÂĐÊÔƠƯáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵÁÀẢÃẠẤẦẨẪẬẮẰẲẴẶÉÈẺẼẸẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌỐỒỔỖỘỚỜỞỠỢÚÙỦŨỤỨỪỬỮỰÝỲỶỸỴ\u0300-\u036f]/u;

export function assertSentientSafe(text: string): void {
  if (VIETNAMESE_DIACRITIC_RE.test(text)) {
    throw new Error(
      `Sentient font safety violation: "${text}" contains unsupported diacritics.`,
    );
  }
}

let fontsLoaded = false;

/**
 * Registers Sentient Regular & Light via FontFace + delayRender once per browser session.
 */
export function ensureV4Fonts(): void {
  if (fontsLoaded) return;
  if (typeof window === 'undefined' || typeof FontFace === 'undefined') return;
  fontsLoaded = true;

  const handle = delayRender('Loading Sentient display fonts (v4)');
  const faces = [
    new FontFace(
      'Sentient',
      `url(${staticFile('fonts/Sentient-Regular.woff2')}) format("woff2")`,
      { weight: '400', style: 'normal' },
    ),
    new FontFace(
      'Sentient',
      `url(${staticFile('fonts/Sentient-Light.woff2')}) format("woff2")`,
      { weight: '300', style: 'normal' },
    ),
  ];

  Promise.all(faces.map((face) => face.load()))
    .then((loaded) => {
      loaded.forEach((face) => document.fonts.add(face));
      continueRender(handle);
    })
    .catch(() => continueRender(handle));
}

ensureV4Fonts();
