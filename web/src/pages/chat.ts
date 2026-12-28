// The chat (/chat, /chat/<id>): the person's conversations with the language model the site runs on another host
// (docs/inference.md). Beside the one open, the list of them — newest first, each name its link, each row's menu
// (rename, delete) — under '새 대화'. The one open: its head (its name, the model, its settings and its menu), its turns
// (the person's as written, the model's as the notes render markdown, without HTML) and the composer under them. An
// answer is drawn as it comes (server-sent events); '멈추기' or Esc ends it, and what came stays, marked. A turn that
// could not be answered says why beside a way to send it again: what was written is never lost. The conversations,
// their settings and the settings a new one starts with are the person's own, in the app's store.

import { ago, button, dialog, flash, frame, go, h, help, keys, link, main, menuButton, meta, onMenu, pageHead, primaryLink, replace, store, tag, title } from '/auth/static/site.js';
import type { MenuSection } from '/auth/static/site.js';
import { t } from '../i18n/inference';
import { beside } from '/apps/site/shared/1/beside.js';

const APP = 'inference';
const API = '/chat/api/v1';  // the inference server's /v1/, through the site (apps/inference/app.toml)
const LIST = 'chats';
const DEFAULTS = 'settings';
const TITLE_CHARS = 40;

/** How a conversation is answered; an empty field leaves it to the server. */
interface Settings { system: string; temperature: number | null; top_p: number | null; max_tokens: number | null }
interface Turn { role: 'user' | 'assistant'; content: string; at: number; stopped?: boolean; cut?: boolean; error?: string }
interface Chat { id: string; title: string; created: number; updated: number; settings: Settings; messages: Turn[] }
interface Listed { id: string; title: string; updated: number }

const NONE: Settings = { system: '', temperature: null, top_p: null, max_tokens: null };
const keyOf = (id: string) => `c.${id}`;
const hrefOf = (id: string) => `/chat/${id}`;
const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const titleOf = (text: string) => {
  const line = text.trim().split('\n')[0].trim();
  return line.length > TITLE_CHARS ? `${line.slice(0, TITLE_CHARS - 1)}…` : line || t('새 대화');
};
const coarse = () => window.matchMedia('(pointer: coarse)').matches;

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
export async function chat(id = ''): Promise<void> {
  title(t('대화'));
  keys([]);
  if (!frame.uid) { signIn(id ? hrefOf(id) : '/chat'); return; }
  const kept = store(APP);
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
  let model = '';
  let busy: AbortController | null = null;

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
    const name = h('input', { type: 'text', name: 'title', required: true, maxlength: 80, value: x.title, autofocus: true }) as HTMLInputElement;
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
    await kept.put(keyOf(x.id), null);  // this browser's copy too: it is not read back as the conversation
    try { await fetch(`/apps/${APP}/api/store/${encodeURIComponent(keyOf(x.id))}`, { method: 'DELETE', credentials: 'same-origin' }); } catch { /* the null stands */ }
    const at = listed.findIndex(y => y.id === x.id);
    if (at >= 0) listed.splice(at, 1);
    await saveList();
    if (current?.id === x.id) go('/chat'); else drawList();
  };
  const rowMenu = (x: Listed): MenuSection[] => [{ title: x.title, items: [
    { label: t('이름 바꾸기…'), run: () => rename(x) },
    { label: t('지우기…'), danger: true, run: () => remove(x) }] }];
  function drawList(): void {
    replace(list, ...listed.map(x => onMenu(h('li', { class: x.id === current?.id ? 'current' : '', 'data-chat': x.id },
      link(hrefOf(x.id), x.title), meta(ago(x.updated * 1000))), () => rowMenu(x))));
    if (!listed.length) replace(list, h('li', { class: 'muted' }, t('아직 대화가 없습니다.')));
  }
  drawList();
  const aside = h('aside', { class: 'chat-side' },
    h('p', { class: 'actions' }, button(t('새 대화'), () => go('/chat'), 'secondary')), list);

  // ── the conversation ──
  const heading = h('h1', null, current?.title ?? t('새 대화'));
  const modelTag = tag(t('모델 확인 중'));
  const status = h('p', { class: 'reason', hidden: true });
  const settings = (): Settings => current?.settings ?? defaults;
  const chatMenu = (): MenuSection[] => [{ title: current?.title ?? t('새 대화'), items: [
    { label: t('설정…'), run: () => editSettings() },
    ...(current ? [{ label: t('이름 바꾸기…'), run: () => rename(listed.find(x => x.id === current!.id) ?? { id: current!.id, title: current!.title, updated: current!.updated }) },
                   { label: t('지우기…'), danger: true, run: () => remove({ id: current!.id, title: current!.title, updated: current!.updated }) }] : [])] }];
  const head = h('div', { class: 'chat-head' }, heading,
    h('div', { class: 'actions' }, modelTag, button(t('설정'), () => editSettings(), 'secondary'), menuButton(chatMenu, t('대화 메뉴'))));
  const log = h('ol', { class: 'chat-log', 'aria-label': t('대화') });
  const field = h('textarea', { name: 'message', rows: 3, placeholder: t('메시지'), 'aria-label': t('메시지') }) as HTMLTextAreaElement;
  const send = h('button', { type: 'submit' }, t('보내기')) as HTMLButtonElement;
  const stop = h('button', { type: 'button', class: 'secondary', hidden: true }, t('멈추기')) as HTMLButtonElement;
  const compose = h('form', { class: 'chat-compose' }, field,
    h('div', { class: 'actions' }, help(coarse() ? t('보내기로 보냅니다.') : t('Enter 로 보내고, Shift+Enter 로 줄을 바꿉니다.')), h('span', null, stop, send)));

  async function editSettings(): Promise<void> {
    const s = settings();
    const num = (name: string, value: number | null, attrs: Record<string, unknown>) =>
      h('input', { type: 'number', name, value: value ?? '', placeholder: t('서버 기본'), inputmode: 'decimal', ...attrs }) as HTMLInputElement;
    const system = h('textarea', { name: 'system', rows: 4, placeholder: t('예: 짧고 정확하게 답하세요.') }, s.system) as HTMLTextAreaElement;
    const temperature = num('temperature', s.temperature, { min: 0, max: 2, step: 0.05 });
    const topP = num('top_p', s.top_p, { min: 0, max: 1, step: 0.05 });
    const maxTokens = num('max_tokens', s.max_tokens, { min: 1, step: 1, inputmode: 'numeric' });
    const body = h('div', { class: 'fields' },
      h('label', null, t('시스템 지시'), system),
      h('label', null, t('온도'), temperature),
      h('label', null, 'top_p', topP),
      h('label', null, t('최대 토큰'), maxTokens),
      h('p', { class: 'small' }, t('비운 칸은 추론서버의 기본값을 씁니다. 새 대화는 여기서 마지막으로 정한 설정으로 시작합니다.')));
    if (!await dialog(t('대화 설정'), body, { ok: t('저장') })) return;
    const read = (x: HTMLInputElement): number | null => (x.value.trim() === '' || !Number.isFinite(Number(x.value)) ? null : Number(x.value));
    const next: Settings = { system: system.value.trim(), temperature: read(temperature), top_p: read(topP), max_tokens: read(maxTokens) };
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
  function turnItem(turn: Turn): HTMLElement {
    const text = h('div', { class: turn.role === 'assistant' ? 'chat-text note-body' : 'chat-text' });
    void drawText(text, turn);
    const item = h('li', { class: 'chat-turn', 'data-role': turn.role },
      h('p', { class: 'chat-who' }, turn.role === 'user' ? t('나') : model || t('모델')), text,
      turn.stopped && tag(t('멈춤')), turn.cut && tag(t('길이 한도에서 끊김')));
    if (turn.error) {
      item.append(h('p', { class: 'reason' }, turn.error),
        h('p', { class: 'actions' }, button(t('다시 시도'), () => ask(turn), 'secondary')));
    }
    return item;
  }
  function drawLog(): void {
    const turns = current?.messages ?? [];
    replace(log, ...turns.map(turnItem));
    if (!turns.length) replace(log, h('li', { class: 'chat-empty muted' }, model ? t('{model} 에게 말을 걸어 보세요.', { model }) : t('말을 걸어 보세요.')));
  }
  drawLog();

  /** What the server is sent: the settings' system instruction, then the turns up to `upto` (that one included), the
   * answers that came and the person's turns that were answered or are being sent. */
  function request(c: Chat, upto: Turn): Record<string, unknown> {
    const s = c.settings;
    const turns = c.messages.slice(0, c.messages.indexOf(upto) + 1).filter(x => x === upto || (!x.error && x.content));
    return {
      ...(model ? { model } : {}), stream: true, stream_options: { include_usage: true }, session: c.id,
      messages: [...(s.system ? [{ role: 'system', content: s.system }] : []), ...turns.map(x => ({ role: x.role, content: x.content }))],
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
    const at = c.messages.indexOf(turn);
    c.messages.splice(at + 1, c.messages.length);  // a retry answers that turn anew: what followed it goes
    const reply: Turn = { role: 'assistant', content: '', at: Date.now() / 1000 };
    c.messages.push(reply);
    drawLog();
    const item = log.lastElementChild as HTMLElement;
    item.setAttribute('aria-busy', 'true');
    const text = item.querySelector('.chat-text') as HTMLElement;
    let frameAsked = 0;
    const redraw = () => { if (!frameAsked) frameAsked = requestAnimationFrame(() => { frameAsked = 0; void drawText(text, reply); }); };
    busy = new AbortController();
    send.hidden = true; stop.hidden = false;
    let failed = '';
    try {
      const r = await fetch(`${API}/chat/completions`, { method: 'POST', credentials: 'same-origin', signal: busy.signal,
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify(request(c, turn)) });
      if (!r.ok || !r.body) throw new Error(await refusal(r));
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let done = false;
      while (!done) {
        const next = await reader.read();
        if (next.done) break;
        if (!log.isConnected) { busy.abort(); break; }  // the page was left: what came is kept below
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
      busy = null;
      send.hidden = false; stop.hidden = true;
      if (failed && !reply.content) {  // nothing came: the person's turn says why, and sends again from there
        c.messages.splice(c.messages.indexOf(reply), 1);
        turn.error = failed;
      } else if (failed) {
        reply.stopped = true;
        flash('error', failed);
      }
      if (!reply.content && reply.stopped) c.messages.splice(c.messages.indexOf(reply), 1);
      await save(c);
      if (log.isConnected) drawLog();
    }
  }

  async function submit(): Promise<void> {
    const words = field.value.trim();
    if (!words || busy) return;
    if (!current) {  // a new conversation is made, and named, by its first message
      const now = Date.now() / 1000;
      current = { id: newId(), title: titleOf(words), created: now, updated: now, settings: { ...defaults }, messages: [] };
      heading.textContent = current.title;
      title(`${current.title} · ${t('대화')}`);
      history.replaceState(null, '', hrefOf(current.id));  // the address is the conversation's; the page stays as drawn
    }
    const turn: Turn = { role: 'user', content: words, at: Date.now() / 1000 };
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

  // the model the server serves: said in the head, or why it cannot be reached
  const look = async (): Promise<void> => {
    status.hidden = true;
    try {
      const r = await fetch(`${API}/models`, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
      if (!r.ok) throw new Error(await refusal(r));
      model = (await r.json())?.data?.[0]?.id ?? '';
      modelTag.textContent = model || t('모델');
      if (!current?.messages.length) drawLog();
    } catch (e) {
      modelTag.textContent = t('연결 안 됨');
      replace(status, e instanceof TypeError ? t('추론서버에 닿지 않습니다.') : (e as Error).message, ' ',
        button(t('다시 시도'), () => look(), 'link'));
      status.hidden = false;
    }
  };

  keys([
    { key: 'n', label: t('새 대화'), run: () => go('/chat') },
    { key: '/', label: t('메시지 쓰기'), run: () => field.focus() },
    { key: 'Escape', label: t('멈추기'), run: () => busy?.abort(), when: () => !!busy },
  ]);
  // the conversations stay by the one that is open, however long it is
  const page = h('div', { class: 'chat' });
  const rail = beside(page, aside, list, t('목록'));
  page.append(rail.el, h('section', { class: 'chat-talk' }, head, status, log, compose));
  replace(main(), page);
  const left = new AbortController();
  window.addEventListener('scroll', () => {
    if (!log.isConnected) left.abort();
    else follow = root.scrollHeight - window.innerHeight - window.scrollY < compose.offsetHeight / 2;
  }, { passive: true, signal: left.signal });
  rail.show();
  void look();
  if (!coarse()) field.focus();
}
