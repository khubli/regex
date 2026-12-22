"""What a parser returns: a document split into numbered units."""
from dataclasses import dataclass, field


@dataclass
class Footnote:
    mark: str
    text: str


@dataclass
class Unit:
    """One numbered paragraph, clause, schedule item or annexure.

    text holds the main text and any unnumbered continuations (provisos, notes,
    body paragraphs under a title line), one per line. Tables and the
    regulator's own footnotes are kept apart from it but belong to the unit.
    """
    id: str
    parent: str | None
    level: int
    text: str = ""
    heading: str | None = None          # chapter, part or section the unit sits under
    marker: str = ""                    # the marker as printed, "" if there was none
    marker_source: str = "printed"      # printed | position | implied
    tables: list = field(default_factory=list)      # each table: list of rows, each row: list of cells
    footnotes: list = field(default_factory=list)   # Footnote
    page: int | None = None

    def add_line(self, line: str) -> None:
        self.text = line if not self.text else self.text + "\n" + line


@dataclass
class ParsedDocument:
    source: str                         # rbi | npci | sebi | fiu-ind
    number: str | None = None
    title: str | None = None
    issued: str | None = None           # ISO date
    version_label: str | None = None
    units: list = field(default_factory=list)
    headings: list = field(default_factory=list)
    preamble: list = field(default_factory=list)    # text before the first unit
    excluded: list = field(default_factory=list)    # (reason, text) dropped by rule
    endnotes: list = field(default_factory=list)    # (unit id or None, text): amendment history, not part of any unit
    contents: dict = field(default_factory=dict)    # id -> (title, page) from the document's own contents pages
    notes: list = field(default_factory=list)       # things the parser was unsure about
    stats: dict = field(default_factory=dict)

    def unit(self, uid: str):
        for u in self.units:
            if u.id == uid:
                return u
        return None
