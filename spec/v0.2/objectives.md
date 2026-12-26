# Riichi objectives and transfers

These experimental profiles use the [core conventions](core.md).
A game rule determines what happens at the table. An objective expresses
how a policy values the result. Keep both snapshots. Revaluing a game does
not show how a policy would have played under another objective.

## Direct PT revision 1

The [objective schema](../../schemas/0.2.0-draft.1/objective.schema.json)
defines a closed set of public parameters. `rank_pt` is in finishing order.
Input scores and result vectors are in initial seat order. Use only
explicit, adjudicated final scores. The SDK never distributes residual
deposits or guesses an official score from the final replay frame.

| Parameter | Meaning |
| --- | --- |
| `rank_pt` | Three or four integer placement adjustments, each between −10,000 and +10,000 PT. |
| `score_basis` | Subtraction baseline in game points, 0 through 1,000,000. Independent of starting points. |
| `score_rate` | Integer PT per 1,000 points, 0 through 1,000. Zero disables the score component. |
| `top_pt` | Explicit additional first-place award in PT, between −10,000 and +10,000. Use zero when already included. |
| `tie_policy` | `seat_order` breaks ties by ascending initial seat. `share` averages occupied placement and top awards. |
| `precision` | `exact` or `centi_toward_zero` applied only to the score difference before multiplying by rate. |
| `chip_pt` | 0 disables chip accounting. Positive integer PT per chip, at most 1,000, requires four seats. |

For each player let `d = final_score - score_basis`. Under exact precision
the score component is `d × score_rate / 1000`. Under centi precision it is
`trunc(d / 10) × score_rate / 100` with truncation towards zero. The
placement component includes the declared top award exactly once. Add
these components and, when enabled, `net_chips × chip_pt`. No further
Oka, normalization or rounding is implicit. A shared tie leaves unique
ranks missing. Its PT allocation can still be exact.

The [named examples](../../registry/objectives.json) identify direct
objectives, independent of platform or tournament names.

| Preset | Placement PT | Tie handling | Score precision |
| --- | --- | --- | --- |
| `1146` | +35, +15, −15, −35 | share | centi toward zero |
| `2246` | +45, +5, −15, −35 | share | centi toward zero |
| `15-5` | +15, +5, −5, −15 | seat order | exact |
| `10-5` | +10, +5, −5, −10 | seat order | exact |

All four examples use a 25,000 baseline, rate 1, no additional first
award and no chips by default. A name alone is never enough to reconstruct
a historical configuration. The SDK's `policy_ref` has revision `1` and
ID `omi.riichi.direct-pt.` plus the lowercase SHA-256 of the UTF-8
objective object serialized with sorted keys and no whitespace. The
supported fields contain only ASCII strings, integers and arrays. Retain
the actual snapshot alongside this reference.

`Objective.evaluate` emits exact [scaled measures](learning.md#outcomes).
A `net_chips_x2` input uses integer half-chips and MUST sum to zero.
Disabled chip measures are inapplicable. With chips enabled, missing chip
data leave both chip measures and total PT missing. Four explicit zeroes
are a known, neutral result. `Objective.outcome` requires an explicit
game end and emits a separate recomputed analysis.

## Closed-hand bonus revision 1

`omi.riichi.closed-bonus@1` is an optional four-seat chip policy. It is
independent of the direct PT presets and has no default monetary value.

- For a closed hand, count one chip per red five, actual ura hit and
  uninterrupted ippatsu. Include the winning tile and all concealed kans.
  Each indicator counts every matching tile, including duplicate hits.
  A red tile can also produce an ura hit. Open hands receive no ordinary bonus.
- A true yakuman adds 10 chips for ron or 5 per payer for tsumo. Apply the
  fixed base once even for multiple yakuman. A counted limit alone does
  not qualify. The ordinary component remains additive.
- For ron, the discarder pays the combined share. With liability, split
  the entire share equally between the discarder and the responsible seat.
  If both seats coincide, charge it once. For tsumo, the three opponents
  pay one share each, or a responsible seat pays all three.
- Calculate each winner separately. The ledger requires a responsibility
  entry for every win. At the Python boundary an explicit `None` asserts
  no liability. An absent entry is unknown and blocks calculation. No
  liability is inferred from names, meld order or missing fields. Require
  an explicit all-winners policy for triple ron.

`chip_ledger` requires a complete four-player record with supported hand
values and the [win-condition assumptions](scoring.md#four-player-condition-derivation).
It recomputes the facts independently of any attached analysis. If a
required fact cannot be established, the entire calculation fails. Keep
the returned ledger and any separately supplied corrections as distinct
evidence. Per-winner component counts are whole chips per share. Transfer
vectors use half-chips.

## Ordinary ron revision 1

`ron_ledger` is a separate four-seat payment calculation for explicitly
declared `pao="none"` and an available settlement module. It covers ron
only. It requires a complete game, recomputes each winner's hand value
against the same pre-settlement prefix and preserves source deltas.

For multiple winners, require `multi_ron="all"` and, for three winners,
`triple_ron="all"`. Order winners by increasing positive distance from
the payer in turn order. Use the normal rounded ron charge for each winner.
For nonzero counters require an explicit allocation policy. Award honba
to each winner or only the first as declared. Give all deposits to the
first winner or split in whole sticks, assigning residual sticks one per
winner in order. Deposits come from the pool. The discarder pays each
hand charge and its applicable honba. The aggregate score change sums
to the value of the awarded sticks.

`matches_source` compares the sum of explicit source deltas for that
win group. Missing deltas do not imply agreement or disagreement. This
operation does not adjudicate priority, infer point liability or allocate
three-player payments.
