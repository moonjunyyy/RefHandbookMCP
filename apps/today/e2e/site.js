// What the mock site (web/e2e/mock.js) says of the page of today: it has no service of its own.
module.exports = {
  guides: ['today'],
  pages: [['/today', '.day-piece .hours, .day-piece .tasks-widget'], ['/today?d=2026-01-02', '.page-head .head-steps']],
};
