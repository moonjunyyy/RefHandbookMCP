// New photos of a large library (docs/photos.md §3): more wait than are asked about as the page opens, and the worker is at the reading of the
// rest for a long time yet. What the policy has said so far stands there, how many it was not asked of yet is said, and they come in while
// the worker goes on. The service is real; how far it has come is this test's word.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

run('late', async ({ page, step, sleep, open, texts }) => {
  const { library } = await start({ PHOTO_ROUND: '1' }), base = `/photos/api/v1/libraries/${library}`;
  const api = async (rest = '') => JSON.parse((await ask({ method: 'GET', path: `${base}${rest}`, headers: {}, body: '' })).body);
  for (let i = 0; i < 300 && (await api('/now')).working; i++) await sleep(100);
  const lib = await api(), all = await api('/suggest?offset=0'), now = await api('/now');
  let come = false, asked = 0;
  const give = (d) => (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(d()) });
  await page.route((u) => u.pathname === base, (r) => (r.request().method() === 'GET' ? give(() => ({ ...lib, waiting: 5000, working: true }))(r) : r.fallback()));
  await page.route((u) => u.pathname === `${base}/now`, give(() => ({ ...now, working: true, asked: come ? { n: 5000, open: false } : { n: 400, open: true } })));
  await page.route((u) => u.pathname === `${base}/suggest`, give(() => { asked += 1; return come ? all : { ...all, total: 5000, groups: all.groups.slice(0, 1), counts: { ...all.counts, later: 4600 } }; }));
  const groups = () => page.$$eval('.sort-group', (e) => e.length), line = () => texts('.sort-head').then((x) => x[0]);
  await open(`/photos/${library}/sort`, '.sort-group .shot img[src]');
  step('정책이 아직 말하지 않은 사진이 몇 장인지 말한다: 모르는 사진으로 치지 않는다', await groups() === 1 && /4,600장은 아직 정책으로 살펴보는 중/.test(await line()) && !/모름 4/.test(await line()), await line());
  await sleep(2500);
  step('새로 말한 것이 없으면 다시 그리지 않는다', asked === 1 && await groups() === 1, `${asked}`);
  come = true;
  const more = await page.waitForFunction((n) => document.querySelectorAll('.sort-group').length === n, all.groups.length, { timeout: 12000 }).then(() => true, () => false);
  step('일꾼이 나머지를 읽는 동안에도 말한 대로 나온다', more && !/살펴보는 중/.test(await line()), `${await groups()} / ${all.groups.length} · ${await line()}`);
});
