import React, { useMemo, useState } from 'react';
import { KeywordItem, WordPartType } from '../types';
import { BUILTIN_SOURCE, CUSTOM_SOURCE, PoolEntry, wordPoolManager } from '../utils/wordPoolManager';
import { CATEGORY_NAMES, SOURCE_LABELS, WORD_PARTS, categoryOf, keysOf } from '../data/labels';
import { LoadedLexicon } from '../lib/lexicons';
import { newId, num } from '../utils/format';
import { DICTIONARY_PAGE } from '../config';
import { Choice } from './Choice';

interface DictionaryProps {
  lexicons: LoadedLexicon[];
  keywords: KeywordItem[];
  onAdd: (item: KeywordItem) => void;
  onOpenPool: () => void;
}

/** The words the draws are made from: found by their letters and their part of speech, and put in the set by hand. */
export const Dictionary: React.FC<DictionaryProps> = ({ lexicons, keywords, onAdd, onOpenPool }) => {
  const [query, setQuery] = useState('');
  const [part, setPart] = useState<WordPartType | 'all'>('all');
  const [limit, setLimit] = useState<number>(DICTIONARY_PAGE.first);
  const stats = wordPoolManager.getStats();
  const all = wordPoolManager.entries();
  const have = useMemo(() => new Set(keywords.map(k => k.korean)), [keywords]);
  const found = useMemo(() => {
    const q = query.trim().toLowerCase();
    return all.filter(x => (part === 'all' || x.part === part) && (!q || x.text.toLowerCase().includes(q)));
  }, [all, part, query]);

  const add = (x: PoolEntry) => {
    const category = categoryOf(x.part, x.domain);
    onAdd({ id: newId('pool-pick'), korean: x.text, category, categoryKo: CATEGORY_NAMES[category],
            descriptionKo: `단어 사전에서 넣은 ${WORD_PARTS[x.part].label}`, partType: x.part });
  };
  const from = (x: PoolEntry) => (x.source === BUILTIN_SOURCE ? '' : x.source === CUSTOM_SOURCE ? SOURCE_LABELS.custom
    : lexicons.find(l => l.id === x.source)?.label ?? x.source);

  return (
    <section className="card section">
      <div className="wg-find">
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="단어 찾기" aria-label="단어 찾기" />
        <button type="button" className="secondary" onClick={onOpenPool}>어휘 추가 &amp; 중복 검사</button>
      </div>
      <Choice label="품사" value={part} onChange={setPart}
              options={[['all', `전체 ${num(stats.total)}`], ...keysOf(WORD_PARTS).map(p => [p, `${WORD_PARTS[p].label} ${num(stats.byPart[p])}`] as [WordPartType, string])]} />
      {found.length === 0 ? <p className="empty muted">찾는 단어가 없습니다.</p> : (
        <ul className="wg-words-list">
          {found.slice(0, limit).map(x => (
            <li key={x.text}>
              <span><b className="wg-serif">{x.text}</b> <span className="muted small">{[WORD_PARTS[x.part].short, from(x)].filter(Boolean).join(' · ')}</span></span>
              {have.has(x.text) ? <span className="muted small">목록에 있음</span>
                : <button type="button" className="link" aria-label={`${x.text} 넣기`} onClick={() => add(x)}>넣기</button>}
            </li>
          ))}
        </ul>
      )}
      {found.length > limit && (
        <p className="actions">
          <button type="button" className="secondary" onClick={() => setLimit(n => n + DICTIONARY_PAGE.more)}>더 보기</button>
          <span className="muted small">{num(found.length)}개 중 {num(limit)}개</span>
        </p>
      )}
    </section>
  );
};
