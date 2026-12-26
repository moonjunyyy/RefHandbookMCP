import React, { useState } from 'react';
import { BalanceMode, CategoryType, CombinationStyle } from '../types';
import { BALANCE_MODES, CATEGORY_NAMES, COMBINATION_STYLES, keysOf } from '../data/labels';
import { num, partBreakdown } from '../utils/format';
import { LoadedLexicon } from '../lib/lexicons';
import { wordPoolManager } from '../utils/wordPoolManager';
import { KEYWORD_COUNT, QUICK_COUNTS, clampCount } from '../config';
import { Choice } from './Choice';

interface ControlsProps {
  count: number;
  setCount: (count: number) => void;
  balance: BalanceMode;
  setBalance: (mode: BalanceMode) => void;
  style: CombinationStyle;
  setStyle: (style: CombinationStyle) => void;
  onAddWord: (korean: string, category: CategoryType) => void;
  onOpenPool: () => void;
  /** Extra word lists that loaded, which are on, and switching one. */
  lexicons: LoadedLexicon[];
  enabled: string[];
  onToggleLexicon: (id: string) => void;
}

const Row: React.FC<{ name: string; children: React.ReactNode }> = ({ name, children }) => (
  <div className="wg-row"><span className="wg-name">{name}</span><div>{children}</div></div>
);

/** How the next draw is made. */
export const Controls: React.FC<ControlsProps> = p => {
  const [word, setWord] = useState('');
  const [category, setCategory] = useState<CategoryType>('object');
  const stats = wordPoolManager.getStats();
  return (
    <section className="card section">
      <h2>뽑는 방법</h2>
      <Row name="조합">
        <Choice label="조합 방식" value={p.style} onChange={p.setStyle} options={keysOf(COMBINATION_STYLES).map(s => [s, COMBINATION_STYLES[s].label])} />
        <p className="muted small">{COMBINATION_STYLES[p.style].example}</p>
      </Row>
      <Row name="개수">
        <Choice label="키워드 개수" value={p.count} onChange={p.setCount} options={QUICK_COUNTS.map(n => [n, String(n)])} />
        <label className="wg-range">
          <input type="range" min={KEYWORD_COUNT.min} max={KEYWORD_COUNT.max} value={clampCount(p.count)} aria-label="키워드 개수"
                 onChange={e => p.setCount(clampCount(Number(e.target.value)))} />
          <output>{num(p.count)}개</output>
        </label>
      </Row>
      <Row name="구성">
        <Choice label="구성" value={p.balance} onChange={p.setBalance} options={keysOf(BALANCE_MODES).map(m => [m, BALANCE_MODES[m].label])} />
      </Row>
      <Row name="어휘">
        <p>{num(stats.total)}개 <span className="muted small">{partBreakdown(stats)}</span></p>
        {p.lexicons.map(l => (
          <label key={l.id} className="switch" title={`${l.credit.publisher} 「${l.credit.source}」에서 고른 ${num(l.size)}개 (${l.credit.license})`}>
            <input type="checkbox" checked={p.enabled.includes(l.id)} onChange={() => p.onToggleLexicon(l.id)} />
            {l.label} 포함
            {/* what it adds: its words the pool did not have already (when off, the whole list) */}
            <span className="muted small">+{num(stats.bySource[l.id] ?? l.size)}</span>
          </label>
        ))}
        <p className="actions"><button type="button" className="secondary" onClick={p.onOpenPool}>어휘 추가 &amp; 중복 검사</button></p>
      </Row>
      <Row name="내 단어">
        <form className="inline wg-add" onSubmit={e => { e.preventDefault(); if (word.trim()) { p.onAddWord(word.trim(), category); setWord(''); } }}>
          <input type="text" value={word} onChange={e => setWord(e.target.value)} placeholder="이번 목록에 넣을 단어" aria-label="이번 목록에 넣을 단어" />
          <select value={category} onChange={e => setCategory(e.target.value as CategoryType)} aria-label="갈래">
            {keysOf(CATEGORY_NAMES).map(c => <option key={c} value={c}>{CATEGORY_NAMES[c]}</option>)}
          </select>
          <button type="submit" className="secondary" disabled={!word.trim()}>넣기</button>
        </form>
      </Row>
    </section>
  );
};
