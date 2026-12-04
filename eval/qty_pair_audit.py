"""Phase 19 audit and measurement: quantity-slot retirement precision.

Model-free. Two corpora — the 27 real brains the collateral probe uses, and the
74 pristine knowledge-update brains from the phase 18 run — are copied (SQLite
backup API), dedupe is run on the copy in the real order, and then every pair of
active facts that shares a `cat:qty:` slot key with different values is
enumerated. Each pair is labelled by hand against the corpus:

- `true_update` — the two facts are one measurement of one thing, with a newer
  value (retiring the older loses nothing that is not still stated);
- `distinct_attribute` — the two facts measure different things that happen to
  collide on the key (retiring the older deletes a true fact).

The consolidation pass then runs on the same copy and each pair's real outcome
is read back from the fact statuses and the `fact.contradiction_flagged` events,
so the reported precision is what the CODE does, not a re-implementation of it.

`--mutant` drops `qty` from the advisory set first, which is the pre-phase-19
behaviour; running both modes gives the before/after table in
reports/phase19-report.md.

Usage: .venv/bin/python eval/qty_pair_audit.py [--mutant] [--limit N]
"""

import hashlib
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from cairnstone import compile as comp
from cairnstone import store

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_FIXED = os.path.join(REPO, "eval", "results", "qty-pairs.json")
OUT_MUTANT = os.path.join(REPO, "eval", "results", "qty-pairs-mutant.json")


# --------------------------------------------------------------- hand labels
#
# Keyed by sig() — a stable digest of (slot key, older text, newer text) — so a
# re-run against new data reports any unlabelled pair instead of guessing.

def sig(key, older, newer):
    return hashlib.sha1(
        ("%s\n%s\n%s" % (key, older, newer)).encode()).hexdigest()[:12]


LABELS = {
    # --- true updates: one measurement of one thing, with a newer value.
    "47a9f1059b5e": ("true_update",
                     "Fitbit Charge 3 tenure 6 -> 9 months"),
    "14bd91cdf495": ("true_update", "Luna tenure 6 -> 9 months"),
    "60dcc155252b": ("true_update",
                     "Dr Smith session cadence every two weeks -> every week"),
    "506562ac2c7a": ("true_update", "egg stock 30 -> 20 dozen"),
    "a59b374fdfad": ("true_update",
                     "MCU films 4 -> 5 in a rolling 3-month window"),
    "509c0d436fa3": ("true_update", "Emma recipes tried 2 -> 3"),
    "b934a3fd8f2b": ("true_update", "H&M tops bought 3 -> owns 5"),
    "b1dada0eee7f": ("true_update", "yoga twice -> three times a week"),
    # --- distinct attributes: different things that collide on the key.
    "b22e5f924e20": ("distinct_attribute",
                     "two different DaySculpting processes, each with its own "
                     "duration"),
    "f18e3a06ef0e": ("distinct_attribute",
                     "coupons for different products (Tide vs Bounty); the "
                     "brand is the attribute"),
    "2490ff71ba2e": ("distinct_attribute",
                     "same Tide/Bounty coupon pair, second phrasing"),
    "5b07ab6061fb": ("distinct_attribute",
                     "Luna waking the user at 4:30 vs the user swimming; "
                     "different activities"),
    "bbce7382718c": ("distinct_attribute",
                     "user waking at 6:30 vs swimming; different activities"),
    "63e9432fd35e": ("distinct_attribute",
                     "sneakers worn almost daily vs running 3x/week; "
                     "different activities"),
}


def real_corpus():
    """The 27 real databases (same set as eval/probe_phase17.py)."""
    dbs = [os.path.join(REPO, "eval", "dogfood", "session.db")]
    for sub in ("cairn-db", "cairnstone-db"):
        for name in ("conv-26.db", "conv-30.db"):
            dbs.append(os.path.join(REPO, "eval", "results", sub, name))
    lme = os.path.join(REPO, "eval", "results", "lme-db")
    dbs.extend(sorted(os.path.join(lme, n) for n in os.listdir(lme)
                      if n.endswith(".db")))
    return dbs


def ku_corpus():
    """The pristine (unconsolidated) phase 18 brains."""
    ku = os.path.join(REPO, "eval", "results", "ku-db")
    return sorted(os.path.join(ku, n) for n in os.listdir(ku)
                  if n.endswith(".db") and ".consolidated" not in n)


def _active_facts(conn, brain):
    return conn.execute(
        "SELECT f.id, f.text, f.page_id, p.path, f.capture_id, c.captured_at"
        " FROM facts f"
        " JOIN pages p ON p.id = f.page_id"
        " JOIN captures c ON c.id = f.capture_id"
        " WHERE p.brain_id = ? AND f.status = 'active'"
        " AND f.duplicate_of IS NULL",
        (brain,)).fetchall()


def pairs_in_db(conn, brain):
    """Every qty-slot disagreement pair among active canonical facts."""
    by_entity = {}
    for r in _active_facts(conn, brain):
        by_entity.setdefault(comp._page_entity(r["path"]), []).append(r)
    out = []
    for entity, facts in by_entity.items():
        claims = {}
        for r in facts:
            for key, value in comp._fact_slots(r["text"]):
                if not key.startswith("cat:qty:"):
                    continue
                claims.setdefault(key, []).append((value, r))
        for key, entries in claims.items():
            if len({comp._value_key(e[0]) for e in entries}) < 2:
                continue
            for i in range(len(entries)):
                for j in range(i + 1, len(entries)):
                    va, ra = entries[i]
                    vb, rb = entries[j]
                    if comp._value_key(va) == comp._value_key(vb):
                        continue
                    older, newer = ((ra, rb) if ra["captured_at"] <= rb["captured_at"]
                                    else (rb, ra))
                    out.append({
                        "key": key,
                        "entity": entity,
                        "older": older["text"],
                        "newer": newer["text"],
                        "older_stamp": older["captured_at"],
                        "newer_stamp": newer["captured_at"],
                        "older_id": older["id"],
                        "newer_id": newer["id"],
                        "same_instant": ra["captured_at"] == rb["captured_at"],
                    })
    return out


def _outcome(conn, pair):
    """What the code did to this pair: retire / flag / nothing."""
    ids = (pair["older_id"], pair["newer_id"])
    statuses = [conn.execute("SELECT status FROM facts WHERE id = ?",
                             (i,)).fetchone()["status"] for i in ids]
    if "superseded" in statuses:
        return "retire"
    flagged = conn.execute(
        "SELECT COUNT(*) FROM change_events WHERE kind ="
        " 'fact.contradiction_flagged' AND subject_id IN (?, ?)",
        ids).fetchone()[0]
    return "flag" if flagged else "nothing"


def main():
    mutant = "--mutant" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    if mutant:
        comp._ADVISORY_SLOTS = frozenset(comp._ADVISORY_SLOTS - {"qty"})
    dbs = real_corpus() + ku_corpus()
    if limit:
        dbs = dbs[:limit]
    records = []
    unlabelled = []
    with tempfile.TemporaryDirectory() as tmp:
        for src in dbs:
            if not os.path.exists(src):
                print("missing: %s" % src, file=sys.stderr)
                continue
            dst = os.path.join(tmp, os.path.basename(src))
            src_conn = sqlite3.connect(src)
            dst_conn = sqlite3.connect(dst)
            src_conn.backup(dst_conn)
            src_conn.close()
            conn = store.init_db(dst)  # migrates the copy only
            brain = conn.execute("SELECT id FROM brains").fetchone()[0]
            comp.dedupe(conn, brain)  # the real order: link, then compare
            pairs = pairs_in_db(conn, brain)
            if not pairs:
                conn.close()
                dst_conn.close()
                continue
            comp.consolidate(conn, brain)
            for p in pairs:
                p["outcome"] = _outcome(conn, p)
                p["db"] = os.path.relpath(src, REPO)
                p["sig"] = sig(p["key"], p["older"], p["newer"])
                lab = LABELS.get(p["sig"])
                if lab is None:
                    unlabelled.append(p)
                else:
                    p["label"], p["reason"] = lab
                records.append(p)
            conn.close()
            dst_conn.close()
    # Collapse identical pairs that recur across databases (the conv-26/conv-30
    # variants and the _abs twins), keeping every occurrence as provenance.
    merged = {}
    for r in records:
        m = merged.setdefault(r["sig"], {
            "sig": r["sig"], "key": r["key"], "entity": r["entity"],
            "older": r["older"], "newer": r["newer"],
            "older_stamp": r["older_stamp"], "newer_stamp": r["newer_stamp"],
            "same_instant": r["same_instant"], "label": r.get("label"),
            "reason": r.get("reason"), "outcomes": {}, "dbs": [],
        })
        m["dbs"].append(r["db"])
        m["outcomes"][r["outcome"]] = m["outcomes"].get(r["outcome"], 0) + 1
    out = sorted(merged.values(), key=lambda m: (m["label"] or "zz", m["key"]))
    with open(OUT_MUTANT if mutant else OUT_FIXED, "w") as fh:
        json.dump({"mode": "mutant" if mutant else "fixed",
                   "databases": len(dbs), "records": len(records),
                   "distinct_pairs": len(out), "pairs": out}, fh, indent=1)

    tp = fp = fn = tn = 0
    for m in out:
        retired = m["outcomes"].get("retire", 0)
        if m["label"] == "true_update":
            tp += 1 if retired else 0
            fn += 0 if retired else 1
        else:
            fp += 1 if retired else 0
            tn += 0 if retired else 1
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    print("mode=%s databases=%d records=%d distinct_pairs=%d"
          % ("mutant" if mutant else "fixed", len(dbs), len(records), len(out)))
    print("labelled: true_update=%d distinct_attribute=%d"
          % (tp + fn, fp + tn))
    print("retirements: true_update=%d destructive=%d missed=%d"
          % (tp, fp, fn))
    print("precision=%.3f recall=%.3f destructive_retirements=%d"
          % (precision, recall, fp))
    for m in out:
        print("\n%s  %s  %s  x%d" % (m["sig"], m["label"] or "UNLABELLED",
                                     m["key"], len(m["dbs"])))
        print("  outcome: %s" % json.dumps(m["outcomes"]))
        print("  older: %s" % m["older"])
        print("  newer: %s" % m["newer"])
    if unlabelled:
        print("\nUNLABELLED PAIRS (add to LABELS): %d" % len(unlabelled))
        for p in unlabelled:
            print("  %s  %s\n    older: %s\n    newer: %s"
                  % (p["sig"], p["key"], p["older"], p["newer"]))


if __name__ == "__main__":
    main()
