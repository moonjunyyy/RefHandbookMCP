function h(tag2, attrs, ...children) {
  const el = document.createElement(tag2);
  for (const [k, v] of Object.entries(attrs ?? {})) {
    if (v === void 0 || v === null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") {
      el.addEventListener(k.slice(2).toLowerCase(), v);
    } else if (k === "value" && "value" in el) {
      el.value = String(v);
    } else if (k === "checked" && el instanceof HTMLInputElement) {
      el.checked = Boolean(v);
    } else {
      el.setAttribute(k, v === true ? "" : String(v));
    }
  }
  append(el, children);
  return el;
}
function append(parent, children) {
  for (const c of children) {
    if (c === null || c === void 0 || c === false) continue;
    if (Array.isArray(c)) append(parent, c);
    else parent.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}
function replace(parent, ...children) {
  parent.replaceChildren();
  append(parent, children);
}
function svg(tag2, attrs, ...children) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag2);
  for (const [k, v] of Object.entries(attrs ?? {})) {
    if (v === void 0 || v === null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else el.setAttribute(k, String(v));
  }
  append(el, children);
  return el;
}
function values(form2) {
  const out = {};
  for (const el of Array.from(form2.elements)) {
    const f = el;
    if (!f.name) continue;
    out[f.name] = f.type === "checkbox" ? f.checked : f.value;
  }
  return out;
}
const EN = {
  "건너뛰기": "Skip",
  "다음": "Next",
  "사용 안내": "Usage guide",
  "시작하기": "Get started",
  "안내 완료 상태를 저장하지 못했습니다. 다시 시도하거나 Escape로 닫을 수 있습니다.": "Could not save guide completion. Retry or press Escape to close.",
  "이전": "Back",
  "서버에 닿지 않습니다. 잠시 뒤 다시 시도하세요.": "The server is not reachable. Try again in a moment.",
  "요청이 실패했습니다 ({status})": "The request failed ({status})",
  "내 메뉴": "My menu",
  "불러오는 중…": "Loading…",
  "불러오지 못했습니다.": "Could not load this.",
  "다시 시도": "Retry",
  "앱": "Apps",
  "설정": "Settings",
  "내 블로그": "My blog",
  "글 쓰기와 편집": "Write and edit",
  "내 블로그 만들기": "Make my blog",
  "사이트로": "To the site",
  "로그아웃": "Sign out",
  "로그인": "Sign in",
  "밝게 보기": "Light",
  "어둡게 보기": "Dark",
  "도움말": "Help",
  "보기": "View",
  "보내기": "Send",
  "내용": "Text",
  "불편 알리기": "Report a problem",
  "불편 알리기…": "Report a problem…",
  "무엇을 하려다 어디서 막혔나요?": "What were you doing, and where did it stop you?",
  "화면의 주소 {at} 이 함께 가고, 나와 관리자만 봅니다.": "The page’s address {at} goes with it. Only you and the administrators see it.",
  "알렸습니다. 답은 보드의 제보에 남습니다.": "Reported. The answer will be under Reports on the board.",
  "알리기": "Report",
  "저장하지 않은 변경을 버리고 이동할까요?": "Discard unsaved changes and leave?",
  "이 화면의 파일이 오지 않았습니다. 새로 고침하면 다시 받습니다.": "The files of this page did not come. Reload to fetch them again.",
  "쓰던 글을 버릴까요?": "Throw away what you were writing?",
  "확인": "OK",
  "취소": "Cancel",
  "열기": "Open",
  "메뉴": "Menu",
  "더 보기": "More",
  "닫기": "Close",
  "이 페이지의 키": "Keys on this page",
  "이 목록": "this list",
  // the widgets' parts (frame/widgets.ts)
  "{n}개 더": "{n} more",
  "{title} 메뉴": "{title} menu",
  "{n}개": "{n}",
  "방금": "just now",
  "이전 달": "Previous month",
  "다음 달": "Next month",
  "적음": "Few",
  "많음": "Many",
  "오늘": "Today",
  "내일": "Tomorrow",
  "어제": "Yesterday",
  "가장 많은 날 {n}": "Busiest day {n}",
  "앱 바 편집…": "Edit the app bar…",
  "앱 가게": "App store",
  "⋯ 안에 둘 앱": "Apps kept in ⋯",
  "여기 아래로 끌어 내리세요": "Drag apps below this line",
  "끌어서 옮기기 (키보드는 ↑ ↓)": "Drag to move (↑ ↓ by keyboard)",
  "{name} 옮기기": "Move {name}",
  "{all}개 가운데 {n}번째": "{n} of {all}",
  "앱 바 편집": "The app bar"
};
const LANGS = [["ko", "한국어"], ["en", "English"]];
const CATALOGS = { en: EN };
const LOCALES = { ko: "ko-KR", en: "en-US" };
let current$1 = "ko";
function resolveLang(pref) {
  const known = (x) => LANGS.some(([code]) => code === x);
  const fromBrowser = (navigator.languages ?? [navigator.language]).map((x) => x.toLowerCase().split("-")[0]).find(known);
  return known(pref) ? pref : fromBrowser ?? "ko";
}
function setLang(pref) {
  current$1 = resolveLang(pref);
  document.documentElement.lang = current$1;
  return current$1;
}
const lang = () => current$1;
const locale = () => LOCALES[current$1] ?? "ko-KR";
const n_ = (text) => text;
const said$1 = (text, catalog, values2) => {
  const out = catalog?.[text] ?? text;
  return values2 ? out.replace(/\{(\w+)\}/g, (m, k) => k in values2 ? String(values2[k]) : m) : out;
};
function t(text, values2) {
  return said$1(text, CATALOGS[current$1], values2);
}
const brought = [];
function words(from) {
  const have = {};
  brought.push({ from, have });
  return { t: (text, values2) => said$1(text, have[current$1], values2), n_ };
}
async function speak() {
  await Promise.all(brought.map(async ({ from, have }) => {
    if (have[current$1] || !from[current$1]) return;
    try {
      have[current$1] = (await from[current$1]()).default;
    } catch (e) {
      console.warn("words", current$1, e);
    }
  }));
}
const COLOR_ROLES = ["bg", "card", "soft", "text", "muted", "line", "accent", "link", "ok", "warn", "bad"];
function normalizeHex(value) {
  if (typeof value !== "string") return void 0;
  const hex2 = value.trim().replace(/^#/, "").toLowerCase();
  if (/^[0-9a-f]{3}$/.test(hex2)) return "#" + [...hex2].map((c) => c + c).join("");
  return /^[0-9a-f]{6}$/.test(hex2) ? "#" + hex2 : void 0;
}
const parseRgb = (hex2) => [1, 3, 5].map((i) => parseInt(hex2.slice(i, i + 2), 16));
const hex = (color) => "#" + color.map((c) => c.toString(16).padStart(2, "0")).join("");
const luma = (color) => color.reduce((sum, channel, i) => {
  const c = channel / 255;
  return sum + [0.2126, 0.7152, 0.0722][i] * (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
}, 0);
const contrast = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
const gray = (n) => [n, n, n];
const mix = (a, b, t2) => a.map((n, i) => Math.round(n + (b[i] - n) * t2));
function readable(value, surfaces, ratio = 4.5) {
  const source = parseRgb(value);
  const fits2 = (color) => surfaces.every((surface) => contrast(luma(color), surface) >= ratio);
  if (fits2(source)) return value;
  for (let step2 = 1; step2 <= 255; step2++) {
    for (const end of [0, 255]) {
      const candidate = mix(source, gray(end), step2 / 255);
      if (fits2(candidate)) return hex(candidate);
    }
  }
  for (let n = 0; n <= 255; n++) {
    if (fits2(gray(n))) return hex(gray(n));
  }
  return void 0;
}
const SET_ROOM = 6;
function paletteTokens(colors) {
  const { bg, card, soft, line, accent } = colors;
  const tint = hex(mix(parseRgb(card), parseRgb(accent), 0.08));
  const surfaces = [bg, card, soft].map((c) => luma(parseRgb(c)));
  const tinted = [...surfaces, luma(parseRgb(tint))];
  const tintedText = readable(colors.text, tinted);
  const text = tintedText ?? readable(colors.text, surfaces);
  if (!text) return void 0;
  const accentSoft = tintedText ? tint : card;
  const inks = tintedText ? tinted : surfaces;
  const inkFor = (color) => readable(color, inks) ?? text;
  const muted = inkFor(colors.muted);
  const link2 = inkFor(colors.link);
  const ok = inkFor(colors.ok);
  const warn = inkFor(colors.warn);
  const bad = inkFor(colors.bad);
  const hover = inkFor(hex(mix(parseRgb(link2), parseRgb(text), 0.22)));
  const least = Math.min(...inks.map((surface) => contrast(luma(parseRgb(link2)), surface)));
  const inkOn = (fill) => luma(parseRgb(fill)) >= Math.sqrt(0.0525) - 0.05 ? 0 : 255;
  const ink = inkOn(accent);
  return {
    bg,
    card,
    soft,
    line,
    text,
    muted,
    ok,
    warn,
    bad,
    "bad-text": hex(gray(inkOn(bad))),
    accent: link2,
    "accent-hover": hover,
    "accent-text": hex(gray(inkOn(link2))),
    "accent-soft": accentSoft,
    "accent-fill": accent,
    "accent-fill-hover": hex(mix(parseRgb(accent), gray(255 - ink), 0.14)),
    "accent-fill-text": hex(gray(ink)),
    "set-shift": least < SET_ROOM ? "16%" : "var(--set-shift-default)"
  };
}
const LOOK_KINDS = ["palette", "colorset", "corner", "type", "heading", "mono", "size", "row"];
const FONT_KINDS = ["type", "heading", "mono"];
const THEMES = ["auto", "light", "dark"];
const DEFAULTS = { lang: "auto", theme: "auto", start: "/", apps: [], home: [], seen: [], look: {} };
const frame = {
  uid: null,
  title: "",
  signin: "/auth",
  portal: "/account",
  lang: "ko",
  theme: "auto",
  frame: 0,
  cards: [],
  pages: [],
  kinds: {},
  parts: {},
  menu: [],
  open: [],
  sizes: [],
  grid: 1,
  look: { palette: [], colorset: [], corner: [], type: [], heading: [], mono: [], size: [], row: [], columns: [], fonts: "", groups: {} }
};
const IMAGE = /^(https:\/\/|\/(?!\/))[^\s"'()\\<>;{}]{1,500}$/;
const LOOK = "look";
function lookColors(look, p, scheme) {
  const style = getComputedStyle(document.documentElement);
  const preset = look.palette.find((c) => c.id === p.palette)?.[scheme];
  const overrides = p.colors?.[scheme];
  const legacy = normalizeHex(p.accent);
  const result = Object.fromEntries(COLOR_ROLES.map((role) => {
    const token = role === "link" ? "accent" : role;
    const base = preset?.[token] ?? style.getPropertyValue("--" + scheme + "-" + token);
    return [role, normalizeHex(overrides?.[role]) ?? (role === "accent" || role === "link" ? legacy : void 0) ?? normalizeHex(base) ?? normalizeHex(style.getPropertyValue("--" + token)) ?? "#" + (scheme === "dark" ? "f" : "0").repeat(6)];
  }));
  return result;
}
function editedColors(look, p, scheme) {
  return paletteTokens(lookColors(look, p, scheme));
}
const inRange = (value, max) => typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= max;
const fontSheet = (id, look = frame.look) => `${look.fonts}${id}.css`;
function previewFonts(ids = []) {
  for (const id of ids) {
    const href2 = fontSheet(id);
    if (!frame.look.fonts || document.head.querySelector(`link[data-font-preview="${CSS.escape(id)}"]`)) continue;
    const l = document.createElement("link");
    l.rel = "stylesheet";
    l.href = href2;
    l.dataset.fontPreview = id;
    document.head.append(l);
  }
}
function lookTokens(look, p) {
  const pick = (k) => look[k]?.find((c) => c.id === p[k]);
  const pal = pick("palette");
  const both = {
    ...pick("colorset")?.tokens,
    ...pick("corner")?.tokens,
    ...pick("type")?.tokens,
    ...pick("heading")?.tokens,
    ...pick("mono")?.tokens,
    ...pick("size")?.tokens,
    ...pick("row")?.tokens
  };
  const fonts = look.fonts ? [...new Set(FONT_KINDS.flatMap((k) => (pick(k) ?? look[k]?.[0])?.fonts ?? []))].map((id) => fontSheet(id, look)) : [];
  if (p.columns && look.columns.includes(p.columns)) {
    const gap = p.columns - 1;
    both["home-grid"] = "repeat(auto-fill, minmax(min(100%, max(8.5rem, calc((100% - " + gap + " * var(--gap)) / " + p.columns + "))), 1fr))";
  }
  if (inRange(p.radius, 100)) {
    both.radius = Math.round(p.radius * 0.24) + "px";
    both["radius-s"] = Math.round(p.radius * 0.1) + "px";
  }
  if (p.image && IMAGE.test(p.image)) {
    both["page-image"] = 'url("' + p.image + '")';
    both["page-blur"] = (inRange(p.imageBlur, 30) ? p.imageBlur : 0) + "px";
    both["page-dim"] = (inRange(p.imageDim, 100) ? p.imageDim : 25) + "%";
    both["page-surface"] = "var(--bg)";
  }
  const custom = (scheme) => {
    const own = p.colors?.[scheme];
    if (!normalizeHex(p.accent) && !COLOR_ROLES.some((role) => normalizeHex(own?.[role]))) return {};
    return editedColors(look, p, scheme) ?? {};
  };
  return { light: { ...pal?.light, ...custom("light") }, dark: { ...pal?.dark, ...custom("dark") }, both, fonts };
}
const worn = () => {
  const said2 = document.documentElement.dataset.look;
  return said2 ? JSON.parse(said2) : null;
};
function lookNow() {
  const own = lookTokens(frame.look, prefs.look ?? {}), page = worn();
  return page ? { ...page, both: { ...page.both, ...own.both["root-size"] ? { "root-size": own.both["root-size"] } : {} } } : own;
}
function applyLook() {
  try {
    localStorage.setItem(LOOK, JSON.stringify(lookTokens(frame.look, prefs.look ?? {})));
  } catch {
  }
  putLook(lookNow());
}
function putLook(t2) {
  const el = document.documentElement;
  for (const name of Array.from(el.style)) if (name.startsWith("--")) el.style.removeProperty(name);
  const set = el.getAttribute("data-theme");
  const dark = set ? set === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  for (const [k, v] of Object.entries({ ...dark ? t2.dark : t2.light, ...t2.both })) el.style.setProperty(`--${k}`, v);
  const kept = Array.from(document.head.querySelectorAll("link[data-look-font]"));
  for (const l of kept) if (!t2.fonts.includes(l.getAttribute("href") ?? "")) l.remove();
  for (const href2 of t2.fonts) {
    if (kept.some((l2) => l2.getAttribute("href") === href2 && l2.isConnected)) continue;
    const l = document.createElement("link");
    l.rel = "stylesheet";
    l.href = href2;
    l.setAttribute("data-look-font", "");
    document.head.append(l);
  }
}
let schemeWatched = false;
function cellsOf(s) {
  return { id: s.id, cols: s.cols / frame.grid, rows: s.rows / frame.grid };
}
const isUnit = (s) => frame.grid > 1 && s.cols === 1 && s.rows === 1;
function sizeOf(id) {
  return frame.sizes.find((s) => s.id === id) ?? frame.sizes[0] ?? { id: "1x1", cols: 1, rows: 1 };
}
const prefs = { ...DEFAULTS };
const STORE = "/apps/site/api/store/prefs";
const LOCAL = "prefs";
const KNOWN = "prefs-known";
function applyTheme(theme) {
  const v = THEMES.includes(theme) ? theme : "auto";
  if (v === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", v);
  document.cookie = `theme=${v}; path=/; max-age=31536000; samesite=lax`;
  frame.theme = v;
  applyLook();
  if (!schemeWatched) {
    schemeWatched = true;
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyLook());
  }
}
function fromStored(raw, cards) {
  const p = { ...DEFAULTS, ...raw, apps: [...DEFAULTS.apps] };
  if ("apps" in raw) p.apps = Array.isArray(raw.apps) ? raw.apps : [];
  if (!Array.isArray(p.home)) p.home = [];
  p.files = p.files && typeof p.files === "object" ? {
    hidden: p.files.hidden === true,
    desc: p.files.desc === true,
    sort: typeof p.files.sort === "string" ? p.files.sort : void 0
  } : void 0;
  if (p.bar !== void 0) p.bar = Array.isArray(p.bar) ? p.bar.filter((x) => typeof x === "string") : void 0;
  p.guides = Array.isArray(p.guides) ? p.guides.filter((x) => typeof x === "string") : [];
  if (!("apps" in raw) && (Array.isArray(raw.order) || Array.isArray(raw.hidden))) {
    const hidden = new Set(raw.hidden ?? []);
    const order = raw.order ?? [];
    const ids = cards.filter((c) => c.optional).map((c) => c.id);
    const rank = (id) => {
      const i = order.indexOf(id);
      return i < 0 ? order.length + ids.indexOf(id) : i;
    };
    p.apps = ids.filter((id) => !hidden.has(id)).sort((a, b) => rank(a) - rank(b));
  }
  for (const c of cards) for (const w of c.widgets) {
    const [app, id] = (w.was ?? "").split("/");
    if (!id || !p.home.some((x) => x.app === app && x.widget === id)) continue;
    p.home = p.home.map((x) => x.app === app && x.widget === id ? { ...x, app: c.id, widget: w.id } : x);
    if (p.apps.includes(app) && !p.apps.includes(c.id)) p.apps = p.apps.flatMap((x) => x === app ? [x, c.id] : [x]);
  }
  if (!THEMES.includes(p.theme)) p.theme = "auto";
  if (!p.look || typeof p.look !== "object" || Array.isArray(p.look)) p.look = {};
  return p;
}
function remember() {
  try {
    localStorage.setItem(LOCAL, JSON.stringify(prefs));
  } catch {
  }
  document.cookie = `lang=${prefs.lang}; path=/; max-age=31536000; samesite=lax`;
  applyTheme(prefs.theme);
}
let installed = null;
async function stand() {
  const own = installed ??= { cards: frame.cards, pages: frame.pages ?? [], kinds: frame.kinds, parts: frame.parts };
  try {
    const r = await fetch("/apps/site/api/v1/shelf", { credentials: "same-origin", headers: { Accept: "application/json" } });
    if (!r.ok) return;
    const on2 = await r.json();
    const taken = new Set(own.cards.map((c) => c.id));
    Object.assign(frame, {
      cards: [...own.cards, ...on2.cards.filter((c) => !taken.has(c.id))],
      pages: [...own.pages, ...on2.pages.filter((p) => !taken.has(p.app))],
      kinds: { ...on2.kinds, ...own.kinds },
      parts: { ...on2.parts, ...own.parts },
      waits: on2.waits
    });
  } catch {
  }
}
async function load() {
  try {
    const r = await fetch("/auth/api/v1/me", { credentials: "same-origin", headers: { Accept: "application/json" } });
    if (r.ok) Object.assign(frame, await r.json());
  } catch {
  }
  frame.cards = (frame.cards ?? []).map((c) => ({ description: "", about: "", tags: [], code: [], icon: "", href: "", optional: true, default: false, links: [], widgets: [], ...c })).map((c) => typeof c.code === "string" ? { ...c, code: c.code ? [{ label: "", value: c.code }] : [] } : c);
  frame.menu ??= [];
  frame.kinds ??= {};
  frame.parts ??= {};
  frame.open ??= [];
  frame.sizes = Array.isArray(frame.sizes) && frame.sizes.length ? frame.sizes : [{ id: "1x1", cols: 1, rows: 1 }];
  frame.grid = Number(frame.grid) > 0 ? Number(frame.grid) : 1;
  const given = frame.look ?? {};
  frame.look = {
    palette: given.palette ?? [],
    colorset: given.colorset ?? [],
    corner: given.corner ?? [],
    type: given.type ?? [],
    heading: given.heading ?? [],
    mono: given.mono ?? [],
    size: given.size ?? [],
    row: given.row ?? [],
    columns: given.columns ?? [],
    fonts: given.fonts ?? "",
    groups: given.groups ?? {}
  };
  const shelf = frame.uid ? stand() : null;
  DEFAULTS.apps = frame.cards.filter((c) => c.default && c.optional).map((c) => c.id);
  let raw = {};
  try {
    raw = JSON.parse(localStorage.getItem(LOCAL) ?? "{}");
  } catch {
  }
  if (frame.uid) {
    try {
      let known = localStorage.getItem(KNOWN) === "1";
      if (!known) {
        const r = await fetch(STORE.replace(/\/prefs$/, ""), { credentials: "same-origin", headers: { Accept: "application/json" } });
        known = r.ok && (await r.json()).keys.some((k) => k.key === "prefs");
      }
      if (known) {
        const r = await fetch(STORE, { credentials: "same-origin", headers: { Accept: "application/json" } });
        if (r.ok) {
          raw = await r.json();
          localStorage.setItem(KNOWN, "1");
        } else if (r.status === 404) raw = {};
      } else {
        raw = {};
      }
    } catch {
    }
  }
  await shelf;
  Object.assign(prefs, fromStored(raw, frame.cards));
  setLang(prefs.lang);
  await speak();
  remember();
  if (frame.home) void askReader(location.pathname.startsWith("/apps/") && !location.search && window.top === window);
  return frame;
}
const READER = "reader";
async function askReader(app) {
  const ask = async (path) => {
    const r = await fetch(new URL(path, frame.home), { credentials: "include", headers: { Accept: "application/json" } });
    return r.ok ? await r.json() : null;
  };
  try {
    const there = await ask("/auth/api/v1/reader");
    if (!there) return;
    const who = there.uid ? await ask("/blog/api/v1/reader") : null;
    if (there.uid && !who) return;
    if (!who && localStorage.getItem(READER) === null) return;
    if (who) localStorage.setItem(READER, "1");
    else localStorage.removeItem(READER);
    if (who && app) {
      location.replace(new URL(location.pathname + location.hash, frame.home));
      return;
    }
    frame.reader = who ? { uid: who.uid, admin: who.admin, blog: who.blog } : void 0;
    Object.assign(prefs, fromStored({ ...who?.prefs ?? {} }, frame.cards));
    remember();
    document.dispatchEvent(new Event("reader"));
  } catch {
  }
}
let preferenceWrite = Promise.resolve();
function savePrefs(update) {
  const write = preferenceWrite.then(async () => {
    const change = typeof update === "function" ? update() : update;
    const next2 = { ...prefs, ...change };
    if (frame.uid) {
      const r = await fetch(STORE, {
        method: "PUT",
        credentials: "same-origin",
        body: JSON.stringify(next2),
        headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" }
      });
      if (!r.ok) throw new Error(`prefs: ${r.status}`);
      try {
        localStorage.setItem(KNOWN, "1");
      } catch {
      }
    }
    Object.assign(prefs, next2);
    if ("lang" in change) setLang(prefs.lang);
    remember();
  });
  preferenceWrite = write.catch(() => void 0);
  return write;
}
const onApps = () => prefs.apps.map((id) => frame.cards.find((c) => c.id === id && c.optional)).filter((c) => !!c);
function ownCard(base = document.baseURI) {
  const m = /\/apps\/([^/]+)\//.exec(new URL(base).pathname);
  return m ? frame.cards.find((c) => c.id === m[1]) : void 0;
}
const wears = (...sheets2) => sheets2.map((x) => x.href);
const sheets = /* @__PURE__ */ new Map();
const undress = () => {
  for (const [href2, s] of sheets) if (!s.on.size) {
    s.el.remove();
    sheets.delete(href2);
  }
};
let here$1 = {};
function arrive() {
  here$1 = {};
  return here$1;
}
function dress(href2, page = here$1) {
  const had2 = sheets.get(href2);
  if (had2) {
    had2.on.add(page);
    return had2.there;
  }
  const el = document.createElement("link");
  const there = new Promise((done) => {
    el.onload = () => done();
    el.onerror = () => {
      el.remove();
      sheets.delete(href2);
      done();
    };
  });
  el.rel = "stylesheet";
  el.href = href2;
  sheets.set(href2, { el, there, on: /* @__PURE__ */ new Set([page]) });
  document.head.append(el);
  return there;
}
function depart(page, host) {
  for (const s of sheets.values()) s.on.delete(page);
  const next2 = new MutationObserver(() => {
    next2.disconnect();
    undress();
  });
  next2.observe(host, { childList: true });
}
class NotBrought extends Error {
  constructor(module, cause) {
    super(t("이 화면의 파일이 오지 않았습니다. 새로 고침하면 다시 받습니다."));
    this.module = module;
    this.cause = cause;
  }
  module;
  cause;
}
const CAME = /* @__PURE__ */ new Map();
const WAIT = 600;
const file = (address, cache) => fetch(address, { cache, credentials: "same-origin" }).then((r) => r.ok ? r.text() : "", () => "");
function had(address) {
  if (!CAME.has(address)) void file(address, "force-cache").then((x) => {
    if (x) CAME.set(address, x);
  });
}
async function anew(address) {
  const was = CAME.get(address);
  if (was === void 0) return false;
  const now = await Promise.race([file(address, "no-cache"), new Promise((r) => {
    window.setTimeout(r, WAIT, "");
  })]);
  return !!now && now !== was;
}
async function bring(module) {
  let mod;
  try {
    mod = await import(
      /* @vite-ignore */
      module
    );
  } catch (e) {
    throw new NotBrought(module, e);
  }
  await Promise.all([speak(), ...(mod.styles ?? []).map((x) => dress(x))]);
  return mod;
}
async function late(load2) {
  const mod = await load2();
  await speak();
  return mod;
}
const BOX = "input:is([type=checkbox], [type=radio]):not(:disabled)";
const OWN$1 = "a, button, input, select, textarea, label, summary, video, audio, iframe, canvas, [contenteditable], [role=button], [role=checkbox], [role=menuitem], [role=option]";
function within(x, y, at = document.elementFromPoint(x, y)) {
  if (!at || at.closest(OWN$1)) return null;
  const far = matchMedia("(pointer: coarse)").matches ? 21 : 15;
  let best = null, least = far;
  for (let el = at, k = 0; el && el !== document.body && k < 3 && !best; el = el.parentElement, k++) {
    const boxes = el.querySelectorAll(BOX);
    if (boxes.length > 200) break;
    for (const b of boxes) {
      const r = b.getBoundingClientRect(), off = r.width ? Math.max(Math.abs(x - (r.left + r.right) / 2), Math.abs(y - (r.top + r.bottom) / 2)) : Infinity;
      if (off <= least) {
        best = b;
        least = off;
      }
    }
  }
  return best;
}
let on = false;
function reach() {
  if (on) return;
  on = true;
  document.addEventListener("click", (ev) => {
    if (!ev.isTrusted || ev.button || ev.defaultPrevented) return;
    const box = within(ev.clientX, ev.clientY, ev.target);
    if (!box) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    box.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1, shiftKey: ev.shiftKey, ctrlKey: ev.ctrlKey, metaKey: ev.metaKey }));
    if (ev.detail) box.focus({ preventScroll: true });
  }, true);
}
const KEY = "site.stood", PAGE = "page", STEPS = 50, HOLD = 4e3;
let steps = /* @__PURE__ */ new Map(), last = {}, here = 0;
try {
  const d = JSON.parse(sessionStorage.getItem(KEY) ?? "{}");
  steps = new Map(d.steps ?? []);
  last = d.last ?? {};
} catch {
}
const asked$1 = /* @__PURE__ */ new Map();
let letGo = () => void 0, stands = false;
function keeps(name, now) {
  asked$1.set(name, now);
}
const stood = (name) => steps.get(here)?.[name] ?? null;
const lately = (name) => last[name] ?? null;
function goesItself() {
  letGo();
  const was = steps.get(here);
  if (was) delete was[PAGE];
}
function note() {
  if (!stands) return;
  const said2 = {};
  for (const [k, now] of asked$1) {
    const x = now();
    if (x !== null) said2[k] = x;
  }
  last = { ...last, ...said2 };
  steps.delete(here);
  steps.set(here, { ...said2, [PAGE]: Math.round(window.scrollY) });
  for (const k of steps.keys()) {
    if (steps.size <= STEPS) break;
    steps.delete(k);
  }
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ steps: [...steps], last }));
  } catch {
  }
}
const next = () => Math.max(Date.now(), here + 1);
function step(to) {
  note();
  if (new URL(to, location.href).href === location.href) {
    steps.delete(here);
    return;
  }
  history.replaceState({ ...history.state, step: here }, "");
  here = next();
  history.pushState({ step: here }, "", to);
}
function landed(back = false) {
  if (back) note();
  here = history.state?.step ?? next();
  if (history.state?.step !== here) history.replaceState({ ...history.state, step: here }, "");
}
function stays(at) {
  here = next();
  history.pushState({ step: here }, "", at);
}
function leaves() {
  letGo();
  asked$1.clear();
  stands = false;
}
function returned() {
  letGo();
  stands = true;
  const y = stood(PAGE);
  if (typeof y !== "number") return false;
  const over = new AbortController(), put = () => {
    if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y);
  }, size2 = new ResizeObserver(put), end = window.setTimeout(() => letGo(), HOLD);
  letGo = () => {
    over.abort();
    size2.disconnect();
    window.clearTimeout(end);
    letGo = () => void 0;
  };
  size2.observe(document.body);
  for (const what of ["wheel", "touchstart", "pointerdown", "keydown"]) window.addEventListener(what, () => letGo(), { signal: over.signal, passive: true, capture: true });
  put();
  return true;
}
window.addEventListener("pagehide", () => note());
const grip = (name) => h("button", { type: "button", class: "grip", title: t("끌어서 옮기기 (키보드는 ↑ ↓)"), "aria-label": t("{name} 옮기기", { name }), "aria-keyshortcuts": "ArrowUp ArrowDown Home End" });
const OWN = "a, button, input, select, textarea, label, summary, [contenteditable]";
const SLIDE$1 = { duration: 160, easing: "cubic-bezier(.3, .7, .3, 1)" };
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
function scroller(el) {
  for (let x = el.parentElement; x; x = x.parentElement) {
    if (x.scrollHeight > x.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(x).overflowY)) return x;
    if (x.tagName === "DIALOG") return null;
  }
  return document.scrollingElement;
}
function sortable(list, moved) {
  const rows = () => [...list.children].filter((x) => x instanceof HTMLElement && !!x.querySelector(".grip"));
  const grips = () => rows().map((r) => r.querySelector(".grip"));
  let carrying = false;
  function put(from, to, held) {
    const all = rows(), was = all.map((r) => r.getBoundingClientRect().top);
    for (const r of all) r.style.transform = "";
    if (from !== to) {
      const view = scroller(list), at = view?.scrollTop ?? 0;
      list.insertBefore(all[from], to > from ? all[to].nextSibling : all[to]);
      if (view) view.scrollTop = at;
      const order = all.map((_, i) => i);
      order.splice(to, 0, ...order.splice(from, 1));
      was.splice(0, was.length, ...order.map((i) => was[i]));
      moved(from, to);
    }
    const now = rows();
    if (!still() && now.length === was.length) now.forEach((r, i) => {
      const by = was[i] - r.getBoundingClientRect().top;
      if (Math.abs(by) >= 1) r.animate([{ transform: `translateY(${by}px)` }, { transform: "none" }], SLIDE$1);
    });
    if (!held) return;
    const g = grips()[to];
    if (!g) return;
    g.setAttribute("aria-label", `${g.dataset.name ??= g.getAttribute("aria-label") ?? ""} · ${t("{all}개 가운데 {n}번째", { all: now.length, n: to + 1 })}`);
    g.focus({ preventScroll: true });
    now[to]?.scrollIntoView({ block: "nearest" });
  }
  function carry(row, ev, y) {
    const all = rows(), from = all.indexOf(row), n = all.length;
    if (from < 0 || n < 2) return;
    for (const r of all) for (const a of r.getAnimations()) a.cancel();
    const top = () => list.getBoundingClientRect().top, t0 = top();
    const at = all.map((r) => {
      const b = r.getBoundingClientRect();
      return { y: b.top - t0, h: b.height };
    });
    const me = at[from], last2 = at[n - 1], taken = ev.clientY - t0 - me.y;
    const step2 = from + 1 < n ? at[from + 1].y - me.y : me.y + me.h - at[from - 1].y - at[from - 1].h;
    const view = scroller(list);
    let to = from, id = 0;
    carrying = true;
    getSelection()?.removeAllRanges();
    document.body.classList.add("carrying");
    list.classList.add("sorting");
    row.classList.add("carried");
    const draw = () => {
      const now = Math.max(at[0].y, Math.min(y - top() - taken, last2.y + last2.h - me.h));
      row.style.transform = `translateY(${now - me.y}px)`;
      let turn = from;
      while (turn + 1 < n && now + me.h > at[turn + 1].y + at[turn + 1].h / 2) turn++;
      while (turn > 0 && turn <= from && now < at[turn - 1].y + at[turn - 1].h / 2) turn--;
      if (turn === to) return;
      to = turn;
      all.forEach((r, i) => {
        if (r !== row) r.style.transform = i > from && i <= to ? `translateY(${-step2}px)` : i < from && i >= to ? `translateY(${step2}px)` : "";
      });
    };
    const edge = () => {
      const b = view === document.scrollingElement ? { top: 0, bottom: innerHeight } : view.getBoundingClientRect();
      const by = y < b.top + 48 ? y - b.top - 48 : y > b.bottom - 48 ? y - b.bottom + 48 : 0;
      if (by) {
        view.scrollTop += Math.max(-14, Math.min(by / 4, 14));
        draw();
      }
      id = requestAnimationFrame(edge);
    };
    const end = (keep) => {
      cancelAnimationFrame(id);
      for (const [k, f, c] of on2) removeEventListener(k, f, c);
      carrying = false;
      document.body.classList.remove("carrying");
      const seen = all.map((r) => r.getBoundingClientRect().top);
      list.classList.remove("sorting");
      row.classList.remove("carried");
      if (all.some((r) => r.parentElement !== list)) return;
      all.forEach((r, i) => {
        r.style.transform = "";
        const by = seen[i] - r.getBoundingClientRect().top;
        r.style.transform = by ? `translateY(${by}px)` : "";
      });
      put(from, keep ? to : from, false);
      if (ev.target instanceof Element && ev.target.closest(".grip")) grips()[keep ? to : from]?.focus({ preventScroll: true });
    };
    const move = (e) => {
      if (e.pointerId === ev.pointerId) {
        y = e.clientY;
        draw();
      }
    };
    const up = (e) => {
      if (e.pointerId === ev.pointerId) end(e.type === "pointerup");
    };
    const key = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        end(false);
      }
    };
    const hold = (e) => e.preventDefault();
    const on2 = [["pointermove", move, false], ["pointerup", up, false], ["pointercancel", up, false], ["keydown", key, true], ["contextmenu", hold, true]];
    for (const [k, f, c] of on2) addEventListener(k, f, c);
    if (view) id = requestAnimationFrame(edge);
    draw();
  }
  list.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0 || !ev.isPrimary || carrying) return;
    const on2 = ev.target, row = rows().find((r) => r.contains(on2)), by = on2.closest(".grip"), own = on2.closest(OWN);
    if (!row || !by && own && row.contains(own)) return;
    const finger = ev.pointerType !== "mouse", far = by ? 3 : finger ? 10 : 5;
    const begin = (y) => {
      off();
      if (finger) navigator.vibrate?.(15);
      carry(row, ev, y);
    };
    const go2 = (e) => {
      if (e.pointerId !== ev.pointerId || Math.hypot(e.clientX - ev.clientX, e.clientY - ev.clientY) < far) return;
      if (by || !finger) begin(e.clientY);
      else off();
    };
    const timer = finger && !by ? window.setTimeout(() => begin(ev.clientY), 320) : 0;
    const off = () => {
      clearTimeout(timer);
      for (const k of ["pointerup", "pointercancel"]) removeEventListener(k, off);
      removeEventListener("pointermove", go2);
    };
    addEventListener("pointermove", go2);
    for (const k of ["pointerup", "pointercancel"]) addEventListener(k, off);
  });
  list.addEventListener("touchmove", (ev) => {
    if (carrying) ev.preventDefault();
  }, { passive: false });
  list.addEventListener("keydown", (ev) => {
    const from = grips().indexOf(ev.target), end = grips().length - 1;
    const to = { ArrowUp: from - 1, ArrowDown: from + 1, Home: 0, End: end }[ev.key];
    if (from < 0 || to === void 0 || carrying || ev.ctrlKey || ev.metaKey) return;
    ev.preventDefault();
    ev.stopPropagation();
    if (to >= 0 && to <= end && to !== from) put(from, to, true);
  });
  return list;
}
const main = () => document.getElementById("main");
class ApiError extends Error {
  constructor(status, code, message2) {
    super(message2);
    this.status = status;
    this.code = code;
  }
  status;
  code;
}
async function call(method, url, body) {
  const headers = { Accept: "application/json" };
  if (method !== "GET") headers["X-Requested-With"] = "fetch";
  if (body !== void 0) headers["Content-Type"] = "application/json";
  let r;
  for (let again = 0; ; again++) {
    try {
      r = await fetch(url, {
        method,
        headers,
        body: body === void 0 ? void 0 : JSON.stringify(body),
        credentials: "same-origin"
      });
      break;
    } catch {
      if (method !== "GET" || again === 2) throw new ApiError(0, "network", t("서버에 닿지 않습니다. 잠시 뒤 다시 시도하세요."));
      await new Promise((go2) => setTimeout(go2, 400 * 4 ** again));
    }
  }
  const text = await r.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
  }
  if (r.ok) return data;
  if (r.status === 401) {
    location.assign(`${frame.signin}/login?next=${encodeURIComponent(location.pathname + location.search)}`);
  }
  const e = data?.error;
  const why = typeof e === "string" ? e : e?.message;
  throw new ApiError(r.status, e?.code ?? "http", why || t("요청이 실패했습니다 ({status})", { status: r.status }));
}
function api(prefix) {
  return {
    get: (path) => call("GET", prefix + path),
    post: (path, body = {}) => call("POST", prefix + path, body),
    put: (path, body) => call("PUT", prefix + path, body),
    patch: (path, body) => call("PATCH", prefix + path, body),
    del: (path) => call("DELETE", prefix + path),
    options: (path = "") => call("OPTIONS", prefix + path)
    // what is answered there: a kind of things says itself so (portal/things.py)
  };
}
const site = api("/auth/api/v1");
const agents = api("/agents/api/v1");
const account = () => api(`${frame.portal}/api/v1`);
function message(e) {
  return e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
}
function current(href2) {
  const path = location.pathname.replace(/\/$/, "") || "/";
  const h2 = href2.replace(/\/$/, "") || "/";
  return h2 === "/" ? path === "/" : path === h2 || path.startsWith(h2 + "/");
}
function hoverMenu(d) {
  let timer = 0;
  const close = () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => {
      d.open = false;
    }, 120);
  };
  const open = () => {
    window.clearTimeout(timer);
    for (const o of document.querySelectorAll("header nav details[open]")) if (o !== d) o.open = false;
    d.open = true;
  };
  d.addEventListener("pointerenter", (ev) => {
    if (ev.pointerType === "mouse") open();
  });
  d.addEventListener("pointerleave", (ev) => {
    if (ev.pointerType === "mouse") close();
  });
  d.addEventListener("focusin", (ev) => {
    if (ev.target.matches(":focus-visible")) open();
  });
  d.addEventListener("focusout", (ev) => {
    if (!d.contains(ev.relatedTarget)) close();
  });
  d.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && d.open) {
      d.open = false;
      d.querySelector("summary a, summary")?.focus();
    }
  });
  return d;
}
let pageHelp = null;
function setHelp(open) {
  pageHelp = open;
  header();
}
function chrome() {
  let top = document.getElementById("nav")?.closest("header");
  if (!top) {
    top = h("header", null, h("a", { class: "brand", href: "/", id: "brand" }), h("nav", { id: "nav" }));
    document.body.prepend(top);
  }
  header();
  reach();
  if (frame.home) document.addEventListener("reader", header);
  return top;
}
let refit = () => void 0;
let barWidth = -1;
let barWatch = null;
function appLink(c) {
  return h(
    "a",
    { href: c.href, "aria-current": current(c.href) ? "page" : null },
    c.icon && h("span", { class: "app-icon", "aria-hidden": "true" }, c.icon),
    c.title
  );
}
const pagesOf = (c) => c.links.filter((l, i, all) => l.href && all.findIndex((x) => x.href === l.href) === i);
const several = (c) => {
  const p = pagesOf(c);
  return p.length > 1 && p.some((l) => l.href !== c.href);
};
const pageLink = (l, cls) => h("a", { href: l.href, class: cls ?? null, "aria-current": current(l.href) && location.pathname.replace(/\/$/, "") === l.href.replace(/\/$/, "") ? "page" : null }, l.label);
function appPages(path = location.pathname) {
  const norm2 = (x) => x.replace(/\/$/, "") || "/";
  const at = norm2(path);
  let best = null, len = -1;
  for (const c of frame.cards) for (const l of pagesOf(c)) {
    const n = norm2(l.href);
    if (n !== "/" && (at === n || at.startsWith(n + "/")) && n.length > len) {
      best = c;
      len = n.length;
    }
  }
  return best && several(best) ? pagesOf(best).map((l) => ({ href: l.href, label: l.label })) : [];
}
function appBar() {
  const apps = onApps();
  const pinned = prefs.bar ? apps.filter((c) => prefs.bar.includes(c.id)) : apps;
  const items2 = pinned.map((c) => {
    const top = appLink(c);
    const el = several(c) ? hoverMenu(h("details", { class: "nav-menu" }, h("summary", null, top), h("div", null, pagesOf(c).map((l) => pageLink(l))))) : top;
    return { card: c, el };
  });
  const rest = h("div", null);
  const more = hoverMenu(h("details", { class: "nav-more" }, h("summary", { title: t("더 보기"), "aria-label": t("더 보기") }, "⋯"), rest));
  const bar = h("div", { class: "app-bar" }, items2.map((x) => x.el), more);
  const fill = () => {
    const shown = new Set(items2.filter((x) => !x.el.hidden).map((x) => x.card.id));
    const off = apps.filter((c) => !shown.has(c.id));
    replace(
      rest,
      off.map((c) => several(c) ? [appLink(c), pagesOf(c).filter((l) => l.href !== c.href).map((l) => pageLink(l, "sub"))] : appLink(c)),
      off.length > 0 && h("hr"),
      h("button", { type: "button", onclick: () => void editBar() }, t("앱 바 편집…")),
      h("a", { href: "/apps" }, t("앱 가게"))
    );
  };
  refit = fits(bar, items2.map((x) => x.el), fill);
  fill();
  return bar;
}
const fits = (bar, all, fill) => () => {
  for (const x of all) x.hidden = false;
  for (let i = all.length - 1; i >= 0 && bar.scrollWidth > bar.clientWidth + 1; i--) all[i].hidden = true;
  fill();
};
async function editBar() {
  const row = (c) => h(
    "li",
    { "data-app": c.id },
    grip(c.title),
    h("span", { class: "app-icon", "aria-hidden": "true" }, c.icon),
    h("span", { class: "bar-edit-name" }, c.title)
  );
  const line = h("li", { class: "bar-edit-line" }, grip(t("⋯ 안에 둘 앱")), h("strong", null, t("⋯ 안에 둘 앱")), h("span", { class: "bar-edit-hint" }, t("여기 아래로 끌어 내리세요")));
  const draw = () => {
    const apps = onApps(), on2 = (c) => !prefs.bar || prefs.bar.includes(c.id);
    replace(list, apps.filter(on2).map(row), line, apps.filter((c) => !on2(c)).map(row));
  };
  const keep = async () => {
    const shown = onApps().map((c) => c.id), all = [...list.children], at = all.indexOf(line);
    const ids = (some) => some.map((x) => x.dataset.app);
    const bar = at < all.length - 1 ? ids(all.slice(0, at)) : void 0;
    await savePrefs(() => ({ apps: [...ids(all.filter((x) => x !== line)), ...prefs.apps.filter((id) => !shown.includes(id))], bar }));
    header();
  };
  let wait = 0;
  const now = async () => {
    clearTimeout(wait);
    wait = 0;
    if (await act(null, async () => {
      await keep();
      return true;
    }) === void 0) draw();
  };
  const list = sortable(h("ul", { class: "bar-edit" }), () => {
    clearTimeout(wait);
    wait = window.setTimeout(() => void now(), 150);
  });
  draw();
  await dialog(t("앱 바 편집"), list, { justClose: true });
  if (wait) await now();
}
function header() {
  const brand = document.getElementById("brand");
  if (brand) {
    brand.textContent = frame.title;
    if (frame.home && brand instanceof HTMLAnchorElement) brand.href = frame.reader ? frame.home : "/";
  }
  const nav = document.getElementById("nav");
  if (!nav) return;
  const own = frame.cards.filter((c) => !c.optional);
  refit = () => void 0;
  replace(
    nav,
    frame.uid && [
      appBar(),
      hoverMenu(h(
        "details",
        { class: "me" },
        h("summary", { title: t("내 메뉴") }, h("code", null, frame.uid)),
        h(
          "div",
          null,
          own.flatMap((c) => [h("a", { href: c.href }, c.title), ...c.links.filter((l) => l.href !== c.href).map((l) => h("a", { href: l.href }, l.label))]),
          h("a", { href: "/apps" }, t("앱")),
          h("a", { href: "/settings" }, t("설정")),
          heard() && h("button", { type: "button", onclick: () => void report() }, t("불편 알리기…")),
          pageHelp && h("button", { type: "button", onclick: () => pageHelp?.() }, t("사용 안내")),
          h("hr"),
          h("a", { href: `${frame.signin}/logout` }, t("로그아웃"))
        )
      ))
    ],
    !frame.uid && frame.reader && [h("a", { href: frame.home, class: "back-home" }, h("span", { "aria-hidden": "true" }, "← "), t("사이트로")), openBar(), readerMenu(frame.reader)],
    !frame.uid && !frame.reader && [
      openBar(),
      frame.home && schemeButton(),
      // from the public host the sign-in is another host's, and no address here is one it could lead back to
      h("a", { href: frame.home ? `${frame.signin}/login` : `${frame.signin}/login?next=${encodeURIComponent(location.pathname)}` }, t("로그인"))
    ]
  );
  barWidth = -1;
  refit();
  const top = nav.closest("header");
  if (top && typeof ResizeObserver !== "undefined") {
    barWatch?.disconnect();
    barWatch = new ResizeObserver(() => {
      document.documentElement.style.setProperty("--head-h", `${getComputedStyle(top).position === "sticky" ? Math.round(top.getBoundingClientRect().height) : 0}px`);
      const w = Math.round(top.getBoundingClientRect().width);
      if (w !== barWidth) {
        barWidth = w;
        requestAnimationFrame(() => refit());
      }
    });
    barWatch.observe(top);
  }
  if (!closing$1) {
    closing$1 = true;
    document.addEventListener("click", (ev) => {
      for (const d of nav.querySelectorAll("details[open]")) if (!d.contains(ev.target)) d.removeAttribute("open");
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") for (const d of nav.querySelectorAll("details[open]")) d.removeAttribute("open");
    });
  }
}
let closing$1 = false;
function readerMenu(r) {
  const on2 = (path) => new URL(path, frame.home).href;
  return hoverMenu(h(
    "details",
    { class: "me" },
    h("summary", { title: t("내 메뉴") }, h("code", null, r.uid)),
    h(
      "div",
      null,
      r.blog && h("a", { href: `/@${encodeURIComponent(r.blog)}` }, t("내 블로그")),
      h("a", { href: on2("/blog") }, r.blog ? t("글 쓰기와 편집") : t("내 블로그 만들기")),
      h("hr"),
      h("a", { href: on2("/") }, t("사이트로")),
      h("a", { href: on2("/settings") }, t("설정")),
      h("hr"),
      h("a", { href: `${frame.signin}/logout` }, t("로그아웃"))
    )
  ));
}
function openBar() {
  if (!frame.open.length) return null;
  const open = frame.open.map((o) => frame.reader && o.href.startsWith("/apps/") ? { ...o, href: new URL(o.href, frame.home).href } : o);
  const all = open.map(openLink), rest = h("div", null);
  const more = hoverMenu(h("details", { class: "nav-more" }, h("summary", { title: t("더 보기"), "aria-label": t("더 보기") }, "⋯"), rest));
  const bar = h("div", { class: "app-bar" }, all, more);
  const fill = () => {
    const off = open.filter((_, i) => all[i].hidden);
    more.hidden = !off.length;
    replace(rest, off.map(openLink));
  };
  const lay2 = fits(bar, all, fill);
  refit = () => {
    more.hidden = true;
    lay2();
    if (!more.hidden) {
      lay2();
    }
  };
  fill();
  return bar;
}
const openLink = (o) => h(
  "a",
  { href: o.href, "aria-current": new URL(o.href, location.href).origin === location.origin && onIt(o.href) ? "page" : null },
  o.icon && h("span", { class: "app-icon", "aria-hidden": "true" }, o.icon),
  o.title
);
const onIt = (href2) => href2 === "/" ? !location.pathname.startsWith("/apps/") : current(href2);
function schemeButton() {
  const dark = () => (document.documentElement.dataset.theme ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
  const el = h("button", { type: "button", class: "link scheme", onclick: () => void savePrefs({ theme: dark() ? "light" : "dark" }).then(say) });
  const say = () => {
    el.textContent = dark() ? "☀" : "☾";
    el.title = dark() ? t("밝게 보기") : t("어둡게 보기");
    el.setAttribute("aria-label", el.title);
  };
  say();
  return el;
}
function title(text) {
  document.title = text ? `${text} · ${frame.title}` : frame.title;
}
function pageHead(heading, tabs, views, more = {}) {
  if (typeof heading === "string") title(heading);
  const at = more.up?.href;
  return h(
    "div",
    { class: "page-head", "data-own": more.own ? "" : null },
    h(
      "div",
      { class: "head-line" },
      h("h1", null, heading, more.about && [" ", help(more.about)]),
      more.steps && h("div", { class: "head-steps" }, more.steps),
      more.tools && h("div", { class: "head-tools" }, more.tools)
    ),
    pagesRow("tabs", tabs ?? appPages(), at),
    views && pagesRow("segs", views, at),
    (more.up || more.says) && meta(more.up && h("a", { class: "back-to", href: more.up.href }, more.up.label), more.up && more.says && " · ", more.says)
  );
}
function pagesRow(kind, pages, at) {
  if (pages.length < 2) return null;
  const all = pages.map((x) => x.href);
  return settle(h("nav", { class: kind }, pages.map((p) => h("a", { href: p.href, class: p.off ? "off" : null, "aria-current": tabCurrent(p.href, all, at) ? "page" : null }, p.sign, p.label, p.n !== void 0 && count(p.n)))), all.join(" "));
}
function cut(row) {
  const left = row.scrollLeft > 1, right = row.scrollLeft + row.clientWidth < row.scrollWidth - 1;
  if (left || right) row.dataset.cut = left && right ? "both" : left ? "start" : "end";
  else delete row.dataset.cut;
}
const WIDTHS = typeof ResizeObserver === "undefined" ? null : new ResizeObserver((all) => {
  for (const e of all) cut(e.target);
});
const MARKED = /* @__PURE__ */ new WeakMap(), LEFT = /* @__PURE__ */ new Map();
const SLIDE = 180;
function settle(row, name = "") {
  const on2 = row.querySelector(':scope > [aria-current], :scope > [aria-pressed="true"]');
  const mark2 = row.querySelector(":scope > * > .mark") ?? h("span", { class: "mark", "aria-hidden": "true" });
  if (!on2) {
    mark2.remove();
    return row;
  }
  on2.append(mark2);
  const place = () => {
    if (!row.isConnected || !mark2.isConnected) return;
    for (const a of mark2.getAnimations()) a.cancel();
    const at = row.getBoundingClientRect(), to = mark2.getBoundingClientRect();
    if (!MARKED.has(row)) {
      row.addEventListener("scroll", () => cut(row), { passive: true });
      WIDTHS?.observe(row);
    }
    const now = new DOMRect(to.x - at.x + row.scrollLeft, to.y - at.y, to.width, to.height);
    const left = name ? LEFT.get(name) : void 0, there = !!left && left.at.x === now.x && left.at.y === now.y;
    const late2 = left && there ? performance.now() - left.since : 0;
    const from = MARKED.get(row) ?? (left && there ? late2 < SLIDE ? left.from : void 0 : left?.at);
    const moves = !!from && to.width > 0 && from.width > 0 && (from.x !== now.x || from.y !== now.y);
    MARKED.set(row, now);
    if (name) LEFT.set(name, { at: now, from: moves ? from : void 0, since: performance.now() - late2 });
    if (moves && from && !matchMedia("(prefers-reduced-motion: reduce)").matches)
      mark2.animate([
        { transformOrigin: "0 0", transform: `translate(${from.x - now.x}px, ${from.y - now.y}px) scale(${from.width / now.width}, ${from.height / now.height})` },
        { transformOrigin: "0 0", transform: "none" }
      ], { duration: SLIDE, easing: "cubic-bezier(.3, .7, .3, 1)" }).currentTime = late2;
    if (row.scrollWidth > row.clientWidth) row.scrollLeft = Math.max(0, now.x - (row.clientWidth - now.width) / 2);
    cut(row);
  };
  if (row.isConnected) place();
  else requestAnimationFrame(place);
  return row;
}
function tabCurrent(href2, all, at) {
  const norm2 = (x) => x.replace(/[?#].*$/, "").replace(/\/$/, "");
  const over = (path) => all.filter((x) => path === norm2(x) || path.startsWith(norm2(x) + "/")).sort((a, b) => norm2(b).length - norm2(a).length)[0];
  const here2 = norm2(location.pathname), best = all.find((x) => norm2(x) === here2) ?? (at && over(norm2(at))) ?? over(here2);
  return best !== void 0 && norm2(best) === norm2(href2);
}
const isHeading = (x) => !!x && typeof x === "object" && !Array.isArray(x) && !(x instanceof Node) && "name" in x;
function sectionHead(x) {
  const name = h("h2", null, x.name, x.n !== void 0 && count(x.n), x.about && [" ", help(x.about)]);
  return x.tools || x.says ? h("div", { class: "section-head" }, name, x.says && h("span", { class: "small muted" }, x.says), x.tools && h("div", { class: "head-tools" }, x.tools)) : name;
}
const count = (n) => h("span", { class: "badge" }, n.toLocaleString(locale()));
function section(heading, ...body) {
  return h("section", { class: "card section" }, isHeading(heading) ? sectionHead(heading) : heading && h("h2", null, heading), ...body);
}
function empty(text) {
  return h("p", { class: "empty muted" }, text);
}
function help(text) {
  const words2 = h("p", null, text);
  const d = h("details", { class: "help" }, h("summary", { title: t("도움말") }, "i"), words2);
  const away = (ev) => {
    if (!(ev.target instanceof Node && d.contains(ev.target))) d.open = false;
  };
  const esc = (ev) => {
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopPropagation();
      d.open = false;
      d.querySelector("summary")?.focus();
    }
  };
  d.addEventListener("toggle", () => {
    for (const [f, fn] of [["pointerdown", away], ["focusin", away], ["keydown", esc]]) d.open ? document.addEventListener(f, fn, true) : document.removeEventListener(f, fn, true);
    if (!d.open) return;
    words2.style.setProperty("--shift", "0px");
    const r = words2.getBoundingClientRect(), edge = document.documentElement.clientWidth - 12;
    if (r.right > edge) words2.style.setProperty("--shift", `${Math.max(12 - r.left, edge - r.right)}px`);
    if (r.bottom > innerHeight) words2.scrollIntoView({ block: "nearest" });
  });
  words2.addEventListener("click", (ev) => ev.preventDefault());
  return d;
}
function meta(...children) {
  return h("p", { class: "meta" }, ...children);
}
function tag(text, kind = "") {
  return h("span", { class: `tag ${kind}`.trim() }, text);
}
let toastTimer;
function flash(kind, text, action) {
  document.querySelector(".toast")?.remove();
  window.clearTimeout(toastTimer);
  const el = h(
    "p",
    { class: `flash toast ${kind}`, role: kind === "error" ? "alert" : "status" },
    text,
    action && h("button", { type: "button", class: "link", onclick: () => {
      action.run();
      el.remove();
    } }, action.label)
  );
  el.addEventListener("click", (ev) => {
    if (ev.target.tagName !== "BUTTON") el.remove();
  });
  document.body.appendChild(el);
  toastTimer = window.setTimeout(() => el.remove(), kind === "error" || action ? 12e3 : 4e3);
}
let pending = null;
function flashNext(kind, text) {
  pending = [kind, text];
}
function showPending() {
  if (pending) flash(...pending);
  pending = null;
}
const heard = () => frame.uid ? frame.cards.find((c) => c.reports)?.reports : void 0;
async function report(what = "") {
  const to = heard();
  if (!to) return;
  const names = location.pathname.split("/").slice(1), own = names.findIndex((s) => !/^[a-z-]+$/.test(s));
  const at = `/${(own < 0 ? names : names.slice(0, own)).join("/")}`;
  const text = h("textarea", { name: "report", class: "long", required: true, maxlength: 2e3, placeholder: t("무엇을 하려다 어디서 막혔나요?") }, what && `${what}
`);
  if (!await dialog(t("불편 알리기"), h(
    "div",
    null,
    h("label", null, t("내용"), text),
    h("p", { class: "muted small" }, t("화면의 주소 {at} 이 함께 가고, 나와 관리자만 봅니다.", { at }))
  ), { ok: t("보내기") })) return;
  if (await act(null, () => api(to.post).post("", { text: text.value, at }))) {
    flash("ok", t("알렸습니다. 답은 보드의 제보에 남습니다."), { label: t("보기"), run: () => go(to.page) });
  }
}
async function act(button2, fn) {
  if (button2) button2.disabled = true;
  try {
    return await fn();
  } catch (e) {
    flash("error", message(e), e instanceof ApiError && e.status >= 500 && heard() ? { label: t("알리기"), run: () => void report(message(e)) } : void 0);
    return void 0;
  } finally {
    if (button2) button2.disabled = false;
  }
}
function button(text, fn, kind = "") {
  const b = h("button", { type: "button", class: kind || null }, text);
  b.addEventListener("click", () => void act(b, async () => fn(b)));
  return b;
}
document.addEventListener("keydown", (ev) => {
  const el = ev.target;
  if (ev.key !== "Enter" || ev.isComposing || ev.repeat || !(el instanceof HTMLInputElement) || el.type !== "checkbox" || !el.closest("label.switch") || el.disabled) return;
  ev.preventDefault();
  el.click();
});
function labelCells() {
  for (const table of document.querySelectorAll(".table-wrap > table:not(.files)")) {
    const names = [...table.querySelectorAll("thead th")].map((th) => th.dataset.name ?? th.textContent?.trim() ?? "");
    for (const tr of table.querySelectorAll("tbody tr"))
      [...tr.children].forEach((td, i) => {
        const n = td.colSpan > 1 ? "" : names[i] ?? "";
        if (td.getAttribute("data-label") !== n) td.setAttribute("data-label", n);
      });
  }
}
let labelling = 0;
new MutationObserver(() => {
  labelling ||= requestAnimationFrame(() => {
    labelling = 0;
    labelCells();
  });
}).observe(document.documentElement, { childList: true, subtree: true });
labelCells();
function toggle(label, on2, fn, attrs = {}) {
  const input = h("input", { type: "checkbox", checked: on2, ...attrs });
  input.addEventListener("change", () => {
    const want = input.checked;
    input.disabled = true;
    fn(want).catch((e) => {
      input.checked = !want;
      flash("error", message(e));
    }).finally(() => {
      input.disabled = false;
    });
  });
  return h("label", { class: "switch" }, input, label);
}
function select(name, choices, value, fn) {
  const el = h("select", { name }, choices.map(([v, label]) => h("option", { value: v, selected: v === value }, label)));
  el.addEventListener("change", () => {
    const was = value;
    value = el.value;
    el.disabled = true;
    fn(el.value).catch((e) => {
      el.value = was;
      value = was;
      flash("error", message(e));
    }).finally(() => {
      el.disabled = false;
    });
  });
  return el;
}
function choice(choices, value, fn, attrs = {}) {
  const name = String(attrs["data-row"] ?? attrs["data-look"] ?? "");
  const row = h("div", { class: "segs", role: "group", ...attrs }, choices.map(([v, label]) => h("button", { type: "button", "aria-pressed": String(v === value), onclick: (ev) => {
    if (v === value) return;
    value = v;
    for (const b of row.children) b.setAttribute("aria-pressed", String(b === ev.currentTarget));
    settle(row, name);
    fn(v);
  } }, label)));
  return settle(row, name);
}
function form(attrs, fn, ...children) {
  const f = h("form", { ...attrs }, ...children);
  f.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const b = ev.submitter;
    void fn(f, b);
  });
  return f;
}
function dialog(heading, body, opts = {}) {
  return new Promise((resolve) => {
    const okBtn = h(
      "button",
      { type: "submit", class: opts.danger ? "danger" : opts.justClose ? "secondary" : null, disabled: !!opts.confirmWith },
      opts.ok ?? (opts.justClose ? t("닫기") : t("확인"))
    );
    const typed = opts.confirmWith && h("input", {
      type: "text",
      autocomplete: "off",
      "aria-label": opts.confirmWith,
      oninput: (ev) => {
        okBtn.disabled = ev.target.value.trim() !== opts.confirmWith;
      }
    });
    const d = h(
      "dialog",
      null,
      form(
        { method: "dialog" },
        async () => {
          d.close("ok");
        },
        h("h2", null, heading),
        body,
        typed && h("label", null, typed),
        h(
          "div",
          { class: "actions" },
          !opts.justClose && h("button", { type: "button", class: "secondary", onclick: () => d.close("") }, opts.cancel ?? t("취소")),
          okBtn
        )
      )
    );
    d.addEventListener("close", () => {
      resolve(d.returnValue === "ok");
      d.remove();
    });
    d.addEventListener("cancel", (ev) => {
      const said2 = d.querySelector("details.help[open]");
      if (said2) {
        said2.open = false;
        ev.preventDefault();
        return;
      }
      if ([...d.querySelectorAll("textarea")].some((x) => x.value.trim() && x.value !== x.defaultValue) && !confirm(t("쓰던 글을 버릴까요?"))) ev.preventDefault();
    });
    d.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" || ev.isComposing) return;
      const el = ev.target;
      if (el.tagName === "TEXTAREA" || el.tagName === "BUTTON" || el.tagName === "A" || el.closest(".menu")) return;
      if (el.closest("form") !== d.firstElementChild) return;
      ev.preventDefault();
      if (!okBtn.disabled) okBtn.click();
    });
    document.body.appendChild(d);
    d.showModal();
    if (!d.querySelector("input, select, textarea") && !okBtn.disabled) okBtn.focus();
  });
}
let pageKeys = [];
let keysInstalled = false;
function typing(el) {
  const e = el;
  if (e instanceof HTMLInputElement) return !["checkbox", "radio", "button", "submit", "reset"].includes(e.type);
  return !!e && (["TEXTAREA", "SELECT"].includes(e.tagName) || e.isContentEditable);
}
function keys(list) {
  pageKeys = list;
  if (keysInstalled) return;
  keysInstalled = true;
  document.addEventListener("keydown", (ev) => {
    if (ev.defaultPrevented || ev.isComposing || document.querySelector("dialog[open]") || openMenu || openPeek) return;
    const combo = `${ev.altKey ? "Alt+" : ""}${ev.ctrlKey || ev.metaKey ? "Ctrl+" : ""}${ev.key}`;
    if (ev.key === "?" && pageKeys.length && !typing(ev.target)) {
      ev.preventDefault();
      void keysDialog();
      return;
    }
    const hit = pageKeys.find((k) => k.key === combo && (!k.when || k.when()));
    if (!hit) return;
    if (typing(ev.target) && !(ev.key === "Escape" || ev.altKey || ev.ctrlKey || ev.metaKey)) return;
    ev.preventDefault();
    void act(null, async () => hit.run());
  });
}
const KEY_WORDS = { ArrowLeft: "←", ArrowRight: "→", ArrowUp: "↑", ArrowDown: "↓", Escape: "Esc", " ": "Space" };
function keysDialog() {
  const word = (k) => k.split("+").map((p) => KEY_WORDS[p] ?? p).join(" + ");
  const rows = pageKeys.filter((k) => !k.when || k.when()).map((k) => h("li", null, h("kbd", null, word(k.key)), h("span", null, k.label)));
  return dialog(t("이 페이지의 키"), h("ul", { class: "keys" }, rows, h("li", null, h("kbd", null, "?"), h("span", null, t("이 목록")))), { justClose: true });
}
let openMenu = null;
function closeMenu() {
  openMenu?.remove();
  openMenu = null;
}
function placeAt(el, at) {
  const r = at instanceof HTMLElement ? at.getBoundingClientRect() : null;
  const pt = at instanceof HTMLElement ? { x: 0, y: 0 } : at;
  let x = r ? r.left : pt.x, y = r ? r.bottom + 4 : pt.y;
  const w = el.offsetWidth, hgt = el.offsetHeight;
  if (x + w > innerWidth - 8) x = Math.max(8, (r ? r.right : pt.x) - w);
  if (y + hgt > innerHeight - 8) y = Math.max(8, (r ? r.top - 4 : pt.y) - hgt);
  el.style.left = `${x}px`;
  el.style.top = `${y}px`;
}
function menu(at, sections, opts = {}) {
  closeMenu();
  const back = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const el = h(
    "div",
    { class: "menu", role: "menu", "aria-label": opts.label ?? t("메뉴") },
    sections.filter((s) => s.items.length).map((s, i) => [
      i > 0 && h("hr"),
      s.title && h("div", { class: "menu-title" }, s.title),
      s.items.map((it) => h(
        "button",
        {
          type: "button",
          role: "menuitem",
          class: `menu-item${it.danger ? " danger" : ""}`,
          disabled: it.disabled || null,
          onclick: () => {
            done();
            void act(null, async () => it.run());
          }
        },
        h("strong", null, it.label),
        it.detail && h("span", { class: "detail" }, it.detail),
        it.kbd && h("kbd", null, it.kbd)
      ))
    ])
  );
  const done = () => {
    if (openMenu === el) {
      el.remove();
      openMenu = null;
      back?.focus();
    }
  };
  const items2 = () => Array.from(el.querySelectorAll(".menu-item:not(:disabled)"));
  el.addEventListener("keydown", (ev) => {
    const list = items2();
    const i = list.indexOf(document.activeElement);
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      list[(i + (ev.key === "ArrowDown" ? 1 : list.length - 1)) % list.length]?.focus();
    } else if (ev.key === "Home") {
      ev.preventDefault();
      list[0]?.focus();
    } else if (ev.key === "End") {
      ev.preventDefault();
      list[list.length - 1]?.focus();
    } else if (ev.key === "Escape" || ev.key === "Tab") {
      ev.preventDefault();
      done();
    }
  });
  document.body.appendChild(el);
  openMenu = el;
  placeAt(el, at);
  const outside = (ev) => {
    if (!el.contains(ev.target)) {
      done();
      off();
    }
  };
  const off = () => {
    document.removeEventListener("pointerdown", outside, true);
    window.removeEventListener("resize", done);
    window.removeEventListener("scroll", scrolled, true);
  };
  const scrolled = (ev) => {
    if (!(ev.target instanceof HTMLInputElement)) done();
  };
  setTimeout(() => {
    if (openMenu === el) {
      document.addEventListener("pointerdown", outside, true);
      window.addEventListener("resize", done);
      window.addEventListener("scroll", scrolled, true);
    }
  });
  items2()[0]?.focus();
  return el;
}
function onMenu(el, build, opts = {}) {
  el.addEventListener("contextmenu", (ev) => {
    const sections = build();
    if (!sections) return;
    ev.preventDefault();
    ev.stopPropagation();
    menu({ x: ev.clientX, y: ev.clientY }, sections, opts);
  });
  el.addEventListener("keydown", (ev) => {
    if (ev.shiftKey && ev.key === "F10" || ev.key === "ContextMenu") {
      const sections = build();
      if (!sections) return;
      ev.preventDefault();
      ev.stopPropagation();
      menu(el, sections, opts);
    }
  });
  return el;
}
function menuButton(build, label = t("더 보기")) {
  const b = h("button", {
    type: "button",
    class: "more",
    "aria-label": label,
    title: label,
    "aria-haspopup": "menu",
    onclick: (ev) => {
      ev.stopPropagation();
      menu(b, build(), { label });
    }
  }, "⋯");
  return b;
}
function fold(one, attrs = {}) {
  const body = h("div", { class: "fold-body" });
  let drawn = false;
  const draw = async () => {
    if (drawn) return;
    drawn = true;
    try {
      replace(body, await one.body());
    } catch (e) {
      drawn = false;
      replace(body, h("p", { class: "flash error" }, message(e)));
    }
  };
  const lid = h("details", { open: !!one.open }, h(
    "summary",
    null,
    h("span", { class: "fold-head" }, h("span", { class: "fold-title", title: one.title }, one.title), one.marks),
    one.aside && h("span", { class: "fold-aside" }, one.aside),
    one.hint && h("span", { class: "fold-hint" }, one.hint)
  ), body);
  lid.addEventListener("toggle", () => {
    if (lid.open) void draw();
    one.toggled?.(lid.open);
  });
  if (one.open) void draw();
  if (one.menu) onMenu(lid.querySelector("summary"), one.menu, { label: one.title });
  return h("article", { ...attrs, class: `fold ${attrs.class ?? ""}`.trim() }, lid, one.menu && menuButton(one.menu, t("{title} 메뉴", { title: one.title })));
}
function folds(lines, few = lines.length) {
  const shown = Math.max(few, lines.map((x) => x.querySelector("details")?.open).lastIndexOf(true) + 1), rest = lines.length - shown;
  const list = h("div", { class: "folds" }, rest > 1 ? lines.slice(0, shown) : lines);
  if (rest > 1) list.append(h("p", { class: "folds-more" }, button(t("{n}개 더", { n: rest }), () => {
    replace(list, lines);
    lines[shown].querySelector("summary")?.focus();
  }, "link")));
  return list;
}
let openPeek = null;
function closePeek() {
  openPeek?.close();
}
function peek(at, body, opts) {
  closePeek();
  closeMenu();
  const back = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const el = h("div", { class: "peek", role: "dialog", "aria-label": opts.label, tabindex: "-1" }, body);
  const mine = (n) => n instanceof Node && (el.contains(n) || n instanceof Element && !!n.closest(".menu"));
  let open = true;
  const close = (refocus = false) => {
    if (!open) return;
    open = false;
    document.removeEventListener("pointerdown", away, true);
    document.removeEventListener("wheel", away, true);
    document.removeEventListener("touchmove", away, true);
    document.removeEventListener("keydown", key, true);
    window.removeEventListener("resize", again);
    el.remove();
    if (openPeek === handle) openPeek = null;
    opts.onClose?.();
    if (refocus && back?.isConnected) back.focus();
  };
  const away = (ev) => {
    if (!mine(ev.target)) close();
  };
  const key = (ev) => {
    if (ev.key !== "Escape" || openMenu || document.querySelector("dialog[open]")) return;
    ev.preventDefault();
    ev.stopPropagation();
    close(true);
  };
  const again = () => {
    if (at instanceof HTMLElement && !at.isConnected) close();
    else placeAt(el, at);
  };
  const handle = { el, close: () => close() };
  el.addEventListener("focusout", (ev) => {
    const to = ev.relatedTarget;
    if (to instanceof Element && !mine(to) && !to.closest("dialog")) close();
  });
  document.body.appendChild(el);
  placeAt(el, at);
  openPeek = handle;
  setTimeout(() => {
    if (!open) return;
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("wheel", away, { capture: true, passive: true });
    document.addEventListener("touchmove", away, { capture: true, passive: true });
    window.addEventListener("resize", again);
  });
  document.addEventListener("keydown", key, true);
  (el.querySelector("input:not([hidden]), select:not([hidden]), textarea, button") ?? el).focus();
  return handle;
}
function go(path) {
  step(path);
  window.dispatchEvent(new PopStateEvent("popstate"));
}
function link(href2, ...children) {
  return h("a", { href: href2 }, ...children);
}
function newLink(href2, text) {
  const a = link(href2, text);
  a.className = "button secondary";
  return a;
}
function primaryLink(href2, text) {
  const a = link(href2, text);
  a.className = "primary";
  return a;
}
const CLOCK = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
const dayOf = (d, zone, always = false) => {
  const year = (x) => x.toLocaleDateString("en", { year: "numeric", timeZone: zone });
  return { ...always || year(d) !== year(/* @__PURE__ */ new Date()) ? { year: "numeric" } : {}, month: "numeric", day: "numeric", timeZone: zone };
};
function dayWord(day2, today2) {
  const at = (s) => {
    const [y, m, d2] = s.split("-").map(Number);
    return new Date(y, m - 1, d2);
  };
  const d = at(day2), n = Math.round((d.getTime() - at(today2).getTime()) / 864e5);
  if (n === 0) return t("오늘");
  if (n === 1) return t("내일");
  if (n === -1) return t("어제");
  if (n > 1 && n < 7) return d.toLocaleDateString(locale(), { weekday: "long" });
  return d.toLocaleDateString(locale(), { ...d.getFullYear() === at(today2).getFullYear() ? {} : { year: "numeric" }, month: "long", day: "numeric", weekday: "long" });
}
const moment = (d, zone) => d.toLocaleString(locale(), { ...dayOf(d, zone), ...CLOCK });
const day = (d) => d.toLocaleDateString(locale(), dayOf(d));
const clock = (d) => d.toLocaleTimeString(locale(), CLOCK);
const brief = (d) => d.toDateString() === (/* @__PURE__ */ new Date()).toDateString() ? clock(d) : day(d);
const when = (ts) => ts ? moment(new Date(ts * 1e3)) : "-";
const whole = (d) => d.toLocaleString(locale(), { dateStyle: "long", timeStyle: "medium", hourCycle: "h23" });
const num = (n) => n ? n.toLocaleString(locale()) : "-";
const UNITS = ["B", "KB", "MB", "GB", "TB"];
function size(n) {
  let i = 0, v = n;
  while (v >= 1024 && i < UNITS.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toLocaleString(locale(), { maximumFractionDigits: v < 10 && i > 0 ? 1 : 0 })} ${UNITS[i]}`;
}
const plain = (text) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
function seeker(text) {
  const words2 = plain(text).split(/\s+/).filter(Boolean);
  if (!words2.length) return null;
  return (...said2) => {
    const s = plain(said2.filter((x) => x !== null && x !== void 0 && x !== false).join(" "));
    return words2.every((w) => s.includes(w));
  };
}
const bars$1 = /* @__PURE__ */ new Set();
let asked = 0;
const sized = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => later()) : null;
function stick(bar) {
  bar.classList.add("stuck");
  bars$1.add(bar);
  sized?.observe(bar);
  const top = document.querySelector("body > header");
  if (top) sized?.observe(top);
  later();
  return bar;
}
function later() {
  if (!asked) asked = requestAnimationFrame(lay);
}
function lay() {
  asked = 0;
  const root = document.documentElement, head = parseFloat(getComputedStyle(root).getPropertyValue("--head-h")) || 0;
  const on2 = [...bars$1].filter((b) => b.isConnected || (bars$1.delete(b), sized?.unobserve(b), false)).sort((a, b) => a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
  let at = head;
  for (const b of on2) {
    b.style.removeProperty("top");
    if (b.hidden || getComputedStyle(b).position !== "sticky") continue;
    b.style.top = `${at}px`;
    at += Math.round(b.getBoundingClientRect().height);
  }
  if (at > head) root.style.setProperty("--stuck", `${at}px`);
  else root.style.removeProperty("--stuck");
}
if (typeof window !== "undefined") window.addEventListener("resize", later, { passive: true });
function href(kind, id = "") {
  if (kind === "app") return frame.cards.find((c) => c.id === id)?.href || null;
  return frame.kinds[kind]?.replace("{id}", () => id.split("/").map(encodeURIComponent).join("/")) ?? null;
}
function ref(kind, id, words2 = id) {
  const to = href(kind, id);
  return to ? link(to, words2) : words2 instanceof HTMLElement ? words2 : h("span", null, words2);
}
const person = (uid) => ref("person", uid, h("code", null, uid));
async function parts(app) {
  const module = frame.parts[app];
  try {
    return module ? await bring(module) : null;
  } catch (e) {
    console.warn("parts", app, e);
    return null;
  }
}
async function lent(what, use) {
  const all = await Promise.all(Object.entries(frame.parts).map(async ([app, module]) => {
    try {
      const it = (await bring(module))[what];
      return it ? await use(it, app) : null;
    } catch (e) {
      console.warn(what, app, e);
      return null;
    }
  }));
  return all.filter((x) => x !== null);
}
const settingsLent = () => lent("settings", (draw) => draw());
function store(app) {
  const uid = frame.uid;
  const at = (key) => `/apps/${app}/api/store/${encodeURIComponent(key)}`;
  const name = (key) => `store:${app}:${uid ?? ""}:${key}`;
  const last2 = /* @__PURE__ */ new Map();
  const waiting = /* @__PURE__ */ new Map();
  function kept(key) {
    try {
      const raw = localStorage.getItem(name(key));
      return raw === null ? null : JSON.parse(raw);
    } catch {
      return null;
    }
  }
  function keep(key, value) {
    try {
      localStorage.setItem(name(key), JSON.stringify(value));
    } catch {
    }
  }
  const change = (key, how) => {
    if (!uid) return Promise.resolve(true);
    const sent = (last2.get(key) ?? Promise.resolve(true)).then(async () => {
      try {
        return (await fetch(at(key), { credentials: "same-origin", ...how })).ok;
      } catch {
        return false;
      }
    });
    last2.set(key, sent);
    void sent.finally(() => {
      if (last2.get(key) === sent) last2.delete(key);
    });
    return sent;
  };
  const put = (key, value) => {
    keep(key, value);
    return change(key, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) });
  };
  return {
    uid,
    put,
    async keys() {
      if (!uid) return null;
      try {
        const r = await fetch(`/apps/${app}/api/store`, { credentials: "same-origin", headers: { Accept: "application/json" } });
        if (r.ok) return new Set((await r.json()).keys.map((k) => k.key));
      } catch {
      }
      return null;
    },
    async get(key, held) {
      if (!uid || held && !held.has(key)) return kept(key);
      try {
        const r = await fetch(at(key), { credentials: "same-origin" });
        if (r.ok) {
          const value = await r.json();
          keep(key, value);
          return value;
        }
      } catch {
      }
      return kept(key);
    },
    async drop(key) {
      window.clearTimeout(waiting.get(key)?.timer);
      waiting.delete(key);
      const gone = await change(key, { method: "DELETE" });
      if (gone) try {
        localStorage.removeItem(name(key));
      } catch {
      }
      return gone;
    },
    putSoon(key, value, ms, done) {
      keep(key, value);
      window.clearTimeout(waiting.get(key)?.timer);
      const send = () => {
        waiting.delete(key);
        void put(key, value).then((ok) => done?.(ok));
      };
      waiting.set(key, { timer: window.setTimeout(send, ms), send });
    },
    flush() {
      for (const w of [...waiting.values()]) {
        window.clearTimeout(w.timer);
        w.send();
      }
    }
  };
}
const hostContext = () => ({ frame, prefs, t, lang: lang(), theme: frame.theme, go, api, href, ref, parts });
let drafts = [];
const unsaved = () => drafts.some((d) => d.at.isConnected && d.dirty());
const closing = (ev) => {
  if (unsaved()) {
    ev.preventDefault();
    ev.returnValue = "";
  }
};
function mayLeave() {
  return !unsaved() || window.confirm(t("저장하지 않은 변경을 버리고 이동할까요?"));
}
const MOVED = "page-moved";
function pageContext(app, path, host, page = arrive()) {
  const base = `/apps/${app}/`;
  const style = (file2) => dress(new URL(file2, location.origin + base).href, page);
  const guard2 = (at, dirty) => {
    drafts.push({ at, dirty });
    window.addEventListener("beforeunload", closing);
  };
  const move = (to) => {
    if (!mayLeave()) return false;
    step(to);
    document.dispatchEvent(new Event(MOVED));
    return true;
  };
  return {
    ctx: {
      ...hostContext(),
      app,
      card: frame.cards.find((c) => c.id === app) ?? null,
      values: frame.pages.find((p) => p.app === app)?.values ?? {},
      path,
      base,
      store: store(app),
      style,
      guard: guard2,
      move
    },
    clear: () => {
      depart(page, host);
      drafts = [];
      window.removeEventListener("beforeunload", closing);
    }
  };
}
const norm = (x) => x.replace(/\/$/, "") || "/";
const takes = (declared, path) => declared === "/" || !declared.endsWith("/") ? norm(declared) === norm(path) : path.startsWith(declared) || path === norm(declared);
function pageAt(path) {
  let best = null, len = -1;
  for (const p of frame.pages) for (const d of p.paths) if (d.length > len && takes(d, path)) {
    best = p;
    len = d.length;
  }
  return best;
}
async function drawPage(draw, host, app, path, here2) {
  const { ctx, clear } = pageContext(app, path, host, here2);
  try {
    const leave = await draw(host, ctx) ?? null;
    return () => {
      try {
        leave?.();
      } finally {
        clear();
      }
    };
  } catch (e) {
    clear();
    throw e;
  }
}
async function mountPage(host, page, path) {
  const here2 = arrive();
  try {
    const mod = await bring(page.module);
    if (typeof mod.default !== "function") throw new Error(`${page.module}: no default export`);
    return await drawPage(mod.default, host, page.app, path, here2);
  } catch (e) {
    depart(here2, host);
    throw e;
  }
}
function launcher(c) {
  const pages = c.links.filter((l, i, all) => l.href && all.findIndex((x) => x.href === l.href) === i);
  const more = pages.length > 1 && pages.some((l) => l.href !== c.href);
  return h(
    "div",
    { class: `launcher${more ? "" : " single"}` },
    h(
      "h2",
      null,
      c.icon && h("span", { class: "app-icon big", "aria-hidden": "true" }, c.icon),
      c.href ? h("a", { href: c.href }, c.title) : c.title
    ),
    more && h("div", { class: "links" }, pages.map((l) => h("a", { href: l.href }, l.label)))
  );
}
function tile(c, name) {
  return h("div", { class: "launcher tile" }, h(
    "a",
    { href: c.href || null },
    h("span", { class: "app-icon big", "aria-hidden": "true" }, c.icon || name.slice(0, 1)),
    h("span", { class: "tile-name" }, name)
  ));
}
const LAUNCHER = "launcher";
function widgetsOf(c) {
  return [{ id: LAUNCHER, title: c.title, description: c.description, href: "", size: sizeOf(void 0).id }, ...c.widgets];
}
function spanStyle(sizeId) {
  const s = sizeOf(sizeId);
  return `grid-column: span ${s.cols}; grid-row: span ${s.rows};`;
}
function paramsOf(w, p) {
  const out = {};
  for (const d of w.params ?? []) {
    const kept = p?.params?.[d.id];
    out[d.id] = typeof kept === "string" && (!d.choices || d.choices.some((c) => c.value === kept)) ? kept : d.default;
  }
  return out;
}
const reading = /* @__PURE__ */ new Map();
function choicesOf(d) {
  const from = d.from;
  if (!from) return Promise.resolve(d.choices ?? []);
  const key = [from.path, from.list, from.value, from.label].join(" ");
  let list = reading.get(key);
  if (!list) {
    list = api(from.path).get("").then((r) => (r?.[from.list] ?? []).map((x) => ({ value: String(x[from.value] ?? ""), label: String(x[from.label] ?? "") })).filter((x) => x.value), () => []).finally(() => reading.delete(key));
    reading.set(key, list);
  }
  return list.then((own) => [{ value: "", label: d.all ?? "" }, ...own]);
}
async function said(w, params) {
  const out = [];
  for (const d of w.params ?? []) {
    if (params[d.id] === d.default) continue;
    const hit = (await choicesOf(d)).find((c) => c.value === params[d.id]);
    if (hit) out.push(hit.label);
  }
  return out;
}
const mounted = /* @__PURE__ */ new Map();
function unmount(cell) {
  const m = mounted.get(cell);
  if (!m) return;
  mounted.delete(cell);
  m.gone = true;
  m.off();
  const stop = m.stop;
  m.stop = () => {
  };
  try {
    stop();
  } catch (e) {
    console.warn("widget cleanup", e);
  }
}
async function mount(cell, c, w, size2 = sizeOf(w.size), p) {
  unmount(cell);
  const unit = isUnit(size2);
  cell.classList.toggle("unit", unit);
  if (unit) {
    replace(cell, tile(c, w.id === LAUNCHER ? c.title : p?.title || w.title));
    return;
  }
  const body = h("div", { class: "widget-body" });
  const cut2 = () => {
    body.toggleAttribute("data-cut", body.scrollTop + body.clientHeight < body.scrollHeight - 2);
  };
  body.addEventListener("scroll", cut2, { passive: true });
  const resize = new ResizeObserver(cut2), mutate = new MutationObserver(cut2);
  resize.observe(body);
  mutate.observe(body, { childList: true, subtree: true });
  const params = paramsOf(w, p);
  const words2 = h("span", { class: "widget-said" });
  replace(cell, w.id === LAUNCHER ? null : h(
    "div",
    { class: "widget-head" },
    c.icon && h("span", { class: "app-icon", "aria-hidden": "true" }, c.icon),
    h("a", { href: c.href }, c.title),
    " · ",
    p?.title || w.title,
    words2
  ), body);
  if (!p?.title) void said(w, params).then((list) => {
    if (list.length) replace(words2, " — ", list.join(" · "));
  });
  const m = {
    body,
    gone: false,
    busy: false,
    stop: () => {
    },
    off: () => {
      resize.disconnect();
      mutate.disconnect();
    },
    run: async () => {
      if (m.gone || m.busy || w.id === LAUNCHER || !w.href) return;
      m.busy = true;
      try {
        const done = m.stop;
        m.stop = () => {
        };
        try {
          done();
        } catch (e) {
          console.warn("widget cleanup", e);
        }
        const mod = await bring(w.href);
        if (typeof mod.default !== "function") throw new Error(`${w.href}: no default export`);
        const stop = await mod.default(body, { ...hostContext(), card: c, widget: w, size: cellsOf(size2), params });
        if (typeof stop !== "function") return;
        if (m.gone) stop();
        else m.stop = stop;
      } catch (e) {
        console.warn("widget", c.id, w.id, e);
        if (m.gone) return;
        body.removeAttribute("data-ready");
        replace(body, launcher(c), failedNote(e, () => {
          void m.run();
        }));
      } finally {
        m.busy = false;
      }
    }
  };
  mounted.set(cell, m);
  if (w.id === LAUNCHER || !w.href) {
    replace(body, launcher(c));
    return;
  }
  watch();
  await m.run();
}
const STALE_MS = 6e4;
let hiddenAt = 0, today = "", watching = false;
function refresh() {
  today = dayKey(/* @__PURE__ */ new Date());
  for (const [cell, m] of [...mounted]) {
    if (!cell.isConnected) {
      unmount(cell);
      continue;
    }
    void m.run();
  }
}
function watch() {
  if (watching) return;
  watching = true;
  today = dayKey(/* @__PURE__ */ new Date());
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") {
      hiddenAt = Date.now();
      return;
    }
    if (hiddenAt && Date.now() - hiddenAt > STALE_MS || dayKey(/* @__PURE__ */ new Date()) !== today) refresh();
    hiddenAt = 0;
  });
  const midnight = () => {
    const n = /* @__PURE__ */ new Date(), next2 = new Date(n.getFullYear(), n.getMonth(), n.getDate() + 1, 0, 0, 1);
    setTimeout(() => {
      if (document.visibilityState !== "hidden") refresh();
      midnight();
    }, next2.getTime() - n.getTime());
  };
  midnight();
}
function loading(host) {
  replace(host, h("p", { class: "muted small", role: "status" }, t("불러오는 중…")));
}
function failedNote(e, retry) {
  return h(
    "div",
    { class: "widget-failed", "aria-live": "polite" },
    h("p", { class: "muted small" }, t("불러오지 못했습니다."), " ", message(e)),
    button(t("다시 시도"), () => retry(), "small")
  );
}
function failed(host, e, retry) {
  replace(host, failedNote(e, retry));
}
async function guard(host, run) {
  let gone = false, stop = () => {
  };
  const go2 = async (again) => {
    const ready = host.hasAttribute("data-ready");
    if (!ready || again) loading(host);
    try {
      const out = await run();
      if (typeof out === "function") {
        if (gone) out();
        else stop = out;
      }
      host.setAttribute("data-ready", "");
    } catch (e) {
      console.warn("widget", e);
      if (gone || ready && !again) return;
      host.removeAttribute("data-ready");
      failed(host, e, () => {
        void go2(true);
      });
    }
  };
  await go2(false);
  return () => {
    gone = true;
    const s = stop;
    stop = () => {
    };
    s();
  };
}
function fit(ctx) {
  const per = Number.parseInt(getComputedStyle(document.documentElement).getPropertyValue("--cell-items"), 10);
  return ctx.size.rows * (per > 0 ? per : 1);
}
const pad = (n) => String(n).padStart(2, "0");
const dayKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
function ago(when2, now = Date.now()) {
  const ms = (when2 instanceof Date ? when2.getTime() : when2) - now;
  const units = [["year", 31536e6], ["month", 2592e6], ["week", 6048e5], ["day", 864e5], ["hour", 36e5], ["minute", 6e4]];
  const rtf = new Intl.RelativeTimeFormat(locale(), { numeric: "auto" });
  for (const [unit, size2] of units) if (Math.abs(ms) >= size2) return rtf.format(Math.round(ms / size2), unit);
  return t("방금");
}
function mark(el, colour) {
  if (colour && CSS.supports("color", colour)) el.style.setProperty("--mark", colour);
  return el;
}
function itemRow(i) {
  return h(
    "li",
    { class: "item", "data-state": i.state ?? null },
    i.lead !== void 0 && i.lead !== null && h("span", { class: "item-lead" }, i.lead),
    i.mark !== void 0 && mark(h("span", { class: "item-mark", "aria-hidden": "true" }), i.mark),
    h(
      "span",
      { class: "item-main" },
      i.href ? h("a", { class: "item-text", href: i.href, title: i.title ?? null }, i.text) : h("span", { class: "item-text", title: i.title ?? null }, i.text),
      i.sub !== void 0 && i.sub !== null && i.sub !== "" && h("span", { class: "item-sub" }, i.sub)
    ),
    i.aside !== void 0 && i.aside !== null && i.aside !== "" && h("span", { class: "item-aside" }, i.aside)
  );
}
const isGroups = (x) => x.length > 0 && "items" in x[0];
function groupHead(title2, aside) {
  if (typeof aside === "number") return h("p", { class: "items-group" }, h("span", null, title2, count(aside)));
  return h("p", { class: "items-group" }, h("span", null, title2), aside !== void 0 && aside !== null && h("span", { class: "items-count" }, aside));
}
function items(list, none, more) {
  const groups = isGroups(list) ? list.filter((g) => g.items.length) : [];
  if (!groups.length && (isGroups(list) || !list.length)) {
    return h("p", { class: "items-none muted small" }, typeof none === "string" ? none : [none.text, " ", h("a", { href: none.href }, none.label)]);
  }
  return h(
    "div",
    { class: "items" },
    groups.length ? groups.map((g) => [groupHead(g.title, g.aside), h("ul", { class: "items-list" }, g.items.map(itemRow))]) : h("ul", { class: "items-list" }, list.map(itemRow)),
    more && more.n > 0 && h("a", { class: "items-more small", href: more.href }, t("{n}개 더", { n: more.n }))
  );
}
function widgetList(list, none) {
  return items(list.map((i) => ({ href: i.href, text: i.text, aside: i.aside })), none);
}
function stats(list) {
  return h("div", { class: "stats" }, list.map((s) => {
    const body = [h("b", { class: "stat-n" }, String(s.n)), h("span", { class: "stat-label" }, s.label)];
    return s.href ? h("a", { class: "stat", href: s.href, "data-tone": s.tone || null }, body) : h("span", { class: "stat", "data-tone": s.tone || null }, body);
  }));
}
function meter(value, max, label) {
  const bar = h("span", { class: "meter-bar" });
  bar.style.setProperty("--v", String(max > 0 ? Math.min(1, value / max) : 0));
  return h(
    "div",
    { class: "meter" },
    h("span", { class: "meter-track", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": max, "aria-valuenow": value, "aria-label": label }, bar),
    h("span", { class: "meter-label small muted" }, label)
  );
}
const LEVELS = 3;
const level = (n, max) => n <= 0 || max <= 0 ? 0 : Math.max(1, Math.ceil(LEVELS * n / max));
function dayStrip(days, today2 = /* @__PURE__ */ new Date()) {
  const max = Math.max(0, ...days.map((d) => d.n));
  const now = dayKey(today2);
  return h("ol", { class: "day-strip" }, days.map((d) => {
    const label = `${d.date.toLocaleDateString(locale(), { month: "long", day: "numeric", weekday: "long" })} · ${t("{n}개", { n: d.n })}`;
    const dots = h(
      "span",
      { class: "day-dots", "aria-hidden": "true" },
      [...new Set(d.marks?.length ? d.marks : d.n ? [""] : [])].slice(0, LEVELS).map((c) => mark(h("span", { class: "day-dot" }), c || void 0))
    );
    const inner = [
      h("span", { class: "day-wd" }, d.date.toLocaleDateString(locale(), { weekday: "narrow" })),
      h("span", { class: "day-num" }, String(d.date.getDate())),
      dots
    ];
    return h(
      "li",
      { class: "day", "data-today": dayKey(d.date) === now ? "" : null, "data-level": level(d.n, max) },
      d.href ? h("a", { href: d.href, "aria-label": label, title: label }, inner) : h("span", { "aria-label": label, title: label }, inner)
    );
  }));
}
function monthGrid(m) {
  const first = new Date(m.year, m.month, 1);
  const start = new Date(first);
  start.setDate(1 - (first.getDay() + 6) % 7);
  const days = [...Array(42)].map((_, i) => {
    const d = new Date(start);
    d.setDate(start.getDate() + i);
    return d;
  });
  const weeks = days[35].getMonth() === m.month ? 6 : 5;
  const max = Math.max(0, ...m.counts.values());
  const now = dayKey(m.today ?? /* @__PURE__ */ new Date());
  const names = days.slice(0, 7).map((d) => d.toLocaleDateString(locale(), { weekday: "narrow" }));
  const nav = (by, text, label) => m.move && h("button", { type: "button", class: "month-nav", "aria-label": label, onclick: () => m.move?.(by) }, text);
  return h(
    "div",
    { class: "month" },
    h(
      "div",
      { class: "month-head" },
      nav(-1, "‹", t("이전 달")),
      h(
        m.open ? "button" : "span",
        m.open ? { type: "button", class: "month-title", onclick: () => m.open?.() } : { class: "month-title" },
        first.toLocaleDateString(locale(), { year: "numeric", month: "long" })
      ),
      nav(1, "›", t("다음 달"))
    ),
    h(
      "div",
      { class: "month-grid", role: "grid" },
      names.map((n) => h("span", { class: "month-wd", "aria-hidden": "true" }, n)),
      days.slice(0, weeks * 7).map((d) => {
        const k = dayKey(d);
        const n = m.counts.get(k) ?? 0;
        return h("button", {
          type: "button",
          class: "month-day",
          "data-level": level(n, max),
          "data-today": k === now ? "" : null,
          "data-out": d.getMonth() !== m.month ? "" : null,
          "aria-pressed": m.picked ? String(k === m.picked) : null,
          "aria-label": `${d.toLocaleDateString(locale(), { month: "long", day: "numeric", weekday: "short" })} · ${t("{n}개", { n })}`,
          onclick: () => m.pick?.(k)
        }, String(d.getDate()));
      })
    )
  );
}
function bars(list, none) {
  if (!list.length) return h("p", { class: "items-none muted small" }, none);
  const max = Math.max(...list.map((b) => b.n));
  return h("ul", { class: "bars" }, list.map((b) => {
    const fill = h("span", { class: "bar-fill" });
    fill.style.setProperty("--v", String(max > 0 ? b.n / max : 0));
    const inner = [h("span", { class: "bar-label" }, b.label), h("span", { class: "bar-track", "aria-hidden": "true" }, fill), h("span", { class: "bar-n" }, String(b.n))];
    return h("li", null, b.href ? h("a", { href: b.href }, inner) : h("span", null, inner));
  }));
}
function legend(text, scale) {
  return h(
    "div",
    { class: "form-said" },
    h("span", null, text),
    scale && h(
      "span",
      { class: `form-scale scale-${scale}`, "aria-hidden": "true" },
      t("적음"),
      [...Array(LEVELS)].map((_, i) => h("i", { "data-level": String(i + 1) })),
      t("많음")
    )
  );
}
function activity(days, label) {
  const max = Math.max(0, ...days.map((d) => d.n));
  const short = (d) => d.toLocaleDateString(locale(), { month: "numeric", day: "numeric" });
  const last2 = days.length ? days[days.length - 1].date : null;
  return h(
    "div",
    { class: "form" },
    h("div", { class: "activity", role: "img", "aria-label": label }, days.map((d) => {
      const col = h("span", { class: "act", "data-level": level(d.n, max), title: `${short(d.date)} · ${d.n}` });
      col.style.setProperty("--v", String(max > 0 ? d.n / max : 0));
      return col;
    })),
    last2 && h(
      "div",
      { class: "form-ends", "aria-hidden": "true" },
      h("span", null, short(days[0].date)),
      h("span", null, dayKey(last2) === dayKey(/* @__PURE__ */ new Date()) ? t("오늘") : short(last2))
    ),
    legend(max > 0 ? `${label} · ${t("가장 많은 날 {n}", { n: max })}` : label)
  );
}
const openWord = () => t("열기");
function guide(id, title2, steps2, _host) {
  if (!steps2.length || !frame.uid) return () => void 0;
  let sheet;
  let target = null;
  let previous = null;
  const clearTarget = () => {
    target?.classList.remove("guide-target");
    target = null;
  };
  function close() {
    clearTarget();
    sheet?.close();
    sheet?.remove();
    sheet = void 0;
    const back = previous?.isConnected && previous.closest("details:not([open])")?.querySelector("summary") || previous;
    if (back?.isConnected) back.focus({ preventScroll: true });
  }
  function open() {
    if (sheet) return;
    previous = document.activeElement;
    let index = 0;
    const heading = h("h2", { id: "guide-heading" });
    const text = h("p", { id: "guide-text" });
    const count2 = h("p", { class: "muted small", "aria-live": "polite" });
    const error = h("p", { class: "guide-error", role: "alert" });
    const back = h("button", { type: "button", class: "secondary", onclick: () => {
      index--;
      draw();
    } }, t("이전"));
    const next2 = h("button", { type: "button", onclick: () => {
      if (index < steps2.length - 1) {
        index++;
        draw();
      } else void finish();
    } });
    const skip = h("button", { type: "button", class: "secondary", onclick: () => {
      void finish();
    } }, t("건너뛰기"));
    async function finish() {
      back.disabled = next2.disabled = skip.disabled = true;
      try {
        await savePrefs(() => ({ guides: [.../* @__PURE__ */ new Set([...prefs.guides ?? [], id])] }));
        close();
      } catch {
        error.textContent = t("안내 완료 상태를 저장하지 못했습니다. 다시 시도하거나 Escape로 닫을 수 있습니다.");
        next2.disabled = skip.disabled = false;
        back.disabled = index === 0;
      }
    }
    function draw() {
      clearTarget();
      const step2 = steps2[index];
      heading.textContent = `${title2} · ${step2.title}`;
      text.textContent = step2.text;
      count2.textContent = `${index + 1} / ${steps2.length}`;
      back.disabled = index === 0;
      next2.textContent = index < steps2.length - 1 ? t("다음") : t("시작하기");
      target = step2.target ? document.querySelector(step2.target) : null;
      target?.classList.add("guide-target");
      if (target) target.scrollIntoView({ block: "center", behavior: "instant" });
      next2.focus();
    }
    sheet = h(
      "dialog",
      { class: "site-guide", "aria-labelledby": "guide-heading", "aria-describedby": "guide-text" },
      count2,
      heading,
      text,
      error,
      h("div", { class: "actions" }, skip, back, next2)
    );
    sheet.addEventListener("keydown", (ev) => {
      ev.stopPropagation();
      if (ev.key !== "Tab") return;
      const controls = Array.from(sheet.querySelectorAll("button:not(:disabled)"));
      const first = controls[0], last2 = controls[controls.length - 1];
      if (ev.shiftKey && document.activeElement === first) {
        ev.preventDefault();
        last2.focus();
      } else if (!ev.shiftKey && document.activeElement === last2) {
        ev.preventDefault();
        first.focus();
      }
    });
    sheet.addEventListener("cancel", (ev) => {
      ev.preventDefault();
      close();
    });
    document.body.append(sheet);
    sheet.showModal();
    draw();
  }
  setHelp(open);
  if (!(prefs.guides ?? []).includes(id)) open();
  return () => {
    close();
    setHelp(null);
  };
}
const version = 1;
export {
  ApiError,
  COLOR_ROLES,
  DEFAULTS,
  FONT_KINDS,
  IMAGE,
  LANGS,
  LAUNCHER,
  LOOK_KINDS,
  MOVED,
  NotBrought,
  THEMES,
  account,
  act,
  activity,
  agents,
  ago,
  anew,
  api,
  append,
  applyLook,
  applyTheme,
  bars,
  brief,
  button,
  cellsOf,
  choice,
  choicesOf,
  chrome,
  clock,
  closeMenu,
  closePeek,
  count,
  day,
  dayKey,
  dayStrip,
  dayWord,
  dialog,
  drawPage,
  editedColors,
  empty,
  failed,
  fit,
  flash,
  flashNext,
  fold,
  folds,
  fontSheet,
  form,
  frame,
  go,
  goesItself,
  grip,
  groupHead,
  guard,
  guide,
  h,
  had,
  header,
  help,
  href,
  isUnit,
  items,
  keeps,
  keys,
  keysDialog,
  landed,
  lang,
  late,
  lately,
  launcher,
  leaves,
  legend,
  lent,
  link,
  load,
  loading,
  locale,
  lookColors,
  lookNow,
  lookTokens,
  main,
  mayLeave,
  menu,
  menuButton,
  message,
  meta,
  meter,
  moment,
  monthGrid,
  mount,
  mountPage,
  n_,
  newLink,
  normalizeHex,
  num,
  onApps,
  onMenu,
  openWord,
  ownCard,
  pageAt,
  pageHead,
  paramsOf,
  parts,
  peek,
  person,
  plain,
  prefs,
  previewFonts,
  primaryLink,
  ref,
  refresh,
  replace,
  report,
  resolveLang,
  returned,
  savePrefs,
  section,
  sectionHead,
  seeker,
  select,
  setLang,
  settingsLent,
  settle,
  showPending,
  site,
  size,
  sizeOf,
  sortable,
  spanStyle,
  stand,
  stats,
  stays,
  step,
  stick,
  stood,
  store,
  svg,
  t,
  tag,
  tile,
  title,
  toggle,
  unmount,
  values,
  version,
  wears,
  when,
  whole,
  widgetList,
  widgetsOf,
  words
};
