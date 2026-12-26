# Sandbox policy, layers, what may execute
KIND: reference
WHEN: a command or package is missing in a sandbox, or a built file will not run
KEYS: sandbox policy; missing command; layer; unit; image; container; noexec; exec_work; 정책; 이미지; 컨테이너; 명령이 없다

- A policy is what a sandbox is, a container: shell and files take its name (`container`), a script names one in its spec. cap(kind="policy") lists those in force; action "show" says what one holds.
- It stands on an image (sys:<name>): every command the image holds runs, its network is its own (out by egress only), and with exec_work its whole root is writable until the run ends. dpkg fails there on a package with files of another user than root.
- What is missing comes in a unit of function (kind `layer`): a build script run as root in a container that reaches where it downloads from, kept as a folder. One subject a unit, under /opt/<name>, on the PATH through `env`. A policy picks units by name@build, in no order: two that hold one path differently go together only when one is among the other's `parents`.
- A unit stands on the image it was built on, and on no other. Moving a policy's pin to a newer build is a new policy version.
- image "host" is what policies were before the server had an image: it works, and nothing new stands on it.
- Everything written is noexec, /work included, unless the policy has exec_work: then what is built there runs too.
- A version that widens a grant (more commands, the network, a mount) waits for the user's approval. Never ask the user to approve a run.
