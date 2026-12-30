// A module an app publishes, brought when it is needed: its page, a widget, what it lends (docs/frame.md §1.8, §1.10). Every
// one is imported here and nowhere else, so each has its words, and what it is dressed in (`styles`), before anything of it is called.

import { speak, t } from './i18n';
import { dress } from './wear';

/** The module did not come, or asks the frame for what this window's frame does not have: the site was published anew since
 * the window was opened, or the network is away. The shell loads the address anew once, when it was in the middle of a visit. */
export class NotBrought extends Error {
  constructor(readonly module: string, override readonly cause: unknown) {
    super(t('이 화면의 파일이 오지 않았습니다. 새로 고침하면 다시 받습니다.'));
  }
}

const CAME = new Map<string, string>();  // a file of a publication -> as it was when this window had it first
const WAIT = 600;  // ms the site has to say whether a file is another now; a network slower than that is not waited for
const file = (address: string, cache: RequestCache): Promise<string> => fetch(address, { cache, credentials: 'same-origin' }).then(r => (r.ok ? r.text() : ''), () => '');

/** Remembers a file of the site as this window has it — an app's module, the shell's document (`/`) — for `anew`. What the
 * window was given is in the browser's cache: nothing is asked for it. */
export function had(address: string): void {
  if (!CAME.has(address)) void file(address, 'force-cache').then(x => { if (x) CAME.set(address, x); });
}
/** Whether the site was published anew since: that file is another now. A window holds its code for as long as it is open, and
 * would draw the next page by the code of before over the answers of now — a list that looked empty (portal-projects U64).
 * The shell asks as it goes from one page to the next (web/src/main.ts); as a rule the answer is "the same" (its ETag). The
 * file of a build names what it is made of by their content, so any change in the build is a change in it. */
export async function anew(address: string): Promise<boolean> {
  const was = CAME.get(address);
  if (was === undefined) return false;
  const now = await Promise.race([file(address, 'no-cache'), new Promise<string>(r => { window.setTimeout(r, WAIT, ''); })]);
  return !!now && now !== was;
}

export async function bring<T>(module: string): Promise<T> {
  let mod: T;
  try { mod = (await import(/* @vite-ignore */ module)) as T; } catch (e) { throw new NotBrought(module, e); }
  await Promise.all([speak(), ...((mod as { styles?: readonly string[] }).styles ?? []).map(x => dress(x))]);
  return mod;
}

/** A part of an app that is fetched when it is wanted: `(await late(() => import('./day'))).hours(…)`. What comes with it may
 * have words nobody had until now (the app's own, a shared module's): they are here before anything of it is called, which a
 * plain import() does not see to. */
export async function late<T>(load: () => Promise<T>): Promise<T> {
  const mod = await load();
  await speak();
  return mod;
}
