"""The nightly reader's parts, against invented listings and circulars in samples/listings.

Cases: an index with date rows, a row with no PDF and a title with an entity; a list with a
restricted item, a repeat, a title with no financial year and an item that is not a circular;
list shapes that must fail; the polite fetcher's one retry and its refusal of 4xx and block
pages; a notification page read into lines; JSON pulled out of a wrapped reply and a reply
that fails the schema; a draft checked against the baseline's paragraph ids; a draft written
as TOML and read back; an AI-drafted amendment entered with awaiting paragraphs, then applied
when the published version arrives.
"""
import copy
import io
import json
import pathlib
import sqlite3
import tempfile
import unittest
import urllib.error

from regex_job import amend, draft, entry, llm, load, rbi_html, reader, sources, structure
from tests.util import ENTRIES, SAMPLES, SCHEMAS, rbi_versions

LISTINGS = SAMPLES / "listings"


class ListTest(unittest.TestCase):
    def test_rbi_index(self):
        items = sources.parse_rbi_index((LISTINGS / "meridia-index.html").read_bytes())
        self.assertEqual([(i.key, i.listed) for i in items],
                         [("rbi:9102", "2031-08-14"), ("rbi:9101", "2031-08-12"), ("rbi:9100", "2031-08-12")])
        self.assertTrue(items[0].title.startswith("Lantern Banks (Interest on Savings Jars) Fourth"))
        self.assertEqual(items[2].title, "Savings Jars for Lantern Keepers – Opening Hours")
        self.assertEqual(items[0].extra["pdf"], "https://docs.example.invalid/notification/PDFs/X1.PDF")
        self.assertIsNone(items[2].extra["pdf"])
        self.assertIn("NotificationUser.aspx?Id=9102", items[0].doc_url)

    def test_rbi_index_that_changed_shape_fails(self):
        with self.assertRaises(sources.SourceError):
            sources.parse_rbi_index("<html><body><p>We have moved.</p></body></html>")

    def test_npci_list(self):
        items, total = sources.parse_npci_list((LISTINGS / "tidepay-list.json").read_bytes())
        self.assertEqual(total, 5)
        by_id = {i.extra["list_id"]: i for i in items}
        self.assertIsNone(by_id[800].doc_url)                     # restricted: listed without a document
        self.assertTrue(by_id[801].doc_url.endswith("/uploads/HPC_OC_14_Refund_timelines_a1b2c3.pdf"))
        self.assertEqual(by_id[801].key, by_id[798].key)          # the same circular listed twice
        self.assertEqual(len(sources.dedupe(items)), 4)
        self.assertIsNone(by_id[797].number)                      # not an operating circular

    def test_sebi_list(self):
        items = sources.parse_sebi_list((LISTINGS / "harbourline-circulars.html").read_bytes())
        self.assertEqual([(i.key, i.listed) for i in items], [("sebi:9203", "2031-03-21"), ("sebi:9202", "2031-03-14"),
                                                              ("sebi:9201", "2031-03-07")])     # the repeat is dropped
        self.assertEqual(items[2].title, "Amendment to Master Circular for Wharf Brokers – client funds")
        self.assertEqual(items[1].url, "https://www.sebi.gov.in/legal/circulars/mar-2031/review-of-the-framework-for-lighthouse-funds_9202.html")
        self.assertEqual(items[0].extra["kind"], "circulars")

    def test_fiu_news(self):
        items = sources.parse_fiu_news((LISTINGS / "saltmarsh-news.html").read_bytes())
        self.assertEqual([(i.key, i.listed) for i in items],
                         [("fiu-ind:lanterntender12112031", "2031-11-12"), ("fiu-ind:lanterntenderappendix12112031", "2031-11-12"),
                          ("fiu-ind:addendum", "2031-11-01"),          # no date in its name: the month it is listed under
                          ("fiu-ind:wk05112031", "2031-11-05"), ("fiu-ind:fog-notice-2012031", "2031-10-01")])
        self.assertEqual(items[0].title, "Tender for lantern oil")     # the size is not part of the title
        self.assertEqual(items[1].title, "Appendix A")                 # an unclosed link does not take the next one's text
        self.assertEqual(items[3].title, "2nd revision of the circular for registration of wharf keepers")
        self.assertEqual(items[4].doc_url, "https://fiuindia.gov.in/pdfs/quicklinks/Fog%20Notice%202012031.pdf")

    def test_fiu_downloads_adds_what_the_news_leaves_out(self):
        pages = {sources.FIU_NEWS: "saltmarsh-news.html", sources.FIU_DOWNLOADS: "saltmarsh-downloads.html"}

        class Site:
            def get(self, url, **kw):
                return (LISTINGS / pages[url]).read_bytes()
        items = sources.list_fiu(Site())
        self.assertEqual([i.key for i in items][5:], ["fiu-ind:log-format-guide-3-1", "fiu-ind:guidelines-groups"])
        self.assertEqual(items[5].doc_url, "https://fiuindia.gov.in/pdfs/downloads/Log%20Format%20Guide%203.1.pdf")
        self.assertIsNone(items[6].listed)
        self.assertEqual(items[3].listed, "2031-11-05")                # on both pages: What's New is kept

    def test_fiu_pages_that_changed_shape_fail(self):
        moved = "<html><body><p>We have moved.</p></body></html>"
        news = (LISTINGS / "saltmarsh-news.html").read_text()
        for page in (moved, news.replace(".pdf", ".aspx"), news.replace("<b>November 2031</b>", "<b>Latest</b>")):
            with self.assertRaises(sources.SourceError):
                sources.parse_fiu_news(page)
        with self.assertRaises(sources.SourceError):
            sources.parse_fiu_downloads(moved)

    def test_sebi_list_that_changed_shape_fails(self):
        with self.assertRaises(sources.SourceError):
            sources.parse_sebi_list("<html><table><tr><td>Nothing here</td></tr></table></html>")
        with self.assertRaises(sources.SourceError):         # a circular row with no date
            sources.parse_sebi_list('<table><tr><td><a href="/legal/circulars/mar-2031/x_1.html">X</a></td></tr></table>')

    def test_sebi_row_that_links_straight_to_a_pdf(self):
        # 9 Dec 2026: a row linked to the PDF itself, with no circular page and no id. The parser used to
        # skip such a row without a word; now it is read, keyed on the file, and any other link fails the list.
        page = (LISTINGS / "harbourline-circulars.html").read_text().replace("<tbody>", """<tbody>
<tr role="row" class="odd"><td>Mar 28, 2031</td><td><a href="https://www.sebi.gov.in/sebi_data/commondocs/mar-2031/Extension%20of%20tide%20table%20deadlines_p.pdf" target="_blank" class="points"> Extension of tide table deadlines for harbour pilots</a></td></tr>""")
        items = sources.parse_sebi_list(page)
        self.assertEqual([i.key for i in items][:2], ["sebi:file-mar-2031-extension-of-tide-table-deadlines-p", "sebi:9203"])
        self.assertEqual(items[0].doc_url, "https://www.sebi.gov.in/sebi_data/commondocs/mar-2031/Extension%20of%20tide%20table%20deadlines_p.pdf")
        self.assertEqual((items[0].listed, items[0].title), ("2031-03-28", "Extension of tide table deadlines for harbour pilots"))
        self.assertEqual(items[0].extra, {"kind": "circulars", "file": True})
        odd = page.replace("/sebi_data/commondocs/mar-2031/Extension%20of%20tide%20table%20deadlines_p.pdf", "/tides/newest")
        with self.assertRaisesRegex(sources.SourceError, "the row dated Mar 28, 2031 links to no circular page"):
            sources.parse_sebi_list(odd)

    def test_sebi_page_gives_the_pdf_not_the_viewer(self):
        url = sources.sebi_pdf_url((LISTINGS / "harbourline-circular-page.html").read_bytes())
        self.assertEqual(url, "https://www.sebi.gov.in/sebi_data/attachdocs/mar-2031/1931234567890.pdf")
        with self.assertRaises(sources.SourceError):
            sources.sebi_pdf_url("<html><p>No file</p></html>")

    def test_sebi_number_and_date_from_the_pdf_text(self):
        got = reader.sebi_circular("[page 1]\nCIRCULAR\nHSB/HO/WBD/WBD-PoD/P/CIR/2031/52 March 07, 2031\nTo,\nAll wharf brokers")
        self.assertEqual(got, {"number": "HSB/HO/WBD/WBD-PoD/P/CIR/2031/52", "issued": "2031-03-07"})
        got = reader.sebi_circular("CIRCULAR\nHSB/HO/WBD/P/CIR/2031/53\nMarch 9, 2031")
        self.assertEqual(got["issued"], "2031-03-09")
        self.assertEqual(reader.sebi_circular("no number here"), {"number": None, "issued": None})

    def test_sebi_2026_numbering_wins_over_a_cited_older_circular(self):
        text = ("[page 1]\nCIRCULAR\nHO/38/14/(25)2031-WBD-POD3 March 25, 2031\nTo,\nAll wharf brokers\n"
                "Ref: HSB/HO/WBD/SECFATF/P/CIR/2028/169 (Master Circular on Know Your Client)")
        self.assertEqual(reader.sebi_circular(text), {"number": "HO/38/14/(25)2031-WBD-POD3", "issued": "2031-03-25"})
        text = ("Subject: review of wharf margins, see Master Circular HSB/HO/WBD/P/CIR/2028/12\n"
                "Circular No. HO/47/16/14(3)2031-WBD-POD1/I/25885/2031\nMarch 17, 2031")
        self.assertEqual(reader.sebi_circular(text),
                         {"number": "HO/47/16/14(3)2031-WBD-POD1/I/25885/2031", "issued": "2031-03-17"})
        got = reader.sebi_circular("(HO/24/13/(1)2031-WBD-POD-2/I/25242/2031)\nNovember 5, 2031")
        self.assertEqual(got["number"], "HO/24/13/(1)2031-WBD-POD-2/I/25242/2031")
        got = reader.sebi_circular("HO/(320)2031-WBD-POD2/I/24141/2031\nRef: HSB/HO/WBD/P/CIR/2028/12")
        self.assertEqual(got["number"], "HO/(320)2031-WBD-POD2/I/24141/2031")

    def test_npci_numbers(self):
        cases = {("UPI | OC No. 186A | FY 2026-27 | x", None): "NPCI/UPI/OC-186A/2026-27",
                 ("UPI OC-229A_ ISD GSTIN", "FY 26-27"): "NPCI/UPI/OC-229A/2026-27",
                 ("UPI | OC 141 E | FY 26-27 | P", None): "NPCI/UPI/OC-141E/2026-27",
                 ("UPI |OC-128A | FY26-27  Add", None): "NPCI/UPI/OC-128A/2026-27",
                 ("UPI | OC No. 233 | FY 2026–27 | I", None): "NPCI/UPI/OC-233/2026-27",
                 ("UPI | OC No. 230 A | FY 2025-26 | A", None): "NPCI/UPI/OC-230A/2025-26",
                 ("UPI | OC 241 | FY 26-27 | Revision", None): "NPCI/UPI/OC-241/2026-27",
                 ("UPI Consolidated Circular", "FY 26-27"): None}
        for (title, label), want in cases.items():
            self.assertEqual(sources.npci_number(title, label), want, title)

    def test_npci_list_that_changed_shape_fails(self):
        for body in (b"<html>Access Denied</html>", b'{"status":200,"data":{"files":[]}}',
                     b'{"status":200,"data":{"totalCount":1,"files":[{"id":1}]}}',
                     b'{"status":200,"data":{"totalCount":1,"files":[{"id":1,"fileName":"x","media":"not json"}]}}'):
            with self.assertRaises(sources.SourceError):
                sources.parse_npci_list(body)


class FakeResponse(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener(answers):
    calls = []

    def open_(req, timeout):
        calls.append(req)
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        status, body = a
        if status != 200:
            raise urllib.error.HTTPError(req.full_url, status, "x", {}, io.BytesIO(body))
        return FakeResponse(body)
    return open_, calls


class FetcherTest(unittest.TestCase):
    def fetcher(self, answers):
        open_, calls = opener(answers)
        slept = []
        f = sources.Fetcher(delay=5, opener=open_, sleep=slept.append, log=lambda line: None)
        return f, calls, slept

    def test_one_retry_after_a_fixed_delay_only_when_asked(self):
        f, calls, slept = self.fetcher([(503, b"busy"), (200, b"{}")])
        self.assertEqual(f.get("https://x.invalid/a", retry_once_after=65), b"{}")
        self.assertIn(65, slept)
        f, calls, slept = self.fetcher([(503, b"busy")])
        with self.assertRaises(sources.FetchError):
            f.get("https://x.invalid/a")
        self.assertEqual(len(calls), 1)

    def test_a_second_failure_or_a_4xx_fails(self):
        f, calls, _ = self.fetcher([TimeoutError(), TimeoutError()])
        with self.assertRaises(sources.FetchError):
            f.get("https://x.invalid/a", retry_once_after=65)
        self.assertEqual(len(calls), 2)
        f, calls, _ = self.fetcher([(403, b"no")])
        with self.assertRaises(sources.FetchError):
            f.get("https://x.invalid/a", retry_once_after=65)
        self.assertEqual(len(calls), 1)                # a 4xx is never retried

    def test_block_page_is_refused_and_user_agent_is_honest(self):
        f, calls, _ = self.fetcher([(200, b"<html><title>Access Denied</title></html>")])
        with self.assertRaises(sources.FetchError):
            f.get("https://x.invalid/a")
        self.assertIn("regex", calls[0].get_header("User-agent"))


class ReaderTest(unittest.TestCase):
    def test_notification_page(self):
        n = reader.rbi_notification((LISTINGS / "meridia-notification.html").read_bytes())
        self.assertEqual(n["number"], "CBM/2031-32/91")
        self.assertEqual(n["issued"], "2031-08-14")
        self.assertTrue(n["title"].startswith("Lantern Banks"))
        lines = n["text"].splitlines()
        self.assertIn("[footnote] [^1] The website must show the rate in the first screen.", lines)
        self.assertIn("(ii) Banks shall comply by October 1, 2031.", lines)
        self.assertIn("| Small | 3% |", lines)
        self.assertNotIn("menu", n["text"])

    def test_pdf_with_too_little_text_counts_as_a_scan(self):
        from tests.util import npci_sample
        self.assertGreater(len(reader.pdf_text(npci_sample())), 1000)


ANSWER = {
    "relevance": "amends_baseline", "relevance_reason": "amends paragraph 4(2) of the Directions", "baseline": "CBM/DOR/2031-32/41",
    "circular": {"number": "CBM/2031-32/91", "title": "Lantern Banks (Interest on Savings Jars) Fourth Amendment Directions, 2031",
                 "issued": "2031-08-14", "type": "amendment", "restricted": False},
    "entry": {"title": "Jar rates shown on the first screen",
              "what_changed": {"lead": "The jar rate must be on the first screen of the website (4(2), replaced).",
                               "themes": [], "key_numbers": []},
              "system_impact": ["Move the rate page to the landing screen."], "who_must_act": ["Lantern Banks"],
              "products": [{"product": "term deposits", "topic": "Disclosures"}],
              "timeline": {"draft": None, "comments_until": None, "effective": "2031-10-01", "comply_by": "2031-10-01", "expires": None},
              "paragraphs": [{"id": "4(2)", "operation": "substitute", "scope": "paragraph", "clause": "2", "effective": None}],
              "links": [{"kind": "refers to", "number": "CBM/2031-32/77"}]},
}
ITEM = {"source": "rbi", "key": "rbi:9102", "title": "Lantern Banks ... Fourth Amendment", "url": "https://example.invalid/9102",
        "listed": "2031-08-14"}


class LLMTest(unittest.TestCase):
    def test_json_is_pulled_out_of_a_wrapped_reply(self):
        self.assertEqual(llm.extract_json('Here it is:\n```json\n{"a": {"b": 1}}\n```'), {"a": {"b": 1}})
        with self.assertRaises(llm.LLMError):
            llm.extract_json("no json here {")

    def test_a_reply_that_fails_the_schema_is_asked_for_once_more(self):
        p = llm.Fake([{"relevance": "maybe"}, ANSWER])
        self.assertEqual(p.complete("x", draft.SCHEMA)["relevance"], "amends_baseline")
        self.assertIn("not valid", p.calls[1][0])
        p = llm.Fake([{"relevance": "maybe"}, {"relevance": "still"}])
        with self.assertRaises(llm.LLMError):
            p.complete("x", draft.SCHEMA)

    def test_a_schema_failure_names_the_place_not_the_text(self):
        # The error reaches the logs, so it never quotes the answer (which may echo the regulator's words).
        schema = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string", "maxLength": 5}}}}
        p = llm.Fake([{"lines": ["ok", "a secret sentence"]}] * 2)
        with self.assertRaises(llm.LLMError) as e:
            p.complete("x", schema)
        self.assertIn("lines[1]", str(e.exception))
        self.assertIn("maxLength", str(e.exception))
        self.assertNotIn("secret", str(e.exception))
        self.assertNotIn("secret", p.calls[1][0].split("not valid")[1])

    def test_provider_is_a_setting(self):
        self.assertIsInstance(llm.from_env({"REGEX_LLM_PROVIDER": "anthropic"}), llm.Anthropic)
        self.assertEqual(llm.from_env({}).name, "claude_cli")
        with self.assertRaises(llm.LLMError):
            llm.from_env({"REGEX_LLM_PROVIDER": "openrouter"})       # needs a model
        with self.assertRaises(llm.LLMError):
            llm.from_env({"REGEX_LLM_PROVIDER": "nope"})


def context(*, kyc=False):
    doc = rbi_html.parse(list(rbi_versions().values())[2])
    out = {"baselines": [{"source": "rbi", "number": doc.number, "title": doc.title, "ids": [u.id for u in doc.units],
                          "products": ["casa", "term deposits"], "scope": "any circular on what lantern banks must do for jars"}],
           "topics": ["interest rates", "disclosures"]}
    if kyc:
        k = rbi_html.parse((SAMPLES / "meridia-lantern-customer-directions.html").read_bytes())
        out["baselines"].append({"source": "rbi", "number": k.number, "title": k.title, "ids": [u.id for u in k.units],
                                 "products": ["kyc and aml"]})
    return out


class DraftTest(unittest.TestCase):
    def test_draft_is_checked_and_shaped_as_an_entry(self):
        p = llm.Fake([ANSWER])
        out = draft.draft(p, ITEM, "the circular text", context())
        self.assertEqual(out["decision"], "drafted")
        self.assertEqual(out["flags"], [])
        e = out["entry"]
        self.assertEqual(e["slug"], "cbm-2031-32-91")
        self.assertEqual(e["awaiting"], [{"id": "4(2)", "operation": "substitute", "scope": "paragraph", "clause": "2"}])
        self.assertEqual(e["review_state"], "ai_drafted")
        self.assertEqual((e["provider"], e["model"], e["prompt_version"]), ("fake", "fake-1", draft.PROMPT_VERSION))
        self.assertEqual(e["who_must_act"], ["lantern banks"])
        self.assertEqual(e["products"], [{"product": "term deposits", "topic": "disclosures"}])
        prompt = p.calls[0][0]
        self.assertIn("5(2)(ii)", prompt)                 # the baseline's ids are given
        self.assertIn("the circular text", prompt)

    def test_the_parts_are_joined_into_the_page_shape(self):
        a = copy.deepcopy(ANSWER)
        a["entry"]["what_changed"] = {
            "lead": "Jar rates move to the first screen from 1 Oct 2031 (4(2), replaced).",
            "themes": [{"heading": "Screens", "points": ["The rate shows before sign-in.", "Old rates stay in a history page."]}],
            "key_numbers": [{"what": "Days to update a rate", "before": None, "now": "1 working day"}]}
        a["entry"]["system_impact"] = ["Move the rate page.", "Keep a rate history."]
        out = draft.check(a, ITEM, context())
        e = out["entry"]
        self.assertEqual(out["flags"], [])
        self.assertEqual(e["what_changed"].split("\n\n")[1], "Screens:\n- The rate shows before sign-in.\n- Old rates stay in a history page.")
        self.assertIn("| Days to update a rate | none | 1 working day |", e["what_changed"])
        self.assertEqual(e["system_impact"], "- Move the rate page.\n- Keep a rate history.")
        self.assertEqual([b["kind"] for b in structure.parse(e["what_changed"])], ["p", "h", "ul", "h", "table"])
        a["entry"]["what_changed"]["lead"] = "word " * 60 + "(4(2))"
        a["entry"]["system_impact"] = []
        out = draft.check(a, ITEM, context())
        self.assertEqual(out["flags"], ["the lead runs to 62 words"])
        self.assertIsNone(out["entry"]["system_impact"])

    def test_unknown_paragraphs_are_refused(self):
        bad = copy.deepcopy(ANSWER)
        bad["entry"]["paragraphs"][0]["id"] = "44(9)"
        with self.assertRaises(draft.DraftError):
            draft.check(bad, ITEM, context())
        bad["entry"]["paragraphs"][0].update(id="4(9)(ii)", operation="insert")     # parent 4(9) does not exist
        with self.assertRaises(draft.DraftError):
            draft.check(bad, ITEM, context())
        ok = copy.deepcopy(ANSWER)
        ok["entry"]["paragraphs"][0].update(id="4(9)", operation="insert")          # parent 4 does
        out = draft.check(ok, ITEM, context())
        self.assertEqual(out["flags"], ["what_changed does not cite 4(9)"])

    def test_a_draft_that_fails_the_check_is_asked_for_once_more(self):
        # 15 Dec 2026: a circular rewrote a paragraph with more sub-paragraphs than before, and the model called
        # the new ones substitutes. It is now told why once, in the same run, instead of failing three nights.
        bad = copy.deepcopy(ANSWER)
        bad["entry"]["paragraphs"][0].update(id="4(9)", operation="substitute")
        good = copy.deepcopy(ANSWER)
        good["entry"]["paragraphs"][0].update(id="4(9)", operation="insert")
        good["entry"]["what_changed"]["lead"] += " (4(9))"
        p = llm.Fake([bad, good])
        out = draft.draft(p, ITEM, "the circular text", context())
        self.assertEqual(out["entry"]["awaiting"][0]["id"], "4(9)")
        self.assertEqual(len(p.calls), 2)
        self.assertIn("substitute of 4(9), which is not a paragraph", p.calls[1][0])
        p = llm.Fake([bad, bad])
        with self.assertRaisesRegex(draft.DraftError, "substitute of 4\\(9\\)"):
            draft.draft(p, ITEM, "the circular text", context())

    def test_a_topic_not_in_the_map_is_flagged(self):
        a = copy.deepcopy(ANSWER)
        a["entry"]["products"].append({"product": "term deposits", "topic": "Rate Cards"})
        out = draft.check(a, ITEM, context())
        self.assertEqual(out["flags"], ["new topic 'rate cards' for term deposits: add it to the topic map or change it"])

    def test_not_relevant_and_restricted(self):
        out = draft.check(dict(ANSWER, relevance="not_relevant", entry=None), ITEM, context())
        self.assertEqual((out["decision"], out["entry"]), ("not relevant", None))
        r = copy.deepcopy(ANSWER)
        r["circular"]["restricted"] = True
        out = draft.check(r, dict(ITEM, source="rbi"), context())
        self.assertEqual(out["decision"], "listed only")
        self.assertEqual(out["entry"]["circular"]["access"], "restricted")

    def test_a_regulator_with_two_baselines(self):
        p = llm.Fake([ANSWER])
        out = draft.draft(p, ITEM, "the circular text", context(kyc=True))
        self.assertEqual(out["entry"]["baseline"], "CBM/DOR/2031-32/41")
        prompt = p.calls[0][0]
        self.assertIn("Paragraph ids of CBM/DOR/2031-32/64", prompt)          # both baselines' ids are given
        self.assertIn("Paragraph ids of CBM/DOR/2031-32/41", prompt)
        self.assertIn("- kyc and aml: the rules in", prompt)                   # and what each covers
        self.assertIn("- casa and term deposits: the rules in", prompt)
        self.assertIn("and any circular on what lantern banks must do for jars", prompt)
        self.assertEqual(draft.schema_for(context(kyc=True))["properties"]["entry"]["properties"]["products"]["items"]["properties"]
                         ["product"]["enum"], ["casa", "kyc and aml", "term deposits"])
        kyc = copy.deepcopy(ANSWER)
        kyc["baseline"] = "CBM/DOR/2031-32/64"
        kyc["entry"]["products"] = [{"product": "kyc and aml", "topic": None}]
        kyc["entry"]["paragraphs"][0]["id"] = "4(2)"                           # 4(2) is in both; checked against the one named
        kyc["entry"]["what_changed"] = "Other holders are looked at every ten years (4(2), replaced)."
        self.assertEqual(draft.check(kyc, ITEM, context(kyc=True))["entry"]["baseline"], "CBM/DOR/2031-32/64")
        kyc["entry"]["paragraphs"][0]["id"] = "5(2)(ii)"                       # in the deposits baseline only
        with self.assertRaisesRegex(draft.DraftError, "not a paragraph of CBM/DOR/2031-32/64"):
            draft.check(kyc, ITEM, context(kyc=True))
        with self.assertRaisesRegex(draft.DraftError, "does not say which of the 2"):
            draft.check(dict(ANSWER, baseline=None), ITEM, context(kyc=True))
        with self.assertRaisesRegex(draft.DraftError, "not a loaded rbi baseline"):
            draft.check(dict(ANSWER, baseline="CBM/DOR/2031-32/99"), ITEM, context(kyc=True))
        self.assertEqual(draft.check(dict(ANSWER, baseline=None), ITEM, context())["entry"]["baseline"],
                         "CBM/DOR/2031-32/41")                                  # one baseline: null means that one

    def test_a_product_no_map_covers_is_refused(self):
        a = copy.deepcopy(ANSWER)
        a["entry"]["products"] = [{"product": "kyc and aml", "topic": None}]
        with self.assertRaisesRegex(draft.DraftError, "not covered"):
            draft.check(a, ITEM, context())

    def test_a_product_with_no_rulebook(self):
        """[reader] products_without_rules (IMPS has no consolidated circular): a standalone entry may name it."""
        ctx = dict(context(), products_without_rules=["imps"])
        self.assertEqual(draft.products_of(ctx), ["casa", "term deposits", "imps"])
        self.assertIn("- imps: no rulebook is loaded for it", draft.coverage(ctx))
        a = copy.deepcopy(ANSWER)
        a.update(relevance="relevant", baseline=None)
        a["entry"].update(products=[{"product": "imps", "topic": "refunds"}], paragraphs=[],
                          what_changed="Refunds within a day.")
        a["circular"]["number"] = "NPCI/IMPS/OC-14/2031-32"
        out = draft.check(a, dict(ITEM, source="npci", number=None), ctx)
        self.assertEqual(out["entry"]["products"], [{"product": "imps", "topic": "refunds"}])
        self.assertEqual(out["entry"]["slug"], "npci-imps-oc-14-2031")
        with self.assertRaisesRegex(draft.DraftError, "not covered"):
            draft.check(a, dict(ITEM, source="npci", number=None), context())

    def test_the_number_an_npci_circular_prints(self):
        for printed, kept in (("NPCI/IMPS/OC No. 131/2030-2031", "NPCI/IMPS/OC-131/2030-31"),
                              ("NPCI/IMPS/OC No.133/2031\u20132032", "NPCI/IMPS/OC-133/2031-32"),
                              ("NPCI/2030-31/IMPS/132", "NPCI/IMPS/OC-132/2030-31"),
                              ("UPI/OC No. 241 A/2031-32", "NPCI/UPI/OC-241A/2031-32"),
                              ("NPCI/UPI/OC-242/2031-32", "NPCI/UPI/OC-242/2031-32"),
                              ("NPCI/2031-32/NACH/001", "NPCI/2031-32/NACH/001"),
                              ("NPCI / 2025-26 / NACH / Circular no. 28", "NPCI/2025-26/NACH/028"),
                              ("Circular No. 28", None), ("NPCI/UPI/CC/01", None), (None, None)):
            self.assertEqual(sources.npci_printed_number(printed), kept, printed)

    def test_an_inbox_files_number_is_the_one_the_document_prints(self):
        """The year in a number read from a file name is a guess (the year of the upload), so an older circular
        put in the inbox takes the number it prints; NACH's numbers have no OC."""
        ctx = dict(context(), products_without_rules=["imps", "nach"])
        a = copy.deepcopy(ANSWER)
        a.update(relevance="relevant", baseline=None)
        a["entry"].update(products=[{"product": "imps", "topic": None}], paragraphs=[], what_changed="Refunds within a day.",
                          links=[{"kind": "refers to", "number": "NPCI/IMPS/OC No. 9/2029-2030"}])
        item = dict(ITEM, source="npci", number="NPCI/IMPS/OC-14/2031-32", number_guessed=True)
        a["circular"]["number"] = "NPCI/IMPS/OC No. 14/2030-2031"
        out = draft.check(a, item, ctx)
        self.assertEqual((out["entry"]["circular"]["number"], out["entry"]["slug"]), ("NPCI/IMPS/OC-14/2030-31", "npci-imps-oc-14-2030"))
        self.assertEqual(out["entry"]["links"][0]["number"], "NPCI/IMPS/OC-9/2029-30")
        self.assertFalse([f for f in out["flags"] if "number" in f or "file name" in f])
        a["circular"]["number"] = "NPCI/IMPS/OC No. 15/2030-2031"
        self.assertIn("the file name gives NPCI/IMPS/OC-14/2031-32, the document NPCI/IMPS/OC-15/2030-31", draft.check(a, item, ctx)["flags"])
        a["circular"]["number"] = None
        out = draft.check(a, item, ctx)
        self.assertEqual(out["entry"]["circular"]["number"], "NPCI/IMPS/OC-14/2031-32")
        self.assertIn("not read from the document", " ".join(out["flags"]))
        a["circular"]["number"] = "NPCI/2031-32/NACH/001"
        a["entry"]["products"] = [{"product": "nach", "topic": "mandates"}]
        out = draft.check(a, dict(ITEM, source="npci", number=None), ctx)
        self.assertEqual((out["entry"]["circular"]["number"], out["entry"]["slug"]), ("NPCI/2031-32/NACH/001", "npci-nach-001-2031"))

    def test_an_inbox_file_not_named_as_npci_uploads_links_to_its_list(self):
        def item(name):
            return sources.npci_inbox_item({"key": "inbox/npci/" + name, "last_modified": "2031-08-02T04:00:00Z"}, "inbox/npci/")
        self.assertEqual(item("IMPS_OC_14_Refunds_a1b2c3d4e5.pdf").url, "https://www.npci.org.in/uploads/IMPS_OC_14_Refunds_a1b2c3d4e5.pdf")
        old = item("NACH Circular No.001.pdf")
        self.assertEqual((old.url, old.number), ("https://www.npci.org.in/circulars/nach", None))
        self.assertTrue(old.doc_url)
        self.assertEqual(item("Refunds.pdf").url, "https://www.npci.org.in/circulars")

    def test_toml_round_trip(self):
        out = draft.draft(llm.Fake([ANSWER]), ITEM, "text", context())
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "e.toml"
            path.write_text(draft.to_toml(out["entry"], header=["AI-drafted"]), encoding="utf-8")
            e = entry.read(path)
        self.assertEqual(e["awaiting"][0]["effective"], "2031-10-01")
        self.assertEqual(e["paragraphs"], [])
        self.assertEqual(e["review_state"], "ai_drafted")
        self.assertEqual(e["links"][0]["doc"]["number"], "CBM/2031-32/77")
        self.assertEqual(e["timeline"]["comply_by"], "2031-10-01")


class AwaitingTest(unittest.TestCase):
    """An AI-drafted amendment is entered at issue; its paragraphs apply when the version arrives."""

    def test_awaiting_then_applied(self):
        versions = rbi_versions()
        labels = list(versions)
        with tempfile.TemporaryDirectory() as d:
            db = pathlib.Path(d) / "regex.sqlite"
            load.write(db, rbi_html.parse(versions[labels[0]]), schema_sql=SCHEMAS)
            first, third, second = (entry.read(ENTRIES / ("meridia-jars-%s-2031.toml" % n))
                                    for n in ("amendment", "third-amendment", "second-amendment"))
            amend.run(db, [first], rbi_html.parse(versions[labels[1]]))
            amend.run(db, [third], rbi_html.parse(versions[labels[2]]))
            early = dict(second, awaiting=second["paragraphs"], paragraphs=[], review_state="ai_drafted",
                         provider="fake", model="fake-1", prompt_version="draft-entry-v1")
            amend.run(db, [early])
            con = sqlite3.connect(db)
            q = lambda sql: con.execute(sql).fetchall()
            self.assertEqual(q("SELECT para_id, operation FROM change_awaiting ORDER BY para_id"),
                             [("4(2)", "substitute"), ("5(2)(iii)", "insert")])
            self.assertEqual(q("SELECT review_state, provider, model, prompt_version FROM change WHERE slug = '%s'" % second["slug"]),
                             [("ai_drafted", "fake", "fake-1", "draft-entry-v1")])
            con.close()
            promoted = dict(early, paragraphs=early["awaiting"], awaiting=[])
            out = amend.run(db, [promoted], rbi_html.parse(versions[labels[3]]))
            self.assertEqual(out["paragraphs"], ["4(2)", "5(2)(iii)"])
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT count(*) FROM change_awaiting").fetchone(), (0,))
            con.close()


if __name__ == "__main__":
    unittest.main()
