"""Phase 20 audit and measurement: numeric/date-slot retirement precision.

Model-free. Two corpora — the 27 real brains the collateral probe uses, and the
74 pristine knowledge-update brains from the phase 18 run — are copied (SQLite
backup API), dedupe is run on the copy in the real order, and then every pair of
active facts that shares a NON-ADVISORY numeric/date slot key
(`_split_subject_slot`, i.e. a key that does not start with `cat:`) with
different values is enumerated. Each pair that the pass can act on is labelled
by hand against the corpus:

- `true_update` — one attribute or occurrence with a newer value; retiring the
  older loses nothing that is not still stated;
- `restatement` — the same claim re-extracted (e.g. "since December" restated as
  "since 2022-12-01"); retiring either loses nothing;
- `dataset_duplicate` — the dataset repeats one session body with a different
  session date header, so the two "dates" are one utterance restamped;
- `dataset_self_contradiction` — two incompatible values with no real-world
  resolution (age going backwards); newest-first is the only rule available;
- `ambiguous_reschedule` — the corpus cannot tell a rescheduled occurrence from
  a repeated statement, so neither reading is provably right;
- `ambiguous_extraction_conflict` — one occurrence (or one attribute) whose two
  extracted values disagree because extraction resolved the date, or the value,
  differently from the same utterance or at the same capture time. The corpus
  cannot tell which extraction is right, so the flag is the right outcome but
  the pair is not evidence of two distinct events (phase 20 rework: rework
  review t_f32ae4a4 moved six such pairs here from `distinct_occurrence`);
- `distinct_occurrence` — two genuinely separate occurrences (or measurement
  windows); retiring the older deletes a true fact.

`destructive` = a `distinct_occurrence` retirement (confirmed) or an
`ambiguous_reschedule` / `ambiguous_extraction_conflict` retirement (possible):
retiring it is provably, or possibly, wrong.

The consolidation pass then runs on the same copy and each pair's real outcome is
read back from the fact statuses and the `fact.contradiction_flagged` events, so
the reported numbers are what the CODE does, not a re-implementation of it.

`--mutant` sets `compile._EVENT_VS_EVENT_DATE_GUARD = False`, which flips only
the new event-vs-event date branch and reproduces the pre-phase-20 pass exactly.
Running both modes gives the before/after table in reports/phase20-report.md.

Usage: .venv/bin/python eval/date_pair_audit.py [--mutant] [--limit N]
"""

import hashlib
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cairnstone import compile as comp
from cairnstone import store
import qty_pair_audit as qa

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_FIXED = os.path.join(REPO, "eval", "results", "date-pairs.json")
OUT_MUTANT = os.path.join(REPO, "eval", "results", "date-pairs-mutant.json")


# --------------------------------------------------------------- hand labels
#
# Keyed by sig() — a stable digest of (slot key, older text, newer text) — so a
# re-run against new data reports any unlabelled pair instead of guessing.

def sig(key, older, newer):
    return hashlib.sha1(
        ("%s\n%s\n%s" % (key, older, newer)).encode()).hexdigest()[:12]


LABELS = {
    # --- the nine pairs the pre-phase-20 pass retired on this corpus, each
    # labelled against the corpus (capture bodies, session dates and quotes).
    "818c69b873a9": ("true_update",
                     "Fitbit Charge 3 tenure 6 -> 9 months: same device, the "
                     "tenure grew by exactly the elapsed time (captures "
                     "2023-06-18 and 2023-09-02); the older value is stale"),
    "b733f59f8331": ("restatement",
                     "Dear Evan Hansen 'since December 2022' restated as "
                     "'since 2022-12-01' in the same day's later session "
                     "(both quotes say 'since December'); one claim, two "
                     "extractions"),
    "1488a7430aaa": ("ambiguous_reschedule",
                      "dress-shoe donation plan 2023-08-12 -> 2023-12-02: the "
                      "same sentence ('donate ... this Saturday') recurs 3.5 "
                      "months later, so the corpus cannot tell a postponed "
                      "plan from a second donation"),
    "a275e662c93c": ("ambiguous_reschedule",
                      "dress-shoe donation plan 2023-05-27 -> 2023-06-03: the "
                      "same 'this Saturday' sentence recurs 4 days later; "
                      "reschedule and repeated statement are indistinguishable"),
    "adf19cd6fee6": ("true_update",
                     "to-watch list 20 -> 25 titles, two days apart "
                     "(2023-05-20 -> 2023-05-22); the list grew, the older "
                     "count is stale"),
    "c847bfce409b": ("dataset_self_contradiction",
                     "age 32 -> 30: the user cannot lose two years in 25 days "
                     "(2023-05-05 -> 2023-05-30); newest-first is the only "
                     "available rule, so retiring 32 is rule-correct"),
    "d1e14191ad33": ("true_update",
                     "MCU films 4 -> 5 in a rolling 3-month window measured 9 "
                     "days apart; the current answer is 5 (dataset answer 5)"),
    "956e335fd014": ("dataset_duplicate",
                     "Walmart 2023-06-03 -> 2023-07-08: the two captures carry "
                     "identical 2,841-character bodies (only the 'Session "
                     "date:' header differs), so the two dates are one "
                     "utterance restamped, not two visits"),
    "e0e5b74f6f25": ("ambiguous_reschedule",
                     "baby shower 2023-06-11 -> 2023-07-02: the same 'coming "
                     "up next weekend' sentence recurs three weeks later; a "
                     "moved shower and a repeated sentence look identical"),
    # --- the remaining 57 pairs: already flagged pre-phase-20 (the captures
    # share one timestamp, or N11/existing equal-instant handling applied), so
    # the guard does not change their outcome. Labelled so the audit covers the
    # whole corpus rather than only the pairs whose outcome moved.
    # Phase 20 rework (review t_f32ae4a4): six pairs previously labelled
    # `distinct_occurrence` are ONE occurrence with an inconsistently extracted
    # date and moved to `ambiguous_extraction_conflict`; the Hill's Science Diet
    # coupon pair is two coupons held together (distinct, not a true update); the
    # 13/14-year-old kid pair is an extraction conflict at one capture time.
    # Historical facts that recur once per year are separate occurrences: the
    # same slot key ("won master at augusta national golf club") holds many
    # true values, and retiring one would delete a true fact.
    "07ab28c6d9be": ("distinct_occurrence",
                     "Arnold Palmer won the 1958 and 1962 Masters: two "
                     "separate wins, not one attribute changing"),
    "9f8d31340f8c": ("distinct_occurrence",
                     "Arnold Palmer won the 1958 and 1964 Masters: two wins"),
    "324a7a4047a3": ("distinct_occurrence",
                     "Arnold Palmer won the 1958 and 1970 Masters: two wins"),
    "fc164261ad09": ("distinct_occurrence",
                     "Arnold Palmer won the 1962 and 1964 Masters: two wins"),
    "655bf141d658": ("distinct_occurrence",
                     "Arnold Palmer won the 1962 and 1970 Masters: two wins"),
    "52caa96ee895": ("distinct_occurrence",
                     "Arnold Palmer won the 1964 and 1970 Masters: two wins"),
    "51a024cf1ee5": ("distinct_occurrence",
                     "Jack Nicklaus won the 1963 and 1965 Masters: two wins"),
    "6c35d032e728": ("distinct_occurrence",
                     "Jack Nicklaus won the 1963 and 1966 Masters: two wins"),
    "0b9c4cb2df51": ("distinct_occurrence",
                     "Jack Nicklaus won the 1963 and 1972 Masters: two wins"),
    "2cb0925a3878": ("distinct_occurrence",
                     "Jack Nicklaus won the 1963 and 1975 Masters: two wins"),
    "6f0c6ea790b9": ("distinct_occurrence",
                     "Jack Nicklaus won the 1963 and 1980 Masters: two wins"),
    "0030e0b59cb7": ("distinct_occurrence",
                     "Jack Nicklaus won the 1963 and 1986 Masters: two wins"),
    "b9290e26e567": ("distinct_occurrence",
                     "Jack Nicklaus won the 1965 and 1966 Masters: two wins"),
    "d33bb7fb7f02": ("distinct_occurrence",
                     "Jack Nicklaus won the 1965 and 1972 Masters: two wins"),
    "af65ee4362b3": ("distinct_occurrence",
                     "Jack Nicklaus won the 1965 and 1975 Masters: two wins"),
    "931abcc49aaa": ("distinct_occurrence",
                     "Jack Nicklaus won the 1965 and 1980 Masters: two wins"),
    "cc4d3ab80669": ("distinct_occurrence",
                     "Jack Nicklaus won the 1965 and 1986 Masters: two wins"),
    "a4412b7e9ee9": ("distinct_occurrence",
                     "Jack Nicklaus won the 1966 and 1972 Masters: two wins"),
    "c3ac8790c391": ("distinct_occurrence",
                     "Jack Nicklaus won the 1966 and 1975 Masters: two wins"),
    "62096fca8a1c": ("distinct_occurrence",
                     "Jack Nicklaus won the 1966 and 1980 Masters: two wins"),
    "e10a2cb3394a": ("distinct_occurrence",
                     "Jack Nicklaus won the 1966 and 1986 Masters: two wins"),
    "a67bf3b28daf": ("distinct_occurrence",
                     "Jack Nicklaus won the 1972 and 1975 Masters: two wins"),
    "a99c1fb75047": ("distinct_occurrence",
                     "Jack Nicklaus won the 1972 and 1980 Masters: two wins"),
    "1cd3bc3bd80a": ("distinct_occurrence",
                     "Jack Nicklaus won the 1972 and 1986 Masters: two wins"),
    "7a997134a437": ("distinct_occurrence",
                     "Jack Nicklaus won the 1975 and 1980 Masters: two wins"),
    "d11151b77114": ("distinct_occurrence",
                     "Jack Nicklaus won the 1975 and 1986 Masters: two wins"),
    "865c592e4467": ("distinct_occurrence",
                     "Jack Nicklaus won the 1980 and 1986 Masters: two wins"),
    "2f22f681889a": ("distinct_occurrence",
                     "Jack Nicklaus won the 1966 and 1972 British Opens at "
                     "Muirfield: two wins"),
    # Dated events that recur: separate occurrences.
    "137bf8904df7": ("distinct_occurrence",
                     "Mammoliti presented the affordable-housing motion in "
                     "June 2004 and again in September 2006 (different votes "
                     "and ordinal counts): two motions"),
    "7fe05dfd5c87": ("distinct_occurrence",
                     "Mammoliti presented the speeding-fines motion in "
                     "December 2004 and again in January 2006 (different "
                     "votes and ordinal counts): two motions"),
    "813d94aa6281": ("ambiguous_extraction_conflict",
                     "helpful responses in the freelancers Slack: the quote is "
                     "identical and extraction pinned it to 2023-08-03 in one "
                     "fact and 2023-08-05 in the other, so it is one session "
                     "with an inconsistent extracted date, not two"),
    "9cebb68e2a53": ("distinct_occurrence",
                     "costume fittings on 2023-04-05 and 2023-04-19: two "
                     "fittings"),
    "8e0a7ff3a36f": ("ambiguous_extraction_conflict",
                     "met Jason at 'the same TechConnect conference': the two "
                     "quotes name one conference (2023-05-16 / 2023-02-10-11 "
                     "are the extraction's dates), so one meeting, not two"),
    "ece58a888843": ("ambiguous_extraction_conflict",
                     "Emma Taylor book reading: same author, same novel, "
                     "'just' / 'recently' in the two quotes; extraction gave "
                     "2023-11-29 and 2023-11-22, so one event"),
    "2036f393d38f": ("ambiguous_extraction_conflict",
                     "'last weekend' in both quotes of the Effective "
                     "Communication workshop; extraction gave 2023-05-13 and "
                     "2023-05-14, so one session"),
    "307d9370e391": ("ambiguous_extraction_conflict",
                     "'that full-day workshop' in both quotes of the "
                     "project-management workshop; extraction gave 2023-05-16 "
                     "and 2023-05-10, so one session"),
    "dc920f662a1a": ("distinct_occurrence",
                     "the 2020 and the 1965 Daytona 500 were both postponed "
                     "for rain: two races"),
    "9f0aaf631c83": ("distinct_occurrence",
                     "PulseChain forecasts made the same day for different "
                     "target dates (2023-09-30 at 0.6 / 2023-06-30 at 0.8): "
                     "two dated predictions, not one changing"),
    "636313a54f1f": ("distinct_occurrence",
                     "PulseChain forecasts for 2023-09-30 at 0.6 and "
                     "2023-08-31 at 0.5: two dated predictions"),
    "8553954452fb": ("distinct_occurrence",
                     "PulseChain forecasts for 2023-09-30 at 0.6 and "
                     "2023-08-26 at 0.3: two dated predictions"),
    "ab7226545ef1": ("distinct_occurrence",
                     "PulseChain forecasts for 2023-06-30 at 0.8 and "
                     "2023-08-31 at 0.5: two dated predictions"),
    "6bb445e73e2c": ("distinct_occurrence",
                     "PulseChain forecasts for 2023-06-30 at 0.8 and "
                     "2023-08-26 at 0.3: two dated predictions"),
    "4ee85862e217": ("distinct_occurrence",
                     "PulseChain forecasts for 2023-08-31 at 0.5 and "
                     "2023-08-26 at 0.3: two dated predictions"),
    "df9991e95852": ("ambiguous_extraction_conflict",
                     "'next Saturday' in both quotes of the family dinner; "
                     "extraction gave 2023-06-10 and 2023-06-03, so one dinner"),
    "10262efec59d": ("distinct_occurrence",
                     "verse-by-verse James study of 1:12-18 and of 1:19-27: "
                     "two passages, two requests"),
    "7357b85a7e71": ("distinct_occurrence",
                     "woke at 7:30 on 2023-05-20 and at 9:30 on 2023-05-13: "
                     "two different mornings"),
    # Same claim re-extracted, or an attribute whose newer value supersedes:
    # retiring the older loses nothing. These were already flagged pre-fix (the
    # captures share one timestamp), so the guard does not change their
    # outcome; they are counted in the full-corpus recall figure.
    "a254db52ebfd": ("restatement",
                     "rewatched La La Land, restated with the session date "
                     "2023-12-10 attached: one claim"),
    "a115ca84d154": ("restatement",
                     "banana pancakes on the weekend of 2023-03-11, restated "
                     "as 2023-03-11/2023-03-12: one plan"),
    "11b933495d81": ("restatement",
                     "English classes at LINC, restated with 'since "
                     "2020-11' added: one enrolment"),
    "5c3970558702": ("restatement",
                     "'recently turned 32 (as of 2023-04-16)' and 'recently "
                     "turned 32 as of 2023-04-16': one claim"),
    "bf80be8c2e29": ("restatement",
                     "trip to New Zealand and Australia 'for 2024' restated "
                     "without the year: one plan (judgement call: the year "
                     "detail is dropped, not contradicted)"),
    "00747c7d465e": ("restatement",
                     "Japanese cooking classes since 2023-04-01 restated as "
                     "'since April 2023': one enrolment"),
    "5a654e382cf6": ("restatement",
                     "Ronald McDonald's crew-member job restated with 'since "
                     "February 2019' added: one job"),
    "7a2258fc82bd": ("distinct_occurrence",
                     "two coupons held together, not one coupon changing: the "
                     "capture says 'I also have a $1 off coupon ... in "
                     "addition to the $5 off coupon'"),
    "11fce6a5a39c": ("true_update",
                     "Joshua Tree festival lineup grew from two named acts to "
                     "three: the newer line-up is current"),
    "ee1b244264cd": ("ambiguous_extraction_conflict",
                     "kid aged 13 vs 14 from two prompts at the SAME capture "
                     "time: nothing says 'now', so it is either two children "
                     "or one child with an inconsistent extracted age"),
    "aca2ec8dd5cc": ("dataset_self_contradiction",
                     "'turned 32 on 2023-04-30' and 'turned 32 on "
                     "2023-05-28': the two dates cannot both be the birthday, "
                     "so newest-first is the only rule available"),
}

# The pairs the pre-phase-20 pass RETIRED (its decision surface): the nine the
# audit has to get right. The rest of the labelled corpus was already flagged
# before this phase, so it is reported for coverage, not for the phase's
# precision/recall.
PHASE_SURFACE = {
    "818c69b873a9", "b733f59f8331", "1488a7430aaa", "a275e662c93c",
    "adf19cd6fee6", "c847bfce409b", "d1e14191ad33", "956e335fd014",
    "e0e5b74f6f25",
}

# Label classes where retiring the older fact loses nothing that is not still
# stated (the resolution is safe). Everything else is destructive or possibly
# destructive: `distinct_occurrence` is confirmed, `ambiguous_reschedule` and
# `ambiguous_extraction_conflict` are possible.
RESOLVABLE = {"true_update", "restatement", "dataset_duplicate",
              "dataset_self_contradiction"}
CONFIRMED_DESTRUCTIVE = {"distinct_occurrence"}
POSSIBLY_DESTRUCTIVE = {"ambiguous_reschedule", "ambiguous_extraction_conflict"}


def real_corpus():
    """The 27 real brains (shared with the quantity audit)."""
    return qa.real_corpus()


def ku_corpus():
    """The 74 pristine (unconsolidated) phase 18 brains."""
    return qa.ku_corpus()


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
    """Every non-advisory numeric/date-slot disagreement pair among active
    canonical facts. `cat:` keys are excluded: `cat:qty:` and the categorical
    advisory slots flag already, and relationship_status is audited elsewhere."""
    by_entity = {}
    for r in _active_facts(conn, brain):
        by_entity.setdefault(comp._page_entity(r["path"]), []).append(r)
    out = []
    for entity, facts in by_entity.items():
        claims = {}
        for r in facts:
            for key, value in comp._fact_slots(r["text"]):
                if key.startswith("cat:"):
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
                        "date_disagreement": comp._is_date_disagreement(
                            va, vb, ra["text"], rb["text"]),
                        "quantity_measurement": any(
                            k.startswith("cat:qty:")
                            for k in (kk for kk, _vv in comp._fact_slots(
                                older["text"]))) or any(
                            k.startswith("cat:qty:")
                            for k in (kk for kk, _vv in comp._fact_slots(
                                newer["text"]))),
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
        # Flip exactly the phase-20 branch and nothing else.
        comp._EVENT_VS_EVENT_DATE_GUARD = False
    dbs = real_corpus() + ku_corpus()
    if limit:
        dbs = dbs[:limit]
    records = []
    unlabelled = []
    retired_ids = []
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
            before = {r[0] for r in conn.execute(
                "SELECT id FROM facts WHERE status = 'superseded'")}
            pairs = pairs_in_db(conn, brain)
            comp.consolidate(conn, brain)
            for r in conn.execute(
                    "SELECT id, text, superseded_by FROM facts"
                    " WHERE status = 'superseded'"):
                if r["id"] not in before:
                    retired_ids.append((os.path.basename(src), r["id"],
                                        r["text"], r["superseded_by"]))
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
            "same_instant": r["same_instant"],
            "date_disagreement": r["date_disagreement"],
            "quantity_measurement": r["quantity_measurement"],
            "label": r.get("label"), "reason": r.get("reason"),
            "outcomes": {}, "dbs": [],
        })
        m["dbs"].append(r["db"])
        m["outcomes"][r["outcome"]] = m["outcomes"].get(r["outcome"], 0) + 1
    out = sorted(merged.values(), key=lambda m: (m["label"] or "zz", m["key"]))
    with open(OUT_MUTANT if mutant else OUT_FIXED, "w") as fh:
        json.dump({"mode": "mutant" if mutant else "fixed",
                   "guard": comp._EVENT_VS_EVENT_DATE_GUARD,
                   "databases": len(dbs), "records": len(records),
                   "distinct_pairs": len(out),
                   "corpus_retirements": len(retired_ids),
                   "retired": [{"db": d, "id": i, "text": t, "by": b}
                               for d, i, t, b in retired_ids],
                   "pairs": out}, fh, indent=1)

    # Precision/recall over the labelled pairs the pass acts on. `resolvable`
    # labels are ones where retiring the older loses nothing; the rest are
    # destructive (confirmed) or possibly destructive (ambiguous).
    def _metrics(pairs):
        tp = fp = fn = tn = 0
        confirmed = possible = 0
        unlabelled_retired = []
        for m in pairs:
            retired = m["outcomes"].get("retire", 0)
            if m["label"] is None:
                if retired:
                    unlabelled_retired.append(m)
                continue
            if m["label"] in RESOLVABLE:
                tp += 1 if retired else 0
                fn += 0 if retired else 1
            else:
                fp += 1 if retired else 0
                tn += 0 if retired else 1
                if retired and m["label"] in CONFIRMED_DESTRUCTIVE:
                    confirmed += 1
                elif retired and m["label"] in POSSIBLY_DESTRUCTIVE:
                    possible += 1
        return {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "confirmed": confirmed, "possible": possible,
            "precision": tp / (tp + fp) if (tp + fp) else 1.0,
            "recall": tp / (tp + fn) if (tp + fn) else 0.0,
            "unlabelled_retired": unlabelled_retired,
        }

    print("mode=%s databases=%d records=%d distinct_pairs=%d "
          "corpus_retirements=%d"
          % ("mutant" if mutant else "fixed", len(dbs), len(records), len(out),
             len(retired_ids)))
    print("labelled resolvable=%d destructive_or_ambiguous=%d unlabelled=%d"
          % (sum(1 for m in out if m["label"] in RESOLVABLE),
             sum(1 for m in out if m["label"] in
                 CONFIRMED_DESTRUCTIVE | POSSIBLY_DESTRUCTIVE),
             len({p["sig"] for p in unlabelled})))
    for name, pairs in (
            ("phase surface (pairs the pre-fix pass retired)", [
                m for m in out if m["sig"] in PHASE_SURFACE]),
            ("full labelled corpus", out)):
        st = _metrics(pairs)
        print("%s: n=%d precision=%.3f (n=%d) recall=%.3f (n=%d) "
              "destructive_retirements=%d (confirmed=%d possible=%d)"
              % (name, len(pairs), st["precision"], st["tp"] + st["fp"],
                 st["recall"], st["tp"] + st["fn"], st["fp"],
                 st["confirmed"], st["possible"]))
        if st["unlabelled_retired"]:
            print("  UNLABELLED RETIREMENTS: %d — every retirement must carry "
                  "a label" % len(st["unlabelled_retired"]))
    print("\ncorpus retirements (every one must be labelled):")
    for d, i, t, b in retired_ids:
        print("  %s fact %s -> %s\n     %s" % (d, i, b, t))
    for m in out:
        print("\n%s  %s  %s  x%d  date_disagreement=%s qty=%s"
              % (m["sig"], m["label"] or "UNLABELLED", m["key"], len(m["dbs"]),
                 m["date_disagreement"], m["quantity_measurement"]))
        print("  outcome: %s" % json.dumps(m["outcomes"]))
        print("  older: %s" % m["older"])
        print("  newer: %s" % m["newer"])
    if unlabelled:
        print("\nUNLABELLED PAIRS (add to LABELS): %d"
              % len({p["sig"] for p in unlabelled}))
        seen = set()
        for p in unlabelled:
            if p["sig"] in seen:
                continue
            seen.add(p["sig"])
            print("  %s  %s  outcome=%s\n    older: %s\n    newer: %s"
                  % (p["sig"], p["key"], p["outcome"], p["older"], p["newer"]))


if __name__ == "__main__":
    main()
