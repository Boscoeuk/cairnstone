"""Dump the old-rule and fixed-rule brief for one question to see the delta."""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "src")
sys.path.insert(0, ".")

from cairnstone import compile as comp
from cairnstone import retrieve, store

QID = sys.argv[1] if len(sys.argv) > 1 else "b6019101"
KU_DB = Path("eval/results/ku-db")
DATASET = Path("eval/datasets/longmemeval_s_cleaned.json")
data = json.loads(Path("eval/results/ku-paired-74q.json").read_text())
budget = data["budget_tokens"]
questions = {q["question_id"]: q for q in json.loads(DATASET.read_text())}
question = questions[QID]["question"]
src = KU_DB / ("%s.db" % QID)


def open_copy(tmp):
    dst = tmp / src.name
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dst))
    s.backup(d)
    s.close()
    d.close()
    conn = store.init_db(str(dst))
    brain = conn.execute("SELECT id FROM brains ORDER BY id LIMIT 1").fetchone()["id"]
    return conn, brain


with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    (tmp / "o").mkdir()
    (tmp / "f").mkdir()
    co, bo = open_copy(tmp / "o")
    saved = comp._EVENT_VS_EVENT_DATE_GUARD
    comp._EVENT_VS_EVENT_DATE_GUARD = False
    comp.consolidate(co, bo)
    comp._EVENT_VS_EVENT_DATE_GUARD = saved
    _, brief_o, sel_o = retrieve.build_brief(co, bo, question, budget)
    co.close()
    cf, bf = open_copy(tmp / "f")
    comp.consolidate(cf, bf)
    _, brief_f, sel_f = retrieve.build_brief(cf, bf, question, budget)
    cf.close()

print("=" * 30, "OLD RULE", "=" * 30)
print(brief_o)
print("\n" + "=" * 30, "FIXED RULE", "=" * 30)
print(brief_f)
print("\nOLD selected ids:", [f["id"] for f in sel_o])
print("FIXED selected ids:", [f["id"] for f in sel_f])
print("budget:", budget, "tokens old/fixed:", retrieve._token_estimate(brief_o),
      retrieve._token_estimate(brief_f))
