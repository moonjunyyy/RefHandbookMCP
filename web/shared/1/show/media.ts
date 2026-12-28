// A film or a sound: the browser's own player.

import { h, replace } from '/auth/static/site.js';
import { viewOf } from '../viewer';
import type { Draw } from '../viewer';

export const draw: Draw = (host, file) => {
  replace(host, h(viewOf(file.name) === 'film' ? 'video' : 'audio', { class: 'file-shown', src: file.raw(), controls: true, preload: 'metadata', playsinline: true }));
};
