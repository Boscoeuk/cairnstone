"""Phase 20 regression tests: a dated occurrence is not a single-valued
attribute that changed.

The pass compares facts on a non-advisory numeric/date slot and, before this
phase, retired the older of any two disagreeing facts. For two dated
occurrences ("went to Walmart on 2023-06-03" / "... on 2023-07-08") that is a
guess: the pair may be two separate visits, a rescheduled plan, a different
measurement window or a dataset restatement, and retiring the older deletes a
true fact. The fix flags the pair and retires neither, and the brief names the
newer date in an "Earlier: ... (contradicts ...)" note while still carrying the
older claim.

Scope is the numeric/date slot with a calendar YEAR on both sides. `cat:qty:`
and the categorical advisory slots already flag (phase 19); a bare number
("32 years old"), a duration ("6 months") and an undated month ("in March" /
"in April") stay single-valued by rule and still retire.

The last test is the in-suite mutant proof: with `_EVENT_VS_EVENT_DATE_GUARD`
off, the older occurrence is retired again, so the guard is load-bearing.
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from cairnstone import compile as comp
from cairnstone import retrieve
from cairnstone import store
from cairnstone.compile import consolidate


@pytest.fixture
def db(tmp_path):
    conn = store.init_db(str(tmp_path / "phase20.db"))
    ws = store.create_workspace(conn, "w")
    brain = store.create_brain(conn, ws, "b", "b")
    yield conn, brain
    conn.close()


def _capture(db, text, captured_at):
    conn, brain = db
    return store.add_capture(conn, brain, "conversation", text, "src",
                             captured_at=captured_at)


def _fact(db, text, capture_id, path, title):
    conn, brain = db
    page = conn.execute(
        "SELECT id FROM pages WHERE brain_id = ? AND path = ?",
        (brain, path)).fetchone()
    if page is None:
        bucket = path.split("/")[0]
        page_id = store.create_page(conn, brain, path, bucket, title,
                                    body_md="")
    else:
        page_id = page["id"]
    version_id = conn.execute(
        "SELECT current_version_id FROM pages WHERE id = ?",
        (page_id,)).fetchone()[0]
    content = store.get_capture(conn, capture_id)["content"]
    return store.add_fact(conn, page_id, version_id, text, capture_id,
                          0, max(1, len(content.strip())))


def _row(conn, fact_id):
    return conn.execute("SELECT * FROM facts WHERE id = ?",
                        (fact_id,)).fetchone()


def _write(db, rows):
    """rows: [(path, title, text, captured_at)] -> [fact ids]."""
    out = []
    for path, title, text, stamp in rows:
        c = _capture(db, text, stamp)
        out.append(_fact(db, text, c, path, title))
    return out


def _flags(conn):
    return [json.loads(r["payload_json"]) for r in conn.execute(
        "SELECT payload_json FROM change_events"
        " WHERE kind = 'fact.contradiction_flagged'")]


_WALMART_OLDER = "The user went to Walmart on 2023-06-03"
_WALMART_NEWER = "The user went to Walmart on 2023-07-08"


# ------------------------------------------------- occurrence pairs stay live
#
# Real corpus texts (c7dc5443.db). Before this phase the second visit retired
# the first.

def test_dated_occurrence_pair_is_flagged_and_neither_is_retired(db):
    f1, f2 = _write(db, [
        ("misc/user", "user", _WALMART_OLDER, "2023-06-03T18:00:00+00:00"),
        ("misc/user", "user", _WALMART_NEWER, "2023-07-08T18:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert _row(db[0], f1)["status"] == "active"
    assert _row(db[0], f2)["status"] == "active"
    assert result["superseded"] == 0, result
    assert result["flagged"] == 1, result
    flags = _flags(db[0])
    assert len(flags) == 1
    assert flags[0]["reason"] == "date_occurrence", flags
    assert flags[0]["contradicts"] == f2
    assert flags[0]["values"] == [["2023", "06", "03"], ["2023", "07", "08"]], flags


def _records_section(brief):
    """The "### Records" block of a brief, without the sections after it."""
    return brief.split("### Supporting quotes")[0].split("### Answering rules")[0]


def test_brief_names_the_newer_date_and_still_carries_the_older(db):
    _write(db, [
        ("misc/user", "user", _WALMART_OLDER, "2023-06-03T18:00:00+00:00"),
        ("misc/user", "user", _WALMART_NEWER, "2023-07-08T18:00:00+00:00"),
    ])
    consolidate(db[0], db[1])
    _stable, volatile, _sel = retrieve.build_brief(
        db[0], db[1], "When did the user go to Walmart?", 4000)
    assert "Earlier:" in volatile, volatile
    assert _WALMART_NEWER in volatile, volatile
    assert _WALMART_OLDER in volatile, volatile
    # The older occurrence is carried by the note, not rendered twice as a
    # record: a duplicated record would let a flagged pair displace another
    # fact from a full brief.
    records = _records_section(volatile)
    assert "- " + _WALMART_OLDER not in records, records
    assert "Earlier: " + _WALMART_OLDER in records, records


def test_brief_loses_no_fact_when_the_pair_is_flagged(db, monkeypatch):
    """The regression rule: the fixed brief must carry every fact text the
    pre-fix brief carried. Before the companion rendering, the older occurrence
    was a budgeted record and displaced an unrelated fact from a full brief.

    The budget is deliberately generous: at a tight budget which facts fit is
    sensitive to token-estimate rounding across Python versions, and the
    tight-budget displacement is measured over the 74 real briefs in
    `eval/date_brief_check.py` rather than asserted here.

    Two brains in one database are consolidated under the two rules, because
    the guard changes what consolidation retires — the brief alone cannot."""
    conn, _unused = db
    ws = store.create_workspace(conn, "w2")
    brain_old = store.create_brain(conn, ws, "old", "old")
    brain_fixed = store.create_brain(conn, ws, "fixed", "fixed")
    rows = [
        ("misc/user", "user", _WALMART_OLDER, "2023-06-03T18:00:00+00:00"),
        ("misc/user", "user", _WALMART_NEWER, "2023-07-08T18:00:00+00:00"),
        ("misc/user", "user", "The user is learning to play the cello",
         "2023-07-01T00:00:00+00:00"),
        ("misc/user", "user", "The user keeps a herb garden on the balcony",
         "2023-07-02T00:00:00+00:00"),
        ("misc/user", "user", "The user has a cat named Biscuit",
         "2023-07-03T00:00:00+00:00"),
        ("misc/user", "user", "The user runs a small book club",
         "2023-07-04T00:00:00+00:00"),
    ]
    _write((conn, brain_old), rows)
    _write((conn, brain_fixed), rows)
    question = "Which store does the user visit?"

    monkeypatch.setattr(comp, "_EVENT_VS_EVENT_DATE_GUARD", False)
    old_result = consolidate(conn, brain_old)
    _so, old_brief, old_sel = retrieve.build_brief(conn, brain_old, question,
                                                   4000)
    monkeypatch.setattr(comp, "_EVENT_VS_EVENT_DATE_GUARD", True)
    fixed_result = consolidate(conn, brain_fixed)
    _sf, fixed_brief, fixed_sel = retrieve.build_brief(conn, brain_fixed,
                                                       question, 4000)

    assert old_result["superseded"] == 1 and fixed_result["superseded"] == 0
    lost = [f["text"] for f in old_sel if f["text"] not in fixed_brief]
    assert lost == [], (lost, fixed_brief)
    # The fixed brief carries the older occurrence the pre-fix brief dropped...
    assert _WALMART_OLDER not in _records_section(old_brief), old_brief
    assert _WALMART_OLDER in fixed_brief, fixed_brief
    # ...without losing anything the pre-fix brief had, and the companion is not
    # charged against the record budget, so it cannot displace another fact.
    assert len(fixed_sel) > len(old_sel), (len(old_sel), len(fixed_sel))


def test_flagged_older_side_stays_when_its_newer_side_misses_the_budget(db):
    """Rework R1: an older side is free only when its NEWER side is selected.

    Before the two-pass pack, every CANDIDATE's older side was skipped as a
    record and re-attached only if the newer side landed in `selected`. When the
    newer side did not fit the budget or a per-page slot, the older fact was in
    neither place and vanished from the brief entirely (measured: 26 orphans
    over the 74 real briefs, mostly older location flags, two of them
    shipped-baseline losses). Here the newer location fact scores below the
    fillers and cannot fit; the older location fact must stay as an ordinary
    record, not be dropped.
    """
    older, newer = _write(db, [
        ("misc/user", "user", "The user lives in Springfield, Illinois.",
         "2023-06-01T00:00:00+00:00"),
        ("people/user", "user",
         "The user lives in a suburb of a major city, about 20 miles outside "
         "of downtown", "2023-06-05T00:00:00+00:00"),
    ])
    _write(db, [
        ("misc/notes0", "notes0", "The user was born in Springfield",
         "2023-06-02T00:00:00+00:00"),
        ("misc/notes1", "notes1",
         "The user often visits Springfield for work",
         "2023-06-03T00:00:00+00:00"),
        ("misc/notes2", "notes2",
         "The user grew up in Springfield and went to school there",
         "2023-06-04T00:00:00+00:00"),
        ("misc/notes3", "notes3",
         "The user recommends Springfield to anyone visiting Illinois",
         "2023-06-06T00:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert result["flagged"] == 1 and result["superseded"] == 0, result
    assert _row(db[0], older)["status"] == "active"
    assert _row(db[0], newer)["status"] == "active"

    # A budget that the newer side cannot fit: the older side must still be a
    # record, and it must not be marked as a free companion.
    _stable, brief, sel = retrieve.build_brief(
        db[0], db[1], "Where does the user live in Springfield?", 40)
    records = _records_section(brief)
    assert "- The user lives in Springfield, Illinois." in records, records
    assert "The user lives in a suburb" not in brief, brief
    by_id = {f["id"]: f for f in sel}
    assert older in by_id, sel
    assert not by_id[older].get("companion"), sel


_PAD = " with a long commute and many neighbours and a small garden and a dog"

# Two text/question variants taken from the adversarial grid in the phase-20
# report (2x2x2x2 texts x 3 layouts x 5 questions x budgets 8-159). The first
# is the fixture R1b used; the second pads the older Rachel fact ("Rachel lives
# in Chicago near the user"), the grid's text variant (0,0,1,0). Both flag two
# pairs, and at HEAD both leave a winner in the final pack's free set on some
# budgets, so neither variant is vacuous.
_TWO_PAIR_VARIANTS = [
    (
        [("people/user", "user", "The user lives in Springfield, Illinois.",
          "2023-06-01T00:00:00+00:00"),
         ("people/user", "user", "The user lives in Austin.",
          "2023-06-05T00:00:00+00:00"),
         ("people/rachel", "rachel", "Rachel lives in Chicago.",
          "2023-06-02T00:00:00+00:00"),
         ("people/rachel", "rachel", "Rachel lives in Boston" + _PAD * 2,
          "2023-06-06T00:00:00+00:00")],
        ["Rachel Chicago user",
         "Does Rachel live in Chicago or the user in Austin?"],
    ),
    (
        [("people/user", "user", "The user lives in Springfield, Illinois.",
          "2023-06-01T00:00:00+00:00"),
         ("people/user", "user", "The user lives in Austin.",
          "2023-06-05T00:00:00+00:00"),
         ("people/rachel", "rachel",
          "Rachel lives in Chicago near the user" + _PAD,
          "2023-06-02T00:00:00+00:00"),
         ("people/rachel", "rachel", "Rachel lives in Boston.",
          "2023-06-06T00:00:00+00:00")],
        ["Where do the user and Rachel live?",
         "Does Rachel live in Chicago or the user in Austin?"],
    ),
]


def _build_with_free_sets(conn, brain, question, budget):
    """Build a brief and read the free set of every `_pack` call directly.

    The free set is the `free_ids` argument of `_pack`, read through
    `sys.setprofile`. That read is code-agnostic: it works unchanged on the
    pre-R1b two-pass code (where the second pack's free set is the final one)
    and on the fixed-point code (where the last pack's free set is), so the
    test can be run against both trees without a seam in `retrieve.py`.

    Returns (brief ids, [free set per pack], [winner ids per pack]).
    """
    packs = []
    winners = []

    def profiler(frame, event, arg):
        if (event == "call" and frame.f_code.co_name == "_pack"
                and "free_ids" in frame.f_code.co_varnames):
            packs.append(set(frame.f_locals["free_ids"]))
            w = frame.f_locals.get("winners")
            winners.append({f["id"] for _s, f in w} if w is not None else None)

    sys.setprofile(profiler)
    try:
        _stable, _brief, sel = retrieve.build_brief(conn, brain, question,
                                                    budget)
    finally:
        sys.setprofile(None)
    return {f["id"] for f in sel}, packs, winners


@pytest.mark.parametrize("budget", range(8, 80))
def test_no_free_winner_is_orphaned_with_two_flagged_pairs(db, budget):
    """Rework R1c: the orphan property, asserted directly.

    Two packs are not enough with two flagged pairs. Pass 1 selects newer A;
    pass 2 charges older B (its newer B missed the budget), which can displace
    newer A; older A is still free in pass 2 but newer A is gone, so older A is
    neither a record nor a companion and leaves the brief. That is the R1 drop
    one level down (measured: 1,214 of 36,480 grid points on this brain).

    The property asserted is the real one: **no winner in the free set of the
    final pack may be absent from the brief.** The free set is read from
    `_pack`'s `free_ids` argument, not inferred from a counterfactual, so this
    test fails at `8f46172` for the actual orphan rather than by accident.

    (Rework R1b's counterfactual check -- stub `_older_sides` to empty and see
    whether the absent older side reappears -- was dropped: greedy packing is
    not monotone in what gets charged, so an older side that was legitimately
    charged as a record and lost the budget to an unrelated fact reappears too,
    and the predicate fires on points with no orphan. Over the same grid it
    missed 791 of the 1,214 true orphans at `8f46172` and fired on 362 HEAD
    points that had none.)
    """
    conn, _unused = db
    ws = store.create_workspace(conn, "two-pair")
    for variant, (rows, questions) in enumerate(_TWO_PAIR_VARIANTS):
        brain = store.create_brain(conn, ws, "two-pair-%d" % variant,
                                   "two-pair-%d" % variant)
        ids = _write((conn, brain), rows)
        result = consolidate(conn, brain)
        assert result["flagged"] == 2 and result["superseded"] == 0, result
        for question in questions:
            brief_ids, packs, winners = _build_with_free_sets(
                conn, brain, question, budget)
            # A read that captured nothing would pass vacuously: the whole
            # point of R1c is that the free set is read directly.
            assert packs and winners and None not in winners, (
                variant, question, budget, packs)
            orphaned = (packs[-1] & winners[-1]) - brief_ids
            assert not orphaned, (variant, question, budget, sorted(orphaned),
                                  ids)


def test_cross_page_occurrence_pair_is_flagged(db):
    """P6 compares by entity, not by page: the same claim restated on
    misc/user and people/user is one pair."""
    f1, f2 = _write(db, [
        ("misc/user", "user",
         "The user plans to donate their old dress shoes to the local charity "
         "thrift store on 2023-08-12", "2023-08-11T10:00:00+00:00"),
        ("people/user", "user",
         "The user plans to donate their old dress shoes to the local charity "
         "thrift store on 2023-12-02", "2023-11-30T10:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert _row(db[0], f1)["status"] == "active"
    assert _row(db[0], f2)["status"] == "active"
    assert result["superseded"] == 0 and result["flagged"] == 1, result


# --------------------------------------------------- still single-valued by rule
#
# These carry no calendar year, so they are one attribute with a newer value.

def test_duration_and_bare_number_still_retire(db):
    """08e075c7.db (Fitbit tenure 6 -> 9 months) and a1eacc2a.db (age 32 -> 30)."""
    ids = _write(db, [
        ("people/user", "user",
         "The user has been using a Fitbit Charge 3 for 6 months as of "
         "2023-06-18", "2023-06-18T10:00:00+00:00"),
        ("people/user", "user",
         "The user has been using a Fitbit Charge 3 for 9 months as of "
         "2023-09-02", "2023-09-02T10:00:00+00:00"),
        ("people/user", "user", "The user is 32 years old",
         "2023-05-20T10:00:00+00:00"),
        ("people/user", "user", "The user is 30 years old",
         "2023-06-20T10:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert result["flagged"] == 0, result
    assert result["superseded"] == 2, result
    assert _row(db[0], ids[0])["status"] == "superseded"
    assert _row(db[0], ids[1])["status"] == "active"
    assert _row(db[0], ids[2])["status"] == "superseded"
    assert _row(db[0], ids[3])["status"] == "active"


def test_undated_month_disagreement_still_retires(db):
    """A year anchor is required: "in March" / "in April" is not two dated
    occurrences, so the existing single-valued behaviour is kept."""
    f1, f2 = _write(db, [
        ("decisions/hormones", "Hormones", "Caroline started hormones in March",
         "2023-03-01T00:00:00+00:00"),
        ("decisions/hormones", "Hormones", "Caroline started hormones in April",
         "2023-04-01T00:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert result["superseded"] == 1 and result["flagged"] == 0, result
    assert _row(db[0], f1)["status"] == "superseded"
    assert _row(db[0], f2)["status"] == "active"


# ------------------------------------------------------- neighbouring rules
#
# N11 (event history is not retracted by a later state) runs first and is
# untouched; the advisory slots already flag and are untouched.

def test_event_to_state_exemption_is_untouched(db):
    f1, f2 = _write(db, [
        ("people/caroline", "caroline",
         "Caroline got married in 2020", "2020-06-01T00:00:00+00:00"),
        ("people/caroline", "caroline", "Caroline is single",
         "2023-06-01T00:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert result["superseded"] == 0 and result["flagged"] == 0, result
    assert _row(db[0], f1)["status"] == "active"
    assert _row(db[0], f2)["status"] == "active"


def test_advisory_quantity_slot_still_flags(db):
    f1, f2 = _write(db, [
        ("misc/user", "user",
         "The user has 30 dozen eggs stocked up in the fridge as of 2023-01-11",
         "2023-01-11T00:00:00+00:00"),
        ("misc/user", "user",
         "As of 2023-03-15 the user had 20 dozen eggs stocked in the fridge",
         "2023-03-15T00:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert result["superseded"] == 0 and result["flagged"] == 1, result
    flags = _flags(db[0])
    assert "reason" not in flags[0], flags


# ---------------------------------------------------------- mutant proof
#
# Switching off only the new branch reproduces the pre-fix pass: the older
# occurrence is retired again.

def test_mutant_guard_off_retires_the_older_occurrence(db, monkeypatch):
    f1, f2 = _write(db, [
        ("misc/user", "user", _WALMART_OLDER, "2023-06-03T18:00:00+00:00"),
        ("misc/user", "user", _WALMART_NEWER, "2023-07-08T18:00:00+00:00"),
    ])
    monkeypatch.setattr(comp, "_EVENT_VS_EVENT_DATE_GUARD", False)
    result = consolidate(db[0], db[1])
    assert result["superseded"] == 1, result
    assert result["flagged"] == 0, result
    assert _row(db[0], f1)["status"] == "superseded"
    assert _row(db[0], f2)["status"] == "active"
