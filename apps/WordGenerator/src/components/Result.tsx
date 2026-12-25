import React, { useState } from 'react';
import { KeywordItem, OutputFormat } from '../types';
import { formatKeywords } from '../utils/generator';
import { OUTPUT_FORMATS, keysOf } from '../data/labels';
import { num } from '../utils/format';
import { Choice } from './Choice';

interface ResultProps {
  keywords: KeywordItem[];
  format: OutputFormat;
  setFormat: (format: OutputFormat) => void;
  onGenerate: () => void;
  /** Copies the keywords in the chosen format. */
  onCopy: () => void;
  onSave: () => void;
  onDraft: () => void;
  onEdit: (rawText: string) => void;
}

/** What was drawn: the words themselves, as they will be copied, and what can be done with them. */
export const Result: React.FC<ResultProps> = ({ keywords, format, setFormat, onGenerate, onCopy, onSave, onDraft, onEdit }) => {
  const [text, setText] = useState<string | null>(null);  // being edited by hand
  const kinds = keywords.reduce<Record<string, number>>((n, k) => ({ ...n, [k.categoryKo]: (n[k.categoryKo] ?? 0) + 1 }), {});
  if (text !== null) {
    return (
      <section className="card section wg-result">
        <form onSubmit={e => { e.preventDefault(); onEdit(text); setText(null); }}>
          <label>키워드 <span className="muted small">쉼표로 구분</span>
            <textarea className="wg-serif" rows={4} autoFocus value={text} onChange={e => setText(e.target.value)}
                      placeholder="오래된 시계, 결벽증, 비오는 골목" />
          </label>
          <div className="actions">
            <button type="submit">적용</button>
            <button type="button" className="secondary" onClick={() => setText(null)}>취소</button>
          </div>
        </form>
      </section>
    );
  }
  return (
    <section className="card section wg-result">
      <output className="wg-words">{formatKeywords(keywords, format) || <span className="muted">키워드 뽑기를 누르세요.</span>}</output>
      <p className="muted small">{num(keywords.length)}개{Object.entries(kinds).map(([name, n]) => ` · ${name} ${n}`)}</p>
      <Choice label="복사할 형식" value={format} onChange={setFormat} options={keysOf(OUTPUT_FORMATS).map(f => [f, OUTPUT_FORMATS[f]])} />
      <div className="actions">
        <button type="button" onClick={onGenerate}>키워드 뽑기</button>
        <button type="button" className="secondary" onClick={onCopy}>복사</button>
        <button type="button" className="secondary" onClick={onSave}>보관함에 저장</button>
        <button type="button" className="secondary" onClick={() => setText(formatKeywords(keywords, 'comma'))}>직접 수정</button>
        <button type="button" className="secondary" onClick={onDraft}>집필실로</button>
      </div>
    </section>
  );
};
