from pathlib import Path

import pytest

from omi.io import read_record, write_record
from omi.migration import migrate_record
from omi.rules import RuleProfile
from omi.types import CURRENT_FORMAT_VERSION, Event, NativeRecord, OMIError, Record, RuleSet


def legacy() -> Record:
    return Record(
        "source-kept",
        RuleSet.default(),
        [{"seat": i} for i in range(4)],
        [Event("e0", 0, "start_game", {}, source={"names": ["private"]})],
        {"kind": "synthetic", "assertion": "retained"},
        analyses=[{"id": "old", "provider": "mahjong-python:2.0.0", "value": 0}],
    )


def test_migration_preserves_source_native_evidence_and_original_snapshot() -> None:
    original = legacy()
    before = original.to_dict()
    migrated = migrate_record(original)
    assert isinstance(migrated.record, NativeRecord)
    assert migrated.record.to_dict()["format_version"] == CURRENT_FORMAT_VERSION
    assert migrated.record.events[0].to_dict() == before["events"][0]
    assert migrated.record.source == before["source"]
    assert migrated.record.analyses == before["analyses"]
    assert original.to_dict() == before
    assert migrated.report.to_dict()["items"][0]["original_rules"] == before["rules"]
    migrated.record.source["assertion"] = "changed"
    assert original.source["assertion"] == "retained"


def test_rule_change_and_unknown_legacy_snapshot_cannot_be_mislabeled_migration() -> None:
    with pytest.raises(OMIError) as caught:
        migrate_record(legacy(), profile=RuleProfile.builtin("riichi4-fu2"))
    assert caught.value.code == "migration.rule_change"
    original = legacy()
    original.rules.scoring["has_open_tanyao"] = False
    with pytest.raises(OMIError) as caught:
        migrate_record(original)
    assert caught.value.code == "migration.unsupported_rules"


def test_reading_and_writing_do_not_implicitly_migrate(tmp_path: Path) -> None:
    old = legacy()
    native = migrate_record(old).record
    for record in (old, native):
        for suffix in ("json", "jsonl"):
            path = tmp_path / f"{record.to_dict()['format_version']}.{suffix}"
            write_record(record, path)
            loaded = read_record(path)
            assert type(loaded) is type(record)
            assert loaded.to_dict() == record.to_dict()
            assert isinstance(Record.from_dict(old.to_dict()), Record)
    with pytest.raises(OMIError):
        Record.from_dict(native.to_dict())


def test_native_migration_is_identity_with_a_detached_copy() -> None:
    native = migrate_record(legacy()).record
    migrated = migrate_record(native)
    assert migrated.record.to_dict() == native.to_dict()
    assert migrated.record is not native
    migrated.record.analyses[0]["value"] = 42
    assert native.analyses[0]["value"] == 0


def test_native_identity_migration_does_not_coerce_requested_rule_value_types() -> None:
    native = migrate_record(legacy()).record
    data = native.rules.to_dict()
    data["modules"]["hand_value"]["parameters"]["open_tanyao"] = 1
    with pytest.raises(OMIError) as caught:
        migrate_record(native, profile=RuleProfile.from_dict(data))
    assert caught.value.code == "migration.rule_change"


def test_native_integer_normalization_is_local_to_known_semantics() -> None:
    data = migrate_record(legacy()).record.to_dict()
    data["participants"][0]["seat"] = 0.0
    data["events"][0].update(
        seq=0.0,
        type="win",
        source={"native_actor": 0.0},
        data={
            "actor": 0.0,
            "target": 1e0,
            "scores": [25000.0] * 4,
            "source_result": {
                "han": {"state": "known", "value": 1.0},
                "fu": {"state": "known", "value": 40.0},
                "yaku": {"state": "missing"},
            },
        },
    )
    data["analyses"][0]["value"] = 0.0
    native = NativeRecord.from_dict(data)
    assert type(native.participants[0]["seat"]) is int
    assert type(native.events[0].seq) is int
    assert type(native.events[0].data["actor"]) is int
    assert type(native.events[0].data["source_result"]["fu"]["value"]) is int
    assert type(native.events[0].source["native_actor"]) is float
    assert type(native.analyses[0]["value"]) is float
    data["rules"]["modules"]["record"]["id"] = "unknown.module"
    unknown = NativeRecord.from_dict(data)
    assert type(unknown.events[0].data["actor"]) is float
