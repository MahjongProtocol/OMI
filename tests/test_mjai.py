from __future__ import annotations

import copy
from pathlib import Path

import pytest

from omi.adapters.mjai import export_mjai, import_mjai
from omi.types import OMIError, RuleSet
from omi.validation import validate


def imported(events: list[dict], dialect: str = "mortal-event-v1"):
    return import_mjai(events, dialect=dialect, rules=RuleSet.default())


def test_dialect_is_explicit_and_unknown_dialects_fail() -> None:
    with pytest.raises(TypeError):
        import_mjai([], rules=RuleSet.default())
    with pytest.raises(OMIError) as caught:
        imported([], "mjai")
    assert caught.value.code == "unsupported_dialect"


def test_scoring_assertions_and_yakuman_sentinel_are_distinct() -> None:
    source = [
        {
            "type": "hora",
            "actor": 1,
            "target": 0,
            "pai": "5mr",
            "fan": 3,
            "fu": 40,
            "yakus": [["reach", 1], ["akadora", 1], ["dora", 1]],
        },
        {
            "type": "hora",
            "actor": 2,
            "target": 0,
            "fan": 100,
            "fu": 20,
            "yakus": [["kokushimuso", 100]],
        },
    ]
    result = imported(source, "mjai-original-v1")
    first, second = result.record.events
    assert first.data["source_result"]["han"] == {"state": "known", "value": 3}
    assert first.data["source_result"]["yaku"]["value"] == source[0]["yakus"]
    assert second.data["source_result"]["han"] == {"state": "not_applicable"}
    assert second.source["payload"]["fan"] == 100
    assert export_mjai(result.record, dialect="mjai-original-v1").events == source


def test_mortal_missing_win_fields_are_not_zero() -> None:
    result = imported([{"type": "hora", "actor": 1, "target": 0}])
    win = result.record.events[0]
    assert "tile" not in win.data
    assert win.data["source_result"] == {
        "han": {"state": "missing"},
        "fu": {"state": "missing"},
        "yaku": {"state": "missing"},
    }
    assert any(
        item["status"] == "missing" and "tile" in item["path"] for item in result.report.items
    )
    assert export_mjai(result.record, dialect="mortal-event-v1").events == [
        {"type": "hora", "actor": 1, "target": 0}
    ]


def test_unknown_fields_and_events_are_archived_and_reported() -> None:
    source = [
        {"type": "hora", "actor": 1, "target": 0, "pao": 2},
        {"type": "house_bonus", "amount": 3},
    ]
    result = imported(source)
    assert result.record.events[0].source["payload"] == source[0]
    assert result.record.events[1].type == "opaque"
    assert any(item.get("impact") == "exact_scoring" for item in result.report.items)
    assert export_mjai(result.record, dialect="mortal-event-v1").events == source
    with pytest.raises(OMIError):
        export_mjai(result.record, dialect="mjai-original-v1")


def test_no_scores_in_original_initialization_is_archive_only() -> None:
    result = imported(
        [
            {
                "type": "start_kyoku",
                "bakaze": "E",
                "kyoku": 1,
                "honba": 0,
                "kyotaku": 0,
                "oya": 0,
                "tehais": [["?"] * 13 for _ in range(4)],
                "dora_marker": "E",
            }
        ],
        "mjai-original-v1",
    )
    assert result.record.events[0].type == "opaque"
    assert any(
        item["status"] == "missing" and item.get("impact") == "replay"
        for item in result.report.items
    )


def test_call_mapping_retains_added_kan_prior_pon_and_multiple_winners() -> None:
    source = [
        {"type": "kakan", "actor": 0, "pai": "5mr", "consumed": ["5m"] * 3},
        {"type": "ankan", "actor": 1, "consumed": ["E"] * 4},
        {"type": "daiminkan", "actor": 2, "target": 0, "pai": "P", "consumed": ["P"] * 3},
        {"type": "hora", "actor": 1, "target": 0, "deltas": [-2000, 2000, 0, 0]},
        {"type": "hora", "actor": 2, "target": 0, "deltas": [-4000, 0, 4000, 0]},
        {"type": "end_kyoku"},
    ]
    result = imported(source)
    assert [event.type for event in result.record.events] == [
        "added_kan",
        "closed_kan",
        "open_kan",
        "win",
        "win",
        "end_hand",
    ]
    assert result.record.events[0].data["consumed"] == ["5m"] * 3
    assert export_mjai(result.record, dialect="mortal-event-v1").events == source


def test_export_uses_edited_semantics_and_rejects_unexpressible_results() -> None:
    result = imported([{"type": "dahai", "actor": 0, "pai": "1m", "tsumogiri": False}])
    result.record.events[0].data["tile"] = "2m"
    assert export_mjai(result.record, dialect="mortal-event-v1").events[0]["pai"] == "2m"
    result.record.analyses.append({"kind": "score", "han": 5})
    with pytest.raises(OMIError) as caught:
        export_mjai(result.record, dialect="mortal-event-v1")
    assert caught.value.code == "conversion_loss"
    output = export_mjai(result.record, dialect="mortal-event-v1", loss_policy="allow")
    assert any(item["status"] == "dropped_with_consent" for item in output.report.items)


def test_known_original_scoring_cannot_silently_export_to_mortal() -> None:
    result = imported(
        [
            {
                "type": "hora",
                "actor": 1,
                "target": 0,
                "fan": 2,
                "fu": 40,
                "yakus": [["reach", 1], ["dora", 1]],
            }
        ],
        "mjai-original-v1",
    )
    with pytest.raises(OMIError):
        export_mjai(result.record, dialect="mortal-event-v1")
    output = export_mjai(result.record, dialect="mortal-event-v1", loss_policy="allow")
    assert "fan" not in output.events[0]


def test_mutable_inputs_do_not_alias_the_archive() -> None:
    source = [{"type": "hora", "actor": 0, "target": 0, "ura_markers": []}]
    expected = copy.deepcopy(source)
    result = imported(source)
    source[0]["ura_markers"].append("E")
    assert result.record.events[0].source["payload"] == expected[0]
    assert result.record.events[0].data["ura_indicators"] == []


def test_mortal_extensions_stay_opaque_and_round_trip_without_claiming_score() -> None:
    source = [
        {"type": "hora", "actor": 0, "target": 0, "fan": 2, "scores": [30000, 20000, 25000, 25000]}
    ]
    result = imported(source)
    assert result.record.events[0].data["source_result"]["han"] == {"state": "missing"}
    assert "scores" not in result.record.events[0].data
    assert export_mjai(result.record, dialect="mortal-event-v1").events == source


def test_mortal_optional_null_is_missing_and_preserved_in_source() -> None:
    source = [{"type": "hora", "actor": 0, "target": 0, "deltas": None, "ura_markers": None}]
    result = imported(source)
    assert "deltas" not in result.record.events[0].data
    assert "ura_indicators" not in result.record.events[0].data
    assert export_mjai(result.record, dialect="mortal-event-v1").events == source


def test_partial_participant_names_block_export_and_report_all_surviving_names() -> None:
    result = imported([{"type": "start_game", "names": ["A", "B", "C", "D"]}])
    result.record.participants[0].pop("name")
    with pytest.raises(OMIError) as caught:
        export_mjai(result.record, dialect="mortal-event-v1")
    assert caught.value.code == "conversion_loss"
    output = export_mjai(result.record, dialect="mortal-event-v1", loss_policy="allow")
    assert output.events == [{"type": "start_game"}]
    assert {
        item["path"] for item in output.report.items if item["status"] == "dropped_with_consent"
    } == {"/participants/1/name", "/participants/2/name", "/participants/3/name"}


@pytest.mark.parametrize("field,value", [("id", "participant-1"), ("source", {"vendor": "x"})])
def test_unrepresented_participant_metadata_requires_loss_consent(
    field: str, value: object
) -> None:
    result = imported([{"type": "start_game"}])
    result.record.participants[1][field] = value
    with pytest.raises(OMIError) as caught:
        export_mjai(result.record, dialect="mortal-event-v1")
    assert caught.value.code == "conversion_loss"
    output = export_mjai(result.record, dialect="mortal-event-v1", loss_policy="allow")
    assert any(
        item["path"] == f"/participants/1/{field}" and item["status"] == "dropped_with_consent"
        for item in output.report.items
    )


def test_complete_current_names_export_and_helper_seats_are_not_loss() -> None:
    result = imported([{"type": "start_game", "names": ["A", "B", "C", "D"]}])
    result.record.participants[0]["name"] = "Edited A"
    output = export_mjai(result.record, dialect="mortal-event-v1")
    assert output.events[0]["names"] == ["Edited A", "B", "C", "D"]
    assert not any(item["status"] == "dropped_with_consent" for item in output.report.items)


def test_participant_names_without_start_game_have_no_target_slot() -> None:
    result = imported([{"type": "hora", "actor": 0, "target": 0}])
    for participant in result.record.participants:
        participant["name"] = f"Synthetic {participant['seat']}"
    with pytest.raises(OMIError) as caught:
        export_mjai(result.record, dialect="mortal-event-v1")
    assert caught.value.code == "conversion_loss"
    output = export_mjai(result.record, dialect="mortal-event-v1", loss_policy="allow")
    assert {
        item["path"] for item in output.report.items if item["status"] == "dropped_with_consent"
    } == {f"/participants/{seat}/name" for seat in range(4)}


def test_edited_record_invalidates_uninterpreted_source_assertions() -> None:
    result = imported(
        [
            {
                "type": "hora",
                "actor": 1,
                "target": 0,
                "pao": 2,
                "pai": "1m",
                "fan": 100,
                "fu": 20,
                "yakus": [["kokushimuso", 100]],
            }
        ],
        "mjai-original-v1",
    )
    result.record.events[0].data["tile"] = "9m"
    with pytest.raises(OMIError):
        export_mjai(result.record, dialect="mjai-original-v1")
    output = export_mjai(result.record, dialect="mjai-original-v1", loss_policy="allow")
    assert output.events[0]["pai"] == "9m"
    assert "pao" not in output.events[0]
    assert "fan" not in output.events[0]


def test_missing_initial_scores_do_not_pass_replay_validation() -> None:
    result = import_mjai(
        Path("fixtures/mjai/original-no-initial-scores.jsonl"),
        dialect="mjai-original-v1",
        rules=RuleSet.default(),
    )
    assert validate(result.record, levels=("schema",)).valid
    report = validate(result.record, levels=("schema", "references", "replay"))
    assert not report.valid
    assert "replay" not in report.checked_levels


def test_original_scores_are_derived_only_from_explicit_known_history() -> None:
    start = {
        "type": "start_kyoku",
        "bakaze": "E",
        "kyoku": 1,
        "honba": 0,
        "kyotaku": 0,
        "oya": 0,
        "scores": [25000] * 4,
        "tehais": [["?"] * 13 for _ in range(4)],
        "dora_marker": "P",
    }
    next_hand = copy.deepcopy(start)
    next_hand.pop("scores")
    next_hand["kyoku"] = 2
    events = [
        start,
        {"type": "ryukyoku", "deltas": [3000, -1000, -1000, -1000]},
        {"type": "end_kyoku"},
        next_hand,
    ]
    result = imported(events, "mjai-original-v1")
    assert result.record.events[-1].data["scores"] == [28000, 24000, 24000, 24000]
    assert any(item["status"] == "derived_exact" for item in result.report.items)
    events[1].pop("deltas")
    assert imported(events, "mjai-original-v1").record.events[-1].type == "opaque"


def test_new_game_cannot_inherit_previous_game_scores() -> None:
    start = {
        "type": "start_kyoku",
        "bakaze": "E",
        "kyoku": 1,
        "honba": 0,
        "kyotaku": 0,
        "oya": 0,
        "scores": [25000] * 4,
        "tehais": [["?"] * 13 for _ in range(4)],
        "dora_marker": "P",
    }
    missing = copy.deepcopy(start)
    missing.pop("scores")
    result = imported(
        [start, {"type": "end_game"}, {"type": "start_game"}, missing], "mjai-original-v1"
    )
    assert result.record.events[-1].type == "opaque"


def test_conflicting_source_snapshot_cannot_feed_exact_score_derivation() -> None:
    path = Path("fixtures/mjai/original-scoring.jsonl")
    from omi.io import read_jsonl

    source = read_jsonl(path)
    source[3]["scores"] = [25000] * 4
    with pytest.raises(OMIError, match="conflict"):
        imported(source, "mjai-original-v1")


@pytest.mark.parametrize(
    "name,dialect",
    [
        ("mortal-normal.jsonl", "mortal-event-v1"),
        ("mortal-calls-multi-ron.jsonl", "mortal-event-v1"),
        ("original-scoring.jsonl", "mjai-original-v1"),
    ],
)
def test_synthetic_supported_fixtures_replay_and_round_trip(name: str, dialect: str) -> None:
    from omi.io import read_jsonl

    path = Path("fixtures/mjai") / name
    result = import_mjai(path, dialect=dialect, rules=RuleSet.default())
    assert validate(result.record).valid
    assert export_mjai(result.record, dialect=dialect).events == read_jsonl(path)


@pytest.mark.parametrize(
    "line",
    [
        '{"type":"hora","actor":0,"actor":1,"target":0}',
        '{"type":"hora","actor":0,"target":0,"x":NaN}',
        '{"type":"hora","actor":0,"target":0,"x":9007199254740992}',
    ],
)
def test_file_inputs_use_strict_json(tmp_path: Path, line: str) -> None:
    path = tmp_path / "input.jsonl"
    path.write_text(line + "\n")
    with pytest.raises(OMIError):
        import_mjai(path, dialect="mortal-event-v1", rules=RuleSet.default())


@pytest.mark.parametrize(
    "source",
    [
        [{"type": "tsumo", "actor": 4, "pai": "1m"}],
        [{"type": "dahai", "actor": 0, "pai": "0m", "tsumogiri": False}],
        [{"type": "pon", "actor": 1, "target": 0, "pai": "E", "consumed": ["E"]}],
    ],
)
def test_invalid_source_fields_fail(source: list[dict]) -> None:
    with pytest.raises(OMIError):
        imported(source)
