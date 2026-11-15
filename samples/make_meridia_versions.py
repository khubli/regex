"""Build the earlier versions of the invented Meridia Master Direction.

    python samples/make_meridia_versions.py [output folder]

`meridia-lantern-directions.html` is the page as updated on September 01, 2031.
A central bank keeps every earlier version of such a page; this script rebuilds
the three before it by undoing the invented amendments in `entries/`, so the
tests can apply them in order:

    as issued        March 3, 2031
    June 01, 2031    first amendment: a temporary relaxation, by footnote, on 5(3) and 5(4)
    July 20, 2031    third amendment: moves the end date in those footnotes
    (the sample)     second amendment, issued before the third but in effect later:
                     replaces 4(2) and inserts 5(2)(iii)

Like the real pages, each version renumbers its amendment endnotes.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
SOURCE = HERE / "meridia-lantern-directions.html"


def _swap(html: str, pairs) -> str:
    for old, new, count in pairs:
        if html.count(old) != count:
            raise ValueError("expected %d of %r in the sample, found %d" % (count, old[:40], html.count(old)))
        html = html.replace(old, new)
    return html


def versions() -> dict:
    """Label -> page bytes, oldest first."""
    september = SOURCE.read_text(encoding="utf-8")
    july = _swap(september, [
        ("(Updated as on September 01, 2031)", "(Updated as on July 20, 2031)", 1),
        ('<p>(2) <sup><a href="#FMPi">i</a></sup>The rates on offer shall be the same at every branch and shall be shown '
         'on the bank’s website before a jar is opened.</p>',
         "<p>(2) The rates on offer shall be the same at every branch.</p>", 1),
        ('<p><sup><a href="#FMPii">ii</a></sup>(iii) A bank may pay a different rate on a bulk jar that carries a higher '
         'run-off weight.</p>\n', "", 1),
        ('<p class="footnote"><sup>i</sup> Substituted with effect from September 01, 2031, by the Lantern Banks (Interest '
         'on Savings Jars) Second Amendment Directions, 2031.</p>\n', "", 1),
        ('<p class="footnote"><sup>ii</sup> Inserted with effect from September 01, 2031, by the Second Amendment '
         'Directions, 2031.</p>\n', "", 1),
        ('<sup><a href="#Fiii">iii</a></sup>', '<sup><a href="#Fi">i</a></sup>', 1),
        ('<p class="footnote"><sup>iii</sup>', '<p class="footnote"><sup>i</sup>', 1),
    ])
    june = _swap(july, [
        ("(Updated as on July 20, 2031)", "(Updated as on June 01, 2031)", 1),
        ('<sup><a href="#Fi">i</a></sup>', "", 1),
        ('<p class="footnote"><sup>i</sup> Substituted with effect from July 20, 2031, by the Third Amendment Directions, '
         '2031.</p>\n', "", 1),
        ("August 15, 2031", "September 30, 2031", 2),
    ])
    issued = _swap(june, [
        ("<br>(Updated as on June 01, 2031)", "", 1),
        ('<sup><a href="#F1">1</a></sup>', "", 1),
        ('<p><sup>1</sup> The limit in this sub-paragraph is lifted for new jars of two years and above from June 1, 2031 '
         'until September 30, 2031.</p>\n', "", 1),
        ('<sup><a href="#F2">2</a></sup>', "", 1),
        ('<p><sup>2</sup> The ceiling for new foreign-coin jars of two years and above is lifted from June 1, 2031 until '
         'September 30, 2031.</p>\n', "", 1),
    ])
    return {"as issued": issued.encode(), "June 01, 2031": june.encode(), "July 20, 2031": july.encode(),
            "September 01, 2031": september.encode()}


def make(folder) -> list:
    folder = pathlib.Path(folder)
    out = []
    for i, (label, body) in enumerate(versions().items()):
        path = folder / ("meridia-v%d-%s.html" % (i, label.replace(",", "").replace(" ", "-").lower()))
        path.write_bytes(body)
        out.append(path)
    return out


if __name__ == "__main__":
    for p in make(sys.argv[1] if len(sys.argv) > 1 else HERE / "versions"):
        print(p)
