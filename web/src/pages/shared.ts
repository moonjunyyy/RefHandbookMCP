// What a shared copy holds, for whoever thinks of taking it: the public board shows it (docs/board.md) and does not know a
// preset or a layer — it asks this app, whose things they are, to draw it (parts/refhandbook.ts).

import { h, tag } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from '../i18n/refhandbook';
import { flowView } from './flows';
import { helpersOn } from './grant';

/** What a preset copy runs: its blocks drawn as the presets page draws them, then each block's command; the run's limits. */
function presetPreview(copy: Json): HTMLElement {
  const steps = (copy.flow?.steps ?? []) as Json[];
  return h('div', { class: 'share-preview' },
    copy.goal && h('p', null, h('span', { class: 'muted' }, t('입력')), ' ', copy.goal),
    h('div', { class: 'flow-preview' }, flowView({ ...copy.flow, steps: steps.map(s => ({ ...s, key: s.provider })) }, {}, new Map())),
    h('ol', { class: 'share-steps' }, steps.map(s => h('li', null, h('b', null, s.title || s.id), ' ',
      h('span', { class: 'muted small' }, [s.provider, s.model, s.team && t('팀'), s.team && `${t('하위 에이전트')} ${helpersOn(s)}`].filter(Boolean).join(' · ')), h('pre', null, s.command)))),
    Object.keys(copy.limits ?? {}).length > 0 && h('dl', null, Object.entries(copy.limits as Record<string, unknown>).map(([k, v]) =>
      [h('dt', null, h('code', null, k)), h('dd', null, typeof v === 'object' ? JSON.stringify(v) : String(v))])));
}

/** What a layer copy builds: the shared layers it stands on, its env, its script. */
function layerPreview(copy: Json): HTMLElement {
  const env = Object.entries((copy.env ?? {}) as Record<string, string>);
  return h('div', { class: 'share-preview' },
    h('dl', null,
      h('dt', null, t('바탕')), h('dd', null, (copy.parents ?? []).length ? (copy.parents as string[]).map(p => tag(p)) : '-'),
      env.length > 0 && [h('dt', null, t('환경')), h('dd', null, env.map(([k, v]) => h('div', null, h('code', null, `${k}=${v}`))))]),
    h('pre', { class: 'share-script' }, copy.script || ''));
}

const DRAWN: Record<string, (copy: Json) => HTMLElement> = { preset: presetPreview, layer: layerPreview };

/** A copy of a kind the board carries, drawn; nothing for a kind that is not this app's. */
export const shared = (kind: string, copy: Json): HTMLElement | null => DRAWN[kind]?.(copy) ?? null;
