// The capability records' parts that more than one page shows (approvals, sandbox): what a kind and a state are called,
// where each record's own page is, a record's fields, what uses it, and what may be done with it.

import { api, dialog, flash, h, link, tag, when } from '/auth/static/site.js';
import type { Child, Json, MenuItem, MenuSection } from '/auth/static/site.js';
import { n_, t } from '../i18n/refhandbook';
import { policyRef } from './refs';

const channel = api('/approvals/api/v1');
const seg = encodeURIComponent;

export const KIND: Record<string, string> = { policy: n_('컨테이너'), layer: n_('기능 단위'), egress: n_('외부 접속'), script: n_('스크립트'),
  form: n_('틀'), alias: n_('별칭'), card: n_('카드'), rule: n_('규칙') };
export const STATE: Record<string, [string, string]> = { active: [n_('사용 중'), 'ok'], proposed: [n_('승인 대기'), 'warn'],
  deprecated: [n_('폐기 예정'), 'bad'], retired: [n_('은퇴'), ''] };
export const HOST = 'host';  // what a policy or a layer from before the images stands on (sandbox.py HOST)

export const kindWord = (k: string): string => (KIND[k] ? t(KIND[k]) : k);
export const stateTag = (table: Record<string, [string, string]>, s: string): HTMLElement => tag(table[s] ? t(table[s][0]) : s, table[s]?.[1] ?? '');
/** Who wrote a version: the model is Claude everywhere on these pages, and its own user is named as they are. */
export const who = (author: string): string => (author === 'model' ? 'Claude' : author);
export const written = (r: Json | null): Child => !!r && h('span', { class: 'muted small' }, `v${r.version ?? '-'} · ${who(r.changed_by ?? r.author)} · ${when(r.changed)}`);

/** Where a record is shown in full: a container and a unit on their pages of the sandbox, any other on its record. */
export const recordHref = (kind: string, name: string): string => (kind === 'policy' ? `/sandbox/containers/${seg(name)}` : kind === 'layer' ? `/sandbox/units/${seg(name)}` : historyHref(kind, name));
export const historyHref = (kind: string, name: string): string => `/approvals/records/${seg(kind)}/${seg(name)}`;
/** A unit named with its build (name@build, sys:name@build), as a link to it. */
export const unitRef = (x: string, words: Child = x): HTMLElement => link(recordHref('layer', x.split('@')[0]), words);

/** A value of a record's spec, a list joined, a switch in words; a name of another record a link to it. */
export function value(key: string, v: Json): Child {
  if (typeof v === 'boolean') return v ? t('예') : t('아니오');
  if (key === 'policy' && typeof v === 'string' && v) return policyRef(v);
  if ((key === 'layers' || key === 'parents') && Array.isArray(v) && v.length) return v.map((x, i) => [i > 0 && ' ', unitRef(String(x))]);
  if (key === 'egress' && Array.isArray(v)) return v.map((x, i) => [i > 0 && ' ', link(recordHref('egress', String(x)), String(x))]);
  if (Array.isArray(v) && v.every(x => typeof x === 'string' || typeof x === 'number')) return v.join(' ') || h('span', { class: 'muted' }, '-');
  if (v === null || v === undefined || v === '') return h('span', { class: 'muted' }, '-');
  return typeof v === 'object' ? h('code', null, JSON.stringify(v)) : String(v);
}
export const fields = (spec: Json): HTMLElement => h('dl', { class: 'kv' }, Object.keys(spec).sort().map(k => [h('dt', null, k), h('dd', null, value(k, spec[k]))]));

export const usedBy = (list: Json[]): HTMLElement => h('ul', { class: 'plain used-by' }, list.map(u => h('li', null, link(recordHref(u.kind, u.name), u.name), ' ', h('span', { class: 'muted small' }, kindWord(u.kind)))));

/** What may be done with a record, as its menu: each asks what it needs, then the page is drawn again. */
export function recordMenu(kind: string, name: string, actions: string[], redraw: (to?: string) => void): MenuSection[] {
  const send = async (body: Json): Promise<void> => {
    const d = await channel.post(`/records/${seg(kind)}/${seg(name)}`, body);
    redraw(body.new);
    flash('ok', d.said);
  };
  const ask = async (heading: string, why: string, label: string, opts: { required?: boolean; ok: string; danger?: boolean; extra?: HTMLElement; pattern?: string }): Promise<string | null> => {
    const input = h('input', { type: 'text', required: opts.required ?? false, pattern: opts.pattern, maxlength: opts.pattern ? 64 : null, autofocus: true });
    return await dialog(heading, h('div', { class: 'fields' }, h('p', null, why), h('label', null, label, input), opts.extra), { ok: opts.ok, danger: opts.danger }) ? input.value.trim() : null;
  };
  const items: Record<string, MenuItem> = {
    rename: { label: t('이름 바꾸기…'), run: async () => {
      const move = h('input', { type: 'checkbox', checked: true });
      const q = await ask(t('이름 바꾸기'), t('옛 이름은 새 이름을 가리키다 은퇴합니다'), t('새 이름'), { required: true, ok: t('바꾸기'), pattern: '[a-z0-9][a-z0-9._\\-]*',
        extra: kind === 'policy' ? h('label', { class: 'check' }, move, ' ', t('이 컨테이너를 쓰는 스크립트도 옮기기')) : undefined });
      if (q) await send({ action: 'rename', new: q, move: move.checked });
    } },
    review: { label: t('지금 점검'), detail: t('기한을 기다리지 않고'), run: () => send({ action: 'review' }) },
    deprecate: { label: t('폐기 예정으로…'), run: async () => {
      const q = await ask(t('폐기 예정으로'), t('유예 기간 동안 경고와 함께 동작합니다'), t('사유'), { required: true, ok: t('폐기 예정으로') });
      if (q) await send({ action: 'deprecate', why: q });
    } },
    restore: { label: t('복원'), detail: t('마지막으로 쓰던 버전'), run: () => send({ action: 'restore' }) },
    remove: { label: t('제거…'), danger: true, run: async () => {
      const q = await ask(t('제거'), t('바로 은퇴합니다. 이력은 남고 복원할 수 있습니다'), t('사유 (선택)'), { ok: t('제거'), danger: true });
      if (q !== null) await send({ action: 'remove', why: q });
    } },
  };
  return [{ title: `${kindWord(kind)} ${name}`, items: ['restore', 'rename', 'review', 'deprecate', 'remove'].filter(a => actions.includes(a)).map(a => items[a]) }];
}
