# Offline learning evidence

Status **Experimental Draft**, SDK `0.3.0b1`. The [core](core.md) knowledge
states and BCP 14 conventions apply. Both supported riichi wire revisions
can carry these optional objects in `analyses`. They add no required record
fields, event types, rule defaults or model dependency.

## Information boundary

Each operation MUST check the supplied record through its last event before
exposing training rows. A checked prefix may still be unfinished. The
[observation](observation.md) or its corresponding per-seat visible prefix
is the only actor input. Archive keys, subsequent events, candidate order,
responses, physical IDs, outcomes and model outputs MUST stay outside it.
The same visible prefix MUST project identically with or without analyses.
Training splits MUST group all seats, exports and known duplicates of one
source game together. A generated record ID alone does not identify duplicates.

### Recorded choices

`iter_decisions(record)` emits one row per recorded boundary and actor, in
boundary order then seat order. Its key is the tuple of `record_ref`,
`event_ref` (last event **before** the action) and `actor`. The observer's
`revision` selects the inclusive prefix of `iter_visible_events(record, actor)`.
With `include_observation=False` the row omits the repeated snapshot.
The next visible event MUST NOT be included when predicting this action.

A committed action supplies `commit_ref` and `action`. Own-turn actions follow
the immediately preceding event, except for the [delayed indicator](rules.md#record-module-omiriichirecord2) boundary. Chi, pon, open kan and ron refer to the
claimed discard. Robbery uses the proposed upgrade or extraction instead.
All ron claimants share the pre-settlement boundary even
if the record lists winners sequentially. A riichi declaration and its
discard are separate choices. Acceptance and payment are table events.
A draw end alone does not identify a voluntary abort. No silence, later draw,
lost priority or absence of a call may be labelled as a pass.

`next_recorded` is the next recorded boundary for the same seat within this
hand. It is `not_applicable` after the last such entry in an explicitly ended
hand, or `missing` if the input stops first. It can skip unlogged prompts.
This link does not assert a complete reinforcement-learning transition.

### Optional decision evidence

A source or simulator MAY supply one
[decision analysis](../../schemas/0.2.0-draft.1/decision.schema.json)
per boundary and actor. Its `type` is `learning.decision.experimental.v1`.
The row carries the same profile, plus `evidence` wrapping `basis`, `candidates`,
`response` and `resolution`. Without an analysis, evidence is missing even
when a commitment is known. A response without a commitment does not create
an archive event.

| Action | Fields beyond type |
| --- | --- |
| `discard` | Exact tile including red status, Boolean `tsumogiri`. True selects the pending draw. False excludes it. |
| `chi`, `pon`, `open_kan`, `closed_kan` | `consumed` in ascending symbol order. The discard boundary supplies any claimed tile and target. |
| `added_kan` | `tile` added to the matching pon. |
| `win`, `riichi_declared`, `nuki`, `pass`, `abort_nine` | None. The boundary supplies the context. |

Known candidates MUST be the exact distinct actions offered at that boundary.
They MUST include any committed action and any non-rejected known response.
An incomplete set, or a tile-only list that does not distinguish draw and
hand copies, MUST NOT be promoted to an exact list. Preserve coarser source
evidence in the archive. A singleton list identifies one offered option,
not proof that a player actively selected it.

| Resolution | Required interpretation |
| --- | --- |
| `applied` | Known response matches the commitment. An explicit nine-terminals abort requires a following draw end. |
| `passed` | Known `pass` response with no commitment. |
| `preempted` | Known non-pass claim displaced by another resolution, without a commitment by this seat. |
| `timeout` | No known player response. Any automatic action stays a separate commitment. |
| `rejected` | A rejected attempt may be outside the candidates. Any fallback is separate. |
| `unavailable` | Known empty candidate list, no response or commitment. |
| `unresolved` | No committed result is established for the response. |

The reader checks evidence shape, duplicates, anchors, option shape,
available tile information and response/commitment consistency. It rejects
inconsistencies with `decision.conflict`. It cannot authenticate a response or
prove completeness, legality, priority, yaku or furiten. Readers MUST NOT
execute embedded policies or treat an unknown analysis as a known profile.

## Outcomes

`iter_outcomes(record)` emits only explicit `end_hand` and `end_game` rows.
`table_scores` are game points. `riichi_sticks` counts unallocated deposits.
An end-hand row also has `point_deltas` from the start of the hand, including
accepted deposits exactly once. Missing balances give missing deltas.
A table balance MUST NOT be substituted for a platform's official final
score, a ranking or a reward. EOF alone never closes a hand or game.

`results` lists matching optional
[outcome analyses](../../schemas/0.2.0-draft.1/outcome.schema.json) of type
`learning.outcome.experimental.v1`. Each entry names the ending `event_ref`,
a `basis` of `source`, `simulation` or `recomputed`, and a versioned
`policy_ref`. This tuple MUST be unique. Policy references identify externally
documented calculations and MUST NOT trigger resolution or execution.
Retain the exact policy snapshot and evidence with the experiment.

Each entry has one or more named measures. A known measure has positive
integer `scale` and signed integer `amounts` in seat order. Divide each
amount by the scale in the declared unit. Thus 1 with scale 2 is half a unit.
Omission makes no assertion. Never default a missing value to zero.

| Measure | Unit and boundary |
| --- | --- |
| `final_scores` | Official or explicitly recomputed game points after final adjustments, scale 1, game end. |
| `rank` | Unique ordinals 1 through player count, scale 1, game end. Unresolved ties cannot supply this vector. |
| `score_pt`, `placement_pt` | Respective point and placement components in PT, game end. |
| `net_chips`, `chip_pt` | Net chip count and its PT value, hand or game end. |
| `total_pt` | Complete PT under the named policy, game end. Do not add components again. |

Readers reject invalid boundaries, duplicate policies, scale, rank or seat
vectors with `outcome.conflict`. A checked vector does not verify the policy
or grant authority to overwrite a source result.

## Observed-discard export

`iter_dataset(records)` emits ordered `sample` or `skipped` rows. Each
row's `type` selects the member of the same name. A sample retains
`learning.observed-discard.experimental.v1`, the pre-discard observation,
the actual discard event reference and the exact two-part action. This
reference names the **commit**, unlike the decision boundary above.
An invalid record yields one quarantine row. An incomplete own hand or a
discard explicitly marked as a timeout or rejected fallback is skipped
individually. Other recorded discards do not prove voluntary intent.

`build_dataset` retains its one-document budget. `write_dataset` publishes
one game's rows as `observed-discards-jsonl.v1` in a new directory. Process
files in `manifest.json` order and verify byte counts, SHA-256, row counts
and the sample/skip totals. The 16 MiB file and 1 MiB JSONL line limits
apply separately. A shard boundary is neither a split nor an episode end.
A failed write MUST NOT publish a partial directory.

## Model predictions

The optional [prediction schema](../../schemas/0.2.0-draft.1/prediction.schema.json)
defines `learning.prediction.experimental.v1`. A prediction MUST bind to
one decision with known candidates by the same `event_ref` and `actor`.
Every entry gives an exact `action` and a signed integer `amount`. Cover
each offered action once. Entry order has no meaning. A missing candidate
set cannot be recovered from model outputs.

Each estimate identifies `model_ref` by ID and immutable revision. Declare
`perspective` as `actor` only for inputs available to the acting seat.
A teacher with extra information uses `privileged`. Both remain separate
annotations. Neither belongs in an observation. Divide amounts by the
positive integer `scale` before interpretation.

| Metric | Meaning |
| --- | --- |
| `selection_probability` | Nonnegative amounts sum exactly to the scale. This is a distribution over actions. |
| `logit` | Unnormalized scores with no probability or return interpretation. |
| `action_value` | Estimates under a named, versioned `objective`. State the `unit` and `horizon` of `hand` or `game`. |

In revision 1, only action values carry objective, unit and horizon.
The [conditioned prediction schema](../../schemas/0.2.0-draft.1/prediction-v2.schema.json)
defines `learning.prediction.experimental.v2`. It requires the full
[direct PT snapshot](objectives.md#direct-pt-revision-1) matching the seat
count for all three metrics. Only action values carry unit and horizon.
Use a separate prediction for each component, for example `score_pt`,
`placement_pt`, `net_chips` or `total_pt`. These units follow the outcome
table. A probability is conditional on the declared objective. It cannot
establish the objective or intent of a player in a historical record.

For a given boundary
and actor, the model, perspective, metric and applicable objective, unit
and horizon MUST uniquely identify a prediction. For this comparison,
use the revision 2 snapshot's computed policy reference so a revision 1
action value cannot duplicate it. Keep the original precision
in source evidence if a scaled representation would lose information.
The decision reader reports `prediction.conflict` on invalid bindings.
Predictions, even for the committed action, MUST NOT become realized rewards.

## Recorded transitions

The reference SDK derives `learning.recorded-transition.experimental.v1`
from a single seat's recorded decisions. `iter_transitions(record, actor,
scope=...)` requires the caller to select `hand` or `game`. It skips explicit
`unavailable` rows. Other resolution types remain distinguishable, including
timeouts and unsuccessful claims. The current `decision` omits its usual
hand-relative `next_recorded` link. Only `decision.observation` is input for
that choice. Never concatenate the next observation into the current view.

The row carries `next_observation`, `terminated` and `truncated` as knowledge
wrappers. A normal step reaches the same seat's next recorded boundary with
both flags false. A terminal step reaches an explicit `end_hand` for hand
scope or `end_game` for game scope. Its next observation is the visible
terminal view, termination is true and truncation is false. An intermediate
hand end does not terminate a game-scoped episode.

An unfinished final step defaults to missing next observation and missing
flags. Only an explicitly asserted `cutoff` of `time_limit`, `external_stop`
or `data_cut` labels a truncated episode. Its final available view is retained
with termination false and truncation true. A cutoff conflicting with an
explicit terminal boundary MUST fail. A response timeout alone cannot
establish episode truncation.

`outcomes` contains the observed end rows after this boundary through the
next boundary inclusive. Each belongs to at most one transition per seat
and scope. Outcomes before that seat's first decision stay in the separate
outcome stream. A learner chooses its objective and MUST avoid counting
both interim changes and the same final return. The SDK makes no claim
that the input contains every prompt or a complete environment trajectory.

`audit_learning` and `omi validate --learning` require replay and check all
declared decision, prediction and outcome evidence. Unknown `learning.*`
analysis types block this audit and transition construction. An archive
with no learning assertions can pass this audit without providing labels.

## Riichi training interfaces

`training_bundle` and `omi export --format seat-streams` emit
`learning.seat-streams.experimental.v1`. There is one stream per seat,
a compact decision index with pre-action revisions, optional public
[objective parameters](objectives.md) and distinct outcomes. A consumer
MUST select a single seat and stop at its inclusive revision. A bundle
contains privileged data in aggregate. Never pass the whole bundle to a
policy. The objective supplied to an export does not prove which objective
a historical player used.

Each recorded discard has a separate `discard_origin` annotation.
`recorded` is a wrapper for `draw` or `held`, or missing under a display
override. `choice` distinguishes `explicit`, `fixed`, `display_only`,
`fallback` and `unverified`. Only `explicit` establishes a response with
both matching origins offered. A committed discard alone cannot train a
voluntary copy preference. This annotation MUST remain outside actor input.

### Forecasts and supervision

A [forecast](../../schemas/0.2.0-draft.1/forecast.schema.json) is an optional
`learning.forecast.experimental.v1` analysis. Bind it to an existing
decision by event reference and actor. Name the subject seat, model
revision and actor or privileged perspective. An optional `objective` is a
complete direct PT snapshot matching the seat count. Optional conditioning
on an action requires an exact offered candidate. Bins are distinct
integers except for the named classes of `next_action`. Their nonnegative
masses MUST sum to the positive scale.

| Metric | Bins and required information |
| --- | --- |
| `tenpai`, `win`, `deal_in` | 0 or 1. Current structural tenpai, or a win or deal-in by the subject this hand. |
| `winning_tile` | 0 or 1, with a tile. Structural winning face, without a furiten or yaku claim. |
| `concealed_count` | 0 through the inventory limit for the exact tile, including red status. |
| `award` | 0 or 1, with a resolvable award concept. |
| `final_rank`, `final_score` | Match ordinal 1 through seat count, or signed final game points. |
| `hand_points`, `turns_to_win` | Nonnegative hand value in points, or nonnegative turns conditional on a win. |
| `next_action` | [Action type](#optional-decision-evidence) of the target's next response after the boundary, conditional on a response within this hand. |

For `next_action`, use only the type symbol, such as `pon`, `pass` or
`riichi_declared`. A later commitment alone cannot identify the first
response in a partial log. Do not derive training labels for this metric
from silence, timeouts or unobserved prompts.

A forecast is a prediction. It MUST NOT become a factual result or
invent a negative label when an outcome is unobserved.

`iter_teacher_targets` is a separate privileged stream. It exposes
recorded concealed faces, structural waits and tenpai at the selected
seat's decision boundary. Missing opponent slots leave those targets
missing. The actor's own target is inapplicable. Keep teacher labels and
sampled hidden worlds outside live requests, evaluation inputs and
serialized policy features.

### Paired branches

A [branch group](../../schemas/0.2.0-draft.1/branches.schema.json) has
type `learning.branches.experimental.v1`. Each group represents one shared
hidden world and randomization plan at a recorded boundary and actor.
Use distinct private references for different worlds. Identify the
engine, continuation policy, sampled or privileged basis, horizon
and full objective. Cover every known candidate exactly once, with at
least two alternatives. Each amount divided by the scale is estimated PT
under that objective and horizon. Branches are independent analyses and
MUST NOT create a committed event, an observed response or a realized
outcome. A simulator must enforce information boundaries for every seat.

The SDK checks grouping and action identity. It cannot prove a simulator
cloned the advertised state, sampled honestly or produced calibrated
estimates. Do not treat one hidden world as a population expectation.
