# Resolved rule profiles and finite modules

Revision: `0.2.0-draft.1`. Status: **Experimental Draft**.
The BCP 14 conventions in [core.md](core.md) apply.

## Profile identity and resolution

A `RuleProfile` contains `id`, `revision`, `family`, `players`,
`tile_inventory_ref`, `modules`, and opaque `provenance`. A reference has exactly
`{"id":...,"revision":...}` with nonempty strings. A module declaration has
exactly `id`, `revision`, and an object `parameters`. References identify immutable
local definitions; they are not URLs or permission to load code.

Profile identity and provenance describe a resolved rule snapshot. They MUST NOT
select provider defaults, infer rules from a translated label, or substitute for
module support. A known profile identity/revision with conflicting content MUST
be rejected. A differently named profile MAY execute a reviewed identical module
combination; its name alone neither grants semantic support nor changes a result.
Changes to rule meaning require a new semantic revision. Translation, native
code dictionaries and implementation releases have separate revisions.

The three executable module slots are `record`, `hand_value`, and `settlement`.
Record revision 2 can also carry a closed, declarative `match` context.
Omission means the operation is not defined, not that a default module exists.
Do not serialize speculative placeholder modules. Unknown slots MAY be archived;
their semantic influence MUST NOT be ignored during record execution. Each
operation MUST resolve its own declared dependencies. A hand-value-only operation
does not require a complete match referee or a settlement module.

Parameters MUST be resolved explicitly before execution. No mutable parent,
`latest` reference, implicit backend option, remote resolver or general executable
rules DSL is part of this revision. Unknown module identities/revisions,
unsupported parameters or combinations MUST produce an unsupported result.

## Local integration profiles

The following revision-`1` profiles are OMI-owned integration profiles, not
certified WRC, EMA, competition or platform rulebooks:

| Authoring preset | Profile identity | Declared difference/scope |
| --- | --- | --- |
| `riichi4-reference` | `omi.riichi4.reference` | Four-player record, hand value and single-winner payments. |
| `riichi4-fu2` | `omi.riichi4.fu2` | Same modules, double-wind pair contributes two fu. |
| `riichi4-no-open-tanyao` | `omi.riichi4.no-open-tanyao` | Same modules, open tanyao disabled. |
| `riichi3-reference` | `omi.riichi3.reference` | Three-player record only; no hand-value or settlement module. |

Four-player profiles use `omi.tiles.riichi136.red3@1`: four of each of 34 tile
kinds, with one red five reserved in each suit. Three-player profiles use
`omi.tiles.riichi108.red2@1`: remove all `2m` through `8m`, including the red five
man; reserve one red five in pin and sou. Red symbols replace normal-five copies,
not additional tiles. Inventory symbols and counts MUST come from the immutable
local inventory snapshot. Player count alone MUST NOT select an inventory.

## Record module `omi.riichi.record@1`

Its parameter object contains exactly:

| Parameter | Defined values |
| --- | --- |
| `chi_allowed` | Boolean. |
| `nuki` | `"none"` or `"north-own-draw"`. |
| `riichi_deposit` | Exactly `1000` game points. |
| `closed_kan_visibility` | Exactly `"kind-only"`. |

Reviewed combinations are four players/136 tiles/chi enabled/no nuki and three
players/108 tiles/chi disabled/north-own-draw. No claim is made for arbitrary
combinations of these fields. Participant, score, hand and state vectors MUST
have the declared player count; all actors/targets/dealer seats MUST be in range.
Known unavailable inventory symbols and impossible multiplicities MUST fail.

The committed event vocabulary is `start_game`, `start_hand`, `draw`, `discard`,
`chi`, `pon`, `open_kan`, `closed_kan`, `added_kan`, `riichi_declared`,
`riichi_accepted`, `dora`, `win`, `draw_end`, `end_hand`, `end_game`, and, only for
the declared three-player module, `nuki`. The
[shared riichi transitions](../riichi4.md#replay-boundary-and-supported-transitions)
apply to both player counts, including discard origin, riichi, kan, multiple
ron and balance continuity. Native readers use the
[record module payload schema](../../schemas/0.2.0-draft.1/riichi-record.schema.json)
and resolve the declared modules and inventory. Seats, vector lengths and the
maximum hand number follow `players`.

Native `start_hand` MAY omit the entire `hands` field when starting hands are
unavailable. Replay tracks thirteen unknown slots per seat and subsequent
known acquisitions. If present, `hands` MUST contain one array of thirteen
tile symbols per seat. A `?` denotes one missing face. A null field, null
seat or short row MUST fail. Neither supported four-player mjai dialect can
express an omitted vector. Export MUST fail with `conversion_loss` even with
loss consent. The legacy wire still requires starting hands.

An initial source-unknown `dora_indicator="?"` MAY be replayed only as partial
known state and projects as missing. It MUST NOT supply a fabricated scoring
indicator; a score needing it is insufficient information. Later revealed `dora`
events require a known available inventory symbol. The legacy wire keeps its
original initial-indicator acceptance policy.

`nuki.data` has exactly `actor` and `tile`, with `tile="N"`. A supported extraction
requires the actor's own completed draw, removes a known North from the concealed
hand, stores it separately from melds and rivers as a public extraction, and
requires a replacement draw by the same actor. The committed event supplies the
known North assertion; removal MAY consume an available source-unknown concealed
slot conservatively. A hand with only conflicting known tiles MUST fail, and
the earlier unknown hand MUST NOT be reconstructed as known. Chi is unsupported
in the three-player combination. Under revision 1, robbed kan or robbed nuki windows MUST stop with
`unsupported_transition`. This result leaves win legality undecided.

Replay MUST preserve source balances separately from inferred payment mechanics.
Explicit scores/deltas and the deposit pool MUST be consistent with known source
balances. No payment-loss or compensation formula may be inferred for three
players. Declaration and accepted riichi deposit are distinct; acceptance applies
one deposit unless explicit source deltas already express it. Missing settlement
data MUST NOT leave stale balances labelled known.

This module is a bounded committed-event replay, not an autonomous wall,
legal-action generator, complete reaction-window referee, furiten checker or
competition progression engine. An absence of committed calls does not establish
that any player passed. Unknown semantic events/extensions stop execution.

## Record module `omi.riichi.record@2`

This revision uses the same committed event payloads as revision 1. Its
[parameters](../../schemas/0.2.0-draft.1/record-parameters-v2.schema.json)
contain all four revision-1 fields plus the following required fields.

| Parameter | Semantics |
| --- | --- |
| `rob_added_kan` | Accept an explicit ron on a proposed added kan before an indicator reveal or replacement draw. |
| `rob_north` | Accept an explicit ron on a proposed North extraction in a three-seat game. Must be false with four seats. |
| `kan_dora` | `immediate` or `delayed_open`, as defined below. |
| `dealer_first_discard` | `actual` preserves physical origin. `always_hand` records the dealer's untouched first discard as a display-only hand discard. |

The two existing inventories are supported. `omi.tiles.riichi136.plain@1`
and `omi.tiles.riichi108.plain@1` replace each red five with a regular
five in the respective inventory. A plain inventory MUST reject red
tiles and cannot enable red-dora scoring. The four-player hand and
settlement modules remain optional. Three-player hand scoring is outside
the implemented combinations.

The SDK constructor `riichi_rules` defaults to four players, red fives,
the four-player reference hand and payment options, added-kan robbery,
no North robbery, immediate indicators and actual discard origins. Three
players default to record-only. The writer MUST store the resolved profile.
These defaults describe an OMI example. They do not select a platform or
infer rules for an imported game.

A claimed upgrade or extraction is one shared response boundary. A win
MUST name the proposing player as its target and match any explicit tile.
Restore the original pon for an interrupted upgrade or remove the interrupted
extraction. Keep the claimed copy in the physical ledger once. Do not
create a river entry, another draw, kan indicator or second physical copy
for another winner. Each winner uses the same pre-win context. Closed-kan
robbery, disabled windows and claims after an intervening indicator remain
unsupported. An actual replacement draw closes the window. A proposed
action in visible history does not establish that it survived responses.

With `delayed_open`, an indicator logged between the draw and the committed
discard was revealed **upon submission**. The decision for that discard
MUST use the draw boundary before those intervening markers. The discard
and later decisions can see those revealed indicators. With `immediate`,
the decision uses the preceding committed event. Choose the matching
ordering policy explicitly. Readers do not infer it from the final value.

With `always_hand` the override applies only before any discard, call, kan
or North extraction. The reported Boolean MUST be false. It says nothing
about which physical copy left the hand. The copy audit still checks
ownership and face. Exclude this action from the exact-origin discard
export. A replacement draw after North extraction uses ordinary origins.

The SDK reserves profile IDs beginning with `omi.riichi.configured.`.
To reproduce the suffix for a supported configuration, remove provenance,
replace the ID with `omi.riichi.configured`, sort all object keys, serialize
the resolved integer, Boolean and ASCII fields as compact UTF-8 JSON and
compute lowercase SHA-256. Both readers reject a conflicting identity.
This narrow rule does not define a general JSON fingerprint or source
authentication scheme. Other authors can use their own versioned IDs.

## Public match context

An optional `match` slot with `omi.riichi.match-context@1` is available
only with record revision 2. Its closed [parameter vocabulary](../../schemas/0.2.0-draft.1/match-context.schema.json)
contains one or more known declarations. Omission means unspecified.
No member can contain descriptions, participant IDs or model outputs.

| Fields | Declared meaning |
| --- | --- |
| `length`, `extension` | One hand, East or South game. No extension, one extra wind or sudden death. |
| `starting_points`, `target_points` | Initial and threshold scores in game points, positive multiples of 100 through 1,000,000. |
| `bankruptcy` | Ends below zero, at or below zero, or disabled. |
| `dealer_repeat` | Tenpai, win or unconditional repeat policy. |
| `end_on_dealer_win`, `end_on_dealer_tenpai` | Whether the respective end condition is enabled. |
| `multi_ron`, `triple_ron` | All winners or head bump. Three claims may instead cause an abort. Triple policy is four-seat only. |
| `kuikae` | No restriction, same face restriction, or same face and suji restriction. |
| `pao` | Disabled, major dragons and winds, or those patterns plus four kans. |
| `riichi_sticks`, `honba` | Allocation options for the [ordinary ron ledger](objectives.md#ordinary-ron-revision-1). |

These parameters communicate match policies to clients and models.
Replay checks incompatible committed winner counts. The separate ledger
checks its stated allocation choices. The environment still adjudicates
claims, furiten, continuation, legal options, responsibility and termination.
A declaration alone cannot certify that a source followed the policy.

## RiichiLab log binding

`riichilab-log-v1` is the OMI identifier for a bounded, offline three- or
four-player event subset. It requires a native riichi profile. It does
not accept control messages as committed actions. Use `tehais`, `scores`,
`deltas` and any `names` in seat order with the declared width. The
three-seat `kita` event carries an actor and `pai="N"` and maps to
`nuki`. An explicit `hora.tsumo` must agree with actor and target.
`ura_markers` contains the explicitly reported indicators. Preserve missing
han, fu, yaku and winning tiles. A `dahai` event must include its recorded
Boolean even if the earlier request allowed a tile-only answer.

For other shared events use the [riichi payload vocabulary](../riichi4.md#event-vocabulary)
and the documented mjai adapter mapping. Keep game UUIDs, names and unknown
fields outside actor input. Unknown events block execution. Only the
supported common scope is transferable. Do not infer a final adjustment from
the last hand or an unobserved response from a missing call.

## Optional evidence checks

Both checks require successful replay of the entire supplied record, including
any unfinished prefix. They can run independently on either wire revision.
Ordinary replay makes neither claim.

### Physical copies

`audit_copies` checks a source's hand-local identity claims. For this check,
`event.source.tile_ids` MUST mirror exactly the tile-bearing fields present in
`event.data` from `hands`, `dora_indicator`, `tile`, `consumed` and
`ura_indicators`. It MAY be omitted on events without such fields. Replace
each face with a nonblank, case-sensitive string of at most 64 Unicode scalar
values, preserving nesting, order and lengths. A discard of the physical copy
`p7` has `"tile_ids":{"tile":"p7"}` in its source. IDs MUST remain outside
actor observations. Neither supported mjai dialect preserves this evidence.
Export MUST report `conversion_loss` unless the caller explicitly allows
dropping these IDs. A lossy export MUST identify each affected field.

The check requires a hand start, known starting hands, a known face and ID
for each recorded tile, and an explicit tile on each win. Omitted ura remain
unknown. An explicit empty ura array requires an empty ID array.

- Starting tiles, draws and indicators introduce distinct IDs within inventory.
  Each ID keeps one exact face. A new hand starts a new identity scope.
- A discard MUST use a held copy. With actual origins its ID equals the
  current draw's ID exactly for tsumogiri. Calls use the latest discard plus held copies. Closed kan and
  nuki consume held copies. Added kan MUST reference the same three IDs as
  the prior pon and consume only the additional tile.
- A win references the latest draw, discard or eligible interrupted proposal. Multiple ron winners share
  the winning ID. Nonempty revealed ura lists MUST agree in order and identity.

Report unavailable evidence as `missing_tile_ids`, malformed mappings as
`invalid_tile_ids` and contradictory claims as `tile_id_conflict`. OMI MUST NOT
assign physical identities to fill gaps or consult these claims to change
replay or scoring.

### Hand structure

`audit_shapes` checks the hand **after** the declaration discard for a
structural wait and every winning hand for completion. A ron adds the shared
discard once. A tsumo uses its draw once and MAY resolve that draw from the
winning tile for this check alone. Supported shapes are four groups and a
pair, seven distinct pairs, and thirteen orphans. Each declared meld, including
a kan, counts as one group. Nuki is separate. Waits respect the declared
inventory and copies in the player's own hand and melds. They make no claim
about live tiles, yaku, furiten or permission to declare or win.

Use `shape.not_tenpai` and `shape.not_complete` for known failures. An absent
declaration discard or unresolved required tile yields
`shape.insufficient_information`. If there are no declarations or wins,
`shape.no_targets` is informational and the shapes layer remains unchecked.

## Hand module `omi.riichi.hand-value@1`

The resolved parameter object contains exactly these semantic policies:

| Parameter | Supported values |
| --- | --- |
| `open_tanyao`, `aka_dora`, `double_yakuman`, `kiriage` | Boolean. |
| `kazoe_limit` | `"yakuman"` or `"sanbaiman"`. |
| `double_wind_pair_fu` | `2` or `4`. |
| `open_no_fu_adjustment` | `2` or `10`. |
| `seven_pairs_fu` | Exactly `25`. |
| `pinfu_tsumo_fu` | Exactly `20`. |
| `fu_rounding` | Exactly `10`. |
| `yakuman_cap` | Exactly `6`. |
| `selection` | Exactly `"highest_base_points"`. |

Execution is limited to declared four-player hand contexts and reviewed
combinations. The reference profile has open tanyao, red dora and double yakuman
enabled; counted yakuman; no kiriage; four-fu double-wind pair; and the two-fu
open-no-fu adjustment. The other two four-player presets change only their named
policy. Backend switch names are implementation bindings and MUST NOT be
serialized as the rule definition.

Recognition and valuation are bound to the award definitions and these parameters.
Optional/local awards such as renhou, open riichi and nonstandard yakuman are not
made executable merely by catalog presence. Nagashi-mangan, pao, complete
win/reaction eligibility and tournament counter special cases are outside this
module's executable claim. [Scoring](scoring.md) defines complete asserted inputs,
candidate evaluation, units and trace evidence.

## Settlement module `omi.riichi.payments4@1`

Its parameter object contains exactly `honba_ron=300`,
`honba_tsumo_per_payer=100`, `riichi_deposit=1000`, and `rounding=100`, all in game
points where applicable. It provides ordinary four-player single-winner payment
allocation using a resolved hand-value result and explicit winner/counter context.
This single-winner module excludes pao, multi-winner allocation and
three-player payments. See the separate [ron ledger](objectives.md). Source-reported three-player settlements MAY be preserved and replayed
without a derived payment claim.

## Public semantic context

Actor rule context MUST be reconstructed from trusted resolved definitions. It
contains family, players, inventory reference, semantic module references and
approved parameter snapshots. It MUST NOT include the caller's descriptive
profile identity, provenance, labels, source fields or unknown keys. Identical
supported semantics under renamed descriptive profiles MUST yield identical actor
context. A real semantic difference, such as the two/four-fu policy, MAY remain
visible through its approved module parameters. Rule resolution is not a private
data access or authentication mechanism.

The SDK `operation_issues` checks record execution against every declared module
and refuses unknown slots. Execution checks every declared slot and requires a hand module for
hand value plus a settlement module for payments. `resolve_module` returns a
trusted descriptor/parameters or an explicit error. `public_rule_context` first
requires record-module resolution and cannot publish unchecked caller fields.
