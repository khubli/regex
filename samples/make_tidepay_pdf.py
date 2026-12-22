"""Generate tidepay-consolidated-circular.pdf: an invented consolidated circular.

Everything in it is made up ("Harbour Payments Council", "Tidepay"). It copies the
shape of a payment operator's consolidated circular so the PDF parser meets the same
cases. Lines are placed by hand, not wrapped, so the output is the same every run.

The PDF itself is not committed (this repo ignores every *.pdf, so that no
regulator file can be added by accident). The tests build it into a temporary
folder; to look at it yourself:

    python make_tidepay_pdf.py            # writes it next to this script

It also writes tidelink-consolidated-circular.pdf, a second invented circular with the
misprints and table shapes such documents have: see build_tidelink.
"""
import pathlib

from reportlab.lib import colors
from reportlab.pdfgen import canvas

W, H = 595.2, 841.6
LEFT, RIGHT = 56, 540
BODY, SMALL, TINY = 11, 8.5, 6.5
LEAD = 15
HEADER = "HPC / TIDE / CC / 01"
NAME = "tidepay-consolidated-circular.pdf"
TIDELINK = "tidelink-consolidated-circular.pdf"


class Maker:
    def __init__(self, toc_pages, out, header=HEADER):
        self.header = header
        self.c = canvas.Canvas(str(out), pagesize=(W, H), invariant=1)
        self.c.setTitle("Tidepay Consolidated Circular (invented sample)")
        self.page = 0
        self.toc_pages = toc_pages          # heading -> page, from the first pass
        self.found = {}
        self.new_page()

    def new_page(self):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.c.setFont("Helvetica", 8)
        self.c.drawString(LEFT, H - 40, self.header)
        self.c.setFont("Helvetica", SMALL)
        self.c.drawString(LEFT, 36, "Copyright ©2026 Harbour Payments Council. All rights reserved.")
        self.c.drawRightString(RIGHT, 36, "Page | %d" % self.page)
        self.y = H - 80

    def text(self, s, x=LEFT, size=BODY, bold=False):
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(x, self.y, s)
        self.y -= LEAD

    def gap(self, n=10):
        self.y -= n

    def heading(self, s, key=None):
        self.gap(6)
        self.found[key or s] = self.page
        self.text(s, bold=True)

    def clause(self, number, lines, indent=44):
        """A numbered clause: the number, then hand-wrapped lines."""
        self.gap(10)
        self.c.setFont("Helvetica", BODY)
        self.c.drawString(LEFT, self.y, number)
        for line in lines:
            self.text(line, x=LEFT + indent)

    def para(self, lines, x=LEFT):
        self.gap(10)
        for line in lines:
            self.text(line, x=x)

    def marked_line(self, number, before, mark, after, indent=44):
        """A clause line with a raised footnote marker in the middle."""
        self.gap(10)
        c = self.c
        c.setFont("Helvetica", BODY)
        c.drawString(LEFT, self.y, number)
        x = LEFT + indent
        c.drawString(x, self.y, before)
        x += c.stringWidth(before, "Helvetica", BODY)
        c.setFont("Helvetica", TINY)
        c.drawString(x, self.y + 4.5, mark)
        x += c.stringWidth(mark, "Helvetica", TINY)
        c.setFont("Helvetica", BODY)
        c.drawString(x, self.y, after)
        self.y -= LEAD

    def footnote(self, mark, lines, size=SMALL):
        c = self.c
        y = 36 + 12 * len(lines) + 4
        c.line(LEFT, y + 12, LEFT + 140, y + 12)
        c.setFont("Helvetica", TINY)
        c.drawString(LEFT, y + 3, mark)
        for i, line in enumerate(lines):
            c.setFont("Helvetica", size)
            c.drawString(LEFT + (6 if i == 0 else 0), y, line)
            y -= 12

    def table(self, widths, rows, header=True, shaded=False, open_top=False, framed=None):
        """rows: list of rows; each cell is a list of lines. Draws a ruled grid.

        open_top leaves out the line above the first row; framed is a (row, column) whose cell gets a small
        two-line grid of its own inside it."""
        c = self.c
        self.gap(6)
        top = self.y + LEAD - 3
        y = top
        xs = [LEFT]
        for w in widths:
            xs.append(xs[-1] + w)
        ys = [y]
        for r, row in enumerate(rows):
            height = 14 * max(len(cell) for cell in row) + 8
            if shaded and header and r == 0:
                # a shaded header drawn as inset boxes, as word processors do
                c.setFillColor(colors.HexColor("#1b2a6b"))
                for i in range(len(widths)):
                    c.rect(xs[i] + 3, y - height + 3, widths[i] - 6, height - 6, stroke=1, fill=1)
                c.setFillColor(colors.white)
            for i, cell in enumerate(row):
                ty = y - 14
                for line in cell:
                    c.setFont("Helvetica-Bold" if header and r == 0 else "Helvetica", 10)
                    c.drawString(xs[i] + 6, ty, line)
                    ty -= 14
            c.setFillColor(colors.black)
            y -= height
            ys.append(y)
        if framed:
            r, i = framed
            for yy in (ys[r] - 4, (ys[r] + ys[r + 1]) / 2, ys[r + 1] + 4):
                c.line(xs[i] + 3, yy, xs[i + 1] - 3, yy)
            for xx in (xs[i] + 3, xs[i + 1] - 3):
                c.line(xx, ys[r] - 4, xx, ys[r + 1] + 4)
        for yy in ys[1:] if open_top else ys:
            c.line(xs[0], yy, xs[-1], yy)
        for xx in xs:
            c.line(xx, ys[0], xx, ys[-1])
        self.y = y - LEAD

    def contents_line(self, title):
        page = self.toc_pages.get(title, 0)
        c = self.c
        c.setFont("Helvetica", BODY)
        dots = "." * 200
        while c.stringWidth(title + " " + dots + str(page), "Helvetica", BODY) > RIGHT - LEFT:
            dots = dots[:-1]
        c.drawString(LEFT, self.y, title + " " + dots + str(page))
        self.y -= LEAD


CONTENTS = [
    "PART I: PRELIMINARY", "1. Scope and Purpose",
    "PART II: TAKING PART IN TIDEPAY", "2. Kinds of Tide Transfer", "3. Limits on Calls", "4. Settlement",
    "PART III - GENERAL",
    "Annexure A – Glossary", "Annexure B – Withdrawn Harbour Notices",
]


def build(toc_pages, out):
    m = Maker(toc_pages, out)

    # page 1: cover, laid out inside a ruled box as a word processor would
    m.y = H - 300
    m.table([484], [[["Tidepay Consolidated Circular"]], [["Version 1.0"]], [["Date of Issue"]], [["4th March 2026"]]], header=False)

    m.new_page()                                        # page 2: version history
    m.text("VERSION HISTORY", bold=True)
    m.table([60, 110, 200, 114], [[["Sr No."], ["Version Number"], ["Revision History"], ["Date of Release"]],
                                  [["1"], ["V 1.0"], ["Tidepay Consolidated Circular"], ["04/03/2026"]]])

    m.new_page()                                        # page 3: contents
    m.text("Contents", bold=True)
    for title in CONTENTS:
        m.contents_line(title)

    m.new_page()                                        # page 4
    m.heading("PART I: PRELIMINARY")
    m.heading("1. Scope and Purpose")
    m.clause("1.1", ["The Harbour Payments Council runs Tidepay and issues this Consolidated",
                     "Circular to every member."])
    m.marked_line("1.2", "This Circular gathers the Harbour Notices issued up to 31 January 2026.", "1", " Each")
    m.text("notice stays in force until the Council withdraws it.", x=LEFT + 44)
    m.clause("1.3", ["A member shall treat a transfer as large when its value is more than",
                     "2.5 lakh shells in one day, counted across all of the member's piers and",
                     "1.9 times the usual ceiling for that kind of transfer."])
    m.clause("1.4", ["A member may set a Tide Number made up of either:"])
    m.text("(a) eight or nine digits chosen by the user; or", x=LEFT + 44)
    m.text("(b) the user's registered harbour number.", x=LEFT + 44)
    m.footnote("1", ["This Circular does not change any fee, deadline or technical rule set by an earlier",
                     "Harbour Notice issued up to 31 January 2026."])

    m.new_page()                                        # page 5
    m.heading("PART II: TAKING PART IN TIDEPAY")
    m.para(["Tidepay is a shared system for moving shells between harbours in real time. The",
            "Council sets the rules and each member offers the service to its own users."])
    m.heading("2. Kinds of Tide Transfer")
    m.text("Tide transfers fall into the following kinds:")
    m.table([60, 110, 314], [[["Sr. No."], ["Kind"], ["Meaning"]],
                             [["1"], ["P2P"], ["Person to person"]],
                             [["2"], ["P2M"], ["Person to merchant"]],
                             [["3"], ["M2M"], ["Merchant to merchant"]]], shaded=True)
    m.clause("2.1", ["A member shall label every transfer with one of the kinds above."])
    m.clause("2.2", ["A transfer that fits no kind shall be refused."])
    m.heading("3. Limits on Calls")
    m.clause("3.1", ["A member shall watch how often its systems call Tidepay."])
    m.clause("3.2", ["In addition, members are to note the following:"])
    m.clause("3.2.1", ["A member shall queue its own calls so that users are served first."])
    m.clause("3.2.2", ["During the morning rush a member shall hold back calls that no user",
                       "asked for."])

    m.new_page()                                        # page 6: a table that runs over the page
    m.clause("3.3", ["To keep Tidepay quick, members shall keep to the following:"])
    head = [["Sr.", "No."], ["Call"], ["Limit"], ["Guidance"]]
    widths = [50, 110, 150, 174]
    m.table(widths, [head,
                     [["1"], ["Balance check"], ["50 per user per day"], ["a) Only when the user asks.", "b) Never stored."]],
                     [["2"], ["List keys"], ["Once per member per day"], ["a) Outside the morning rush."]],
                     [["3"], ["Check status"], ["Three per transfer"], ["a) First call after 90 seconds."]]])
    m.new_page()                                        # page 7
    m.y += 6
    m.table(widths, [head,
                     [[""], [""], [""], ["b) No call once the transfer has failed."]],
                     [["4"], ["Validate address"], ["No limit set yet"], ["a) Only when the user means to pay."]]])
    m.text("* The Council may slow this call.")
    m.heading("4. Settlement")
    m.para(["The Council settles every member's position eight times a day. Each cycle closes",
            "at the times in the settlement calendar."])
    m.para(["A member that cannot meet its position shall tell the Council before the cycle",
            "closes."])

    m.new_page()                                        # page 8: clauses with no section heading
    m.heading("PART III - GENERAL")
    m.clause("5.1", ["Changes to this Circular"])
    m.para(["The Council may change or withdraw this Circular in whole or in part. A change",
            "binds every member from the date the Council names."], x=LEFT + 44)
    m.clause("5.2", ["Records"])
    m.para(["Every member shall keep full records of what it does under this Circular."], x=LEFT + 44)

    m.new_page()                                        # page 9
    m.heading("Annexure A – Glossary")
    m.table([150, 334], [[["Term"], ["Meaning"]],
                         [["Member"], ["A harbour bank admitted to Tidepay by the Council."]],
                         [["Shell"], ["The unit of account in Tidepay."]],
                         [["Tide Number"], ["A number a user sets in place", "of a full Tidepay address."]]])

    m.new_page()                                        # page 10
    m.heading("Annexure B – Withdrawn Harbour Notices")
    m.text("The notices below are withdrawn.")
    m.table([60, 110, 314], [[["Sr. No."], ["Notice"], ["Name"]],
                             [["1"], ["HN 12"], ["Opening hours of the clearing pier"]],
                             [["2"], ["HN 31"], ["Limits on morning calls"]],
                             [["3"], ["HN 44A"], ["Addendum to HN 44 on Tide Numbers"]]])
    m.c.save()
    return m.found


TIDELINK_CONTENTS = [
    "PART I: PRELIMINARY", "1. Scope",
    "PART II – FEATURES", "2. Harbour Name Flow", "3. Convoy Payments",
    "PART III : SETTLEMENT", "4. Settlement",
    "PART III: GENERAL", "5. Records",
    "ANNEXURE A: GLOSSARY", "ANNEXURE B: REFERENCE NOTICES",
]


def build_tidelink(toc_pages, out):
    """Tidelink: clauses under section 2 misprinted 3.1 and 3.2, two parts numbered III, annexure headings in
    capitals, a footnote at the size of the text, a table cell with a frame of its own, and a table whose first
    row on the next page has no line above it."""
    m = Maker(toc_pages, out, header="HPC / LINK / CC / 01")
    keys = iter(TIDELINK_CONTENTS)

    def head(expected):
        assert next(keys) == expected
        m.heading(expected)

    m.y = H - 300
    m.table([484], [[["Tidelink Consolidated Circular"]], [["Version 1.0"]], [["Date of Issue"]], [["9th May 2026"]]], header=False)
    m.new_page()
    m.text("Contents", bold=True)
    for title in TIDELINK_CONTENTS:
        m.contents_line(title)

    m.new_page()                                        # page 3
    head("PART I: PRELIMINARY")
    head("1. Scope")
    m.clause("1.1", ["The Harbour Payments Council runs Tidelink for its members."])
    m.marked_line("1.2", "This Circular gathers the Harbour Notices issued up to 30 April 2026.", "1", " Each")
    m.text("notice stays in force until the Council withdraws it.", x=LEFT + 44)
    m.footnote("1", ["This Circular does not change any fee or date set", "by an earlier Harbour Notice."], size=BODY)

    m.new_page()                                        # page 4
    head("PART II – FEATURES")
    head("2. Harbour Name Flow")
    m.para(["A user may send shells with only a harbour name."])
    m.clause("3.1", ["The sending member shall look the harbour name up first."])
    m.clause("3.2", ["The receiving member shall refuse a name it does not know."])
    head("3. Convoy Payments")
    m.para(["One debit may pay many harbours at once."])

    m.new_page()                                        # page 5
    head("PART III : SETTLEMENT")
    head("4. Settlement")
    m.para(["The Council settles ten times a day."])
    head("PART III: GENERAL")
    head("5. Records")
    m.para(["Every member shall keep full records."])

    m.new_page()                                        # page 6
    head("ANNEXURE A: GLOSSARY")
    m.table([150, 334], [[["Term"], ["Meaning"]],
                         [["Convoy", "payment"], ["One debit that pays many harbours."]],
                         [["Harbour name"], ["A short name for a harbour."]]], framed=(1, 0))
    m.new_page()                                        # page 7
    head("ANNEXURE B: REFERENCE NOTICES")
    m.table([120, 364], [[["Notice"], ["Subject"]], [["HN 7"], ["Opening hours"]]])
    m.new_page()                                        # page 8: the table goes on, its first row open at the top
    m.y += 6
    m.table([120, 364], [[["HN 9"], ["Convoy payments"]], [["HN 11"], ["Harbour names"]]], header=False, open_top=True)
    m.c.save()
    return m.found


def _twice(builder, out):
    pages = builder({}, out)   # first pass finds the page of each heading
    builder(pages, out)        # second pass prints them in the contents
    return out


def make(folder) -> pathlib.Path:
    _twice(build_tidelink, pathlib.Path(folder) / TIDELINK)
    return _twice(build, pathlib.Path(folder) / NAME)


if __name__ == "__main__":
    print("wrote", make(pathlib.Path(__file__).parent))
