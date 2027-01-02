# Notifications: what the site tells its people of when it is not open

A notification in the browsers a person said: on the phone's lock screen, in the corner of a desk. The browser's own means
carries it (Web Push), so nothing is installed and no page needs to be open.

| | |
|---|---|
| who is told of what, and where | `src/portal/notices.py`, kept by the apps' service (`<name>-apps`, `push.db`) |
| the message itself: sealed, signed, handed over | `src/portal/webpush.py` (RFC 8291, 8292, 8030) |
| what shows it, and where a press leads | `src/portal/static/push.js`, the service worker |
| turning it on | `/settings#notices` (`web/src/pages/notices.ts`, `web/src/lib/push.ts`) |
| what there is to be told of | each app's `app.toml`, `[notice]` |
| how a service says what stands | `src/portal/voice.py` |
| what waits for the person's word | `src/refhandbook/telling.py` |
| the alarms of events and to-dos | `src/portal/alarms.py` (docs/calendar.md "Alarms") |
| new mail | `src/portal/mail.py` `standing` (docs/mail.md §4) |

## A service says what stands, not what is new

A kind of notice is a list for each person: what stands of it now. The service that has it says the **whole** list whenever it
may have changed, each thing by an id of its own:

```
PUT /notices/refhandbook/waits          at the apps' service, on this host; nginx leads nowhere here
Authorization: Bearer <a token of the service's own key: iss its role, aud https://<domain>/notices, sub the person>
X-Requested-With: fetch

{"standing": [{"id": "ask:41", "text": "Which of the two?"},
              {"id": "run:7c…", "text": {"ko": "…", "en": "…"}, "href": "/approvals/runs/run:7c…"}]}
```

An id may be anything, to 1000 letters; one that is long or not plain ASCII is kept, and goes to the browser, as a digest of it.
What was not in the list before is told. What is in it still is not told again, however often it is said, so a service keeps no
account of what it has told and may say it after every restart. What is in it no more is settled: nothing is sent for that (a
browser shows something for every message it is sent, or takes the permission back), and the notification goes when the site is
next looked at on that device.

Several new things of a kind at once are one notification, of the first and how many more; it takes the place of the one of that
kind that was there. Where the kind says `each = true`, every thing is a notification of its own (five at once; the fifth says how
many more): two meetings are two. One thing opens its own page, several the kind's: the page it says (`href`), or that of the thing
it is of (`"of": "event:…"`), as the app it is in declares it (`[kind]`). `until` is when it is over, in seconds since 1970: the push
service does not hand it to a phone that comes back later. A text is a text, or one by language: the language is that of the browser
that shows it.

Who may speak of a kind is not written anywhere: it is the service that answers the app it is of (`notices.speaker`), and it signs
with its role's key, `/etc/<name>-<role>/<role>-signing.pem`. The installer makes one for every role that answers an app with a
`[notice]`; a service that has none yet says so in its log and tells nobody.

## To tell of something more

1. In the app's file: a name, and the page it opens. What it is called is what the person turns on and off (docs/apps.md).

   ```toml
   [notice]
   waits = "/approvals"

   [ko.notice]
   waits = { title = "답을 기다리는 것", description = "모델이 물어본 것, 앱에서 하려는 일, …" }
   ```

2. In its service: a function of what stands now for everybody, and `voice.heard(<role>, …)` beside the service while it serves. It
   looks every few seconds, says of whom it has changed, and after a start says of everybody once. When the site does not answer
   everybody waits a minute; where it says no to one person's list, that one waits ten.

Nothing else knows the kinds: the settings draw what is declared, for whoever may open the app.

## What waits for the person's word (`waits`)

What a model asked, what it wants to do in an app or to run, what would widen what it may do, the rules it proposes: as the
approvals page has them (`agents/approvals.py` `waiting`). A tool writes them, a page, an agent in the runner's process; so nothing
that writes is asked to tell. `telling.py` looks at the files of the stores every two seconds, reads one that has changed once it
has been still for four (twenty at most), and says what waits there. Four questions of one turn are one notification, and what was
asked and answered in a moment is none.

## The browsers

One is registered by a press of its person and no other way, for the person who is signed in then; registered by somebody else
later, it is theirs. A person has 20 at most. What it is told of is the person's choice, kept with the account; whether it is told,
and whether the words are left out (`bare`: how many, and not what), is each browser's.

- **iPhone, iPad** (16.4 and later): only in a site kept on the home screen. That is what the manifest
  (`/auth/site.webmanifest`) and the icons are for, and the settings say how. An app there has a sign-in of its own.
- **Off**: in the settings, from any device; one taken off elsewhere finds out when the site is next open on it. **Signing out**
  ends this browser's (`static/leave.js`). A session that runs out does not: a phone is told for as long as it is registered.
- **Gone**: a browser the push service does not know any more (404, 410) is forgotten. Any other failure is kept beside the
  device and read in the settings; 429 and 5xx are tried three times.

The worker is registered for its own folder (`/auth/static/`) and has no `fetch`: no page is ever answered by it.

## What leaves this host

The message goes through the push service of the browser's maker. It is encrypted for that browser with keys the browser made, so
what the service sees is which site, which browser, how long and when. Where it goes is `push_hosts` of `[site]`, a comma list of
hosts and what is under them; an address anywhere else is refused when a browser gives it, for it comes from a page and this process
would otherwise write wherever a page says. A browser whose push service is not in the list is told which host it was. With the
list empty the site offers no notifications.

The site's key (`push-vapid.pem`, P-256) is made by the apps' service in its state directory when it is first needed, and is read
by nobody else. Every browser is registered for that key. With the file lost a new one is made, and a browser registers for it by
itself when the site is next used there, a day later at most; until then it is not told.

The outgoing side needs HTTPS to those hosts from this one; nothing comes in.

## What it does not do

- Nothing is shown inside a page that is open: the browser's notification is the only one.
- What is settled on one device stays up on another until the site is looked at there.
- No mail is sent. Sign-up requests have theirs (docs/site.md "Mail").

## Held to

`tests/portal/test_notices.py` (the standard's own example byte for byte; the other half of the encryption written anew; who is
told, who may speak), `tests/refhandbook/test_telling.py`, `web/e2e/notices.js` (the settings, what is put away, the sign-out, the
worker). No push service has been sent to by any of them: that it arrives is seen with **시험** (Try it) in the settings.
