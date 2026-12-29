// A document of Hangul (.hwp, .hwpx), page by page as it is laid out (hwp-worker.ts).

import { t } from '../i18n';
import { bytesOf, Said, whenGone } from '../viewer';
import type { Draw } from '../viewer';
import { paper } from './paper';
import { reel } from './reel';

const LOCKED = /비밀번호|password/i;  // i18n: data — what rhwp says of a document that has a password

export const draw: Draw = async (host, file) => {
  const bytes = await bytesOf(file), thread = new Worker(new URL('./hwp-worker.ts', import.meta.url), { type: 'module' });
  const waiting = new Map<number, { done(said: never): void; fail(e: Error): void }>();
  let n = 0;
  const ask = <T>(what: { open?: ArrayBuffer; page?: number }): Promise<T> => new Promise((done, fail) => { waiting.set(++n, { done, fail }); thread.postMessage({ n, ...what }, what.open ? [what.open] : []); });
  thread.addEventListener('message', ev => { const x = waiting.get(ev.data.n); waiting.delete(ev.data.n); if (ev.data.wrong) x?.fail(new Error(ev.data.wrong)); else x?.done(ev.data.said as never); });
  thread.addEventListener('error', ev => { for (const x of waiting.values()) x.fail(new Error(ev.message)); waiting.clear(); });
  whenGone(host, () => thread.terminate());

  const sizes = await ask<[number, number][]>({ open: bytes }).catch(e => { thread.terminate(); throw LOCKED.test(e.message) ? new Said(t('암호가 걸린 문서입니다. 내려받아 여세요.')) : e; });
  const at = reel(host), p = await paper(at.ground, file.name, '.page { background: var(--paper); margin: 0 auto 12px; box-shadow: 0 0 0 1px var(--paper-edge); } .page:last-child { margin-bottom: 0; }');
  const pages = sizes.map(([width, height]) => {
    const el = p.doc.createElement('div');
    el.className = 'page';
    el.style.width = `${width}px`;
    el.style.height = `${height}px`;
    el.attachShadow({ mode: 'open' });  // a page names its parts for itself: another's of the same name is not meant
    p.pages.append(el);
    return el;
  });
  const near = new Set<number>();
  at.run({ pages, frame: p.frame, wide: Math.max(...sizes.map(s => s[0])), apply: p.apply,
    near: (i, on) => {
      const root = pages[i].shadowRoot!;
      if (!on) { near.delete(i); root.innerHTML = ''; return; }
      near.add(i);
      void ask<string>({ page: i }).then(picture => {
        if (!near.has(i)) return;
        root.innerHTML = picture;  // in a document that runs no script
        const drawn = root.querySelector('svg');
        if (drawn) { drawn.style.display = 'block'; drawn.setAttribute('width', '100%'); drawn.setAttribute('height', '100%'); }
      }).catch(e => console.warn(file.path, i + 1, e));
    } });
};
