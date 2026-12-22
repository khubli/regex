"""Generate saltmarsh-cargo-log-rules.pdf: an invented set of statutory rules, amendments worked in.

Everything in it is made up ("the Saltmarsh Watch Office", "wharf keepers", "cargo logs"). It copies the
shape of the consolidated rules a financial intelligence unit publishes, so the FIU-IND parser meets the same
cases: a gazette opening with the number and date and a raised "st"; rule titles on the number's line, and
centred on lines of their own (one wrapping, one with the dash on the next line); sub-rules and clauses, with
inserted ones ("(1-A)", "[ab]", "(BA)", "(iii-a)", rules "3A." and "4-A."); lists inside a clause; provisos of
a clause and of a sub-rule; a wrapped line that opens like a sub-rule ("(1) of section 11") and one that opens
like a clause ("(b) of sub-rule"); a clause printed after the sub-rule that follows its list; a list's first
clause on its sub-rule's line; omitted text ("[* * *]") and an omitted rule; an annexure of lettered steps;
and a line of asterisks at the end. Lines are placed by hand, so the output is the same every run.

saltmarsh-cargo-log-rules-amended.pdf is the same file after an amendment the watch office worked in with no
notice: sub-rule 3(2) reworded and 3(3) inserted.

The PDFs are not committed (this repo ignores every *.pdf). To look at them yourself:

    python make_saltmarsh_pdf.py            # writes them next to this script
"""
import pathlib

from reportlab.pdfgen import canvas

W, H = 595.2, 841.6
BODY, RAISED, LEAD = 12, 7, 17
NAME = "saltmarsh-cargo-log-rules.pdf"
AMENDED = "saltmarsh-cargo-log-rules-amended.pdf"
# where a line starts: a wrapped line, a sub-rule, a clause, a list inside a clause, a wrapped line of one
WRAP, SUB, CLAUSE, INNER, DEEP = 110, 125, 139, 155, 170


def lines(amended):
    yield 260, "EXTRAORDINARY"
    yield 117, "The Prevention of Smuggling (Keeping of Cargo Logs) Rules, 2019"
    yield 230, "New Port, dated the 4|th| March, 2019"
    yield 147, "G.S.R.71(E).— In exercise of the powers conferred by [section 9] of the"
    yield WRAP, "Smuggling Act, 2017 (4 of 2017), the Harbour Council makes these rules, namely: —"
    yield SUB, "1. Short title and commencement. —(1) These rules may be called the"
    yield WRAP, "[Prevention of Smuggling (Keeping of Cargo Logs) Rules], 2019."
    yield SUB, "(2) They come into force on the day they are printed in the Harbour Gazette."
    yield SUB, "2. Definitions.—(1) In these rules, unless the context otherwise requires,—"
    yield CLAUSE, "(a) “Act” means the Smuggling Act, 2017 (4 of 2017);"
    yield CLAUSE, "[(aa] “berth” has the meaning given to it in clause"
    yield DEEP - 16, "(b) of sub-section (1) of section 2 of the Act;]"
    yield CLAUSE, "[ab] “buoy” [* * *]"
    yield CLAUSE, "(b) “keeper” means a person who keeps a wharf and includes—"
    yield INNER, "(i) a partner in a firm that keeps one; and"
    yield INNER, "[(ii) a person named by the Watch Office:]"
    yield INNER, "[Provided that a night guard is not a keeper;]"
    yield CLAUSE, "(c) “cargo” means goods landed at a wharf."
    yield SUB, "(2) Words not defined here have the meaning the Act gives them."
    yield CLAUSE, "[d]) “odd lot” means cargo of less than ten crates."
    yield 211, "3. Keeping of cargo logs (form and"
    yield 260, "manner)."
    yield WRAP, "—(1) Every keeper shall log each landing with the particulars in sub-section"
    yield DEEP, "(1) of section 11 of the Act, and shall log—"
    yield CLAUSE, "(A) every landing of more than one hundred crates;"
    yield CLAUSE, "(B) every landing by night;"
    yield CLAUSE, "[(BA) every landing in fog;]"
    yield CLAUSE, "(C) every odd landing, by way of:—"
    yield INNER, "(i) a boat with no name;"
    yield DEEP, "(a) painted over, or"
    yield DEEP, "(b) never painted; or"
    yield INNER, "(ii) a boat with two names."
    yield SUB, "Provided that a keeper may log landings in fog the next morning."
    yield SUB, "[(1-A) A keeper shall sign each page of the log.]"
    if amended:
        yield SUB, "(2) The log shall be kept for eight years from the last landing"
    else:
        yield SUB, "(2) The log shall be kept for five years from the last landing"
    yield WRAP, "entered in it."
    if amended:
        yield SUB, "[(3) A log kept on a computer shall be backed up every day.]"
    yield SUB, "[3A. Groups of wharves.—(1) A keeper of two or more wharves shall keep one sub-"
    yield WRAP, "log for each."
    yield SUB, "4. Old logs.—[* * *] (Omitted)"
    yield WRAP, "page", "new"
    yield 214, "[4-A. Reports to the"
    yield WRAP, "Watch Office.—(1) A keeper shall report to the Watch Office,— (a) each odd landing by the 7th"
    yield DEEP - 16, "day of the next month;"
    yield CLAUSE, "(b) each landing by night within three days."
    yield SUB, "(2)(i) A report shall be in writing."
    yield SUB, "Explanation.—For the purpose of this clause, a signal lamp is not writing."
    yield SUB, "(ii) The Watch Office may ask for—"
    yield CLAUSE, "(a) the log; and"
    yield CLAUSE, "(b) the crate marks."
    yield SUB, "(iii) A keeper shall answer within a week."
    yield CLAUSE, "[(iii-a) In a storm the week is a fortnight.]"
    yield SUB, "5. Interpretation.—If a question arises about these rules, the Harbour Council"
    yield WRAP, "decides it."
    yield 278, "ANNEXURE 1"
    yield 240, "Steps to log a landing"
    yield CLAUSE, "A. The keeper shall count the crates before the boat leaves the"
    yield DEEP - 13, "(OLD) berth."
    yield CLAUSE, "B. The keeper shall check that—"
    yield INNER, "(i) the marks match the bill; and"
    yield INNER, "(ii) the bill is signed."
    yield 278, "*********"


def build(out, amended=False):
    c = canvas.Canvas(str(out), pagesize=(W, H), invariant=1)
    c.setTitle("Cargo log rules (invented sample)")
    y = H - 74
    for line in lines(amended):
        if len(line) == 3 or y < 60:
            c.showPage()
            y = H - 74
            if len(line) == 3:
                continue
        x, text = line
        for i, part in enumerate(text.split("|")):       # |th| is raised
            size = RAISED if i % 2 else BODY
            c.setFont("Times-Roman", size)
            c.drawString(x, y + (5 if i % 2 else 0), part)
            x += c.stringWidth(part, "Times-Roman", size)
        y -= LEAD
    c.save()


def make(folder):
    build(pathlib.Path(folder) / NAME)
    build(pathlib.Path(folder) / AMENDED, amended=True)


if __name__ == "__main__":
    make(pathlib.Path(__file__).resolve().parent)
