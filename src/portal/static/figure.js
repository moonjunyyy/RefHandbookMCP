// figure.js — the half of a figure that is in the figure (the other: web/shared/1/post.ts). A page beside a post stands in
// a frame without an origin: the post tells it the reader's look, and it tells the post how high it is. Opened by itself
// it follows the browser's own scheme. A page that draws anew when the look changes listens for `look` on the window.
(function () {
  var root = document.documentElement, told = 0;
  addEventListener('message', function (ev) {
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
  function say() {
    var high = Math.ceil(document.body.getBoundingClientRect().height);
    if (parent !== window && high && high !== told) parent.postMessage({ height: told = high }, '*');
  }
  function start() { new ResizeObserver(say).observe(document.body); say(); if (parent !== window) parent.postMessage({ ready: true }, '*'); }
  if (document.body) start(); else addEventListener('DOMContentLoaded', start);
})();
