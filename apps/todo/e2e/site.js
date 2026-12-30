// What the mock site (web/e2e/mock.js) says of the to-dos' page. Their service is the calendar's (apps/calendar/e2e/site.js).
module.exports = {
  guides: ['todo'],
  pages: [['/todo', '.todo-row'], ['/todo?v=all&t=t1', '.todo-side textarea'], ['/todo?v=all&as=plan', '.span-row']],
};
