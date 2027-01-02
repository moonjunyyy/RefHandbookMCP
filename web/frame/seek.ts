// Narrowing a list by the words typed in its field (docs/frame.md §1.7 R40): one way on every page. Each word must be in
// what a row says; case, width (ｆｕｌｌ-width letters) and letters written in their parts do not count — a Korean syllable
// and its jamo, a letter and its accent (NFKD, marks left out) —, so what one types as it comes already finds.

/** A text folded as the seeker compares it. */
export const folded = (s: string): string => s.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

/** Whether a row says every word of `text` (all of them when it has none): `seeker(field.value)(title, note, …)`. */
export function seeker(text: string): (...said: unknown[]) => boolean {
  const words = folded(text).split(/\s+/).filter(Boolean);
  return (...said) => !words.length || ((s: string) => words.every(w => s.includes(w)))(folded(said.filter(x => x !== null && x !== undefined && x !== false).join(' ')));
}
