// How many columns the main page has (docs/frame.md §4): as many as the person chose, in every window where a cell is wide enough
// for two marks side by side; where it is not, the home and the settings say so. And the row's height, with what is in it.
const { run } = require('./kit');
const mock = require('./mock');

const HOME = [['calendar', 'upcoming', '2x2'], ['vault', 'recent', '1x2'], ['projects', 'mine', '1x1'], ['calendar', 'launcher', 'icon'], ['vault', 'launcher', 'icon'], ['projects', 'launcher', 'icon'], ['calendar', 'today', '1x1']]
  .map(([app, widget, size]) => ({ app, widget, size }));

run('home-room', async ({ page, step, open }) => {
  const look = (l, more = {}) => mock.put('site', 'prefs', { apps: ['calendar', 'vault', 'projects'], homeCustomized: true, home: HOME, seen: [], look: l, ...more });
  const there = () => page.evaluate(() => {
    const g = document.querySelector('.widgets'), cells = [...g.children];
    return { n: getComputedStyle(g).gridTemplateColumns.split(' ').length / 2, note: document.querySelector('.widths-note').hidden ? '' : document.querySelector('.widths-note').textContent,
      out: cells.filter((c) => c.querySelector('.tile') ? [...c.querySelectorAll('.app-icon, .tile-name')].some((x) => { const a = x.getBoundingClientRect(), b = c.getBoundingClientRect(); return a.top < b.top - 1 || a.bottom > b.bottom + 1 || a.left < b.left - 1 || a.right > b.right + 1; }) : false).length,
      wide: document.documentElement.scrollWidth > document.documentElement.clientWidth };
  });
  const got = {};
  for (const w of [1024, 1180, 1280, 1440, 1920]) for (const n of [4, 5, 6, 7, 8]) {
    await page.setViewportSize({ width: w, height: 860 });
    look({ columns: n });
    await open('/', '.widgets > .widget .app-icon');
    const t = await there();
    (got[w] ??= []).push(t.n);
    if (t.out || t.wide || (t.n < n) !== /칸까지 들어갑니다/.test(t.note)) got.bad = `${w} ${n} ${JSON.stringify(t)}`;
  }
  step('고른 칸 수가 그대로 선다: 1280 창에서 여섯, 넓은 창에서 여덟', !got.bad && got[1280].slice(0, 3).join() === '4,5,6' && got[1440].slice(0, 4).join() === '4,5,6,7' && got[1920].join() === '4,5,6,7,8', JSON.stringify(got));

  await page.setViewportSize({ width: 1024, height: 860 });
  await open('/settings#home', '#home .segs');
  const said = await page.textContent('#home [role=status]');
  step('설정은 이 창에 몇 칸까지인지 말한다', /이 창에는 6칸까지 들어갑니다. 창을 넓히면 8칸이 됩니다./.test(said), said);
  await page.setViewportSize({ width: 1920, height: 860 });
  await page.waitForFunction(() => document.querySelector('#home [role=status]').hidden);
  step('창을 넓히면 그 말이 사라진다', true);

  await page.setViewportSize({ width: 1280, height: 860 });
  const high = {};
  for (const [row, items] of [['low', 3], ['normal', 4], ['tall', 5]]) {
    look({ columns: 6, ...(row === 'normal' ? {} : { row }) });
    await open('/', '.widgets > .widget .app-icon');
    high[row] = await page.evaluate(() => ({ h: Math.round([...document.querySelectorAll('.widgets > .widget')].find((c) => c.dataset.size === '1x1').getBoundingClientRect().height), items: Number(getComputedStyle(document.documentElement).getPropertyValue('--cell-items')) }));
    const t = await there();
    if (t.out || high[row].items !== items) high.bad = `${row} ${JSON.stringify(t)}`;
    await page.screenshot({ path: `out/home-room-${row}.png` });
  }
  step('줄 높이: 낮게 · 보통 · 높게, 아이콘은 어디서나 제 칸 안에', !high.bad && high.low.h < high.normal.h - 15 && high.tall.h > high.normal.h + 15, JSON.stringify(high));
  await page.click('.home-foot a');
  await page.waitForSelector('#home [data-look=row]');
  await page.click('#home [data-look=row] button:text-is("낮게")');
  await page.waitForFunction(() => document.querySelector('#home [data-look=row] [aria-pressed=true]')?.textContent === '낮게');
  step('홈 아래에서 바로 설정의 그 자리로 가고, 고른 높이가 계정에 남는다', mock.get('site', 'prefs').look.row === 'low' && mock.get('site', 'prefs').look.columns === 6);
});
