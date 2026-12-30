// What the mock site (web/e2e/mock.js) has of the books: their service as it is (budget-host.py runs portal/vault.py on a vault made up for
// it), and the pages for the measures.
const { spawn } = require('child_process');
const path = require('path'), readline = require('readline');

let child = null, n = 0, ready = null;
const waiting = new Map();
/** The service, started by the first that asks. `env`: BUDGET_NEW, with a vault that has no book in it; 'none', with no vault. */
function start(env = {}) {
  ready ??= new Promise((done) => {
    child = spawn('python3', [path.join(__dirname, 'budget-host.py')], { stdio: ['pipe', 'pipe', 'inherit'], env: { ...process.env, ...env } });
    for (const x of [child, child.stdin, child.stdout]) x.unref();
    waiting.set(0, done);
    readline.createInterface({ input: child.stdout }).on('line', (l) => { const d = JSON.parse(l); waiting.get(d.n)(d); waiting.delete(d.n); });
  });
  return ready;
}
async function ask(q) {
  await start();
  return new Promise((done) => {
    waiting.set(++n, (d) => done({ status: d.status, headers: d.headers, body: Buffer.from(d.body, 'base64') }));
    child.stdin.write(`${JSON.stringify({ n, ...q })}\n`);
  });
}

module.exports = {
  start, ask,
  /** What a person does to a note in Obsidian; `note(path)` is what is in it. */
  write: async (at, text) => { await ask({ do: 'write', path: at, text }); },
  note: async (at) => JSON.parse((await ask({ do: 'read', path: at })).body).text,
  guides: ['budget'],
  pages: [['/budget', '.budget-items li'], ['/budget?span=year', '.budget-items li']],
  /** The answer to a request, or null: it is not for this app. */
  async answer(route, { req, path: p, uid, json }) {
    if (!p.startsWith('/budget/api/v1/')) return null;
    if (!uid) return json(401, { error: 'sign in first' });
    const url = new URL(req.url());
    return route.fulfill(await ask({ method: req.method(), path: url.pathname + url.search, headers: req.headers(), body: (req.postDataBuffer() ?? Buffer.from('')).toString('base64') }));
  },
};
