import unittest

from regex_job import normalise
from regex_job.model import Footnote, Unit


class NormaliseTest(unittest.TestCase):
    def test_key_ignores_spacing_punctuation_and_case(self):
        self.assertEqual(normalise.key("Rates  shall not\xa0be ‘bargained’ over ."), normalise.key("rates shall not be bargained over"))

    def test_key_keeps_digits(self):
        self.assertNotEqual(normalise.key("until 30 June"), normalise.key("until 31 June"))

    def test_hash_covers_tables_and_footnotes(self):
        base = Unit(id="5(4)", parent="5", level=2, text="The ceiling shall be as under:")
        with_table = Unit(id="5(4)", parent="5", level=2, text=base.text, tables=[[["One year", "200 points"]]])
        with_note = Unit(id="5(4)", parent="5", level=2, text=base.text, footnotes=[Footnote("2", "Lifted until August.")])
        self.assertEqual(len({normalise.unit_hash(u) for u in (base, with_table, with_note)}), 3)

    def test_footnote_mark_is_not_part_of_the_hash(self):
        a = Unit(id="1", parent=None, level=1, text="x", footnotes=[Footnote("1", "Lifted.")])
        b = Unit(id="1", parent=None, level=1, text="x", footnotes=[Footnote("7", "Lifted.")])
        self.assertEqual(normalise.unit_hash(a), normalise.unit_hash(b))

    def test_document_hash_depends_on_ids_and_order(self):
        a, b = Unit(id="1", parent=None, level=1, text="one"), Unit(id="2", parent=None, level=1, text="two")
        self.assertNotEqual(normalise.document_hash([a, b]), normalise.document_hash([b, a]))


if __name__ == "__main__":
    unittest.main()
