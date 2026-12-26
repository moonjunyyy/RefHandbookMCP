# A version to release
WHEN: changes are to go out to those who use them, under a new version
KEYS: release; bump the version; version number; changelog; release notes; semver; tag; 버전; 판올림; 새 버전; 변경 내역; 릴리스; 배포 공지; 업데이트 안내
GOAL: a number that says what kind of change it is, a list for those who use it, and a way back
TAGS: skill code
SOURCE: Semantic Versioning 2.0.0 (CC BY 3.0) and Keep a Changelog 1.1.0 (MIT), reworded.

1. List what changed: `git log <last tag>..HEAD`, and the diff of what users touch.
2. Number: something of theirs breaks → major; something new, nothing breaks → minor; only repairs → patch. Below 1.0.0 anything may change.
3. Find every place that says the version (search for the old number) and change them in one commit.
4. Change list: newest first, grouped as added, changed, deprecated, removed, fixed, security; a line each, for those who use the thing and not for those who build it.
5. Notice: what is different for them, what they have to do, what to do if it goes wrong. No file or branch names.
6. Install from exactly what will be shipped, in a clean place, and use it once.
7. Write how to go back. Publishing is the user's act.
