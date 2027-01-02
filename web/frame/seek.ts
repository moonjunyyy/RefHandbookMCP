// Narrowing a list by the words typed in its field (docs/frame.md §1.7 R40): one way on every page. Each word must be in
// what a row says; case, width (ｆｕｌｌ-width letters) and letters written in their parts do not count — a Korean syllable and
// its jamo, a letter and its accent, what a Mac writes in parts (NFKD, marks left out) —, so what one types as it comes finds.

/** Letters as they are looked for and compared. */
export const plain = (text: string): string => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

/** Whether a row says every word of `text`: `seeker(field.value)?.(title, note, …)`; null where the field says nothing. */
export function seeker(text: string): ((...said: unknown[]) => boolean) | null {
  const words = plain(text).split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  return (...said) => { const s = plain(said.filter(x => x !== null && x !== undefined && x !== false).join(' ')); return words.every(w => s.includes(w)); };
}
