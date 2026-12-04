"""Phase 19 regression tests: a quantity slot can never retire a fact.

The audit in eval/qty_pair_audit.py labels every quantity-slot disagreement pair
in the measured corpora. Nine are one measurement with a newer value; six are
two different attributes that happen to share a key. Before this phase the pass
retired twelve of them — nine true updates and three true facts
(reports/phase19-report.md). These tests pin the fix: quantity slots are
advisory, so both facts stay active and the brief names the newer value.

The last test is the in-suite mutant proof: with `qty` removed from the advisory
set the destructive retirement comes back, so the guard is load-bearing.
"""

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
    conn = store.init_db(str(tmp_path / "phase19.db"))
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


# ------------------------------------------------ the three destructive pairs
#
# Real corpus texts. Before phase 19 each older fact below was retired by the
# newer one, although they describe different activities.

_DESTRUCTIVE_PAIRS = [
    ("The user wakes up at 6:30 AM every day, even on weekends",
     "User swims laps at their local pool 1-2 times a week as of 2023-03-14"),
    ("The user wears their black Adidas sneakers almost every day since "
     "getting them and finds them comfortable and versatile",
     "The user runs 3 times a week, with one longer run on the weekends and "
     "two shorter runs during the week"),
    ("The DaySculpting Morning Lift Process takes 15 minutes and includes a "
     "morning email and a video",
     "The DaySculpting Mid-Day Reconnect Process takes 5 minutes and involves "
     "a Tuning In Re-Connection that resets the brain"),
]


@pytest.mark.parametrize("older,newer", _DESTRUCTIVE_PAIRS)
def test_destructive_quantity_pair_stays_active_and_is_flagged(db, older,
                                                               newer):
    f1, f2 = _write(db, [
        ("misc/user", "user", older, "2023-03-01T00:00:00+00:00"),
        ("misc/user", "user", newer, "2023-03-02T00:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert _row(db[0], f1)["status"] == "active"
    assert _row(db[0], f2)["status"] == "active"
    assert result["superseded"] == 0, result
    assert result["flagged"] == 1, result


def test_luna_wake_and_swim_three_way_key_retires_nothing(db):
    """f0853d11.db: one `cat:qty:user:user:per_week` key carries three facts.
    Before phase 19 both wake facts were retired in favour of the swim one."""
    ids = _write(db, [
        ("people/user", "user",
         "Luna the cat has been waking the user up at 4:30 AM every day by "
         "pouncing on their chest", "2023-03-14T10:22:00+00:00"),
        ("misc/user", "user",
         "The user wakes up at 6:30 AM every day, even on weekends",
         "2023-03-14T10:22:00+00:00"),
        ("misc/user", "user",
         "User swims laps at their local pool 1-2 times a week as of "
         "2023-03-14", "2023-03-20T09:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    for fid in ids:
        assert _row(db[0], fid)["status"] == "active"
    assert result["superseded"] == 0, result
    assert result["flagged"] == 2, result


# ------------------------------------------------------- true updates survive
#
# A true update is flagged too: both facts stay live, and the brief's note names
# the newer value, so nothing is lost from the brain.

def test_true_quantity_update_keeps_both_facts_and_names_the_newer(db):
    older = "The user has 30 dozen eggs stocked up in the fridge as of 2023-01-11"
    newer = "As of 2023-03-15 the user had 20 dozen eggs stocked in the fridge"
    f1, f2 = _write(db, [
        ("misc/user", "user", older, "2023-01-11T23:15:00+00:00"),
        ("misc/user", "user", newer, "2023-03-15T10:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert _row(db[0], f1)["status"] == "active"
    assert _row(db[0], f2)["status"] == "active"
    assert result["superseded"] == 0 and result["flagged"] == 1, result
    _stable, volatile, _selected = retrieve.build_brief(
        db[0], db[1], "How many dozen eggs does the user have?", 4000)
    assert "Earlier:" in volatile, volatile
    assert "20 dozen eggs" in volatile, volatile
    assert "30 dozen eggs" in volatile, volatile


def test_quantity_slot_is_advisory_and_other_slots_still_retire(db):
    """The fix is scoped to quantities: a single-valued attribute still retires."""
    assert comp._is_advisory_slot("cat:qty:user:egg:count")
    assert not comp._is_advisory_slot("cat:relationship_status:caroline")
    f1, f2 = _write(db, [
        ("people/caroline", "caroline", "Caroline is single",
         "2023-05-01T00:00:00+00:00"),
        ("people/caroline", "caroline", "Caroline is married",
         "2023-06-01T00:00:00+00:00"),
    ])
    result = consolidate(db[0], db[1])
    assert _row(db[0], f1)["status"] == "superseded"
    assert _row(db[0], f2)["status"] == "active"
    assert result["superseded"] == 1, result


# ---------------------------------------------------------- mutant proof
#
# Removing `qty` from the advisory set restores the destructive retirement, so
# the guard is load-bearing and not incidentally covered by another rule.

def test_mutant_qty_not_advisory_retires_a_true_fact(db, monkeypatch):
    older = "The user wakes up at 6:30 AM every day, even on weekends"
    newer = "User swims laps at their local pool 1-2 times a week as of 2023-03-14"
    f1, f2 = _write(db, [
        ("misc/user", "user", older, "2023-03-01T00:00:00+00:00"),
        ("misc/user", "user", newer, "2023-03-02T00:00:00+00:00"),
    ])
    monkeypatch.setattr(comp, "_ADVISORY_SLOTS",
                        frozenset(comp._ADVISORY_SLOTS - {"qty"}))
    result = consolidate(db[0], db[1])
    assert _row(db[0], f1)["status"] == "superseded"
    assert _row(db[0], f2)["status"] == "active"
    assert result["superseded"] == 1, result
