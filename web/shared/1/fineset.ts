// How the pictures are to look (fine.ts), as a sheet over them: what is chosen shows at once, on this device alone, and holds for
// the pictures seen after this one until it is taken back. The networks are offered where the device can work them out, each with what it is
// for. What is for scanned pages, and how the networks go about it, stands folded.

import { act, button, choice, flash, h, help, replace, toggle } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { MAPS, PLAIN, WAYS, can as canDraw, colours, device, glass, isPlain, keep, keepDevice, kept } from './fine';
import type { Coming, Device, Fine, Glass, Said, Shown } from './fine';
import { nets as networks, ways } from './finer';
import type { Net, Way } from './finer';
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

/** What each network (larger.json) is called here, and what it is for. One that is not named here goes by its makers' name. */
const SAYS = (): Record<string, [string, string]> => ({
  photo: [t('사진 · 또렷하게'), t('잡음과 압축 자국을 지우고 윤곽을 세웁니다. 많이 바뀝니다.')],
  'photo-near': [t('사진 · 원본에 가깝게'), t('압축 자국만 걷어 냅니다. 흐린 배경은 흐린 채로 둡니다.')],
  'photo-clean': [t('사진 · 잔결까지'), t('압축 자국이 없는 깨끗한 사진에 맞습니다. 자국이 있으면 그것도 또렷해집니다.')],
  'photo-strong': [t('사진 · 결을 강하게'), t('흐리고 뭉개진 사진에 결을 그려 넣습니다. 지어내는 것이 가장 많습니다.')],
  drawing: [t('그림 · 선을 매끈하게'), t('선을 다시 긋고 면을 고르게 합니다. 많이 바뀝니다.')],
  'drawing-pressed': [t('그림 · 압축 자국 지우기'), t('JPEG 으로 뭉개진 만화와 그림에 맞습니다.')],
  'drawing-near': [t('그림 · 원본에 가깝게'), t('깨끗한 그림을 달리 만들지 않고 키웁니다. 그림 가운데 가장 느립니다.')],
  'drawing-light': [t('그림 · 가볍게'), t('원본에 가깝고 가장 빠릅니다. 휴대전화에 맞습니다.')],
  'drawing-sharp': [t('그림 · 가볍고 또렷하게'), t('빠르고, 번진 선을 조입니다.')],
});
const WAY: Record<Way, string> = { gpu: 'WebGPU', gl: 'WebGL 2' };

/** Over `over`, what `shown` names is seen as the person set it. `what`: for what the choice is kept; `now`: the picture a file is made of;
 * `next`: what is likely to be looked at after it. */
export function fined(over: HTMLElement, what: string, shown: () => Shown[], now: () => { img: HTMLImageElement; name: string } | null, turned: (on: boolean) => void = () => undefined, next: () => Coming[] = () => []): Fined {
  let fine = kept(what), how = device(), pane: Glass | null = null, nets: Net[] = [], there: Way[] = [];
  const el = h('div', { class: 'room-sheet fine-sheet', hidden: true, role: 'group', 'aria-label': t('보기 다듬기') }), state = h('p', { class: 'small muted', role: 'status' }), pace = h('p', { class: 'small muted' }), as = h('div', { class: 'fine-as' });
  const say = ({ left, wrong, pace: at }: Said): void => { pace.textContent = at ? t('조각 하나에 {ms} ms · {way}', { ms: Math.round(at.ms), way: WAY[at.way] }) : ''; state.textContent = wrong ? t('이 기기에서 AI 로 그리지 못했습니다. 다른 방법으로 보입니다.') : left ? t('이 기기가 그리는 중… 남은 조각 {n}', { n: left }) : ''; };
  function wear(): void {
    if (isPlain(fine)) { pane?.off(); pane = null; state.textContent = ''; return; }
    pane ??= glass(over, shown, say, next);
    pane?.wear(fine, how);
  }
  function set(change: Partial<Fine>, again = false): void { fine = { ...fine, ...change }; keep(what, fine); wear(); if (again) draw(); else drawFoot(); }

  const slide = (key: 'light' | 'deep' | 'contrast' | 'colour' | 'warm' | 'sharp' | 'paper' | 'clean' | 'much', label: string, from: number): HTMLElement => {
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
  const net = (): Net | undefined => nets.find(n => n.id === fine.way);
  function setDevice(change: Partial<Device>): void { how = { ...how, ...change }; keepDevice(how); wear(); }
  /** Of the network that is chosen: what it is for and whose it is, how strong, and how it goes about it. */
  function ofNet(open: boolean): Child {
    const it = net();
    if (!it) return null;
    return [h('p', { class: 'small muted' }, SAYS()[it.id]?.[1], ' ', t('원본의 {n}배까지 그립니다. 없던 결은 그럴듯한 것이지 찍힌 것이 아닙니다.', { n: it.scale })),
      slide('much', t('세기'), 0), it.files.length > 1 && slide('clean', t('잡음 지우기'), 0), state,
      h('details', { class: 'fine-more', 'data-row': 'fine-net', open }, h('summary', null, t('AI 세부설정')),
        h('div', { class: 'fine-with' }, toggle(t('원본보다 작게 볼 때도 쓰기'), fine.always, async on => set({ always: on })), help(t('큰 사진의 잡음이나 압축 자국을 지우려면 켭니다. 그릴 조각이 많아 오래 걸립니다.'))),
        h('div', { class: 'fine-with' }, toggle(t('다음 것을 미리 그리기'), how.ahead, async on => setDevice({ ahead: on })), help(t('보이는 것을 다 그린 뒤 다음 쪽이나 사진을 그려 두어, 넘기면 바로 보입니다.'))),
        there.length > 1 && h('div', { class: 'fine-row' }, h('span', null, t('그래픽을 쓰는 길')), choice([['', t('빠른 쪽')], ['gpu', WAY.gpu], ['gl', WAY.gl]], how.by, v => setDevice({ by: v as Device['by'] }), { 'data-row': 'fine-by' })),
        pace, h('p', { class: 'small muted' }, h('a', { href: it.home, target: '_blank', rel: 'noopener' }, it.name), ` · ${it.by} · `, h('a', { href: '/apps/site/shared/1/assets/larger.LICENSE.txt', target: '_blank' }, it.licence), ` · ${(it.bytes / 1e6).toFixed(1)} MB`))];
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
        const by = net()?.scale ?? 1, made = await pane!.file(it.img, by), a = h('a', { href: URL.createObjectURL(made), download: `${it.name.replace(/\.[^.]*$/, '')}${by > 1 ? ` x${by}` : ''}.png` });
        a.click();
        window.setTimeout(() => URL.revokeObjectURL(a.href), 60000);
        flash('ok', t('PNG 로 내려받습니다. 저장소의 파일은 그대로입니다.'));
      }, 'link'));
    (as.children[1] as HTMLButtonElement).disabled = plain;
  }
  function draw(): void {
    const open = (row: string): boolean => !!el.querySelector<HTMLDetailsElement>(`.fine-more[data-row="${row}"]`)?.open, folded = open('fine-scan') || fine.paper > 0 || !!fine.night, says = SAYS();
    const option = ([v, words]: [string, string]): HTMLElement => h('option', { value: v, selected: v === fine.way }, words);
    const plainly: [string, string][] = [['', t('브라우저대로')], ['near', t('최근접 (점 그대로)')], ['linear', t('쌍선형')], ['cubic', t('바이큐빅')], ['lanczos', t('란초스')]];
    replace(el, h('div', { class: 'fine-head' }, h('b', null, t('보기 다듬기')), help(t('이 기기의 그래픽이 화면에 보이는 것만 다듬습니다. 파일은 바뀌지 않고 사이트로 보내는 것도 없습니다. 다음 그림에도 이대로 보입니다.')), h('button', { type: 'button', class: 'fine-shut', 'aria-label': t('닫기'), onclick: () => show(false) }, '×')),
      h('label', { class: 'fine-way' }, h('span', null, t('키우고 줄이기')), h('select', { onchange: (ev: Event) => set({ way: (ev.target as HTMLSelectElement).value as Fine['way'] }, true) },
        nets.length ? [h('optgroup', { label: t('보통') }, plainly.map(option)), h('optgroup', { label: 'AI' }, nets.map(n => option([n.id, says[n.id]?.[0] ?? n.name])))] : plainly.map(option))),
      ofNet(open('fine-net')),
      slide('light', t('밝기'), -1), slide('deep', t('어두운 곳'), -1), slide('contrast', t('대비'), -1), slide('colour', t('색'), -1), slide('warm', t('온도'), -1), slide('sharp', t('선명도'), 0),
      toggle(t('가장 어두운 곳부터 밝은 곳까지 펴기'), fine.level, async on => set({ level: on })),
      h('div', { class: 'fine-row' }, h('span', null, t('컬러맵')), maps()),
      h('details', { class: 'fine-more', 'data-row': 'fine-scan', open: folded }, h('summary', null, t('스캔한 책')), slide('paper', t('종이 하얗게'), 0),
        h('div', { class: 'fine-row' }, h('span', null, t('밤에 읽기')), choice([['', t('끔')], ['warm', t('따뜻하게')], ['dark', t('어둡게')]], fine.night, v => set({ night: v as Fine['night'] }), { 'data-row': 'fine-night' }))), as);
    drawFoot();
  }
  function show(on: boolean): void {
    el.hidden = !on;
    turned(on);
    if (!on) return;
    draw();
    if (!canDraw()) { replace(el, h('div', { class: 'fine-head' }, h('b', null, t('보기 다듬기')), h('button', { type: 'button', class: 'fine-shut', 'aria-label': t('닫기'), onclick: () => show(false) }, '×')), h('p', { class: 'small muted' }, t('이 브라우저는 그래픽(WebGL 2)을 쓰지 못해 다듬을 수 없습니다.'))); return; }
    if (!nets.length) void act(null, async () => {
      const [all, by] = await Promise.all([networks(), ways()]);
      if (!by.length || !all.length) return;
      nets = all; there = by;
      if (!WAYS.includes(fine.way) && !net()) set({ way: '' });  // one the site has no more
      if (!el.hidden) draw();
    });
  }
  wear();
  return { el, show, shown: () => !el.hidden, again: ms => pane?.again(ms), off: () => { pane?.off(); pane = null; } };
}
