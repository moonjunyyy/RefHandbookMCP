// The chat (/chat, /chat/<id>): the person's conversations with a language model — the one the site runs on another host,
// where this host reaches it (docs/inference.md), or one on the person's own API keys, answered by a run of the agents
// (onkey.ts, §6). Beside the one open, the list of them — newest first, each name its link, each row's menu (rename,
// delete) — under '새 대화'. The one open: its head (its name, the model that answers, its settings and its menu), its
// turns (the person's as written, the model's as the notes render markdown, without HTML) and the composer under them.
// The site's model's answer is drawn as it comes (server-sent events); a key's as its run writes it (the block answers
// first, then does the handbook's work, the run's progress shown under it: once it has answered the person may go on, and
// the handbook's work goes on under the answer), and the run goes on if the page is left (the conversation, opened again,
// follows it). Pictures and files are attached to a turn (첨부…, pasted, dropped on the
// composer) for a key's model: they go to the person's sandbox and stay shown under the turn; the site's model takes text.
// '멈추기' or Esc ends either, and what came stays, marked. A turn that could not be answered says why beside a way to
// send it again: what was written is never lost. A turn of the person's is written again in its place ('편집'), a
// model's answered again ('다시 생성'): either is a new version of the conversation from there on, and the ones before it stay
// and are gone back to under the turn (‹ 2/3 ›); '여기서 새 대화로' starts another conversation with the turns up to that
// one. The conversations, their settings and the settings a new one starts with are the person's own, in the app's store.

import { ago, button, dialog, flash, frame, go, h, help, href, keys, link, main, menuButton, message, meta, onMenu, pageHead, primaryLink, replace, tag, title } from '/auth/static/site.js';
import type { AppContext, MenuItem, MenuSection } from '/auth/static/site.js';
import { beside } from '/apps/site/shared/1/beside.js';
import { dated } from '/apps/site/shared/1/dated.js';
import { n_, t } from './i18n';
import { pick as pickFiles, upload } from '/apps/site/shared/1/upload.js';
import { Asks, begin, blockOf, cancel, ENDED, fileHref, follow as track, goalOf, GRANT_OF, LIMIT_NAMES, offered, person, sandboxes, stepsOf, UPLOADS } from './onkey';
import { limitOf, limitWords } from '/apps/site/shared/1/limits.js';
import type { Attached, Limits, OnKey, Offered, Sampling } from './onkey';

const API = '/chat/api/v1';  // the inference server's /v1/, through the site (app.toml)
const LIST = 'chats';
const DEFAULTS = 'settings';
const PRESETS = 'presets';  // the person's own presets of the instruction, a key of their store

/** How a conversation is answered; an empty field leaves it to the server. `on`: the model on one of the person's keys
 * that answers, null the site's own; not said: the site's where this host reaches it, else the first key's first model.
 * Temperature, top_p and max_tokens go to the one that answers: the site's model, or a key's model (its provider's
 * names; a value a model refuses is left out for it, agents/providers.py), which also takes the run's limits and, on a
 * provider that has them, its safety thresholds. The settings dialog shows what goes to the one that answers, and no other. */
interface Settings { system: string; temperature: number | null; top_p: number | null; max_tokens: number | null; on?: OnKey | null;
                    /** the sandbox a run on a key is under (a policy of the person's); not said: their usual one */
                    sandbox?: string;
                    /** a run's limits this conversation sets; one not said is the chat's declared one (app.toml [values]) */
                    run?: Partial<Limits>;
                    /** a provider's safety thresholds by category (Gemini's: providers.GEMINI_SAFETY); one not said is the model's */
                    safety?: Record<string, Record<string, string>>;
                    /** a provider's settings of the pictures its models make (Gemini's: providers.GEMINI_IMAGE), kept as the
                     * safety thresholds are; one not said is the model's */
                    image?: Record<string, Record<string, string>> }
/** A preset of the instruction: the site's (presets/presets.json beside the app's module: its text in `file`) or the
 * person's own (`system`). */
interface Preset { id?: string; title: string; about?: string; file?: string; system?: string }
/** A turn. An answer says the model that wrote it (`by`), and on a key the run that did (`run`): `pending` while it is
 * not answered yet, `writing` once it is and the run goes on (the handbook's work) — each kept, so that the conversation,
 * opened again, follows the run on to its end; `outcome` where the run handed in less than an answer (partial, failed). */
interface Turn {
  role: 'user' | 'assistant'; content: string; at: number; stopped?: boolean; cut?: boolean; error?: string;
  by?: string; run?: string; pending?: boolean; writing?: boolean; outcome?: string;
  /** What the model on a key showed of its thinking while it answered (app.toml [values] thinking). */
  thinking?: string;
  /** What the person attached to it, in their sandbox (onkey.ts). */
  files?: Attached[];
  /** The other versions of the conversation from this turn on, each its turns from one of this turn's role on; `ver` this
   * one's place among them all (alts and it, in the order they were made); `from` the version shown before this one was
   * made, shown again if this one comes to nothing. */
  alts?: Turn[][]; ver?: number; from?: number;
}
/** `session`: the RefHandbook session its last turn on a key worked in, which the next goes on from (onkey.ts). */
interface Chat { id: string; title: string; created: number; updated: number; settings: Settings; messages: Turn[]; session?: string;
  /** What the person had said of themselves when its first turn was sent (onkey.person): in front of the site model's
   * system message for the whole conversation, so the server's cache keeps the same start (local-inference U64). A key's
   * model is told it by the runner. */
  person?: string }
interface Listed { id: string; title: string; updated: number }

const NONE: Settings = { system: '', temperature: null, top_p: null, max_tokens: null };
const keyOf = (id: string) => `c.${id}`;
const hrefOf = (id: string) => `/chat/${id}`;
const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const titleOf = (text: string, n: number) => {
  const line = text.trim().split('\n')[0].trim();
  return line.length > n ? `${line.slice(0, n - 1)}…` : line || t('새 대화');
};
const coarse = () => window.matchMedia('(pointer: coarse)').matches;
const sizeOf = (n: number): string => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);
const isPicture = (f: Attached): boolean => f.type.startsWith('image/');  // shown as one; the model is shown those it takes

/** What the chat declares for itself (app.toml [values], docs/apps.md): the name of a conversation (the first words, as
 * many as title_chars; written by hand, as long as title_max), the files of one turn, and of a run on a key its model turns, how often the runner writes
 * what is being written (live) and this page looks at it (look), in seconds, and whether the model shows its thinking.
 * Each is read by name; none is written in this code. */
interface Values extends Asks { title_chars: number; title_max: number; files: number; look: number }
const KINDS: Record<keyof Values, 'number' | 'boolean' | 'string'> = { title_chars: 'number', title_max: 'number', files: 'number', steps: 'number',
                                                             live: 'number', look: 'number', thinking: 'boolean', effort: 'string',
                                                             tokens: 'number', cost: 'number', team: 'boolean', agents: 'number',
                                                             spawns: 'number', depth: 'number', context: 'string',
                                                             handoff: 'string', retention: 'string', reply_by: 'number',
                                                             wait: 'number' };
/** The words of a run's context, handoff and retention and of their choices, as the approval form says them
 * (apps/refhandbook grant.ts LEVEL); a choice not here is shown by its name. */
const LEVEL_WORDS: Record<string, string> = {
  context: n_('문맥'), handoff: n_('전달'), retention: n_('보관'), full: n_('전체'), trim: n_('오래된 출력 정리'), digest: n_('주기적 요약'),
  minimal: n_('최소'), refs: n_('id만'), all: n_('모두 보관'), verified: n_('검증된 것만'), exits: n_('결과만'), purge: n_('결과 외 지우기') };
const level = (w: string): string => (LEVEL_WORDS[w] ? t(LEVEL_WORDS[w]) : w);
/** A run's values a conversation sets as numbers: the grant's, named and bounded as every form of a run's limits names them
 * (web/shared/1/limits.ts, by onkey GRANT_OF), and the block's reply_by. */
const NUMBERS = ['steps', 'tokens', 'cost', 'agents', 'spawns', 'depth', 'wait', 'reply_by'] as const;
type Numbered = (typeof NUMBERS)[number];
const limitNamed = (k: Numbered) => (k === 'reply_by' ? { words: t('답을 재촉하는 차례 (0: 없음)'), min: 0, fraction: false }
  : { words: limitWords(GRANT_OF[k]), min: limitOf(GRANT_OF[k])?.min ?? 0, fraction: !!limitOf(GRANT_OF[k])?.fraction });
/** A provider's safety category and threshold, in words; one not here is shown by its API name. */
const SAFETY_WORDS: Record<string, string> = {
  HARM_CATEGORY_HARASSMENT: n_('괴롭힘'), HARM_CATEGORY_HATE_SPEECH: n_('혐오 발언'), HARM_CATEGORY_SEXUALLY_EXPLICIT: n_('성적인 내용'),
  HARM_CATEGORY_DANGEROUS_CONTENT: n_('위험한 내용'), HARM_CATEGORY_JAILBREAK: n_('탈옥 시도'),
  OFF: n_('끔'), BLOCK_NONE: n_('막지 않음'), BLOCK_ONLY_HIGH: n_('높음만 막음'), BLOCK_MEDIUM_AND_ABOVE: n_('중간 이상 막음'), BLOCK_LOW_AND_ABOVE: n_('낮음 이상 막음') };
const said = (w: string): string => (SAFETY_WORDS[w] ? t(SAFETY_WORDS[w]) : w);
/** A provider's image setting, in words (providers.GEMINI_IMAGE); one not here is shown by its API name. */
const IMAGE_WORDS: Record<string, string> = { aspect_ratio: n_('종횡비'), image_size: n_('크기') };
/** A key's model's sampling from the settings: the ones set, by the runner's names (flows: sampling). */
const samplingOf = (s: Settings): Sampling => ({ ...(s.temperature != null ? { temperature: s.temperature } : {}),
  ...(s.top_p != null ? { top_p: s.top_p } : {}), ...(s.max_tokens != null ? { max_output: s.max_tokens } : {}) });
function valuesOf(ctx: AppContext): Values {
  const missing = Object.entries(KINDS).filter(([k, kind]) => typeof ctx.values[k] !== kind).map(([k, kind]) => `${k} (${kind})`);
  if (missing.length) throw new Error(`apps/inference/app.toml [values] has no ${missing.join(', ')}`);
  return Object.fromEntries(Object.keys(KINDS).map(k => [k, ctx.values[k]])) as unknown as Values;
}

// ── versions: a conversation is the line of turns shown; where it was written or answered again, the turn that begins the
// line from there on holds the other lines (Turn.alts), and what is sent is only the line shown ──
const bare = (v: Turn[]): Turn[] => { delete v[0].alts; delete v[0].ver; delete v[0].from; return v; };
/** The versions of the conversation from turn `i` on, in order: the one shown, as it stands, among the others. */
function versionsAt(c: Chat, i: number): { all: Turn[][]; shown: number } {
  const head = c.messages[i];
  const all = [...(head.alts ?? [])];
  const shown = Math.min(head.ver ?? all.length, all.length);
  all.splice(shown, 0, c.messages.slice(i));
  return { all: all.map(bare), shown };
}
/** Show `all[j]` from turn `i` on: the others go under its first turn. */
function lay(c: Chat, i: number, all: Turn[][], j: number): void {
  const next = all[j];
  const others = all.filter((_, k) => k !== j);
  if (others.length) { next[0].alts = others; next[0].ver = j; }
  c.messages.splice(i, c.messages.length, ...next);
}
/** `fresh` begins a new version of the conversation from turn `i` on (at its end: it is only the next turn). */
function newVersion(c: Chat, i: number, fresh: Turn): void {
  if (i >= c.messages.length) { c.messages.push(fresh); return; }
  const { all, shown } = versionsAt(c, i);
  c.messages.splice(i, c.messages.length, fresh);
  fresh.alts = all; fresh.ver = all.length; fresh.from = shown;
}
/** Take away `x`, which came to nothing; where it began a version, the one shown before it is again. True then. */
function dropTurn(c: Chat, x: Turn): boolean {
  const i = c.messages.indexOf(x);
  if (i < 0) return false;
  if (!x.alts?.length) { c.messages.splice(i, 1); return false; }
  const all = x.alts.map(bare);
  lay(c, i, all, Math.min(x.from ?? all.length - 1, all.length - 1));
  return true;
}

let render: ((text: string) => string) | null = null;
let math: { hasMath: (s: string) => boolean; loadMath: () => Promise<void> } | null = null;
async function renderer(): Promise<(text: string) => string> {
  if (!render) {
    const md = await import('/apps/site/shared/1/markdown.js');
    render = md.renderer({ note: () => null, raw: p => p });  // markdown-it with html: false: no HTML from the model
    math = { hasMath: md.hasMath, loadMath: md.loadMath };
  }
  return render;
}

/** The answer of a request that was refused, in the person's words: the inference server's own message when it said one. */
async function refusal(r: Response): Promise<string> {
  if (r.status === 401) return t('로그인이 끝났습니다 — 다시 로그인하세요.');
  if (r.status === 502 || r.status === 503 || r.status === 504) return t('추론서버에 닿지 않습니다 ({status}).', { status: r.status });
  try {
    const body = await r.json();
    const said = typeof body?.error === 'string' ? body.error : body?.error?.message;
    if (said) return t('추론서버가 거절했습니다: {why}', { why: String(said) });
  } catch { /* not JSON: nginx's own page */ }
  return t('추론서버가 답하지 않았습니다 ({status}).', { status: r.status });
}

function signIn(next: string): void {
  replace(main(), pageHead(t('대화')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=${encodeURIComponent(next)}`, t('로그인'))));
}

/** A conversation's page: the list beside it, the one open (none: a new one, saved at its first message). */
export async function chat(ctx: AppContext, id = ''): Promise<void> {
  title(t('대화'));
  keys([]);
  if (!frame.uid) { signIn(id ? hrefOf(id) : '/chat'); return; }
  const kept = ctx.store;
  const values = valuesOf(ctx);
  const held = await kept.keys();  // a first visit holds none: nothing is asked for that is not there
  const listed: Listed[] = (await kept.get<{ list: Listed[] }>(LIST, held))?.list ?? [];
  const defaults: Settings = { ...NONE, ...(await kept.get<Settings>(DEFAULTS, held) ?? {}) };
  let current: Chat | null = null;
  if (id) {
    current = await kept.get<Chat>(keyOf(id), held);
    if (!current) {
      replace(main(), pageHead(t('대화')), h('section', null, h('p', { class: 'reason' }, t('이 주소의 대화가 없습니다.')),
        h('p', { class: 'actions' }, link('/chat', t('새 대화')))));
      return;
    }
  }
  title(current ? `${current.title} · ${t('대화')}` : t('대화'));
  let model = '';  // the site's model, as its server says
  let siteHere = false;  // whether this host has a route to the site's server (app.toml: only where it is given)
  let siteWhy = '';  // why the site's server did not answer, where it is here
  let mine: Offered[] | null = null;  // the person's keys with their models; null: the agents are not reached
  let looked = false;
  let busy: AbortController | null = null;
  let boxes: ReturnType<typeof sandboxes> | null = null;  // the person's sandboxes, asked once
  const boxesOf = (): ReturnType<typeof sandboxes> => (boxes ??= sandboxes());
  let shelf: Promise<Preset[]> | null = null;  // the site's presets, read once
  const shelfOf = (): Promise<Preset[]> => (shelf ??= fetch(`${ctx.base}presets/presets.json`)
    .then(r => (r.ok ? r.json() : { presets: [] })).then((d: { presets?: Preset[] }) => d.presets ?? []).catch(() => []));
  const textOf = async (p: Preset): Promise<string> => p.system ?? (p.file ? (await fetch(`${ctx.base}presets/${p.file}`)).text() : '');

  // ── saving: the list and the conversation, each a key of the person's store ──
  const saveList = async (): Promise<void> => {
    if (!await kept.put(LIST, { list: listed })) flash('error', t('대화 목록을 계정에 남기지 못했습니다 — 이 브라우저에만 있습니다.'));
  };
  const save = async (c: Chat): Promise<void> => {
    c.updated = Date.now() / 1000;
    const at = listed.findIndex(x => x.id === c.id);
    if (at >= 0) listed.splice(at, 1);
    listed.unshift({ id: c.id, title: c.title, updated: c.updated });
    if (!await kept.put(keyOf(c.id), c)) {
      flash('error', t('이 대화를 계정에 남기지 못했습니다(대화가 너무 길거나 저장 자리가 다 찼습니다) — 이 브라우저에만 있습니다.'));
    }
    await saveList();
    drawList();
  };

  // ── the side: new, and the list ──
  const list = h('ul', { class: 'chat-list', 'aria-label': t('대화 목록') });
  const rename = async (x: Listed): Promise<void> => {
    const name = h('input', { type: 'text', name: 'title', required: true, maxlength: values.title_max, value: x.title, autofocus: true }) as HTMLInputElement;
    if (!await dialog(t('대화 이름'), h('div', { class: 'fields' }, h('label', null, t('이름'), name)), { ok: t('저장') })) return;
    const text = name.value.trim();
    if (!text) return;
    const c = current?.id === x.id ? current : await kept.get<Chat>(keyOf(x.id));
    if (!c) return;
    c.title = text;
    await save(c);
    if (current?.id === x.id) { heading.textContent = text; title(`${text} · ${t('대화')}`); }
  };
  const remove = async (x: Listed): Promise<void> => {
    if (!await dialog(t('대화 지우기'), h('p', null, t('{name} 을(를) 지웁니다. 되돌릴 수 없습니다.', { name: x.title })), { ok: t('지우기'), danger: true })) return;
    if (!await kept.drop(keyOf(x.id))) { flash('error', t('이 대화를 계정에서 지우지 못했습니다. 잠시 뒤 다시 지우세요.')); return; }
    const at = listed.findIndex(y => y.id === x.id);
    if (at >= 0) listed.splice(at, 1);
    await saveList();
    if (current?.id === x.id) go('/chat'); else drawList();
  };
  const rowMenu = (x: Listed): MenuSection[] => [{ title: x.title, items: [
    { label: t('이름 바꾸기…'), run: () => rename(x) },
    { label: t('지우기…'), danger: true, run: () => remove(x) }] }];
  function drawList(): void {
    const rows = listed.map(x => ({ el: onMenu(h('li', { class: x.id === current?.id ? 'current' : '', 'data-chat': x.id },
      link(hrefOf(x.id), x.title), meta(ago(x.updated * 1000))), () => rowMenu(x)), at: x.updated }));
    replace(list, ...rows.map(r => r.el));
    dated(list, rows);  // by the day or month they were last spoken in (site-frame U121)
    if (!listed.length) replace(list, h('li', { class: 'muted' }, t('아직 대화가 없습니다.')));
  }
  drawList();
  const aside = h('aside', { class: 'chat-side' }, list);

  // ── the conversation ──
  const heading = h('h2', null, current?.title ?? t('새 대화'));
  const status = h('p', { class: 'reason', hidden: true });
  const settings = (): Settings => current?.settings ?? defaults;
  /** Who answers: a model on one of the person's keys, null the site's own, undefined nobody (Settings.on). */
  const answerer = (): OnKey | null | undefined => {
    const on = settings().on;
    if (on) return on;
    if (siteHere) return null;
    const first = mine?.[0];
    return first ? { key: first.ref, model: first.models[0] } : undefined;
  };
  const nameOf = (on: OnKey | null | undefined): string => (on ? on.model : on === null ? model : '');
  const keyNamed = (ref: string): Offered | undefined => (mine ?? []).find(k => k.ref === ref);

  // the model that answers, among the site's and the person's keys' (each key a group of its models)
  const picker = h('select', { name: 'model', class: 'chat-model', 'aria-label': t('답하는 모델'), disabled: true },
    h('option', null, t('모델 확인 중'))) as HTMLSelectElement;
  let choices: (OnKey | null)[] = [];
  function drawPicker(): void {
    const on = answerer();
    choices = [];
    const option = (c: OnKey | null, label: string) => {
      choices.push(c);
      const same = c === null ? on === null : !!on && on.key === c.key && on.model === c.model;
      return h('option', { value: String(choices.length - 1), selected: same }, label);
    };
    const groups: HTMLElement[] = [];
    if (siteHere) groups.push(h('optgroup', { label: t('이 사이트') }, option(null, model || t('연결 안 됨'))));
    for (const k of mine ?? []) groups.push(h('optgroup', { label: `${k.provider} · ${k.label}` }, k.models.map(m => option({ key: k.ref, model: m }, m))));
    if (on && !(mine ?? []).some(k => k.ref === on.key && k.models.includes(on.model))) {
      groups.push(h('optgroup', { label: t('없는 키') }, option(on, `${on.model} (${on.key})`)));
    }
    replace(picker, ...(groups.length ? groups : [h('option', { value: '' }, t('답할 모델 없음'))]));
    picker.disabled = !choices.length || !!busy;
  }
  async function pick(c: OnKey | null): Promise<void> {
    defaults.on = c;  // as the settings are: the conversation's, and what a new one starts with
    if (!await kept.put(DEFAULTS, defaults)) flash('error', t('설정을 계정에 남기지 못했습니다 — 이 브라우저에만 있습니다.'));
    if (current) { current.settings = { ...current.settings, on: c }; await save(current); }
    drawStatus();
    if (!current?.messages.length) drawLog();
  }
  picker.addEventListener('change', () => { const c = choices[Number(picker.value)]; if (c !== undefined) void pick(c); });
  /** Under the head: why the one that answers cannot, or that nobody can. */
  function drawStatus(): void {
    status.hidden = true;
    attach.hidden = !answerer();  // a key's model sees what is attached; the site's takes text
    if (!looked) return;
    const on = answerer();
    if (on === null && siteWhy) replace(status, siteWhy, ' ', button(t('다시 시도'), () => look(), 'link'));
    else if (on === undefined && mine === null) replace(status, t('이 사이트의 모델도, 에이전트의 API 키도 닿지 않습니다.'), ' ', button(t('다시 시도'), () => look(), 'link'));
    else if (on === undefined) {
      const at = href('api-keys');  // the agents' page of keys (refhandbook's kind), where that app is in the site
      replace(status, t('답할 모델이 없습니다 — 에이전트에 API 키를 등록하면 그 모델로 답합니다.'), ' ', at && link(at, t('API 키')));
    }
    else return;
    status.hidden = false;
  }
  const chatMenu = (): MenuSection[] => [{ title: current?.title ?? t('새 대화'), items: [
    { label: t('설정…'), run: () => editSettings() },
    ...(current ? [{ label: t('이름 바꾸기…'), run: () => rename(listed.find(x => x.id === current!.id) ?? { id: current!.id, title: current!.title, updated: current!.updated }) },
                   { label: t('지우기…'), danger: true, run: () => remove({ id: current!.id, title: current!.title, updated: current!.updated }) }] : [])] }];
  const head = h('div', { class: 'chat-head' }, heading,
    h('div', { class: 'actions' }, picker, button(t('설정…'), () => editSettings(), 'secondary'), menuButton(chatMenu, t('대화 메뉴'))));
  const log = h('ol', { class: 'chat-log', 'aria-label': t('대화') });
  const field = h('textarea', { name: 'message', rows: 3, placeholder: t('메시지'), 'aria-label': t('메시지') }) as HTMLTextAreaElement;
  const send = h('button', { type: 'submit' }, t('보내기')) as HTMLButtonElement;
  const stop = h('button', { type: 'button', class: 'secondary', hidden: true }, t('멈추기')) as HTMLButtonElement;
  const attach = h('button', { type: 'button', class: 'secondary', hidden: true }, t('첨부…')) as HTMLButtonElement;
  const attached = h('ul', { class: 'chat-attached', 'aria-label': t('첨부한 파일'), hidden: true });
  let waiting: File[] = [];  // what the next turn carries, not sent yet
  function drawWaiting(): void {
    replace(attached, ...waiting.map((f, i) => {
      const drop = h('button', { type: 'button', class: 'link', 'aria-label': t('{name} 빼기', { name: f.name }) }, '×');
      drop.addEventListener('click', () => { waiting.splice(i, 1); drawWaiting(); });
      return h('li', null, h('span', { class: 'name' }, f.name), meta(sizeOf(f.size)), drop);
    }));
    attached.hidden = !waiting.length;
  }
  const take = (files: File[]): void => {
    if (!files.length) return;
    if (!answerer()) { flash('error', t('이 사이트의 모델은 글만 받습니다 — 첨부는 키의 모델이 봅니다.')); return; }
    waiting = [...waiting, ...files].slice(0, values.files);
    drawWaiting();
  };
  attach.addEventListener('click', async () => take((await pickFiles()).map(x => x.file)));
  const busyOn = (): AbortController => {
    const ctl = new AbortController();
    busy = ctl; send.hidden = true; stop.hidden = false; picker.disabled = true;
    log.classList.add('busy');  // a turn is not written again, answered again or taken elsewhere while one is answered
    return ctl;
  };
  const busyOff = (): void => {
    busy = null; send.hidden = false; stop.hidden = true; picker.disabled = !choices.length;
    log.classList.remove('busy');
  };
  const compose = h('form', { class: 'chat-compose' }, attached, field,
    h('div', { class: 'actions' }, help(coarse() ? t('보내기로 보냅니다.') : t('Enter 로 보내고, Shift+Enter 로 줄을 바꿉니다.')), h('span', null, attach, stop, send)));
  field.addEventListener('paste', ev => {  // a screenshot pasted is a picture attached
    const files = [...(ev.clipboardData?.files ?? [])];
    if (files.length) { ev.preventDefault(); take(files); }
  });
  compose.addEventListener('dragover', ev => { if (ev.dataTransfer?.types.includes('Files')) ev.preventDefault(); });
  compose.addEventListener('drop', ev => {
    const files = [...(ev.dataTransfer?.files ?? [])];
    if (files.length) { ev.preventDefault(); take(files); }
  });

  async function editSettings(): Promise<void> {
    const s = settings();
    const num = (name: string, value: number | null, attrs: Record<string, unknown>) =>
      h('input', { type: 'number', name, value: value ?? '', placeholder: t('서버 기본'), inputmode: 'decimal', ...attrs }) as HTMLInputElement;
    // the instruction is a text of its own, often long: the frame's long field (parts.css textarea.long) — as wide as the
    // dialog, which widens for it, and as high as what is written; the numbers share the row under it
    const system = h('textarea', { name: 'system', class: 'long', placeholder: t('예: 짧고 정확하게 답하세요.') }, s.system) as HTMLTextAreaElement;
    const temperature = num('temperature', s.temperature, { min: 0, max: 2, step: 0.05 });
    const topP = num('top_p', s.top_p, { min: 0, max: 1, step: 0.05 });
    const maxTokens = num('max_tokens', s.max_tokens, { min: 1, step: 1, inputmode: 'numeric' });
    // presets of the instruction: the site's and the person's own; one picked fills the field (nothing is kept until 저장)
    const [site, own, box] = await Promise.all([shelfOf(), kept.keys().then(have => kept.get<{ list: Preset[] }>(PRESETS, have)).then(x => x?.list ?? [])  /* a key not held is not asked for */, boxesOf()]);
    const mine = [...own];
    const pick = h('select', { name: 'preset', 'aria-label': t('프리셋') }) as HTMLSelectElement;
    const drawPick = (chosen = ''): void => {
      replace(pick, h('option', { value: '' }, t('프리셋에서 고르기…')),
        site.length ? h('optgroup', { label: t('이 사이트의 것') }, site.map((p, i) => h('option', { value: `site:${i}`, title: p.about ?? '' }, p.title))) : null,
        mine.length ? h('optgroup', { label: t('내 것') }, mine.map((p, i) => h('option', { value: `mine:${i}` }, p.title))) : null);
      pick.value = chosen;
      forget.disabled = !pick.value.startsWith('mine:');
    };
    const chosen = (): Preset | undefined => {
      const [from, i] = pick.value.split(':');
      return (from === 'site' ? site : from === 'mine' ? mine : [])[Number(i)];
    };
    const named = h('input', { type: 'text', name: 'preset-name', placeholder: t('이 프리셋의 이름'), maxlength: values.title_max, hidden: true }) as HTMLInputElement;
    const keep = button(t('프리셋으로 남기기…'), async () => {
      if (named.hidden) { named.hidden = false; named.value = chosen()?.title ?? ''; named.focus(); return; }
      const name = named.value.trim();
      if (!name || !system.value.trim()) { flash('error', t('이름과 시스템 지시가 있어야 남깁니다.')); return; }
      const at = mine.findIndex(p => p.title === name);
      if (at >= 0) mine.splice(at, 1, { title: name, system: system.value.trim() }); else mine.push({ title: name, system: system.value.trim() });
      if (!await kept.put(PRESETS, { list: mine })) { flash('error', t('프리셋을 계정에 남기지 못했습니다.')); return; }
      named.hidden = true;
      drawPick(`mine:${mine.findIndex(p => p.title === name)}`);
      flash('ok', t('프리셋 "{name}"을(를) 남겼습니다.', { name }));
    }, 'secondary');
    const forget = button(t('지우기'), async () => {
      const p = chosen();
      if (!p || !pick.value.startsWith('mine:')) return;
      mine.splice(mine.indexOf(p), 1);
      if (!await kept.put(PRESETS, { list: mine })) { flash('error', t('프리셋을 계정에 남기지 못했습니다.')); return; }
      drawPick();
    }, 'link');
    pick.addEventListener('change', async () => {
      forget.disabled = !pick.value.startsWith('mine:');
      const p = chosen();
      if (p) system.value = await textOf(p);
    });
    drawPick();
    // the sandbox a run on a key is under: what of the person's it mounts is in the block's shell (docs/inference.md §6)
    // what goes to the one that answers, and nothing else: the site's model takes the three numbers; a key's model the
    // sandbox its run is under, the run's limits (each blank one the chat's declared value, shown in it) and, where its
    // provider has them, the safety thresholds (a blank one the model's own)
    const who = answerer();
    const onKey = who ? keyNamed(who.key) : undefined;
    const provider = who ? who.key.split('/')[0] : '';
    const sandbox = who && box && box.list.length ? h('select', { name: 'sandbox' },
      h('option', { value: '' }, t('평소 것 ({name})', { name: box.usual })),
      box.list.map(x => h('option', { value: x.name }, `${x.name} — ${x.places.length ? x.places.join(', ') : t('내 폴더 없음')}`))) as HTMLSelectElement : null;
    if (sandbox) sandbox.value = s.sandbox && box?.list.some(x => x.name === s.sandbox) ? s.sandbox : '';
    const ran = s.run ?? {};
    const limitIn = Object.fromEntries(NUMBERS.map(k => [k,
      h('input', { type: 'number', name: `run-${k}`, value: ran[k] ?? '', min: limitNamed(k).min,
                   step: limitNamed(k).fraction ? 'any' : 1, inputmode: limitNamed(k).fraction ? 'decimal' : 'numeric',
                   placeholder: t('기본 {v}', { v: values[k] }) }) as HTMLInputElement])) as Record<Numbered, HTMLInputElement>;
    // the levels this model takes (its key's list), else every level; one the conversation set that this model does not take
    // stays chosen (the runner sends the nearest it takes), so a look at another model's settings does not drop it
    const taken = (who && onKey?.levels?.[who.model]) || box?.efforts || [];
    const levels = ran.effort && !taken.includes(ran.effort) ? [...taken, ran.effort] : taken;
    const effort = h('select', { name: 'run-effort' },
      h('option', { value: '' }, t('기본 ({v})', { v: values.effort || t('모델의 것') })),
      levels.map(l => h('option', { value: l }, l))) as HTMLSelectElement;
    effort.value = ran.effort && levels.includes(ran.effort) ? ran.effort : '';
    const kinds = ['context', 'handoff', 'retention'] as const;
    const levelIn = Object.fromEntries(kinds.map(k => {
      const x = h('select', { name: `run-${k}` }, h('option', { value: '' }, t('기본 ({v})', { v: level(values[k]) })),
        (box?.levels?.[k] ?? []).map(v => h('option', { value: v }, `${level(v)} (${v})`))) as HTMLSelectElement;
      x.value = ran[k] && box?.levels?.[k]?.includes(ran[k]) ? ran[k] : '';
      return [k, x];
    })) as Record<(typeof kinds)[number], HTMLSelectElement>;
    const team = h('input', { type: 'checkbox', name: 'run-team', checked: ran.team ?? values.team }) as HTMLInputElement;
    const helpersBy = (): void => { for (const k of ['agents', 'spawns', 'depth'] as const) limitIn[k].disabled = !team.checked; };
    team.addEventListener('change', helpersBy);
    helpersBy();
    const filters = who ? box?.filters?.[provider] : undefined;
    const setSafety = s.safety?.[provider] ?? {};
    const safety = filters ? Object.fromEntries(filters.categories.map(c => {
      const x = h('select', { name: `safety-${c}`, title: c }, h('option', { value: '' }, t('모델의 기본')),
        filters.thresholds.map(v => h('option', { value: v, title: v }, said(v)))) as HTMLSelectElement;  // the API's name on hover: the words fit the narrow box
      x.value = setSafety[c] && filters.thresholds.includes(setSafety[c]) ? setSafety[c] : '';
      return [c, x];
    })) as Record<string, HTMLSelectElement> : null;
    // the pictures its models make, where its provider has settings of them: drawn and kept as the safety thresholds are
    const imaging = who ? box?.images?.[provider] : undefined;
    const setImage = s.image?.[provider] ?? {};
    const image = imaging ? Object.fromEntries(Object.entries(imaging).map(([k, vs]) => {
      const x = h('select', { name: `image-${k}` }, h('option', { value: '' }, t('모델의 기본')), vs.map(v => h('option', { value: v }, v))) as HTMLSelectElement;
      x.value = setImage[k] && vs.includes(setImage[k]) ? setImage[k] : '';
      return [k, x];
    })) as Record<string, HTMLSelectElement> : null;
    const limitLabel = (k: Numbered) => h('label', null, limitNamed(k).words, limitIn[k]);
    const body = h('div', null,
      h('div', { class: 'chat-presets' }, pick, named, keep, forget),
      h('label', null, t('시스템 지시'), system),
      who !== undefined && h('div', { class: 'fields' },
        h('label', null, t('온도'), temperature),
        h('label', null, 'top_p', topP),
        h('label', null, t('최대 토큰'), maxTokens)),
      who === null && h('p', { class: 'small' }, t('비운 칸은 추론서버의 기본값을 씁니다. 새 대화는 여기서 마지막으로 정한 설정으로 시작합니다.')),
      who && h('p', { class: 'small' }, t('비운 칸은 그 공급자의 기본값입니다. 모델이 받지 않는 값(예: 새 Claude 에 온도와 top_p 를 함께)은 그 모델에서 빼고 보냅니다.')),
      who && [
        sandbox && h('label', null, t('샌드박스'), sandbox,
          h('span', { class: 'small muted' }, t('키의 모델이 쓰는 샌드박스: 거기 붙은 내 폴더(/Workspace 등)를 그 모델이 셸로 엽니다.'))),
        h('h3', null, t('실행')),
        h('div', { class: 'fields' }, limitLabel('steps'), h('label', null, t('사고 수준'), effort), limitLabel('tokens'), limitLabel('cost')),
        h('div', { class: 'fields' }, limitLabel('reply_by'), limitLabel('wait')),
        h('label', { class: 'check' }, team, ' ', t('하위 에이전트를 부른다 (같은 키 · 모델)')),
        h('div', { class: 'fields' }, limitLabel('agents'), limitLabel('spawns'), limitLabel('depth')),
        h('div', { class: 'fields' }, kinds.map(k => h('label', null, level(k), levelIn[k]))),
        h('p', { class: 'small' }, t('비운 칸은 이 사이트가 정한 값(회색 글씨)을 씁니다. 새 대화는 여기서 마지막으로 정한 설정으로 시작합니다.')),
        safety && [
          h('h3', null, t('안전 설정')),
          h('div', { class: 'fields' }, Object.entries(safety).map(([c, x]) => h('label', null, said(c), x))),
          h('p', { class: 'small' }, t('비운 범주는 모델의 기본을 따릅니다. 어떤 설정으로도 풀리지 않는 보호는 늘 남습니다.'))],
        image && [
          h('h3', null, t('그림')),
          h('div', { class: 'fields' }, Object.entries(image).map(([k, x]) => h('label', null, IMAGE_WORDS[k] ? t(IMAGE_WORDS[k]) : k, x))),
          h('p', { class: 'small' }, t('그림을 그리는 모델이 받습니다. 비운 칸은 모델의 기본이고, 받지 않는 모델에는 빼고 보냅니다.'))]],
      who === undefined && h('p', { class: 'small' }, t('답할 모델이 없어 시스템 지시만 남깁니다.')));
    if (!await dialog(t('대화 설정'), body, { ok: t('저장') })) return;
    const read = (x: HTMLInputElement): number | null => (x.value.trim() === '' || !Number.isFinite(Number(x.value)) ? null : Number(x.value));
    // a run's limit that is blank, or the declared one ticked as it is, is not the conversation's: the declaration speaks
    const run: Partial<Limits> = who ? Object.fromEntries([
      ...NUMBERS.filter(k => read(limitIn[k]) !== null).map(k => [k, read(limitIn[k])]),
      ...(effort.value ? [['effort', effort.value]] : []), ...kinds.filter(k => levelIn[k].value).map(k => [k, levelIn[k].value]),
      ...(team.checked !== values.team ? [['team', team.checked]] : [])]) as Partial<Limits> : (s.run ?? {});
    const filtered = safety ? Object.fromEntries(Object.entries(safety).filter(([, x]) => x.value).map(([c, x]) => [c, x.value])) : null;
    const safetyNext = { ...(s.safety ?? {}) };
    if (filtered) { if (Object.keys(filtered).length) safetyNext[provider] = filtered; else delete safetyNext[provider]; }
    const imaged = image ? Object.fromEntries(Object.entries(image).filter(([, x]) => x.value).map(([k, x]) => [k, x.value])) : null;
    const imageNext = { ...(s.image ?? {}) };
    if (imaged) { if (Object.keys(imaged).length) imageNext[provider] = imaged; else delete imageNext[provider]; }
    const next: Settings = { ...s, system: system.value.trim(),
                             ...(who !== undefined ? { temperature: read(temperature), top_p: read(topP), max_tokens: read(maxTokens) } : {}),
                             ...(sandbox ? { sandbox: sandbox.value } : {}), run, safety: safetyNext, image: imageNext };
    Object.assign(defaults, next);
    if (!await kept.put(DEFAULTS, defaults)) flash('error', t('설정을 계정에 남기지 못했습니다 — 이 브라우저에만 있습니다.'));
    if (current) { current.settings = { ...next }; await save(current); }
  }

  // a conversation goes on at its end: what is sent is seen there, and its answer as it comes, until the reader goes back up
  let follow = false;
  const root = document.documentElement;
  const toEnd = (): void => window.scrollTo(0, root.scrollHeight);
  new ResizeObserver(() => { if (follow) toEnd(); }).observe(log);

  // ── turns ──
  async function drawText(el: HTMLElement, turn: Turn): Promise<void> {
    if (turn.role === 'user') { el.textContent = turn.content; return; }
    const md = await renderer();
    if (math?.hasMath(turn.content)) await math.loadMath();
    el.innerHTML = md(turn.content);  // markdown without HTML (markdown-it, html: false)
  }
  /** What the model showed of its thinking, folded above its answer (opened, it stays open as more comes). */
  async function drawThinking(item: HTMLElement, turn: Turn): Promise<void> {
    let box = item.querySelector<HTMLDetailsElement>('.chat-thinking');
    if (!turn.thinking) { box?.remove(); return; }
    if (!box) {
      box = h('details', { class: 'chat-thinking' }, h('summary', null, t('생각')), h('div', { class: 'note-body small' })) as HTMLDetailsElement;
      item.querySelector('.chat-text')?.before(box);
    }
    const md = await renderer();
    if (math?.hasMath(turn.thinking)) await math.loadMath();
    (box.lastElementChild as HTMLElement).innerHTML = md(turn.thinking);
  }
  /** What is done with turn `i`: written again (the person's), answered again (the model's), taken to a new conversation. */
  const turnActs = (turn: Turn, i: number): (MenuItem & { label: string })[] => turn.pending ? [] : [
    ...(turn.role === 'user' ? [{ label: t('편집'), run: () => editTurn(i) }] : []),
    ...(turn.role === 'assistant' && current?.messages[i - 1]?.role === 'user' ? [{ label: t('다시 생성'), run: () => regenerate(i) }] : []),
    { label: t('여기서 새 대화로'), run: () => branchAt(i) },
  ];
  function turnItem(turn: Turn, i: number): HTMLElement {
    const text = h('div', { class: turn.role === 'assistant' ? 'chat-text note-body' : 'chat-text' });
    void drawText(text, turn);
    const n = (turn.alts?.length ?? 0) + 1;
    const k = Math.min(turn.ver ?? n - 1, n - 1);
    const step = (label: string, aria: string, to: number) => {
      const b = button(label, () => switchTo(i, to), 'link');
      b.setAttribute('aria-label', aria);
      b.disabled = to < 0 || to >= n;
      return b;
    };
    const acts = h('span', { class: 'chat-acts' },
      n > 1 && h('span', { class: 'chat-ver' }, step('‹', t('앞 판'), k - 1), h('span', null, `${k + 1}/${n}`), step('›', t('다음 판'), k + 1)),
      turnActs(turn, i).map(a => button(a.label, () => a.run(), 'link')));
    const files = turn.files?.length ? h('div', { class: 'chat-files' }, turn.files.map(f => isPicture(f)
      ? h('a', { href: fileHref(f.path), target: '_blank', rel: 'noopener', class: 'chat-picture' }, h('img', { src: fileHref(f.path), alt: f.name, loading: 'lazy' }))
      : h('a', { href: fileHref(f.path), target: '_blank', rel: 'noopener', class: 'chat-file' }, f.name, ' ', meta(sizeOf(f.size))))) : null;
    const item = h('li', { class: 'chat-turn', 'data-role': turn.role, 'data-at': String(i) },
      h('p', { class: 'chat-who' }, h('span', null, turn.role === 'user' ? t('나') : turn.by || model || t('모델')), acts), text, files,
      turn.stopped && tag(t('멈춤')), turn.cut && tag(t('길이 한도에서 끊김')),
      turn.outcome === 'partial' && tag(t('일부만')), turn.outcome === 'failed' && tag(t('답하지 못함')));
    if (turn.thinking) void drawThinking(item, turn);
    if (turn.run) {  // the run that answers: how far it is while it goes on, and its page (what its agent did)
      item.dataset.run = turn.run;
      if (turn.pending) item.setAttribute('aria-busy', 'true');
      const at = href('run', turn.run);  // the run's page (refhandbook's kind)
      const going = turn.pending || turn.writing;
      item.append(h('p', { class: 'chat-run small muted' },
        going && h('span', { class: 'chat-run-state' }, turn.pending ? t('실행을 기다리는 중') : t('답했습니다 · 핸드북에 적는 중')),
        going && at && ' · ', at && link(at, t('실행 보기'))));
    }
    if (turn.error) {
      item.append(h('p', { class: 'reason' }, turn.error),
        h('p', { class: 'actions' }, button(t('다시 시도'), () => ask(turn), 'secondary')));
    }
    onMenu(item, () => (busy || turn.pending ? null : [{ title: turn.role === 'user' ? t('내 말') : t('답'), items: turnActs(turn, i) }]));
    return item;
  }
  function drawLog(): void {
    const turns = current?.messages ?? [];
    const items = turns.map((x, i) => turnItem(x, i));
    replace(log, ...items);
    dated(log, items.map((el, i) => ({ el, at: turns[i].at })));  // the turns by their day (site-frame U121)
    const who = nameOf(answerer());
    if (!turns.length) replace(log, h('li', { class: 'chat-empty muted' }, who ? t('{model} 에게 말을 걸어 보세요.', { model: who }) : t('말을 걸어 보세요.')));
  }
  drawLog();

  /** What the server is sent: the settings' system instruction, then the turns up to `upto` (that one included), the
   * answers that came and the person's turns that were answered or are being sent. */
  function request(c: Chat, upto: Turn): Record<string, unknown> {
    const s = c.settings;
    const turns = c.messages.slice(0, c.messages.indexOf(upto) + 1).filter(x => x === upto || (!x.error && x.content));
    const system = [c.person ? `${t('이 사람이 자신에 대해 말한 것 (RefHandbook):')}\n${c.person}` : '', s.system].filter(Boolean).join('\n\n');
    return {
      ...(model ? { model } : {}), stream: true, stream_options: { include_usage: true }, session: c.id,
      messages: [...(system ? [{ role: 'system', content: system }] : []), ...turns.map(x => ({ role: x.role, content: x.content }))],
      ...(s.temperature === null ? {} : { temperature: s.temperature }),
      ...(s.top_p === null ? {} : { top_p: s.top_p }),
      ...(s.max_tokens === null ? {} : { max_tokens: s.max_tokens }),
    };
  }

  /** Answer the person's turn `turn` of the conversation: the reply drawn as it comes, kept when it ends (or stops). */
  async function ask(turn: Turn): Promise<void> {
    const c = current;
    if (!c || busy) return;
    delete turn.error;
    const on = answerer();
    if (on === undefined) {
      turn.error = t('답할 모델이 없습니다.');
      await save(c);
      drawLog();
      return;
    }
    if (on === null && turn.files?.length) {
      turn.error = t('이 사이트의 모델은 글만 받습니다 — 첨부는 키의 모델이 봅니다.');
      await save(c);
      drawLog();
      return;
    }
    const at = c.messages.indexOf(turn);
    const reply: Turn = { role: 'assistant', content: '', at: Date.now() / 1000, ...(nameOf(on) ? { by: nameOf(on) } : {}) };
    newVersion(c, at + 1, reply);  // answered again: what followed it stays, a version before this one
    if (on) { await askOnKey(c, turn, reply, on); return; }
    if (c.person === undefined && !c.messages.some(x => x.role === 'assistant' && x !== reply)) c.person = await person();  // its first turn
    drawLog();
    const item = log.lastElementChild as HTMLElement;
    item.setAttribute('aria-busy', 'true');
    const text = item.querySelector('.chat-text') as HTMLElement;
    let frameAsked = 0;
    const redraw = () => { if (!frameAsked) frameAsked = requestAnimationFrame(() => { frameAsked = 0; void drawText(text, reply); }); };
    const ctl = busyOn();
    let failed = '';
    try {
      const r = await fetch(`${API}/chat/completions`, { method: 'POST', credentials: 'same-origin', signal: ctl.signal,
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify(request(c, turn)) });
      if (!r.ok || !r.body) throw new Error(await refusal(r));
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let done = false;
      while (!done) {
        const next = await reader.read();
        if (next.done) break;
        if (!log.isConnected) { ctl.abort(); break; }  // the page was left: what came is kept below
        buffer += decoder.decode(next.value, { stream: true });
        let end: number;
        while ((end = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, end).trim();
          buffer = buffer.slice(end + 1);
          if (!line.startsWith('data:')) continue;
          const data = line.slice(5).trim();
          if (data === '[DONE]') { done = true; break; }
          const chunk = JSON.parse(data);
          if (chunk.error) throw new Error(t('추론서버가 거절했습니다: {why}', { why: String(chunk.error.message ?? chunk.error) }));
          const choice = chunk.choices?.[0];
          if (choice?.delta?.content) { reply.content += choice.delta.content; redraw(); }
          if (choice?.finish_reason === 'length') reply.cut = true;
        }
      }
    } catch (e) {
      if ((e as Error).name === 'AbortError') reply.stopped = true;
      else failed = e instanceof TypeError ? t('추론서버에 닿지 않습니다.') : (e as Error).message;
    } finally {
      await stand(c, reply, ctl, failed);
    }
  }

  /** A turn's answer stands, however it came — the site's model: its stream ended; a key's: its block replied, or its run
   * ended before: the composer is free again (never a turn's sent after it), what failed with nothing come says why on
   * the person's turn (an answer before this one is back), what failed after something came is marked stopped, and the
   * conversation is kept and drawn. The one ending both ways of answering share (local-inference U68). */
  async function stand(c: Chat, reply: Turn, ctl: AbortController, failed = ''): Promise<void> {
    if (busy === ctl) busyOff();
    delete reply.pending;
    const turn = c.messages[c.messages.indexOf(reply) - 1];
    if (failed && !reply.content) {  // nothing came: the person's turn says why, and sends again from there
      if (dropTurn(c, reply) || !turn) flash('error', failed); else turn.error = failed;
    } else if (failed) {
      reply.stopped = true;
      flash('error', failed);
    }
    if (!reply.content && reply.stopped) dropTurn(c, reply);
    await save(c);
    if (log.isConnected) drawLog();
  }

  /** Answer `turn` on a key: the run that does (onkey.ts) is started, kept with the conversation, and followed. */
  async function askOnKey(c: Chat, turn: Turn, reply: Turn, on: OnKey): Promise<void> {
    reply.pending = true;
    const ctl = busyOn();
    drawLog();
    const turns = c.messages.slice(0, c.messages.indexOf(turn) + 1).filter(x => x === turn || (!x.error && (x.content || x.files?.length) && !x.pending));
    try {
      // its limits, every one said: the conversation's, else the chat's declared one; the safety it set for this provider
      const limits = Object.fromEntries(LIMIT_NAMES.map(k => [k, c.settings.run?.[k] ?? values[k]])) as unknown as Limits;
      reply.run = await begin(c.title, on, goalOf(turns.map(x => ({ role: x.role, content: x.content, files: x.files })), c.settings.system),
        c.session ?? '', turn.content || (turn.files ?? []).map(f => f.name).join(', '), turn.files ?? [], values, limits,
        c.settings.sandbox || (await boxesOf())?.usual || '', c.settings.safety?.[on.key.split('/')[0]] ?? {}, samplingOf(c.settings),
        c.settings.image?.[on.key.split('/')[0]] ?? {});
    } catch (e) {  // not started: the person's turn says why, and sends again from there
      if (dropTurn(c, reply)) flash('error', message(e)); else turn.error = message(e);
      busyOff();
      await save(c);
      if (log.isConnected) drawLog();
      return;
    }
    await save(c);  // the run goes on if the page is left: the conversation, opened again, follows it
    if (log.isConnected) drawLog();
    await followRun(c, reply, ctl);
  }

  /** Follow the run that answers `reply` until it ends: what it hands in is the reply. '멈추기' cancels it; a page left
   * leaves it going, and the reply waiting for it. Once its block has answered, the turn is answered: the composer is free
   * again and the run is followed on under the answer while it does the handbook's work, and what comes after is drawn
   * with it — the pictures, the thinking —, never an error over the answer (the run's page says how it ended; local-inference
   * U68 T107, T110). Both waits are kept with the turn (`pending`, `writing`), and a page that leaves either leaves it to
   * the conversation opened again: one that has answered is followed on the same way (T119). */
  async function followRun(c: Chat, reply: Turn, ctl: AbortController): Promise<void> {
    const run = reply.run as string;
    let left = false;
    let ended = false;
    let failed = '';
    let answered = !reply.pending;  // its block has answered: the person goes on, and a later turn's run is the conversation's
    const state = (): HTMLElement | null => log.querySelector(`.chat-turn[data-run="${CSS.escape(run)}"] .chat-run-state`);
    const itemOf = (): HTMLElement | null => log.querySelector(`.chat-turn[data-run="${CSS.escape(run)}"]`);
    let frameAsked = 0;
    const draw = (): void => {  // what the block has written so far, and thought, drawn at most once a frame
      if (!frameAsked) frameAsked = requestAnimationFrame(() => {
        frameAsked = 0;
        const item = itemOf();
        const el = item?.querySelector<HTMLElement>('.chat-text');
        if (el) void drawText(el, reply);
        if (item) void drawThinking(item, reply);
      });
    };
    const show = (text: string, thinking: string): void => {
      if (text === reply.content && thinking === (reply.thinking ?? '')) return;
      reply.content = text;
      if (thinking) reply.thinking = thinking; else delete reply.thinking;
      draw();
    };
    try {
      const r = await track(run, x => {
        if (x.session && !answered) c.session = x.session;  // the conversation's RefHandbook session: the next turn goes on from it
        if (!log.isConnected) { left = true; ctl.abort(); return; }
        const b = blockOf(x.tree);
        show(b?.reply || b?.live || reply.content, b?.thinking ?? reply.thinking ?? '');
        const el = state();
        const n = stepsOf(x.tree);
        if (el) el.textContent = b?.reply ? t('답했습니다 · 핸드북에 적는 중')
          : x.phase !== 'running' ? t('실행을 기다리는 중')
          : b?.doing ? t('{tools} · 모델 차례 {n}', { tools: b.doing, n }) : t('답을 쓰는 중 · 모델 차례 {n}', { n });
        if (b?.reply && !answered && !ENDED.includes(x.phase)) {  // answered: the turn is, and the person may go on
          answered = true;
          reply.content = b.reply;
          reply.writing = true;
          void stand(c, reply, ctl);
        }
      }, ctl.signal, values.look);
      ended = true;
      // the pictures its model made (an image model: local-inference U63), shown as the turn's files
      const drawn = blockOf(r.tree)?.files ?? [];  // as the person's attachments are, under the turn
      const handed = blockOf(r.tree)?.reply || (drawn.length ? '' : r.result?.text);
      if (blockOf(r.tree)?.thinking) reply.thinking = blockOf(r.tree)?.thinking;
      if (drawn.length) reply.files = drawn;
      if (answered) reply.content = handed || reply.content;  // its answer stands, however the run ended after it
      else if (r.phase === 'done' && (handed || drawn.length)) {
        reply.content = handed ?? '';
        if (r.result?.outcome && r.result.outcome !== 'done') reply.outcome = r.result.outcome;
      } else if (r.phase === 'cancelled') reply.stopped = true;
      else failed = r.error ? t('실행이 실패했습니다: {why}', { why: r.error }) : t('실행이 답 없이 끝났습니다.');
    } catch (e) {
      if ((e as Error).name !== 'AbortError') failed = message(e);
      else if (!left) {
        reply.stopped = true;
        try { await cancel(run); } catch { /* it ends at its limits */ }
      }
    }
    if (left && !ended) return;  // the run goes on; the reply waits for it in the store
    delete reply.writing;
    if (answered) {  // the turn was answered before: what came after is drawn with it, and nothing else is touched
      await save(c);
      if (log.isConnected && !busy) drawLog();
      else log.querySelector(`.chat-turn[data-run="${CSS.escape(run)}"] .chat-run-state`)?.remove();
      return;
    }
    await stand(c, reply, ctl, failed);
  }

  /** Show version `to` of the conversation from turn `i` on. */
  async function switchTo(i: number, to: number): Promise<void> {
    const c = current;
    if (!c || busy || !c.messages[i]) return;
    const { all } = versionsAt(c, i);
    if (to < 0 || to >= all.length) return;
    lay(c, i, all, to);
    await save(c);
    drawLog();
  }

  /** Write the person's turn `i` again, in its place: what is sent is a new version from there on. */
  function editTurn(i: number): void {
    const c = current;
    const turn = c?.messages[i];
    const item = log.querySelector<HTMLElement>(`.chat-turn[data-at="${i}"]`);
    if (!c || !turn || busy || !item) return;
    const box = h('textarea', { name: 'edit', class: 'long', 'aria-label': t('고쳐 쓸 말') }, turn.content) as HTMLTextAreaElement;
    const form = h('form', { class: 'chat-edit' }, box,
      h('p', { class: 'actions' }, button(t('취소'), () => drawLog(), 'secondary'), h('button', { type: 'submit' }, t('보내기'))));
    const done = (): void => { void resend(i, box.value); };
    form.addEventListener('submit', ev => { ev.preventDefault(); done(); });
    box.addEventListener('keydown', ev => {  // as the composer: Enter sends, Shift+Enter breaks the line, Esc leaves it as it was
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); drawLog(); return; }
      if (ev.key !== 'Enter' || ev.shiftKey || ev.isComposing || ev.keyCode === 229 || coarse()) return;
      ev.preventDefault();
      done();
    });
    item.querySelector('.chat-text')?.replaceWith(form);
    item.querySelector('.chat-acts')?.remove();
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  }
  async function resend(i: number, written: string): Promise<void> {
    const c = current;
    const words = written.trim();
    const was = c?.messages[i];
    if (!c || !was || busy) return;
    if (!words || (words === was.content && !was.error)) { drawLog(); return; }  // nothing written, or as it was
    const fresh: Turn = { role: 'user', content: words, at: Date.now() / 1000, ...(was.files ? { files: was.files } : {}) };
    newVersion(c, i, fresh);
    follow = true;
    await save(c);
    drawLog();
    await ask(fresh);
  }

  /** Answer the person's turn before the model's turn `i` again: a new version of the answer, the one before kept. */
  async function regenerate(i: number): Promise<void> {
    const c = current;
    const turn = c?.messages[i - 1];
    if (!c || busy || turn?.role !== 'user') return;
    await ask(turn);
  }

  /** A new conversation with the turns shown up to turn `i`, its settings this one's; it is opened. */
  async function branchAt(i: number): Promise<void> {
    const c = current;
    if (!c || busy || !c.messages[i]) return;
    const now = Date.now() / 1000;
    const turns = c.messages.slice(0, i + 1).map(({ alts: _a, ver: _v, from: _f, pending: _p, error: _e, ...x }) => ({ ...x }));
    const b: Chat = { id: newId(), title: t('{name} · 갈래', { name: c.title }), created: now, updated: now, settings: { ...c.settings }, messages: turns };
    await save(b);
    go(hrefOf(b.id));
  }

  async function submit(): Promise<void> {
    const words = field.value.trim();
    if ((!words && !waiting.length) || busy || send.disabled) return;
    if (waiting.length && !answerer()) { flash('error', t('이 사이트의 모델은 글만 받습니다 — 첨부는 키의 모델이 봅니다.')); return; }
    if (!current) {  // a new conversation is made, and named, by its first message
      const now = Date.now() / 1000;
      current = { id: newId(), title: titleOf(words || waiting[0].name, values.title_chars), created: now, updated: now, settings: { ...defaults }, messages: [] };
      heading.textContent = current.title;
      title(`${current.title} · ${t('대화')}`);
      history.replaceState(history.state, '', hrefOf(current.id));  // the address is the conversation's; the page stays as drawn
    }
    let files: Attached[] = [];
    if (waiting.length) {  // into the person's sandbox, under the conversation, each under a name of its own
      const stamp = Date.now().toString(36);
      const items = waiting.map(file => ({ file, path: `${stamp}-${file.name}` }));
      send.disabled = true;
      try {
        const sent = await upload(UPLOADS, `chat/${current.id}`, items);
        if (sent.length < items.length) { flash('error', t('첨부를 다 올리지 못했습니다 — 보내지 않았습니다.')); return; }
        files = sent.map((x, k) => ({ path: x.path, name: items[k].file.name, type: items[k].file.type, size: x.size }));
      } catch (e) {
        flash('error', message(e));
        return;
      } finally {
        send.disabled = false;
      }
      waiting = [];
      drawWaiting();
    }
    const turn: Turn = { role: 'user', content: words, at: Date.now() / 1000, ...(files.length ? { files } : {}) };
    current.messages.push(turn);
    field.value = '';
    follow = true;
    await save(current);
    await ask(turn);
    field.focus();
  }
  compose.addEventListener('submit', ev => { ev.preventDefault(); void submit(); });
  field.addEventListener('keydown', ev => {
    // Enter sends, Shift+Enter breaks the line; an Enter that ends a composition (Korean, Japanese …) only ends it,
    // and on a touch screen Enter is a new line — '보내기' sends
    if (ev.key !== 'Enter' || ev.shiftKey || ev.isComposing || ev.keyCode === 229 || coarse()) return;
    ev.preventDefault();
    void submit();
  });
  stop.addEventListener('click', () => busy?.abort());

  // who can answer: the site's server, where this host has a route to it (a page of the app answers in its place where it
  // has none), and the person's keys
  const probe = async (): Promise<{ here: boolean; model: string; why: string }> => {
    try {
      const r = await fetch(`${API}/models`, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
      if (r.status === 404 || (r.ok && !(r.headers.get('content-type') ?? '').includes('json'))) return { here: false, model: '', why: '' };
      if (!r.ok) return { here: true, model: '', why: await refusal(r) };
      return { here: true, model: (await r.json())?.data?.[0]?.id ?? '', why: '' };
    } catch (e) {
      return { here: true, model: '', why: e instanceof TypeError ? t('추론서버에 닿지 않습니다.') : (e as Error).message };
    }
  };
  const look = async (): Promise<void> => {
    const [site, keyed] = await Promise.all([probe(), offered()]);
    siteHere = site.here; model = site.model; siteWhy = site.why;
    mine = keyed;
    looked = true;
    drawPicker();
    drawStatus();
    if (!current?.messages.length) drawLog();
  };

  keys([
    { key: 'n', label: t('새 대화'), run: () => go('/chat') },
    { key: '/', label: t('메시지 쓰기'), run: () => field.focus() },
    { key: 'Escape', label: t('멈추기'), run: () => busy?.abort(), when: () => !!busy },
  ]);
  // the conversations stay by the one that is open, however long it is
  const page = h('div', { class: 'chat' });
  const rail = beside(page, aside, list, t('목록'), '', 'chats');
  page.append(rail.el, h('section', { class: 'chat-talk' }, head, status, log, compose));

  replace(main(), pageHead(t('대화'), undefined, undefined, { tools: button(t('새 대화'), () => go('/chat'), 'secondary') }), page);
  const left = new AbortController();
  window.addEventListener('scroll', () => {
    if (!log.isConnected) left.abort();
    else follow = root.scrollHeight - window.innerHeight - window.scrollY < compose.offsetHeight / 2;
  }, { passive: true, signal: left.signal });
  rail.show();
  void look();
  // an answer on a key that was still being written when the page was left: followed on; one never started, dropped;
  // one answered whose run went on: followed on to its end, the composer free (local-inference T119)
  const last = current?.messages[current.messages.length - 1];
  for (const turn of current?.messages ?? []) if (turn.writing && turn.run && current) void followRun(current, turn, new AbortController());
  if (current && last?.pending && last.run) void followRun(current, last, busyOn());
  else if (current && last?.pending) { dropTurn(current, last); drawLog(); }
  if (!coarse()) field.focus();
}
