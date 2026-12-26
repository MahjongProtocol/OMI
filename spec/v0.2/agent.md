# Riichi agent exchange

**Profile `riichi.local-agent.v1` · Experimental**
The [core conventions](core.md) apply. This local binding is for a trusted
host that already has a rules engine. Neither a network connection nor a
specific neural network is required.

## Roles

The host owns the archive, engine and request tickets. The rules engine
supplies the current seat's complete offered actions and determines which
responses take effect. A policy receives just the `input` member of a
request and returns one zero-based index. The host MUST isolate agents
from other players' prompts, responses, model estimates and privileged
state. An in-process library does not enforce process isolation.

Each session belongs to a single game, single seat, resolved rule snapshot
and optional [objective](objectives.md). Create separate sessions for
simultaneous responders. Keep submissions private until the engine resolves
the window. Never feed one player's submission to the others as an event.

## Local JSONL binding

`omi agent --rules FILE --player SEAT` uses stdin and stdout. Supply an
optional `--objective` preset or file. Each line contains one strict UTF-8
JSON object of at most 1 MiB excluding LF. Operations are sequential. Each
successful request returns one line, flushed before the next input.
On error the CLI emits a diagnostic on stderr and exits nonzero. EOF closes
the stream and carries no game or response semantics.

| Operation | Fields besides `op` | Result |
| --- | --- | --- |
| `feed` | `events`, a contiguous array of native events from sequence zero onward | `{"ok":true}` |
| `feed_mjai` | `events`, a delta of [supported log objects](rules.md#riichilab-log-binding) | `{"ok":true}` |
| `request` | `candidates`, 1 to 256 distinct [actions](learning.md#optional-decision-evidence) for this seat | `request_id` and `input` |
| `prediction` | `request_id`, `estimate` in the offered order | `analysis`, an objective-conditioned prediction |
| `submit` | `request_id`, `index` | `proposal`, the chosen structured action |
| `evidence` | `request_id`, `basis` and `resolution` provided by the host | `analysis`, a decision assertion for the offline archive |

All objects above are closed. Choose one feed binding per session.
Native batches require unique IDs, original absolute sequence numbers and
no repeated hand starts. MJAI batches must be new events with complete
initial score vectors. Their IDs are based on the local input sequence.
A host using filtered streams MUST rebind the boundary to the correct
archive event before merging evidence. A visible revision alone is never
a global identifier.

Updates are atomic. A successfully applied nonempty batch expires any
open request. SDK callers can retry a rejected batch on the unchanged
session. A submitted proposal does not advance replay. Once the host knows
the resolution, it can save the analysis, feed the actual committed events
and later check all assertions against the complete archive with
`audit_learning`. A mere acknowledgement is insufficient evidence of a
committed action.

The optional `prediction` operation requires a session objective. An
`estimate` contains `model_ref`, `perspective`, `metric`, `scale` and
one integer in `amounts` for each action in **the returned candidate
order**. Only action values include `unit` and `horizon`. The host binds
the values to the ticket's actions, seat, boundary and objective and
returns a [revision 2 prediction](learning.md#model-predictions). Save the
corresponding decision evidence as well. Predictions have no effect on
the table, the submitted action or future policy inputs.

## Actor input

| Field | Meaning |
| --- | --- |
| `observation` | [Conservative seat snapshot](observation.md) before the choice. |
| `new_events` | Ordered visible stream entries since the previous distinct prompt for this seat. The first prompt starts at revision 1. |
| `candidates` | Checked actions, sorted by ascending compact JSON with keys sorted recursively. Action keys and symbols are ASCII. |
| `remaining_draws` | Initial inventory size minus 14 dead-wall tiles, 13 per player and all committed draws in this hand, including replacements. |
| `objective` | A validated objective parameter snapshot, or a missing wrapper. |

The request ticket MUST stay outside this input. Candidate order MUST
be independent of the answer and of any teacher's ranking. The host MUST
supply actual offers from the current engine, never a list reconstructed
from the winning action. The SDK checks structure, compatibility and known
holdings. It does not independently generate legal actions or prove that a
supplied set is complete.

An identical request at an unchanged boundary returns the existing ticket.
A changed set conflicts. An identical submission is idempotent while
the request is active. A different selection conflicts. A ticket from
another session or revision is stale. A resolved timeout cannot later
become a submission. The binding does not promise persistence across
process restarts, network retries or failures of a host.

## Simulator integration

The optional adapter accepts a RiichiEnv 0.4.12 observation for the session
seat. It consumes `new_events()` once and maps `legal_actions()` to structured
actions. Exact physical handles are retained by the host. Compare physical
tile IDs to distinguish a drawn copy from a held copy. Coalesce duplicate
handles only when they describe the same semantic action. The initial
dealer display override must match the rule profile. A raw tile-only
message cannot establish either a complete candidate set or a voluntary
origin choice.

See the [SDK guide](../../docs/riichi-sdk.md). Online platform access,
authentication, transport recovery and live action execution are outside
this profile.
