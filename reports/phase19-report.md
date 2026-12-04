# Phase 19 report — quantity slots become advisory: a `cat:qty:` disagreement flags, never retires

**Date:** 2026-12-04. **Implementer:** Polly (coordinator; the fix and its measurement are deterministic
and model-free). **Review:** requested from Tes.

**Decision taken in this phase (the product question, item (b) on the card):** the consolidation pass
stays, as hygiene. Retirement is limited to keys that are single-valued by rule — the phase-15
numeric/date key, which carries the verb and object, and relationship status; those keys are heuristics,
not proofs. A disagreement on a `cat:qty:` slot — a count, a duration, a frequency — is **flagged, never
retired**. The nightly pass still resolves contradictions whose key can separate them and now flags the
quantity ones instead of guessing; nothing is deleted on a quantity slot. This is not an accuracy claim
and does not change the phase-18 verdict that consolidation does not measurably improve answers.

**The guarantee is `cat:qty:`-only, and that is worth stating plainly.** The phase-15 numeric slot
still retires a measurement when its verb-object key matches. On the same 101 databases the fixed code
still makes 9 retirements in total, and 3 of them are quantities (Fitbit tenure 6->9 months, MCU films
4->5, to-watch list 20->25) — all true updates, none destructive. "Quantities are never retired" would be
an overclaim; "a `cat:qty:` disagreement is never retired" is what the code does.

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
| 7 | H&M tops bought 3 -> owns 5 | true_update (arguably compatible, see caveats) | retire | flag |
| 8 | yoga twice -> three times a week | true_update | retire | flag |
| 9 | **Luna waking the user at 4:30 vs user swimming** | distinct_attribute | **retire** | flag |
| 10 | **user waking at 6:30 vs swimming** | distinct_attribute | **retire** | flag |
| 11 | **Adidas sneakers worn daily vs running 3x/week** | distinct_attribute | **retire** | flag |
| 12 | DaySculpting Morning Lift 15 min vs Mid-Day Reconnect 5 min | distinct_attribute | flag | flag |
| 13 | Tide coupons vs Bounty coupons | distinct_attribute | flag | flag |
| 14 | Tide/Bounty coupons, second phrasing | distinct_attribute | flag | flag |

Measured, with the same script in both modes:

    pre-fix (--mutant): retirements 12 — 9 true, 3 destructive (4 if the H&M pair is read
                        as compatible); precision 0.727 (0.667 on that reading)
    fixed:              retirements  2 — 2 true, 0 destructive; precision 1.000
                        (n=2 retirements, so one label error would move it by 0.5)
                        12 pairs now flag; every pair keeps the current value live and
                        6 of the 8 true updates keep both facts live

**Label caveats (two, both disclosed because they weaken the figures above):**

- **H&M "bought three tops" -> "owns five tops" is an event/state pair.** Buying three tops and owning
  five tops can both be true at once, so this is arguably a *compatible* pair rather than one
  measurement with a newer value. It does not change the fixed result — the pair is flagged either way —
  but on the compatible reading the pre-fix figures become **4 destructive and precision 0.667**. The
  pre-fix destructive count is therefore quoted as "3 (4 if H&M bought/owns is read as compatible)".
- **Precision 1.000 rests on n=2 retirements.** One mislabelled pair moves it by 0.5. It is a statement
  about two pairs, not a robust estimate.

Tes reviewed all 14 labels and agreed with 13; the H&M row is the disagreement, recorded here rather
than silently relabelled.

The two retirements the fixed code still makes inside the audited pairs are made by the **numeric slot**
(`_split_subject_slot`, phase 15), not by a quantity slot: its key carries the verb and object ("user
watched mcu film in month before"), so it does separate what is being measured, and both retirements
are correct. That slot is heuristic, not a proof, and it is not audited pair-by-pair — see "What is
still wrong".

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

- **The numeric/date slot still retires, and nobody has labelled its pairs.** At `8251e5a` the fixed
  code makes **9 retirements** on the 101 databases (re-ran the enumeration myself; same 9 Tes listed).
  **0 are confirmed destructive.** 5 look like true updates (the 3 quantities above, the Dear Evan
  Hansen date pair on `gpt4_76048e76`, and the `07741c45` donation date); 1 is a dataset
  self-contradiction resolved newest-first (age 32 -> 30, `a1eacc2a`); and **3 are ambiguous**:
  - `c7dc5443` Walmart: the two captures carry identical bodies — 2,804 characters, only the session-date
    header differs (2023/06/10 vs 2023/07/10) — so this is one utterance duplicated by the dataset and
    resolved against two session dates. A dataset duplicate, not two confirmed visits. Verified
    byte-for-byte.
  - `e66b632c` baby shower 06-11 -> 07-02: rescheduled, or a second shower?
  - `07741c44` dress-shoe donation plan 08-12 -> 12-02: a rescheduled plan.

  The structural risk is real even with no destructive case confirmed: **N11 exempts only
  event -> state**, so two dated events on one key still retire, and a date slot is a heuristic key, not
  a proof. Extending the exemption to event-vs-event date pairs is the obvious candidate fix, measured
  with a mutant as in this phase. It is carded as **phase 20** (`t_d5a97cd7`), with all 9 retirements to
  be labelled pair-by-pair first; it is not done here.
- **The quantity key is still coarse.** Flags on genuinely different activities (wake-vs-swim) are noise
  in the change log and, when both facts are selected on one page, a line in the brief. Activity-qualified
  keys would cut that noise; the labelled corpus in `eval/results/qty-pairs.json` is the measurement
  basis for deciding whether they are worth the code.
- **Flags on cross-page pairs render no note** (page rule), so a flagged pair split across `people/user`
  and `misc/user` shows both records without the "Earlier:" line.
- **The phase-18 accuracy numbers describe code 63521eb, not HEAD.** They are not re-measured here. The
  fix removes retirements, but it also adds 5 "Earlier:" notes, 1 selected fact and +200 tokens to the
  74 briefs, and those changes could move answers either way. So the effect on arm (b) is **not
  re-measured**, and no new accuracy claim is made. A re-run of the 74-question experiment at the fixed
  HEAD is the outstanding measurement (it took ~39 h wall clock in phase 18).
- **Extraction defects are untouched** (A5): Luna is still labelled a dog in `e61a7584`; the two Alexes
  are still merged on `people/alex`.
- **The labels are mine, not human-adjudicated.** They are the review artefact: each row in
  `eval/results/qty-pairs.json` carries the pair, my label and my one-line reason. Tes reviewed all 14
  and agreed with 13; the H&M row is disclosed above.
- The 75 flags the phase-18 run produced were not individually hand-checked; only the quantity pairs in
  this audit were.

## What I did not verify

- No model calls were made in this phase. Retrieval quality, the answer prompt and the judge are
  untested against the new behaviour; the brief check is a deterministic rebuild, not an answer run.
- The brief check rebuilds from the frozen pristine brains, so it measures the pass and the brief, not
  the answerer.
- `eval/qty_pair_audit.py` and `eval/qty_brief_check.py` operate on SQLite backup copies; the real
  databases and the ku-db originals were never written.
- The corpus-wide 9-retirement figure comes from an enumeration script (`p19_allsup.py`, kept with the
  review evidence) that I re-ran at `8251e5a`; the labels for those 9 are mine and Tes's, not
  human-adjudicated, and only the Walmart duplication was checked byte-for-byte.

## Phase 19 review corrections applied (t_a2737e8d)

Tes's review (`t_420cd3bd`) accepted the code change and the measurement. Four wording overclaims were
corrected in this commit, with no code change:

- **R1** — "quantities are flagged, never retired" was too broad: the phase-15 numeric slot still retires
  a measurement whose verb-object key matches (3 of the 9 corpus retirements). README, P6, the phase-18
  addendum and the Decision paragraph above now scope the guarantee to `cat:qty:` and state the numeric
  slot's residue; "provably single-valued" is replaced by "single-valued by rule", because the numeric
  and date keys are heuristics. P6's closing sentence also wrongly listed location and occupation as
  still-retiring attributes — both are advisory and flag; that is corrected too.
- **R2** — P6's "every true update keeps both facts live" was false (Fitbit and MCU are retired by the
  numeric slot); now 6 of 8 keep both facts live and 2 are retired.
- **R3** — "(b) cannot get worse on the mechanism" was unmeasured; the brief-level changes (+5 notes,
  +1 selected fact, +200 tokens) could move answers either way, so it now says "not re-measured".
- **R4** — the H&M label is disclosed as arguably compatible (pre-fix destructive quoted as "3 (4 if H&M
  is read as compatible)", precision 0.667 on that reading) and precision 1.000 is stated as resting on
  n=2.

**Item 5 (residual risk): phase 20 is carded as `t_d5a97cd7`.** Yes, it deserves its own phase: the
numeric/date slot retires pair-by-pair unaudited, N11 has no event-vs-event exemption, and 3 of the 9
remaining retirements are ambiguous. Tes retracted the Walmart "destructive" call after finding the two
captures are one duplicated utterance; I verified that byte-for-byte, so the corpus has **0 confirmed
destructive** retirements at HEAD.

## Artifacts

- `eval/qty_pair_audit.py`, `eval/results/qty-pairs.json` (fixed), `eval/results/qty-pairs-mutant.json`
  (pre-fix, for the before/after comparison)
- `eval/qty_brief_check.py`, `eval/results/qty-brief-check.json`
- `tests/test_phase19.py`, updated `tests/test_phase18.py`
- `src/cairnstone/compile.py`, `docs/compile-policies.md` (P6), `README.md`
- Review evidence (outside the repo): `p19_allsup.py` and `phase19-all-retirements-101dbs.txt`, kept with
  the phase-19 review evidence on the Cairnstone Kanban board (task `t_420cd3bd`).
