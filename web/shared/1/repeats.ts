// How a thing that repeats says so, on every page that has one: the choices of its form, and any rule in words. The rule is
// iCalendar's RRULE, as far as the calendar service takes it (src/portal/caltime.py parse_rule): a FREQ, and with it INTERVAL,
// BYDAY for a weekly one, COUNT or UNTIL.

import { locale } from '/auth/static/site.js';
import { t } from './i18n';

const DAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'];
const EVERY: Record<string, [() => string, (n: string) => string]> = {
  DAILY: [() => t('매일'), n => t('{n}일마다', { n })], WEEKLY: [() => t('매주'), n => t('{n}주마다', { n })],
  MONTHLY: [() => t('매달'), n => t('{n}달마다', { n })], YEARLY: [() => t('매년'), n => t('{n}년마다', { n })],
};
const weekday = (d: string) => new Date(2024, 0, 1 + DAYS.indexOf(d)).toLocaleDateString(locale(), { weekday: 'short' });  // that day was a Monday

/** A rule in words, all it says: '' where there is none, the rule itself where it cannot be read. */
export function repeats(rule: string): string {
  const says = Object.fromEntries(rule.split(';').filter(Boolean).map(x => x.split('=') as [string, string]));
  const { FREQ, INTERVAL, BYDAY, COUNT, UNTIL, ...rest } = says;
  if (!rule) return '';
  if (!EVERY[FREQ] || Object.keys(rest).length) return rule;
  const [each, every] = EVERY[FREQ];
  const last = UNTIL && new Date(UNTIL.replace(/^(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)Z)?$/, (_, y, m, d, H, M, S) => `${y}-${m}-${d}T${H ? `${H}:${M}:${S}Z` : '00:00:00'}`));
  return [[INTERVAL && INTERVAL !== '1' ? every(INTERVAL) : each(), BYDAY && BYDAY.split(',').map(weekday).join('·')].filter(Boolean).join(' '),
    COUNT && t('모두 {n}번', { n: COUNT }), last && t('{day}까지', { day: last.toLocaleDateString(locale(), { year: 'numeric', month: 'short', day: 'numeric' }) })].filter(Boolean).join(', ');
}

/** The choices of a form, as [rule, its words]; the rule there is already stands among them, whatever it is. */
export const repeatChoices = (now = ''): [string, string][] =>
  ['', ...Object.keys(EVERY).map(f => `FREQ=${f}`)].concat(now).filter((r, i, all) => all.indexOf(r) === i).map(r => [r, repeats(r) || t('반복 없음')]);
