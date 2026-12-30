// Who sits in the review panel's expert seat (src/refhandbook/review.py; handbook-entry-graph U72, U71): a chat seat, at no
// charge (the default), or a model on one of the person's own keys with a cost limit they set. Lent to the site's settings
// page, which knows no app: the frame asks each for its `settings` (web/frame/others.ts settingsLent, docs/frame.md §1.9).

import { act, agents, button, choice, empty, flash, h, help, link, replace, section, select } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from './i18n';
import { providerName } from './grant';
import { keyRef } from './lib/refs';

/** The section, or null where the connector is not this person's (no account of theirs answers). */
export async function settings(): Promise<HTMLElement | null> {
  let now: Json, keys: Json[];
  try {
    [now, keys] = await Promise.all([agents.get('/review'), agents.get('/keys') as Promise<Json[]>]);
  } catch {
    return null;
  }
  const body = h('div', { class: 'review-setting' });
  const host = section({ name: t('리뷰 패널의 전문가 자리'), about: t('모델이 사용자의 말로 적은 것 가운데 일부를 다른 대화들이 검토합니다. 정 둘과 반 둘이 답한 뒤 전문가가 결정합니다.') }, body);
  const keep = async (c: Json, b: HTMLButtonElement | null = null) => {
    const saved = await act(b, () => agents.put('/review', c));
    if (saved) { draw(saved); flash('ok', t('저장했습니다.')); }
  };
  const draw = (c: Json, mode: string = c.mode): void => {
    const row = h('div', { class: 'value' }, h('span', { class: 'label' }, t('전문가')),
      choice([['chat', t('챗 자리 (기본)')], ['model', t('내 키의 모델')]], mode, v => {
        if (v === 'chat') void keep({ mode: 'chat' });
        else draw(c, 'model');
      }, { 'aria-label': t('전문가'), 'data-row': 'review-expert' }),
      help(t('챗 자리: 다른 대화가 맡고, 요금이 들지 않습니다. 내 키의 모델: 고른 키와 모델로 한 번 실행됩니다. 무료 등급의 키는 보낸 내용을 제공자가 학습에 쓸 수 있고, Custom 키(사이트의 추론서버 같은)는 가격이 없어 비용을 0 으로 셉니다.')));
    const usable = keys.filter(k => k.status !== 'bad');
    if (mode === 'chat') {
      replace(body, row, c.key_gone && empty(t('고른 키 {key} 가 지워져 다른 대화가 맡습니다.', { key: c.key })));
      return;
    }
    if (!usable.length) {
      replace(body, row, empty(t('쓸 수 있는 키가 없습니다.')), h('p', { class: 'actions' }, link('/agents/keys', t('API 키 등록'))));
      return;
    }
    let key = (usable.find(k => k.ref === c.key) ?? usable[0]).ref, model = c.model ?? '';
    const modelPick = h('span'), seeKey = h('span');
    const pickModel = () => {
      const k = usable.find(x => x.ref === key)!;
      const names = k.models as string[];
      if (!names.includes(model)) model = names[0] ?? '';
      replace(modelPick, names.length
        ? select('review-model', names.map(m => [m, m]), model, async v => { model = v; })
        : h('input', { id: 'review-model', name: 'review-model', value: model, required: true,
                       oninput: (e: Event) => { model = (e.target as HTMLInputElement).value.trim(); } }));
      for (const s of modelPick.querySelectorAll('select')) s.id = s.name;
      replace(seeKey, keyRef(key, t('키 보기')));
    };
    const pickKey = select('review-key', usable.map(k => [k.ref, `${k.ref} · ${providerName(k.provider)}`]), key, async v => { key = v; pickModel(); });
    pickKey.id = pickKey.name;
    pickModel();
    const cost = h('input', { id: 'review-cost', name: 'max_cost', type: 'number', min: '0', max: '1000', step: '0.01', required: true,
                              inputmode: 'decimal', value: c.mode === 'model' ? String(c.max_cost) : '' });
    replace(body, row,
      h('div', { class: 'value' }, h('label', { for: 'review-key' }, t('키')), pickKey, seeKey),
      h('div', { class: 'value' }, h('label', { for: 'review-model' }, t('모델')), modelPick, h('span')),
      h('div', { class: 'value' }, h('label', { for: 'review-cost' }, t('비용 한도'), ' ', h('span', { class: 'muted small' }, t('USD, 0: 세기만'))),
        h('div', { class: 'inline-field' }, cost), h('span')),
      h('div', { class: 'actions' }, button(t('저장'), async b => {
        if (cost.value.trim() === '') { flash('error', t('비용 한도를 적어 주세요 (0: 세기만 합니다).')); cost.focus(); return; }
        await keep({ mode: 'model', key, model, max_cost: Number(cost.value) }, b);
      })));
  };
  draw(now);
  return host;
}
