"""Dump one arm of the phase-20 brief check: the brief each of the 74
knowledge-update questions gets from the code as it currently stands.

Run this in a checkout of the PRE-phase-20 code (e.g. a git worktree at the
commit before the fix) to produce the baseline that
`eval/date_brief_check.py --baseline-json` compares against. Model-free: the
frozen pristine brains are copied, consolidated and asked exactly as the
harness does, with no model calls.

Usage: .venv/bin/python eval/date_brief_arm.py eval/results/date-brief-arm-head.json
"""

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.environ.get("CAIRNSTONE_SRC", "src"))
sys.path.insert(0, ".")

from cairnstone import compile as comp
from cairnstone import retrieve, store

RESULT = Path("eval/results/ku-paired-74q.json")
KU_DB = Path("eval/results/ku-db")
DATASET = Path("eval/datasets/longmemeval_s_cleaned.json")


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


def main():
    out_path = Path(sys.argv[1])
    data = json.loads(RESULT.read_text())
    budget = data["budget_tokens"]
    questions = {q["question_id"]: q for q in json.loads(DATASET.read_text())}
    arms = {}
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for r in data["rows"]:
            qid = r["question_id"]
            src = KU_DB / ("%s.db" % qid)
            if not src.exists():
                continue
            q = questions.get(qid)
            if q is None:
                continue
            conn, brain = open_copy(src, tmp)
            before = {x["id"] for x in conn.execute(
                "SELECT id FROM facts WHERE status = 'active'")}
            comp.consolidate(conn, brain)
            retired = []
            for r2 in conn.execute(
                    "SELECT id, text FROM facts WHERE status = 'superseded'"):
                if r2["id"] in before and any(
                        not k.startswith("cat:")
                        for k, _v in comp._fact_slots(r2["text"])):
                    retired.append(r2["id"])
            _s, brief, sel = retrieve.build_brief(conn, brain, q["question"],
                                                  budget)
            conn.close()
            arms[qid] = {
                "brief": brief,
                "selected": [f["text"] for f in sel],
                "tokens": retrieve._token_estimate(brief),
                "notes": brief.count("Earlier:"),
                "date_retired_ids": retired,
            }
    out_path.write_text(json.dumps({"budget_tokens": budget, "arms": arms},
                                   indent=1))
    print("wrote %d arms to %s" % (len(arms), out_path))


if __name__ == "__main__":
    main()
