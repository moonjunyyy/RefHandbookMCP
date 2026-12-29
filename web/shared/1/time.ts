// How long something takes, as it is said: 45분, 1시간 30분.

import { t } from './i18n';

export function timeWord(minutes: number): string {
  const hours = Math.floor(minutes / 60), rest = Math.round(minutes % 60);
  return hours && rest ? t('{h}시간 {m}분', { h: hours, m: rest }) : hours ? t('{h}시간', { h: hours }) : t('{m}분', { m: rest });
}
