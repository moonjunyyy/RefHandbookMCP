// A box to tick takes a press beside it too (docs/frame.md §1.7 R34): it is drawn some 14px wide, and a hand that means it lands
// next to it. A press within reach of its middle — a control's height across for a finger, two thirds of that for a mouse — is
// the box's, unless it is another control's, or on the box's own words, which are its already.

const BOX = 'input:is([type=checkbox], [type=radio]):not(:disabled)';
const OWN = 'a, button, input, select, textarea, label, summary, video, audio, iframe, canvas, [contenteditable], [role=button], [role=checkbox], [role=menuitem], [role=option]';

/** The box a press at this place is meant for, when it is on nothing else. */
export function within(x: number, y: number, at: Element | null = document.elementFromPoint(x, y)): HTMLInputElement | null {
  if (!at || at.closest(OWN)) return null;
  const far = matchMedia('(pointer: coarse)').matches ? 21 : 15;
  let best: HTMLInputElement | null = null, least = far;
  for (let el: Element | null = at, k = 0; el && el !== document.body && k < 3 && !best; el = el.parentElement, k++) {
    const boxes = el.querySelectorAll<HTMLInputElement>(BOX);
    if (boxes.length > 200) break;
    for (const b of boxes) {
      const r = b.getBoundingClientRect(), off = r.width ? Math.max(Math.abs(x - (r.left + r.right) / 2), Math.abs(y - (r.top + r.bottom) / 2)) : Infinity;
      if (off <= least) { best = b; least = off; }
    }
  }
  return best;
}

let on = false;
/** Once for a page. */
export function reach(): void {
  if (on) return;
  on = true;
  document.addEventListener('click', ev => {
    if (!ev.isTrusted || ev.button || ev.defaultPrevented) return;
    const box = within(ev.clientX, ev.clientY, ev.target as Element);
    if (!box) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    box.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1, shiftKey: ev.shiftKey, ctrlKey: ev.ctrlKey, metaKey: ev.metaKey }));
    if (ev.detail) box.focus({ preventScroll: true });
  }, true);
}
