// A text with places in it that variables fill (docs/blockflow.md, portal/variables.py): `만화/{title}/{3:2}권`. The field it is
// written in marks the places, and while one writes, what can be put in stands under it, each with what it holds in an example;
// with the cursor in a place, the forms it can take do. In a regular expression braces count, so a number is written {$1} there.

import { h, replace } from '/auth/static/site.js';
import { t } from './i18n';

/** What can be put into a text: its name as it stands in braces, its words, and what it holds in an example. */
export interface Variable { id: string; label: string; sample?: string }
export interface Place { at: number; end: number; id: string; form: string }

const NAME = '[\\p{L}_][\\p{L}\\p{M}\\p{N}_]*', FORM = '(?::([\\p{L}\\p{N}_]+))?';
const TEXT = new RegExp(`\\{\\{|\\}\\}|\\{(${NAME}|\\d+)${FORM}\\}`, 'gu'), REGEX = new RegExp(`\\\\N\\{[^}]*\\}|\\\\[^]|\\{(\\$\\d+|${NAME})${FORM}\\}`, 'gu');

export const places = (text: string, regex = false): Place[] =>
  [...text.matchAll(regex ? REGEX : TEXT)].filter(m => m[1]).map(m => ({ at: m.index, end: m.index + m[0].length, id: m[1].replace('$', ''), form: m[2] ?? '' }));
export const placeOf = (id: string, form = '', regex = false): string => `{${regex && /^\d/.test(id) ? '$' : ''}${id}${form && `:${form}`}}`;
/** A text in which nothing is a place: a folder that is there, by its name. */
export const plainly = (text: string): string => (/\{\{|\}\}/.test(text) || places(text).length ? text.replace(/[{}]/g, c => c + c) : text);

/** A text as it reads, its places by the words of what fills them: 만화/〈제목〉. */
export function wordsOf(text: string, own: [string, string][] = [], regex = false): string {
  let out = '', end = 0;
  const plain = (x: string): string => (regex ? x : x.replace(/\{\{|\}\}/g, c => c[0]));
  for (const p of places(text, regex)) { out += plain(text.slice(end, p.at)) + `〈${own.find(o => o[0] === p.id)?.[1] ?? p.id}〉`; end = p.end; }
  return out + plain(text.slice(end));
}

/** The same text with a variable called otherwise. */
export function renamed(text: string, from: string, to: string, regex = false): string {
  let out = '', end = 0;
  for (const p of places(text, regex)) if (p.id === from) { out += text.slice(end, p.at) + placeOf(to, p.form, regex); end = p.end; }
  return out + text.slice(end);
}

/** What the brackets of a regular expression catch: 1, 2 …, and by its name one that has one. */
export function caughtBy(source: string): string[] {
  const out: string[] = [];
  let n = 0, among = false;  // `among`: in a [set] of letters
  for (let i = 0; i < source.length; i++) {
    const c = source[i];
    if (c === '\\') i++;
    else if (among) among = c !== ']';
    else if (c === '[') { among = true; if (source[i + 1] === '^') i++; if (source[i + 1] === ']') i++; }
    else if (c === '(') {
      const name = /^\(\?P<([\p{L}\p{M}\p{N}_]+)>/u.exec(source.slice(i))?.[1];
      if (name || source[i + 1] !== '?') { n++; out.push(name ?? String(n)); }
    }
  }
  return [...new Set(out)];
}

export interface Writing {
  value: string;
  label: string;
  known: () => Variable[];
  forms: [string, string][];
  /** What is written now: with each letter (`live`), or when the field is left. */
  put: (v: string) => void;
  live?: boolean;
  regex?: boolean;
  placeholder?: string;
}

export function wordsField({ value, label, known, forms, put, live = false, regex = false, placeholder }: Writing): HTMLElement {
  const line = h('div'), behind = h('div', { class: 'words-behind', 'aria-hidden': 'true' }, line), bar = h('div', { class: 'words-bar', role: 'group', 'aria-label': t('변수 넣기'), hidden: true });
  const input = h('input', { type: 'text', class: regex ? 'regex' : null, spellcheck: 'false', autocapitalize: 'off', autocomplete: 'off', value, 'aria-label': label, maxlength: 200, placeholder });
  const el = h('div', { class: `words${regex ? ' regex' : ''}` }, behind, input, bar);
  let given = value;
  const say = (): void => { if (input.value !== given) { given = input.value; put(given); } };

  /** Behind the letters, the places as marks: the same letters in the same type, not to be seen. */
  function mark(): void {
    const ids = new Set(known().map(v => v.id)), all = places(input.value, regex);
    let end = 0;
    replace(line, all.map(p => { const out = [input.value.slice(end, p.at), h('mark', { class: ids.has(p.id) ? null : 'none' }, input.value.slice(p.at, p.end))]; end = p.end; return out; }), input.value.slice(end));
    follow();
  }
  const follow = (): void => { line.style.transform = `translateX(${-input.scrollLeft}px)`; };

  function insert(text: string, from = input.selectionStart ?? input.value.length, to = input.selectionEnd ?? input.value.length): void {
    input.setRangeText(text, from, to, 'end');
    input.focus();
    mark(); say(); offer();
  }
  function offer(): void {
    const all = known(), at = input.selectionStart ?? 0, p = places(input.value, regex).find(x => x.at < at && at <= x.end), v = p && all.find(x => x.id === p.id);
    replace(bar,
      p && v && h('div', { class: 'words-forms' }, h('span', { class: 'small muted' }, t('{name} 을(를) 넣는 꼴', { name: v.label })),
        forms.map(([id, words]) => h('button', { type: 'button', class: 'chip', tabindex: -1, 'aria-pressed': String(p.form === id), onclick: () => insert(placeOf(p.id, id, regex), p.at, p.end) }, words))),
      h('div', { class: 'words-known' }, h('span', { class: 'small muted' }, t('변수 넣기')),
        all.map(x => h('button', { type: 'button', class: 'chip', tabindex: -1, 'data-variable': x.id, onclick: () => insert(placeOf(x.id, '', regex)) }, x.label, !!x.sample && h('span', { class: 'muted small' }, x.sample.length > 18 ? `${x.sample.slice(0, 17)}…` : x.sample)))));
    bar.hidden = !all.length;
    bar.style.left = '0px';
    const r = bar.getBoundingClientRect(), over = r.right - (document.documentElement.clientWidth - 8);
    if (over > 0) bar.style.left = `${-Math.min(over, r.left - 8)}px`;  // it is wider than a narrow field, and stays in the window
  }
  input.addEventListener('input', () => { mark(); offer(); if (live) say(); });
  input.addEventListener('change', say);
  input.addEventListener('scroll', follow);
  input.addEventListener('focus', offer);
  for (const what of ['keyup', 'click']) input.addEventListener(what, () => { follow(); if (!bar.hidden) offer(); });
  bar.addEventListener('pointerdown', ev => { if ((ev.target as Element).closest('button')) ev.preventDefault(); });  // the cursor stays where it is
  el.addEventListener('focusout', ev => { if (!el.contains(ev.relatedTarget as Node | null)) bar.hidden = true; });
  // Tab goes on to the next field; the arrow down goes into what is offered, the arrows about in it, Escape out of it
  el.addEventListener('keydown', ev => {
    if (bar.hidden) return;
    const all = [...bar.querySelectorAll('button')], at = all.indexOf(document.activeElement as HTMLButtonElement), step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[ev.key];
    if (ev.key === 'Escape') { input.focus(); bar.hidden = true; }
    else if (at >= 0 && step) (all[at + step] ?? input).focus();
    else if (at < 0 && ev.key === 'ArrowDown') bar.querySelector<HTMLButtonElement>('[data-variable]')?.focus();
    else return;
    ev.preventDefault(); ev.stopPropagation();
  });
  mark();
  return el;
}
