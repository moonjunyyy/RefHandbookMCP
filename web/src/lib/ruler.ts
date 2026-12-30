// How many columns the main page has in this window: asked of the grid's columns with nothing in them (parts.css), since a cell
// wider than the grid makes columns of its own, and the grid itself cannot say how many the window gives it. The settings ask it
// too, to say where the window has room for fewer than were chosen (docs/frame.md §4).

import { h } from '/auth/static/site.js';

export interface Ruler { el: HTMLElement; columns(): number }
/** It stands in the page's own column, as the grid does: it is as wide as that. */
export function ruler(): Ruler {
  const el = h('div', { class: 'widgets-ruler', 'aria-hidden': 'true' });
  return { el, columns: () => getComputedStyle(el).gridTemplateColumns.split(' ').filter(s => s.endsWith('px')).length || 1 };
}
