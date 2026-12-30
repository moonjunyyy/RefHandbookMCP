/** What a row of a sortable list is taken by, and what makes it a row of it: a child without one stays where it is. `name`
 * is what the row is called. */
export declare const grip: (name: string) => HTMLButtonElement;
/** Makes the children of `list` that have a grip go where they are carried. They are moved in the page already when `moved`
 * is told (from which turn to which, among those rows), and it may draw them again. */
export declare function sortable<E extends HTMLElement>(list: E, moved: (from: number, to: number) => void): E;
