# Rule language
KIND: reference
WHEN: writing or reading a kernel rule
KEYS: rule language; datalog; rule body; predicate; 규칙 언어

A body is Datalog: `name(Head…) :- atom, atom.`; the rule's name is its head predicate. Atoms: node(Id, Type, State), edge(Src, Type, Dst), attr(Id, Key, V), origin(Id, O), author(Id, A), class(Id, Class), tclass(Type, Class), not …, match(E, "regex"). Self is what is judged: a topic (applies_to entry: check, obligation) or a session (close).
The work package derives: w_row(E, X, Name, Type) a statement X of topic E; w_model(X); w_rests(X, D); w_target(X, D, Name); w_knows(E, X, Name) a statement in use that can be a basis; w_s_topic(S, E).
State classes: live, invalidating, finished, not_basis, withdrawn, rejudge, k_live, u_open. Severity: block, warn, info. The grammar is the docstring of kernel/rules.py.
