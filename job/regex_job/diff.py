"""Compare two versions of a document by paragraph id.

No model is involved: where the regulator publishes its own updated version,
the difference between two versions is the exact set of paragraphs that changed.
"""
from dataclasses import dataclass

from .normalise import key, unit_key


@dataclass(frozen=True)
class ParagraphChange:
    id: str
    operation: str      # substitute | insert | delete
    scope: str          # paragraph | footnote


def _scope(old, new) -> str:
    """footnote when only the regulator's footnotes differ, else paragraph."""
    cells = lambda u: key(" ".join(c for t in u.tables for row in t for c in row))
    same_body = key(old.text) == key(new.text) and cells(old) == cells(new)
    return "footnote" if same_body else "paragraph"


def diff(old_units, new_units) -> list:
    """Changes that turn old_units into new_units, in the new document's order; deletions last."""
    old = {u.id: u for u in old_units}
    out, seen = [], set()
    for u in new_units:
        seen.add(u.id)
        if u.id not in old:
            out.append(ParagraphChange(u.id, "insert", "paragraph"))
        elif unit_key(old[u.id]) != unit_key(u):
            out.append(ParagraphChange(u.id, "substitute", _scope(old[u.id], u)))
    out.extend(ParagraphChange(u.id, "delete", "paragraph") for u in old_units if u.id not in seen)
    return out
