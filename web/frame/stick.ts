// A bar of a page that sticks at the top of the window under the header (docs/frame.md §1.7 R41). The bars stack, each
// under the ones above it in the page, and what sticks below them — a list's day heads (R38), a list beside a text — learns
// their height as --stuck. One table of layers says which lies over which (theme.css --layer-*).

const bars = new Set<HTMLElement>();
let asked = 0;
const sized = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => later()) : null;

/** Make `bar` stick under the header and the bars above it; it is dropped by itself once it is no longer in the page. */
export function stick(bar: HTMLElement): HTMLElement {
  bar.classList.add('stuck');
  bars.add(bar);
  sized?.observe(bar);
  const top = document.querySelector<HTMLElement>('body > header');
  if (top) sized?.observe(top);
  later();
  return bar;
}

function later(): void {
  if (!asked) asked = requestAnimationFrame(lay);
}

function lay(): void {
  asked = 0;
  const root = document.documentElement, head = parseFloat(getComputedStyle(root).getPropertyValue('--head-h')) || 0;
  const on = [...bars].filter(b => b.isConnected || (bars.delete(b), sized?.unobserve(b), false))
    .sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  let at = head;
  for (const b of on) {
    b.style.removeProperty('top');
    if (b.hidden || getComputedStyle(b).position !== 'sticky') continue;  // one that goes with the page on a narrow window
    b.style.top = `${at}px`;
    at += Math.round(b.getBoundingClientRect().height);
  }
  if (at > head) root.style.setProperty('--stuck', `${at}px`);
  else root.style.removeProperty('--stuck');
}

if (typeof window !== 'undefined') window.addEventListener('resize', later, { passive: true });
