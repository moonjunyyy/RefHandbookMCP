// A remembered browser (portal/devices.py, portal/sso.py): the sign-in page signs it in by itself, and the page after
// a password sign-in that asked to remember it makes its key. The key pair is WebCrypto's ECDSA P-256 with the
// private key not extractable: kept in this origin's IndexedDB, it signs a challenge and is never read out.
// The page says what to do in data-* attributes (data-device = restore | enroll, data-base, data-csrf, data-next).

const DB = 'site-sign-in', STORE = 'device', KEY = 'key';

function idb() {
  return new Promise((ok, no) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => ok(r.result);
    r.onerror = () => no(r.error);
  });
}

async function kept(op, value) {
  const db = await idb();
  return new Promise((ok, no) => {
    const tx = db.transaction(STORE, op === 'get' ? 'readonly' : 'readwrite');
    const s = tx.objectStore(STORE);
    const r = op === 'get' ? s.get(KEY) : op === 'put' ? s.put(value, KEY) : s.delete(KEY);
    r.onsuccess = () => ok(r.result);
    r.onerror = () => no(r.error);
  });
}

const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

async function post(url, body) {
  const r = await fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  let data = {};
  try { data = await r.json(); } catch { /* not JSON */ }
  return [r.status, data];
}

/** Sign in with this browser's key, if it has one: the challenge signed, then on to `next`. */
export async function restore(base, csrf, next) {
  const pair = await kept('get').catch(() => undefined);
  if (!pair || !pair.privateKey) return false;
  const [s1, c] = await post(`${base}/device/challenge`, { csrf });
  if (s1 !== 200) { if (s1 === 401) await kept('delete').catch(() => {}); return false; }
  const sig = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, pair.privateKey, new TextEncoder().encode(c.nonce));
  const [s2, r] = await post(`${base}/device/restore`, { csrf, nonce: c.nonce, sig: b64u(sig), next });
  if (s2 !== 200) { if (s2 === 401) await kept('delete').catch(() => {}); return false; }
  location.replace(r.next || next);
  return true;
}

/** Make this browser's key, give the sign-in its public half, keep the pair, and go on to `next`. */
export async function enroll(base, csrf, next) {
  const pair = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
  const jwk = await crypto.subtle.exportKey('jwk', pair.publicKey);
  const [s, r] = await post(`${base}/device/enroll`, { csrf, next, jwk: { kty: jwk.kty, crv: jwk.crv, x: jwk.x, y: jwk.y } });
  if (s !== 200) throw new Error(r.error || String(s));
  await kept('put', pair);
  location.replace(r.next || next);
}

const el = document.querySelector('[data-device]');
if (el && window.crypto?.subtle && window.indexedDB) {
  const { device, base, csrf, next } = el.dataset;
  if (device === 'restore') restore(base, csrf, next).catch(() => {});
  else if (device === 'enroll') enroll(base, csrf, next).catch(() => {
    el.querySelector('[data-device-state=working]')?.setAttribute('hidden', '');
    el.querySelector('[data-device-state=failed]')?.removeAttribute('hidden');
  });
} else if (el?.dataset.device === 'enroll') {
  el.querySelector('[data-device-state=working]')?.setAttribute('hidden', '');
  el.querySelector('[data-device-state=failed]')?.removeAttribute('hidden');
}
