"""Tests for pi_audit.py -- the name keying and the three-way verdict.

The live HTTP half is not tested here; it is exercised by the real run, whose
numbers are the deliverable. What IS tested is the part that could silently
manufacture a finding: if `name_key` keyed GtR's "Professor Mark Northcote"
differently from Europe PMC's "Northcote MS", every paper would come back
ABSENT and the audit would report that the heuristic is catastrophically wrong
when the real defect was in its own string handling.
"""

from __future__ import annotations

from .pi_audit import classify, is_first, name_key, position_from_end


def test_the_two_source_formats_key_the_same():
    """The whole audit rests on this one equality."""
    assert name_key("Professor Mark Northcote") == ("northcote", "M")
    assert name_key("Northcote MS") == ("northcote", "M")
    assert name_key("Professor Mark Northcote") == name_key("Northcote MS")


def test_particles_stay_with_the_surname():
    """matching.py paid 23 vanished PIs for this. Do not relearn it."""
    assert name_key("Daniela Van Okonkwo") == ("van okonkwo", "D")
    assert name_key("Van Okonkwo D") == ("van okonkwo", "D")
    assert name_key("Daniela Van Okonkwo") == name_key("Van Okonkwo D")
    assert name_key("Jan von Neumann") == ("von neumann", "J")


def test_post_nominals_and_honorifics_do_not_become_the_surname():
    assert name_key("Professor Jane Smith FRS") == ("smith", "J")
    assert name_key("Dr. Jane Smith") == ("smith", "J")


def test_hyphenated_surnames_key_consistently():
    assert name_key("Maria Reyes-Ibarra") == name_key("Reyes-Ibarra M")


def test_a_surname_alone_is_refused():
    """A key of ('wang', '') would match every Wang in the corpus."""
    assert name_key("Wang") == ("", "")
    assert name_key("") == ("", "")
    assert name_key("   ") == ("", "")


def test_middle_initials_are_ignored_not_required():
    """The two sources disagree about middle initials constantly."""
    assert name_key("Northcote MS") == name_key("Northcote M")


def test_last_author_match_is_LAST():
    authors = ["Baumer F", "Clifford B", "Northcote MS"]
    assert classify("Professor Mark Northcote", authors) == "LAST"


def test_the_expensive_case_is_PRESENT_not_ABSENT():
    """A real case this heuristic got wrong: PI is author 6 of 7, a different author is last.

    This must NOT be ABSENT. ABSENT reads as a spelling problem; PRESENT says
    the heuristic confidently named the wrong living researcher.
    """
    authors = ["Baumer F", "Clifford B", "Okonkwo S", "Wilkinson OJ",
               "Kimura D", "Northcote MS", "Lowell J"]
    assert classify("Professor Mark Northcote", authors) == "PRESENT"


def test_pi_not_an_author_is_ABSENT():
    assert classify("Professor Mark Northcote",
                    ["Smith J", "Jones A"]) == "ABSENT"


def test_a_single_author_paper_is_LAST_when_it_is_the_pi():
    assert classify("Professor Mark Northcote", ["Northcote MS"]) == "LAST"


def test_unkeyable_pi_is_ABSENT_rather_than_a_guess():
    """If the PI name cannot be keyed, the audit must not credit a match."""
    assert classify("Wang", ["Wang Y", "Zhou L"]) == "ABSENT"


def test_empty_author_list_is_ABSENT_not_a_crash():
    assert classify("Professor Mark Northcote", []) == "ABSENT"


def test_unkeyable_authors_do_not_shift_the_last_position():
    """A junk trailing author must not make the real last author look wrong.

    Keys that refuse are DROPPED, so the last KEYABLE author is compared --
    otherwise a corporate author ('the COVID-19 Genomics Consortium') at the
    tail would turn every such paper into a false PRESENT.
    """
    authors = ["Baumer F", "Northcote MS", "Consortium"]
    assert classify("Professor Mark Northcote", authors) == "LAST"


# ── THE BASELINE AND THE POSITION, which the report now leans on ────────────

def test_position_from_end_is_zero_for_the_last_author():
    assert position_from_end("Professor Mark Northcote",
                             ["Smith J", "Northcote MS"]) == 0


def test_position_from_end_counts_back_not_forward():
    """The real failure shape: PI second-to-last behind a consortium byline."""
    authors = ["Baumer F", "Northcote MS", "Lowell J"]
    assert position_from_end("Professor Mark Northcote", authors) == 1


def test_position_from_end_is_minus_one_when_not_an_author():
    assert position_from_end("Professor Mark Northcote",
                             ["Smith J", "Jones A"]) == -1


def test_the_first_author_baseline_is_a_real_alternative_not_an_alias():
    """If is_first just mirrored LAST, the baseline would prove nothing."""
    authors = ["Northcote MS", "Smith J", "Lowell J"]
    assert is_first("Professor Mark Northcote", authors) is True
    assert classify("Professor Mark Northcote", authors) == "PRESENT"


def test_first_and_last_agree_only_on_a_single_author_paper():
    authors = ["Northcote MS"]
    assert is_first("Professor Mark Northcote", authors) is True
    assert classify("Professor Mark Northcote", authors) == "LAST"


def test_baseline_refuses_an_unkeyable_pi():
    assert is_first("Wang", ["Wang Y"]) is False


def test_the_collaborator_check_is_tri_state_not_boolean():
    """B.28's defect class: FALSE and NOT-TESTED must not be the same value.

    Measured on the live API: surname "Hall" has 711 person records and none of
    the 25 on page 1 is surnamed Hall, so a boolean return would report "not a
    PI" for a lab head it simply could not see.
    """
    import inspect

    from . import pi_audit
    src = inspect.getsource(pi_audit.names_a_pi_somewhere)
    assert '"UNKNOWN"' in src, "no UNKNOWN state: cannot tell false from untested"
    assert 'return "NOT_PI" if checked else "UNKNOWN"' in src, \
        "a negative must require having actually FOUND the person"
    assert pi_audit.names_a_pi_somewhere("") == "UNKNOWN"
    assert pi_audit.names_a_pi_somewhere("Wang") == "UNKNOWN"


def test_unknown_is_excluded_from_the_collaborator_denominator():
    """An UNKNOWN counted as a negative would manufacture the finding."""
    import inspect

    from . import pi_audit
    src = inspect.getsource(pi_audit.report)
    assert 'in ("PI", "NOT_PI")' in src, \
        "the denominator must be built from RESOLVED rows only"


# ── A FAILED LOOKUP IS NOT AN ANSWER ────────────────────────────────────────
#
# Found by RE-DERIVING the published run rather than by reading the code: two
# runs minutes apart gave 127 and 128 resolved papers, with an IDENTICAL LAST
# numerator of 47. The instrument was stable; only the denominator moved,
# because _get returned {} for a transport failure and the caller read that as
# "Europe PMC has no such paper".

def test_get_returns_None_on_failure_not_an_empty_dict():
    """{} is 'the server answered and had nothing'. None is 'no answer'."""
    from . import pi_audit
    bad = pi_audit._get("http://127.0.0.1:1/nothing", tries=1)
    assert bad is None, "a dead endpoint must be None, not {}"


def test_a_failed_title_lookup_is_None_not_an_empty_author_list():
    """[] would be counted as UNRESOLVED, i.e. as a fact about the paper."""
    from . import pi_audit
    real = pi_audit.EPMC
    try:
        pi_audit.EPMC = "http://127.0.0.1:1/nothing"
        got = pi_audit.authors_for_title(
            "A title long enough to pass the length gate for querying")
    finally:
        pi_audit.EPMC = real
    assert got is None, "a failed lookup must be distinguishable from absence"


def test_a_failed_collaborator_lookup_is_UNKNOWN_not_NOT_PI():
    """A network failure must never demote a real PI to 'not a PI'."""
    from unittest import mock

    from . import pi_audit
    with mock.patch.object(pi_audit, "_get", return_value=None):
        assert pi_audit.names_a_pi_somewhere("Northcote MS") == "UNKNOWN"


def test_an_unreadable_project_record_is_None_not_zero_papers():
    from unittest import mock

    from . import pi_audit
    with mock.patch.object(pi_audit, "_get", return_value=None):
        assert pi_audit.project_publications("http://example.invalid/x") is None


def test_the_audit_counts_failures_in_their_own_bucket():
    """LOOKUP_FAILED must exist and must not be folded into UNRESOLVED."""
    import inspect

    from . import pi_audit
    src = inspect.getsource(pi_audit.audit)
    assert '"LOOKUP_FAILED"' in src
    assert 'if authors is None:' in src, \
        "the None case must be handled BEFORE the falsy check"
    # and the order matters: None must be caught before `not authors`
    assert src.index("if authors is None:") < src.index("if not authors:")


def test_failures_are_excluded_from_the_resolved_denominator():
    """resolved = LAST + PRESENT + ABSENT, and nothing else."""
    import inspect

    from . import pi_audit
    src = inspect.getsource(pi_audit.report)
    assert 'resolved = s["LAST"] + s["PRESENT"] + s["ABSENT"]' in src
    assert "LOOKUP_FAILED" in src, "a failure count must be PRINTED, not hidden"


def test_json_output_is_not_polluted_by_progress_lines():
    """`--json` must emit ONLY JSON.

    Found by using it: the per-topic progress summary went to stdout, so
    `--json | python -m json.tool` failed on line 1. A flag that looks like it
    works and does not is worse than no flag.
    """
    import inspect

    from . import pi_audit
    src = inspect.getsource(pi_audit.audit)
    # Split on print( so each chunk is ONE print call including its
    # continuation lines, then require every chunk that prints progress to
    # name stderr somewhere inside itself.
    for chunk in src.split("print(")[1:]:
        call = chunk.split("\n\n")[0]
        if "NO RESULTS" in call or "awards" in call:
            assert "file=sys.stderr" in call, \
                "progress must go to stderr so --json stays parseable"
    assert src.count("file=sys.stderr") >= 2
