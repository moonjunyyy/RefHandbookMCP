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

export async function bring<T>(module: string): Promise<T> {
  let mod: T;
  try { mod = (await import(/* @vite-ignore */ module)) as T; } catch (e) { throw new NotBrought(module, e); }
  await Promise.all([speak(), ...((mod as { styles?: readonly string[] }).styles ?? []).map(x => dress(x))]);
  return mod;
}
