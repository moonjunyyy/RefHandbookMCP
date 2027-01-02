// What speaks for some folders when photos are to be moved by hand, wherever they are now: where the policy would have them, and the
// folders photos were put into lately (portal/photos.py offers). It stands first in the window a folder is picked in (web/shared/1/into.ts).

import { num } from '/auth/static/site.js';
import { blockOf } from '/apps/site/shared/1/blocks.js';
import type { Flow } from '/apps/site/shared/1/blocks.js';
import type { Offers } from '/apps/site/shared/1/into.js';
import { ruleWords } from './kit';
import type { Tables } from './kit';
import { t } from './i18n';
import { percent, photos } from './lib';
import type { Library } from './lib';
import { nodeOf } from './tree';

interface One { folder: string; n: number; score: number; new: boolean; loose: boolean; here: boolean; why: [string, number, number][] }
/** `other`: where they are is right by the policy: the folders they would go to if that one were not. */
interface Said { asked: number; folders: One[]; other: One[]; lately: string[] }

/** `stay`: the folder they are in may be the one: that they are right there is an answer too. */
export async function offersFor(lib: Library, ids: number[], stay = false): Promise<Offers[]> {
  if (!ids.length) return [];
  const [d, { tables, policy }] = await Promise.all([photos.post(`/${lib.id}/offers`, { photos: ids }) as Promise<Said>, photos.get(`/${lib.id}/policy`) as Promise<{ tables: Tables; policy: Flow }>]);
  /** What of the policy spoke for it, the most telling first. */
  const why = (all: One['why']): string[] => [...new Set(all.filter(([, , how]) => how > 0.1).sort((a, b) => b[2] - a[2]).map(([id, i]) => {
    const b = blockOf(policy, id);
    return b?.kind === 'weigh' ? b.rules[i] && ruleWords(tables, b.rules[i]) : t('정책에서 정한 폴더');
  }))].filter((x): x is string => !!x).slice(0, 2);
  const said = (all: One[]): Offers['of'] => all.map(x => ({ path: x.folder, new: x.new, not: x.here && !stay,
    note: [x.here && t('지금 폴더'), percent(x.score), d.asked > 1 && x.n < d.asked && t('{of}장 가운데 {n}장', { of: num(d.asked), n: num(x.n) }), x.loose ? t('꼭 맞아야 하는 규칙에 걸림') : why(x.why).join(', ')].filter(Boolean).join(' · ') }));
  return [{ title: t('제안하는 폴더'), of: said(d.folders) }, { title: t('지금 폴더가 아니라면'), of: said(d.other) },
  { title: t('최근에 넣은 폴더'), of: d.lately.map(path => ({ path, note: num(nodeOf(lib, path)?.all ?? 0) })) }];
}
