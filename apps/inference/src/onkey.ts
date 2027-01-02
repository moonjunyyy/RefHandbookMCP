// Answering on the person's own keys (docs/inference.md §6). The web process holds no key it could open — a key is sealed
// for the runner (agents/keys.py) — so a turn is a run of the agents (/agents/api/v1, docs/agents.md §9): a flow of one
// block on that key's model, given the conversation so far and told to answer its last message. The runner calls the
// provider; the page follows the run and shows what the block handed in. The block works in the person's RefHandbook as
// a conversation of theirs does: the runner opens its session, going on from the conversation's last one with the
// person's words for its intake, and ends it with the turn (flows: handbook). It uses their sandbox too, and the run is
// on the agents' page beside the others. The block is a chat's (flows: reply): it answers first, with the reply tool,
// and what it writes is streamed — the page shows it as it comes (`live`, then `reply`) while the block goes on with the
// handbook's work. What the person attached is in their sandbox (chat/<conversation>/): the pictures of the turn are
// shown to the block with its brief (flows: pictures), every file is named in the conversation for it to read.

import { agents } from '/auth/static/site.js';
import { t } from './i18n';

/** A model on one of the person's keys: the key's ref (provider/label) and the model's name. */
export interface OnKey { key: string; model: string }
/** A key the person gave the agents, with the models it serves and the thinking levels each takes, where its provider
 * lists them (GET /agents/api/v1/keys). */
export interface Offered { ref: string; provider: string; label: string; models: string[]; levels?: Record<string, string[]> }
/** One agent of a run as the run's tree has it: its model turns so far, and the agents under it; a chat's block also
 * what it has written so far (`live`), its answer once shown (`reply`) and the tools of its step (`doing`). */
export interface Agent { steps?: number; children?: Agent[]; block?: string | null; live?: string; reply?: string | null; doing?: string;
                         thinking?: string; files?: Attached[] }
/** A run's limits, by the grant's names (docs/agents.md §9): a conversation's own (Settings.run) over what the chat
 * declares (app.toml [values]). `team`: the answering agent may call helpers on its key and model. */
export interface Limits { steps: number; effort: string; tokens: number; cost: number; team: boolean; agents: number; spawns: number; depth: number;
                         context: string; handoff: string; retention: string; reply_by: number; wait: number }
export const LIMIT_NAMES = ['steps', 'effort', 'tokens', 'cost', 'team', 'agents', 'spawns', 'depth', 'context', 'handoff', 'retention',
                            'reply_by', 'wait'] as const;
/** The conversation's run values that are the grant's, by the grant's names (agents/team.py DEFAULT_GRANT): the one map a
 * run is started by (begin) and the settings name them by (web/shared/1/limits.ts: the words every form of a run's limits
 * says). `team` and `reply_by` are the block's, not the grant's. */
export const GRANT_OF = { steps: 'max_steps', tokens: 'max_tokens', cost: 'max_cost', agents: 'max_agents', spawns: 'max_spawns',
                          depth: 'max_depth', effort: 'effort', context: 'context', handoff: 'handoff', retention: 'retention',
                          wait: 'sh_wait' } as const satisfies Partial<Record<keyof Limits, string>>;
/** The choices a run's context, handoff and retention take (GET /agents/api/v1/options). */
export type Levels = Record<'context' | 'handoff' | 'retention', string[]>;
/** What the chat declares of its runs (app.toml [values]): their limits, how often the runner writes what is being
 * written, whether the model is asked to show its thinking. */
export interface Asks extends Limits { live: number; thinking: boolean }
/** How a key's model samples, where the conversation set it (flows: sampling); a value not set is the provider's own. */
export interface Sampling { temperature?: number; top_p?: number; max_output?: number }
/** What a provider's safety filters take (GET /agents/api/v1/options: safety), by provider: the categories one may set
 * and the thresholds, as its API names them. */
export type Filters = Record<string, { categories: string[]; thresholds: string[] }>;
/** What a provider's image models take of the pictures they make (GET /agents/api/v1/options: image), by provider: each
 * setting (aspect_ratio, image_size) and its values, as its API names them (local-inference T117). */
export type Images = Record<string, Record<string, string[]>>;
/** A sandbox of the person's (a policy: GET /agents/api/v1/options) and the folders of theirs it mounts, by the path
 * its shell sees them at (GET /agents/api/v1/places; read-only ones marked). */
export interface Sandbox { name: string; places: string[] }
interface Place { name: string; source: string; ro: boolean; policies: string[] }
/** A file the person attached to a turn: where it is in their sandbox (a path of /work), and what it is. */
export interface Attached { path: string; name: string; type: string; size: number }
/** A run as GET /agents/api/v1/runs/{run} answers it, in the part this page reads: `session`, the RefHandbook session
 * its block worked in, which the conversation's next turn goes on from. */
export interface Run {
  id: string; phase: string; error?: string | null; tree?: Agent[]; session?: string | null;
  result?: { outcome: string; text: string } | null;
}

export const ENDED = ['done', 'failed', 'cancelled'];
export const UPLOADS = '/agents/api/v1/files/upload';  // the sandbox's uploads (docs/files.md §2): where an attachment goes

const BRIEF = 'You are the assistant of a chat. The user\'s goal holds the conversation so far, oldest first. Answer its '
  + 'last user message, as the assistant of that conversation, in the language that message is written in. Answer first: '
  + 'as soon as you have the answer (look in the handbook or the sandbox first only where the answer needs it), call reply '
  + 'with it — the user is shown it as you write it, in Markdown with $…$ for math. The pictures the user attached to '
  + 'their last message are shown to you with this brief; every file they attached is named in the conversation by its '
  + 'path in the sandbox, for you to read. Then, in the user\'s RefHandbook session, as every conversation of theirs '
  + 'does: take their message in as its intake item says and do what is in hand. Then call finish with outcome "done"; '
  + 'its text may be empty, the reply is the answer.';

/** What the person has said of themselves (their RefHandbook's topic person, made into lines by code: GET
 * /agents/api/v1/person, local-inference U64); '' where there is none or the agents cannot be reached. */
export async function person(): Promise<string> {
  try {
    const r = (await agents.get('/person')) as { text?: string } | null;
    return typeof r?.text === 'string' ? r.text : '';
  } catch {
    return '';
  }
}

/** The person's keys that serve a model; null where the agents are not on this site or cannot be reached. */
export async function offered(): Promise<Offered[] | null> {
  try {
    const keys = (await agents.get('/keys')) as Offered[] | null;
    return (keys ?? []).filter(k => Array.isArray(k.models) && k.models.length)
      .map(k => ({ ref: k.ref, provider: k.provider, label: k.label, models: k.models, ...(k.levels ? { levels: k.levels } : {}) }));
  } catch {
    return null;
  }
}

/** The person's sandboxes, and the one their runs are under when they name none (the options' default: the development
 * one where they have it), the thinking levels an agent may be asked for (the runner sends the nearest a model takes), and
 * what each provider's safety filters take; null where the agents cannot be reached. */
export async function sandboxes(): Promise<{ list: Sandbox[]; usual: string; efforts: string[]; levels: Levels; filters: Filters; images: Images } | null> {
  try {
    const [o, p] = (await Promise.all([agents.get('/options'), agents.get('/places')])) as
      [{ policies?: string[]; defaults?: { policy?: string }; efforts?: string[]; safety?: Filters; image?: Images } & Partial<Levels> | null, { places?: Place[] } | null];
    const mounted = (p?.places ?? []).filter(x => x.source);  // the first is /work itself
    const list = (o?.policies ?? []).map(name => ({
      name, places: mounted.filter(x => x.policies.includes(name)).map(x => (x.ro ? `${x.name} (${t('읽기만')})` : x.name)) }));
    return { list, usual: o?.defaults?.policy ?? '', efforts: (o?.efforts ?? []).filter(Boolean), filters: o?.safety ?? {}, images: o?.image ?? {},
             levels: { context: o?.context ?? [], handoff: o?.handoff ?? [], retention: o?.retention ?? [] } };
  } catch {
    return null;
  }
}

/** What the block is given as the run's goal: the conversation's instruction, then its turns up to the one to answer,
 * each with the files attached to it (their paths in the sandbox). */
export function goalOf(turns: { role: string; content: string; files?: Attached[] }[], system: string): string {
  const files = (x: { files?: Attached[] }) => (x.files?.length ? `\n[attached: ${x.files.map(f => `/work/${f.path} (${f.type || 'file'})`).join(', ')}]` : '');
  const said = turns.map(x => `<${x.role}>\n${x.content}${files(x)}\n</${x.role}>`).join('\n');
  return (system ? `The user's instruction for this conversation:\n${system}\n\n` : '') + `The conversation so far:\n${said}`;
}

/** Start the run that answers: one block on `on`, the conversation in its goal, in a RefHandbook session that goes on
 * from `session` (the conversation's last; none, a new one) and takes `said` (the person's turn: the runner takes in as
 * much of it as flows.MAX_SAID) in, shown the pictures among `files` (the turn's attachments: the runner says which it
 * could not show), as `asks` says, under the sandbox `policy`, its limits `limits` (every one of them said: none is left
 * to the runner's own defaults), on a provider that has them the safety thresholds `safety`, and the sampling the
 * conversation set (`sampling`: temperature, top_p, max_output; one not set is the provider's own), and on a provider
 * that has them what it set of the pictures the model makes (`image`: aspect_ratio, image_size; else the model's). Its id. */
export async function begin(title: string, on: OnKey, goal: string, session: string, said: string, files: Attached[],
                            asks: Asks, limits: Limits, policy: string, safety: Record<string, string> = {},
                            sampling: Sampling = {}, image: Record<string, string> = {}): Promise<string> {
  const handbook = { ...(session ? { session } : {}), said };
  const pictures = files.filter(f => f.type.startsWith('image/')).map(f => `/work/${f.path}`);
  const flow = { start: 'answer', max_visits: 1, edges: [],
                 steps: [{ id: 'answer', title: t('답하기'), key: on.key, model: on.model, command: BRIEF, team: limits.team, x: 0, y: 0,
                           handbook, reply: { every: asks.live, thinking: asks.thinking, reply_by: limits.reply_by },
                           ...(pictures.length ? { pictures } : {}),
                           ...(Object.keys(safety).length ? { safety } : {}), ...(Object.keys(image).length ? { image } : {}),
                           ...(Object.keys(sampling).length ? { sampling } : {}) }] };
  // under the sandbox the conversation names, else the person's usual one: what it mounts of theirs is in the block's shell
  // the thinking level is the run's: the block and the helpers it calls think alike
  const grant = { ...Object.fromEntries(Object.entries(GRANT_OF).map(([k, g]) => [g, limits[k as keyof typeof GRANT_OF]])),
                  ...(policy ? { policy } : {}) };
  const r = await agents.post('/runs', { goal, title: `${t('대화')}: ${title}`, flow, grant });
  return String(r.id);
}

/** The run, looked at every `every` seconds until it ends or `signal` is aborted (an AbortError); `seen` hears it at
 * each look. */
export async function follow(run: string, seen: (r: Run) => void, signal: AbortSignal, every: number): Promise<Run> {
  for (;;) {
    if (signal.aborted) throw new DOMException('stopped', 'AbortError');
    const r = (await agents.get(`/runs/${encodeURIComponent(run)}`)) as Run;
    if (signal.aborted) throw new DOMException('stopped', 'AbortError');
    seen(r);
    if (ENDED.includes(r.phase)) return r;
    if (signal.aborted) throw new DOMException('stopped', 'AbortError');
    await new Promise<void>((go, no) => {
      const stopped = (): void => { clearTimeout(at); no(new DOMException('stopped', 'AbortError')); };
      const at = setTimeout(() => { signal.removeEventListener('abort', stopped); go(); }, every * 1000);
      signal.addEventListener('abort', stopped, { once: true });
    });
  }
}

/** Stop the run: the runner ends its agents at their next turn. */
export async function cancel(run: string): Promise<void> {
  await agents.post(`/runs/${encodeURIComponent(run)}/cancel`);
}

/** The chat's block of a run's tree: the first block under its conductor. */
export function blockOf(tree: Agent[] = []): Agent | undefined {
  return tree[0]?.children?.find(a => a.block) ?? tree[0]?.children?.[0];
}

/** Where a file of the sandbox is opened in the browser (agents/api.py files/raw). */
export const fileHref = (path: string): string => `/agents/api/v1/files/raw?path=${encodeURIComponent(path)}`;

/** The model turns the run's agents have taken so far. */
export function stepsOf(tree: Agent[] = []): number {
  return tree.reduce((n, a) => n + (a.steps ?? 0) + stepsOf(a.children), 0);
}
