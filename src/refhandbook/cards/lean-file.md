# Compile one Lean file by its own project's toolchain
WHEN: one Lean file (attached, or outside a repository) is to be checked or fixed, and what counts is whether it stands in its own project's version of Lean and Mathlib
KEYS: Lean; Mathlib; lean-toolchain; LEAN_PATH; olean; does it compile; sorry; 린; 첨부 lean; 컴파일 되는지; 증명 확인; 도구체인
GOAL: the verdict is of that toolchain, with the log and the axioms it rests on
TAGS: skill math

* Keep the original as it came, with its sha256; work on a copy under /work.
1. Read the project's lean-toolchain and, in lake-manifest.json, its Mathlib commit. A verdict of another version is no verdict of this one: say which it is.
2. Take that binary: a unit of the container that has the version, or lean-<version>-linux.tar.zst of the release on GitHub, unpacked under /work.
3. LEAN_PATH is each package's .lake/build/lib/lean, joined by colons. Run `lean FILE`, not lake, in a tree the user works in: lake writes there. Options only if its lakefile sets leanOptions.
! `import Mathlib` whole takes over a minute to load: import the modules needed, and start it with wait=0.
4. A file that imports others of its project: compile those first, `lean -o build/<Module>.olean`, with build at the front of LEAN_PATH.
5. Fix only the lines with errors. Definitions and statements stay as they are; a changed statement is another theorem, and is the user's to change.
6. `#print axioms <theorem>` on a copy: propext, Classical.choice and Quot.sound only, no sorryAx.
7. Write back only if the file still has the sha256 it had when it was read.
