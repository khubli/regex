"""Text comparison and hashing.

The same paragraph differs in spacing and punctuation between two pages of the
same regulator, so text is compared on lower-case letters and digits only.
The stored text keeps its punctuation; only the key ignores it.
"""
import hashlib
import re

_NOT_KEY = re.compile(r"[\W_]+", re.UNICODE)


def squash(s: str) -> str:
    """Collapse whitespace, including non-breaking spaces."""
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def key(s: str) -> str:
    return _NOT_KEY.sub("", s).lower()


def unit_key(unit) -> str:
    cells = " ".join(c for t in unit.tables for row in t for c in row)
    notes = " ".join(f.text for f in unit.footnotes)
    return "|".join((key(unit.text), key(cells), key(notes)))


def unit_hash(unit) -> str:
    return hashlib.sha256(unit_key(unit).encode()).hexdigest()


def document_hash(units) -> str:
    h = hashlib.sha256()
    for u in units:
        h.update(u.id.encode() + b"\x00" + unit_hash(u).encode() + b"\n")
    return h.hexdigest()
