// The knowledge graph's pages let the person change what they read (/handbook, /handbook/tree): a topic's title and
// question, a statement's text (refhandbook/graph_api.py edit). What they write is theirs: a statement the model wrote
// becomes the person's, a conversation that read it before is told once what it says now, and the next session of
// the topic is queued to read it and re-judge what rests on it. Both pages put this button beside what a node says.

import { api, button, dialog, flash, h, message } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from '../i18n/refhandbook';

const hb = api('/handbook/api/v1');
const FIXED = new Set(['card', 'tag', 'session', 'missing', 'verdict', 'config']);  // read here, changed elsewhere

/** The button that edits the node `one` (as /node gives it), or nothing for one not edited here. `done` gets the node
 * as it reads after the edit. */
export function editButton(one: Json, done: (now: Json) => void | Promise<void>): HTMLButtonElement | false {
  if (FIXED.has(String(one.type))) return false;
  return button(t('고치기'), async () => {
    const entry = one.type === 'entry';
    const was = { title: String(one.content ?? ''), question: String(one.question ?? ''), text: String(one.content ?? '') };
    const title = h('input', { type: 'text', name: 'title', required: true, value: was.title });
    const question = h('textarea', { name: 'question', class: 'long' }, was.question);
    const text = h('textarea', { name: 'text', class: 'long', required: true }, was.text);
    const body = h('div', null,  // one field under another, each the dialog's width (a statement is read as a paragraph)
      ...(entry ? [h('label', null, t('제목'), title), h('label', null, t('질문'), question)] : [h('label', null, t('내용'), text)]),
      h('p', { class: 'muted small' }, entry ? t('주제의 제목과 질문을 고칩니다.')
        : t('고친 글은 내 말이 되고, 이것에 기대는 것은 다음 세션이 다시 판정합니다.')));
    if (!await dialog(entry ? t('주제 고치기') : t('노드 고치기'), body, { ok: t('저장') })) return;
    const changed: [string, string][] = entry
      ? ([['title', title.value], ['question', question.value]] as [string, string][]).filter(([f, v]) => v.trim() !== was[f as 'title' | 'question'].trim())
      : (text.value.trim() !== was.text.trim() ? [['text', text.value]] : []);
    if (!changed.length) return;
    try {
      let now: Json = one;
      for (const [field, value] of changed) now = await hb.post('/node/edit', { id: one.id, field, value });
      const n = (now.rests_on_it as unknown[] | undefined)?.length ?? 0;
      flash('ok', n ? t('고쳤습니다. 이것에 기대는 {n}개는 다음 세션이 다시 판정합니다.', { n }) : t('고쳤습니다.'));
      await done(now);
    } catch (e) {
      flash('error', message(e));
    }
  }, 'secondary');
}
