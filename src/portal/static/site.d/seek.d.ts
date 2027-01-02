/** Letters as they are looked for and compared. */
export declare const plain: (text: string) => string;
/** Whether a row says every word of `text`: `seeker(field.value)?.(title, note, …)`; null where the field says nothing. */
export declare function seeker(text: string): ((...said: unknown[]) => boolean) | null;
