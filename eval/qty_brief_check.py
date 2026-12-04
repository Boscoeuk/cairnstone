"""Phase 19 brief-level check: does the fix change what a brief can answer?

Model-free and deterministic. For every one of the 74 phase 18 knowledge-update
questions this rebuilds arm (b)'s brief twice from the frozen pristine brain:
once under the pre-phase-19 rule (quantity slots retired the older fact) and
once under the fixed rule (quantity slots flag, never retire). It then reports,
per question:

- how many quantity facts the old rule retired;
- whether the fact that carried the CURRENT value is still in the fixed brief
  (the answer-critical check — a brief must never lose the newer value);
- the brief's token estimate under each rule and whether the budget is held.

No model calls; embeddings are read from the brain's own cache, exactly as
eval/ku_mechanism.py does.

Usage: .venv/bin/python eval/qty_brief_check.py
"""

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
OUT = Path("eval/results/qty-brief-check.json")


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


def qty_retired(conn, before, brain):
    """(retired qty fact ids, {old_id: new_id}) for the pass just run."""
    rows = conn.execute(
        "SELECT id, text, superseded_by FROM facts WHERE status = 'superseded'"
    ).fetchall()
    ids, pairs = [], {}
    for r in rows:
        if r["id"] in before:
            if any(k.startswith("cat:qty:")
                   for k, _v in comp._fact_slots(r["text"])):
                ids.append(r["id"])
                pairs[r["id"]] = r["superseded_by"]
    return ids, pairs


def main():
    data = json.loads(RESULT.read_text())
    budget = data["budget_tokens"]
    rows = data["rows"]
    questions = {q["question_id"]: q for q in json.loads(DATASET.read_text())}
    detail = []
    totals = {"questions": 0, "old_qty_retired": 0, "newer_missing_fixed": 0,
              "regressions": 0, "tokens_old": 0, "tokens_fixed": 0,
              "selected_old": 0, "selected_fixed": 0, "notes_old": 0,
              "notes_fixed": 0}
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
            # --- old rule: quantity slots retire (the pre-phase-19 behaviour).
            (tmp / "old").mkdir(exist_ok=True)
            conn_o, brain_o = open_copy(src, tmp / "old")
            before = {x["id"] for x in conn_o.execute(
                "SELECT id FROM facts WHERE status = 'active'")}
            saved = comp._ADVISORY_SLOTS
            comp._ADVISORY_SLOTS = frozenset(saved - {"qty"})
            comp.consolidate(conn_o, brain_o)
            comp._ADVISORY_SLOTS = saved
            old_ids, old_pairs = qty_retired(conn_o, before, brain_o)
            _s_o, brief_o, _sel_o = retrieve.build_brief(
                conn_o, brain_o, question, budget)
            conn_o.close()
            # --- fixed rule.
            (tmp / "fix").mkdir(exist_ok=True)
            conn_f, brain_f = open_copy(src, tmp / "fix")
            comp.consolidate(conn_f, brain_f)
            _s_f, brief_f, _sel_f = retrieve.build_brief(
                conn_f, brain_f, question, budget)
            current_lost = []
            regressions = []
            for old_id, new_id in old_pairs.items():
                newer = conn_f.execute("SELECT text FROM facts WHERE id = ?",
                                       (new_id,)).fetchone()
                newer_text = newer["text"] if newer else ""
                if not newer_text or newer_text not in brief_f:
                    current_lost.append({"qid": qid, "old_id": old_id,
                                         "new_id": new_id,
                                         "newer_text": newer_text})
                # A regression is a fact the OLD brief carried and the fixed
                # brief does not — the fix must never remove information.
                if newer_text and newer_text in brief_o \
                        and newer_text not in brief_f:
                    regressions.append(new_id)
            conn_f.close()
            t_o = retrieve._token_estimate(brief_o)
            t_f = retrieve._token_estimate(brief_f)
            row = {
                "question_id": qid,
                "old_qty_retired": len(old_ids),
                "newer_missing_fixed": len(current_lost),
                "regressions": len(regressions),
                "tokens_old": t_o,
                "tokens_fixed": t_f,
                "selected_old": len(_sel_o),
                "selected_fixed": len(_sel_f),
                "notes_old": brief_o.count("Earlier:"),
                "notes_fixed": brief_f.count("Earlier:"),
                "lost": current_lost,
            }
            detail.append(row)
            totals["old_qty_retired"] += row["old_qty_retired"]
            totals["newer_missing_fixed"] += row["newer_missing_fixed"]
            totals["regressions"] += row["regressions"]
            totals["tokens_old"] += t_o
            totals["tokens_fixed"] += t_f
            totals["selected_old"] += row["selected_old"]
            totals["selected_fixed"] += row["selected_fixed"]
            totals["notes_old"] += row["notes_old"]
            totals["notes_fixed"] += row["notes_fixed"]
            print("%-14s old_qty_retired=%d newer_missing=%d regress=%d "
                  "tokens %d -> %d notes %d -> %d"
                  % (qid, row["old_qty_retired"], row["newer_missing_fixed"],
                     row["regressions"], t_o, t_f, row["notes_old"],
                     row["notes_fixed"]))
    affected = [d for d in detail if d["old_qty_retired"]]
    print("\nquestions=%d  affected_by_the_fix=%d"
          % (totals["questions"], len(affected)))
    print("quantity retirements under the old rule: %d"
          % totals["old_qty_retired"])
    print("questions where the CURRENT-value fact is absent from the fixed "
          "brief: %d" % totals["newer_missing_fixed"])
    print("REGRESSIONS (fact in old brief, missing from fixed brief): %d"
          % totals["regressions"])
    print("brief tokens: old total %d, fixed total %d, delta %+d"
          % (totals["tokens_old"], totals["tokens_fixed"],
             totals["tokens_fixed"] - totals["tokens_old"]))
    print("selected facts: old total %d, fixed total %d"
          % (totals["selected_old"], totals["selected_fixed"]))
    print("'Earlier:' notes: old %d, fixed %d"
          % (totals["notes_old"], totals["notes_fixed"]))
    OUT.write_text(json.dumps({"budget_tokens": budget, "totals": totals,
                               "rows": detail}, indent=1))


if __name__ == "__main__":
    main()
