/* The bed's site in a browser, signed in as one of its people. As a command it opens pages and says what went wrong on them:

     bed.py try TREE -- node tests/bed/pages.js mina /tmp/shots / /calendar /photos      (TREE with its apps built)

   or, from another script: const { as } = require("./pages.js"); const page = await as("mina"); */
const { chromium } = require(process.env.BED_PLAYWRIGHT || "/opt/browser/node_modules/playwright");
const { site, port, keys } = JSON.parse(process.env.BED);
for (const k of Object.keys(process.env)) if (/_proxy$/i.test(k)) delete process.env[k]; // the sandbox's way out: the site is in here

let browser;
async function as(uid, more = {}) {
  browser ??= await chromium.launch({ args: [`--host-resolver-rules=MAP *:443 127.0.0.1:${port}`] });
  const context = await browser.newContext({ ignoreHTTPSErrors: true, locale: "ko-KR", timezoneId: "Asia/Seoul", viewport: { width: 1280, height: 860 }, ...more });
  const page = await context.newPage();
  await page.goto(`https://${site}/auth/login`);
  await page.fill("[name=uid]", uid);
  await page.fill("[name=password]", keys[uid]);
  await Promise.all([page.waitForURL((u) => !u.pathname.startsWith("/auth/login")), page.press("[name=password]", "Enter")]);
  return page;
}
module.exports = { as, close: () => browser?.close() };

if (require.main === module) (async () => {
  const [uid, to, ...paths] = process.argv.slice(2);
  const page = await as(uid);
  let wrong = 0;
  const say = (what) => { wrong++; console.log("  !", what); };
  page.on("pageerror", (e) => say(e.message));
  page.on("console", (m) => m.type() === "error" && say(m.text()));
  page.on("response", (r) => r.status() >= 400 && say(`${r.status()} ${r.url()}`));
  for (const path of paths) {
    console.log(path);
    await page.goto(`https://${site}${path}`, { waitUntil: "networkidle" });
    await page.screenshot({ path: `${to}/${uid}${path.replace(/\W+/g, "-")}.png` });
  }
  await browser.close();
  process.exit(wrong ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
