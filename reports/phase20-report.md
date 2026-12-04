# Phase 20 report — a dated occurrence is flagged, never retired

**Date:** 2026-12-04. **Implementer:** Polly (coordinator; the fix and its measurement are deterministic
and model-free — no model calls were made). **Review:** requested from Tes (child card of
`t_d5a97cd7`); the rework below answers review `t_f32ae4a4`.

**The decision this phase makes:** a disagreement about a calendar DATE on the non-advisory
numeric/date slot is no longer resolved by retiring the older fact. Two facts pinned to different
years may be two occurrences, a rescheduled plan, a different measurement window or a dataset
restatement, and the pass cannot tell which, so it **flags the pair and retires neither**. The brief
then names the newer date in an "Earlier: … (contradicts …)" note and still carries the older claim.
This is safety over resolution: the flag can cost a resolution, never a fact. `cat:qty:` (phase 19) and
the categorical advisory slots already flag and are untouched; a bare number, a duration and an
undated month carry no year anchor, stay single-valued by rule and still retire; N11's event→state
exemption is unchanged and runs first.

This phase does **not** claim an accuracy improvement. It removes a destructive-retirement path that
the phase-19 enumeration exposed but nobody had labelled: 9 retirements at `8251e5a`, of which 3 were
dated pairs and 3 of the total were quantities retired through the numeric slot.

**Status of this revision.** The compile side was accepted at review `t_f32ae4a4`: Tes ran the
guard-off mutant and the shipped `4810d61` code over all 101 databases and found fact statuses,
`superseded_by` and every `fact.*` change event identical on every one, so the guard is the only
compile behaviour change. This revision fixes the retrieval defects the reviews found (R1, and its
residual two-pair case R1b), corrects eight labels (R3) and re-measures the numbers (R2/R4). It
changes no compile behaviour.

## What changed

| file | change |
|---|---|
| `src/cairnstone/compile.py` | new `_EVENT_VS_EVENT_DATE_GUARD` branch in `_resolve_slot`: both values carry a four-digit year and both facts read as occurrences → `_write_contradiction_flag(..., reason="date_occurrence")`, retire neither. Helper `_is_date_disagreement` / `_carries_year_anchor` / `_is_event_shaped`; `_write_contradiction_flag` gained the optional `reason` field (absent on advisory/equal-instant flags, so existing payloads are unchanged). Unchanged by this revision. |
| `src/cairnstone/retrieve.py` | a flagged pair is paid for once: the older side is carried as a free companion of the newer fact, rendered inside the "Earlier: …" note (or as a normal record when no note names it), never charged against the budget or a per-page diversity slot. **Rework R1:** the free set is now computed against what the brief actually selected, not against every candidate, so an older side whose newer side misses the budget is packed as an ordinary record instead of being silently dropped. **Rework R1b:** the free set is shrunk to a fixed point (`free = _older_sides(winners)`; repack and intersect with `_older_sides(selected)` until it stops changing), so no flagged older side can be orphaned at any budget, including with several flagged pairs. Contradiction notes are grouped by entity (P6's comparison scope) rather than by page id. |
| `eval/date_pair_audit.py` | model-free audit of every non-advisory numeric/date-slot disagreement on SQLite backup copies of the 101-database corpus, with `--mutant` flipping only the new branch. All 66 candidate pairs are hand-labelled by digest; a re-run reports an unlabelled pair instead of skipping it. **Rework R3:** new label class `ambiguous_extraction_conflict` (possibly destructive, not resolvable) for one occurrence whose extracted date/value disagrees; six pairs moved into it, the Hill's Science Diet coupon pair relabelled `distinct_occurrence`, the 13/14-year-old kid pair relabelled `ambiguous_extraction_conflict`. |
| `eval/date_brief_check.py`, `eval/date_brief_arm.py`, `eval/inspect_date_brief_check.py` | brief-level check under both rules, a dump of the shipped pre-phase-20 briefs, and a one-question inspector. Unchanged behaviour; re-run for R2 and R1b. **Rework R1b:** the output path now follows the mode — rule-to-rule writes `eval/results/date-brief-check.json`, the `--baseline-json` (shipped-baseline) mode writes `eval/results/date-brief-check-head.json` directly, and `--out` overrides either — so the head dump is no longer a hand copy of the rule-to-rule file. |
| `eval/results/date-pairs.json`, `date-pairs-mutant.json`, `date-brief-check.json`, `date-brief-check-head.json`, `date-brief-arm-head.json` | measurement outputs (fixed rule, mutant, brief check under both rules, brief check against the shipped phase-19 arm, and the shipped arm itself). Re-generated for the audit and the two brief checks; the shipped arm dump was **not** re-dumped. |
| `tests/test_phase20.py` | 82 tests, including the in-suite mutant proof, the R1 regression test (a flagged older side whose newer side is excluded by the budget must stay in the brief as an ordinary record) and the R1c regression test (72 parametrised budgets × two text variants on a two-flagged-pair brain: no winner in the final pack's free set may be absent from the brief, read directly from `_pack`'s `free_ids`). |
| `docs/compile-policies.md` (P6), `README.md` | wording matches the code: the guarantee is `cat:qty:`-only, the numeric slot retires only what carries no year anchor, "single-valued by rule" not "provably". |

Commit: the commit that carries this report (the tree is otherwise clean).

## The audit — pre-fix vs fixed

`eval/date_pair_audit.py` on the 101-database corpus (27 real brains + the 74 pristine phase-18
brains), copies only, the real dedupe→consolidate order, outcomes read back from fact statuses and
`fact.contradiction_flagged` events — the rule is never re-implemented in the audit. Re-measured for
this revision with the corrected labels.

| | pre-fix (mutant) | fixed |
|---|---|---|
| databases | 101 | 101 |
| candidate pairs | 66 | 66 |
| corpus-wide retirements | 9 | 3 |
| retirements that are destructive (confirmed) | 0 | 0 |
| retirements that are possibly destructive (ambiguous) | 3 | 0 |
| precision on the nine-pair decision surface | 0.667 (n=9) | 1.000 (n=3) |
| recall on the nine-pair decision surface | 1.000 (n=6) | 0.500 (n=6) |
| precision over the full labelled corpus | 0.667 (n=9) | 1.000 (n=3) |
| recall over the full labelled corpus | 0.400 (n=15) | 0.200 (n=15) |
| unlabelled retirements | 0 | 0 |

The mutant reproduces the phase-19 enumeration exactly: the same 9 retirements, the same databases and
fact ids. The fixed rule retires 3 — Fitbit tenure, to-watch count, and the age pair resolved
newest-first — and flags the other 6. **Destructive retirements: 0.**

The corpus-wide retirement count moved 9 → 3, which is the expected direction (only dated pairs are
exempted; the three remaining retirements carry no year anchor). It is not a surprise change.

Recall fell from 0.353 (n=17) to 0.176 (n=17) in the original report; with the corrected labels it is
0.400 (n=15) mutant and 0.200 (n=15) fixed. Precision and the destructive counts are unchanged.

## The label set

Labels are keyed by `sig = sha1(slot key, older text, newer text)[:12]` so a re-run against different
data reports the pair as unlabelled. The nine pairs the pre-fix pass retired (labels unchanged by this
revision):

| sig | pair | label | reason |
|---|---|---|---|
| `818c69b873a9` | Fitbit Charge 3 tenure 6→9 months | true_update | same device, tenure grew by exactly the elapsed time (captures 2023-06-18 and 2023-09-02); the older value is stale |
| `adf19cd6fee6` | to-watch list 20→25 titles | true_update | the list grew two days later (2023-05-20 → 2023-05-22); the older count is stale |
| `c847bfce409b` | age 32→30 | dataset_self_contradiction | the user cannot lose two years in 25 days; newest-first is the only rule available, so retiring 32 is rule-correct |
| `b733f59f8331` | Dear Evan Hansen "since December 2022" → "since 2022-12-01" | restatement | one claim re-extracted in the same day's later session (both quotes say "since December") |
| `d1e14191ad33` | MCU films 4→5 in a rolling 3-month window | true_update | the current answer is 5 (dataset answer 5); the two facts are different measurement windows |
| `956e335fd014` | Walmart 2023-06-03 → 2023-07-08 | dataset_duplicate | the two captures carry identical 2,841-character bodies (only the "Session date:" header differs) — one utterance restamped, not two visits |
| `e0e5b74f6f25` | baby shower 2023-06-11 → 2023-07-02 | ambiguous_reschedule | the same "coming up next weekend" sentence recurs three weeks later; a moved shower and a repeated sentence look identical |
| `1488a7430aaa` | dress-shoe donation plan 2023-08-12 → 2023-12-02 | ambiguous_reschedule | the same "this Saturday" sentence recurs 3.5 months later; postponed plan and second donation are indistinguishable |
| `a275e662c93c` | dress-shoe donation plan 2023-05-27 → 2023-06-03 | ambiguous_reschedule | the same sentence recurs 4 days later; reschedule and repeated statement are indistinguishable |

The other 57 labelled pairs were already flagged before this phase (their captures share one
timestamp, so the equal-instant rule applied); the guard does not change their outcome. With the
corrected labels they divide as: **41 `distinct_occurrence`**, **7 `ambiguous_extraction_conflict`**,
7 `restatement`, 1 `true_update`, 1 `dataset_self_contradiction` — 9 of the 57 are resolvable
restatements/updates that the pass leaves flagged. They are labelled in full in
`eval/results/date-pairs.json` and counted in the full-corpus figures above; they are not part of the
nine-pair decision surface.

### Rework R3 — the eight corrected labels (review `t_f32ae4a4`)

The review read my reasons against the extracted dates and found eight wrong. All eight are flagged
under both arms, so precision and the destructive counts do not move; only the label class and the
resolvable denominator change. Six pairs are ONE occurrence whose extracted date disagrees with
itself — the quotes name one event ("last weekend", "next Saturday", "the same TechConnect
conference", an identical Slack quote, "just"/"recently", "that full-day workshop") while extraction
pinned two dates:

| sig | pair | was | now |
|---|---|---|---|
| `ece58a888843` | Emma Taylor book reading, 2023-11-29 / 2023-11-22 | distinct_occurrence | ambiguous_extraction_conflict |
| `2036f393d38f` | Effective Communication workshop, 05-13 / 05-14 | distinct_occurrence | ambiguous_extraction_conflict |
| `307d9370e391` | project-management workshop, 05-16 / 05-10 | distinct_occurrence | ambiguous_extraction_conflict |
| `df9991e95852` | family dinner, 06-10 / 06-03 | distinct_occurrence | ambiguous_extraction_conflict |
| `8e0a7ff3a36f` | "the same TechConnect conference", 05-16 / 02-10-11 | distinct_occurrence | ambiguous_extraction_conflict |
| `813d94aa6281` | freelancers Slack, identical quote, 08-03 / 08-05 | distinct_occurrence | ambiguous_extraction_conflict |
| `7a2258fc82bd` | Hill's Science Diet coupon "$1 off … in addition to the $5 off coupon" | true_update | distinct_occurrence |
| `ee1b244264cd` | kid 13 / 14 at one capture time | true_update | ambiguous_extraction_conflict |

`ambiguous_extraction_conflict` counts as **possibly destructive** and is not resolvable: the flag is
the right outcome, but the pair is not evidence of two distinct events. The coupon pair is two coupons
held together, so retiring one would delete a true fact.

Resulting counts: resolvable n = 15; recall fixed 3/15 = **0.200**, mutant 6/15 = **0.400**;
`distinct_occurrence` **41**. The review card said 40 distinct occurrences: that figure counts the 40
pairs that hold after moving the six out, but the coupon pair is a seventh addition to
`distinct_occurrence`, so the measured label count is 41. Flagged for the reviewer to check.

### Labels the reviewer conceded

- **`07741c45`** (dress-shoe donation 2023-05-27 → 2023-06-03): `ambiguous_reschedule` stands — two
  captures four days apart repeat the same "this Saturday" sentence. Phase-surface recall 0.500 (n=6)
  stands.
- **`gpt4_76048e76`** (Dear Evan Hansen): `restatement` stands — both quotes say "since December".
- **`c7dc5443`** (Walmart): `dataset_duplicate` stands — the two capture bodies are byte-identical
  apart from the session-date header.
- Minor note accepted: in `aca2ec8dd5cc` the 05-28 "birthday" is inferred from the assistant's "Happy
  belated birthday", which is an extraction artefact rather than a user self-contradiction. Outcome
  unchanged; label stays `dataset_self_contradiction` (newest-first is still the only available rule).

## Brief-level delta

`eval/date_brief_check.py`, arm (b)'s 74 knowledge-update briefs rebuilt under both rules with the
same retrieval code (re-run for R2; nothing else was re-dumped):

| | pre-fix rule | fixed rule |
|---|---|---|
| questions | 74 | 74 |
| brief tokens | 77,755 | 77,932 (+177) |
| selected facts | 1,251 | 1,255 (+4) |
| "Earlier:" notes | 6 | 9 (+3) |
| regressions (old-brief fact text missing from the fixed brief) | — | **0** |

No fact the pre-fix-rule brief carried is missing from the fixed brief. The +3 notes are the flagged
date pairs reaching the brief (MCU window, donation plan, and one other), and the +4 facts are the
older occurrences that are now carried as companions.

The shipped-baseline arm was re-run as well (`--baseline-json eval/results/date-brief-arm-head.json`)
and rebuilds `eval/results/date-brief-check-head.json` **byte-identical**: 4 regressions, 77,725 →
77,932 (+207), 1,239 → 1,255 (+16) selected facts, 5 → 9 notes (+4). Both JSONs are produced by the
same script in its two modes and neither changed under the R1b fix. **Output-path note (review
`t_0fd4bcb3`):** `eval/date_brief_check.py` used to write `date-brief-check.json` in BOTH modes, so the
`-head.json` file was a hand copy. It now writes the shipped-baseline mode's result straight to
`date-brief-check-head.json` (`--out` overrides either), and the two re-runs above produced the
committed files directly, byte-for-byte.

**Rework R1 — the retrieval defect.** At `869a310`, `select_facts` computed the free set
(`_older_sides`) over all CANDIDATES and skipped those facts while packing; they were re-attached only
when their NEWER side landed in `selected`. When the newer side did not fit the budget or a per-page
slot the older fact was in neither place, so it silently left the brief — a drop, not a packing-order
effect. Fixed by recomputing the free set from what the brief actually selected (a one-pass variant
that frees only an already-selected newer side was rejected: it caused one rule-to-rule regression on
`07741c45`'s closet fact).

Measured over the 74 briefs. The harmful-orphan definition is the one the review supplied and I now
adopt: **an older side that is free in the FINAL pack and absent from the final brief** — it was
skipped as a record and never re-attached as a companion. At `869a310` there were 51 first-pass free
ids whose newer side was missing from the pass-1 selection; **25 of those are not candidates in that
brief at all**, so they could never have appeared and are not harmful. The 26 that are candidates are
the harmful orphans.

| | 869a310 (one pass) | 8f46172 (two pass) | this revision (fixed point) |
|---|---|---|---|
| harmful orphans (free in the final pack, absent from the final brief) | **26** (51 first-pass free ids, 25 not candidates in that brief) | **0** | **0** |
| facts that return to the briefs | — | **2** | **2** |
| shipped-baseline brief losses | 6 | **4** | **4** |
| rule-to-rule regressions | 0 | **0** | **0** |
| rule-to-rule totals | +177 / +4 / +3 | +177 / +4 / +3 | +177 / +4 / +3 |

The two recovered facts are `7e974930` "The user lives in a suburb of a major city, about 20 miles
outside of downtown" and `830ce83f` "The user lives in Springfield, Illinois." — two of the six
shipped-baseline losses the review named. Two facts that existed only in the `869a310` briefs leave in
their place (`7e974930` cashback apps, `830ce83f` Fort Myers Beach), so nothing the shipped phase-19
brief carried is lost.

### Rework R1b — the two-pair residual orphan, fixed to a fixed point

Review `t_0fd4bcb3` found the R1 defect one level down: two packs are not enough when TWO pairs are
flagged. Pass 1 selects newer A; pass 2 charges older B (whose newer B missed the budget), which can
displace newer A; older A is still free in pass 2, but newer A is gone, so older A is neither a record
nor a companion and leaves the brief. `8f46172` still had this.

Reproduction (synthetic, model-free, no model calls): user Springfield→Austin and Rachel
Chicago→Boston (long newer B), both flagged. `8f46172` drops "Rachel lives in Chicago." at budgets
8–76.

**Fix.** The free set is now iterated to a fixed point instead of packed twice:

```python
free = _older_sides(conn, [f for _s, f in winners])
while True:
    selected = _pack(free)
    nxt = free & _older_sides(conn, selected)
    if nxt == free:
        break
    free = nxt
```

The free set only shrinks, so this terminates in at most |free|+1 packs, and at the fixed point every
free id's newer side is in the final pack, so it is always re-attached: no orphan is possible by
construction. There is no global instrumentation — the final free set is a local.

#### Rework R1c (review `t_9333bc17`) — the test and the grid read the free set directly

Review `t_9333bc17` accepted the fixed point and requested three changes, all in the evidence and the
wording; `retrieve.py` is unchanged by this rework. The regression test's counterfactual predicate was
an unsound proxy for the property, and the HEAD grid figure was read through `_older_sides`, so it was
0 by construction. Both now read the free set the final pack actually used.

Measured on the adversarial grid (2×2×2×2 text variants × 3 page layouts × 5 questions × budgets
8–159 = 36,480 points, two flagged pairs in one brain). The orphan figure is a **direct free-set
read**: `grid_orphan_direct.py` (card workspace, attached) reads the `free_ids` argument of every
`_pack` call through `sys.setprofile`, so the last captured set is the free set the final pack
actually used, and the script runs unchanged on both trees. This replaces R1b's `grid_orphan.py`,
which read `calls[-2]` of `_older_sides`: at HEAD that call is `_older_sides(final selection)`, not
the free set, and the attach loop adds every winner in it, so it read 0 whatever the loop did
(review `t_9333bc17` C2). The 0 is true; the read is now direct.

| | 8f46172 | this revision |
|---|---|---|
| grid points with a harmful orphan (direct free-set read) | **1,214** (budgets 8–76) | **0** |
| grid points where the free set contains a winner (the read is not vacuous) | 26,831 | 25,617 |
| packs per brief on the grid | 2 on all 36,480 points | 1 on 24,549, 2 on 10,027, **3 on 1,904** |
| regression test, budgets 8–79 (72 budgets × 2 text variants × 2 questions) | 65 of 72 budget cases fail | **72 pass** |

The grid reaches the |free|+1 = 3 bound on 1,904 points, so the bound is exercised, not only argued.
"Max 2" is a corpus-only figure (the cost paragraph below); the grid does not hold to it.

Corpus impact of the fixed point: **0**. Both brief-check JSONs rebuild byte-identical to the committed
ones (see below), so no brief changed at the 74-question budget or at the shipped-baseline arm — the
defect is latent on this corpus, not measured harm. Cost on the corpus is also unchanged: the loop
converges after 1 packing iteration on 44 of the 74 briefs and 2 on the other 30 (max 2, i.e. no more
packs than the rejected two-pass shape); the |free|+1 bound is a worst case that this corpus does not
approach.

The regression test (`tests/test_phase20.py::test_no_free_winner_is_orphaned_with_two_flagged_pairs`,
parametrised over budgets 8–79) asserts the property directly: **no winner in the free set of the final
pack may be absent from the brief.** It reads `_pack`'s `free_ids` argument through `sys.setprofile`
(the same read as the grid script) and asserts `free ∩ winners ⊆ brief ids` over four (text, layout,
question) variants taken from the grid. The assertion is not vacuous: at HEAD the final free set
contains a winner on 7, 41, 42 and 42 of the 72 budgets respectively, and a read that captured no pack
fails the test explicitly. It fails at `8f46172` (65 of 72 budget cases; the orphaned id is "Rachel
lives in Chicago.") and passes here.

Rework R1b's counterfactual check — stub `_older_sides` to empty and see whether the absent older side
reappears — was dropped. Greedy packing is not monotone in what gets charged, so an older side that
was legitimately charged as a record and lost the budget to an unrelated fact reappears as well, and
the predicate fires on points with no orphan: over the same grid it missed 791 of the 1,214 true
orphans at `8f46172` and fired on 362 HEAD points that had none (review `t_9333bc17` C1).

### Rework R2 — the four remaining shipped-baseline losses, attributed

Against the brief the *shipped* phase-19 code actually produced (`eval/results/date-brief-arm-head.json`,
dumped by `eval/date_brief_arm.py` in a pre-phase-20 checkout at `4810d61`, not re-dumped), the fixed
code now loses **4** record texts across the 74 briefs:

| question | lost fact | freed older side that changed the packing | facts that entered instead |
|---|---|---|---|
| `2698e78f_abs` | "The user is planning a 4-day trip to San Diego or Austin" | "User has a therapy session with Dr. Smith every two weeks" (older side of the every-two-weeks / every-week quantity flag) | "The user plans to try Sempio gochujang sauce", "The user is considering sharing their performance recordings…" |
| `4b24c848` | "User is planning a trip to Paris" | "The user bought three tops from H&M" (older side of the H&M tops flag) | "User is considering trying out Ilford HP5 Plus 400 film as a starting point" |
| `830ce83f` | "The user wants dropdown content to disappear after clicking a dropdown menu item" | "Rachel recently moved to a new apartment in Chicago" (older side of a `cat:location:rachel` flag) | "User asked for a 300-word market trends section for the e-book…" |
| `e61a7584` | "The user cleaned their grill on 2023-11-11" | "Luna has been with her owner for about 6 months as of 2023-08-11" (older side of a `cat:qty:luna` flag) | "Lebron James reviewed the Big Boys Long Sleeve Full Zip Hoodie…", "Rachel is the user's sister" |

None of the four questions has a date retirement (`old_date_retired = 0`), so the compile guard cannot
be the cause. The cause is measured, not inferred: disabling the free-id mechanism (making every older
side a budgeted record again, as at `4810d61`) reproduces the shipped brief **exactly** on all four
questions — same token total (1,367 / 621 / 1,355 / 1,349) and all 18 / 18 / 19 / 22 record texts
present. So each loss is a consequence of freeing a flagged older side from the record budget: the
greedy pack skips a fact when the running total would exceed the budget and never revisits it, so
freeing one record changes which later facts fit, and the lost fact — unrelated to the flag — falls out.
It is collateral packing loss, not a drop of a flagged fact and not a packing-order artefact in the
sense the original report claimed. This is disclosed rather than hidden; the "0 regressions" figure
above is the rule-to-rule comparison the card asked for. If the shipped-baseline comparison is judged
binding, these four are the follow-up work.

## Tests

`tests/test_phase20.py`: 82 tests, all passing — occurrence pair flagged and neither retired, brief
names the newer date and carries the older, no fact lost when the pair is flagged, **a flagged older
side whose newer side is excluded by the budget stays in the brief as an ordinary record (R1)**, **no
winner in the final pack's free set is absent from a two-flagged-pair brief, over 72 parametrised
budgets and two text variants, with the free set read directly (R1c)**, cross-page pair flagged,
duration and bare number still retire, undated month still retires, N11 untouched, advisory quantity
slot still flags without a `reason` field, and the in-suite mutant proof (`guard = False` retires the
older occurrence again, so the guard is load-bearing).

Both retrieval tests are load-bearing: the R1 test fails against the `869a310` retrieval code (the
older fact is absent from the brief entirely), and the R1c test fails at `8f46172` on 65 of its 72
budget cases with the orphaned id read directly (3, "Rachel lives in Chicago."); both pass here.

Full suite: **332 passed**, 0 failed (259 before the reworks, +1 for R1, +72 for R1c, plus the rest of
the repository's tests; the local `test_quote_integrity` rules file is present in this checkout, so
nothing was skipped).

## CI

Pushed through the publish guard. Original phase-20 CI: run `47309517702` on `869a310` green (pytest
3.10, pytest 3.12, MCP import check). Rework revision: commit `041885e`, CI run `47315402406` green on
the same three jobs; report commit `8f46172`, run `47315717838` green. Rework R1b: commit `6ffda25`, CI
run `47320098775` green on the same three jobs (mcp import check, pytest 3.10, pytest 3.12); report
commit `c7acdd4`, run `47320306710` green. Rework R1c (this revision): commit `54a1ebe`, CI run
`47324704309` green on the same three jobs. The CI run on the commit that carries this report is
recorded on the review card (`t_34d68634` → Tes re-review), so this report names the code commit it
describes.

## What is still wrong

- **The numeric slot still retires quantities** (Fitbit tenure, to-watch count). The guarantee is
  `cat:qty:`-only; those keys are single-valued by rule, not provably.
- **Recall cost.** The guard leaves 3 resolvable pairs unresolved on the nine-pair surface (MCU
  window, one donation date, and the pair Tes would call a true update), and 12 resolvable pairs
  flagged over the whole corpus. Flagging costs resolution, never a fact; the fix is deliberately
  biased that way.
- **False-positive flag class.** A quantity restated alongside a year ("2,000 followers in 2023" /
  "2,500 … in 2023") is flagged rather than retired. Accepted and disclosed.
- **Upstream extraction defect (new, not this phase's).** Relative dates ("last weekend", "next
  Saturday", "the other day", "just", "recently") are resolved inconsistently for ONE event at ONE
  capture time: the same utterance yields two different extracted dates. That is what put six pairs
  into `ambiguous_extraction_conflict`. It is extraction-side, it is why those pairs are flagged at
  all, and it is a candidate for a later phase — not fixed here.
- **The 4 shipped-baseline brief losses** attributed above, caused by the retrieval changes rather than
  the guard.
- **No orphan is possible by construction, but only for pairs the pass flagged.** A contradiction that
  the pass never flags has no free set entry at all; that is the compile side's business, not this
  loop's.
- **The 57 pre-existing flags** (historical multi-occurrence facts) remain flagged; they are not
  resolved by this phase and were not caused by it.

## What was not verified

- **No accuracy measurement.** No model calls were made. The brief delta is structural (tokens,
  facts, notes, regressions), not an accuracy claim; the phase-18 verdict (consolidation does not
  measurably improve answers, n=74, p=1.0) is unchanged.
- **The R1b fix is proved on a synthetic grid, not on a corpus that exercises it.** The 74 briefs do
  not contain the two-pair case (0 orphans before and after), so the corpus figures cannot confirm the
  fix — the 36,480-point adversarial grid and the 72-budget regression test are the evidence, and both
  now read the free set the final pack used directly. Other corpora with several flagged pairs at tight
  budgets are covered by the invariant, not measured.
- **Labels are single-annotator** (mine, against capture bodies, session dates and quotes). The
  corrected labels above are my reading of the review; Tes should check the new class boundaries —
  in particular the coupon pair and the 13/14-year-old kid pair.
- **Corpus scope.** The 27 real brains plus the 74 phase-18 brains; LoCoMo/LongMemEval end-to-end
  accuracy was not re-run.
- **`--mutant` reproduces the pre-fix rule, not the pre-fix binary, on the retrieval side.** It flips
  only the new branch, so this phase's retrieval changes remain in both arms of the rule-to-rule brief
  check; the shipped-baseline dump is the separate check against the actual phase-19 code. At COMPILE
  level the mutant was measured (review `t_f32ae4a4`) to reproduce the shipped `4810d61` pass exactly
  — identical fact statuses, `superseded_by` and `fact.*` events on all 101 databases — so the guard
  is the only compile behaviour change.
