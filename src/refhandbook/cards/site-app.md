# An app of the site, built here and handed in
WHEN: the user wants something of theirs to open on the site (a page, a tool, a tracker, a widget), or one handed in earlier is to change; or a value an app of the site keeps for them is to be read or set
KEYS: app_write; app_read; site app; app.toml; mini app; tracker; 앱 만들어; 사이트에 올려; 앱으로; 위젯; 앱 내기; 도구 페이지; 기록 앱
GOAL: it stands among their apps after their yes and an administrator's, and nothing was done in their name unasked
TAGS: skill code

1. app_read('app'): does one do this already, or is one of theirs to change? The same id is its next version.
2. /work/<id>/app.toml: id, icon, module = "app.js", storage = true if it keeps things, and [ko], [en] each with title, description, about. A route, a group or a service needs an install instead.
3. app.js: `import { h, replace, pageHead, section, button } from '/auth/static/site.js'` and `export default async (host, ctx) => { replace(host, pageHead('…'), section('', …)); }`. What it keeps: ctx.store.get(key), ctx.store.put(key, json).
4. It calls nothing outside the site and runs no text as code: an administrator reads it for that. How it looks >> sys-design
5. app_write('app', folder='/work/<id>', why='<a line for the user>'). WAITS act:… is no error: give the address in the reply, go on, never ask for the yes in chat.
6. Once in, the user can try it at /apps/<id>/~<n>/.
7. IF it is a value an app keeps: app_read('store:<app>/<key>'), change it, app_write the whole of it with that rev. 'Changed since' is the user's own hand: read again.
