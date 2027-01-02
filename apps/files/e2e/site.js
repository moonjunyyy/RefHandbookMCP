// What the mock site (web/e2e/mock.js) says of the files' pages. Their service is the notes' (apps/vault/e2e/site.js).
module.exports = {
  pages: [['/files', 'main ul.places'], ['/files/aaaa000011112222', 'main table.files tbody tr'], ['/files/aaaa000011112222?path=Papers', 'main table.files tr.up'],
          ...[['sunset.png', '.picture-size:not(:empty)'], ['report.docx', '.doc-page'], ['budget.xlsx', 'table.cells'], ['trip.md', '.file-view .note-body']].map(([name, seen]) => [`/files/aaaa000011112222?path=Papers/Samples/${name}`, seen])],
};
