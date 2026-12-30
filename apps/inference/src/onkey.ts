// Answering on the person's own keys (docs/inference.md §6). The web process holds no key it could open — a key is sealed
// for the runner (agents/keys.py) — so a turn is a run of the agents (/agents/api/v1, docs/agents.md §9): a flow of one
// block on that key's model, given the conversation so far and told to answer its last message. The runner calls the
// provider; the page follows the run and shows what the block handed in. The block works as any of the person's agents
// does: it may look in their handbook and use their sandbox, and the run is on the agents' page beside the others.

import { agents } from '/auth/static/site.js';
import { t } from './i18n';

/** A model on one of the person's keys: the key's ref (provider/label) and the model's name. */
export interface OnKey { key: string; model: string }
/** A key the person gave the agents, with the models it serves (GET /agents/api/v1/keys). */
export interface Offered { ref: string; provider: string; label: string; models: string[] }
/** One agent of a run as the run's tree has it: its model turns so far, and the agents under it. */
interface Agent { steps?: number; children?: Agent[] }
/** A run as GET /agents/api/v1/runs/{run} answers it, in the part this page reads. */
export interface Run {
  id: string; phase: string; error?: string | null; tree?: Agent[];
  result?: { outcome: string; text: string } | null;
}

export const ENDED = ['done', 'failed', 'cancelled'];
const GRANT = { max_steps: 16 };  // model turns for the block: an answer, and a few looks in the handbook or the sandbox
const POLL = [700, 700, 1000, 1000, 1500, 2000];  // ms between two looks at a run, the last one kept

const BRIEF = 'You are the assistant of a chat. The user\'s goal holds the conversation so far, oldest first. Answer its '
  + 'last user message, as the assistant of that conversation, in the language that message is written in. Use your tools '
  + 'only where the answer needs them: the handbook (lookup, open_entry) and the sandbox are the user\'s own. Then call '
  + 'finish with outcome "done" and your answer as its text: that text is the reply the user reads, in Markdown, with $…$ '
  + 'for math.';

/** The person's keys that serve a model; null where the agents are not on this site or cannot be reached. */
export async function offered(): Promise<Offered[] | null> {
  try {
    const keys = (await agents.get('/keys')) as Offered[] | null;
    return (keys ?? []).filter(k => Array.isArray(k.models) && k.models.length)
      .map(k => ({ ref: k.ref, provider: k.provider, label: k.label, models: k.models }));
  } catch {
    return null;
  }
}

/** What the block is given as the run's goal: the conversation's instruction, then its turns up to the one to answer. */
export function goalOf(turns: { role: string; content: string }[], system: string): string {
  const said = turns.map(x => `<${x.role}>\n${x.content}\n</${x.role}>`).join('\n');
  return (system ? `The user's instruction for this conversation:\n${system}\n\n` : '') + `The conversation so far:\n${said}`;
}

/** Start the run that answers: one block on `on`, the conversation in its goal. Its id. */
export async function begin(title: string, on: OnKey, goal: string): Promise<string> {
  const flow = { start: 'answer', max_visits: 1, edges: [],
                 steps: [{ id: 'answer', title: t('답하기'), key: on.key, model: on.model, command: BRIEF, team: false, x: 0, y: 0 }] };
  const r = await agents.post('/runs', { goal, title: `${t('대화')}: ${title}`, flow, grant: GRANT });
  return String(r.id);
}

/** The run, looked at until it ends or `signal` is aborted (an AbortError); `seen` hears it at each look. */
export async function follow(run: string, seen: (r: Run) => void, signal: AbortSignal): Promise<Run> {
  for (let n = 0; ; n++) {
    if (signal.aborted) throw new DOMException('stopped', 'AbortError');
    const r = (await agents.get(`/runs/${encodeURIComponent(run)}`)) as Run;
    if (signal.aborted) throw new DOMException('stopped', 'AbortError');
    seen(r);
    if (ENDED.includes(r.phase)) return r;
    if (signal.aborted) throw new DOMException('stopped', 'AbortError');
    await new Promise<void>((go, no) => {
      const stopped = (): void => { clearTimeout(at); no(new DOMException('stopped', 'AbortError')); };
      const at = setTimeout(() => { signal.removeEventListener('abort', stopped); go(); }, POLL[Math.min(n, POLL.length - 1)]);
      signal.addEventListener('abort', stopped, { once: true });
    });
  }
}

/** Stop the run: the runner ends its agents at their next turn. */
export async function cancel(run: string): Promise<void> {
  await agents.post(`/runs/${encodeURIComponent(run)}/cancel`);
}

/** The model turns the run's agents have taken so far. */
export function stepsOf(tree: Agent[] = []): number {
  return tree.reduce((n, a) => n + (a.steps ?? 0) + stepsOf(a.children), 0);
}
