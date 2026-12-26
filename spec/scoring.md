# Complete-context scoring and enrichment draft

Revision: `0.1.0-draft.1`. Status: **Experimental Draft**.
The BCP 14 conventions in [core.md](core.md) apply. The current provider is
`mahjong-python`, package `mahjong==2.0.0`. It calculates supported hand contexts;
it does not establish that a recorded win was legal or that contextual flags are
true. Source settlements, recomputed scores and predictions MUST remain distinct.

## Request

`ScoreRequest` contains the following fields. `rules` is REQUIRED; missing other
information may be represented by omitted fields or `null` and MUST lead to a
typed incomplete result rather than an invented default.

| Field | Complete calculation requirement |
| --- | --- |
| `rules` | Complete embedded `RuleSet`, exactly equal to the bundled supported preset. |
| `tiles` | Complete tile-symbol list including all declared meld tiles and the winning tile: 14 tiles plus one extra per kan. No `?`. |
| `win_tile` | A known symbol belonging to the concealed remainder after meld allocation. |
| `melds` | Explicit list, including `[]` for no melds. Each object has exactly `type` and `tiles`; types are `chi`, `pon`, `open_kan`, `closed_kan`, `added_kan`. |
| `win_method` | Exactly `ron` or `tsumo`. |
| `player_wind`, `round_wind` | Explicit `E`, `S`, `W` or `N`. |
| `conditions` | Complete Boolean map described below. Missing means unknown, not false. |
| `dora_indicators` | Complete exposed indicator list, one through five known symbols. Indicators are not the bonus tile they designate. |
| `ura_indicators` | Complete actual list for riichi/double-riichi, with the same length as the exposed indicator list. Without riichi, `null` or `[]` means inapplicable. |
| `honba`, `riichi_sticks` | Explicit nonnegative safe integers, including known zero. |

`conditions` MUST contain exactly the known keys `riichi`, `double_riichi`,
`ippatsu`, `rinshan`, `chankan`, `haitei`, `houtei`, `tenhou`, `chiihou`, `renhou`,
`nagashi_mangan`, `open_riichi`. A known condition MUST be a Boolean; integer `0`
or `1` is not equivalent. The last three conditions MUST be explicitly false for
this provider; true values are unsupported. Unknown keys MUST fail as unsupported.
Presence of flags is a caller assertion, not an independent check of event truth.

Known first-draw `tenhou`/`chiihou` contexts MUST NOT also assert riichi,
double-riichi, ippatsu, rinshan, chankan, haitei or houtei. Under this preset,
`rinshan` with `ippatsu` is contradictory because kan cancels ippatsu. These
declared contradictions MUST return `invalid_hand`, while actual eligibility
still requires an external event/rule checker.

Tiles and indicators MUST have a physically possible combined multiplicity under
the preset. Melds MUST be disjoint subsets of the complete tile list. Chi is a
same-suit sequence; pon/kan use one kind. Closed kan retains the closed-hand
status. The added-kan request contains the final four-tile meld, unlike the replay
event's prior-pon-plus-added-tile encoding. The winning tile MUST remain outside
the declared meld allocations. `rinshan=true` requires a declared kan.

Missing actual ura on a riichi win MUST produce insufficient information even
when the visible portion of the calculation is otherwise complete. An explicitly
empty or wrong-length actual ura list for riichi is invalid; it MUST NOT be
treated as missing or zero. Non-riichi requests MUST NOT supply nonempty ura as a
scoring input. This release has no separate conditional/lower-bound scoring API.

## Results and failure states

`ScoreResult.status` is one of:

| Status | Meaning |
| --- | --- |
| `success` | Calculation completed for a supported, complete asserted context. |
| `invalid_hand` | Malformed or inconsistent known input, impossible tile/meld composition, incompatible flags, or backend rejection other than no yaku. |
| `no_yaku` | Backend identified no qualifying yaku; dora alone does not supply one. |
| `insufficient_information` | A required input or flag is unknown, including unknown tiles or actual ura needed by riichi. |
| `unsupported` | Rule/settings/version, condition, meld kind or provider dependency is not supported. |

Failure results MUST NOT fabricate exact han, fu or payments. They contain issues
with `code`, `message`, `path` and missing-state knowledge for the unavailable
calculation fields. An absent optional dependency is `unsupported` with
`dependency_missing`; a package version other than 2.0.0 is
`unsupported_provider_version`. Core record IO MUST remain usable without loading
the optional provider.

Success results contain provider `{id, version}`, rule `{id, version}`, `han`,
`fu`, `yaku`, `bonuses`, `yakuman_multiplier`, `payments`, `fu_details`,
`decomposition`, `knowledge`, `backend_result` and `issues`.

Yaku entries are provider-version-namespaced through `id`, with `native_id`,
display `name`, native awarded `han`, and yaku `yakuman_multiplier`. Display
names and native IDs MUST NOT be mistaken for globally stable yaku identifiers.
Dora, ura dora and red-dora entries go in `bonuses`, separate from qualifying
yaku. For an ordinary hand, total `han` includes these bonuses. For actual
yakuman, top-level ordinary `han` is `null` with `knowledge.han.state` set to
`not_applicable`; `yakuman_multiplier` records the awarded multiplier under the
preset's six-yakuman cap. A counted yakuman from ordinary han remains an ordinary
han calculation. Entry-level native han is preserved for audit and MUST NOT be
mistaken for ordinary yakuman hand han.

If the backend has no applicable fu, such as its zero-fu kokushi representation,
top-level `fu` is `null` with not-applicable knowledge. The raw backend value is
preserved separately. Detailed fu is exposed where supplied by the backend.
`decomposition` remains exactly `{"state":"missing"}` because this provider
does not export an audited complete hand decomposition. Implementations MUST NOT
invent one from a display explanation.

`payments` retains the 2.0.0 backend's payment object, including `main`,
`additional`, `main_bonus`, `additional_bonus`, `kyoutaku_bonus`, `total` and
`yaku_level` where returned. For ron, `main` is the discarder payment before
honba; for tsumo, `main` is the dealer payment or each payment for a dealer winner,
and `additional` is the other payment. Bonus fields and `total` preserve the
backend's explicit counter/pool treatment. This is a calculated single-winner
payment breakdown, not a complete multi-winner tournament settlement ledger.

Success is conditional on the asserted context. It does not prove furiten,
private response history, win eligibility, correct flag truth, pao, all variants,
multi-winner deposit distribution or source redistribution rights.

## Enrichment

`enrich_scores` MUST complete supported replay of the entire record before
producing exact analyses. A later opaque event or unsupported extension MUST NOT
leave earlier exact results presented as successful enrichment of that record.
It MUST return a new record and preserve source events,
`source_result`, scores and deltas unchanged. For each supported win it constructs
a request from the causal frame immediately before that event: the self-draw hand
already contains the draw; a ron hand adds the winning discard; declared melds
are then included in the complete tile list. Player wind is derived from the
explicit dealer and seat; exposed indicators and counters come from that frame.
Flags come only from explicit `scoring_conditions`, actual ura from the win
payload. Missing context MUST remain a failed/incomplete analysis. Enrichment of
multiple winners in one hand is unsupported in this release: it MUST NOT calculate
independent payments that could each award the same deposit pool. Those committed
source wins can still be archived and replayed within the declared replay scope.

An appended scoring analysis has `type="scoring"`, `event_ref`, serialized
`input`, `score`, `conflicts`, `conflicts_checked=["han","fu"]`, and `provenance`
with recomputed kind, provider, rules and causal-replay input basis.
Successful known han/fu discrepancies against
source values appear in `conflicts`; source values MUST NOT be overwritten.
Analysis input can include privileged information and MUST NOT enter actor
observations. A replay error produces an explicit unsupported score analysis for
each recorded win, with replay-unavailable provenance and the safe error. It MUST
NOT be treated as successful enrichment of unsupported semantics. A record with
no win does not acquire an invented scoring result.

No model prediction or natural-language explanation becomes a factual scoring
result merely by being stored in `analyses`. Independent differential scoring and
external integration remain prerequisites for promoting this module to stable.
