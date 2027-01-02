// When an event or a to-do tells its people of itself: the minutes before, in words, and the choices of its form
// (src/portal/alarms.py, docs/calendar.md "Alarms"). 0 is the moment itself. For a day without an hour the minutes count from its
// midnight, so -540 is nine that morning. `others`: alarms a phone set that no number says; they stand as long as nothing is chosen.

import { t } from './i18n';

const TIMED = [0, 5, 10, 30, 60, 1440];
const WHOLE = [-540, 360, 900, 6 * 1440 + 900];  // nine that day · six the evening before · nine the morning before · nine a week before
const two = (n: number) => String(n).padStart(2, '0');

function one(n: number, allday: boolean): string {
  if (allday) {
    const days = Math.max(0, Math.ceil(n / 1440)), at = ((-n % 1440) + 1440) % 1440, clock = `${two(Math.floor(at / 60))}:${two(at % 60)}`;
    return days ? t('{n}일 전 {clock}', { n: days, clock }) : t('그날 {clock}', { clock });
  }
  return !n ? t('정각') : n % 1440 === 0 ? t('{n}일 전', { n: n / 1440 }) : n % 60 === 0 ? t('{n}시간 전', { n: n / 60 }) : t('{n}분 전', { n });
}

/** What is set, in words: '' where nothing is. */
export const alarmWords = (before: number[], others: number, allday: boolean): string =>
  [...before.map(n => one(n, allday)), ...(others ? [t('기기에서 정한 {n}개', { n: others })] : [])].join(', ');

/** The choices of a form, as [value, its words]; what is set stands first and is '' — nothing to write — whatever it is. */
export function alarmChoices(before: number[], others: number, allday: boolean): [string, string][] {
  const now = alarmWords(before, others, allday);
  const rest = [[], ...(allday ? WHOLE : TIMED).map(n => [n])].filter(x => others > 0 || String(x) !== String(before));
  const words = (x: number[]) => alarmWords(x, 0, allday) || t('알림 없음');
  return [['', now || t('알림 없음')], ...rest.map(x => [JSON.stringify(x), words(x)] as [string, string])];
}
