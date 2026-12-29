// figure.js — the half of a figure that is in the figure (the other: web/shared/1/post.ts). A page beside a post stands in
// a frame without an origin: the post tells it the reader's look, and it tells the post how high it is. Opened by itself
// it follows the browser's own scheme. A page that draws anew when the look changes listens for `look` on the window.
//
// A page that was not written for a post has this added at its end while it stands in one (portal/blog.py, `data-fit`). Its
// look is its own and is left alone; it is made to fit: as high as what is in it, smaller where it is wider than its place.
(function () {
  var root = document.documentElement, framed = parent !== window, fit = !!document.currentScript && document.currentScript.hasAttribute('data-fit');
  var told = 0, room = 0;                          // what was said last, and the width it was said at
  var width = innerWidth, moved = false, loose = false, done = false, asked = 0;

  if (!fit) addEventListener('message', function (ev) {
    var look = ev.source === parent && ev.data && ev.data.look;
    if (!look) return;
    if (look.scheme === 'light' || look.scheme === 'dark') root.dataset.theme = look.scheme;
    for (var name of Array.from(root.style)) if (name.startsWith('--')) root.style.removeProperty(name);
    for (var k in look.tokens || {}) root.style.setProperty('--' + k, look.tokens[k]);
    var kept = Array.from(document.head.querySelectorAll('link[data-look-font]'));
    (look.fonts || []).forEach(function (href) {
      if (kept.some(function (l) { return l.href === href; })) return;
      var l = document.createElement('link');
      l.rel = 'stylesheet'; l.href = href; l.setAttribute('data-look-font', '');
      document.head.append(l);
    });
    dispatchEvent(new Event('look'));
  });

  /** A page wider than its place is drawn smaller, down to a quarter; one that hides what is too wide meant to. */
  function narrow() {
    var body = document.body;
    if (/hidden|clip/.test(getComputedStyle(body).overflowX + getComputedStyle(root).overflowX)) return;
    body.style.zoom = '';
    var wide = root.scrollWidth, has = root.clientWidth;
    if (has && wide > has + 1) body.style.zoom = Math.max(.25, Math.floor(has / wide * 1000) / 1000);
  }
  function high() {
    if (!fit) return Math.ceil(document.body.getBoundingClientRect().height);
    var box = root.getBoundingClientRect().height, all = root.scrollHeight;  // margins are in the first, what flows out in the second
    return Math.ceil(all > innerHeight + 1 ? Math.max(box, all) : box) + innerHeight - root.clientHeight;  // …and the bar of a page still too wide
  }
  function say() {
    asked = 0;
    if (!framed || done) return;
    if (fit) narrow();
    var h = high(), follows = fit && moved && h !== told && root.clientWidth === room;
    moved = false;
    if (follows && loose) { done = true; return parent.postMessage({ height: 0 }, '*'); }  // no height of its own: as high as the post has it
    if (follows) {  // its height changed because its frame's did: it is laid out by the window. Without a least height it may have its own
      loose = true;
      [root, document.body].forEach(function (x) { x.style.setProperty('min-height', '0', 'important'); });
      h = high();
    }
    if (h && h !== told) { room = root.clientWidth; parent.postMessage({ height: told = h }, '*'); }
  }
  function later() { if (!asked) asked = setTimeout(say); }
  function start() {
    var seen = new ResizeObserver(fit ? later : say);
    seen.observe(document.body);
    if (fit) {
      seen.observe(root);
      addEventListener('resize', function () { if (innerWidth === width) moved = true; width = innerWidth; later(); });
      addEventListener('load', later);
    }
    say();
    if (framed) parent.postMessage({ ready: true }, '*');
  }
  if (document.body) start(); else addEventListener('DOMContentLoaded', start);
})();
