// Names that have a page of their own, as links to it (site-frame U56). A policy (a container), a preset, a key, a project, a person, a
// job is named on many pages; where each one's page is is said here once, so a page that names one writes the same link.

import { frame, h, link } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';

const seg = encodeURIComponent;
type Words = Child;

export const policyRef = (name: string, words: Words = name): HTMLElement => link(`/sandbox/containers/${seg(name)}`, words);
export const jobRef = (id: string, words: Words = id): HTMLElement => link(`/sandbox/jobs/${seg(id)}`, words);
export const presetRef = (name: string, words: Words = name): HTMLElement => link(`/agents/presets/${seg(name)}`, words);
export const projectRef = (cn: string, words: Words = cn): HTMLElement => link(`/projects/${seg(cn)}`, words);

/** A registered key, at its place in the list of keys (`here` brings it into view). */
export const keyRef = (ref: string, words: Words = ref): HTMLElement => link(`/agents/keys#${seg(ref)}`, words);

/** A person: their account's page for whoever may open it (the account app says who: its link to the users), else the name. */
export function userRef(uid: string): HTMLElement {
  const users = `${frame.portal}/admin/users`;
  const name = h('code', null, uid);
  return frame.cards.some(c => c.links.some(l => l.href === users)) ? link(`${users}/${seg(uid)}`, name) : name;
}

/** Where a path of the sandbox is among the person's files: the place that mounts it (GET /agents/api/v1/places). */
export function sandboxPathRef(places: Json[], path: string): HTMLElement {
  const words = h('code', null, path);
  const at = places.filter(p => p.status === 'ok').flatMap(p => (p.targets as string[]).map(t => ({ p, t: t.replace(/\/$/, '') })))
    .filter(x => path === x.t || path.startsWith(x.t + '/')).sort((a, b) => b.t.length - a.t.length)[0];
  if (!at) return words;
  const rest = path.slice(at.t.length + 1);
  return link(`/agents/files${at.p.id === 'work' ? '' : `/${seg(at.p.id)}`}${rest ? `?path=${seg(rest)}` : ''}`, words);
}

/** A text with the jobs it names (job:7ca36a2409) as links to their output. */
export function withJobs(text: string): Child[] {
  return text.split(/\b(job:[0-9a-f]{10})\b/).map((part, i) => (i % 2 ? jobRef(part) : part));
}

/** Bring the thing the address names after # into view: a list drawn after the page came has no place for it before. */
export function here(): void {
  if (location.hash) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView({ block: 'center' });
}
