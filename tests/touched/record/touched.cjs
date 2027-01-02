// What a Node process reads of a tree, written down as it goes (tests/touched): each file it reads or writes, each folder it
// lists, each module it loads. Loaded by --require (NODE_OPTIONS), so a process that a script starts is of it too.
const { TOUCHED_OUT: OUT, TOUCHED_ROOT: ROOT, TOUCHED_ALSO: ALSO = '' } = process.env;
if (OUT && ROOT) {
  const fs = require('fs'), path = require('path'), { fileURLToPath } = require('url'), Module = require('module');
  const root = ROOT.replace(/\/$/, '') + '/', also = ALSO.split(':').filter(Boolean), seen = new Set();
  const append = fs.appendFileSync, file = path.join(OUT, `node-${process.pid}`);
  const put = (kind, at) => {
    try {
      const full = path.resolve(at instanceof URL || String(at).startsWith('file:') ? fileURLToPath(at) : String(at));
      const name = full.startsWith(root) ? full.slice(root.length) : also.some((x) => full.startsWith(x)) ? full : '';
      const line = `${kind}\t${name}\n`;
      if (name && !seen.has(line)) { seen.add(line); append(file, line); }
    } catch { /* a number of an open file, a name that is none */ }
  };
  const writes = (flags) => typeof flags === 'number' ? (flags & 3) !== 0 : /[wax+]/.test(flags || 'r');
  const flagsOf = (name, given) => name.startsWith('open') ? (typeof given === 'function' ? 'r' : given) : name.startsWith('write') || name.startsWith('append') ? 'w' : 'r';
  const wrap = (on, names, kind) => {
    for (const name of names) {
      const was = on[name];
      if (typeof was !== 'function') continue;
      on[name] = Object.assign(function touched(at, given, ...rest) { put(kind || (writes(flagsOf(name, given)) ? 'w' : 'r'), at); return was.call(this, at, given, ...rest); }, was);
    }
  };
  wrap(fs, ['readFile', 'readFileSync', 'open', 'openSync', 'createReadStream', 'writeFile', 'writeFileSync', 'appendFile', 'appendFileSync']);
  wrap(fs, ['createWriteStream'], 'w');
  wrap(fs, ['readdir', 'readdirSync', 'opendir', 'opendirSync'], 'd');
  wrap(fs.promises, ['readFile', 'open', 'writeFile', 'appendFile']);
  wrap(fs.promises, ['readdir', 'opendir'], 'd');
  Module.syncBuiltinESMExports();
  Module.registerHooks?.({ load(url, context, next) { if (url.startsWith('file:')) put('r', url); return next(url, context); } });
  process.on('exit', () => Object.keys(require.cache).forEach((x) => put('r', x)));
}
