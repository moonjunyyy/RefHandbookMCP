// Where the folders of a library are in its storage place, and what the library calls them (portal/photoindex.py label, full): by
// the way from its own folder, and one outside it with a '/' first.

import { under } from './tree';

export interface Where { id: string; path: string; inbox: string[] }

/** What is a photo by its name (portal/photoindex.py PICTURES), and what is a book. */
export const PICTURE = /\.(?:jpe?g|jfif|png|webp|gif|bmp|tiff?|hei[cf]|avif)$/i, ZIP = /\.(?:zip|cbz)$/i;

export const pageOf = (id: string, page = ''): string => `/photos/${id}${page && `/${page}`}`;
export const labelOf = (lib: Pick<Where, 'path'>, path: string): string => (under(path, lib.path) ? path.slice(lib.path.length).replace(/^\//, '') : `/${path}`);
export const fullOf = (lib: Pick<Where, 'path'>, label: string): string => (label.startsWith('/') ? label.slice(1) : [lib.path, label].filter(Boolean).join('/'));
