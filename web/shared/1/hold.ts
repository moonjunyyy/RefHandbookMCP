// A picture (or a few beside each other) held in a window as large as it: brought closer by two fingers, the wheel or a
// double press, moved about, swept to the next. What shows one picture at a time (whole.ts) and what reads a book
// (reader.ts) are held by the same hand.

export interface Hold {
  /** As large as it fits, and at its beginning (`end`: at its end, where it is higher than the window). */
  fit(end?: boolean): void;
  /** Closer or further by the keys: about the middle. */
  closer(by: number): void;
  /** One window further up or down in what is higher than the window: false when there is nothing more that way. */
  scroll(by: number): boolean;
  /** Where it is after the window became another. */
  put(): void;
  /** Whether it is held closer than it fits. */
  near(): boolean;
  off(): void;
}
export interface Hands {
  /** A step on: 1 to what is on the right, -1 to what is on the left. False: there is none, and it goes back where it was. */
  side(by: 1 | -1): boolean;
  /** A step on, by the wheel: 1 further, -1 back. */
  step(by: 1 | -1): void;
  /** Swept down, off the window. */
  drop(): void;
  /** Pressed once, at this place. */
  press(x: number): void;
  /** Whether two presses here look closer: a press waits a moment there for the second. */
  twice?(x: number): boolean;
  /** It is somewhere else now, or glides there for so many ms. */
  moved?(ms: number): void;
}

const CLOSER = 2.5, CLOSEST = 12, SWEEP = 48;

export function hold(stage: HTMLElement, what: HTMLElement, hands: Hands): Hold {
  let scale = 1, x = 0, y = 0;
  const wide = (): number => what.offsetWidth * scale - stage.clientWidth, high = (): number => what.offsetHeight * scale - stage.clientHeight;  // how much of it is out of the window

  /** Where it is: never off its own edge. */
  function put(smooth = false): void {
    const over = (more: number, v: number): number => (more <= 1 ? 0 : Math.max(-more / 2, Math.min(more / 2, v)));
    x = over(wide(), x); y = over(high(), y);
    what.style.transition = smooth ? 'transform .18s' : '';
    what.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
    stage.classList.toggle('closer', wide() > 1 || high() > 1);
    hands.moved?.(smooth ? 200 : 0);
  }
  /** Closer or further, what is under (cx, cy) staying there. */
  function zoom(to: number, cx: number, cy: number, smooth = false): void {
    const r = stage.getBoundingClientRect(), px = cx - r.left - r.width / 2, py = cy - r.top - r.height / 2, now = Math.min(CLOSEST, Math.max(1, to));
    x = px - (px - x) * now / scale; y = py - (py - y) * now / scale; scale = now;
    put(smooth);
  }
  function fit(end = false): void { scale = 1; x = 0; y = (end ? -1 : 1) * Math.max(0, high()) / 2; put(); }
  function scroll(by: number): boolean {
    const most = Math.max(0, high()) / 2;
    if (by > 0 ? y <= -most + 1 : y >= most - 1) return false;
    y -= by * stage.clientHeight * .85;
    put(true);
    return true;
  }

  const ends = new AbortController(), on = <K extends keyof HTMLElementEventMap>(name: K, run: (ev: HTMLElementEventMap[K]) => void, o: AddEventListenerOptions = {}): void => stage.addEventListener(name, run, { ...o, signal: ends.signal });
  let turned = 0;  // a wheel's one turn is one step, however many events it makes
  on('wheel', ev => {
    ev.preventDefault();
    if (ev.ctrlKey || ev.metaKey || scale > 1) { zoom(scale * Math.exp(-ev.deltaY / 300), ev.clientX, ev.clientY); return; }
    const by = ev.deltaY + ev.deltaX, most = high() / 2;
    if (most > .5 && Math.abs(ev.deltaY) > Math.abs(ev.deltaX) && (by > 0 ? y > -most + 1 : y < most - 1)) { y -= ev.deltaMode ? ev.deltaY * 20 : ev.deltaY; turned = Date.now(); put(); return; }
    if (Date.now() - turned < 220 || Math.abs(ev.deltaY) + Math.abs(ev.deltaX) < 8) return;
    turned = Date.now();
    hands.step(by > 0 ? 1 : -1);
  }, { passive: false });

  // one pointer moves the picture, or sweeps to the next; two bring it closer; a press is the page's, two presses look closer
  const down = new Map<number, { x: number; y: number }>();
  let from = { x: 0, y: 0 }, apart = 0, moved = false, pressed = 0, last = 0;
  on('pointerdown', ev => {
    if (ev.button || (ev.target as Element).closest('button, a')) return;
    stage.setPointerCapture(ev.pointerId);
    down.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (down.size === 1) { from = { x: ev.clientX, y: ev.clientY }; moved = false; }
    const [a, b] = [...down.values()];
    apart = b ? Math.hypot(a.x - b.x, a.y - b.y) : 0;
  });
  on('pointermove', ev => {
    const was = down.get(ev.pointerId);
    if (!was) return;
    down.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (Math.hypot(ev.clientX - from.x, ev.clientY - from.y) > 6) moved = true;
    const [a, b] = [...down.values()], dx = ev.clientX - was.x, dy = ev.clientY - was.y;
    if (b) { const now = Math.hypot(a.x - b.x, a.y - b.y); if (apart) zoom(scale * now / apart, (a.x + b.x) / 2, (a.y + b.y) / 2); apart = now; moved = true; }
    else if (wide() > 1 || (high() > 1 && ev.pointerType === 'mouse')) { x += dx; y += dy; put(); }
    else if (ev.pointerType !== 'mouse') {
      const far = ev.clientX - from.x, along = high() > 1 && Math.abs(ev.clientY - from.y) > Math.abs(far);  // higher than the window: up and down in it
      if (along) { y += dy; put(); } else { what.style.transform = `translate(${far}px, ${y}px)`; hands.moved?.(0); }
    }
  });
  const up = (ev: PointerEvent): void => {
    if (!down.delete(ev.pointerId) || down.size) return;
    apart = 0;
    const dx = ev.clientX - from.x, dy = ev.clientY - from.y;
    if (ev.type === 'pointercancel') { put(); return; }
    if (moved) {
      if (wide() > 1 || ev.pointerType === 'mouse') return;
      if (Math.abs(dx) > SWEEP && Math.abs(dx) > Math.abs(dy) * 1.3) { if (!hands.side(dx < 0 ? 1 : -1)) put(true); }
      else if (high() <= 1 && dy > 2 * SWEEP && dy > Math.abs(dx) * 1.3) hands.drop(); else put(true);
      return;
    }
    window.clearTimeout(pressed);
    if (!(hands.twice?.(ev.clientX) ?? true) && scale === 1) { hands.press(ev.clientX); return; }
    if (Date.now() - last < 300) { last = 0; zoom(scale > 1 ? 1 : CLOSER, ev.clientX, ev.clientY, true); return; }
    last = Date.now();
    pressed = window.setTimeout(() => hands.press(ev.clientX), 300);
  };
  on('pointerup', up);
  on('pointercancel', up);
  const resized = (): void => put();
  window.addEventListener('resize', resized, { signal: ends.signal });
  return { fit, scroll, put, closer: by => zoom(scale * by, innerWidth / 2, innerHeight / 2, true), near: () => scale > 1, off: () => { ends.abort(); window.clearTimeout(pressed); } };
}
