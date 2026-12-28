// Whether what has a page of its own is a link to it, and whether every link leads to a page (site-frame U56: "ui에서 분명
// 더 자세한 정보로 이어져야 할 곳"). Two counts over every page of the sweep (pages.js):
//   names — the things the mock site knows that have a page (a policy, a preset, a key, a project, a person, a job, a
//           record), said by name in a page's text with no link on it, elsewhere than on their own page;
//   dead  — the links of all those pages that open no page: "없는 페이지", an error, or a 404.
// Not counted: a name in a heading of its own item, in a field or a choice, in code a person copies (pre), on a button, on a
// line that opens (summary: a press opens it, and the link is in what it opens to).
const { chromium } = require('playwright');
const { PAGES, SERVER, context, BASE } = require('./pages');

const NAMES = [['컨테이너', 'dev', '/sandbox/containers/dev'], ['프리셋', 'daily', '/agents/presets/daily'], ['키', 'anthropic/main', '/agents/keys'],
               ['프로젝트', 'lab', '/projects/lab'], ['사람', 'bob', '/account/admin/users/bob'],
               ['스크립트', 'fsx', '/approvals/records/script/fsx'], ['기능 단위', 'tool-text', '/sandbox/units/tool-text']];
const MORE = [['/agents/runs/run:b1', 'ul.branches'], ['/handbook/tree?id=n:e1', '.kg-rows[data-rows]'], ['/sandbox/new-container', 'main form']];

/** The names a page says without a link, each with where. */
function unlinked(names) {
  const here = location.pathname + location.search, out = [];
  const walk = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const el = n.parentElement;
    if (!el || el.closest('a, button, select, textarea, pre, h1, h2, svg, dialog, .menu, label, summary') || !el.getClientRects().length) continue;
    for (const [kind, name, page] of names) {
      if (here === page || !new RegExp(`(^|[^\\p{L}\\p{N}_./@\\\\-])${name.replace('/', '\\/')}($|[^\\p{L}\\p{N}_/@\\\\-])`, 'u').test(n.textContent)) continue;
      const item = el.closest('.item, tr, li, .store-card');  // a row says its thing once with the link, and may say its name again
      if (item && (item.id === name || item.querySelector(`a[href="${page}"]`))) continue;
      out.push(`${kind} ${name} · "${el.textContent.trim().slice(0, 60)}"`);
    }
  }
  return out;
}

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await context(browser, false, 1280);
  const page = await ctx.newPage();
  page.setDefaultTimeout(10000);
  const bad = [], links = new Map();
  let pages = 0;
  for (const [path, sel] of [...PAGES, ...MORE]) {
    if (SERVER[path]) continue;
    await page.goto(BASE + path);
    await page.waitForSelector(sel);
    await page.waitForTimeout(250);  // what a page fills in after it is drawn
    pages++;
    for (const w of await page.evaluate(unlinked, NAMES)) bad.push(`BAD  name · ${path} · ${w}`);
    for (const href of await page.$$eval('a[href^="/"]', (as) => as.map((a) => a.getAttribute('href')))) if (!links.has(href)) links.set(href, path);
  }
  let opened = 0;
  for (const [href, from] of links) {
    if (href === '/' || /^\/auth\/|\/api\//.test(href)) continue;  // the sign-in's pages, downloads and files shown as text: other documents
    await page.goto(BASE + href);
    const said = await page.waitForFunction(() => { const h = document.querySelector('main h1'); return h && h.textContent; }, null, { timeout: 8000 }).then((x) => x.jsonValue(), () => 'nothing drawn');
    opened++;
    if (/없는 페이지|문제가 생겼습니다|nothing drawn/.test(said)) bad.push(`BAD  dead · ${from} → ${href} · ${said} ${await page.evaluate(() => document.querySelector('main')?.innerText.slice(0, 120) ?? '')}`.replace(/\n/g, ' '));
  }
  console.log(`links: ${pages} pages, ${opened} links opened, violations: ${bad.length} — names without a link ${bad.filter((b) => b.includes(' name ')).length}, dead ${bad.filter((b) => b.includes(' dead ')).length}`);
  for (const b of bad) console.log(b);
  await browser.close();
})();
