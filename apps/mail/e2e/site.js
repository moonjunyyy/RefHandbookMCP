// What the mock site (web/e2e/mock.js) has of the mail: its service as it is (mail-host.py runs portal/mail.py on a mailbox made up
// for it), and the pages for the measures.
const { spawn } = require('child_process');
const path = require('path'), readline = require('readline');

let child = null, n = 0, ready = null;
const waiting = new Map();
/** The service, started by the first that asks. `env`: MAIL_NEW, with no mailbox connected yet. */
function start(env = {}) {
  ready ??= new Promise((done) => {
    child = spawn('python3', [path.join(__dirname, 'mail-host.py')], { stdio: ['pipe', 'pipe', 'inherit'], env: { ...process.env, ...env } });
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

const M = '/mail/m/00000000000000aa';  // the message that is a page, by a name the measures can write down: its own is made up anew each time
module.exports = {
  start, ask,
  happens: async (what) => JSON.parse((await ask(what)).body.toString()),
  guides: [],
  pages: [['/mail', '.mail-rows li'], [M, '.mail-paper'], ['/mail/rules', '.mail-rule-card'], ['/mail/boxes', '.mail-box']],
  /** The answer to a request, or null: it is not for this app. */
  async answer(route, { req, path: p, uid, json }) {
    if (!p.startsWith('/mail/api/v1/')) return null;
    if (!uid) return json(401, { error: 'sign in first' });
    const url = new URL(req.url()), at = url.pathname.replace('/00000000000000aa', `/${(await start()).page}`);
    return route.fulfill(await ask({ method: req.method(), path: at + url.search, headers: req.headers(), body: (req.postDataBuffer() ?? Buffer.from('')).toString('base64') }));
  },
};
