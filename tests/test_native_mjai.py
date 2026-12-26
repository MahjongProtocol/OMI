from pathlib import Path

import pytest

from omi.adapters.mjai import export_mjai, import_mjai
from omi.rules import RuleProfile
from omi.types import CURRENT_FORMAT_VERSION, NativeRecord, OMIError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "mjai"


@pytest.mark.parametrize("preset", ["riichi4-reference", "riichi4-fu2"])
def test_explicit_native_profile_import_keeps_source_and_roundtrips(preset: str) -> None:
    from omi.io import read_jsonl

    path = FIXTURES / "mortal-normal.jsonl"
    imported = import_mjai(path, dialect="mortal-event-v1", rules=RuleProfile.builtin(preset))
    assert isinstance(imported.record, NativeRecord)
    assert imported.record.to_dict()["format_version"] == CURRENT_FORMAT_VERSION
    assert imported.record.rules.id == RuleProfile.builtin(preset).id
    assert imported.record.events[1].source["payload"] == read_jsonl(path)[1]
    assert export_mjai(imported.record, dialect="mortal-event-v1").events == read_jsonl(path)
    assert any(
        item.get("impact") == "external_rules_required"
        for item in export_mjai(imported.record, dialect="mortal-event-v1").report.items
    )


def test_four_player_source_dialect_never_guesses_a_sanma_mapping() -> None:
    with pytest.raises(OMIError) as caught:
        import_mjai(
            FIXTURES / "mortal-normal.jsonl",
            dialect="mortal-event-v1",
            rules=RuleProfile.builtin("riichi3-reference"),
        )
    assert caught.value.code == "unsupported_rules"


def test_native_semantic_result_cannot_silently_disappear_in_mjai_export() -> None:
    imported = import_mjai(
        FIXTURES / "mortal-normal.jsonl",
        dialect="mortal-event-v1",
        rules=RuleProfile.builtin("riichi4-reference"),
    )
    imported.record.analyses.append(
        {
            "format_version": CURRENT_FORMAT_VERSION,
            "type": "scoring",
            "awards": [{"concept_id": "omi.riichi.award.riichi", "amount": 1}],
        }
    )
    with pytest.raises(OMIError) as caught:
        export_mjai(imported.record, dialect="mortal-event-v1")
    assert caught.value.code == "conversion_loss"
    allowed = export_mjai(imported.record, dialect="mortal-event-v1", loss_policy="allow")
    assert any(item["status"] == "dropped_with_consent" for item in allowed.report.items)


def test_unknown_native_event_export_is_typed_loss_not_a_key_error() -> None:
    from omi.types import Event

    imported = import_mjai(
        FIXTURES / "mortal-normal.jsonl",
        dialect="mortal-event-v1",
        rules=RuleProfile.builtin("riichi4-reference"),
    )
    imported.record.events.append(Event("e-new", len(imported.record.events), "local.new", {}))
    with pytest.raises(OMIError) as caught:
        export_mjai(imported.record, dialect="mortal-event-v1")
    assert caught.value.code == "conversion_loss"


@pytest.mark.parametrize("dialect", ["mortal-event-v1", "mjai-original-v1"])
@pytest.mark.parametrize("policy", ["fail", "allow"])
def test_mjai_requires_starting_hands_even_with_loss_consent(dialect: str, policy: str) -> None:
    imported = import_mjai(
        FIXTURES / "mortal-normal.jsonl",
        dialect="mortal-event-v1",
        rules=RuleProfile.builtin("riichi4-reference"),
    )
    del imported.record.events[1].data["hands"]
    with pytest.raises(OMIError) as caught:
        export_mjai(imported.record, dialect=dialect, loss_policy=policy)
    assert caught.value.code == "conversion_loss"
    assert caught.value.path == "/events/1/data/hands"


@pytest.mark.parametrize("dialect", ["mortal-event-v1", "mjai-original-v1"])
def test_physical_id_evidence_is_never_silently_discarded(dialect):
    record = import_mjai(
        FIXTURES / "mortal-normal.jsonl",
        dialect="mortal-event-v1",
        rules=RuleProfile.builtin("riichi4-reference"),
    ).record
    record.events[2].source["tile_ids"] = {"tile": "synthetic-private-copy"}
    with pytest.raises(OMIError) as error:
        export_mjai(record, dialect=dialect)
    assert error.value.code == "conversion_loss"
    assert error.value.path == "/events/2/source/tile_ids"
    output = export_mjai(record, dialect=dialect, loss_policy="allow")
    assert any(
        x["status"] == "dropped_with_consent" and x["path"] == error.value.path
        for x in output.report.items
    )
    assert "synthetic-private-copy" not in str(output)
