# A format or an interface changed while in use
WHEN: stored data, a schema, a protocol or a public interface has to change while something keeps using it
KEYS: migration; schema change; no downtime; backward compatible; deprecate; stored data; new format; 마이그레이션; 스키마를 바꿔야; 서비스는 계속 돌아야; 무중단; 이행; 하위 호환
GOAL: at every moment both the old and the new users are served, and each step can be taken back
SOURCE: Parallel Change (D. Sato, martinfowler.com), reworded.

1. Expand: add the new beside the old. What writes, writes both; what reads, accepts both. Remove nothing. Release this alone.
2. Back up, and open the backup once: one never opened is not known to be one.
3. Migrate what is stored in batches that may be run again with the same result. Count before and after, and compare a sample field by field.
4. A record that cannot be moved is set aside with its reason. It never stops the service from opening.
5. Move the readers one at a time. Log each use of the old, so that its end is seen and not supposed.
6. Contract: remove the old when its uses have been zero over a full cycle of use. This step cannot be undone: it is the user's to release.
