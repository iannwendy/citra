// Forbidden on-screen strings for CITRA film v4 (Global Constraints).
// findForbidden(text) -> array of offending matches (empty = clean).

// Literal strings, matched case-sensitively as whole words (UI casing is fixed).
const WORDS = ['Administrator', 'ULTRA', 'Unlimited', 'Credit Refunded', 'Failed'];
// Literal strings matched case-insensitively anywhere (URLs, file names, hosts).
const ANYWHERE = ['race.pdf', 'admin@example.com', 'example.com', 'localhost'];
// Any email address.
const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g;

const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

export const FORBIDDEN_LIST = [...ANYWHERE, ...WORDS, 'any email address'];

export function findForbidden(text) {
  const src = String(text ?? '');
  const hits = [];
  for (const w of WORDS) {
    if (new RegExp(`(^|[^A-Za-z])${escape(w)}(?![A-Za-z])`).test(src)) hits.push(w);
  }
  for (const s of ANYWHERE) {
    if (src.toLowerCase().includes(s.toLowerCase())) hits.push(s);
  }
  for (const m of src.matchAll(EMAIL)) {
    if (!hits.includes(m[0])) hits.push(m[0]);
  }
  return hits;
}
