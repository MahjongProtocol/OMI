# Compatibility and implemented scope

SDK `0.3.0b1` supports native `0.2.0-draft.1` and legacy
`0.1.0-draft.1` by exact dispatch. The native wire is the current experimental draft.
See [migration](migration.md) and [verification](verification.md).

| Operation | Supported scope | Limits |
| --- | --- | --- |
| Archive | JSON and manifest/event/analysis JSONL, bundled Draft 2020-12 schemas, source and embedded rules | 16 MiB per file, 1 MiB per JSONL line, depth 64 |
| Archive-only check | Native identity, ordering, extensions and analysis links across families | Preserves unsupported payloads without validating their game semantics |
| References | Identities, sequence, seat vectors, analysis anchors, trusted module payloads and inventories | Unknown semantics remain archival only |
| Replay | Legacy riichi4 preset, native three- and four-player riichi. Revision 2 adds plain inventories, robbery of an upgrade or North extraction and explicit indicator timing. Distinct draw and hand discards, checked deposits and known per-seat balance continuity | No complete referee, wall, furiten, claim priority or ending policy |
| Optional audits | `audit_copies` for physical evidence and `audit_shapes` for declaration waits and wins | Require sufficient source facts. No yaku or live-wait proof |
| Actor inputs | Legacy four-seat v1, native four-seat v2 and three-seat v1. Trusted native public rules, 128-entry snapshots and full per-seat visible stream | No hidden hands, unrevealed ura, source IDs or analyses. No guarantee of exact platform visibility |
| Scoring | Optional `mahjong==2.0.0`, supported four-player profiles, declared policies, award and fu evidence. Native opt-in condition derivation and independent values for simultaneous winners | The separate ordinary ron ledger requires explicit no-liability rules. No point liability or three-player scoring |
| Learning | Checked discards, exact offers, prediction v1 and objective-conditioned v2, next-action forecasts, same-seat transitions and sharded JSONL. See [contract](../spec/v0.2/learning.md) | No inferred passes, generated masks, platform settlement, automatic split or recovery of missing prompts |
| Exchange | CLI, SDK, named mjai import/export, legacy migration and separate Node reader for native archives, rule snapshots and awards | Offline. No independent game engine or external adoption claim |
| Riichi sessions | One-seat Python and local JSONL requests, retries, explicit resolution and RiichiEnv 0.4.12 legal-action binding | Trusted host supplies moves and actual outcomes. No online access or transport recovery |
| Objectives | Direct rank and point values, shared ties, declared half-chip transfers, conditional estimates | No implied platform formula or automatic seat-liability inference |

## Source dialects

| Identifier | Source reference | Import/export common scope |
| --- | --- | --- |
| `mjai-original-v1` | [gimite/mjai `312c0c6`](https://github.com/gimite/mjai/tree/312c0c6f8446ca69ecc58e246840bffdad656541) | Named committed events, explicit initial scores or exact prior-balance derivation, source `yakus`/`fan`/`fu`, `uradora_markers` |
| `mortal-event-v1` | [Mortal `0cff2b5`](https://github.com/Equim-chan/Mortal/blob/0cff2b52982be5b1163aa9a62fb01f03ce91e0d2/libriichi/src/mjai/event.rs) | Named committed events, source `deltas`, `ura_markers`, explicit-null missing handling; scoring extras stay opaque |
| `riichilab-log-v1` | [RiichiLab event vocabulary](https://riichi.dev/docs/protocol) and [RiichiEnv 0.4.12](https://github.com/smly/RiichiEnv/releases/tag/v0.4.12) | Native three- and four-seat log subset, including `kita`. No decoding of network messages. |

These identifiers describe OMI adapter profiles. The original and Mortal
dialects require four players. Use [revision 2](../spec/v0.2/rules.md#record-module-omiriichirecord2)
for recorded upgrade or North claims. Missing starting hands
block export. Physical tile IDs and analyses require explicit consent to drop.
The caller supplies the matching rule snapshot separately.

- Ordinary source `fan` is mapped only when semantically appropriate. Original
  `fan>=100` is a yakuman sentinel, not ordinary 100-han scoring. The raw value
  stays archived; ordinary han is not applicable. Exact multi/double-yakuman
  reconstruction from every old importer is not guaranteed.
- Missing original `start_kyoku.scores` becomes an opaque initialization unless
  a complete balance is deterministically derivable. Initial 25000 is not guessed.
- `kakan.consumed` identifies the old pon, while only `pai` is newly consumed.
  Multiple `hora` events remain separate committed results before `end_kyoku`.
- All unknown source fields are reported and preserved when source preservation
  is enabled. Opaque preservation is not semantic interpretation. Unknown events
  prevent execution; source scoring fields do not become trusted derived results.
- Export regenerates known fields from current OMI semantics. Unknown semantic
  fields after edits or cross-dialect conversion conservatively block unless loss
  is allowed. OMI analyses/extensions and unavailable dialect fields are reported.
- Partial participant names and participant `id`/`source` metadata that cannot be
  expressed by the target also block by default; consent identifies each dropped
  field. Raw source names never undo an explicit participant edit.
- Same-dialect synthetic event round trips prove the demonstrated common scope,
  not all records, exact bytes, all legal games or complete platform compatibility.

## Intentional rejection and incomplete cases

Unknown format/profile/settings/extensions, including self-described noncritical
annotations, do not execute. Missing settlement balances invalidate current
scores/pool rather than preserve stale known values. Closed-kan robbery is unsupported. Revision 1 also refuses
robbed upgrades and North extractions. A standalone hand calculation
is a separate operation. Full game completion is not inferred from EOF.

Only original synthetic fixtures are distributed. MCR, EMA/WRC tournament profiles,
other regional Mahjong, online platforms, MCP/A2A, other complete
language SDKs and strong AI models remain unimplemented. The optional simulator adapter has a local executable example.
Independent external implementations and adoption evidence remain pending.
