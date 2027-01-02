/** A day ('YYYY-MM-DD') as it is said from `today` (its key on the same clock): 오늘 · 내일 · 어제, a day of the coming week by
 * its name, else the day in words as R25 has it (12월 30일 수요일, the year only when it is not today's). The one way a day is
 * named over a group of rows (a to-do's day, the calendar's list, the heads of a list by date: web/shared/1/dated.ts) and
 * in a sentence about when. */
export declare function dayWord(day: string, today: string): string;
/** A moment: `12. 3. 03:10`, with its year when that is not this one. `zone`: the clock it is read on (a camera's own). */
export declare const moment: (d: Date, zone?: string) => string;
/** A day in figures: `12. 3.`, with its year when that is not this one. */
export declare const day: (d: Date) => string;
/** The hour alone: `03:10`. */
export declare const clock: (d: Date) => string;
/** A moment in a list looked through for what is new: today's by its hour, an older one by its day. */
export declare const brief: (d: Date) => string;
/** A moment the services say, in seconds; a dash when there is none. */
export declare const when: (ts: number | null | undefined) => string;
/** The whole of a moment, for the words that show when the pointer rests on a short one. */
export declare const whole: (d: Date) => string;
export declare const num: (n: number | null | undefined) => string;
/** A size in bytes as a person reads it: `1.4 MB`. */
export declare function size(n: number): string;
