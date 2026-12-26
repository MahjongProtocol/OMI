# Native conservative actor observations

Revision: `0.2.0-draft.1`. Status: **Experimental Draft**.
Profiles: `riichi4.conservative-player-view.v2` and
`riichi3.conservative-player-view.v1`.
The BCP 14 conventions in [core.md](core.md) apply.

## Causal boundary

An observation is constructed from a supported replay frame after a committed
event. It MUST depend only on trusted public rule semantics, public history and
that observer's own information through the requested boundary. A separate
whole-record validation pass MAY block release of all views. The projection
pass MUST NOT apply future events to the frame used for an earlier view.
A frame contains privileged archive state and MUST NOT serve as actor input.

If two worlds have identical supported semantics and public/own history, their
actor observations MUST be equal despite different concealed hands, future
events, source identities, descriptive rule-profile names, provenance, labels,
native results, analyses or unexposed ura. The projector MUST build a detached
object from an allowlist. Unknown semantic events/extensions MUST stop replay
before their output can be claimed valid.

This is an information-flow boundary, not authentication, authorization,
anonymization, a complete source-platform player view or a legal-action mask.

## Native fields and legacy isolation

Native observations add explicit `players` and trusted `public_rules`
to the conservative state/history vocabulary. Four-player native output uses
`riichi4.conservative-player-view.v2`; three-player output uses
`riichi3.conservative-player-view.v1`. Legacy wire continues to use its existing
four-player v1 shape; it MUST NOT be silently relabelled or receive native fields.

All seat vectors use exactly `players` entries, and observer seats MUST be
integer `0..players-1`. No fourth seat may be fabricated for a three-player view.
The approved state vocabulary is own/hidden hands, public rivers and melds,
known/missing balances and deposit count, exposed indicators, phase/current
actor, last draw/discard, riichi declaration/acceptance, round/dealer/counters,
and the declared public extraction vectors for three players.

`public_rules` is the output of trusted `public_rule_context(profile)` resolution
and MUST contain only approved family, player count, inventory reference and
module reference/parameter snapshots.
It MUST NOT copy the caller's profile identity, provenance, labels, source or
unknown fields. Renaming an equivalent resolved profile MUST leave actor input
identical. Resolved public policy differences, including double-wind pair fu,
open tanyao and kiriage, MUST remain distinguishable when their module is
declared. Absent modules MUST stay absent.

An opponent's concealed hand is hidden. A source-unknown own tile slot is missing;
a wholly unavailable own hand is missing rather than a fabricated tile list.
Another player's drawn tile is hidden. Source settlement omissions MUST preserve
missing current balances; old starting scores MUST NOT be reused as known current
balances. The deposit value is a stick count, not a game-point value.

A public discard MUST retain both its face and the recorded `tsumogiri`
Boolean in history, river and last discard. Two identical faces can have
different origins. The discard and its origin MUST NOT appear before the action.
Source copy IDs MUST NOT appear at any point.

## Public melds and North extraction

Exposed chi/pon/open-kan/added-kan preserve approved public fields with tile
wrappers. Closed-kan public output contains only type, actor, normalized kind
and count four. Its concealed red composition MUST NOT appear in a meld or safe
history, including the owner's public meld object. This does not erase the
owner's knowledge from their own earlier hand/draw stream.

Native three-player North extractions are publicly represented separately from
melds and rivers. Safe nuki history contains only the supported event marker,
actor and a known North tile wrapper. The extracting player's replacement draw follows ordinary
draw visibility; another observer MUST NOT learn that tile. An extraction does
not establish a derived bonus amount, three-player payment policy or successful
robbed-nuki resolution. A revision-2 interruption retains the proposal in
visible history while the current state removes the uncompleted extraction.

## Safe history and revisions

History retains the newest at most 128 approved visible entries in order,
with `history_limit=128` and `history_scope="recent-visible-events"`. Revisions
advance from each observer's safe visible stream and MUST NOT copy archive
`seq`, global event IDs, private-message counters, wall indices or hidden-state
hashes. Older events remain in the archive but MUST NOT be reconstructed from
privileged fields in a bounded observation.

Safe entries contain supported event kind and approved public/own facts only.
They MUST exclude event/record/hand IDs, participant names, source payloads,
opaque free text, native scoring results, outcome labels, analyses, unknown
extensions, concealed opponent tiles, wall contents and unexposed ura. Public
hand starts MUST NOT copy the complete starting hands. A later win MUST NOT
appear in an earlier view. Detached output MUST NOT alias mutable frame state.

`project` supplies the same current-state information policy without revision
and history/window fields. It does not authorize a wider view.

## Per-seat event stream

`iter_visible_events(record, player)` provides the full sequence of approved
entries in the supplied record. It MUST check the seat and preflight the entire
record before emitting the first row. A failed suffix blocks the stream.
Successful validation does not establish that a game ended.

Each detached row contains `revision` and `event`. The revision starts at 1
and advances once per visible entry, including across hand boundaries.
`event` MUST equal the newest safe history entry at that revision.
Only the following event types have extra fields at the top level of the row.

| Event | Extra field | Value |
| --- | --- | --- |
| `start_game` | `context` | `project(frame, player)` with the applicable native or legacy profile. |
| `start_hand` | `own_hand` | The observer's hand wrapper at hand start, including missing knowledge. |

The latest 128 event entries through a boundary MUST match its snapshot
history. For a [decision](learning.md), consumers MUST use only rows through
the actor's pre-action revision. The committed action, later responses and
settlement belong to later revisions. This stream does not recover unrecorded
private prompts or responses.

## Claims and verification

The profiles do not provide complete trajectories, candidate actions, exact
action masks, decision IDs, censored opportunities, temporary furiten, private
pass responses, probabilities or feature tensors. Absence of a committed call
MUST NOT become an observed pass label. Source preservation and conservative
observation conformance are distinct from exact platform-view equivalence.

Verification MUST cover player-count vectors, own unknown/red slots, concealed
draws, closed-kan red composition, public nuki and hidden replacement draws,
descriptive-profile/label/provenance invariance, source/analysis exclusion,
missing settlement state, bounded histories and detached snapshots. Passing
these checks does not establish full Mahjong legality or safe publication rights.
