# Capability records: keeping them current
KIND: reference
WHEN: a record's review comes due, or a review deprecated one of yours
KEYS: capability records; TTL; deprecated record; review due; 기록 갱신; 만료

- Every record (script, alias, layer, policy, egress, rule, card) has a TTL. When it passes the record is reviewed: one whose check passes renews itself, one that fails is deprecated with the reason.
- A deprecated record still works and warns; it retires after its grace, keeping its history.
- When a review deprecates one of yours: fix it (update) or retire it (remove). restore brings a retired one back.
- A tool result that begins DEPRECATED names its replacement: use the replacement from that call on.
