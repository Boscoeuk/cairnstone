"""Phase 20 brief-level check: does the event-vs-event date guard change what a
brief can answer?

Model-free and deterministic. For every one of the 74 phase 18 knowledge-update
questions this rebuilds arm (b)'s brief twice from the frozen pristine brain:
once under the pre-phase-20 rule (`_EVENT_VS_EVENT_DATE_GUARD = False`, dated
occurrences retire the older fact) and once under the fixed rule (dated
occurrences flag, neither fact retires). It then reports, per question:

- how many numeric/date-slot facts the old rule retired;
- whether any fact the OLD brief carried is missing from the fixed brief (the
  regression check — the fix must never remove information);
- the brief's token estimate under each rule and whether the budget is held;
- the number of "Earlier: ..." contradiction notes under each rule, and how
  many of the newly flagged date pairs actually reach a note.

No model calls; embeddings are read from the brain's own cache, exactly as
eval/ku_mechanism.py does.

Usage: .venv/bin/python eval/date_brief_check.py
       .venv/bin/python eval/date_brief_check.py --baseline-json <path> [--out <path>]

With `--baseline-json` the "old" arm is taken from a dump produced by
`eval/date_brief_arm.py` in a checkout of the PRE-phase-20 code, so the
regression check compares the fixed brief against the brief the shipped code
actually produced, not against a locally reconstructed pre-guard arm.

The output path follows the mode (phase 20 R1b review note: the head dump used
to be written over `date-brief-check.json` and copied by hand): rule-to-rule
writes `eval/results/date-brief-check.json`, and the shipped-baseline mode
writes `eval/results/date-brief-check-head.json`. `--out` overrides either.
"""

import argparse
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "src")
sys.path.insert(0, ".")

from cairnstone import compile as comp
from cairnstone import retrieve, store

RESULT = Path("eval/results/ku-paired-74q.json")
KU_DB = Path("eval/results/ku-db")
DATASET = Path("eval/datasets/longmemeval_s_cleaned.json")
OUT = Path("eval/results/date-brief-check.json")


def open_copy(src: Path, tmp: Path):
    dst = tmp / src.name
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dst))
    s.backup(d)
    s.close()
    d.close()
    conn = store.init_db(str(dst))
    brain = conn.execute("SELECT id FROM brains ORDER BY id LIMIT 1").fetchone()["id"]
    return conn, brain


def date_retired(conn, before):
    """(retired numeric/date-slot fact ids, {old_id: new_id}) for the pass just
    run. `cat:` slots are excluded: they are advisory and never retire here."""
    rows = conn.execute(
        "SELECT id, text, superseded_by FROM facts WHERE status = 'superseded'"
    ).fetchall()
    ids, pairs = [], {}
    for r in rows:
        if r["id"] in before:
            if any(not k.startswith("cat:")
                   for k, _v in comp._fact_slots(r["text"])):
                ids.append(r["id"])
                pairs[r["id"]] = r["superseded_by"]
    return ids, pairs


def _texts(brief):
    """The record lines a brief renders (one per selected fact)."""
    out = []
    for line in brief.splitlines():
        if line.startswith("- "):
            out.append(line[2:])
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-json", default=None,
                        help="dump from eval/date_brief_arm.py in the "
                             "pre-phase-20 checkout; used as the 'old' arm")
    parser.add_argument("--out", default=None,
                        help="output JSON path (default: date-brief-check.json, "
                             "or date-brief-check-head.json with --baseline-json)")
    args = parser.parse_args()
    out = Path(args.out) if args.out else (
        OUT.with_name("date-brief-check-head.json")
        if args.baseline_json else OUT)
    baseline = None
    if args.baseline_json:
        baseline = json.loads(Path(args.baseline_json).read_text())["arms"]
    data = json.loads(RESULT.read_text())
    budget = data["budget_tokens"]
    rows = data["rows"]
    questions = {q["question_id"]: q for q in json.loads(DATASET.read_text())}
    detail = []
    totals = {"questions": 0, "old_date_retired": 0, "regressions": 0,
              "tokens_old": 0, "tokens_fixed": 0, "selected_old": 0,
              "selected_fixed": 0, "notes_old": 0, "notes_fixed": 0,
              "budget_exceeded_old": 0, "budget_exceeded_fixed": 0,
              "new_notes": 0}
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for r in rows:
            qid = r["question_id"]
            src = KU_DB / ("%s.db" % qid)
            if not src.exists():
                continue
            q = questions[qid]
            question = q["question"]
            totals["questions"] += 1
            if baseline is not None:
                # --- old arm from the pre-phase-20 checkout.
                base = baseline.get(qid)
                if base is None:
                    continue
                old_ids = base.get("date_retired_ids", [])
                old_texts = base["selected"]
                t_o = base["tokens"]
                n_o = base["notes"]
                s_o = len(old_texts)
                brief_o = base["brief"]
            else:
                # --- old rule: dated occurrences retire (pre-phase-20 behaviour).
                (tmp / "old").mkdir(exist_ok=True)
                conn_o, brain_o = open_copy(src, tmp / "old")
                before = {x["id"] for x in conn_o.execute(
                    "SELECT id FROM facts WHERE status = 'active'")}
                saved = comp._EVENT_VS_EVENT_DATE_GUARD
                comp._EVENT_VS_EVENT_DATE_GUARD = False
                comp.consolidate(conn_o, brain_o)
                comp._EVENT_VS_EVENT_DATE_GUARD = saved
                old_ids, old_pairs = date_retired(conn_o, before)
                _s_o, brief_o, sel_o = retrieve.build_brief(
                    conn_o, brain_o, question, budget)
                conn_o.close()
                old_texts = [f["text"] for f in sel_o]
                t_o = retrieve._token_estimate(brief_o)
                n_o = brief_o.count("Earlier:")
                s_o = len(sel_o)
            # --- fixed rule.
            (tmp / "fix").mkdir(exist_ok=True)
            conn_f, brain_f = open_copy(src, tmp / "fix")
            comp.consolidate(conn_f, brain_f)
            _s_f, brief_f, sel_f = retrieve.build_brief(
                conn_f, brain_f, question, budget)
            conn_f.close()
            # A regression is information the OLD brief carried and the fixed
            # brief does not: any fact text the old brief rendered that is
            # absent from the fixed brief's text (a fact moved into an
            # "Earlier: ..." note still counts as carried).
            regressions = [t for t in old_texts if t and t not in brief_f]
            t_f = retrieve._token_estimate(brief_f)
            row = {
                "question_id": qid,
                "old_date_retired": len(old_ids),
                "regressions": len(regressions),
                "regressed": regressions,
                "tokens_old": t_o,
                "tokens_fixed": t_f,
                "selected_old": s_o,
                "selected_fixed": len(sel_f),
                "notes_old": n_o,
                "notes_fixed": brief_f.count("Earlier:"),
                "budget_exceeded_old": t_o > budget,
                "budget_exceeded_fixed": t_f > budget,
            }
            detail.append(row)
            for k in ("old_date_retired", "regressions", "tokens_old",
                      "tokens_fixed", "selected_old", "selected_fixed",
                      "notes_old", "notes_fixed"):
                totals[k] += row[k]
            totals["budget_exceeded_old"] += 1 if row["budget_exceeded_old"] else 0
            totals["budget_exceeded_fixed"] += 1 if row["budget_exceeded_fixed"] else 0
            totals["new_notes"] += max(0, row["notes_fixed"] - row["notes_old"])
            if row["old_date_retired"] or row["regressions"] or \
                    row["tokens_old"] != row["tokens_fixed"]:
                print("%-14s old_date_retired=%d regress=%d tokens %d -> %d "
                      "selected %d -> %d notes %d -> %d"
                      % (qid, row["old_date_retired"], row["regressions"], t_o,
                         t_f, row["selected_old"], row["selected_fixed"],
                         row["notes_old"], row["notes_fixed"]))
    affected = [d for d in detail if d["old_date_retired"]]
    print("\nquestions=%d  affected_by_the_fix=%d"
          % (totals["questions"], len(affected)))
    print("numeric/date retirements under the old rule: %d"
          % totals["old_date_retired"])
    print("REGRESSIONS (record in old brief, missing from fixed brief): %d"
          % totals["regressions"])
    print("brief tokens: old total %d, fixed total %d, delta %+d"
          % (totals["tokens_old"], totals["tokens_fixed"],
             totals["tokens_fixed"] - totals["tokens_old"]))
    print("selected facts: old total %d, fixed total %d, delta %+d"
          % (totals["selected_old"], totals["selected_fixed"],
             totals["selected_fixed"] - totals["selected_old"]))
    print("'Earlier:' notes: old %d, fixed %d, new %d"
          % (totals["notes_old"], totals["notes_fixed"], totals["new_notes"]))
    print("budget exceeded: old %d, fixed %d"
          % (totals["budget_exceeded_old"], totals["budget_exceeded_fixed"]))
    out.write_text(json.dumps({"budget_tokens": budget, "totals": totals,
                               "rows": detail}, indent=1))
    print("wrote %s" % out)


if __name__ == "__main__":
    main()
