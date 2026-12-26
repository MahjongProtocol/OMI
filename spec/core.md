# OMI core record draft

Revision: `0.1.0-draft.1`. Status: **Experimental Draft**.
This revision describes a local interchange record and bounded reference toolkit.
It is not an accredited or globally adopted standard. Only declared implemented
modules may claim conformance.

Uppercase normative requirement terms in these drafts use the BCP 14 meanings
set by [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119.html) and clarified by
[RFC 8174](https://www.rfc-editor.org/rfc/rfc8174.html). Lowercase prose has its
ordinary meaning. This convention applies to the sibling draft specifications.
The English specification is normative. The bundled [record schema](../schemas/0.1.0-draft.1/record.schema.json)
defines structural constraints; this text defines processing and safety semantics.
An inconsistency MUST be reported as an erratum, not silently resolved by treating
a reference-implementation bug as normative behavior.

## Record structure

The root is a closed JSON object with all the following fields:

| Field | Meaning |
| --- | --- |
| `format` | Exactly `"omi"`. |
| `format_version` | Exactly `"0.1.0-draft.1"`. No implicit revision fallback. |
| `record_id` | Nonempty opaque text, at most 256 characters; archive identity, not actor input. |
| `rules` | Embedded complete `RuleSet` object for this draft. No remote rule lookup. |
| `participants` | Participant objects; `seat` required, `id`, `name`, `source` optional. Names/source are archive metadata. |
| `events` | Ordered committed-event array, possibly an incomplete prefix. |
| `source` | JSON source/provenance metadata; opaque to game execution. |
| `profiles` | Unique nonempty profile-ID list; reference validation requires `core.record`. |
| `extensions` | Extension envelope array, empty when no extension is present. |
| `analyses` | Independent derived-analysis objects, empty when none are present. |

`RuleSet` is a closed object containing nonempty text `id`, `version`, `family`,
`tile_set`, integer `players`, and JSON-object `scoring`. Schema-valid metadata
does not establish rule execution support. The generic archive shape permits a
positive safe-integer player count and nonnegative safe-integer seats. Reference
checks require that the participant count equals `players` and seats are unique
and contiguous from zero. The `riichi4.record` profile and riichi event semantics
require exactly four participants at seats `0`, `1`, `2`, `3`; executable replay
and scoring remain limited to the exact four-player preset. Generic metadata
support is not non-riichi execution or a promise that every future family can fit
without a schema revision.

The supported record profile IDs are `core.record` and `riichi4.record`.
`riichi4.record` requires family `riichi`, four players and tile set `riichi-136`.
Unknown profiles MUST NOT be interpreted as a supported profile.
The generic `core.record` archive may contain common `start_game`/`end_game`
lifecycle markers and opaque source events. Using any other supported riichi
payload requires four-player `riichi-136` rules even when the profile list omits
`riichi4.record`; omitting a declaration MUST NOT bypass that reference constraint.

Each event has `event_id`, `seq`, `type`, `data`, and OPTIONAL opaque `source`.
Event IDs MUST be unique within a record. `seq` MUST equal the zero-based array
index, with no gaps or duplicates. `start_hand.data.hand_id` MUST be unique within
a record. IDs of different object categories MUST NOT be treated as interchangeable.
Analysis `event_ref`, when supplied, MUST refer to a present event. Unknown source
events MUST use the archive-only `opaque` envelope; they MUST NOT be guessed into
a supported transition. Event payloads are defined by [riichi4.md](riichi4.md).

`source` and `analyses` MAY preserve bounded arbitrary JSON but MUST NOT alter
rule defaults or transitions. Archiving source fields is semantic JSON
preservation, not a promise to preserve original key order, whitespace or bytes.
Original bytes, if required, remain a separate source artifact.

## Knowledge states

Fields that use knowledge wrappers MUST have exactly one of these shapes:

```json
{"state":"known","value":0}
{"state":"hidden"}
{"state":"missing"}
{"state":"not_applicable"}
```

`known` means information has a stated basis in the applicable context and MUST
include a value of the field's required type. Zero and an explicitly known empty
collection are values. The other states MUST NOT contain a value or extra keys.
`hidden` means an observer is not allowed to learn a value. `missing` means the
available source cannot provide it. `not_applicable` means the field is undefined
for that context. They MUST NOT be merged into zero, false, empty or `null`.

The `?` source tile is a compact record-level unknown marker. Player projection
maps it to missing knowledge, and complete scoring MUST NOT treat it as a tile.
Wrapper use is field-specific: ordinary known scores need not be redundantly
wrapped. Source `win.source_result`, when present, requires wrapped `han`, `fu`
and `yaku`. Derived scoring results use their own
[knowledge contract](scoring.md).

## JSON and file bindings

Readers and writers MUST reject duplicate object keys, invalid UTF-8, BOM-prefixed
input, nonfinite numbers, unpaired Unicode surrogates and trailing data. Integers
MUST remain in `[-9007199254740991, 9007199254740991]`. Integer fields MUST NOT
accept Boolean values. Draft 2020-12's structural integer test is mathematical,
so `1.0` can satisfy an integer schema. Generic reference comparisons treat
mathematically equal integral numeric values as the same count/seat. Current replay and
scoring APIs require native integer representation for their counters and seats,
and exact supported rules also compare value types. Thus a structurally valid
`1.0` can still fail the runtime layer; schema acceptance MUST NOT be advertised
as runtime conformance. Finite JSON numbers MAY occur in opaque metadata; exact
point counters use integers. Core equality does not depend on object member order
or display translations. The interchange baseline follows
[RFC 8259](https://www.rfc-editor.org/rfc/rfc8259.html) with these stricter limits.

The local reference reader limits files to 16 MiB, individual JSONL lines to
1 MiB and JSON nesting to 64. Exceeding a limit MUST produce an explicit error.
These are implementation limits; a future streaming binding may document different
limits without pretending this implementation accepts larger files.
CLI serialized output and local record output also have a 16 MiB budget and MUST
fail explicitly when exceeded. This is not an unlimited dataset or streaming
throughput claim.

The JSON binding contains one root record. The JSONL binding consists of closed
envelopes, one per nonempty line:

1. Exactly one first-line `{"type":"manifest","record":...}`. The `record`
   contains root fields except `events` and `analyses`.
2. Zero or more `{"type":"event","event":...}` lines in event-array order.
3. Zero or more `{"type":"analysis","analysis":...}` lines in analysis-array
   order. An event MUST NOT follow the first analysis.

Blank lines, duplicate manifests and extra envelope fields MUST be rejected.
Both bindings MUST reconstruct the same logical record. Schema, rule and
attachment identifiers MUST NOT cause network access, file traversal, plugin
installation or code execution merely because a record is opened.

SHA-256 digests provided by this release identify raw source artifact bytes only.
Implementations MUST label that scope. This draft does not specify JCS,
canonical-JSON identity, signatures or semantic hashing; default JSON sorting MUST
NOT be advertised as RFC 8785 conformance.

## Extensions and unsupported content

An extension envelope has exactly `id`, `version`, `scope`, `critical`, `data`.
`scope` is `semantic` or `annotation`; `critical` is Boolean; `data` is a bounded
JSON object. ID/revision pairs MUST be unique within a record. These input labels
do not establish trustworthy semantic or visibility classifications.

The current reference release has no supported executable extension registry.
Archive readers MAY preserve structurally valid extension envelopes. Replay,
player projection through replay, scoring enrichment and other record execution
MUST refuse an unsupported extension even when it declares `critical=false` or
`scope="annotation"`. Player observations MUST NOT contain extension payloads.
A future registered extension requires a reviewed specification, immutable revision,
local schema, operation requirements, visibility policy and tests.

An unknown rule setting, unsupported profile or `opaque` event MUST NOT be
silently ignored during execution. A usable prefix MAY be exposed only through an
operation that explicitly reports the stopped boundary; it MUST NOT be presented
as a fully replayed record. The current replay generator yields accepted frames
before an error, then raises; callers requiring whole-record validation MUST
consume it completely before claiming success.

## Validation and conformance

The reference layers are `schema`, `references` and `replay`. Requesting a higher
layer also requests its prerequisites. A report lists the levels attempted and
their issues; `valid=true` means no error in those checks, not proof that all other
layers passed. An unsupported replay layer MUST NOT be recorded as passed.

- `schema`: JSON value restrictions and closed structural shape.
- `references`: profile compatibility, participant seats, identities and event
  sequence/reference integrity.
- `replay`: only implemented transitions and consistency checks under supported
  settings; see [riichi4.md](riichi4.md).

No layer provides complete game-law validation, legal action generation, source
redistribution rights or anonymity. Errors use `code`, `message`, `path`,
`severity`, and OPTIONAL `event_ref`; paths identify safe locations, and diagnostic
messages MUST NOT disclose concealed data. Warnings MUST NOT be represented as
evidence that an unchecked layer succeeded.

A conformance report MUST identify format revision, implemented module, rule
profile, test-suite revision, implementation revision and known limitations. A
local test result is not external adoption or independent implementation evidence.
