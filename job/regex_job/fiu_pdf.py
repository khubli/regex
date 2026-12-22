"""Parse the PML (Maintenance of Records) Rules, 2005, as FIU-IND publishes them, into numbered paragraphs.

FIU-IND keeps the Rules on its site twice: a web page typed by hand, with slips in it, and a PDF of the
consolidated text with the amendments worked in. The PDF is the one read here (looked at on 22 Dec 2026):

- the gazette notification's opening (its number, "G.S.R.444(E)", and "New Delhi, dated the 1st July, 2005"),
  which is the preamble;
- rules with their title on the number's line, "2. Definitions.\u2014(1) In these rules ...", or centred on
  lines of their own; an inserted rule is "3A." or "9-A.";
- sub-rules "(1)", inserted ones "(1-A)" or "(9A)", then clauses "(a)", "(A)" or "(i)", inserted ones "(aa)",
  "(BA)", "(ia)" or "(iii-a)";
- "Provided ..." and "Explanation ..." paragraphs, and lists inside a clause;
- square brackets round amended text, opened and closed unevenly, and "[* * *]" where text was omitted;
- an annexure of lettered steps, "A." to "M.", and a line of asterisks at the end.

Ids: rules "9", "9A"; sub-rules "9(1)", "9(1A)"; clauses "9(1A)(a)"; the annexure "Annexure-1" and its steps
"Annexure-1(A)". The hyphen printed in "(1-A)" is left out of the id and kept in the marker. A list inside a
clause stays in the clause, one item per line.

A marker counts only when it is the next one of its list and stands where the list stands on the page: a
clause's own list is set further in than the clause. So a wrapped line that opens with "(1) of Section 11-A"
is never read as a sub-rule. A proviso or explanation belongs to the clause when it is set no further left
than the clause, and to the sub-rule otherwise. One clause of the definitions is printed after the sub-rule
that follows them; it goes back to its list, since its letter is the list's next.
"""
import datetime
import re

import pdfplumber

from .checks import ROMAN
from .model import ParsedDocument, Unit
from .normalise import key, squash

OPEN = r"^[\[\s]*"
RE_RULE = re.compile(OPEN + r"(\d{1,2})(?:-?([A-Z]))?\.\s+(?=[A-Z])")
RE_SUB = re.compile(OPEN + r"\((\d{1,2})(?:-?([A-Z]))?\)\s*(?=\S)")
RE_CLAUSE = re.compile(OPEN + r"[\[(]([a-z]{1,4}|[A-Z]{1,2}|[ivx]+-[a-z])[\])]+\s+(?!of\b)(?=\S)")
RE_STEP = re.compile(OPEN + r"([A-Z])\.\s+(?=[A-Z])")
RE_INLINE_CLAUSE = re.compile(r"(?<=[\u2014\u2013:-])\s*(\((?:a|i|A)\)\s)")
RE_ANNEXURE = re.compile(r"^ANNEXURE\s*[-\u2013]?\s*(\d{1,2})$", re.I)
RE_ASIDE = re.compile(OPEN + r"(?:Provided\b|Explanation\b|\* \* \*\]?$)")
RE_LISTED = re.compile(OPEN + r"(?:[\[(](?:[a-z]{1,4}|[A-Z]{1,2})[\])]+|\d{1,2}\.)\s+(?!of\b)")     # an item of a list inside a clause
RE_LEADS = re.compile(r"[-\u2014\u2013:]$")           # a line that leads into a list
RE_NUMBER = re.compile(r"\bG\.\s?S\.\s?R\.\s?(\d{1,4})\s?\(E\)")
RE_DATED = re.compile(r"\bdated the (\d{1,2})(?:st|nd|rd|th)? ([A-Z][a-z]+),? (\d{4})")
RE_TITLE = re.compile(r"may be called (?:the )?(.+?\d{4})\.")
RE_TITLE_END = re.compile(r"\.\s?[\u2014\u2013]\s*|\.$|[\u2014\u2013]$")
RE_END = re.compile(r"^\*{5,}$")
CLAUSE_LEFT, CLAUSE_RIGHT = 100, 148        # a clause's marker starts between these; a list inside it, further in
SMALL = 0.75                                # of the body size: a stray raised character


def _lines(path):
    """(page, x0, text) of every line, without the raised characters."""
    out, dropped = [], []
    with pdfplumber.open(path) as pdf:
        sizes = {}
        for page in pdf.pages:
            for c in page.chars:
                if c["text"].strip():
                    sizes[round(c["size"], 1)] = sizes.get(round(c["size"], 1), 0) + 1
        if not sizes:
            raise ValueError("no text in the PDF: scanned or empty")
        body = max(sizes, key=sizes.get)
        for number, page in enumerate(pdf.pages, 1):
            small = [c for c in page.chars if c["size"] < body * SMALL and c["text"].strip()]
            dropped += [c["text"] for c in small]
            kept = page.filter(lambda o: o["object_type"] != "char" or o["size"] >= body * SMALL)
            for ln in kept.extract_text_lines(return_chars=False):
                text = squash(ln["text"])
                if text:
                    out.append((number, ln["x0"], text))
    return out, dropped


def _follows(last, mark):
    """Whether mark is the next of a list whose last marker is last (None: the list has not started)."""
    if last is None:
        return mark in ("a", "A", "i")
    if last in ROMAN or re.sub(r"[a-z]$", "", last) in ROMAN and last != "a":
        base = last if last in ROMAN else last[:-1]
        if mark in ROMAN and ROMAN.index(mark) == ROMAN.index(base) + 1:
            return True
        if len(mark) > 1 and mark not in ROMAN and mark[:-1] == base and (last == base or mark[-1] > last[-1]):
            return True
        if len(base) > 1 or base == "i":            # "v" and "x" can also be letters; "i" opens a roman list
            return False
    if last[0].isupper() != mark[0].isupper():
        return False
    if len(mark) == 1:
        return ord(mark) == ord(last[0]) + 1
    return mark[0] == last[0] and mark != last


class _Parser:
    def __init__(self):
        self.doc = ParsedDocument(source="fiu-ind")
        self.rule = self.sub = self.clause = None
        self.lists = {}             # unit id -> [last marker, letters or roman, closed]
        self.annex = None
        self.previous = None        # the sub-rule before this one
        self.captured = []

    # ---- units

    def add(self, uid, parent, level, marker, page, x, heading=None):
        u = Unit(id=uid, parent=parent.id if parent else None, level=level, marker=marker.strip(),
                 heading=heading or (parent.heading if parent else None), page=page)
        u._x = x
        u._open = False             # whether the last line can take a wrapped one
        self.captured.append(marker)
        self.doc.units.append(u)
        return u

    def current(self):
        return self.clause or self.sub or self.rule

    def put(self, u, text, *, new=False):
        """Add a line to a unit, or join it to the line it wraps from."""
        if not text:
            return
        self.captured.append(text)
        if new or not u._open:
            u.add_line(text)
        else:
            glue = "" if re.search(r"\w-$", u.text) and text[:1].islower() else " "
            u.text += glue + text
        u._open = True

    # ---- lines

    def rule_line(self, m, page, x, text):
        uid = m.group(1) + (m.group(2) or "")
        self.rule = self.add(uid, None, 1, text[:m.end()], page, x)
        self.sub = self.clause = self.previous = None
        self.title = ""
        self.titling = True
        return text[m.end():]

    def take_title(self, text):
        """The rule's title, which ends at ".\u2014"; returns what follows it on the line."""
        end = RE_TITLE_END.search(text)
        piece = text[:end.end()] if end else text
        self.title = squash(self.title + " " + piece)
        self.captured.append(piece)
        if end is None:
            return ""
        self.titling = False
        name = re.sub(r"[.\u2014\u2013\s]+$", "", self.title)
        self.rule.text = name
        self.rule.heading = "Rule %s: %s" % (self.rule.id, name)
        self.rule._open = False
        return text[end.end():]

    def is_rule(self, m):
        n, letter = int(m.group(1)), m.group(2)
        if self.rule is None:
            return n == 1 and not letter
        last = re.match(r"(\d+)([A-Z]?)", self.rule.id)
        at, inserted = int(last.group(1)), last.group(2)
        return n == at + 1 and not letter or bool(letter) and n == at and letter > inserted

    def is_sub(self, m, x):
        if self.rule is None or x > CLAUSE_RIGHT:
            return False
        n, letter = int(m.group(1)), m.group(2)
        if self.sub is None:
            return n == 1 and not letter
        last = re.search(r"\((\d+)([A-Z]?)\)$", self.sub.id)
        at, inserted = int(last.group(1)), last.group(2)
        return n == at + 1 and not letter or bool(letter) and n == at and letter > inserted

    def is_clause(self, mark, x):
        if not CLAUSE_LEFT <= x <= CLAUSE_RIGHT or self.rule is None:
            return None
        holder = self.sub or self.rule
        state = self.lists.get(holder.id)
        if state is None and holder is self.sub and self.previous is not None and holder.text.endswith("."):
            before = self.lists.get(self.previous.id)
            if before and _follows(before[0], mark):
                return self.previous        # a clause printed after the sub-rule that follows its list
        if state and state[1]:
            return None
        last = state[0] if state else None
        if last == "h" and mark == "i" and RE_LEADS.search(self.clause.text):
            return None                     # "(i)" opening a list inside clause (h)
        return holder if _follows(last, mark) else None

    def line(self, page, x, text):
        m = RE_ANNEXURE.match(text)
        if m:
            self.annex = self.rule = self.add("Annexure-" + m.group(1), None, 1, text, page, x)
            self.sub = self.clause = None
            self.titling = False
            return
        if self.annex:
            m = RE_STEP.match(text)
            last = self.lists.get(self.annex.id, ["@"])[0]
            if m and ord(m.group(1)) == ord(last) + 1:
                self.lists[self.annex.id] = [m.group(1), False]
                self.clause = self.add("%s(%s)" % (self.annex.id, m.group(1)), self.annex, 2, text[:m.end()], page, x)
                self.put(self.clause, text[m.end():])
            elif self.clause is None:
                self.annex.heading = "Annexure %s: %s" % (self.annex.id.split("-")[1], text)
                self.put(self.annex, text)
            else:
                self.put(self.clause, text, new=bool(RE_LISTED.match(text)))
            return
        m = RE_RULE.match(text)
        if m and self.is_rule(m):
            text, x = self.rule_line(m, page, x, text), 0
        if self.rule is None:
            self.doc.preamble.append(text)
            self.captured.append(text)
            return
        if self.titling:
            text = self.take_title(text)
            x = 0
        elif not self.rule._open and self.sub is None and re.match(r"^[\u2014\u2013]", text):
            self.captured.append(text[:1])        # the dash after a title centred on its own line
            text = text[1:].strip()
        if not text:
            return
        m = RE_SUB.match(text)
        if m and self.is_sub(m, x):
            self.previous = self.sub
            uid = "%s(%s%s)" % (self.rule.id, m.group(1), m.group(2) or "")
            self.sub = self.add(uid, self.rule, 2, text[:m.end()], page, x)
            self.clause = None
            text = text[m.end():]
            x = max(x, self.sub._x, CLAUSE_LEFT)
        m = RE_CLAUSE.match(text)
        mark = m.group(1).replace("-", "") if m else None
        holder = self.is_clause(mark, x) if m else None
        if holder:
            self.lists[holder.id] = [mark, False]
            u = self.add("%s(%s)" % (holder.id, mark), holder, holder.level + 1, text[:m.end()], page, x)
            if holder is self.previous:         # put back at the end of its list
                self.doc.units.remove(u)
                at = max(i for i, v in enumerate(self.doc.units) if v.id == holder.id or v.parent == holder.id)
                self.doc.units.insert(at + 1, u)
                self.doc.notes.append("clause %s is printed after sub-rule %s" % (u.id, self.sub.id))
            self.clause = u
            self.put(u, text[m.end():])
            return
        m = RE_INLINE_CLAUSE.search(text) if self.sub and not self.clause and self.sub.id not in self.lists else None
        if m:                                   # "... to the reporting entity,\u2014 (a) the ...": two lines
            self.put(self.sub, text[:m.start()])
            self.line(page, CLAUSE_LEFT + 39, text[m.start():].strip())
            return
        aside = bool(RE_ASIDE.match(text))
        if aside and self.clause and x < self.clause._x - 5:
            holder = self.sub or self.rule      # set further left than the clause: the sub-rule's own
            self.clause = None
            if holder.id in self.lists:
                self.lists[holder.id][1] = True
        u = self.current()
        listed = RE_LISTED.match(text) and (x > u._x + 8 or RE_LEADS.search(u.text))
        self.put(u, text, new=aside or bool(listed))


def _date(text):
    m = RE_DATED.search(text)
    if not m:
        return None
    try:
        return datetime.datetime.strptime(" ".join(m.groups()), "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def parse(path) -> ParsedDocument:
    p = _Parser()
    doc = p.doc
    lines, dropped = _lines(path)
    source = 0
    for page, x, text in lines:
        source += len(key(text))
        if RE_END.match(text):
            continue
        p.line(page, x, text)
    head = " ".join(doc.preamble)
    m = RE_NUMBER.search(head)
    doc.number = "G.S.R. %s(E)" % m.group(1) if m else None
    doc.issued = _date(head)
    first = doc.unit("1(1)")
    m = RE_TITLE.search(first.text) if first else None
    doc.title = squash(re.sub(r"[\[\]]", "", m.group(1))) if m else None
    if dropped:
        doc.excluded.append(["raised characters", "".join(dropped)])
    doc.stats.update(source_key_chars=source, captured_key_chars=sum(len(key(t)) for t in p.captured))
    return doc
