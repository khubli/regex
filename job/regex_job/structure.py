"""The plain-text shape of an entry's What changed and System impact.

Entries are stored as plain text, so they read well in TOML, in the MCP server's answers and in a
diff. A few line conventions give a long summary its structure; the app renders them
(app/src/structure.ts follows the same rules, and samples/structure/cases.json holds the cases both
are tested against):

    A lead line: the change in one or two sentences.

    Alerts:
    - An instant SMS only above ₹500 (76D).
    - An email for every transaction (76E).

    Key numbers:
    | What | Before | Now |
    | --- | --- | --- |
    | Report a third-party breach | 3 working days | 5 calendar days (76M) |

- A blank line ends a block.
- A line starting "- " is a point of a list. In System impact the page shows the points as a checklist.
- A line starting "|" is a row of a table; the first row is the header, and a row of dashes is skipped.
  Write one under the header anyway, so the text is a Markdown table wherever it is shown (MCP answers).
- A short line ending ":" (at most six words) is a subheading.
- Any other run of lines is a paragraph. The first block, when it is a paragraph, is the lead.

An entry written before these conventions is one or two paragraphs, and shows as before.
"""
import re

HEADING_WORDS = 6
HEADING_CHARS = 48
_SEPARATOR = re.compile(r"^:?-{2,}:?$")


def _cells(line: str) -> list:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def is_heading(line: str) -> bool:
    s = line.strip()
    return (s.endswith(":") and len(s) <= HEADING_CHARS and len(s.split()) <= HEADING_WORDS
            and not s.startswith(("- ", "|")) and len(s) > 1)


def parse(text: str) -> list:
    """Blocks: {"kind": "p", "text"}, {"kind": "h", "text"}, {"kind": "ul", "items"}, {"kind": "table", "head", "rows"}."""
    blocks, cur = [], None

    def close():
        nonlocal cur
        if cur is not None:
            blocks.append(cur)
        cur = None

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            close()
        elif line.startswith("- ") or line == "-":
            if cur is None or cur["kind"] != "ul":
                close()
                cur = {"kind": "ul", "items": []}
            cur["items"].append(line[2:].strip())
        elif line.startswith("|"):
            cells = _cells(line)
            if cur is None or cur["kind"] != "table":
                close()
                cur = {"kind": "table", "head": cells, "rows": []}
            elif not all(_SEPARATOR.match(c) for c in cells):
                cur["rows"].append(cells)
        elif is_heading(line):
            close()
            blocks.append({"kind": "h", "text": line[:-1].strip()})
        elif cur is not None and cur["kind"] == "p":
            cur["text"] += "\n" + line
        else:
            close()
            cur = {"kind": "p", "text": line}
    close()
    return blocks


def problems(text: str) -> list:
    """What breaks the conventions: tables with rows of another width, empty points, a subheading with nothing under it."""
    out = []
    blocks = parse(text)
    for i, b in enumerate(blocks):
        if b["kind"] == "table":
            width = len(b["head"])
            for n, row in enumerate(b["rows"], 1):
                if len(row) != width:
                    out.append("table row %d has %d cells, its header %d" % (n, len(row), width))
            if not b["rows"]:
                out.append("a table has a header and no rows")
        elif b["kind"] == "ul" and any(not item for item in b["items"]):
            out.append("a list has an empty point")
        elif b["kind"] == "h" and (i + 1 == len(blocks) or blocks[i + 1]["kind"] == "h"):
            out.append("subheading %r has nothing under it" % b["text"])
    return out


def words(text: str) -> int:
    return len(re.findall(r"\w+", text or ""))


# ---- writing the shape from a structured draft

def _one_line(s: str) -> str:
    return " ".join((s or "").split())


def _cell(s) -> str:
    return _one_line(s).replace("|", "/") if s else "none"


def compose(lead: str, themes=(), key_numbers=()) -> str:
    """What changed from its parts: a lead, themed points, and a Key numbers table of before and now."""
    parts = [_one_line(lead)]
    for t in themes:
        points = "\n".join("- " + _one_line(p) for p in t["points"] if _one_line(p))
        if not points:
            continue
        head = _one_line(t.get("heading") or "").rstrip(":")
        parts.append(("%s:\n" % head if head else "") + points)
    if key_numbers:
        rows = ["| What | Before | Now |", "| --- | --- | --- |"] + ["| %s | %s | %s |" % (_cell(k["what"]), _cell(k.get("before")), _cell(k["now"]))
                                            for k in key_numbers]
        parts.append("Key numbers:\n" + "\n".join(rows))
    return "\n\n".join(p for p in parts if p)


def checklist(steps) -> str:
    """System impact from its steps: one point each."""
    return "\n".join("- " + _one_line(s) for s in steps if _one_line(s))
