# A change to code that others rely on
WHEN: an existing function, module, setting or command is to change, and something else calls or reads it
KEYS: refactor; rename; signature; callers; breaking; modify existing code; 리팩터링; 인자를 바꾸고 싶다; 시그니처; 쓰는 데가 많다; 고쳐 줘; 구조 변경
GOAL: what was asked changes, nothing else does, and every reader is changed in the same build
TAGS: skill code
SOURCE: Google Engineering Practices, Small CLs (CC BY 3.0), reworded.

* The design that stands there is its author's. A replacement or a removal that was not asked for is put to them first.
1. List every reader: the name, its string forms (settings, routes, SQL, documents), its dynamic uses. Each is changed in this build or named as unaffected, with the reason.
2. Pin what it does now: find the tests that reach the place (the repository's own tool for it, else those that import what changes) and run those, not all of them; where none covers it, write one that records today's output before touching it.
3. IF old and new cannot both hold for those who use it (a stored format, a public interface): it goes in three steps >> sys-migrate
4. Move or rename in one change, alter behavior in another. A change is one thing with its tests, small enough to be read whole.
5. Run the pinned tests after each, and no others. A difference nobody asked for is a fault of the change.
6. Hand it over by what it does, what it leaves alone, and what was run.
