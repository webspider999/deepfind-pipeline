"""papers/texts.py and the paper brief: what the checker is shown of a paper (1 Jan 2027). Made-up text."""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "review")]
import gate  # noqa: E402
from papers import texts  # noqa: E402

XML = b"""<article><front><article-meta><title-group><article-title>Drug X in <italic>mice</italic></article-title></title-group>
<permissions><license xmlns:x="http://www.w3.org/1999/xlink" x:href="https://creativecommons.org/licenses/by/4.0/"><p>Open.</p></license></permissions>
<abstract><p>X did not help.</p></abstract><abstract abstract-type="graphical"><p>picture</p></abstract></article-meta></front>
<body><sec><title>1. Introduction</title><p>Old work.</p></sec><sec><title>Results</title><p>Score 3.1 against 3.2.</p>
<sec><title>Background strain</title><p>Kept: a subsection.</p></sec><table-wrap><label>Table 1</label><caption><p>Scores</p></caption>
<table><tr><th>Arm</th><th>n</th></tr><tr><td>X</td><td>12</td></tr></table></table-wrap>
<fig><label>Figure 1</label><caption><p>Bars.</p></caption></fig></sec><sec><title>Funding</title><p>Money.</p></sec></body>
<back><ref-list><ref><mixed-citation>Someone 1999</mixed-citation></ref></ref-list></back></article>"""


def test_a_paper_keeps_results_tables_and_captions_and_drops_introduction_and_references():
    t = texts.trim(XML)
    assert t["kind"] == "paper" and t["title"] == "Drug X in mice" and t["abstract"] == "X did not help."
    assert "3.1 against 3.2" in t["text"] and "Kept: a subsection." in t["text"]
    for gone in ("Old work", "Money", "Someone 1999", "Bars"):
        assert gone not in t["text"]
    assert t["tables"] == ["Table 1\nScores\nArm | n\nX | 12"] and t["figure_captions"] == ["Figure 1 Bars."]
    assert "licenses/by/4.0" in t["licence"]


def test_a_cut_paper_says_so():
    assert texts.trim(XML, limit=10)["text"].endswith("[cut]")


def test_a_paper_without_sections_still_has_its_text():
    t = texts.trim(b"<article><front><article-meta><title-group><article-title>T</article-title></title-group></article-meta></front>"
                   b"<body><p>One.</p><p>Two.</p></body></article>")
    assert "One." in t["text"] and "Two." in t["text"] and t["licence"] == ""


def test_the_id_list_holds_each_paper_once():
    ids = open(os.path.join(ROOT, "papers", "ids.txt")).read().split()
    assert len(ids) == len(set(ids)) and all(re.fullmatch(r"PMC\d+", x) for x in ids)


def test_every_brief_has_a_version_of_its_own():
    # the ledger tells briefs apart by version alone: two briefs with one version would share their passes
    d = os.path.join(ROOT, "review")
    v = [gate.brief_version(os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.startswith("checker-brief")]
    assert len(v) == len(set(v)), v


def test_only_papers_and_own_runs_are_asked_what_the_count_should_be():
    import checker
    rec = {"id": "DF900000000099", "summary": "s", "source": {}}
    assert "count_should_be" in checker.step2({"record": rec, "source": {"kind": "paper"}}, "r")
    assert "count_should_be" not in checker.step2({"record": rec, "source": {"nctId": "NCT1"}}, "r")   # the registry's prompt is unchanged


def test_an_abstract_is_read_with_its_parts_and_its_notices():
    from papers.abstracts import read
    xml = (b"<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>1</PMID><Article><Journal><Title>J</Title><JournalIssue>"
           b"<PubDate><Year>2020</Year></PubDate></JournalIssue></Journal><ArticleTitle>A <i>b</i> c</ArticleTitle><Abstract>"
           b"<AbstractText Label='RESULTS'>No change.</AbstractText></Abstract></Article><CommentsCorrectionsList>"
           b"<CommentsCorrections RefType='RetractionIn'><RefSource>J. 2021</RefSource></CommentsCorrections>"
           b"<CommentsCorrections RefType='Cites'><RefSource>K</RefSource></CommentsCorrections></CommentsCorrectionsList>"
           b"</MedlineCitation></PubmedArticle></PubmedArticleSet>")
    r = read(xml)["1"]
    assert r["title"] == "A b c" and r["abstract"] == "RESULTS: No change." and r["publication_date"]["year"] == "2020"
    assert [n["citation"] for n in r["notices"]] == ["RetractionIn: J. 2021"]


def test_an_answer_the_safety_check_ended_is_not_taken_for_a_short_one():
    import checker
    assert checker.stopped({"stop_reason": "refusal", "content": []}) == "refusal"
    assert checker.stopped({"stop_reason": "max_tokens", "content": []}) == ""
