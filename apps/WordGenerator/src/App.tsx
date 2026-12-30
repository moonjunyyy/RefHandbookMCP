/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { dialog, flash, h, keys, settle, title } from '/auth/static/site.js';
import type { Store } from '/auth/static/site.js';
import { Controls } from './components/Controls';
import { Dictionary } from './components/Dictionary';
import { Draft } from './components/Draft';
import { KeywordCard } from './components/KeywordCard';
import { LexiconCredits } from './components/LexiconCredits';
import { PoolDialog } from './components/PoolDialog';
import { Result } from './components/Result';
import { SavedSets } from './components/SavedSets';
import { DEFAULTS, EXTRA_LEXICONS, KEYWORD_COUNT, SHORTCUTS, clampCount } from './config';
import { CATEGORY_NAMES, OUTPUT_FORMATS, TABS, keysOf } from './data/labels';
import { importLegacy, legacyKeys, load } from './lib/legacy';
import { LoadedLexicon, loadExtraLexicons } from './lib/lexicons';
import { BalanceMode, CategoryType, CombinationStyle, KeywordItem, OutputFormat, SavedKeywordSet, Tab } from './types';
import { newId, num, splitList } from './utils/format';
import { formatKeywords, generateKeywords, replaceSingleKeyword } from './utils/generator';
import { PoolWordItem, wordPoolManager } from './utils/wordPoolManager';

const saveFailed = () => flash('error', '계정에 저장하지 못했습니다. 이 브라우저에는 남아 있습니다.');

const tabOf = (search: string): Tab => { const t = new URLSearchParams(search).get('tab') as Tab; return t in TABS ? t : DEFAULTS.tab; };
const tabHref = (t: Tab): string => (t === DEFAULTS.tab ? location.pathname : `${location.pathname}?tab=${t}`);

export default function App({ store, base }: { store: Store; base: string }) {
  const row = useRef<HTMLElement>(null);
  const [count, setCountRaw] = useState<number>(KEYWORD_COUNT.initial);
  const setCount = useCallback((n: number) => setCountRaw(clampCount(n)), []);  // every change goes through the limits (config.ts)
  const [balance, setBalance] = useState<BalanceMode>(DEFAULTS.mode);
  const [style, setStyle] = useState<CombinationStyle>(DEFAULTS.style);
  const [format, setFormat] = useState<OutputFormat>(DEFAULTS.format);
  const [tab, setTabRaw] = useState<Tab>(() => tabOf(location.search));
  /** Another of the page's views: it stays the same page (the set drawn stays), and the address says which. */
  const setTab = useCallback((t: Tab) => { setTabRaw(t); history.replaceState(null, '', tabHref(t)); }, []);
  useLayoutEffect(() => { title(TABS[tab]); if (row.current) settle(row.current); }, [tab]);
  const [pool, setPool] = useState(false);
  const [keywords, setKeywords] = useState<KeywordItem[]>([]);
  const [sets, setSets] = useState<SavedKeywordSet[]>([]);
  const [unowned, setUnowned] = useState(false);
  const [lexicons, setLexicons] = useState<LoadedLexicon[]>([]);
  const [enabled, setEnabled] = useState<string[]>([]);

  const keep = useCallback((key: string, value: unknown) => { void store.put(key, value).then(ok => { if (!ok) saveFailed(); }); }, [store]);

  // What is kept, then the first draw: the person's own words are in the pool before it, so they can come up in it
  useEffect(() => {
    let live = true;
    void (async () => {
      const [kept, own, settings, extras] = await Promise.all([
        load<SavedKeywordSet[]>(store, 'saved-sets'), load<PoolWordItem[]>(store, 'custom-words'),
        load<{ lexicons?: string[] }>(store, 'settings'), loadExtraLexicons(base)]);
      if (!live) return;
      // the extra word lists the person left on (or, the first time, those on by default)
      const wanted = Array.isArray(settings?.lexicons) ? settings.lexicons : EXTRA_LEXICONS.filter(l => l.enabledByDefault).map(l => l.id);
      const on = extras.map(l => l.id).filter(id => wanted.includes(id));
      wordPoolManager.initializePool(own ?? []);
      wordPoolManager.setExtraLexicons(extras, on);
      wordPoolManager.onChange = words => keep('custom-words', words);
      setLexicons(extras);
      setEnabled(on);
      setSets(Array.isArray(kept) ? kept : []);
      setKeywords(generateKeywords({ count: KEYWORD_COUNT.initial, mode: DEFAULTS.mode, combinationStyle: DEFAULTS.style }));
      setUnowned(legacyKeys(store).length > 0);
    })();
    return () => { live = false; };
  }, [store, base, keep]);

  /** The set, and its count with it. */
  const setAll = useCallback((next: KeywordItem[]) => { setKeywords(next); setCount(next.length); }, [setCount]);

  const generate = useCallback(() => {
    setKeywords(prev => generateKeywords({ count, mode: balance, combinationStyle: style, existingKeywords: prev }));
  }, [count, balance, style]);

  const copy = useCallback(async (text: string, how: string) => {
    try { await navigator.clipboard.writeText(text); flash('ok', `${how} 형식으로 복사했습니다.`); }
    catch { flash('error', '복사하지 못했습니다.'); }
  }, []);
  const copyResult = useCallback(() => copy(formatKeywords(keywords, format), OUTPUT_FORMATS[format]), [copy, keywords, format]);

  // the page's keys, listed with ? as every page's are
  const run = useRef({ generate, copy: copyResult, here: true });
  run.current = { generate, copy: copyResult, here: tab === 'generator' };
  useEffect(() => {
    // where the set is seen; and Space on a button or a link is that button's
    const when = (key: string) => () => run.current.here && (key !== ' ' || !document.activeElement?.closest('button, a, summary'));
    keys(SHORTCUTS.flatMap(s => s.keys.map(key => ({ key, label: s.description, run: () => run.current[s.action](), when: when(key) }))));
  }, []);

  const toggleLexicon = (id: string) => {
    const next = enabled.includes(id) ? enabled.filter(x => x !== id) : [...enabled, id];
    wordPoolManager.setEnabledExtras(next);
    setEnabled(next);
    keep('settings', { lexicons: next });
  };

  /** One word more, unless the set has it. */
  const add = (item: KeywordItem) => {
    if (keywords.some(k => k.korean === item.korean)) { flash('error', `${item.korean}: 이미 목록에 있습니다.`); return; }
    setAll([...keywords, item]);
    flash('ok', `${item.korean}: 목록에 넣었습니다.`);
  };
  // a word of the writer's own for this set (kept when the rest is drawn again); the pool is the pool dialog's
  const addOwn = (korean: string, category: CategoryType) => add({ id: newId('custom'), korean: korean.replace(/\s+/g, ' '), category,
    categoryKo: CATEGORY_NAMES[category], descriptionKo: '직접 넣은 단어', isLocked: true });
  const edit = (raw: string) => {
    const words = splitList(raw);
    if (words.length) setAll(words.map(word => keywords.find(k => k.korean === word) ?? { id: newId('manual'), korean: word,
      category: 'object', categoryKo: CATEGORY_NAMES.object, descriptionKo: '직접 고친 목록의 단어', isLocked: false }));
  };

  const persist = (next: SavedKeywordSet[]) => { setSets(next); keep('saved-sets', next); };
  const save = async () => {
    const name = h('input', { type: 'text', value: `${keywords[0]?.korean ?? '소설'} 모티프`, required: true, autofocus: true });
    if (!await dialog('보관함에 저장', h('label', null, '제목', name), { ok: '저장' }) || !name.value.trim()) return;
    persist([{ id: newId('set'), title: name.value.trim(), createdAt: Date.now(), keywords: [...keywords] }, ...sets]);
    flash('ok', `${name.value.trim()}: 보관함에 저장했습니다.`);
  };
  const remove = async (set: SavedKeywordSet) => {
    if (await dialog('세트 지우기', `${set.title} 세트를 지웁니다.`, { ok: '지우기', danger: true })) persist(sets.filter(s => s.id !== set.id));
  };
  const bring = async () => {
    if (!await dialog('예전 자료 가져오기', '이 브라우저에 있던 자료를 지금 계정으로 가져옵니다. 다른 사람이 쓰던 브라우저라면 취소하세요.', { ok: '가져오기' })) return;
    const { failed } = await importLegacy(store);
    if (failed) flash('error', `${failed}개 항목을 가져오지 못했습니다. 다시 시도할 수 있습니다.`);
    else location.reload();
  };

  return (
    <>
      <div className="page-head">
        <div className="head-line"><h1>{TABS[tab]}</h1></div>
        <nav className="tabs" aria-label="글타래 메뉴" ref={row}>
          {keysOf(TABS).map(t => (
            <a key={t} href={tabHref(t)} aria-current={t === tab ? 'page' : undefined}
               onClick={e => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; e.preventDefault(); setTab(t); }}>
              {TABS[t]}{t === 'saved' && sets.length > 0 && <span className="badge">{num(sets.length)}</span>}
            </a>
          ))}
        </nav>
      </div>
      {unowned && (
        <p className="flash">이 브라우저에 주인을 알 수 없는 예전 자료가 있습니다. <button type="button" className="link" onClick={() => void bring()}>가져오기…</button></p>
      )}
      {tab === 'generator' && (
        <>
          <Result keywords={keywords} format={format} setFormat={setFormat} onGenerate={generate} onCopy={() => void copyResult()}
                  onSave={() => void save()} onDraft={() => setTab('draft')} onEdit={edit} />
          <Controls count={count} setCount={setCount} balance={balance} setBalance={setBalance} style={style} setStyle={setStyle}
                    onAddWord={addOwn} onOpenPool={() => setPool(true)} lexicons={lexicons} enabled={enabled} onToggleLexicon={toggleLexicon} />
          <section className="card section">
            <div className="section-head"><h2>하나씩<span className="badge">{num(keywords.length)}</span></h2></div>
            <ul className="wg-cards">
              {keywords.map(k => (
                <KeywordCard key={k.id} keyword={k} onToggleLock={id => setKeywords(prev => prev.map(x => (x.id === id ? { ...x, isLocked: !x.isLocked } : x)))}
                             onReroll={x => setKeywords(prev => { const next = replaceSingleKeyword(x, prev, style); return prev.map(y => (y.id === x.id ? next : y)); })}
                             onRemove={id => setAll(keywords.filter(x => x.id !== id))} />
              ))}
            </ul>
          </section>
        </>
      )}
      {tab === 'draft' && <Draft keywords={keywords} store={store} onSaveFailed={saveFailed} />}
      {tab === 'dictionary' && <Dictionary lexicons={lexicons} keywords={keywords} onAdd={add} onOpenPool={() => setPool(true)} />}
      {tab === 'saved' && <SavedSets sets={sets} onRestore={set => { setAll(set.keywords); setTab('generator'); }} onDelete={set => void remove(set)}
                                     onCopy={text => void copy(text, OUTPUT_FORMATS.comma)} onBack={() => setTab('generator')} />}
      <LexiconCredits lexicons={lexicons} />
      {pool && <PoolDialog onClose={() => setPool(false)} onChange={() => setKeywords(prev => [...prev])} />}
    </>
  );
}
