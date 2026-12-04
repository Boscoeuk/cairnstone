# Phase 19 report — quantity retirement stops deleting true facts

**Date:** 2026-12-04. **Implementer:** Polly (coordinator; the fix and its measurement are deterministic
and model-free). **Review:** requested from Tes.

**Decision taken in this phase (the product question, item (b) on the card):** the consolidation pass
stays, as hygiene. Retirement is restricted to attributes that are provably single-valued (age,
location, occupation, relationship status, a date). A quantity measurement — a count, a duration, a
frequency — is **flagged, never retired**. The nightly pass still resolves contradictions it can prove
and now flags the ones it cannot prove instead of guessing; nothing is deleted. This is not an accuracy
claim and does not change the phase-18 verdict that consolidation does not measurably improve answers.

## Why this and not something else

Phase 18 measured consolidation at n=74: b 0.797 vs a 0.811, 1 gained and 2 lost, p=1.0, and the single
gain came from dedupe, not supersession. So retiring records has **no measured accuracy benefit**. It
does carry a measured correctness risk: the quantity-slot key shape `cat:qty:<subject>:<subject>:<unit>`
makes the attribute equal the subject by construction, so two facts about different activities collide
and the older one is retired — a true fact deleted from the brain. Tes found this on
`eval/results/lme-db/f0853d11.db`; phase 18 deferred the fix to "after the measurement". The measurement
is done, and a zero-benefit, non-zero-risk mechanism is exactly the one to make safe.

## The audit (the deciding measurement)

`eval/qty_pair_audit.py` enumerates every pair of active facts that share a `cat:qty:` slot with
different values, on copies of the 27 real brains and the 74 pristine phase-18 brains, after dedupe (the
real order). Each pair is hand-labelled by me against the corpus as `true_update` (one measurement of
one thing, newer value) or `distinct_attribute` (different things that collide on the key). The pass
then runs on the same copy and each pair's outcome is read back from fact statuses and
`fact.contradiction_flagged` events, so the reported numbers are what the code does.

    databases=101  records=15  distinct_pairs=14  (8 true_update, 6 distinct_attribute)

| # | pair (older -> newer) | label | pre-fix | fixed |
|---|---|---|---|---|
| 1 | Fitbit Charge 3 tenure 6 -> 9 months | true_update | retire | retire (numeric slot) |
| 2 | Luna tenure 6 -> 9 months | true_update | retire | flag |
| 3 | Dr Smith every two weeks -> every week (2 brains) | true_update | retire | flag |
| 4 | eggs 30 -> 20 dozen | true_update | retire | flag |
| 5 | MCU films 4 -> 5 | true_update | retire | retire (numeric slot) |
| 6 | Emma recipes 2 -> 3 | true_update | retire | flag |
| 7 | H&M tops bought 3 -> owns 5 | true_update | retire | flag |
| 8 | yoga twice -> three times a week | true_update | retire | flag |
| 9 | **Luna waking the user at 4:30 vs user swimming** | distinct_attribute | **retire** | flag |
| 10 | **user waking at 6:30 vs swimming** | distinct_attribute | **retire** | flag |
| 11 | **Adidas sneakers worn daily vs running 3x/week** | distinct_attribute | **retire** | flag |
| 12 | DaySculpting Morning Lift 15 min vs Mid-Day Reconnect 5 min | distinct_attribute | flag | flag |
| 13 | Tide coupons vs Bounty coupons | distinct_attribute | flag | flag |
| 14 | Tide/Bounty coupons, second phrasing | distinct_attribute | flag | flag |

Measured, with the same script in both modes:

    pre-fix (--mutant): retirements 12 — 9 true, 3 destructive; precision 0.727
    fixed:              retirements  2 — 2 true, 0 destructive; precision 1.000
                        every one of the 14 pairs keeps both facts live or keeps the
                        current value live; 12 pairs now flag

The two remaining retirements are made by the **numeric slot** (`_split_subject_slot`, phase 15), not by
a quantity slot: its key carries the verb and object ("user watched mcu film in month before"), so it
does prove what is being measured, and both retirements are correct. Residual risk is stated below.

Corpus split, because it matters for reading the phase-18 report: on the 74 run brains the old rule
retired 9 quantity facts, of which **1** was destructive (sneakers-vs-running, `e66b632c`); on the 27
real brains it retired 3, of which **2** were destructive (the two wake-vs-swim pairs on `f0853d11.db`).
Phase 18's report was therefore accurate about each corpus separately; the combined figure is 3
destructive out of 12.

## Brief-level check (does the fix change what a brief can answer?)

`eval/qty_brief_check.py` rebuilds arm (b)'s brief for all 74 questions from the frozen pristine brains,
once under the pre-fix rule and once under the fixed rule (deterministic, no model calls):

    questions=74  affected_by_the_fix=9
    quantity retirements under the old rule: 9
    REGRESSIONS (fact in old brief, missing from fixed brief): 0
    questions where the CURRENT-value fact is absent from the fixed brief: 1
    brief tokens: old total 77525, fixed total 77725, delta +200
    selected facts: old total 1238, fixed total 1239
    "Earlier:" notes: old 0, fixed 5

- **No regressions**: no fact that the old brief carried is missing from the fixed brief.
- The two questions phase 18 identified as the mechanism's cost (`2698e78f`, `2698e78f_abs`) now carry
  the "Earlier: … (contradicts …)" note again (notes 0 -> 1 on each): the fix restores the pointer the
  retirement used to delete. That is the exact mechanism phase 18 measured as 2 lost answers.
- **`e66b632c` (sneakers-vs-running) is the one question where the current-value fact is absent from
  the brief** — but it is absent under both rules (1387 -> 1387 tokens, no change). The destructive
  retirement there is now a flag; the newer "runs 3 times a week" fact is not selected into that brief
  either way, so the fix's benefit on that question is at the record layer only. That is a retrieval
  limitation, not a retirement defect, and it is not claimed as fixed here.
- Cost is +200 estimated tokens across 74 briefs (+2.7 mean) and one extra selected fact. Selection
  still runs inside the harness budget rule.
- Where the two facts of a flagged pair sit on different pages (H&M tops on `people/user` and
  `misc/user`), the flag is recorded but the brief renders no note — the note rule requires the same
  page. Both records are still in the brief, so no information is lost.

## Collateral probe (27 real databases, `eval/probe_phase17.py`)

    phase 17 baseline:         superseded=0  flagged=13 duplicates_linked=39
    phase 18 rev 3 (pre-fix):  superseded=4  flagged=21 duplicates_linked=39
    phase 19 (fixed):          superseded=2  flagged=23 duplicates_linked=39

The two supersessions that remain are the Fitbit tenure pair and the Dear Evan Hansen date pair — both
genuine, neither quantity-slot. The two destructive quantity retirements became flags. Dedupe is
untouched (39).

## Code change

`src/cairnstone/compile.py`: `_ADVISORY_SLOTS` now includes `qty`, so `_resolve_slot` routes a quantity
disagreement to `_write_contradiction_flag` instead of `store.supersede_fact`. The event-vs-state
exemption (N11) still applies to non-quantity slots; for quantity slots the pair is flagged. Docstrings
for `_resolve_slot`, `_quantity_slots` and the advisory set record the reasoning. `docs/compile-policies.md`
P6 gains the quantity policy; the README's history claim and its n=74 caveat are corrected.

## Tests

`tests/test_phase19.py` (7 new): the three destructive pairs stay active and are flagged; the three-way
`f0853d11` key retires nothing (2 flags); a true update keeps both facts and the brief carries the
"Earlier:" note naming the newer value; the advisory scope is quantity-only (a relationship status still
retires); and an **in-suite mutant** — `_ADVISORY_SLOTS` without `qty` — restores the destructive
retirement, proving the guard is load-bearing. `tests/test_phase18.py`'s five B3 pair tests were updated
from "superseded" to "flagged, both active" and renamed accordingly.

    $ .venv/bin/python -m pytest -q
    250 passed in 10.01s

Out-of-band mutant proof: `eval/qty_pair_audit.py --mutant` (advisory set without `qty`) reproduces the
pre-fix behaviour exactly — 12 retirements, 3 destructive — so the measured before/after table is the
same code path with only that one switch changed.

## What is still wrong, stated plainly

- **The numeric slot still retires**, and its key is heuristic (subject prefix up to the number). On the
  audited corpus both of its retirements are correct, but it has not been audited the way quantity slots
  now have. A future phase should label its pairs the same way.
- **The quantity key is still coarse.** Flags on genuinely different activities (wake-vs-swim) are noise
  in the change log and, when both facts are selected on one page, a line in the brief. Activity-qualified
  keys would cut that noise; the labelled corpus in `eval/results/qty-pairs.json` is the measurement
  basis for deciding whether they are worth the code.
- **Flags on cross-page pairs render no note** (page rule), so a flagged pair split across `people/user`
  and `misc/user` shows both records without the "Earlier:" line.
- **The phase-18 accuracy numbers describe code 63521eb, not HEAD.** They are not re-measured here; the
  fix only removes retirements, so (b) cannot get worse on the mechanism, but no new accuracy claim is
  made. A re-run of the 74-question experiment at the fixed HEAD is the outstanding measurement
  (it took ~39 h wall clock in phase 18).
- **Extraction defects are untouched** (A5): Luna is still labelled a dog in `e61a7584`; the two Alexes
  are still merged on `people/alex`.
- **The labels are mine, not human-adjudicated.** They are the review artefact: each row in
  `eval/results/qty-pairs.json` carries the pair, my label and my one-line reason.
- The 75 flags the phase-18 run produced were not individually hand-checked; only the quantity pairs in
  this audit were.

## What I did not verify

- No model calls were made in this phase. Retrieval quality, the answer prompt and the judge are
  untested against the new behaviour; the brief check is a deterministic rebuild, not an answer run.
- The brief check rebuilds from the frozen pristine brains, so it measures the pass and the brief, not
  the answerer.
- `eval/qty_pair_audit.py` and `eval/qty_brief_check.py` operate on SQLite backup copies; the real
  databases and the ku-db originals were never written.

## Artifacts

- `eval/qty_pair_audit.py`, `eval/results/qty-pairs.json` (fixed), `eval/results/qty-pairs-mutant.json`
  (pre-fix, for the before/after comparison)
- `eval/qty_brief_check.py`, `eval/results/qty-brief-check.json`
- `tests/test_phase19.py`, updated `tests/test_phase18.py`
- `src/cairnstone/compile.py`, `docs/compile-policies.md` (P6), `README.md`
