import React, { useEffect, useRef, useState } from 'react';
import { dialog } from '/auth/static/site.js';
import { wordPoolManager } from '../utils/wordPoolManager';
import { PoolTab, SemanticDomain, WordPartType } from '../types';
import { DOMAINS, POOL_TABS, WORD_PARTS, keysOf } from '../data/labels';
import { DEFAULTS } from '../config';
import { num, partBreakdown } from '../utils/format';
import { Choice } from './Choice';

type Batch = ReturnType<typeof wordPoolManager.addBatchWords>;

/** The person's own words in the pool: one at a time, many at once, and the list of them. */
export const PoolDialog: React.FC<{ onClose: () => void; onChange: () => void }> = ({ onClose, onChange }) => {
  const [tab, setTab] = useState<PoolTab>(keysOf(POOL_TABS)[0]);
  const [word, setWord] = useState('');
  const [many, setMany] = useState('');
  const [part, setPart] = useState<WordPartType>(DEFAULTS.newWord.part);
  const [domain, setDomain] = useState<SemanticDomain>(DEFAULTS.newWord.domain);
  const [batch, setBatch] = useState<Batch | null>(null);

  const sheet = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const d = sheet.current;
    d?.showModal();
    return () => { d?.close(); if (before?.isConnected) before.focus(); };
  }, []);

  const stats = wordPoolManager.getStats();
  const own = wordPoolManager.getCustomWords();
  const one = word.trim();
  const taken = one !== '' && wordPoolManager.hasWord(one);

  const kind = (
    <div className="fields">
      <label>품사
        <select value={part} onChange={e => setPart(e.target.value as WordPartType)}>
          {keysOf(WORD_PARTS).map(p => <option key={p} value={p}>{WORD_PARTS[p].label} ({WORD_PARTS[p].hint})</option>)}
        </select>
      </label>
      <label>의미 영역
        <select value={domain} onChange={e => setDomain(e.target.value as SemanticDomain)}>
          {keysOf(DOMAINS).map(d => <option key={d} value={d}>{DOMAINS[d].label}</option>)}
        </select>
      </label>
    </div>
  );
  const reset = async () => {
    if (!await dialog('내 단어 모두 지우기', '내가 넣은 단어를 모두 지우고 기본 사전으로 되돌립니다.', { ok: '모두 지우기', danger: true })) return;
    wordPoolManager.resetToDefaults();
    onChange();
  };

  return (
    <dialog ref={sheet} className="wide wg-pool" aria-labelledby="pool-title" onCancel={onClose}>
      <h2 id="pool-title">어휘 풀 관리 및 중복 방지 등록기</h2>
      <p className="muted small">{num(stats.total)}개 · {partBreakdown(stats)} · 내 단어 {num(stats.customCount)}</p>
      <Choice label="등록 방법" value={tab} onChange={t => { setTab(t); setBatch(null); }}
              options={keysOf(POOL_TABS).map(t => [t, `${POOL_TABS[t]}${t === 'list' ? ` ${num(own.length)}` : ''}`])} />
      {tab === 'single' && (
        <form onSubmit={e => { e.preventDefault(); if (one && wordPoolManager.addWord(one, part, domain).success) { setWord(''); onChange(); } }}>
          <label>단어
            <input type="text" className="wg-serif" autoFocus value={word} onChange={e => setWord(e.target.value)} placeholder="비취색의, 녹아내린 촛농, 파헤치다" />
          </label>
          <p className={`small ${taken ? 'reason' : 'muted'}`} role="status">{!one ? ' ' : taken ? '이미 어휘 풀에 있는 단어입니다.' : '새 단어입니다.'}</p>
          {kind}
          <div className="actions">
            <button type="button" className="secondary" onClick={onClose}>닫기</button>
            <button type="submit" disabled={!one || taken}>추가</button>
          </div>
        </form>
      )}
      {tab === 'batch' && (
        <form onSubmit={e => { e.preventDefault(); if (!many.trim()) return; setBatch(wordPoolManager.addBatchWords(many, part, domain)); setMany(''); onChange(); }}>
          <label>단어들 <span className="muted small">쉼표나 줄바꿈으로 구분, 이미 있는 단어는 뺍니다</span>
            <textarea className="wg-serif" rows={5} value={many} onChange={e => setMany(e.target.value)} placeholder="비취색의, 시리도록 푸른, 칠흑 같은, 달빛에 젖은" />
          </label>
          {kind}
          <p className="small" role="status">
            {batch && <>{num(batch.addedCount)}개를 추가했습니다.{batch.duplicateCount > 0 && ` 이미 있어서 뺀 ${num(batch.duplicateCount)}개: ${batch.duplicateWords.slice(0, 5).join(', ')}${batch.duplicateWords.length > 5 ? ' 외' : ''}`}</>}
          </p>
          <div className="actions">
            <button type="button" className="secondary" onClick={onClose}>닫기</button>
            <button type="submit" disabled={!many.trim()}>모두 추가</button>
          </div>
        </form>
      )}
      {tab === 'list' && (
        <>
          {own.length === 0 ? <p className="empty muted">직접 넣은 단어가 아직 없습니다.</p> : (
            <ul className="wg-words-list one">
              {own.map(w => (
                <li key={w.id}>
                  <span><b className="wg-serif">{w.text}</b> <span className="muted small">{WORD_PARTS[w.part]?.label ?? w.part} · {DOMAINS[w.domain]?.label ?? w.domain}</span></span>
                  <button type="button" className="link" aria-label={`${w.text} 지우기`} onClick={() => { wordPoolManager.removeCustomWord(w.id); onChange(); }}>지우기</button>
                </li>
              ))}
            </ul>
          )}
          <div className="actions">
            {own.length > 0 && <button type="button" className="link" onClick={() => void reset()}>모두 지우기</button>}
            <button type="button" className="secondary" onClick={onClose}>닫기</button>
          </div>
        </>
      )}
    </dialog>
  );
};
