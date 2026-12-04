"""Compare the shipped phase-19 brief (baseline dump) with the phase-20 brief
for one question, listing the record lines each carries."""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "src")
sys.path.insert(0, ".")

from cairnstone import compile as comp
from cairnstone import retrieve, store

QID = sys.argv[1]
BASELINE = Path(sys.argv[2] if len(sys.argv) > 2
                else "eval/results/date-brief-arm-head.json")
KU_DB = Path("eval/results/ku-db")
DATASET = Path("eval/datasets/longmemeval_s_cleaned.json")
data = json.loads(Path("eval/results/ku-paired-74q.json").read_text())
budget = data["budget_tokens"]
questions = {q["question_id"]: q for q in json.loads(DATASET.read_text())}
question = questions[QID]["question"]
base = json.loads(BASELINE.read_text())["arms"][QID]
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
    (tmp / "f").mkdir()
    cf, bf = open_copy(tmp / "f")
    comp.consolidate(cf, bf)
    _s, brief_f, sel_f = retrieve.build_brief(cf, bf, question, budget)
    cf.close()

print("QUESTION:", question)
print("\n--- SHIPPED records ---")
for line in base["brief"].splitlines():
    if line.startswith("- ") or line.startswith("Earlier:"):
        print(line)
print("\n--- FIXED records ---")
for line in brief_f.splitlines():
    if line.startswith("- ") or line.startswith("Earlier:"):
        print(line)
print("\nLOST:", [t for t in base["selected"] if t not in brief_f])
