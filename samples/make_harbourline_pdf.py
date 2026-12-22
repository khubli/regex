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
annexures numbered 1, 1A and "2 & 3". It carries lettered headings over groups of chapters, a
paragraph inserted between two others ("1.2A") and a "Last updated on" line, as a circular
updated in place does.

Two more follow the same regulator's other layouts. harbourline-pilots-master-circular.pdf:
parts whose sections are split into roman items ("(i)") where they have no dotted paragraphs,
a section heading in a box drawn twice, annexures with letters, and an appendix whose heading is
a row of its own table. harbourline-managers-master-circular.pdf: chapters printed "1. TITLE",
paragraphs with a letter ("2.1A", "2.1A.1"), annexures numbered 1A, 2A, 2B with gaps after a list
of them, a circular number broken by a space, and the regulator's letters after the appendix.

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
PILOTS = "harbourline-pilots-master-circular.pdf"
MANAGERS = "harbourline-managers-master-circular.pdf"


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
    m.text("Last updated on: April 02, 2031")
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
    m.text("A. SETTING UP A HARBOUR FUND AND OFFERING ITS", bold=True)
    m.text("SCHEMES", bold=True)
    m.text("CHAPTER 1: SCHEME DOCUMENTS", bold=True)
    m.text("1.1. Filing of scheme documents", bold=True, mark="1")
    m.text("1.1.1. A fund shall file each scheme document with the Board.")
    m.text("1.1.1.1. The document shall be filed before the scheme opens.")
    m.text("1.1.1.1.1. A draft shall be filed at least 30 days earlier.")
    m.text("1.1.1.1.2. The final document shall be filed 2 days earlier.")
    m.text("1.2. Updating scheme documents")
    m.text("1.2.1. A fund shall update each document every year.", mark="2")
    m.text("1.2A. Withdrawing scheme documents")
    m.text("1.2A.1. A fund may withdraw a document before the scheme opens.")
    m.footnote("1", "Reference: Circular HSB/HFD/CIR/3/2027 dated May 2, 2027")
    m.footnote("2", "Reference: Circular HSB/HFD/CIR/8/2028 dated June 9, 2028")

    m.new_page()                                    # page 5
    m.text("B. RUNNING A HARBOUR FUND", bold=True)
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


def build_pilots(out):
    m = Maker(out, "Master Circular for Harbour Pilots (invented sample)")
    m.text("MASTER CIRCULAR", bold=True)                # page 1: covering letter
    m.text("HO/42/12/7(2)2031-WPD-POD/I/300/2031 February 06, 2031")
    m.text("To,")
    m.text("All Harbour Pilots")
    m.text("Sub: Master Circular for Harbour Pilots", bold=True)
    m.gap()
    m.text("1. This master circular gathers the Board's circulars to harbour pilots.")
    m.text("Yours faithfully,")
    m.text("Quill Ashdown")

    m.new_page()                                    # page 2: contents
    m.text("TABLE OF CONTENTS", bold=True)
    m.text("I. CONDUCT OF PILOTS")
    m.text("1. Guidelines for harbour pilots 3")
    m.text("2. Dealings with ships 3")
    m.text("II. SUPERVISION")
    m.text("3. Recognition of the Wharf Exchange as supervisory body 4")
    m.text("III. ANNEXURES AND APPENDIX")
    m.text("4. ANNEXURE A - Terms of the pilotage agreement 5")
    m.text("5. ANNEXURE B - Complaints data 6")
    m.text("6. APPENDIX - List of circulars rescinded 7")

    m.new_page()                                    # page 3
    m.text("I. CONDUCT OF PILOTS", bold=True)
    m.text("1. Guidelines for harbour pilots", bold=True, mark="1")
    m.text("Every harbour pilot shall follow these guidelines.")
    m.text("(i) Agreement with the ship")
    m.text("A pilot shall sign an agreement before boarding:")
    m.text("a. on the terms in Annexure A; and", x=LEFT + 30)
    m.text("b. in the ship's own language.", x=LEFT + 30)
    m.text("(ii) Fees")
    m.text("A pilot may charge no more than 40 crowns a day.")
    m.text("2. Dealings with ships", bold=True)
    m.text("2.1. A pilot shall keep a log of every ship, with:")
    m.text("(i) its name; and", x=LEFT + 30)
    m.text("(ii) its port of registry.", x=LEFT + 30)
    m.footnote("1", "Reference: Circular HSB/WPD/CIR/5/2029 dated April 4, 2029")

    m.new_page()                                    # page 4: a heading in a box drawn twice
    m.text("II. SUPERVISION", bold=True)
    m.gap()
    m.gap()
    top = m.y + LEAD - 2
    m.text("3. Recognition of the Wharf Exchange as supervisory body", bold=True)
    c, bottom = m.c, m.y + LEAD - 4
    c.rect(LEFT - 4, bottom, RIGHT - LEFT + 8, top - bottom)
    c.rect(LEFT + 12, bottom, RIGHT - LEFT - 8, top - bottom - 4)
    m.gap()
    m.text("3.1. The Wharf Exchange shall supervise harbour pilots.")

    m.new_page()                                    # page 5
    m.text("III. ANNEXURES AND APPENDIX", bold=True)
    m.text("ANNEXURE A", bold=True)
    m.text("Terms of the pilotage agreement")
    m.text("1. The pilot shall board at the agreed hour.")

    m.new_page()                                    # page 6
    m.text("Annexure B - Complaints data", bold=True)
    m.text("A pilot shall publish its complaints every month.")

    m.new_page()                                    # page 7: the appendix heading is a row of its table
    c, y = m.c, m.y
    c.rect(LEFT, y - 6, 484, 22)
    m.text("Appendix - List of circulars rescinded", x=LEFT + 5, bold=True)
    m.gap(-LEAD + 6)
    m.y = y - 6 - LEAD
    m.table([50, 250, 184], [["S. No.", "Circular", "Subject"],
                             ["1", "HSB/WPD/CIR/5/2029", "Guidelines"],
                             ["2", "HSB/WPD/CIR/9/2030", "Supervision"]])
    m.save()


def build_managers(out):
    m = Maker(out, "Master Circular for Cargo Managers (invented sample)")
    m.text("MASTER CIRCULAR", bold=True)                # page 1: covering letter
    m.text("HSB/HO/WCD/WCD-POD-1/P/CIR/ 2031/104 July 16, 2031")
    m.text("To,")
    m.text("All Cargo Managers")
    m.text("Subject: Master Circular for Cargo Managers", bold=True)
    m.gap()
    m.text("1. This master circular gathers the Board's circulars to cargo managers.")
    m.text("Yours faithfully,")
    m.text("Quill Ashdown")

    m.new_page()                                    # page 2: contents
    m.text("TABLE OF CONTENTS", bold=True)
    m.text("1. REGISTRATION ................................................. 3")
    m.text("2. OPERATING GUIDELINES ......................................... 3")

    m.new_page()                                    # page 3
    m.text("1. REGISTRATION", bold=True)
    m.text("1.1. Application", bold=True, mark="1")
    m.text("1.1.1. An applicant shall apply in the form in Annexure 1A.")
    m.text("2. OPERATING GUIDELINES", bold=True)
    m.text("2.1. Cargo of clients")
    m.text("2.1.1. A manager shall keep each client's cargo apart.")
    m.text("2.1A. Agents")
    m.text("2.1A.1. An agent shall carry the manager's letter.")
    m.text("2.2. Valuation")
    m.text("2.2.1. Cargo shall be valued every month.")
    m.footnote("1", "Reference: Circular HSB/WCD/CIR/2/2028 dated June 1, 2028")

    m.new_page()                                    # page 4: the annexures, listed and then printed
    m.text("ANNEXURES", bold=True)
    m.text("Annexure 1A: Application form ..................................... 4")
    m.text("Annexure 2A: Valuation report ..................................... 5")
    m.text("Annexure 2B: Agent's letter ....................................... 5")
    m.new_page()                                    # page 5
    m.text("Annexure 1A: Application form", bold=True)
    m.text("Name and address of the applicant.")
    m.text("Annexure 2A: Valuation report", bold=True)
    m.text("Value of each client's cargo.")
    m.text("Annexure 2B: Agent's letter", bold=True)
    m.text("The bearer acts for the manager.")

    m.new_page()                                    # page 6
    m.text("APPENDIX: LIST OF RESCINDED CIRCULARS", bold=True)
    m.table([50, 250, 184], [["S. No.", "Circular", "Subject"],
                             ["1", "HSB/WCD/CIR/2/2028", "Registration"]])

    m.new_page()                                    # page 7: the regulator's letters
    m.text("POLICY RELATED LETTERS", bold=True)
    m.text("1. Letter on valuation of tea", bold=True)
    m.text("Reference: HSB/WCD/OW/2029/77 dated May 5, 2029")
    m.text("1. Tea shall be valued at the port of loading.")
    m.text("2. This applies from June 1, 2029.")
    m.text("2. Letter on agents", bold=True)
    m.text("Reference: HSB/WCD/OW/2030/12 dated March 3, 2030")
    m.text("An agent's letter lasts one year.")
    m.save()


def make(folder) -> pathlib.Path:
    out = pathlib.Path(folder) / NAME
    build(out)
    build_funds(pathlib.Path(folder) / FUNDS)
    build_pilots(pathlib.Path(folder) / PILOTS)
    build_managers(pathlib.Path(folder) / MANAGERS)
    return out


if __name__ == "__main__":
    print("wrote", make(pathlib.Path(__file__).parent))
