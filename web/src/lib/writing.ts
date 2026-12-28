// A long text being written (docs/frame.md §5 R12): the field, and beside it the text as it will be read. A dialog that
// holds one is as wide as the two need (parts.css .writing); a narrow window has the reading under the writing.

import { h } from '/auth/static/site.js';
import { t } from '../i18n/board';

/** A markdown field with its reading beside it, drawn as it is typed (the notes' renderer, without HTML). */
export function writing(field: HTMLTextAreaElement): HTMLElement {
  const read = h('div', { class: 'note-body writing-read', role: 'region', 'data-none': t('쓴 글이 여기에 보입니다.'), 'aria-label': t('보이는 모습'), tabindex: '0' });
  // the two go together: the same part of the text is in sight on both sides
  const together = (): void => {
    read.scrollTop = field.scrollTop / Math.max(1, field.scrollHeight - field.clientHeight) * (read.scrollHeight - read.clientHeight);
  };
  let render: ((s: string) => string) | null = null;
  let timer = 0;
  const draw = async (): Promise<void> => {
    render ??= (await import('/apps/site/shared/1/markdown.js')).renderer({ note: () => null, raw: p => p });
    read.innerHTML = render(field.value);  // markdown without HTML (markdown-it, html: false)
    read.toggleAttribute('data-empty', !field.value.trim());
    together();
  };
  field.addEventListener('input', () => { clearTimeout(timer); timer = window.setTimeout(() => void draw(), 120); });
  field.addEventListener('scroll', together, { passive: true });
  void draw();
  return h('div', { class: 'writing' }, field, read);
}
