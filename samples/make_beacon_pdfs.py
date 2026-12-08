"""Generate three invented documents a central bank publishes only as PDFs, for the RBI PDF parser.

Everything in them is made up ("Central Bank of Meridia", "Beacon", "Lamp"). They copy the shape
of a central bank's rulebooks for the payment systems it runs itself, which carry a version table
instead of a circular number:

- beacon-settlement-regulations.pdf: "Chapter - 3" on a line of its own, its title on the next,
  clauses 3.1 and sub-clauses 3.2.1, then annexes ("Annex - 1").
- lamp-transfer-guidelines.pdf: sections "3. Membership" with items (i) and lettered items (a)
  under them, then annexures ("Annexure I").
- wick-ombudsman-scheme.pdf: a scheme the bank administers, with no running header and no version
  table: "CHAPTER II" and a title in capitals that wraps, clauses "3. Offices ..." whose title
  wraps, sub-clauses (1) with lettered items (a) and roman items under those, "*****" closing a
  chapter, then a bare "Annex" with numbered lines of its own.

Lines are placed by hand, not wrapped, so the output is the same every run. The PDFs are not
committed (this repo ignores every *.pdf); the tests build them in a temporary folder. To look:

    python make_beacon_pdfs.py            # writes all three next to this script
"""
import pathlib

from reportlab.pdfgen import canvas

W, H = 595.2, 841.6
LEFT, RIGHT = 56, 540
BODY, SMALL, TINY = 12, 9, 7
LEAD = 15
SETTLEMENT = "beacon-settlement-regulations.pdf"
TRANSFER = "lamp-transfer-guidelines.pdf"
SCHEME = "wick-ombudsman-scheme.pdf"


class Maker:
    def __init__(self, out, header, footer):
        self.c = canvas.Canvas(str(out), pagesize=(W, H), invariant=1)
        self.c.setTitle("Invented sample")
        self.header, self.footer = header, footer
        self.page = 0
        self.new_page()

    def new_page(self, furniture=True):
        if self.page:
            self.c.showPage()
        self.page += 1
        if furniture and self.page > 1:
            self.c.setFont("Helvetica", 10)
            self.c.drawString(LEFT, H - 40, self.header)
            self.c.drawString(LEFT, 36, self.footer % {"page": self.page})
        self.y = H - 80

    def text(self, s, x=LEFT, size=BODY, bold=False):
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(x, self.y, s)
        self.y -= LEAD

    def gap(self, n=8):
        self.y -= n

    def marked(self, before, mark, after, x=LEFT):
        """A line with a raised footnote marker after before."""
        c = self.c
        c.setFont("Helvetica", BODY)
        c.drawString(x, self.y, before)
        x += c.stringWidth(before, "Helvetica", BODY)
        c.setFont("Helvetica", TINY)
        c.drawString(x, self.y + 5, mark)
        x += c.stringWidth(mark, "Helvetica", TINY)
        c.setFont("Helvetica", BODY)
        c.drawString(x, self.y, after)
        self.y -= LEAD

    def footnote(self, mark, lines):
        c = self.c
        y = 60 + 12 * len(lines)
        c.line(LEFT, y + 12, LEFT + 140, y + 12)
        c.setFont("Helvetica", TINY)
        c.drawString(LEFT, y + 4, mark)
        for i, line in enumerate(lines):
            c.setFont("Helvetica", SMALL)
            c.drawString(LEFT + (6 if i == 0 else 0), y, line)
            y -= 12

    def table(self, widths, rows, bold_header=True):
        """rows: list of rows; each cell is a list of lines. Draws a ruled grid."""
        c = self.c
        self.gap(4)
        y = self.y + LEAD - 3
        xs = [LEFT]
        for w in widths:
            xs.append(xs[-1] + w)
        ys = [y]
        for r, row in enumerate(rows):
            height = 14 * max(len(cell) for cell in row) + 8
            for i, cell in enumerate(row):
                ty = y - 14
                for line in cell:
                    c.setFont("Helvetica-Bold" if bold_header and r == 0 else "Helvetica", 10)
                    c.drawString(xs[i] + 6, ty, line)
                    ty -= 14
            y -= height
            ys.append(y)
        for yy in ys:
            c.line(xs[0], yy, xs[-1], yy)
        for xx in xs:
            c.line(xx, ys[0], xx, ys[-1])
        self.y = y - LEAD

    def cover(self, title_lines, version):
        self.y = H - 260
        for t in title_lines:
            self.text(t, size=24, bold=True)
            self.gap(10)
        self.gap(20)
        self.text(version, size=16, bold=True)
        self.gap(60)
        for t in ("Central Bank of Meridia", "Department of Payment Systems", "Central Office, Port Meridia"):
            self.text(t, size=14)


def settlement(out):
    m = Maker(out, "Beacon Settlement System Regulations v1.1", "%(page)d")
    m.cover(["Beacon Settlement", "System Regulations"], "Version 1.1")

    m.new_page()                                        # page 2: version control
    m.text("Version Control", bold=True)
    m.table([60, 110, 314], [[["Version"], ["Date"], ["Description/Changes"]],
                             [["1.0"], ["March 3, 2030"], ["Brought every earlier instruction together."]],
                             [["1.1"], ["June 9, 2031"], ["1. Chapter 3 - Settlement", "a. Run-in clause numbers"]]])

    m.new_page()                                        # page 3: contents
    m.text("Table of Contents", bold=True)
    m.table([110, 314, 60], [[["Chapter No."], ["Chapter"], ["Page"]],
                             [["Chapter - 1"], ["Scope"], ["4"]],
                             [["Chapter - 2"], ["Definitions"], ["4"]],
                             [["Chapter - 3"], ["Settlement"], ["5"]],
                             [["Chapter - 4"], ["Charges"], ["6"]],
                             [["Annex - 1"], ["Cut-off Times"], ["7"]],
                             [["Annex - 2"], ["Application Form"], ["7"]]])

    m.new_page()                                        # page 4
    m.text("Chapter - 1", bold=True)
    m.text("Scope", bold=True)
    m.text("1.1 The Central Bank of Meridia runs the Beacon Settlement System and makes these")
    m.text("regulations for it. Beacon went live on 4 May 2029.")
    m.text("1.2 Short title and commencement")
    m.text("(1) These Regulations may be called the Beacon Settlement System Regulations.", x=LEFT + 20)
    m.marked("(2) They come into force on the day the Bank notifies them.", "1", "", x=LEFT + 20)
    m.gap()
    m.text("Chapter - 2", bold=True)
    m.text("Definitions", bold=True)
    m.text("(i) 'Bank' means the Central Bank of Meridia.")
    m.text("(ii) 'Member' means a lantern bank the Bank admits to Beacon.")
    m.text("(iii) 'Settlement account' means a member's account with the Bank for settling.")
    m.footnote("1", ["The Beacon (Membership) Rules, 2029 cease to apply from that day."])

    m.new_page()                                        # page 5
    m.text("Chapter - 3", bold=True)
    m.text("Settlement", bold=True)
    m.text("3.1 Beacon settles each payment on its own, in real time, from a member's settlement")
    m.text("account.")
    m.text("3.2 A member shall keep enough in its settlement account for its payments.")
    m.text("3.2.1 A payment that the account cannot meet waits in a queue for an hour.")
    m.text("3.2.2 A payment still waiting after an hour is returned to its sender.")
    m.text("3.3. A member may send a payment for a later day only where the Bank allows it; see")
    m.text("2.1 of the Beacon Operating Notes for the days.")
    m.text("3.4 A member whose payments wait too often may be asked to explain, and the payment is")
    m.text("returned to the sender concerned.3.5 Any delay in returning a payment shall be paid")
    m.text("for by the member at the rate in Annex 1.")

    m.new_page()                                        # page 6
    m.text("Chapter 4", bold=True)
    m.text("Charges", bold=True)
    m.text("4.1 Members may charge their customers for Beacon payments up to the limits below:")
    m.table([160, 160, 164], [[["Value of payment"], ["Charge up to"], ["Applies from"]],
                              [["Up to 5 lakh shells"], ["24 shells"], ["1 July 2031"]],
                              [["Above 5 lakh shells"], ["49 shells"], ["1 July 2031"]]])
    m.text("4.2 The Bank may change these limits by notice.")

    m.new_page()                                        # page 7
    m.text("Annex - 1", bold=True)
    m.text("Cut-off Times", bold=True)
    m.table([242, 242], [[["Event"], ["Time"]], [["Open for business"], ["00:30"]], [["Cut-off"], ["23:50"]]])
    m.text("Annex - 2", bold=True)
    m.text("Application Form", bold=True)
    m.text("Name of the applicant bank: ....................")
    m.text("Signature of the authorised official: ....................")
    m.c.save()


def transfer(out):
    m = Maker(out, "Lamp Transfer System - Procedural Guidelines v1.2",
              "Central Bank of Meridia, Department of Payment Systems Page %(page)d of 7")
    m.cover(["Lamp Transfer", "System", "Procedural Guidelines"], "Version 1.2")

    m.new_page()                                        # page 2: version control
    m.text("Lamp Transfer System - Procedural Guidelines", bold=True)
    m.table([60, 120, 304], [[["Version"], ["Date"], ["Description/Changes"]],
                             [["1.0"], ["February 2, 2030"], ["Brought every earlier instruction together."]],
                             [["1.1"], ["October 5, 2030"], ["New paragraph on review of membership."]],
                             [["1.2"], ["November 14, 2031"], ["Name look-up for beneficiaries."]]])

    m.new_page()                                        # page 3: contents
    m.text("Table of Contents", bold=True)
    m.table([60, 364, 60], [[["Sl. No"], ["Subject"], ["Page"]],
                            [["1"], ["Introduction"], ["4"]], [["2"], ["Definitions"], ["4"]],
                            [["3"], ["Membership"], ["5"]], [["4"], ["Service Charges"], ["6"]]])

    m.new_page()                                        # page 4
    m.text("LAMP TRANSFER SYSTEM", bold=True)
    m.text("1. Introduction", bold=True)
    m.text("The Central Bank of Meridia runs the Lamp Transfer System for transfers between")
    m.text("lantern banks, settled in half-hourly batches on every day of the year.")
    m.text("2. Definitions", bold=True)
    for letter, words in zip("abcdefghij", ["'Bank' means the Central Bank of Meridia.",
                                           "'Batch' means a group of transfers settled together.",
                                           "'Return' means sending a credit back, for any of these reasons:",
                                           "'Beneficiary' means the person a transfer is for.",
                                           "'Credit' means a transfer received for a beneficiary.",
                                           "'Day' means a calendar day.",
                                           "'Funds transfer' means the whole of one transfer.",
                                           "'Hub' means the Bank's office that settles the batches.",
                                           "'Item' means one transfer in a batch.",
                                           "'Member' means a lantern bank admitted to the system."]):
        m.text("(%s) %s" % (letter, words))
        if letter == "c":
            m.text("(i) no such account;", x=LEFT + 30)
            m.text("(ii) account closed.", x=LEFT + 30)

    m.new_page()                                        # page 5
    m.text("3. Membership", bold=True)
    m.text("(i) Admission:")
    m.text("(a) Membership is open to every licensed lantern bank.")
    m.marked("(b) An applicant shall send the form at Annexure I to the Hub", "1", ".")
    m.text("(ii) Review of Membership")
    m.text("(a) The Bank reviews each member every year, and also when:")
    m.text("(aa) the member fails to settle a batch;", x=LEFT + 30)
    m.text("(ab) the member's systems fail an audit.", x=LEFT + 30)
    m.text("(b) A member found wanting may be suspended, as paragraph 3 (i) above")
    m.text("allows.")
    m.text("(iii) Withdrawal:")
    m.text("(a) A member may leave on one month's notice to the Hub.")
    m.footnote("1", ["Applications made before 1 March 2030 stand."])

    m.new_page()                                        # page 6
    m.text("4. Service Charges", bold=True)
    m.text("i. Members shall not charge savings account holders for online transfers.")
    m.text("ii. Branch transfers may be charged up to the limits below:")
    m.table([242, 242], [[["Amount"], ["Charge up to"]], [["Up to 10,000 shells"], ["2 shells"]],
                         [["Above 10,000 shells"], ["5 shells"]]])

    m.new_page()                                        # page 7
    m.text("Form LFT-1A                                                    Annexure I", bold=True)
    m.text("Application for Participation in the Lamp Transfer System")
    m.text("Name of the bank: ....................")
    m.text("Annexure II-A", bold=True)
    m.text("Beneficiary Name Look-up")
    m.text("1. The remitter's bank shows the beneficiary's name before the transfer is sent.")
    m.text("2. The look-up is free of charge.")
    m.c.save()


def scheme(out):
    m = Maker(out, "", "%(page)d")
    m.text("CENTRAL BANK – WICK OMBUDSMAN SCHEME, 2032", bold=True)
    m.text("A Scheme for settling jar holders' complaints against lantern banks quickly and at")
    m.text("no cost to them, under the Lantern Banking Act.")
    m.text("CHAPTER I", bold=True)
    m.text("PRELIMINARY", bold=True)
    m.text("1. Short Title, Commencement and Application", bold=True)
    m.text("(1) The Scheme shall be called the Central Bank – Wick Ombudsman Scheme, 2032.")
    m.text("(2) It shall come into force on March 1, 2032.")
    m.text("(3) The Scheme shall apply to:")
    m.text("(a) every lantern bank; and", x=LEFT + 20)
    m.text("(b) every wick issuer which", x=LEFT + 20)
    m.text("(i) holds jars for the public; or", x=LEFT + 40)
    m.text("(ii) has more than a thousand jar holders.", x=LEFT + 40)
    m.text("2. Definitions", bold=True)
    m.text("(1) In the Scheme, unless the context otherwise requires:")
    m.text("(a) 'Complaint' means a grievance in writing about a lantern bank's service;", x=LEFT + 20)
    m.text("(b) 'Ombudsman' means a person the Central Bank appoints under clause 3;", x=LEFT + 20)
    m.text("(c) 'Regulated Entity' means a lantern bank or a wick issuer.", x=LEFT + 20)
    m.text("(2) Other words have the meanings the Lantern Banking Act gives them.")
    m.text("*****")

    m.new_page()
    m.text("CHAPTER II", bold=True)
    m.text("OFFICES UNDER THE CENTRAL BANK – WICK OMBUDSMAN", bold=True)
    m.text("SCHEME, 2032", bold=True)
    m.text("3. Offices of the Ombudsman and the Complaint Receipt and", bold=True)
    m.text("Processing Desk", bold=True)
    m.text("(1) The Central Bank shall appoint one or more of its officers as Ombudsman.")
    m.text("(2) The Processing Desk shall receive every complaint first.")
    m.text("4. Grounds of Complaint", bold=True)
    m.text("Any jar holder aggrieved by a lantern bank's act or omission may complain under")
    m.text("the Scheme, in person or through a representative.")
    m.text("5. Duties of the Regulated Entity", bold=True)
    m.text("(1) The Regulated Entity shall answer a complaint within 15 days.")
    m.text("(2) The Regulated Entity shall appoint a Principal Nodal Officer.")
    m.text("*****")

    m.new_page()
    m.text("Annex", bold=True)
    m.text("Complaint Form")
    m.text("1. Name of the jar holder: ....................")
    m.text("2. Name of the lantern bank: ....................")
    m.c.save()


def make(folder) -> tuple:
    folder = pathlib.Path(folder)
    settlement(folder / SETTLEMENT)
    transfer(folder / TRANSFER)
    scheme(folder / SCHEME)
    return folder / SETTLEMENT, folder / TRANSFER, folder / SCHEME


if __name__ == "__main__":
    print("wrote", *make(pathlib.Path(__file__).parent))
