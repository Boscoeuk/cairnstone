# Phase 18 report — detector fixes (Part A) and B3 regression tests

**Date:** 2026-11-15. **Implementer:** local OMP worker. **Scope:** Part A (A1–A5) of
`docs/phase18-brief.md` rev 2 plus the B3 regression table. Part B (the experiment redesign,
B1/B2) is NOT touched: `eval/longmemeval/ku_paired.py`, `lme_eval.py` and the eval harness are
unchanged, per instruction.

## What was implemented

- **A1 — quantity slots** (`src/cairnstone/compile.py`, `_quantity_slots`): counts, durations and
  frequencies become slots with key shape `cat:qty:<subject>:<attribute>:<unit>`. Durations
  normalise to days (month = 30, year = 365); frequencies normalise to a per-week rate
  ("twice a week" = 2, "every two weeks" = 0.5). The attribute is the first content noun after the
  quantity — the object noun for a count, the unit word ("month", "week") for a duration or
  frequency. The subject is the nearest content noun before the quantity, found by a backward scan
  that skips verbs, prepositions, articles, conjunctions, determiners, titles and adverbs, skips
  possessive phrases whole ("her owner") and folds compound heads to their modifier ("yoga
  classes" → "yoga").
- **A2 — number/frequency-word normalisation** on the key path only: zero–twenty, tens, hundred,
  thousand, "a couple" → 2, "a dozen" → 12, once → 1, twice → 2. Stored fact text, quotes and
  citations are never rewritten (the slot value is normalised; the fact row is untouched).
- **A3 — verb-equivalence lexicon** (`_VERB_GROUPS`): possession {own, have, bought, purchased,
  got}, meetings {see, attend, visit, had a session with}, recipes {tried, tasted, made}. They let
  the backward scan recognise irregular past verbs ("bought", "has", "had") as verbs; pure copulas
  and do/does/did are recognised without the groups.
- **A4 — entity scope** (`_page_entity`, `_supersede_contradictions`): the comparison state resets
  per resolved entity (last path segment, lowercased, `the-` stripped, separators normalised), so
  `misc/user`, `misc/the-user`, `people/user` and `decisions/user` compare, while
  `projects/alpha` and `projects/beta` never do. Documented in `docs/compile-policies.md` P6.
- **A5 — no extraction fixes.** Known limitations recorded below.
- Two guards found necessary while measuring (both documented in code):
  - a fact carrying identifier digits (phase 17 D1 — "phase 1", "budget 600") forms no quantity
    slots, so contextualised numbers ("931 tokens" at "budget 600") cannot collide across
    configurations (keeps the F3 tests green);
  - a fact that states two different values for one attribute ("weights including 140 lb, 200 lb")
    is enumerating, not updating — the key forms no slot, so a fact can never contradict itself.
  - the N11 event/state exemption does not apply to `cat:qty:` slots: a quantity is a measurement,
    and "bought three tops" / "owns five tops" are two readings of one possession measurement.

## Tests

`tests/test_phase18.py` — 10 tests: the five B3 pairs (Emma, H&M, Yoga, Luna, Dr Smith) plus the
alpha/beta and tops-vs-books negatives and three unit views of A1–A4.

Failing before the fix (compile.py reverted to HEAD 2cf8516, new tests run against it):

```
  - superseded
  + active
5 failed, 5 deselected in 0.13s
```

Passing after the fix, full suite:

```
$ .venv/bin/python -m pytest -q
.........  [100%]
225 passed in 7.91s
```

(215 at HEAD + 10 new.)

## Mutant proofs (each mutation applied to src/cairnstone/compile.py, tests run, reverted)

1. **Disable the qty slot** (`return []` at the top of `_quantity_slots`):

```
5 failed, 5 deselected in 0.12s   <- Emma, H&M, Yoga, Luna AND Dr Smith all fail
```

2. **Restore page scope** (group by `page_id` instead of `_page_entity(path)`):

```
FAILED tests/test_phase18.py::test_b3_hm_possession_paraphrase_across_pages_supersedes
FAILED tests/test_phase18.py::test_b3_yoga_frequency_across_pages_supersedes
2 failed, 3 passed, 5 deselected in 0.07s   <- exactly the two cross-page pairs
```

3. **Drop the verb groups** (`_GROUP_VERB_STEMS = frozenset()`):

```
FAILED tests/test_phase18.py::test_b3_hm_possession_paraphrase_across_pages_supersedes
FAILED tests/test_phase18.py::test_b3_yoga_frequency_across_pages_supersedes
FAILED tests/test_phase18.py::test_b3_luna_duration_supersedes
3 failed, 2 passed, 5 deselected in 0.08s
```

Luna fails as specified. H&M also fails (expected — the brief says H&M requires A3 and A4
together). Yoga also fails under this mutant: with the groups gone the compound-head fold in the
subject scan can no longer tell "attends" from a noun and over-folds; the yoga pair itself needs
only A1 and A4 to pass (it passes with all mechanisms active), but its key derivation does lean on
the group check. Emma and Dr Smith stay green under the mutant.

## 27-database probe (eval/probe_phase17.py, two passes per DB, temp backup copies)

```
TOTAL superseded=5 flagged=86 duplicates_linked=39
databases: 27
```

Against the baseline at HEAD (**0 / 13 / 39**): superseded 0 → **5**, flagged 13 → **86**,
duplicates_linked **39** (unchanged — dedupe is untouched). Pass 2 of `consolidate()` found zero
new mutations on every database (the pass stays idempotent).

The five supersessions the passes made, named:

- `eval/dogfood/../cairn-db/conv-26.db` and `cairnstone-db/conv-26.db` (both variants):
  "Caroline has known her friends for 4 years, since she moved from her home country." superseded
  by "Caroline turned 18 in 2013 (her 18th birthday was ten years before 2023-06-27)." — both key
  `cat:qty:caroline:year:day` (1460 vs 3650 days). **This one is a false positive** (friendship
  duration vs age): the unit-noun attribute "year" is generic. Recorded as a known limitation.
- `eval/results/lme-db/08e075c7.db`: "The user has been using a Fitbit Charge 3 for 6 months as of
  2023-06-18" superseded by "... for 9 months as of 2023-09-02" — the cross-page tenure pair P6
  documented as lost (facts on `misc/user` and `people/user`); recovered by entity scope + the
  duration slot.
- `eval/results/lme-db/0f05491a.db`: "Reaching the Gold level on the Starbucks Rewards app
  requires 125 stars within a 12-month period" superseded by "Reaching Gold level on Starbucks
  Rewards requires 120 stars".
- `eval/results/lme-db/gpt4_76048e76.db`: "User has been listening to the original cast recording
  of Dear Evan Hansen nonstop since December 2022" superseded by "... since 2022-12-01" — the
  other cross-page pair P6 documented as lost; recovered by entity scope.

Flag composition (86 new flags, classified by instrumenting the probe): 67 `cat:qty:*`
equal-instant ambiguities (P6: same capture stamp → flag, never supersede), 6 occupation,
8 location, 1 relationship_status (advisory D5b slots now comparing across pages of one entity —
the designed consequence of A4), 4 residual. 98 further flags that the first measurement showed
were facts contradicting **themselves** (enumerations like "140 lb, 200 lb") were eliminated by the
enumeration guard above; after the guard no self-flags and no identical-text cross-fact flags
remain.

## Known limitations (A5 — not fixed here)

- Extraction defects are inherited, not fixed: Luna is labelled a dog in `e61a7584`
  ("Luna is the user's dog" vs "Luna is the user's cat" on the same page) and two different Alexes
  are merged on `people/alex`. Entity scope inherits both.
- The unit-noun attribute makes duration/frequency keys coarse: two different "year" claims about
  one entity collide (the Caroline false positive above).
- The subject scan is a heuristic backward walk with a small closed-class verb list; unrecognised
  verb forms ("took", "lasts") can land the subject on the wrong noun, which costs recall (missed
  detections), not correctness (a wrong supersession needs equal subject, attribute and unit).
- "a couple of weeks" reads as a count of the noun "week", not a 14-day duration.

## What I did NOT verify

- Part B (B1/B2): the experiment redesign, the mechanism metric and the 74-question re-run are not
  started — the eval harness is untouched, per instruction.
- The probe runs consolidation over **backup copies**; the 27 real database files were opened
  read-only by the backup API and never written.
- Retrieval scoring, brief format, answer prompt and judge are untested against the new slots —
  out of scope per the brief.
- The 86 new flags were classified by my instrumentation script, not by hand-reading all 86.
- The eval harness was not re-run end to end (no model calls were made at all in this phase; the
  B3 tests and the probe are deterministic and model-free).


# Revision 2 — precision (Polly, after the worker's first pass)

Part A landed with the right mechanics and the wrong precision: 67 of 112 probe flags were
`cat:qty` false positives, and the slot fired on numbers inside measurement phrases ("at 15,043
tokens", "with 2 samples", "Day 2 of the Dubai trip"). The worker's tightening pass then hit a
model-side thinking loop and exited without committing; the code and tests were on disk and green,
so I verified them myself, added the remaining fixes and wrote this revision.

## What changed

Seven precision rules are implemented in `_quantity_slots` (`src/cairnstone/compile.py`): counts
fire only on a direct-object quantity governed by a closed counting-verb set, numbers inside
non-time prepositional phrases are rejected, ordinals and noun-label numbers ("Day 2", "Phase 11",
"18th") are rejected, the attribute is the object head noun rather than the nearest word, durations
and frequencies have their own shapes, and a fact emits at most one quantity slot.

One further defect surfaced when I re-read the supersessions rather than the counts: a number
attached to a unit of measure and followed by a noun is a **specification**, not a value. Measured on
`85fa3a3f.db`, "Average cost for a 5 kW solar system ... $12,500" was being **superseded** by
"Average cost for a 10 kW solar system ... $25,000" — two different systems, and supersession is
destructive. `_is_spec_digit` now keeps such numerals in the key ("5 kw solar system" vs
"10 kw solar system" key apart), while a trailing measurement with no noun after it ("ran 5 km")
stays a value, so the phase 17 D1 distance updates still resolve.

## Verification (run by me, not reported by the worker)

    $ .venv/bin/python -m pytest -q
    239 passed in 9.22s

Mutant proofs, each run out of band and restored afterwards:

    mutant: _quantity_slots returns []        -> 5 failed (Emma, H&M, yoga, Luna, Dr Smith)
    mutant: page scope restored               -> 2 failed (H&M, yoga); alpha/beta still passes
    mutant: _is_spec_digit returns False      -> 1 failed (solar specification pair)
    restored                                  -> 239 passed

Collateral probe (`eval/probe_phase17.py`, 27 databases, consolidation over backup copies only):

    before this revision (rev 3 landed):  superseded=5 flagged=86 duplicates_linked=39
    after:                                superseded=4 flagged=21 duplicates_linked=39
    phase 17 baseline:                    superseded=0 flagged=13 duplicates_linked=39

## What is still wrong, stated plainly

- **Two `cat:qty` flags remain and both are false positives**, from one pair: "The user has 2 coupons
  for $1 off Tide" vs "The user has 1 coupon for 50 cents off Bounty". The attribute is `coupon` and
  the distinguishing brand is dropped. On the corpus they are only flags because both captures share
  a stamp; **with different stamps the same pair supersedes** (Tes reproduced `superseded=1`), so the
  safety of that pair is stamp-dependent, not structural.
- **One supersession is ambiguous**: Giorgio Mammoliti "proposed a motion in January 2005 ... street
  racing" retired by "proposed a motion in October 2005 ... street racing". The sentence is otherwise
  identical, so this reads as a corrected date; it could be two separate motions. Not resolvable from
  the fact text alone.
- **The flag composition is not one class.** A4 contributes **+6** advisory flags on the 27
  databases (not +8: the other movement is the quantity slots). They are mostly multi-valued
  attributes — a person can be a photographer and a singer — plus benign equal-instant duplicates
  (3 of them on the pilot brains). Flags retire nothing; both facts stay active. Tes accepted entity
  scope on this evidence, with the live risk being a cross-page supersession between two genuinely
  different entities that share a last path segment (the merged-Alexes case).
- Extraction defects are untouched (A5): Luna is labelled a dog; two different Alexes are merged on
  `people/alex`. Entity scope inherits both.

## Corrections after Tes review t_e75489ef (Part A accepted, GO for the run)

Tes found a destructive defect this report had not named. On the real brain
`eval/results/lme-db/f0853d11.db` the frequency slot retires **two true facts**:

    Luna the cat has been waking the user up at 4:30 AM every day   -> superseded
    User wakes up at 6:30 AM every day, even on weekends             -> superseded
    (both retired in favour of "User swims laps at their local pool 1-2 times a week")

All three form the slot `cat:qty:user:user:per_week` (7, 7, 2). For frequencies and durations the key
shape is `cat:qty:<subject>:<subject>:<unit>`, so **the attribute equals the subject by construction**
and any two facts about one entity with different rates collide whatever activity they describe. The
safety argument in this report — that a wrong supersession needs equal subject, attribute and unit —
therefore reduces to subject plus unit for these slots, and is not safe enough.

Consequence: **two of the probe's four supersessions are false positives.** Only the Fitbit tenure pair
and the Dear Evan Hansen pair are genuine; the other two are these retirements. Attribution is A1, not
A4: with page scope restored both facts are still retired, and with `_quantity_slots` disabled there
are zero supersessions.

This is a correctness defect in the quantity slots, not merely a precision one: a wrong retirement
removes a true fact from the brain. It is not fixed here because the obvious guard — turning ambiguous
frequency/duration collisions into flags — would also break the genuine Luna 6->9 month pair, whose two
facts share only "luna". A real fix is a design change and belongs after the measurement.

**Resolved in phase 19** (`reports/phase19-report.md`): quantity slots are advisory — a `cat:qty:`
disagreement flags and neither fact is retired — so no quantity collision can delete a fact. The
phase-15 numeric slot is unaffected and can still retire a measurement when its verb-object key
matches: 3 of the 9 retirements the fixed code makes on the 101-database corpus are quantities (Fitbit
tenure, MCU films, to-watch list), all true updates. Measured on 101 databases, the pre-fix rule
retired 12 quantity pairs, 3 of them different attributes; the fixed rule retires none of those 3
destructively, and 2 of the 8 true updates are retired by the numeric slot.

Tes also recorded two false negatives, both in the safe direction: "completed a 5 km run" -> "completed
a 10 km run" does not supersede (the spec rule keeps the numeral because a noun follows the unit), and
"every other week" -> "every week" matches no frequency. Both miss an update; neither retires anything.

On the run corpus Tes's model-free check over the 20 compiled pilot brains found **5 supersessions —
exactly the five designed B3 pairs — and 3 benign flags, with zero destructive false positives**. The
run is a GO on the condition that every supersession and flag pair it produces is emitted and
hand-checked before any accuracy claim; the harness now records both per question.

## What I did NOT verify

- The probe re-runs consolidation on the existing databases; it does not recompile them. Its
  superseded/flagged counts are this pass's mutations, but the superseded facts listed by
  `--dump-pairs` include historical state already stored in those files.
- No model calls were made. Retrieval, brief construction, the answer prompt and the judge are
  untested against the new slot keys.
- Part B (B1 arm (a) unconsolidated, B2 mechanism metric, the 74-question run) is not started.
