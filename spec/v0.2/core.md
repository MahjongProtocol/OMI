# OMI native record core

Revision: `0.2.0-draft.1`. Status: **Experimental Draft**.

This revision defines an offline archive envelope and separately identified
semantic modules. It does not establish an accredited standard, an implemented
referee for every Mahjong family, or third-party adoption. English text is
normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD,
SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY, and OPTIONAL have the meanings in
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119.html) and
[RFC 8174](https://www.rfc-editor.org/rfc/rfc8174.html) only when capitalized.
This convention applies to all documents in this directory.

The [native schema](../../schemas/0.2.0-draft.1/record.schema.json) constrains the
envelope. [Rules](rules.md), [catalogs](catalog.md), [scoring](scoring.md), [observations](observation.md) and
[learning evidence](learning.md) define their respective semantics. An inconsistency
between a schema, specification and implementation MUST be reported; an
implementation defect MUST NOT silently redefine the contract. The normative texts and
versioned registries define the contract.

## Version and archive envelope

A native record has these fields; the root object is closed:

| Field | Meaning |
| --- | --- |
| `format` | Exactly `"omi"`. |
| `format_version` | Exactly `"0.2.0-draft.1"`. |
| `record_id` | Nonempty archive identifier, not actor-visible identity. |
| `rules` | A complete embedded `RuleProfile` snapshot as defined in [rules.md](rules.md). |
| `participants` | Participant objects with integer seats and optional archive identity/source metadata. |
| `events` | Ordered committed-event array, possibly an incomplete prefix. |
| `source` | Opaque source/provenance JSON object. |
| `profiles` | Unique nonempty conformance-profile strings, including `core.record`. |
| `extensions` | Extension envelopes; an empty array means none are declared. |
| `analyses` | Independent derived-analysis objects; an empty array means none are stored. |

The core MUST NOT hardcode four seats, riichi tiles, han or fu. Generic archive
shape acceptance does not authorize execution of an unknown family. Known
record-module validation owns event payloads, inventory and participant counts.
Within a record, participant seats MUST be unique and contiguous from zero, and
their count MUST equal `rules.players`. Boolean values MUST NOT serve as seats.
The recognized record-profile declarations are `core.record`, `riichi4.record`
and `riichi3.record`; the latter two require their corresponding player count.
Unknown conformance-profile strings remain archival and MUST NOT imply execution.

An event envelope has exactly `event_id`, `seq`, `type`, `data`, and OPTIONAL
opaque `source`. IDs MUST be unique within the event array. `seq` MUST equal its
zero-based array index. Hand identifiers MUST be unique within the record;
analysis `event_ref`, when present, MUST resolve to an event. Object categories
MUST NOT be conflated merely because identifiers have the same spelling.

Unknown event payloads, rule families, module slots or references MAY be
preserved in a structurally valid archive. They MUST NOT be guessed into known
transitions. The implementation MUST explicitly refuse an operation whose
semantics or dependencies it cannot resolve. Archival acceptance MUST NOT be
reported as replay, scoring or observation conformance. Unknown semantic
extensions MUST stop execution even when labelled optional or noncritical by
their source. `source` and `analyses` MUST NOT supply executable defaults.

## Archive-only operation

`validate_archive` or `omi validate FILE --archive-only` checks the native
envelope and common identity invariants. It MUST require `core.record`,
contiguous participant seats, unique event IDs, zero-based event order,
resolvable analysis event references, unique string analysis IDs when
present and unique (extension ID, version) pairs. Known riichi record
declarations MUST agree with seat count. A known built-in rule ID and
revision MUST NOT be rebound to different semantics. The reader MUST NOT
substitute a nearby revision.

Unrecognized profiles, families, payloads and extensions MUST be preserved.
Their internal references, hand IDs, inventory, game progression, scoring
and visibility remain unchecked. Success grants archive interchange only.
Semantic operations MUST still refuse unsupported dependencies.
This check does not migrate the legacy wire.

## Knowledge and numeric values

Knowledge wrappers have exactly one of these shapes:

```json
{"state":"known","value":0}
{"state":"hidden"}
{"state":"missing"}
{"state":"not_applicable"}
```

`known` requires a value and a stated basis in the applicable context. Known zero
and known empty collections are values. `hidden` means withheld from the
observer; `missing` means the available source cannot establish a value;
`not_applicable` means the measure is undefined for this context. The last three
forms MUST NOT contain a value. Implementations MUST NOT merge these states into
zero, false, empty or `null`. A source tile `?` becomes missing knowledge in an
actor view and MUST NOT become an executable scoring tile.

Integer quantities MUST be within `[-9007199254740991,9007199254740991]`; Boolean
values MUST NOT be accepted as integers. Native readers normalize mathematically
integral JSON numbers in known semantic integer fields to integer representation
before execution, including declared integer parameters, counts and seats.
Nonintegral or unsafe quantities MUST fail. This normalization MUST NOT rewrite
opaque source payloads, provenance or unknown metadata. The legacy wire retains
its original stricter runtime type behavior. Exact game-point balances and
counters use integers. Units for derived values are declared separately in
[catalog.md](catalog.md).

## Local JSON and JSONL bindings

Readers MUST dispatch by the exact `format_version`. They MUST NOT guess an
unknown version, fetch a remote schema, or silently migrate a legacy record.
JSON serializes one complete record. JSONL starts with
`{"type":"manifest","record":...}` containing the root without `events` and
`analyses`, followed by `{"type":"event","event":...}` and
`{"type":"analysis","analysis":...}` lines. Both bindings MUST round trip the
same logical record and preserve the selected wire revision.

Readers and writers MUST reject duplicate keys, invalid UTF-8, BOM-prefixed
input, nonfinite numbers, unpaired surrogates and trailing data. References in
data MUST NOT trigger URL, attachment or executable-code loading. The local
reference toolkit imposes explicit file, line, nesting and output budgets;
passing those budgets is not a resource-isolation guarantee. See
[SECURITY.md](../../SECURITY.md) for the required boundaries.

Semantic JSON preservation does not preserve source whitespace, key order or
bytes. Original source bytes, if required, remain a separate artifact. A raw-byte
SHA-256 is an artifact integrity assertion, not a canonical semantic record hash.

## Legacy migration and source facts

The legacy `0.1.0-draft.1` contract remains in the parent specification directory.
Its `RuleSet`, native award identifiers and historical analyses MUST NOT be
silently rewritten as native v0.2 results. SDK `Record` and `NativeRecord` denote
the two wire contracts; package versions are separate from wire revisions.

Migration MUST be explicit, return a conversion report, and preserve events,
event source, source assertions, balances and previous analyses unchanged. The
report MUST retain the original rule snapshot/revision and identify the exact
semantic mapping. Only a reviewed meaning-preserving mapping is permitted;
selecting another profile to change rules is not migration. An unsupported legacy
snapshot MUST fail rather than select the closest native preset. Migrating an
already native record is a detached identity copy.

The reviewed legacy mapping aligns declared integration-rule parameters; it does
not establish equivalence between legacy provider candidate selection and the
native highest-base-points algorithm. Historical derived analyses retain their
original algorithms and native meaning. A new computation needs new input,
versioned result and provenance even when migrated declared parameters match.

Derived normalization or recomputation MUST remain a separate analysis with its
input basis and versions. It MUST NOT overwrite a source award, settlement or
missing state. Original provider IDs remain native provenance, not canonical
award identities. Analyses can contain privileged information and MUST NOT enter
actor input through the archive envelope.

## Scoped conformance

Conformance declarations MUST identify wire revision, operation, semantic module
revisions, inventories, implementation and evidence. The levels are distinct:

- Schema checks archive shape and the local binding.
- Archive checks common identities and references without executing modules.
- References check identity/order and supported record-module payload constraints.
- Replay checks the declared implemented transition scope.
- Hand value checks a supported complete asserted hand context.
- Settlement checks the declared payment allocation scope.
- Observation checks a declared causal information-flow projection.
- Optional [copy and shape audits](rules.md) check recorded physical identity
  and structural waits or winning shapes separately.
- [Learning evidence](learning.md) checks the selected optional analysis type
  when its reader is invoked. Generic archive validation does not certify it.

No level alone proves full game legality, win eligibility, private response
history, anonymity, source rights, rulebook certification or independent adoption.
An independent reader that checks headers, rule snapshots and catalog identity
demonstrates only those exchange operations; it is not an independent scorer or
referee. Promotion to stable remains subject to [GOVERNANCE.md](../../GOVERNANCE.md).
