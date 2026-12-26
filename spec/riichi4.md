# Four-player riichi record and replay draft

Revision: `0.1.0-draft.1`. Status: **Experimental Draft**.
The BCP 14 conventions in [core.md](core.md) apply. This module describes committed
event preservation and bounded replay; it is not a simulator or complete referee.

## Supported rule profile

Execution MUST use the exact bundled
[`riichi4-standard` preset](../registry/rules/riichi4-standard.json), including
its ID, revision, family, player count, tile set and complete scoring dictionary.
It is an OMI-owned integration preset, not a universal riichi default and not
certified against WRC, EMA or a platform. Unknown settings or revisions MUST be
rejected rather than incorporated from a mutable upstream `latest` source.

The preset is family `riichi`, four players, tile set `riichi-136`, revision
`0.1.0-draft.1`. Its scoring settings are:

| Setting | Value |
| --- | --- |
| `has_aka_dora` | `true` |
| `has_open_tanyao` | `true` |
| `has_double_yakuman` | `true` |
| `kazoe_limit` | `"yakuman"` |
| `kiriage` | `false` |
| `fu_for_open_pinfu` | `true` |
| `fu_for_pinfu_tsumo` | `false` |
| `renhou_as_yakuman` | `false` |
| `has_daisharin` | `false` |
| `has_daisharin_other_suits` | `false` |
| `has_daichisei` | `false` |
| `has_sashikomi_yakuman` | `false` |
| `limit_to_sextuple_yakuman` | `true` |
| `paarenchan_needs_yaku` | `true` |

The settings do not constitute complete tournament rules. Replay accepts source
settlements; scoring calculates supported complete single-hand contexts.
Competition ranking, PT/reward formulas, timeouts, liability/multiple-winner
settlement and complete ending-condition validation are outside this profile's
implemented calculation claim.

## Tiles and seats

Seat indexes are `0..3`; arrays such as hands, scores and rivers use that order.
The dealer and round wind MUST be explicit. Tile symbols are `1m..9m`, `1p..9p`,
`1s..9s`, red fives `5mr`, `5pr`, `5sr`, and honors `E`, `S`, `W`, `N`, `P`
(white), `F` (green), `C` (red). `?` is unknown source information, not a scoring
tile. A red five shares its underlying kind with an ordinary five.

Known holdings MUST NOT exceed physical multiplicity: four of any kind and the
preset's one red five per suit. A source that names tile kinds MUST NOT be claimed
to have supplied real 136-tile identities. Backend-local physical indexes are
encodings only.

## Event vocabulary

Every `data` payload is closed by the published schema. Fields below are required
unless identified as optional.

| `type` | `data` fields and meaning |
| --- | --- |
| `start_game` | Empty object; names and source identity stay in archive metadata. |
| `start_hand` | `hand_id`, `round_wind`, `hand_number` (`1..4`), `honba`, `riichi_sticks`, `dealer`, `scores[4]`, `hands[4][13]`, `dora_indicator`. Unknown hand slots use `?`. |
| `draw` | `actor`, `tile`; the tile may be `?`. |
| `discard` | `actor`, known `tile`, Boolean `tsumogiri`. |
| `chi`, `pon`, `open_kan` | `actor`, discarding `target`, called `tile`, `consumed` from actor's hand: respectively 2, 2 or 3 known tiles. |
| `closed_kan` | `actor`, four known `consumed` tiles of one kind. |
| `added_kan` | `actor`, added `tile`, `consumed` identifying the prior pon's three tiles. Only the added tile leaves the concealed hand. |
| `riichi_declared` | `actor`; declaration is separate from acceptance and deposit. |
| `riichi_accepted` | `actor`; optional `scores[4]` and/or `deltas[4]`. |
| `dora` | Known indicator `tile`, appended to revealed indicators. |
| `win` | `actor`, `target`; optional known `tile`, `scores`, `deltas`, `ura_indicators`, `source_result`, `scoring_conditions`. `actor==target` identifies source self-draw; otherwise source discard win. |
| `draw_end` | Optional `reason`, `scores`, `deltas`. |
| `end_hand`, `end_game` | Empty objects. |
| `opaque` | `source_type`; unsupported source payload remains in `source` and MUST stop execution. |

`win.source_result`, when present, MUST contain `han`, `fu`, `yaku` with the core
knowledge wrappers. Source omissions MUST NOT become zero or an invented yaku
list. `scoring_conditions`, when present, contains explicit flags for the
[scoring contract](scoring.md); replay does not establish their factual truth.
Omission of `ura_indicators` MUST NOT imply that all actual ura indicators are
known or that their contribution was zero.

## Replay boundary and supported transitions

`replay(record)` applies each event in archive order and yields a detached Frame
**after** the event commits. Earlier frames MUST NOT alias future mutations.
Frames are internal state, not actor input. Each frame retains at most 128 recent
safe visible-history entries per player; the archive event array retains the
full history. The phases are `initial`,
`game_started`, `awaiting_draw`, `awaiting_discard`, `settlement`, `between_hands`
and `game_ended`.

A replay stream MUST begin with `start_game`; a standalone `start_hand` is not
accepted by this implementation. Each player starts with thirteen tiles.
The dealer draws first. A draw adds one slot, even if its face is unknown.

`tsumogiri=true` MUST remove this turn's draw. Its face, when known, MUST
match the discard including red status. With `false`, the discarded tile MUST
come from the other slots. A prior unknown slot MAY satisfy the removal if
inventory permits. The draw itself, including a `?` draw, cannot satisfy it.
Holding a seven and drawing an identical seven permits both origins. A discard
immediately after chi or pon has no draw and MUST use `false`. A reader MUST
preserve the recorded Boolean even when both choices leave the same faces.
Turn conflicts, incompatible melds and impossible known removals or inventory
counts MUST fail.

Calls use the most recent unclaimed discard before the next draw. Chi requires
the next seat. Pon and open kan consume their named concealed tiles.
Closed and added kan require the actor's own draw. The same actor takes the
replacement draw. Added kan upgrades a matching previous pon without removing
its three tiles again. These checks do not establish all rules governing kan
after riichi, wait preservation or concealed response history. Robbing an
added or concealed kan (chankan) MUST produce `unsupported_transition`.
Replay leaves the legality of that win undecided.

Riichi requires a closed hand. A closed kan preserves this status. A player who
has declared riichi MUST NOT call chi, pon or open kan. The declaration discard
may come from the hand. Once accepted, every subsequent discard by that player
MUST use `tsumogiri=true`.

Riichi acceptance follows declaration and discard. It deducts exactly one
1,000-point deposit and adds one stick to the pool. If source scores/deltas
explicitly describe that deposit, replay MUST check and apply it once.
Declaration alone MUST NOT deduct it. Duplicate acceptance or incompatible
explicit balances MUST fail.

Source `scores` and `deltas` on settlement events MUST agree when both are present.
Replay applies the supplied settlement and preserves the record result. It MUST
NOT substitute recomputed scoring output or pretend to validate all payment laws.
Multiple committed `win` events MAY precede `end_hand` only for distinct players
winning on the same discard. A self-draw win excludes subsequent wins in that
hand. If the win identifies a previously unknown draw, its face MUST count
against inventory at the win without changing earlier views.
Actual ura indicators also count against inventory. Nonempty ura lists for
multiple wins on one discard MUST match in order and count only once.
They MUST NOT enter the actor's public indicators or safe history.

Missing settlement amounts make current scores and pool missing. Later deltas
alone do not restore unknown current balances. A win's deltas MUST sum to a
nonnegative whole number of deposits in points, bounded by the remaining
pool even when an earlier award is missing. Draw deltas MUST sum to zero.
Explicit score vectors may reestablish current balances. All known settlements
and hand starts MUST conserve scores plus deposits. When the preceding
settlement is known, the next hand MUST match each seat balance and the exact
stick count. A new explicit start after missing settlement MUST NOT fill earlier
gaps retroactively. Replay accepts dora events during active draw/discard
phases without verifying their full correspondence to kan timing, replacement
wall contents or indicator count.

An unfinished event prefix MAY yield valid intermediate frames. Finishing iteration
does not itself prove a complete game; complete end events and requested validation
layers must be checked separately. Unsupported rules, extensions or opaque events
MUST fail. No wall generation, legal-action enumeration, exhaustive furiten/ron
eligibility, private pass reconstruction or tournament adjudication is provided.

## Fidelity claims

Import/export conformance is scoped to the named source dialect, common fields and
conversion report. Observation conformance is separately scoped to
`riichi4.conservative-player-view.v1` in [observation.md](observation.md).
An archive can preserve a source's red tiles inside a closed kan while the
conservative projection deliberately conceals that composition. Such projection
MUST NOT be advertised as the exact observation stream of every mjai or Mortal
implementation.
