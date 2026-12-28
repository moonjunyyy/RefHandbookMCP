# Documents: source, deliverable, working
WHEN: a file is relied on, written for the user, or kept as the model's own
KEYS: document; write up; report file; source file; 문서; 정리 문서; 원본
GOAL: the user's originals are untouched, and a deliverable says what the topic says now
TAGS: skill words

* Never append a correction to a document: rewrite the section whole.
1. Add each document once (type document) with its state as its role: source (the user's original, read only), deliverable (written for the user), working (the model's own, never handed over as the deliverable).
2. Before relying on a source, compare it with the original. If it changed, say so, restore it, and move the edit to a working copy.
3. IF it states facts from outside: each is read at its source, the searches sent together, while the rest is written >> sys-search
4. To change a deliverable: list the sections the changed nodes touch, then rewrite each whole from the nodes as they are now. Leave the other sections as they were.
5. State the current result; never the old wording with a correction after it. Follow the reader rules (lookup "reader rules").
6. When the text matches the topic: set(document, "synced", <note>). The topic lists the document again once its nodes change.
