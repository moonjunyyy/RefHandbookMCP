# Mail (`/mail`)

The mailboxes a person connects, of which only what they name comes to the site, to be read. Nothing is sent, answered, moved,
deleted or marked: neither here nor there.

| | |
|---|---|
| the service | `src/portal/mail.py` (`<name>-mail`, port 8130), `/mail/api/v1` |
| the reading of a mailbox | `src/portal/imap.py` (IMAP4rev1), `src/portal/mailtext.py` (what a message says) |
| what is received | `src/portal/mailrules.py`, over the site's conditions (`docs/blockflow.md`) |
| the pages | `apps/mail`: the mail, what to receive, the mailboxes; a widget of the newest |
| to a model | `mail:<id>`, to be read (`docs/apps.md`, "모델이 앱을 다루는 길") |

## 1. Which mailboxes

Gmail, and every mailbox that speaks IMAP, the open standard (RFC 3501). There is one way in, and Gmail goes by it too: what is
known of a service (`src/portal/given/mail-servers.toml`) is its server, where its password is made, and where a message of it is
opened. One more service is one more table there; a server that is in none is written down by its person.

**The password** is one the mail service makes for this alone (an app password). Google takes no usual password over IMAP; the
other way it offers, OAuth, asks for a client that is registered and reviewed with Google, for a scope that reads all mail. An app
password needs neither, can be taken back in the account at any time, and is the same thing for every service.

**A connection** is TLS (993), or STARTTLS before anything is said (143), with the certificate of the server's own name. No other
port is dialled, and no address inside the network: a name that leads to one is refused, unless `mail_hosts` in `[site]` names it.
An answer of more than 128 MB is not read to its end: a server is whatever a person names.

## 2. Reading only

`imap.py` holds the commands it may say (`READS`, `OF_UID`); any other raises `ReadOnly` before it is sent. A folder is opened with
EXAMINE, which the server itself keeps read-only, and a part is asked for as BODY.PEEK, which does not mark it as read. So a message
that is read here stays unread there.

The other way round holds: what is read, starred or deleted in the mailbox is so here at the next look.

## 3. Only what is named

A person names what to receive: up to 30 rules, each some conditions on the subject, the sender, whom it is to, the text, the names
of its files, or any of them. The plain one is a list of phrases, any of which is enough; "all of them", "none of them" and a
regular expression are there too. A message comes in when one rule holds. With no rule nothing is asked of the mailbox at all.

How a message is held to them:

1. its head and the list of its parts are fetched (`UID FETCH … BODYSTRUCTURE BODY.PEEK[HEADER.FIELDS …]`), a hundred at a time;
2. the rules are held to those. Most are settled: a phrase that is in the subject is found, whatever the text says;
3. only where the text would tell, it is fetched (at most 384 KB of a part), looked through, and forgotten where no rule holds;
4. of a message that is taken its head, its text and its page are kept, and which files it has. **Of one that is passed by nothing
   is kept**, not its number either.

The phrases are looked for here and not by the server's own SEARCH. Servers do that each in its way: one that looks for whole words
does not find `세미나` in `세미나실에서`, and one that knows no Korean letters finds nothing. Here a phrase is found the same in every mailbox.

Letters are compared large and small alike, composed (`docs/blockflow.md`), and with the end of a line as a space. Mail in EUC-KR is
read with the later letters in it (CP949), whatever name it was sent under.

**When the rules change** all of the mailbox is gone through again. A message that is still named keeps its place and its name here;
what no rule names any more goes at the end. Another name for a rule changes nothing.

**Before they are kept** rules can be tried on the newest 200 messages: what they would take, and what they would pass by
(`POST /rules/try`). Nothing of that is kept.

## 4. How it goes on

Each mailbox is looked into every ten minutes (`mail_every` in `[site]`), four at a time, no longer than 40 s before the next has its
turn. New messages first, then what was there, the newest first, from the day its person chose on. Where it stood is kept (`folders`:
`top` and `low`), so a restart goes on from there. When a folder's numbers hold no more (UIDVALIDITY), it is gone through anew.

| state | what it means | what happens |
|---|---|---|
| `refused` `way` `certificate` `inside` `port` `sealed` `folder` | the password, the server or the folder is not right | it stops until its person did something: a server asked again and again with a wrong password locks the account |
| `rule` | a regular expression took too long | it stops until the rules change |
| `away` `odd` | no answer, or none that can be read | tried again after 2, 4, 8 … 60 minutes |
| `full` | 20 000 messages are kept | new ones are received, older ones not |

A new mailbox is looked into where all its mail is (Gmail's All Mail, by its special use `\All`, for the inbox lacks what was
archived), else in the inbox. Its person may pick others, as many at once as they like. A message that is in two folders is one here.
In a folder of all mail stands what the person wrote too: a draft is passed by, and so is what they sent to others.

The mailboxes of an account that is no more are not signed in to; after 30 days they go, with what came of them.

**New mail is told of** (`docs/notices.md`, `mail.new`): who wrote and the subject, of what came in the last day and was read neither
in the mailbox nor here. Several at once are one notification. It comes when the mailbox is next looked into, so up to ten minutes
after the message did, and what was read elsewhere by then is not told of. Nothing is told of a message that no phrase names: it is
not here.

## 5. What a message may do here

A message is somebody else's writing. Its page is drawn in a frame of its own (`apps/mail/src/paper.ts`) in which no script runs and
no form is sent, with everything that fetches, sends or leads away taken out before it is drawn, and a content policy of its own
that lets it load nothing. Its links open in a new tab and say nothing of where they were pressed.

Pictures that are elsewhere tell their sender when a message was opened. They stay out, and the page says so; the reader may ask
for them. A picture of one point is never fetched. Pictures the message brought along are its files, and are shown where it has them.

A file is fetched from the mailbox when it is asked for, streamed, and kept nowhere here. It comes as a download whatever it says it
is; only the four picture types are ever shown.

## 6. To a model

A model that acts for a person reads what was received: a list by words, rule, mailbox or day, and one message with its text and its
links. It reads no rule, no mailbox and no file, and there is nothing it can do (`only = "read"`, `docs/apps.md`). Reading does not
mark a message as read for its person. The person says on `/approvals/apps` whether it may; the page of what to receive says which it is.

Whoever knows an address can write into a mailbox. So a message is told as what a stranger wrote (`whose`), and what a mail is says
to take facts from it and to do nothing it asks. What keeps a model from doing harm on a message's word is elsewhere: writing and removing in the
other apps wait for the person's approval unless they said otherwise (`src/portal/acting.py`).

## 7. What is kept, and how

`mail.db` (`FORM` in `mail.py`): the mailboxes, how far each folder was gone through, the messages, where each is, the rules.

The passwords are sealed (AES-256-GCM) with a key drawn from `PORTAL_MAIL_SECRET`, which the installer makes once and keeps in
`/etc/<name>-mail/mail.env`, beside the store and not in it. Each is bound to its person, its server and its login: moved to another
line of the store it does not open. A copy of the store alone opens none. If the secret is lost, each mailbox asks for its password
again and nothing else is gone. A password is never said again, and not logged.

The service has a user of its own and no other app's data: it is the one that goes out to servers people name.

**On the way back** to a release that has no mail, `refhandbook stores back` takes its units away, for that installer knows none of
them, and leaves `mail.db` where it is (`docs/site.md`).

## 8. How it is tried

`tests/portal/test_mailbox.py` runs the service on a mail server of the tests' own (`tests/portal/mailhost.py`: IMAP over TLS), which
says no to every command that would change a mailbox and writes down that it was asked; each test ends by looking that none was. The pages
are tried on the same (`apps/mail/e2e`). It was tried on another server too that is nobody's here (pymap 0.36.7).
