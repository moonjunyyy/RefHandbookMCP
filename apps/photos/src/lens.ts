// What the files of a place are among the photos, for the pages of the files: a folder that is a photo folder or in one, a picture,
// a zip of scans — each with the way to it here — and of a folder that is in none, the making of one.

import { api, late, prefs, tag } from '/auth/static/site.js';
import type { Lens, Way } from '/apps/site/shared/1/folder.js';
import { t } from './i18n';
import { labelOf, pageOf } from './paths';
import type { Where } from './paths';
import { above, under, zipOf } from './tree';

const PICTURE = /\.(?:jpe?g|jfif|png|webp|gif|bmp|tiff?|hei[cf]|avif)$/i;  // portal/photoindex.py PICTURES

const MOST = 5000;  // photos of a folder whose small pictures stand in the list

/** `ro`: nothing is made of what is only read. */
export async function files(place: string, { ro }: { ro: boolean }): Promise<Lens | null> {
  const libs = (await api('/photos/api/v1').get(`/at?place=${place}`)).libraries as Where[], on = prefs.apps.includes('photos');
  if (!libs.length && (!on || ro)) return null;
  /** The library a folder is in, the innermost; or the one new photos come to from it. */
  const of = (folder: string): Where | undefined => libs.filter(l => under(folder, l.path)).sort((a, b) => b.path.length - a.path.length)[0]
    ?? libs.find(l => l.inbox.some(x => x.startsWith('/') && under(folder, x.slice(1))));
  const at = (lib: Where, folder: string, more: Record<string, string> = {}): string => {
    const q = new URLSearchParams({ ...(labelOf(lib, folder) ? { folder: labelOf(lib, folder) } : {}), ...more });
    return `${pageOf(lib.id)}${q.size ? `?${q}` : ''}`;
  };
  return {
    async faces(dir) {
      const lib = of(dir);
      if (!lib || dir.split('/').some(x => x.startsWith('.'))) return null;
      const { photos, thumb } = await late(() => import('./lib')), ids = new Map<string, number>();
      for (let all = 1; ids.size < all && ids.size < MOST;) {
        const d = await photos.post(`/${lib.id}/find`, { folder: labelOf(lib, dir), order: 'name', offset: ids.size, n: 1000 });
        for (const p of d.photos) ids.set(p.name, p.id);
        all = d.photos.length ? d.total : 0;
      }
      return ids.size ? name => { const id = ids.get(name); return id === undefined ? null : thumb(lib.id, id); } : null;
    },
    note: path => libs.some(l => l.path === path) && tag(t('사진 폴더')),
    ways(path, kind): Way[] {
      if (path.split('/').some(x => x.startsWith('.'))) return [];
      const zip = zipOf(path) === path, lib = of(kind === 'dir' || zip ? path : above(path));
      if (kind === 'dir') return lib ? [{ label: t('사진으로 보기'), href: at(lib, path), first: true }] : on && !ro && path ? [{ label: t('사진 폴더로 만들기…'), run: async () => (await late(() => import('./make'))).makeOf(place, path) }] : [];
      if (!lib || kind !== 'file') return [];
      return zip ? [{ label: t('책으로 보기'), href: at(lib, path, { read: '1' }), first: true }] : PICTURE.test(path) ? [{ label: t('사진으로 보기'), href: at(lib, above(path), { at: path.slice(path.lastIndexOf('/') + 1) }), first: true }] : [];
    },
  };
}
