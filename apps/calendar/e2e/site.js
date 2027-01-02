// What the mock site (web/e2e/mock.js) has of the calendar's service (portal/calendar.py, portal/todo.py), in memory and in its
// shapes: the calendars, the events, the to-dos, what is linked to what, the devices, the feeds. The to-do app calls it too.
const { json, body } = require('../../../web/e2e/serve');

const ORIGIN = 'http://mock.local';
const RIGHTS = ['members', 'settings', 'grant', 'event.assign', 'task.assign'];  // what the tester, its owner, may do in lab (portal/permissions.py)
let rights;
let calendars, events, feeds, seq, tasks, devices;
let ties;  // the links: pairs of addresses (portal/todo.py links)
const TASK_FIELDS = ['text', 'done', 'due', 'rank', 'assignee', 'state', 'day', 'due_at', 'note', 'est', 'star', 'rrule', 'parent', 'began', 'alarms'];
const SETTLING = 3600;  // seconds a day put down is still being written
function newTask(d) {
  const x = { text: '', done: false, state: '', day: '', due: '', due_at: '', note: '', est: 0, star: false, rrule: '', parent: '', done_at: 0, alarms: [], alarms_else: 0, group: '', assignee: '', by: 'tester', rank: tasks.length + 1, began: d.state === 'doing' ? now() : '', moved: [], created: Date.now() / 1000, ...d,
              id: `t${++seq}`, updated: d.updated || seq };
  tasks.push(x); return x;
}
const now = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
/** A to-do's fields changed, and what is kept of it: when it was begun, the days it had. */
function change(x, d) {
  if (!('began' in d) && !d.done && d.state === 'doing' && !x.began) x.began = now();
  for (const f of ['day', 'due']) if (f in d && x[f] && d[f] !== x[f] && Date.now() / 1000 - x.created > SETTLING) x.moved = [...x.moved, { field: f, was: x[f], at: Date.now() / 1000, by: 'tester' }];
  for (const k of TASK_FIELDS) if (k in d) x[k] = d[k];
}
const DAY = 86400_000;
const parse = (s, allday) => (allday || /^\d{4}-\d{2}-\d{2}$/.test(s) ? new Date(`${s}T00:00:00Z`) : new Date(s));
const fmt = (d, allday) => (allday ? d.toISOString().slice(0, 10) : d.toISOString().replace(/\.\d{3}Z$/, 'Z'));
function expand(e, lo, hi) {
  const start = parse(e.start, e.allday), end = parse(e.end, e.allday), len = end - start;
  const freq = (/FREQ=(\w+)/.exec(e.rrule || '') || [])[1];
  const stepDays = { DAILY: 1, WEEKLY: 7 }[freq];
  const out = [];
  for (let s = start, n = 0; s < hi && n < 400; n++, s = stepDays ? new Date(s.getTime() + stepDays * DAY) : new Date(hi.getTime() + 1)) {
    if (s.getTime() + len <= lo) continue;
    if (!freq && n > 0) break;
    if ((e.exdates || []).includes(fmt(s, e.allday))) continue;
    out.push({ ...e, start: fmt(s, e.allday), end: fmt(new Date(s.getTime() + len), e.allday), first: e.start, recurring: !!freq });
    if (!freq) break;
  }
  return out;
}

function reset() {
  calendars = [{ id: 'u-1', owner: 'tester', kind: 'user', name: '내 캘린더', color: '', main: true, created: 1 },
               { id: 'g-1', owner: 'lab', kind: 'group', name: 'lab', color: '#33aa55', main: true, created: 2 }];
  events = []; feeds = []; seq = 0; tasks = []; ties = []; devices = [];
  rights = RIGHTS.slice();
}

module.exports = {
  reset,
  guides: ['calendar'],
  pages: [['/calendar', '.cal-weeks .cal-week'], ['/calendar?v=week', '.wk-body']],
  calendars: () => calendars.slice(),
  events: () => events.slice(),
  tasks: () => tasks.slice(),
  ties: () => ties.map((l) => l.slice()),
  devices: () => devices.slice(),
  rights: (list) => { rights = list || RIGHTS.slice(); },
  addTask: (x) => newTask(x),
  addEvent: (x) => { const e = { id: `e${++seq}`, cal: 'u-1', description: '', location: '', allday: false, rrule: '', exdates: [], status: 'CONFIRMED', created: 1, created_by: 'tester', updated: 1, updated_by: 'tester', seq: 0, assignee: '', alarms: [], alarms_else: 0, ...x }; events.push(e); return e; },
  dropEvent: (summary) => { events = events.filter((e) => e.summary !== summary); },
  tie: (a, b) => { ties.push([a, b].sort()); },

  /** The answer to a request, or null: it is not for this service. */
  async answer(route, { req, path: p, query: q, uid }) {
    let m;
    if (p.startsWith('/calendar/api/v1/')) {
      if (!uid) return json(route, 401, { error: 'sign in first' });
      const rest = p.slice('/calendar/api/v1/'.length);
      if (req.method() === 'OPTIONS') return json(route, 200, { about: '', list: rest, asks: {}, fields: {}, shows: {} });
      if (rest === 'calendars' && req.method() === 'GET') return json(route, 200, { calendars, projects: ['lab'], rights: { lab: rights } });
      if (rest === 'calendars' && req.method() === 'POST') {
        const d = body(req);
        if (!d.name) return json(route, 400, { error: 'name 을(를) 적으세요.' });
        const c = { id: `${d.group ? 'g' : 'u'}-${++seq}`, owner: d.group || uid, kind: d.group ? 'group' : 'user', name: d.name, color: d.color || '', main: false, created: 3 };
        calendars.push(c); return json(route, 201, c);
      }
      if ((m = /^calendars\/([\w-]+)$/.exec(rest))) {
        const c = calendars.find((x) => x.id === m[1]);
        if (!c) return json(route, 404, { error: '그런 캘린더가 없습니다.' });
        if (req.method() === 'PATCH') { const d = body(req); if ('name' in d) c.name = d.name; if ('color' in d) c.color = d.color; return json(route, 200, c); }
        if (req.method() === 'DELETE') { if (c.main) return json(route, 409, { error: '기본 캘린더는 지울 수 없습니다.' }); calendars = calendars.filter((x) => x !== c); events = events.filter((e) => e.cal !== c.id); return route.fulfill({ status: 204, body: '' }); }
      }
      if (rest === 'devices' && req.method() === 'GET') return json(route, 200, { devices: devices.map(({ password, ...d }) => d), url: `${ORIGIN}/calendar/dav/`, username: uid });
      if (rest === 'devices' && req.method() === 'POST') {
        const name = (body(req).name || '').trim();
        if (!name) return json(route, 400, { error: 'name 을(를) 적으세요.' });
        const d = { id: `d${++seq}`, name, created: seq, last_used: 0, password: `pw-${seq}-xxxxxxxxxxxxxxxxxxxx` };
        devices.push(d); return json(route, 201, { ...d, username: uid, url: `${ORIGIN}/calendar/dav/` });
      }
      if ((m = /^devices\/(\w+)$/.exec(rest)) && req.method() === 'DELETE') { const n = devices.length; devices = devices.filter((d) => d.id !== m[1]); return n === devices.length ? json(route, 404, { error: '그런 기기가 없습니다.' }) : route.fulfill({ status: 204, body: '' }); }
      if (rest === 'members' && req.method() === 'GET') return json(route, 200, { group: q.get('group'), members: ['bob', 'tester'] });
      if (rest === 'tasklists' && req.method() === 'GET') return json(route, 200, { lists: [{ id: 'mine', name: '내 것만' }, { id: 'assigned', name: '내가 맡은 것만' }, { id: '@lab', name: '프로젝트 lab' }] });
      // the to-dos and the links (portal/todo.py): what each view holds, one level under another, and what is linked to what
      const shownTask = (x) => ({ ...x, blocks: ties.filter((l) => l.includes(`task:${x.id}`)).map((l) => events.find((e) => l.includes(`event:${e.id}`))).filter(Boolean)
        .sort((a, b) => a.start.localeCompare(b.start)).map((e) => ({ id: e.id, cal: e.cal, summary: e.summary, start: e.start, end: e.end, allday: e.allday })) });
      if (rest === 'tasks' && req.method() === 'GET') {
        const list = q.get('list') || 'mine', own = (x) => !x.group && x.by === uid;
        const has = list[0] === '@' ? (x) => x.group === list.slice(1) : { mine: own, assigned: (x) => x.assignee === uid, all: (x) => own(x) || x.assignee === uid, every: (x) => own(x) || !!x.group }[list];
        if (!has) return json(route, 400, { error: 'list' });
        return json(route, 200, { tasks: tasks.filter(has).sort((a, b) => (a.done - b.done) || (a.done ? b.updated - a.updated : a.rank - b.rank)).map(shownTask) });
      }
      if (rest === 'tasks' && req.method() === 'POST') {
        const d = body(req), text = (d.text || '').trim();
        if (!text) return json(route, 400, { error: 'text 을(를) 적으세요.' });
        if (d.due && !/^\d{4}-\d{2}-\d{2}$/.test(d.due)) return json(route, 400, { error: 'due 는 날짜(2026-11-02)입니다.' });
        return json(route, 201, shownTask(newTask({ ...d, text })));
      }
      if (rest === 'tasks/clear-done' && req.method() === 'POST') { const n = tasks.filter((x) => x.done && !x.group).length; tasks = tasks.filter((x) => !x.done || x.group); return json(route, 200, { removed: n }); }
      if (rest === 'tasks/several' && req.method() === 'POST') {  // all of it or nothing
        const d = body(req), changes = d.changes || [], gone = d.remove || [], of = (id) => tasks.find((y) => y.id === id);
        if ([...changes.map((c) => c.id), ...gone].some((id) => !of(id))) return json(route, 404, { error: '그런 할 일이 없습니다.' });
        for (const { id, ...c } of changes) change(of(id), c);
        const n = tasks.length;
        tasks = tasks.filter((y) => !gone.includes(y.id) && !gone.includes(y.parent));
        return json(route, 200, { tasks: changes.map((c) => shownTask(of(c.id))), removed: n - tasks.length });
      }
      if ((m = /^tasks\/(\w+)\/block$/.exec(rest)) && req.method() === 'POST') {
        const x = tasks.find((y) => y.id === m[1]), d = body(req);
        if (!x) return json(route, 404, { error: '그런 할 일이 없습니다.' });
        const end = d.end || new Date(new Date(d.start).getTime() + (x.est || 60) * 60000).toISOString().replace(/\.\d{3}Z$/, 'Z');
        const e = { id: `e${++seq}`, cal: d.cal || 'u-1', summary: x.text, description: '', location: '', start: d.start, end, allday: false, rrule: '', exdates: [], alarms: [], alarms_else: 0, status: 'CONFIRMED',
                    created: 1, created_by: uid, updated: 1, updated_by: uid, seq: 0, assignee: '' };
        events.push(e); ties.push([`event:${e.id}`, `task:${x.id}`]);
        if (d.day && !x.day) x.day = d.day;
        return json(route, 201, { event: e, task: shownTask(x) });
      }
      if ((m = /^tasks\/(\w+)$/.exec(rest))) {
        const x = tasks.find((y) => y.id === m[1]);
        if (!x) return json(route, 404, { error: '그런 할 일이 없습니다.' });
        if (req.method() === 'GET') return json(route, 200, shownTask(x));
        if (req.method() === 'PATCH') {
          const d = body(req); change(x, d);
          x.updated = Date.now() / 1000 + ++seq / 1000;
          if ('done' in d) { x.done_at = d.done ? x.updated : 0; if (d.done) x.state = ''; }
          if (d.done && x.rrule === 'FREQ=DAILY') { newTask({ ...x, id: undefined, rrule: '' }); const next = d.today.slice(0, 8) + String(+d.today.slice(8) + 1).padStart(2, '0'); Object.assign(x, { done: false, done_at: 0, day: x.day && next, due: x.due && next }); }
          return json(route, 200, shownTask(x));
        }
        if (req.method() === 'DELETE') { tasks = tasks.filter((y) => y !== x && y.parent !== x.id); ties = ties.filter((l) => !l.includes(`task:${x.id}`)); return route.fulfill({ status: 204, body: '' }); }
      }
      if (rest === 'links/moved' && req.method() === 'POST') { const d = body(req), at = (s) => (d.from.endsWith('/') ? s.startsWith(d.from) : s === d.from); ties = ties.map((l) => l.map((s) => (at(s) ? d.to + s.slice(d.from.length) : s))); return json(route, 200, { moved: 1 }); }
      if (rest === 'links' && req.method() === 'POST') { const d = body(req); ties.push([d.a, d.b].sort()); return json(route, 201, { a: d.a, b: d.b }); }
      if (rest === 'links' && req.method() === 'DELETE') { const a = q.get('a'), b = q.get('b'); ties = ties.filter((l) => !(l.includes(a) && l.includes(b))); return route.fulfill({ status: 204, body: '' }); }
      if (rest === 'links' && req.method() === 'GET') {
        const of = q.get('of');
        return json(route, 200, { of, links: ties.filter((l) => l.includes(of)).map((l) => l.find((s) => s !== of)).map((address) => {
          const [kind, id] = [address.slice(0, address.indexOf(':')), address.slice(address.indexOf(':') + 1)];
          if (kind === 'task') { const x = tasks.find((y) => y.id === id); return x && { address, kind, id, title: x.text, done: x.done, due: x.due, day: x.day, group: x.group }; }
          if (kind === 'event') { const e = events.find((y) => y.id === id); return e && { address, kind, id, title: e.summary, start: e.start, end: e.end, allday: e.allday, cal: e.cal }; }
          return { address, kind, vault: id.slice(0, id.indexOf('/')), path: id.slice(id.indexOf('/') + 1) };
        }).filter(Boolean) });
      }
      if (rest === 'events' && req.method() === 'GET') {
        const lo = parse(q.get('from')), hi = parse(q.get('to'));
        const want = (q.get('cal') || '').split(',').filter(Boolean);
        const out = events.filter((e) => !want.length || want.includes(e.cal)).flatMap((e) => expand(e, lo, hi)).sort((a, b) => a.start.localeCompare(b.start))
          .map((e) => ({ ...e, tasks: ties.filter((l) => l.includes(`event:${e.id}`)).map((l) => tasks.find((x) => l.includes(`task:${x.id}`))).filter(Boolean).map((x) => ({ id: x.id, text: x.text, done: x.done })) }));
        return json(route, 200, { events: out });
      }
      if (rest === 'events' && req.method() === 'POST') {
        const d = body(req);
        if (!d.summary) return json(route, 400, { error: '제목 을(를) 적으세요.' });
        const e = { id: `e${++seq}`, cal: d.cal, summary: d.summary, description: d.description || '', location: d.location || '', start: d.start,
                    end: d.end || d.start, allday: !!d.allday, rrule: d.rrule || '', exdates: d.exdates || [], status: 'CONFIRMED', created: 1, created_by: uid, updated: 1, updated_by: uid, seq: 0, assignee: d.assignee || '', alarms: d.alarms || [], alarms_else: 0 };
        events.push(e);
        return json(route, 201, e);
      }
      if ((m = /^events\/(\w+)$/.exec(rest))) {
        const e = events.find((x) => x.id === m[1]);
        if (!e) return json(route, 404, { error: '그런 일정이 없습니다.' });
        if (req.method() === 'GET') return json(route, 200, e);
        if (req.method() === 'PATCH') { const d = body(req); Object.assign(e, d, 'alarms' in d ? { alarms_else: 0 } : {}, { seq: e.seq + 1, updated_by: uid }); return json(route, 200, e); }
        if (req.method() === 'DELETE') { events = events.filter((x) => x !== e); ties = ties.filter((l) => !l.includes(`event:${e.id}`)); return route.fulfill({ status: 204, body: '' }); }
      }
      if (rest === 'feeds' && req.method() === 'GET') return json(route, 200, { feeds: feeds.map((f) => ({ ...f, url: `${ORIGIN}/calendar/feed/${f.token}.ics` })) });
      if (rest === 'feeds' && req.method() === 'POST') { const f = { token: `tok${++seq}`, cals: body(req).cals || [], name: body(req).name || '', created: 1 }; feeds.push(f); return json(route, 201, { ...f, url: `${ORIGIN}/calendar/feed/${f.token}.ics` }); }
      if ((m = /^feeds\/(\w+)$/.exec(rest)) && req.method() === 'DELETE') { feeds = feeds.filter((f) => f.token !== m[1]); return route.fulfill({ status: 204, body: '' }); }
      return json(route, 404, { error: 'no such api' });
    }
    return null;
  },
};
