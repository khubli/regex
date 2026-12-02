"""Generate harbourline-master-circular.pdf: an invented securities regulator's master circular.

Everything in it is made up ("Harbourline Securities Board", "wharf brokers"). It copies
the shape of a securities regulator's master circular so the SEBI parser meets the same
cases: a covering letter with roman paragraphs, a table of contents with page numbers
and wrapped titles, parts with roman numerals, sections numbered through the document,
dotted paragraphs to four levels printed with a trailing dot, lettered and roman items,
a wrapped cross-reference that looks like a paragraph number, raised footnote markers of
two digits with "Reference:" footnotes, a table, a section with no heading line, a ruled box round running text, two
annexures and an appendix table. Lines are placed by hand, so the output is the same
every run.

It also writes harbourline-funds-master-circular.pdf, the same regulator's master circular
for harbour funds in the other layout: a covering letter with numbered paragraphs, the
regulator's newer kind of number, contents with dot leaders, chapters ("CHAPTER 1: TITLE")
holding paragraphs to five levels with no part above them, a part heading inside a chapter,
a paragraph whose text starts with a lower-case word that has a capital in it ("e-KYC"),
footnotes only a point smaller than the body, running footers that differ between the
chapters and the annexures, an appendix before the annexures, an index of annexures, and
annexures numbered 1, 1A and "2 & 3".

The PDFs are not committed (this repo ignores every *.pdf). The tests build them into a
temporary folder; to look at them yourself:

    python make_harbourline_pdf.py            # writes them next to this script
"""
import pathlib

from reportlab.pdfgen import canvas

W, H = 595.2, 841.6
LEFT, RIGHT = 56, 540
BODY, NOTE, MARK = 12, 10, 6.5
LEAD = 16
NAME = "harbourline-master-circular.pdf"
FUNDS = "harbourline-funds-master-circular.pdf"


class Maker:
    def __init__(self, out, title="Master Circular for Wharf Brokers (invented sample)", note=NOTE):
        self.c = canvas.Canvas(str(out), pagesize=(W, H), invariant=1)
        self.c.setTitle(title)
        self.page = 0
        self.notes = []
        self.note = note
        self.footer = None
        self.new_page()

    def new_page(self):
        if self.page:
            self._footnotes()
            self.c.setFont("Helvetica", NOTE)
            self.c.drawCentredString(W / 2, 30, str(self.page))
            if self.footer:
                self.c.drawCentredString(W / 2, 18, self.footer)
            self.c.showPage()
        self.page += 1
        self.y = H - 70

    def _footnotes(self):
        y = 50 + 13 * len(self.notes)
        if self.notes:
            self.c.line(LEFT, y + 12, LEFT + 140, y + 12)
        for mark, line in self.notes:
            self.c.setFont("Helvetica", MARK)
            self.c.drawString(LEFT, y + 4, mark)
            self.c.setFont("Helvetica", self.note)
            self.c.drawString(LEFT + 9, y, line)
            y -= 13
        self.notes = []

    def text(self, s, x=LEFT, bold=False, mark=None):
        c = self.c
        c.setFont("Helvetica-Bold" if bold else "Helvetica", BODY)
        c.drawString(x, self.y, s)
        if mark:
            c.setFont("Helvetica", MARK)
            c.drawString(x + c.stringWidth(s, "Helvetica-Bold" if bold else "Helvetica", BODY) + 0.5, self.y + 5, mark)
        self.y -= LEAD

    def gap(self, n=8):
        self.y -= n

    def footnote(self, mark, line):
        self.notes.append((mark, line))

    def table(self, widths, rows):
        c = self.c
        self.gap(4)
        y = self.y + LEAD - 4
        xs = [LEFT]
        for w in widths:
            xs.append(xs[-1] + w)
        ys = [y]
        for r, row in enumerate(rows):
            for i, cell in enumerate(row):
                c.setFont("Helvetica-Bold" if r == 0 else "Helvetica", NOTE + 1)
                c.drawString(xs[i] + 5, y - 14, cell)
            y -= 22
            ys.append(y)
        for yy in ys:
            c.line(xs[0], yy, xs[-1], yy)
        for xx in xs:
            c.line(xx, ys[0], xx, ys[-1])
        self.y = y - LEAD

    def box(self, top):
        """A ruled box from top down to the current line, round running text, split in two rows."""
        bottom = self.y + LEAD - 4
        mid = (top + bottom) / 2
        self.c.rect(LEFT - 4, bottom, RIGHT - LEFT + 8, mid - bottom)
        self.c.rect(LEFT - 4, mid, RIGHT - LEFT + 8, top - mid)

    def save(self):
        self.new_page()
        self.c.save()


def build(out):
    m = Maker(out)
    # pages 1-2: covering letter
    m.text("MASTER CIRCULAR", bold=True)
    m.text("HSB/HO/WBD/WBD-PoD/P/CIR/2031/44 March 03, 2031")
    m.text("To,")
    m.text("All Recognised Wharf Exchanges")
    m.text("Wharf Brokers through Recognised Wharf Exchanges")
    m.text("Madam/Sir,")
    m.text("Subject: Master Circular for Wharf Brokers", bold=True)
    m.gap()
    m.text("I. The Harbourline Securities Board has issued circulars to wharf brokers from time")
    m.text("to time. This master circular gathers them in one place.")
    m.text("II. This master circular supersedes the master circular dated May 02, 2030.")
    m.new_page()
    m.text("III. This circular is issued under section 7 of the Harbourline Act, 2019.")
    m.text("Yours faithfully,")
    m.text("Quill Ashdown")
    m.text("General Manager")

    m.new_page()                                    # page 3: contents
    m.text("TABLE OF CONTENTS", bold=True)
    m.text("S. Page")
    m.text("Subject")
    m.text("No. No.")
    m.text("I. REGISTRATION OF WHARF BROKERS")
    m.text("1. Registration of brokers 4")
    m.text("Additional information to be submitted at the time of registration")
    m.text("2. 4")
    m.text("II. DEALINGS WITH CLIENTS")
    m.text("3. Client funds 5")
    m.text("4. Alerts to clients 6")
    m.text("Annexure-1 - Form of undertaking 7")
    m.text("Annexure-2 - Illustrative list of client alerts 8")
    m.text("Appendix - List of circulars rescinded 9")

    m.new_page()                                    # page 4
    m.text("I. REGISTRATION OF WHARF BROKERS", bold=True)
    m.gap()
    m.text("1. Registration of brokers", bold=True, mark="1")
    top = m.y + LEAD - 2
    m.text("1.1. A wharf exchange shall verify the antecedents of every applicant before it")
    m.text("forwards the application to the Board.")
    m.box(top)                                      # a box drawn round running text is not a table
    m.text("1.2. The exchange shall check, at the least:")
    m.text("a. that the applicant is a fit and proper person; and", x=LEFT + 30)
    m.text("b. that no charge sheet is pending against the applicant.", x=LEFT + 30)
    m.gap()
    m.text("2. Additional information to be submitted at the time of registration", bold=True, mark="12")
    m.text("2.1. Every applicant shall give the following information.")
    m.text("2.1.1. Details of its directors.")
    m.text("2.1.2. Details of its shareholders, as set out in paragraph")
    m.text("2.1.3 below.")
    m.text("2.1.3. A shareholder holding more than 5 per cent shall be named.")
    m.text("2.1.3.1. The name shall be given as it appears on the shareholder's identity card.")
    m.text("2.1.3.2. The exchange shall keep the list for 8 years.")
    m.footnote("1", "Reference: Circular HSB/WBD/CIR/11/2024 dated January 9, 2024")
    m.footnote("12", "Reference: Circular HSB/WBD/CIR/27/2026 dated July 1, 2026")

    m.new_page()                                    # page 5
    m.text("II. DEALINGS WITH CLIENTS", bold=True)
    m.gap()
    m.text("3. Client funds", bold=True)
    m.text("3.1. A wharf broker shall keep client funds apart from its own.", mark="13")
    m.text("3.2. The broker shall settle every client's running account as follows:")
    m.table([150, 334], [["Client kind", "Settle by"], ["Active", "First Friday of the quarter"],
                         ["Dormant", "Within 30 days"]])
    m.text("3.3. A broker that is also a bank shall follow the rules below:")
    m.text("(i) keep a separate ledger; and", x=LEFT + 30)
    m.text("(ii) report to the exchange each month.", x=LEFT + 30)
    m.footnote("13", "Reference: Circular HSB/WBD/CIR/31/2027 dated March 3, 2027")

    m.new_page()                                    # page 6: paragraphs with no section heading
    m.text("4.1. A wharf broker shall send an alert to the client for every trade.")
    m.text("4.2. The alert shall reach the client by the end of the trading day.")

    m.new_page()                                    # page 7
    m.text("Annexure-1 - Form of undertaking", bold=True)
    m.text("1. We undertake to follow the rules of the exchange.")
    m.text("2. We undertake to tell the exchange of any change in our directors.")

    m.new_page()                                    # page 8
    m.text("Annexure-2 - Illustrative list of client alerts", bold=True)
    m.text("a. Trade confirmation")
    m.text("b. Funds received")

    m.new_page()                                    # page 9
    m.text("Appendix - List of circulars rescinded", bold=True)
    m.table([50, 250, 184], [["S. No.", "Circular", "Subject"],
                             ["1", "HSB/WBD/CIR/11/2024", "Registration of brokers"],
                             ["2", "HSB/WBD/CIR/31/2027", "Client funds"]])
    m.save()


def build_funds(out):
    m = Maker(out, "Master Circular for Harbour Funds (invented sample)", note=BODY - 1)
    # pages 1-2: covering letter, with numbered paragraphs of its own
    m.text("MASTER CIRCULAR", bold=True)
    m.text("HO/31/12/9(1)2031-WFD-POD-1/I/412/2031 March 20, 2031")
    m.text("To,")
    m.text("All Harbour Funds")
    m.text("Subject: Master Circular for Harbour Funds", bold=True)
    m.gap()
    m.text("1. The Board has issued circulars to harbour funds from time to time.")
    m.text("2. This master circular gathers them in one place.")
    m.new_page()
    m.text("3. It is issued under section 7 of the Harbourline Act, 2019.")
    m.text("Yours faithfully,")
    m.text("Quill Ashdown")

    m.new_page()                                    # page 3: contents
    m.text("TABLE OF CONTENTS", bold=True)
    m.text("CHAPTER 1: SCHEME DOCUMENTS .................................. 4")
    m.text("CHAPTER 2: DISCLOSURES ......................................... 5")
    m.text("APPENDIX: LIST OF RESCINDED CIRCULARS ................... 7")

    m.footer = "Master Circular for Harbour Funds as on March 20, 2031"
    m.new_page()                                    # page 4
    m.text("CHAPTER 1: SCHEME DOCUMENTS", bold=True)
    m.text("1.1. Filing of scheme documents", bold=True, mark="1")
    m.text("1.1.1. A fund shall file each scheme document with the Board.")
    m.text("1.1.1.1. The document shall be filed before the scheme opens.")
    m.text("1.1.1.1.1. A draft shall be filed at least 30 days earlier.")
    m.text("1.1.1.1.2. The final document shall be filed 2 days earlier.")
    m.text("1.2. Updating scheme documents")
    m.text("1.2.1. A fund shall update each document every year.", mark="2")
    m.footnote("1", "Reference: Circular HSB/HFD/CIR/3/2027 dated May 2, 2027")
    m.footnote("2", "Reference: Circular HSB/HFD/CIR/8/2028 dated June 9, 2028")

    m.new_page()                                    # page 5
    m.text("CHAPTER 2: DISCLOSURES", bold=True)
    m.text("Part I - PORTFOLIO DISCLOSURES", bold=True)
    m.text("2.1. A fund shall disclose its portfolio every month.")
    m.text("2.2 e-KYC records of unit holders shall not be disclosed.")
    m.text("Part II - REPORTS", bold=True)
    m.text("2.3. A fund shall send the Board a report every half year, as in")
    m.text("Annexure 2 & 3.")

    m.new_page()                                    # page 6: more of chapter 2
    m.text("2.4. The report shall be signed by the trustees.")

    m.new_page()                                    # page 7
    m.text("APPENDIX: LIST OF RESCINDED CIRCULARS", bold=True)
    m.table([50, 250, 184], [["S. No.", "Circular", "Subject"],
                             ["1", "HSB/HFD/CIR/3/2027", "Scheme documents"]])
    m.text("INDEX OF ANNEXURES", bold=True)
    m.text("ANNEXURE 1: SCHEME CATEGORIES .................................. 8")
    m.text("ANNEXURE 1A - CATEGORY LIMITS ................................ 8")
    m.text("ANNEXURE 2 & 3: REPORT FORMATS AND THE LETTERS THAT")
    m.text("GO WITH THEM ..................................................... 9")

    m.footer = "Annexures to the Master Circular for Harbour Funds"
    m.new_page()                                    # page 8
    m.text("ANNEXURE 1: SCHEME CATEGORIES", bold=True)
    m.text("Equity, debt and hybrid schemes.")
    m.text("Annexure 1A - Category limits", bold=True)
    m.text("A fund may run one scheme in each category.")

    m.new_page()                                    # page 9
    m.text("Annexure 2 & 3", bold=True)
    m.text("Format of the half-yearly report and of its covering letter.")

    m.new_page()                                    # page 10
    m.text("A. Form of the report.")
    m.save()


def make(folder) -> pathlib.Path:
    out = pathlib.Path(folder) / NAME
    build(out)
    build_funds(pathlib.Path(folder) / FUNDS)
    return out


if __name__ == "__main__":
    print("wrote", make(pathlib.Path(__file__).parent))
