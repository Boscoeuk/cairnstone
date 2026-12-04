# Phase 20 report — a dated occurrence is flagged, never retired

**Date:** 2026-12-04. **Implementer:** Polly (coordinator; the fix and its measurement are deterministic
and model-free — no model calls were made). **Review:** requested from Tes (child card of
`t_d5a97cd7`).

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

## What changed

| file | change |
|---|---|
| `src/cairnstone/compile.py` | new `_EVENT_VS_EVENT_DATE_GUARD` branch in `_resolve_slot`: both values carry a four-digit year and both facts read as occurrences → `_write_contradiction_flag(..., reason="date_occurrence")`, retire neither. Helper `_is_date_disagreement` / `_carries_year_anchor` / `_is_event_shaped`; `_write_contradiction_flag` gained the optional `reason` field (absent on advisory/equal-instant flags, so existing payloads are unchanged). |
| `src/cairnstone/retrieve.py` | a flagged pair is paid for once: the older side is carried as a free companion of the newer fact, rendered inside the "Earlier: …" note (or as a normal record when no note names it), never charged against the budget or a per-page diversity slot — otherwise keeping both facts live displaced unrelated facts from full briefs (measured: 1 record lost on `07741c45` before the change, 0 after). Contradiction notes are grouped by entity (P6's comparison scope) rather than by page id, so a contradiction split across `misc/user` and `people/user` is still one note. |
| `eval/date_pair_audit.py` | model-free audit of every non-advisory numeric/date-slot disagreement on SQLite backup copies of the 101-database corpus, with `--mutant` flipping only the new branch. All 66 candidate pairs are hand-labelled by digest; a re-run reports an unlabelled pair instead of skipping it. |
| `eval/date_brief_check.py`, `eval/date_brief_arm.py`, `eval/inspect_date_brief_check.py` | brief-level check under both rules, a dump of the shipped pre-phase-20 briefs, and a one-question inspector. |
| `eval/results/date-pairs.json`, `date-pairs-mutant.json`, `date-brief-check.json`, `date-brief-check-head.json`, `date-brief-arm-head.json` | measurement outputs (fixed rule, mutant, brief check under both rules, brief check against the shipped phase-19 arm, and the shipped arm itself). |
| `tests/test_phase20.py` | 9 tests, including the in-suite mutant proof. |
| `docs/compile-policies.md` (P6), `README.md` | wording now matches the code: the guarantee is `cat:qty:`-only, the numeric slot retires only what carries no year anchor, "single-valued by rule" not "provably". |

Commit: the commit that carries this report (the tree is otherwise clean).

## The audit — pre-fix vs fixed

`eval/date_pair_audit.py` on the 101-database corpus (27 real brains + the 74 pristine phase-18
brains), copies only, the real dedupe→consolidate order, outcomes read back from fact statuses and
`fact.contradiction_flagged` events — the rule is never re-implemented in the audit.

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
| recall over the full labelled corpus | 0.353 (n=17) | 0.176 (n=17) |
| unlabelled retirements | 0 | 0 |

The mutant reproduces the phase-19 enumeration exactly: the same 9 retirements, the same databases and
fact ids. The fixed rule retires 3 — Fitbit tenure, to-watch count, and the age pair resolved
newest-first — and flags the other 6. **Destructive retirements: 0.**

The corpus-wide retirement count moved 9 → 3, which is the expected direction (only dated pairs are
exempted; the three remaining retirements carry no year anchor). It is not a surprise change.

## The label set

Labels are keyed by `sig = sha1(slot key, older text, newer text)[:12]` so a re-run against different
data reports the pair as unlabelled. The nine pairs the pre-fix pass retired:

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
timestamp, so the equal-instant rule applied); the guard does not change their outcome. 46 are
`distinct_occurrence` (the Arnold Palmer / Jack Nicklaus major wins, Mammoliti's two motions, two
workshops, two costume fittings, the PulseChain forecasts for different target dates, and so on), 10
are resolvable restatements or true updates, and 1 is a dataset self-contradiction (`turned 32` on two
different dates). They are labelled in full in `eval/results/date-pairs.json` and counted in the
full-corpus figures above; they are not part of the nine-pair decision surface.

### Disagreement with Tes's provisional labels — disclosed, not silently relabelled

- **`07741c45` (dress-shoe donation date 2023-05-27 → 2023-06-03):** Tes labelled it `true_update`; I
  label it `ambiguous_reschedule`. The two captures are four days apart and repeat the same "this
  Saturday" sentence, so a reschedule and a repeated statement are indistinguishable from the corpus.
  Outcome is identical under the fix (flagged, neither retired). If Tes's reading is preferred, the
  nine-pair resolvable count is 7 rather than 6 and recall becomes 3/7 = 0.429 rather than 0.500.
- **`gpt4_76048e76` (Dear Evan Hansen):** Tes labelled it `true_update`; I label it `restatement` —
  both quotes say "since December", and the second extraction simply attaches a date. Both labels are
  resolvable, so the numbers do not move; only the description differs.
- **`c7dc5443` (Walmart):** Tes called it ambiguous; I label it `dataset_duplicate`, because the two
  capture bodies are byte-identical apart from the session-date header (verified in phase 19 and
  re-checked here). Again resolvable either way.
- The other six labels agree with Tes.

## Brief-level delta

`eval/date_brief_check.py`, arm (b)'s 74 knowledge-update briefs rebuilt under both rules with the
same retrieval code:

| | pre-fix rule | fixed rule |
|---|---|---|
| questions | 74 | 74 |
| brief tokens | 77,793 | 77,970 (+177) |
| selected facts | 1,251 | 1,255 (+4) |
| "Earlier:" notes | 6 | 9 (+3) |
| regressions (old-brief fact text missing from the fixed brief) | — | **0** |

No fact the pre-fix-rule brief carried is missing from the fixed brief. The +3 notes are the flagged
date pairs reaching the brief (MCU window, donation plan, and one other), and the +4 facts are the
older occurrences that are now carried as companions.

**Disclosed secondary check.** Against the brief the *shipped* phase-19 code actually produced
(`eval/results/date-brief-arm-head.json`, dumped by `eval/date_brief_arm.py` in a pre-phase-20
checkout at `4810d61`), the fixed code loses 6 record texts across the 74 briefs:

- `2698e78f_abs` — "The user is planning a 4-day trip to San Diego or Austin"
- `4b24c848` — "User is planning a trip to Paris"
- `7e974930` — "The user lives in a suburb of a major city, about 20 miles outside of downtown"
- `830ce83f` — "The user lives in Springfield, Illinois." and "The user wants dropdown content to disappear after clicking a dropdown menu item"
- `e61a7584` — "The user cleaned their grill on 2023-11-11"

None of these five questions has a date retirement, so the loss is not caused by the guard: it comes
from the retrieval-side changes this phase made (entity-scoped notes and charging a flagged pair
once), which change the packing order in full briefs. This is disclosed rather than hidden; the
"0 regressions" figure above is the rule-to-rule comparison the card asked for. If Tes judges the
shipped-baseline comparison to be the binding one, the remaining 6 losses are the follow-up work.

## Tests

`tests/test_phase20.py`: 9 tests, all passing — occurrence pair flagged and neither retired, brief
names the newer date and carries the older, no fact lost when the pair is flagged, cross-page pair
flagged, duration and bare number still retire, undated month still retires, N11 untouched, advisory
quantity slot still flags without a `reason` field, and the in-suite mutant proof (`guard = False`
retires the older occurrence again, so the guard is load-bearing).

Full suite: **259 passed** (250 before this phase + 9 new).

## CI

Pushed through the publish guard. CI run `47309399930` on `59a5a0e` is green (pytest 3.10, pytest
3.12, MCP import check). The first push (`f08121c`) failed both pytest jobs on a budget-sensitive
assertion in `test_brief_loses_no_fact_when_the_pair_is_flagged`: at a 60-token budget the 3.10/3.12
jobs admitted the cello and herb-garden facts but not the Walmart pair, so the older occurrence had no
selected winner to attach to. The test now uses a generous budget and asserts the no-fact-lost rule;
the tight-budget displacement is measured over the 74 real briefs instead. Full suite after the fix:
259 passed.

## What is still wrong

- **The numeric slot still retires quantities** (Fitbit tenure, to-watch count). The guarantee is
  `cat:qty:`-only; those keys are single-valued by rule, not provably.
- **Recall cost.** The guard leaves 3 resolvable pairs unresolved on the nine-pair surface (MCU
  window, one donation date, and the pair Tes would call a true update), and 11 resolvable pairs
  flagged over the whole corpus. Flagging costs resolution, never a fact; the fix is deliberately
  biased that way.
- **False-positive flag class.** A quantity restated alongside a year ("2,000 followers in 2023" /
  "2,500 … in 2023") is flagged rather than retired. Accepted and disclosed.
- **The 57 pre-existing flags** (historical multi-occurrence facts) remain flagged; they are not
  resolved by this phase and were not caused by it.
- **The 6 shipped-baseline brief losses** listed above, caused by the retrieval changes rather than
  the guard.

## What was not verified

- **No accuracy measurement.** No model calls were made. The brief delta is structural (tokens,
  facts, notes, regressions), not an accuracy claim; the phase-18 verdict (consolidation does not
  measurably improve answers, n=74, p=1.0) is unchanged.
- **Labels are single-annotator** (mine, against capture bodies, session dates and quotes). Tes
  should challenge them; the three disagreements above are the ones I know of.
- **Corpus scope.** The 27 real brains plus the 74 phase-18 brains; LoCoMo/LongMemEval end-to-end
  accuracy was not re-run.
- **`--mutant` reproduces the pre-fix rule, not the pre-fix binary.** It flips only the new branch,
  so the retrieval changes of this phase remain in both arms of the rule-to-rule brief check; the
  shipped-baseline dump is the separate check against the actual phase-19 code.
