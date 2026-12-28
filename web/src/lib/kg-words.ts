// The knowledge graph's vocabulary in the reader's words, one for the drawing, the tree and what is said beside them
// (pages/graph.ts, pages/tree.ts, lib/kg-node.ts): a statement's kind, how it stands, and what a link is. A word the
// graph has and this table does not is shown as it is.

import { t } from '../i18n/refhandbook';

const KINDS: Record<string, () => string> = {
  entry: () => t('주제'), tag: () => t('태그'), card: () => t('카드'),
  directive: () => t('지시'), criterion: () => t('기준'), reading: () => t('풀이'), symbol: () => t('기호'), assumption: () => t('가정'), unknown: () => t('모르는 것'), result: () => t('밖의 결과'),
  object: () => t('정의'), claim: () => t('주장'), approximation: () => t('근사'), parked: () => t('미뤄 둔 것'), plan: () => t('할 일'), document: () => t('문서'),
};
export const kindWord = (k: string): string => KINDS[k]?.() ?? k;

/** How a statement stands, in four: still to be done or settled; standing; not standing any more; over. */
export type Standing = 'open' | 'stands' | 'fell' | 'over';
export const STANDINGS: Record<Standing, () => string> = { open: () => t('열린 것'), stands: () => t('서 있는 것'), fell: () => t('무너진 것'), over: () => t('끝난 것') };
const STATES: Record<string, [Standing, () => string]> = {
  active: ['open', () => t('열림')], question: ['open', () => t('물음')], open: ['open', () => t('열림')], proposed: ['open', () => t('제안')], queued: ['open', () => t('대기')],
  running: ['open', () => t('진행')], blocked: ['open', () => t('막힘')], stale: ['open', () => t('다시 볼 것')], undecided: ['open', () => t('미정')], inconclusive: ['open', () => t('판정 못 함')],
  isolated: ['open', () => t('따로 둠')], parked: ['open', () => t('미뤄 둠')],
  answered: ['stands', () => t('답함')], on: ['stands', () => t('유효')], established: ['stands', () => t('확립')], confirmed: ['stands', () => t('확인')], true: ['stands', () => t('참')],
  supports: ['stands', () => t('뒷받침')], mandatory: ['stands', () => t('필수')], free: ['stands', () => t('선택')],
  refuted: ['fell', () => t('반박됨')], false: ['fell', () => t('거짓')], contradicts: ['fell', () => t('어긋남')], off: ['fell', () => t('뺌')],
  done: ['over', () => t('끝남')], dropped: ['over', () => t('그만둠')], superseded: ['over', () => t('대체됨')], history: ['over', () => t('지난 기록')],
};
export const stateWord = (s: string): string => STATES[s]?.[1]() ?? s;
export const standing = (s: string, finished: boolean): Standing => STATES[s]?.[0] ?? (finished ? 'over' : 'open');

/** A link's type, as it is read from the node it leaves (out) and from the one it reaches (in). */
const LINKS: Record<string, [out: () => string, into: () => string]> = {
  basis: [() => t('근거로 삼은 것'), () => t('여기서 나온 것')], ref: [() => t('담은 것'), () => t('담긴 주제')], tagged: [() => t('태그'), () => t('이 태그를 단 것')],
  on: [() => t('다루는 것'), () => t('이것을 다루는 일')], awaits: [() => t('기다리는 것'), () => t('이것을 기다리는 일')], replaces: [() => t('대신하는 것'), () => t('이것을 대신한 것')],
};
export const linkWord = (type: string, way: 'out' | 'in'): string => LINKS[type]?.[way === 'out' ? 0 : 1]() ?? type;
