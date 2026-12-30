// How the pictures are to look (fine.ts), as a sheet over them: what is chosen shows at once, on this device alone, and holds for
// the pictures seen after this one until it is taken back. The network is offered where the device can work it out. What is for
// scanned pages stands folded at the foot.

import { act, button, choice, flash, h, help, replace, toggle } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { MAPS, PLAIN, can as canDraw, colours, glass, isPlain, keep, kept } from './fine';
import type { Fine, Glass, Said, Shown } from './fine';
import { can as canEnlarge } from './finer';
import { t } from './i18n';

export interface Fined {
  /** The sheet, hidden until it is asked for. */
  el: HTMLElement;
  show(on: boolean): void;
  shown(): boolean;
  /** The pictures moved, or are others. */
  again(ms?: number): void;
  off(): void;
}

/** Over `over`, what `shown` names is seen as the person set it. `what`: for what the choice is kept; `now`: the picture a file is made of. */
export function fined(over: HTMLElement, what: string, shown: () => Shown[], now: () => { img: HTMLImageElement; name: string } | null, turned: (on: boolean) => void = () => undefined): Fined {
  let fine = kept(what), pane: Glass | null = null, larger = false;
  const el = h('div', { class: 'room-sheet fine-sheet', hidden: true, role: 'group', 'aria-label': t('보기 다듬기') }), state = h('p', { class: 'small muted', role: 'status' }), as = h('div', { class: 'fine-as' });
  const say = ({ left, wrong }: Said): void => { state.textContent = wrong ? t('이 기기에서 AI 로 그리지 못했습니다. 다른 방법으로 보입니다.') : left ? t('이 기기가 그리는 중… 남은 조각 {n}', { n: left }) : ''; };
  function wear(): void {
    if (isPlain(fine)) { pane?.off(); pane = null; state.textContent = ''; return; }
    pane ??= glass(over, shown, say);
    pane?.wear(fine);
  }
  function set(change: Partial<Fine>, again = false): void { fine = { ...fine, ...change }; keep(what, fine); wear(); if (again) draw(); else drawFoot(); }

  const slide = (key: 'light' | 'deep' | 'contrast' | 'colour' | 'warm' | 'sharp' | 'paper' | 'clean', label: string, from: number): HTMLElement => {
    const said = h('output', null), at = h('input', { type: 'range', min: from, max: 1, step: .02, value: fine[key], 'aria-label': label });
    const tell = (): void => { said.textContent = String(Math.round(100 * Number(at.value))); at.style.setProperty('--from', `${100 * (0 - from) / (1 - from)}%`); };
    at.addEventListener('input', () => { if (from < 0 && Math.abs(Number(at.value)) < .05) at.value = '0'; tell(); set({ [key]: Number(at.value) }); });
    at.addEventListener('dblclick', () => { at.value = String(PLAIN[key]); tell(); set({ [key]: PLAIN[key] }); });
    tell();
    return h('label', { class: 'fine-slide' }, h('span', null, label), at, said);
  };
  function maps(): Child {
    const words: Record<string, string> = { gray: t('흑백'), negative: t('반전'), viridis: 'viridis', magma: 'magma', inferno: 'inferno', cividis: 'cividis', turbo: 'turbo', ice: t('얼음') };
    const one = (id: string, label: string): HTMLElement => { const b = h('button', { type: 'button', class: 'fine-map', 'aria-pressed': String(fine.map === id), title: label, 'aria-label': label, onclick: () => set({ map: id }, true) }); if (id) b.style.backgroundImage = `linear-gradient(90deg, ${colours(id).join()})`; else b.append(t('없음')); return b; };
    return [h('div', { class: 'fine-maps', role: 'group', 'aria-label': t('컬러맵') }, one('', t('컬러맵 없음')), Object.keys(MAPS).map(id => one(id, words[id] ?? id))),
      fine.map && choice([['l', t('밝기')], ['r', 'R'], ['g', 'G'], ['b', 'B']], fine.of, v => set({ of: v as Fine['of'] }), { 'data-row': 'fine-of', 'aria-label': t('무엇을 색으로') })];
  }
  /** What stands at the foot whatever else is drawn: the way back, the picture as it is, and a file of it. */
  function drawFoot(): void {
    const plain = isPlain(fine), hold = h('button', { type: 'button', class: 'secondary', disabled: plain }, t('원본 보기 (누르는 동안)'));
    const bare = (on: boolean) => (): void => pane?.bare(on);
    for (const e of ['pointerdown', 'keydown']) hold.addEventListener(e, bare(true));
    for (const e of ['pointerup', 'pointerleave', 'pointercancel', 'keyup', 'blur']) hold.addEventListener(e, bare(false));
    if (as.contains(document.activeElement)) return;
    replace(as, hold, button(t('모두 기본값으로'), () => { fine = { ...PLAIN }; keep(what, fine); wear(); draw(); }, 'secondary'),
      button(t('이 모습을 파일로'), async () => {
        const it = now();
        if (!it) return;
        pane ??= glass(over, shown, say);
        const large = ['photo', 'drawing'].includes(fine.way), made = await pane!.file(it.img, large ? 4 : 1), a = h('a', { href: URL.createObjectURL(made), download: `${it.name.replace(/\.[^.]*$/, '')}${large ? ' ×4' : ''}.png` });
        a.click();
        window.setTimeout(() => URL.revokeObjectURL(a.href), 60000);
        flash('ok', t('PNG 로 내려받습니다. 저장소의 파일은 그대로입니다.'));
      }, 'link'));
    (as.children[1] as HTMLButtonElement).disabled = plain;
  }
  function draw(): void {
    const folded = el.querySelector<HTMLDetailsElement>('.fine-more')?.open || fine.paper > 0 || !!fine.night;
    replace(el, h('div', { class: 'fine-head' }, h('b', null, t('보기 다듬기')), help(t('이 기기의 그래픽이 화면에 보이는 것만 다듬습니다. 파일은 바뀌지 않고 사이트로 보내는 것도 없습니다. 다음 그림에도 이대로 보입니다.')), h('button', { type: 'button', class: 'fine-shut', 'aria-label': t('닫기'), onclick: () => show(false) }, '×')),
      h('label', { class: 'fine-way' }, h('span', null, t('키우고 줄이기')), h('select', { onchange: (ev: Event) => set({ way: (ev.target as HTMLSelectElement).value as Fine['way'] }, true) },
        ([['', t('브라우저대로')], ['near', t('최근접 (점 그대로)')], ['linear', t('쌍선형')], ['cubic', t('바이큐빅')], ['lanczos', t('란초스')], ...(larger ? [['photo', t('AI: 사진')], ['drawing', t('AI: 그림·만화')]] : [])] as [string, string][]).map(([v, words]) => h('option', { value: v, selected: v === fine.way }, words)))),
      ['photo', 'drawing'].includes(fine.way) && h('p', { class: 'small muted' }, t('원본보다 크게 볼 때 작은 신경망(Real-ESRGAN)이 없는 결을 그려 넣습니다. 그럴듯한 것이지 찍힌 것은 아닙니다.')),
      fine.way === 'photo' && slide('clean', t('잡음 지우기'), 0), state,
      slide('light', t('밝기'), -1), slide('deep', t('어두운 곳'), -1), slide('contrast', t('대비'), -1), slide('colour', t('색'), -1), slide('warm', t('온도'), -1), slide('sharp', t('선명도'), 0),
      toggle(t('가장 어두운 곳부터 밝은 곳까지 펴기'), fine.level, async on => set({ level: on })),
      h('div', { class: 'fine-row' }, h('span', null, t('컬러맵')), maps()),
      h('details', { class: 'fine-more', open: folded }, h('summary', null, t('스캔한 책')), slide('paper', t('종이 하얗게'), 0),
        h('div', { class: 'fine-row' }, h('span', null, t('밤에 읽기')), choice([['', t('끔')], ['warm', t('따뜻하게')], ['dark', t('어둡게')]], fine.night, v => set({ night: v as Fine['night'] }), { 'data-row': 'fine-night' }))), as);
    drawFoot();
  }
  function show(on: boolean): void {
    el.hidden = !on;
    turned(on);
    if (!on) return;
    draw();
    if (!canDraw()) { replace(el, h('div', { class: 'fine-head' }, h('b', null, t('보기 다듬기')), h('button', { type: 'button', class: 'fine-shut', 'aria-label': t('닫기'), onclick: () => show(false) }, '×')), h('p', { class: 'small muted' }, t('이 브라우저는 그래픽(WebGL 2)을 쓰지 못해 다듬을 수 없습니다.'))); return; }
    if (!larger) void act(null, async () => { if (await canEnlarge()) { larger = true; if (!el.hidden) draw(); } });
  }
  wear();
  return { el, show, shown: () => !el.hidden, again: ms => pane?.again(ms), off: () => { pane?.off(); pane = null; } };
}
