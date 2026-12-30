// What the mock site (web/e2e/mock.js) has of the chat: the inference server behind /chat/api/ (m00nny_utils
// torch/inference/server.py, OpenAI's shapes) with one model, whose answers come as server-sent events; the agents' runs
// a turn on a key is (/agents/api/v1/runs, docs/agents.md §9 — the keys themselves are the refhandbook app's mock's); and
// the chat's pages, for the measures that go over every page of the site.
//   state.mode     ok · down (nginx's 502: the server cannot be reached) · slow (the answer after `slowMs`, for stopping one)
//                  · absent (a host with no route to a server: the app's page answers in its place)
//   state.asked    every request's body
//   state.runMode  how a run started now goes: done (after `runMs`) · slow (on until it is cancelled) · failed (the runner
//                  says why) · refused (its start is refused, as for a key the person does not have)
//   state.runs     every run started: {id, body, began, mode, cancelled, session} — session: the RefHandbook session its
//                  block works in (agents/crew.py opens one for a block whose flow says handbook)
const state = {};
const RUN = /^\/agents\/api\/v1\/runs\/(run:chat\d+)(\/cancel)?$/;

module.exports = {
  state,
  reset() {
    Object.assign(state, { mode: 'ok', slowMs: 4000, asked: [], answer: (q) => `**받은 말**: ${q}\n\n- 하나\n- 둘\n\n$x^2$`,
                           runMode: 'done', runMs: 700, runs: [] });
  },
  guides: ['chat'],
  pages: [['/chat', '.chat .chat-compose textarea']],

  /** The answer to a request, or null: it is not for this app. */
  async answer(route, { path, method, body, uid, json }) {
    if (path === '/agents/api/v1/runs' && method === 'POST') return this.start(body(), uid, json);
    const run = RUN.exec(decodeURIComponent(path));
    if (run) return this.run(run[1], !!run[2], uid, json);
    if (!path.startsWith('/chat/api/v1/')) return null;
    if (!uid) return json(401, { error: { message: 'sign in first' } });
    if (state.mode === 'absent') return route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><html><body></body></html>' });
    if (state.mode === 'down') return route.fulfill({ status: 502, contentType: 'text/html', body: '<html><body><h1>502 Bad Gateway</h1></body></html>' });
    if (path === '/chat/api/v1/models') return json(200, { object: 'list', data: [{ id: 'gemma-test', object: 'model', owned_by: 'm00nny_utils' }] });
    if (path !== '/chat/api/v1/chat/completions' || method !== 'POST') return json(404, { error: { message: 'no such api' } });
    const asked = body();
    state.asked.push(asked);
    if (state.mode === 'slow') await new Promise((r) => setTimeout(r, state.slowMs));
    const last = [...asked.messages].reverse().find((x) => x.role === 'user');
    const id = `chatcmpl-${state.asked.length}`;
    const ev = (delta, finish = null) => `data: ${JSON.stringify({ id, object: 'chat.completion.chunk', created: 1767000000, model: 'gemma-test', choices: [{ index: 0, delta, finish_reason: finish }] })}\n\n`;
    const said = [ev({ role: 'assistant' }), ...state.answer(last ? last.content : '').match(/[\s\S]{1,6}/g).map((content) => ev({ content })), ev({}, 'stop'), 'data: [DONE]\n\n'];
    try { return await route.fulfill({ status: 200, contentType: 'text/event-stream', body: said.join('') }); } catch { return true; }  // one the page stopped
  },

  /** POST /agents/api/v1/runs: a run started at once (the person's own), or refused as agents/api.py refuses one. */
  start(b, uid, json) {
    if (!uid) return json(401, { error: { code: 'unauthorized', message: 'sign in first' } });
    if (state.runMode === 'refused') return json(400, { error: { code: 'invalid', message: 'block 답하기: gemini/old is not a key you registered' } });
    const id = `run:chat${state.runs.length + 1}`;
    state.runs.push({ id, body: b, began: Date.now(), mode: state.runMode, cancelled: false, session: `S${101 + state.runs.length}-c0ffee` });
    return json(201, { id, title: b.title, phase: 'approved', state: 'open', agents: 0, tokens: 0, requested_by: 'user', requested: Date.now() / 1000 });
  },

  /** GET /agents/api/v1/runs/{run}, or its cancel: the run's phase by its age and its mode; done, its block's answer to the
   * last of the person's turns in its goal. */
  run(id, cancelling, uid, json) {
    if (!uid) return json(401, { error: { code: 'unauthorized', message: 'sign in first' } });
    const r = state.runs.find((x) => x.id === id);
    if (!r) return json(404, { error: { code: 'not_found', message: `no run ${id}` } });
    if (cancelling) { r.cancelled = true; return json(200, { id, phase: 'running' }); }
    const age = Date.now() - r.began;
    const phase = r.cancelled ? 'cancelled' : r.mode === 'slow' || age < state.runMs ? 'running' : r.mode === 'failed' ? 'failed' : 'done';
    const asked = [...r.body.goal.matchAll(/<user>\n([\s\S]*?)\n<\/user>/g)].pop();
    return json(200, { id, title: r.body.title, phase, state: ENDED.includes(phase) ? 'closed' : 'open', goal: r.body.goal, flow: r.body.flow, session: r.session,
      error: phase === 'failed' ? 'the provider refused: overloaded' : null, usage: { input: 0, output: 0, cache_read: 0 },
      tree: [{ id: 'a1', conductor: true, steps: 0, children: [{ id: 'a2', block: '답하기', steps: Math.max(1, Math.floor(age / 250)), children: [] }] }],
      result: phase === 'done' ? { outcome: 'done', text: state.answer(asked ? asked[1] : ''), notes: [] } : null, board: [] });
  },
};
const ENDED = ['done', 'failed', 'cancelled'];
