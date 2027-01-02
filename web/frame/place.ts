// Where one was (docs/frame.md §1.7 R37). Each step of the window's history keeps how far its page was scrolled, and what the page says
// of itself besides (how far a list in it is, what was looked for in it, how much of it had been fetched), so that the way back — and a
// reload — leads to where one stood, not to the top of a page that looks like it. It lives as long as the tab.

type Said = Record<string, string | number>;
const KEY = 'site.stood', PAGE = 'page', STEPS = 50, HOLD = 4000;  // HOLD: ms a page that is come back to is held where it was while it fills
let steps = new Map<number, Said>(), last: Said = {}, here = 0;
try { const d = JSON.parse(sessionStorage.getItem(KEY) ?? '{}'); steps = new Map(d.steps ?? []); last = d.last ?? {}; } catch { /* storage may be off: as long as the document then */ }
const asked = new Map<string, () => string | number | null>();
let letGo = (): void => undefined, stands = false;  // `stands`: a page is drawn. While another is on its way there is nothing to be kept of this step

/** What a page has kept of itself when it is left, under a name of its own; `now` is asked for it then. It holds for as long as the page does. */
export function keeps(name: string, now: () => string | number | null): void { asked.set(name, now); }
/** What the page said under that name when it was left, where one has come back to it; null on a visit that is a new one. */
export const stood = (name: string): string | number | null => steps.get(here)?.[name] ?? null;
/** And what it was the last time it was said in this tab, whichever visit that was. */
export const lately = (name: string): string | number | null => last[name] ?? null;
/** The page goes to a place of its own on this visit: it is not brought back to where it was scrolled. */
export function goesItself(): void { letGo(); const was = steps.get(here); if (was) delete was[PAGE]; }

function note(): void {
  if (!stands) return;
  const said: Said = {};
  for (const [k, now] of asked) { const x = now(); if (x !== null) said[k] = x; }
  last = { ...last, ...said };
  steps.delete(here);
  steps.set(here, { ...said, [PAGE]: Math.round(window.scrollY) });
  for (const k of steps.keys()) { if (steps.size <= STEPS) break; steps.delete(k); }
  try { sessionStorage.setItem(KEY, JSON.stringify({ steps: [...steps], last })); } catch { /* as above */ }
}
const next = (): number => Math.max(Date.now(), here + 1);

/** To another address of the site: a new step, and the one that is left keeps where it stood. The page is drawn by who asks. */
export function step(to: string): void {
  note();
  if (new URL(to, location.href).href === location.href) { steps.delete(here); return; }  // the same page once more: as if it were new
  history.replaceState({ ...history.state, step: here }, '');
  here = next();
  history.pushState({ step: here }, '', to);
}
/** The shell's: the window went to another step by itself (back, on), or was just opened. `back`: the page that is left is still there. */
export function landed(back = false): void {
  if (back) note();
  here = history.state?.step ?? next();
  if (history.state?.step !== here) history.replaceState({ ...history.state, step: here }, '');
}
/** The shell's: one stays after all. */
export function stays(at: string): void { here = next(); history.pushState({ step: here }, '', at); }
/** The shell's: a page is left; what it kept of itself was said. */
export function leaves(): void { letGo(); asked.clear(); stands = false; }
/** The shell's, once a page is drawn: back to where it was, held there while it fills, unless the person moves it. False on a new visit. */
export function returned(): boolean {
  letGo();
  stands = true;
  const y = stood(PAGE);
  if (typeof y !== 'number') return false;
  const over = new AbortController(), put = (): void => { if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y); }, size = new ResizeObserver(put), end = window.setTimeout(() => letGo(), HOLD);
  letGo = () => { over.abort(); size.disconnect(); window.clearTimeout(end); letGo = () => undefined; };
  size.observe(document.body);
  for (const what of ['wheel', 'touchstart', 'pointerdown', 'keydown']) window.addEventListener(what, () => letGo(), { signal: over.signal, passive: true, capture: true });
  put();
  return true;
}
window.addEventListener('pagehide', () => note());
