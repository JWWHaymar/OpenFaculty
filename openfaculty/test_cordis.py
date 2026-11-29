"""Tests for cordis.py -- parsing, None-on-failure, and the LOOKUP_FAILED bucket.

Offline throughout: every HTTP call is monkeypatched to a fixture or to a
raised transport error, the same discipline `test_pi_audit.py` uses for
`pi_audit`'s network half. The live numbers (153 projects, 5/10 resolving a
paper) were measured once, by hand, during the build and are reported in the
commit message and `report-c2.md`; they do not belong in a suite that must
stay green with no network.
"""

from __future__ import annotations

import json
import urllib.error

import pytest

from . import cordis

# ── fixtures, shaped exactly like the live responses probed 2026-11-25 ──────

CORDIS_PAGE_1 = {
    "content": {
        "header": {"total": 2, "hasNext": False},
        "hits": [
            {"source": {"contenttype": "project", "id": "101117028",
                        "acronym": "MULTIPHAGE",
                        "title": "Phage co-infection: a missing link",
                        "objective": "Phage genomes represent..."}},
            {"source": {"contenttype": "article", "id": "ignored-news",
                        "acronym": "", "title": "news, not a project"}},
            {"source": {"contenttype": "project", "id": "845658",
                        "acronym": "MYCOGENOME",
                        "title": "Mycobacterium genome project",
                        "objective": ""}},
        ],
    }
}

EPMC_HIT = {
    "resultList": {"result": [
        {"pmid": "43052250", "title": "A prophage-encoded defence system.",
         "abstractText": "phage defence", "pubYear": "2026",
         "journalInfo": {"journal": {"title": "Nat Commun"}},
         "authorString": "Azulay G, Herskovits AA.",
         "authorList": {"author": [
             {"fullName": "Azulay G"},
             {"fullName": "Herskovits AA",
              "authorAffiliationDetailsList": {"authorAffiliation": [
                  {"affiliation": "Tel Aviv University, Israel"}]}},
         ]},
         "isOpenAccess": "Y", "source": "MED", "pmcid": "PMC13782580"},
    ]}
}

EPMC_EMPTY = {"resultList": {"result": []}}


def _fake_get(pages_by_url):
    """Return a `_get` replacement that answers from a dict keyed by a
    substring of the URL, or raises a transport error if nothing matches."""
    def _get(url, timeout=30):
        for needle, body in pages_by_url.items():
            if needle in url:
                return json.dumps(body)
        raise urllib.error.URLError("no fixture for this URL")
    return _get


# ── projects(): parsing ──────────────────────────────────────────────────────

def test_projects_parses_id_acronym_title_abstract(monkeypatch):
    monkeypatch.setattr(cordis, "_get", _fake_get({"cordis.europa.eu": CORDIS_PAGE_1}))
    out = cordis.projects("phage")
    assert out == [
        {"id": "101117028", "acronym": "MULTIPHAGE",
         "title": "Phage co-infection: a missing link",
         "abstract": "Phage genomes represent..."},
        {"id": "845658", "acronym": "MYCOGENOME",
         "title": "Mycobacterium genome project", "abstract": ""},
    ]


def test_projects_drops_non_project_contenttypes(monkeypatch):
    """A CORDIS news article has no grant ID; it must never reach papers_for."""
    monkeypatch.setattr(cordis, "_get", _fake_get({"cordis.europa.eu": CORDIS_PAGE_1}))
    out = cordis.projects("phage")
    assert all(p["id"] != "ignored-news" for p in out)


def test_projects_falls_back_teaser_when_objective_missing(monkeypatch):
    page = {"content": {"header": {"total": 1, "hasNext": False},
            "hits": [{"source": {"contenttype": "project", "id": "1",
                                 "acronym": "X", "title": "T",
                                 "teaser": "fallback text"}}]}}
    monkeypatch.setattr(cordis, "_get", _fake_get({"cordis.europa.eu": page}))
    out = cordis.projects("phage")
    assert out[0]["abstract"] == "fallback text"


# ── projects(): None on a FIRST-page transport failure ──────────────────────

def test_projects_returns_none_on_first_page_failure(monkeypatch):
    def _get(url, timeout=30):
        raise urllib.error.URLError("boom")
    monkeypatch.setattr(cordis, "_get", _get)
    assert cordis.projects("phage") is None


def test_projects_returns_none_not_empty_list_on_json_error(monkeypatch):
    def _get(url, timeout=30):
        return "not json"
    monkeypatch.setattr(cordis, "_get", _get)
    result = cordis.projects("phage")
    assert result is None, (
        "a transport/parse failure must be None, never [] -- [] means "
        "'the API answered and found nothing', which this was not")


def test_projects_keeps_earlier_pages_on_a_later_page_failure(monkeypatch):
    calls = {"n": 0}

    def _get(url, timeout=30):
        calls["n"] += 1
        if calls["n"] == 1:
            page = {"content": {"header": {"total": 100, "hasNext": True},
                    "hits": [{"source": {"contenttype": "project", "id": "1",
                                         "acronym": "A", "title": "t",
                                         "objective": "o"}}]}}
            return json.dumps(page)
        raise urllib.error.URLError("second page fails")

    monkeypatch.setattr(cordis, "_get", _get)
    out = cordis.projects("phage", pages=3)
    assert out == [{"id": "1", "acronym": "A", "title": "t", "abstract": "o"}]


# ── papers_for(): parsing and None on failure ────────────────────────────────

def test_papers_for_returns_the_result_list(monkeypatch):
    monkeypatch.setattr(cordis, "_get", _fake_get({"ebi.ac.uk": EPMC_HIT}))
    rows = cordis.papers_for("817842")
    assert len(rows) == 1
    assert rows[0]["pmid"] == "43052250"


def test_papers_for_returns_empty_list_for_a_real_zero(monkeypatch):
    """A grant with genuinely zero Europe PMC hits is [], not None --
    this is the 'known and empty' case, and the two must stay distinct."""
    monkeypatch.setattr(cordis, "_get", _fake_get({"ebi.ac.uk": EPMC_EMPTY}))
    assert cordis.papers_for("101117028") == []


def test_papers_for_returns_none_on_transport_failure(monkeypatch):
    def _get(url, timeout=30):
        raise urllib.error.URLError("boom")
    monkeypatch.setattr(cordis, "_get", _get)
    assert cordis.papers_for("101117028") is None


def test_papers_for_returns_none_on_timeout(monkeypatch):
    def _get(url, timeout=30):
        raise TimeoutError()
    monkeypatch.setattr(cordis, "_get", _get)
    assert cordis.papers_for("101117028") is None


def test_papers_for_returns_none_on_bad_json(monkeypatch):
    def _get(url, timeout=30):
        return "{not valid json"
    monkeypatch.setattr(cordis, "_get", _get)
    assert cordis.papers_for("101117028") is None


# ── leads_from_rows(): reuses people._row, author logic is not re-derived ──

def test_leads_from_rows_reuses_people_row():
    rows = EPMC_HIT["resultList"]["result"]
    project = {"id": "817842", "acronym": "PHAGEDEF", "title": "Defence"}
    leads = cordis.leads_from_rows(project, rows)
    assert len(leads) == 1
    lead = leads[0]
    # Last author, not first -- the exact field `people._row` extracts.
    assert lead["last_author"] == "Herskovits AA"
    assert lead["affiliation"] == "Tel Aviv University, Israel"
    assert lead["cordis_id"] == "817842"
    assert lead["cordis_acronym"] == "PHAGEDEF"


def test_leads_from_rows_returns_empty_for_no_rows():
    """`None` or `[]` rows (a failed or empty lookup) both yield no leads --
    the None/[] distinction is `papers_for`'s job, not this function's."""
    out = cordis.leads_from_rows({"id": "x", "acronym": "", "title": ""}, [])
    assert out == []


def test_leads_from_rows_drops_papers_with_no_phage_evidence():
    """people._row refuses a paper with no phage vocabulary in title/abstract
    regardless of which query found it -- the same query-proposes,
    paper-disposes rule `people.py` documents."""
    rows = [
        {"pmid": "1", "title": "Unrelated topic entirely.",
         "abstractText": "nothing to do with viruses or bacteria",
         "pubYear": "2024", "journalInfo": {"journal": {"title": "J"}},
         "authorString": "Someone S",
         "authorList": {"author": [{"fullName": "Someone S"}]},
         "isOpenAccess": "N", "source": "MED", "pmcid": ""},
    ]
    leads = cordis.leads_from_rows({"id": "x", "acronym": "A", "title": "t"}, rows)
    assert leads == []


# ── collect(): the five counts, and LOOKUP_FAILED kept out of the rates ────

def test_collect_counts_projects_with_paper_and_leads(monkeypatch):
    monkeypatch.setattr(cordis, "_get",
                        _fake_get({"cordis.europa.eu": CORDIS_PAGE_1,
                                  "ebi.ac.uk": EPMC_HIT}))
    counts = cordis.collect(verbose=False)
    assert counts["projects"] == 2
    assert counts["projects_with_paper"] == 2
    assert counts["papers"] == 2
    assert counts["leads"] == 2
    assert counts["lookup_failed"] == 0


def test_collect_separates_lookup_failed_from_zero_papers(monkeypatch):
    """Sabotage check: if a transport failure were counted as zero papers
    instead of LOOKUP_FAILED, this test would need to assert the wrong
    thing to pass -- which is exactly how the defect would hide."""
    def _get(url, timeout=30):
        if "cordis.europa.eu" in url:
            return json.dumps(CORDIS_PAGE_1)
        raise urllib.error.URLError("europe pmc is down")

    monkeypatch.setattr(cordis, "_get", _get)
    counts = cordis.collect(verbose=False)
    assert counts["projects"] == 2
    assert counts["lookup_failed"] == 2
    assert counts["projects_with_paper"] == 0
    assert counts["papers"] == 0
    assert counts["leads"] == 0


def test_collect_lookup_failed_excluded_from_hit_rate(monkeypatch):
    """One project resolves a paper, one fails outright. The hit rate over
    RESOLVED projects must be 1/1, not 1/2 -- a failed lookup is unknown,
    not evidence of a grant with no papers."""
    calls = {"n": 0}

    def _get(url, timeout=30):
        if "cordis.europa.eu" in url:
            return json.dumps(CORDIS_PAGE_1)
        calls["n"] += 1
        if calls["n"] == 1:
            return json.dumps(EPMC_HIT)
        raise urllib.error.URLError("second grant lookup fails")

    monkeypatch.setattr(cordis, "_get", _get)
    counts = cordis.collect(verbose=False)
    resolved = counts["projects"] - counts["lookup_failed"]
    assert resolved == 1
    assert counts["projects_with_paper"] == 1
    hit_rate = counts["projects_with_paper"] / resolved
    assert hit_rate == 1.0


def test_collect_on_total_cordis_search_failure(monkeypatch):
    def _get(url, timeout=30):
        raise urllib.error.URLError("cordis itself is down")
    monkeypatch.setattr(cordis, "_get", _get)
    counts = cordis.collect(verbose=False)
    assert counts == {"projects": 0, "projects_with_paper": 0, "papers": 0,
                      "leads": 0, "lookup_failed": 0}


# ── field validation ─────────────────────────────────────────────────────

def test_unknown_field_is_refused_not_defaulted():
    with pytest.raises(SystemExit):
        cordis._field_term("sociology")


def test_known_field_resolves_to_its_measured_term():
    assert cordis._field_term("phage") == "phage"
