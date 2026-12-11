# Sandbox network: egress
KIND: reference
WHEN: a job needs the network, or reports "egress refused"
KEYS: sandbox network; egress refused; proxy; pip install fails; 네트워크; 외부 접속

- A sandbox has no network of its own. A policy's egress profiles (cap(kind="egress"): pypi, npm, crates, github, huggingface, arxiv …) open one way out: an HTTPS proxy the job's environment already names, so pip, uv, npm, cargo, git and curl work unchanged, to those hosts only.
- "egress refused: <host> is in none of this policy's egress profiles": use a policy that has the profile, or propose one (cap(kind="egress", action="add"), or update a policy of yours with it). A proposal that widens a grant waits for the user's approval.
- A tunnel must speak TLS to the very host it asked for. Never try to reach around the proxy.
