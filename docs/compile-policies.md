# Compile policies

This is the design document for Cairnstone's behaviour: what enters a brain, where it goes, what it
links to, when it comes back, and when it is retired. Code implements these rules; the eval
harness scores them. Thresholds live in `config/policies.yml` and are tuned by measurement, not
by taste.

## P1 — Capture is immutable

A capture is the raw evidence: a chat turn, a file, a URL, an agent session log. It is stored
with a SHA-256 over its content and never edited. Corrections arrive as new captures. Everything
downstream cites captures by id and character span.

## P2 — No uncited fact

Every fact carries `capture_id`, `span_start`, `span_end` and an immutable `quote` copied from
that span at write time. A fact whose quote cannot be located verbatim in its capture is
**rejected**, not guessed at. Rejections are counted and reported; a compile run that rejects
more than `max_reject_rate` (default 0.25) is treated as a failure of the extractor, not of the
corpus, and stops rather than writing a thin brain.

## P3 — The model proposes, code disposes

The extractor returns JSON. Nothing the model says is trusted structurally: the JSON shape is
validated, and spans are computed by deterministic search, never by the model's arithmetic.
TensorFold 1.0.7 has no constrained decoding, so validation and a single strict retry are the
only defence; a second failure records the capture as `extract_failed` and moves on.

## P4 — Placement is by entity kind, not by topic similarity

Buckets are fixed: `people`, `projects`, `decisions`, `customers`, `misc`. A fact belongs to the
page for the entity it is *about* — the person, the project, the customer — not the page that
happens to share vocabulary. Placement confidence below `min_placement_confidence` (default 0.6)
sends the fact to `misc` with a `placement_uncertain` flag rather than to a wrong page.

## P5 — Claims, not transcripts

A page holds claims: short, atomic, in the present tense where the fact is still true, with
absolute dates. "Ships Mar 31" becomes "Billing v2 ships 2026-03-31". Relative time is resolved
against the capture's own timestamp at compile time. This is a measured requirement: the phase-0
harness caught the answerer replying "Yesterday" to a question whose gold answer was a date.

## P6 — Contradiction supersedes, never overwrites

Two active facts on the same entity with the same subject and slot but different values are a
contradiction. The newer capture wins; the older is marked `superseded` with `superseded_by` set
to the replacement, and a `fact.superseded` event is written. Both remain readable. Nothing is
deleted, ever. If the two captures have the same timestamp, the contradiction is flagged for
review and neither is superseded — ambiguity is recorded, not resolved by coin flip.

**Scope of the comparison (phase 18, A4 — entity scope replaces page scope):** the scan compares
facts whose pages resolve to the same **entity**: the last page-path segment, lowercased, a leading
`the-` stripped and separators normalised, so `misc/user`, `misc/the-user`, `people/user` and
`decisions/user` all resolve to `user`, while `projects/alpha` stays distinct from `projects/beta`.
A page is a routing artefact, not an identity — placement (P4) routes a fact to `people`, `misc` or
`decisions` by kind and confidence, so the same entity legitimately accumulates facts on several
pages, and a contradiction between them is a real contradiction. Phase 17 (F1) had restricted the
scan to one page after a brain-wide scan at `fe71ff1` paired 20 of 43 supersessions/flags across
pages, including plainly wrong pairs; the phase-18 entity key replaces that page scope with a
narrower one: pages naming the same entity compare, pages naming different entities never do, and
the alpha/beta separation the page scope was restoring is now enforced by the entity key itself.
Measured on the 27-database probe corpus, page scope lost 3 genuine supersessions, 2 of them
cross-page: the Dear Evan Hansen "since December 2022 -> since 2022-12-01" pair in
`eval/results/lme-db/gpt4_76048e76.db` and the Fitbit tenure pair in `eval/results/lme-db/08e075c7.db`
whose facts sit on `misc/user` and `people/user`; both are resolved again under entity scope. The
third lost supersession is **same-page** and was not a page-scope loss at all: it is the dogfood
`projects/cairnstone` "first CI run failed" fact against the same sentence restamped "as of
2026-11-06", which the F3a provenance-stamp rule (see P7) correctly treats as one claim.

**A `cat:qty:` disagreement is flagged, never retired (phase 19).** A quantity slot
(`cat:qty:<subject>:<attribute>:<unit>`) records a measurement — a count, a duration, a frequency. For a
count the attribute is the object noun ("3 recipes"). For a duration or a frequency the key shape is
`cat:qty:<subject>:<subject>:<unit>`, because the text does not always name what is being measured:
"wakes the user up at 4:30 AM every day" and "swims 1-2 times a week" both key
`cat:qty:user:user:per_week`, and they measure different things. Retiring on such a key can delete a
true fact, so a quantity disagreement is **flagged** for review and neither fact is retired; both stay
active, and where both are selected on one entity the brief carries the "Earlier: … (contradicts …)" note
naming the newer value. Measured with `eval/qty_pair_audit.py` over 101 databases (the 27 real brains
plus the 74 phase-18 brains): the pre-phase-19 rule retired 12 pairs, 3 of them different attributes
(the two wake-vs-swim pairs and sneakers-vs-running); the fixed rule retires none of those 3 and 2 of
the 8 true updates, both through the numeric slot. Every pair keeps the current value live: 6 of the 8
true updates keep both facts live and 2 (Fitbit tenure, MCU films) are retired by the numeric slot.
Cost: zero measured accuracy (phase 18 found retirement gained 1 and lost 2, and the gain was dedupe)
and +200 tokens across 74 briefs.

The guarantee is `cat:qty:`-only. The phase-15 numeric slot (`_split_subject_slot`) still retires when
its verb-object key matches. At the phase-19 code (before the phase-20 date guard) 3 of the 9
retirements on the 101-database corpus were quantity measurements (Fitbit tenure, MCU films, to-watch
list); with the phase-20 guard in place 3 retirements remain in total, 2 of them quantities (Fitbit
tenure, to-watch list), because the MCU pair is a dated disagreement and is now flagged. Those keys are
single-valued by rule, not provably: the numeric and date keys are heuristics. Relationship status is the
one categorical slot that still retires; location and occupation are advisory and flag.

**A dated occurrence is flagged, never retired (phase 20).** A disagreement about a calendar DATE on the
numeric/date slot is not one attribute changing. Two facts pinned to different dates may be two separate
occurrences ("went to Walmart on 2023-06-03" / "... on 2023-07-08"), a rescheduled plan, a different
measurement window ("4 MCU films in the 3 months before 2023-05-20" / "5 ... before 2023-05-29") or a
dataset restatement of one claim; the pass cannot tell which, so it **flags** the pair and retires
neither. Both facts stay active and the brief carries the "Earlier: … (contradicts …)" note naming the
newer date, so the current value stays visible without deleting the older occurrence. The flag event
carries `"reason": "date_occurrence"` so retrieval can distinguish it from an advisory-slot flag.

The branch requires a four-digit YEAR in both slot values and both facts to read as occurrences (an N11
event marker, or a year in the text). A bare number ("32 years old"), a duration ("6 months") and an
undated month ("in March" / "in April") carry no year, stay single-valued by rule and still retire —
`test_contradiction_superseded` pins the undated-month case. N11 (event history is not retracted by a
later state) runs before this branch and is unchanged. Known false-positive class, accepted and
disclosed: a quantity restated alongside a year ("2,000 followers in 2023" / "2,500 ... in 2023") is
flagged rather than retired; the flag costs resolution, never a fact.

Measured with `eval/date_pair_audit.py` over the same 101 databases, every one of the 66 candidate
pairs hand-labelled against the corpus (`reports/phase20-report.md`; labels keyed by digest, so a
re-run reports an unlabelled pair instead of skipping it). The pre-fix rule (mutant,
`_EVENT_VS_EVENT_DATE_GUARD = False`) retires 9, reproduces the phase-19 enumeration exactly, and 3 of
those retirements are possibly destructive (precision 0.667, n=9; recall 1.000, n=6 labelled
resolvable). The fixed rule retires 3, all labelled non-destructive (Fitbit tenure, to-watch count, age
resolved newest-first: precision 1.000, n=3; destructive retirements 0), and flags the other 6 — 3
ambiguous, 1 restatement and 2 resolvable-but-indistinguishable (MCU measurement window, one donation
date). Recall 0.500 on that nine-pair decision surface is the price of safety: 3 resolvable pairs are
left unresolved because the evidence cannot separate them, and none of them loses a fact. Over the
whole labelled corpus (n=66) precision stays 1.000 (n=3) and recall falls from 0.400 (n=15) to 0.200
(n=15) — the other 57 pairs were already flagged before this phase (they share one capture timestamp,
so the equal-instant rule applied), and 9 of them are resolvable restatements or updates that the pass
also leaves flagged. Flagging a resolvable pair costs resolution, never a fact. Six of the 57 are one
occurrence whose extracted date disagrees with itself ("last weekend" extracted as two days); they are
labelled `ambiguous_extraction_conflict` — possibly destructive, not resolvable — because the flag is
the right outcome but the pair is not evidence of two events. That is an extraction-side defect
(relative dates resolved inconsistently for one event at one capture time) and is not fixed here.

Brief-level cost over the 74 knowledge-update briefs, measured under both rules with the same retrieval
code (`eval/date_brief_check.py`): 0 regressions (every fact text the pre-fix-rule brief carried is
still carried), +177 tokens in total, +4 selected facts and 3 new "Earlier:" notes. Against the brief
the shipped phase-19 code actually produced (`eval/results/date-brief-arm-head.json`, dumped by
`eval/date_brief_arm.py` in a pre-phase-20 checkout) the fixed code loses 4 record texts across the 74
briefs (it lost 6 before the retrieval rework). All four are collateral packing loss from freeing a
flagged older side from the record budget — the greedy pack then fits other facts and the lost fact no
longer does; none of the four questions has a date retirement, so the guard cannot be the cause. The
four are listed and attributed in the phase-20 report. A flagged pair's older fact is charged no budget
while its NEWER side reaches the brief — it is rendered inside the note, not as a second record —
because paying for both displaced unrelated facts from a full brief. An older side whose newer side
does NOT reach the brief is packed as an ordinary record, so a flagged older fact is never dropped.

## P7 — Dedupe by evidence, not by wording

Two facts are duplicates when they assert the same claim about the same entity, even if phrased
differently. Dedupe keeps the **latest** capture as the canonical citation (phase 15, N1: an earlier
version kept the earliest, which hid later re-assertions from contradiction detection) and links the
others to it as corroboration. It does not delete them; it links them, and `duplicate_of` always
names a live canonical fact rather than forming a chain.

**Two duplicate measurements, two names.** `duplicates_linked` is the counter `consolidate()`
returns: new `duplicate_of` links the pass created (35 at `fe71ff1`, 39 at `d9a4da7`). "Rows whose
`duplicate_of` changed" is a different measure: every row the pass rewrote (57 at `fe71ff1`, 61 at
`d9a4da7`). They are not interchangeable; quote one name with its own number, never the other's.

## P8 — Re-entry is earned

A fact resurfaces in a brief only when it is (a) relevant to the question, (b) currently active,
and (c) not superseded. Retrieval ranks by lexical and vector match, then by recency of
corroboration, then by the entity's importance in the graph. Pinned facts bypass ranking. Stale
facts decay: after `stale_after_days` (default 180) without corroboration, a fact is marked
`stale`, stays readable, and stops being surfaced unless the question asks about history.

## P9 — Briefs are prefix-stable

A compiled brief is assembled as: stable canonical content first, in its own leading message;
the volatile question after it. Byte-identical stable content across calls is what lets
TensorFold reuse a cached prompt — measured as a drop from 26 s to 0.12 s time to first token.
Briefs must therefore not contain timestamps, request ids or counters in the stable portion.
Budget: `brief_token_budget` (default 4000) tokens, hard-capped, with citations trimmed before
claims are.

## P10 — Refusal is a valid answer

If the brain has no active fact that answers the question, the answer is "not recorded", with the
nearest pages offered. Adversarial LoCoMo questions reward this. A confident answer built from a
superseded or stale fact is a defect, not a feature.

## P11 — Nightly evolution is bounded and observable

The evolution pass merges, supersedes, retires and re-scores. It is idempotent, writes a
`change_events` row for every mutation, and records engine telemetry per call. It yields to
interactive traffic: it reads TensorFold's `/health` and backs off while
`live.connections` approaches the engine's `--parallel` limit. A run that mutates more than
`max_mutation_rate` (default 0.2) of a brain's facts in one pass is halted for review, because
mass mutation usually means a policy bug rather than a changed world.

A halt is a rollback, not a partial commit: the whole pass (dedupe, supersession, flags) runs in
one transaction, and when the mutation rate is exceeded that transaction is rolled back before
`PolicyHalt` is raised. The brain is left exactly as it was, so the next run re-attempts the same
pass and halts again until the policy is reviewed — a halted pass can never become permanent by
accident.

Ordering inside the pass uses the capture stamp, and a stamp counts as authoritative only when it
was supplied explicitly at ingest and parses as a timestamp. A capture ingested without
`--captured-at`, or with a stamp that does not parse, is treated as undated: it never outranks
dated history, and `cairnstone ingest` warns on stderr in both cases.

## P12 — Local only

No policy may introduce a cloud call. If a local endpoint is unreachable the pass fails loudly
and resumes from the last completed capture. Degrading to a cloud model is forbidden; degrading
to fewer facts is allowed.

## P13 — Exported quotes carry bracketed redaction markers

Any fact quote exported outside the local machine replaces each machine-local literal — network
address, filesystem path, model label, route label, tool name, agent name — with a bracketed
marker from a closed set, sets `redacted: true`, and records one `{marker, kind, reason}` entry per
marker occurrence; no original literal appears anywhere in the export.
