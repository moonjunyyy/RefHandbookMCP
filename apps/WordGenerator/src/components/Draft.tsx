import React, { useEffect, useState } from 'react';
import { flash } from '/auth/static/site.js';
import type { Store } from '/auth/static/site.js';
import { KeywordItem } from '../types';
import { formatKeywords, generateStoryPrompt, keywordUsedIn } from '../utils/generator';
import { load } from '../lib/legacy';
import { DEFAULTS, READING_CHARS_PER_MINUTE, TIMING_MS } from '../config';
import { num } from '../utils/format';

interface Saved { title?: string; content?: string; updatedAt?: number }

/** The writing desk: the keywords at hand, a plot to start from, and the text, kept as it is written. */
export const Draft: React.FC<{ keywords: KeywordItem[]; store: Store; onSaveFailed: () => void }> = ({ keywords, store, onSaveFailed }) => {
  const [title, setTitle] = useState(DEFAULTS.draftTitle);
  const [text, setText] = useState('');
  const [loaded, setLoaded] = useState(false);

  // The kept draft: typing waits for it, so it is never written over
  useEffect(() => {
    let live = true;
    void load<Saved>(store, 'draft').then(saved => {
      if (!live) return;
      if (saved?.title) setTitle(saved.title);
      if (saved?.content) setText(saved.content);
      setLoaded(true);
    });
    return () => { live = false; };
  }, [store]);

  const change = (next: { title?: string; text?: string }) => {
    const now = { title: next.title ?? title, text: next.text ?? text };
    setTitle(now.title);
    setText(now.text);
    store.putSoon('draft', { title: now.title, content: now.text, updatedAt: Date.now() }, TIMING_MS.draftSave, ok => { if (!ok) onSaveFailed(); });
  };

  const used = new Set(keywords.filter(k => keywordUsedIn(text, k)).map(k => k.id));
  const plot = generateStoryPrompt(keywords);
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;

  const copy = async () => {
    try { await navigator.clipboard.writeText(`${title}\n\n${text}`); flash('ok', '본문을 복사했습니다.'); }
    catch { flash('error', '복사하지 못했습니다.'); }
  };
  const download = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([`${title}\n\n키워드: ${formatKeywords(keywords, 'comma')}\n\n${text}`], { type: 'text/plain;charset=utf-8' }));
    a.download = `${title || DEFAULTS.draftTitle}.txt`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <>
      <section className="card section">
        <div className="section-head"><h2>키워드<span className="badge">{num(used.size)}/{num(keywords.length)}</span></h2></div>
        <p className="tags">
          {keywords.map(k => <span key={k.id} className={`tag${used.has(k.id) ? ' ok' : ''}`} title={used.has(k.id) ? '본문에 썼습니다' : '아직 쓰지 않았습니다'}>{used.has(k.id) && '✓ '}{k.korean}</span>)}
        </p>
        <h3>플롯 제안</h3>
        <p className="wg-serif">{plot}</p>
        <p className="actions">
          <button type="button" className="secondary" disabled={!loaded}
                  onClick={() => change({ text: `${text ? `${text}\n\n` : ''}[플롯 가이드]\n${plot}\n\n` })}>본문에 넣기</button>
        </p>
      </section>
      <section className="card section">
        <label>제목
          <input type="text" className="wg-serif" value={title} disabled={!loaded} placeholder="제목" onChange={e => change({ title: e.target.value })} />
        </label>
        <label>본문
          <textarea className="wg-serif wg-draft" value={text} disabled={!loaded} onChange={e => change({ text: e.target.value })}
                    placeholder={loaded ? '눈보라가 창문을 사납게 두드리는 밤이었다…' : '불러오는 중…'} />
        </label>
        <p className="muted small">
          {num(text.length)}자 · 공백 빼고 {num(text.replace(/\s+/g, '').length)}자 · {num(words)}단어 · 읽는 데 약 {num(Math.max(1, Math.ceil(text.length / READING_CHARS_PER_MINUTE)))}분
        </p>
        <p className="actions">
          <button type="button" className="secondary" onClick={() => void copy()}>본문 복사</button>
          <button type="button" className="secondary" onClick={download}>TXT 내려받기</button>
        </p>
      </section>
    </>
  );
};
