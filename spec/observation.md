# Conservative player observation draft

Revision: `0.1.0-draft.1`.
Profile: `riichi4.conservative-player-view.v1`.
Status: **Experimental Draft**.

The BCP 14 conventions in [core.md](core.md) apply. This profile defines a causal
actor input, constructed from an accepted replay Frame after a committed event.
It deliberately provides a conservative subset of visible information. It does
not claim exact fidelity to every source platform's player view, legal actions,
furiten state, complete response history or training trajectory.

## Boundary and noninterference

For observer seat `p` and event boundary `t`, the observation MUST depend only on
the supported known rules, public history through `t`, and the observer's own
information through `t`. Future events MUST NOT be applied before projecting a
requested earlier boundary. Frames contain privileged archive state; callers
MUST NOT serialize a Frame as actor input or redact a record in place and assume
that it has become this profile.

If two supported worlds have identical public and own history through `t`, their
actor observations MUST be equal even when opponents' concealed tiles, future
events, source metadata, analyses or unexposed ura differ. Comparison includes
the safe history and revision. Actor encoding MUST exclude archive/global IDs,
private-state hashes and tracking metadata. An arbitrary hash of concealed state
does not make that state safe to expose.

The projector MUST construct a new object through an allowlist. Detached
observations and serialized dictionaries MUST NOT alias mutable Frame state.
Unsupported event semantics MUST stop replay before a view based on them can be
claimed valid. The projector is not an authentication or authorization boundary:
the local caller already has access to its input Frame.

## Output fields

`observe(frame, player)` returns the following allowlisted fields. `player` MUST
be an integer seat `0..3`; Boolean and out-of-range values MUST be rejected.
Knowledge wrappers follow [core.md](core.md).

| Field | Representation |
| --- | --- |
| `profile` | Exactly `riichi4.conservative-player-view.v1`. |
| `player` | Observer seat index. |
| `revision` | Nonnegative per-observer visible-history revision. |
| `history` | The most recent at most 128 safe visible-event entries through the current boundary, in order. |
| `history_limit` | Exactly `128`. |
| `history_scope` | Exactly `"recent-visible-events"`. |
| `hands` | Four wrappers: other seats are `hidden`; own hand is `missing` or `known` with a list of tile-slot wrappers. |
| `rivers` | Four lists of public discard objects with `actor`, wrapped `tile`, Boolean `tsumogiri`, Boolean `called`. |
| `melds` | Four lists of public meld objects under the closed-kan policy below. |
| `scores` | `known` with a four-integer vector, or `missing` when current balances cannot be established. |
| `riichi_sticks` | `known` with integer deposit count, or `missing`. It is a stick count, not a point value. |
| `indicators` | Tile-slot wrappers for publicly exposed dora indicators. |
| `phase` | Supported replay phase from [riichi4.md](riichi4.md). |
| `current_actor` | Known seat or `not_applicable` when no current actor exists. |
| `last_draw` | Known action object `{actor, tile}` with wrapped tile, or `not_applicable`. Another player's draw tile is `hidden`. |
| `last_discard` | Known action object `{actor, tile, tsumogiri}` with wrapped tile, or `not_applicable`. |
| `riichi_declared`, `riichi_accepted` | Four Boolean state flags; declaration and accepted deposit stay separate. |
| `round_wind`, `hand_number`, `dealer`, `honba` | Known values or `missing`. |

A source-unknown `?` inside the own hand MUST become a missing tile slot. Knowing
that thirteen slots were supplied does not make all thirteen tiles known. A whole
missing hand MUST remain `{"state":"missing"}`; internal unknown-slot counts
MUST NOT be exposed as fabricated hand contents.

When settlement omits current scores and deltas, last known starting balances
MUST NOT be presented as known current balances. Current score and pool knowledge
must follow the replay result, with prior source baselines remaining archive-only.
The next complete public hand start can establish new known balances.

`project(frame, player)` is the same current-state projection without `revision`
and the history/window fields. It does not supply a different information policy.

## Meld visibility

Public chi, pon, open kan and added kan preserve their allowed public actor,
target, called tile and exposed compositions with tile wrappers. A closed kan
MUST expose only `type="closed_kan"`, `actor`, wrapped normalized `kind`, and
`count=4`; its concealed red composition MUST NOT be exposed in the meld or its
history entry. Normalization maps `5mr` to `5m` and equivalents in other suits.

This policy is applied even to the closed-kan owner's public meld object. Their
own prior draws or hand information remain their own information; the policy
does not claim to erase knowledge already held by that observer. A specific mjai
or Mortal source may announce more closed-kan detail. Archive preservation of
that detail and conservative projection conformance are distinct, and MUST NOT
be described as exact source-observation equivalence.

## Safe history and revisions

History entries contain only the public event kind and approved public or own
fields, never `event_id`, `seq`, `hand_id`, names, source payloads, source scoring
results, free-form explanations, opaque reason text, analyses, extension payloads,
wall information or unexposed ura.

Supported start/end events contribute safe event markers. Hand starts may expose
public round/dealer/counters/scores and the indicator; they MUST NOT copy the
four starting hands. Draw events expose actor and an own known/missing or other
hidden tile. Discard/call/riichi/dora events expose their approved public facts.
Win/draw-end entries expose approved already-committed public participants,
winning tile and supplied public balance changes, without analyses or hidden
scoring context. A win later in the record MUST NOT appear in an earlier view.

History is a bounded recent window, not the full game trajectory. Current-hand
rivers, melds, own-hand information and public state summaries remain complete
within available replay information; the Record retains the full original event
array separately. The window MUST retain only the newest 128 approved entries
without exposing an extra private/global count. Older actor history is absent,
not reconstructed from an archive payload in this observation.

Revisions advance from that observer's safe visible stream even when older entries
leave the window. They MUST NOT be
copied from the archive sequence, a global private-message counter, a server
world-state revision or a wall index. In this finite profile each supported event
has a public occurrence marker, so different observers can have the same revision
count without learning one another's draw values. A future private-event extension
needs its own reviewed revision policy.

## Scope and verification

This profile supplies no full-game history trajectory, candidate action list,
exact action mask, decision ID,
private pass responses, complete temporary furiten, probabilities or feature
tensors. Downstream tools MUST NOT infer observed pass labels from the absence of
a committed call. Reconstructed actions, censored opportunities and observed
discard samples are distinct claims.

Required tests cover detached snapshots, own red/unknown slots, hidden hands and
draws, closed-kan red composition, source/analysis/identifier exclusion,
settlement missing-state preservation and invariance under hidden changes.
If future action masks or candidate lists are introduced, their order and contents
MUST satisfy the same noninterference boundary and be independently reviewed.
Passing these checks is a scoped information-flow result, not anonymity, full
Mahjong legality, absence of model bias or data-publication permission.
