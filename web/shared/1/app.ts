// How an app built with the site is written: its pages by their paths and, if it has one, the guide of its first visit.
// The answer is the module an app is to the shell (docs/frame.md §1.8, /auth/static/site.js AppModule) — the same one an
// app with a build of its own (apps/) exports.

import { guide, h, link, pageHead, replace, section } from '/auth/static/site.js';
import type { AppContext, AppModule, GuideStep } from '/auth/static/site.js';
import { t } from './i18n';

export type Draw = (...args: string[]) => Promise<void>;
export interface Help { at: RegExp; id: string; title: string; steps: GuideStep[] }

export function notFound(host: HTMLElement): void {
  replace(host, pageHead(t('없는 페이지'), []), section('', h('p', null, t('이 주소에는 페이지가 없습니다.')), link('/', t('홈으로'))));
}

/** An app of these pages: the first pattern the path fits draws it, with what the pattern caught; a page that needs what
 * only its own context has (ctx.guard, ctx.store) takes it from `routes`. `help` is asked as a page is drawn (its words
 * are in the person's language by then). */
export function app(routes: (ctx: AppContext) => [RegExp, Draw][], help: () => Help[] = () => []): AppModule['default'] {
  return async (host: HTMLElement, ctx: AppContext) => {
    for (const [re, draw] of routes(ctx)) {
      const m = ctx.path.match(re);
      if (!m) continue;
      await draw(...m.slice(1).filter((x): x is string => x !== undefined).map(decodeURIComponent));
      const one = help().find(x => x.at.test(ctx.path));
      return one ? guide(`${one.id}:1`, one.title, one.steps) : undefined;
    }
    notFound(host);
    return undefined;
  };
}
