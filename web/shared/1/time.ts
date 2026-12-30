// How long something takes, as it is said: 45분, 1시간 30분.

import { locale } from '/auth/static/site.js';
import { t } from './i18n';

export function timeWord(minutes: number): string {
  const hours = Math.floor(minutes / 60), rest = Math.round(minutes % 60);
  return hours && rest ? t('{h}시간 {m}분', { h: hours, m: rest }) : hours ? t('{h}시간', { h: hours }) : t('{m}분', { m: rest });
}

/** How long something took, from its seconds: 0.4초, 1분 15초, 2시간 10분. */
export function lastWord(seconds: number): string {
  if (seconds < 9.95) return t('{n}초', { n: (Math.round(seconds * 10) / 10).toLocaleString(locale()) });
  const s = Math.round(seconds);
  return s < 60 ? t('{n}초', { n: s }) : s < 3600 && s % 60 ? t('{m}분 {s}초', { m: Math.floor(s / 60), s: s % 60 }) : timeWord(s / 60);
}
