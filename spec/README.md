# OMI specification index

**OMI 0.3 · Riichi edition**

Archive wire `0.2.0-draft.1` · Record modules 1 and 2 · Python SDK `0.3.0b1`
Experimental draft · [Apache-2.0](../LICENSE)

OMI lets a reader handle an archive before it knows how to play the game.
A client can adopt the archive alone, a rules module, a seat projection or
the offline learning profiles. Claim support for each operation separately.

## Implement a reader

1. Parse a local JSON or JSONL file under the [core contract](v0.2/core.md).
   Reject duplicate keys, malformed Unicode, unsafe numbers and unknown
   wire revisions. Select the schema by exact version.
2. Validate the [envelope](../schemas/0.2.0-draft.1/record.schema.json).
   Check the seat set, unique IDs, event order and cross-references.
   Keep unfamiliar payloads intact. No module lookup is needed for transport.
3. For execution, resolve the declared family, inventory, modules, revisions
   and parameters against local definitions. Refuse unknown semantics.
4. Run the [interchange cases](../conformance/README.md). Report the wire
   revision, operation, supported modules, failures and skipped cases.

## Native contracts

| Document | Responsibility |
| --- | --- |
| [Core](v0.2/core.md) | Envelope, identifiers, knowledge states, ordering and archive bindings |
| [Rule profiles](v0.2/rules.md) | Module dependencies, inventories, riichi transitions and optional audits |
| [Observation](v0.2/observation.md) | Public semantics, own tiles, visible history and revision boundaries |
| [Catalogs](v0.2/catalog.md) | Award identity, definition references, language-independent codes and units |
| [Scoring](v0.2/scoring.md) | Explicit contexts, derivation assumptions, fu traces and payments |
| [Agent exchange](v0.2/agent.md) | Per-seat deltas, canonical options, request lifetimes and local JSONL |
| [Objectives](v0.2/objectives.md) | Placement, point and chip accounting, including ordinary multi-ron |
| [Learning](v0.2/learning.md) | Decisions, outcomes, model predictions and recorded transitions |

[JSON Schemas](../schemas/0.2.0-draft.1) define shape. [Registry data](../registry)
supplies the versioned inventory, module examples and semantic catalogs.
Use the normative English text for behavior that a schema cannot express.
A conflict between the text and an implementation warrants an erratum.

## Compatibility

The reference SDK `0.3.0b1` also reads the earlier local wire
`0.1.0-draft.1`. Its [core](core.md), [riichi events](riichi4.md),
[observations](observation.md) and [scoring](scoring.md) remain available
for import and explicit migration. New integrations should use the native
wire. A package version, wire revision, profile revision and catalog
revision are independent.

See the [Riichi edition proposal](../docs/rfcs/riichi-edition.md), [compatibility](../docs/compatibility.md), [migration](../docs/migration.md)
and [governance](../GOVERNANCE.md).
