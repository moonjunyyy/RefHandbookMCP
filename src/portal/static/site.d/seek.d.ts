/** A text folded as the seeker compares it. */
export declare const folded: (s: string) => string;
/** Whether a row says every word of `text` (all of them when it has none): `seeker(field.value)(title, note, …)`. */
export declare function seeker(text: string): (...said: unknown[]) => boolean;
