# Sandbox policy, layers, what may execute
KIND: reference
WHEN: a command or package is missing in a sandbox, or a built file will not run
KEYS: sandbox policy; missing command; layer; image; container; noexec; exec_work; 정책; 이미지; 컨테이너; 명령이 없다

- A policy is what a sandbox is; a script names one in its spec. cap(kind="policy") lists those in force; action "show" says what one holds.
- default: a small command set, a shell and Python; no network. dev: the administrator's development set (the scientific stack, Node, Rust, the egress they granted).
- image sys:<name>: the sandbox is a container of it. Every command it holds runs, its network is its own (out by egress only), and with exec_work its whole root is writable until the run ends. What is to stay goes into a layer. dpkg fails there on a package with files of another user than root.
- A layer stands on the base (image or host) it was built on, and on no other.
- Layers stack software on the base: the server's are sys:<name>; your own is a build script run as root in a sandbox of a policy you hold (cap(kind="layer")). A policy pins a layer build (name@N); moving the pin is a new policy version.
- Everything written is noexec, /work included, unless the policy has exec_work: then what is built there runs too.
- A version that widens a grant (more commands, the network, a mount) waits for the user's approval. Never ask the user to approve a run.
