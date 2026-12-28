// What the mock site (web/e2e/mock.js) has of the chat: the inference server behind /chat/api/ (m00nny_utils
// torch/inference/server.py, OpenAI's shapes) with one model, whose answers come as server-sent events; and the chat's pages,
// for the measures that go over every page of the site.
//   state.mode     ok · down (nginx's 502: the server cannot be reached) · slow (the answer after `slowMs`, for stopping one)
//   state.asked    every request's body
const state = {};

module.exports = {
  state,
  reset() { Object.assign(state, { mode: 'ok', slowMs: 4000, asked: [], answer: (q) => `**받은 말**: ${q}\n\n- 하나\n- 둘\n\n$x^2$` }); },
  guides: ['chat'],
  pages: [['/chat', '.chat .chat-compose textarea']],

  /** The answer to a request, or null: it is not for this app. */
  async answer(route, { path, method, body, uid, json }) {
    if (!path.startsWith('/chat/api/v1/')) return null;
    if (!uid) return json(401, { error: { message: 'sign in first' } });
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
};
