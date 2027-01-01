// What a photo is called in a folder where its name is taken (docs/photos.md §8): one of a few rules, each with what it makes of a
// photo there is, or a text of the person's own with the photo's variables in it. What is chosen is kept at once.

import { act, ApiError, button, flash, h, replace, section } from '/auth/static/site.js';
import { wordsField } from '/apps/site/shared/1/words.js';
import { t } from './i18n';
import { photos } from './lib';
import type { Library } from './lib';

interface Called { rule: string; example: { name: string; new: string } | null; wrong?: string }
interface Names extends Called { rules: (Called & { label: string })[]; own: [string, string][]; forms: [string, string][] }
const PAUSE = 300;  // ms of quiet before what is being written is tried

export async function names(get: () => Library): Promise<HTMLElement> {
  const { id, ro } = get(), d = await photos.get(`/${id}/names`) as Names;
  let now = d.rule, own = d.rules.some(r => r.rule === now) ? null : now, soon = 0, turn = 0;  // `own`: the person's text, while that is what is chosen
  const list = h('div', { class: 'names', role: 'radiogroup', 'aria-label': t('이름이 겹칠 때') }), written = h('div', { class: 'names-own' }), said = h('p', { class: 'small', role: 'status' });
  const made = (x: Called): HTMLElement => h('span', { class: 'small muted names-example' }, x.example && x.rule ? [x.example.name, ' → ', h('code', null, x.example.new)] : '');

  const keep = async (rule: string): Promise<void> => {
    const was = now;
    if (rule === was) return;
    await photos.patch(`/${id}`, { taken: rule });
    now = rule;
    flash('ok', t('이름이 겹칠 때의 규칙을 바꿨습니다.'), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.patch(`/${id}`, { taken: was }); now = was; own = d.rules.some(r => r.rule === was) ? null : was; draw(); }) });
  };
  const one = (label: string, on: boolean, more: HTMLElement | null, pick: () => void): HTMLElement => h('label', { class: 'names-one' }, h('input', { type: 'radio', name: 'names', checked: on, disabled: ro, onchange: pick }), h('span', null, label), more);
  function draw(): void {
    replace(list, d.rules.map(r => one(r.label, own === null && r.rule === now, made(r), () => void act(null, async () => { own = null; await keep(r.rule); draw(); }))),
      one(t('직접 쓰기'), own !== null, null, () => { own = now; draw(); written.querySelector('input')?.focus(); }));
    if (own === null) { replace(written); return; }
    const save = button(t('저장'), () => act(null, async () => { await keep(own!.trim()); save.hidden = true; }));
    save.hidden = true;
    const tried = (v: string): void => {
      own = v;
      window.clearTimeout(soon);
      soon = window.setTimeout(async () => {
        const mine = ++turn;
        try {
          const x = await photos.post(`/${id}/names`, { rule: v }) as Called;
          if (mine !== turn) return;
          said.classList.toggle('bad', !!x.wrong);
          replace(said, x.wrong ?? made(x));
          save.hidden = !!x.wrong || !v.trim() || x.rule === now;
        } catch (e) { if (!(e instanceof ApiError)) throw e; }
      }, PAUSE);
    };
    replace(written, said, h('div', { class: 'names-write' }, wordsField({ value: own, label: t('새 이름'), known: () => d.own.map(([k, label]) => ({ id: k, label })), forms: d.forms, live: true, placeholder: '{name} ({n})', put: tried }), save));  // over the field: what can be put in opens under it
    tried(own);
  }
  draw();
  return section({ name: t('이름이 겹칠 때'), about: t('옮길 폴더에 같은 이름이 있으면 옮기는 사진에 새 이름을 붙입니다. 먼저 있던 파일은 그대로입니다. 대소문자만 다른 이름도 겹친 것으로 봅니다: 사이트는 둘을 나누어 보지만, 같은 폴더를 여는 Windows 와 Mac 은 하나로 봅니다.') }, list, written);
}
