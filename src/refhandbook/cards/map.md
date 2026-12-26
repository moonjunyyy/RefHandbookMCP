# A topic's map
WHEN: entering a question, or its decomposition changed
KEYS: map; decompose; sub-question; what do we need to know; 지도; 분해; 하위 질문
GOAL: the topic's map names the knowledge the current move needs, and where each piece stands

1. Decompose the question until each sub-question names the knowledge it needs; stop at the grain the current move needs.
2. Type each piece: definition, result, method, data, prior work.
3. Each piece is found, "not found", or a gap: after search the knowledge does not seem to exist, which makes it a candidate contribution, not a search failure.
4. Write the map whole with set(<topic>, "map", …): it replaces the old one, and it points at nodes by their short names instead of repeating them.
5. IF pieces are missing: they are looked for together, beside the move; it waits only for one it cannot go on without >> sys-search
