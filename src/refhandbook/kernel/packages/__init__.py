"""Packages: vocabularies and rules installed into a kernel graph (sealed; the user's to change).

work carries the statement types and the rules (runtime.upgrade_packages keeps it current); the VOCABULARIES
only define types, and each is installed when its own digest changes, before the rules that name its types."""

from . import entry, handbook, work

VOCABULARIES = (handbook, entry)

__all__ = ["VOCABULARIES", "entry", "handbook", "work"]
