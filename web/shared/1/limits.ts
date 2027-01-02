// A run's limits, by the grant's names (agents/team.py DEFAULT_GRANT, which says what each starts with), and their words:
// the one table every form of a run's limits draws — the approval page's (apps/refhandbook grant.ts) and a chat's settings
// (apps/inference chat.ts) — so a limit is named once and the same everywhere (local-inference U69).

import { n_, t } from './i18n';

/** A limit: its grant name, its words, the least it takes, and whether it takes a fraction. */
export interface Limit { name: string; words: string; min: number; fraction?: boolean }

export const LIMITS: readonly Limit[] = [
  { name: 'max_agents', words: n_('동시 에이전트'), min: 1 },
  { name: 'max_spawns', words: n_('총 에이전트 수'), min: 1 },
  { name: 'max_depth', words: n_('최대 깊이'), min: 0 },
  { name: 'max_steps', words: n_('에이전트당 턴'), min: 1 },
  { name: 'max_tokens', words: n_('토큰 한도 (0: 없음)'), min: 0 },
  { name: 'max_cost', words: n_('비용 한도 USD (0: 없음)'), min: 0, fraction: true },
  { name: 'sh_wait', words: n_('명령을 기다리는 초 (0: 명령의 한도)'), min: 0, fraction: true },
];

/** The limit of that grant name. */
export const limitOf = (name: string): Limit | undefined => LIMITS.find(l => l.name === name);
/** Its words, in the reader's language; a name not in the table is shown as it is. */
export const limitWords = (name: string): string => { const l = limitOf(name); return l ? t(l.words) : name; };
