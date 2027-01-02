// Signing out ends this browser's notifications (portal/notices.py) before it ends the session: what is said in them is the
// person's, and whoever uses the browser next is another. What fails is let go: the push service says by itself that a browser
// is registered no more, and the sign-out never waits for it long.

const form = document.querySelector('form[data-leave]');
const HERE = 'push-device';  // where the pages keep which device this is (web/src/lib/push.ts)

async function end() {
  let here = null;
  try { here = JSON.parse(localStorage.getItem(HERE) ?? 'null'); localStorage.removeItem(HERE); } catch { /* storage may be off */ }
  const worker = await navigator.serviceWorker?.getRegistration(new URL('.', import.meta.url).pathname);
  const sub = await worker?.pushManager?.getSubscription();
  await Promise.allSettled([
    here?.id && fetch(`/apps/site/api/v1/push/devices/${encodeURIComponent(here.id)}`, { method: 'DELETE', credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' } }),
    sub?.unsubscribe(),
  ]);
  for (const n of await worker?.getNotifications() ?? []) n.close();
}

let ended = false;
form?.addEventListener('submit', (ev) => {
  if (ended) return;
  ev.preventDefault();
  void Promise.race([end().catch(() => {}), new Promise((ok) => setTimeout(ok, 3000))]).then(() => { ended = true; form.requestSubmit(ev.submitter); });
});
