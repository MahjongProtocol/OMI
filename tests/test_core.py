from pathlib import Path

import pytest

from omi.tiles import normalize_tile, parse_tile, tiles_34, tiles_136
from omi.types import Event, Issue, OMIError, Record, RuleSet, ValidationReport


def rules() -> RuleSet:
    return RuleSet("test", "1", "riichi", 4, "riichi-136", {"test": True})


def test_record_round_trip_preserves_unknown_knowledge_and_does_not_alias() -> None:
    record = Record(
        "synthetic-1",
        rules(),
        [{"seat": i} for i in range(4)],
        [
            Event(
                "e0",
                0,
                "win",
                {
                    "actor": 0,
                    "target": 1,
                    "source_result": {
                        "han": {"state": "known", "value": 0},
                        "fu": {"state": "missing"},
                        "yaku": {"state": "hidden"},
                    },
                },
            )
        ],
        {"kind": "synthetic"},
    )
    encoded = record.to_dict()
    rebuilt = Record.from_dict(encoded)
    assert rebuilt.to_dict() == encoded
    encoded["events"][0]["data"]["source_result"]["han"]["value"] = 9
    assert rebuilt.events[0].data["source_result"]["han"]["value"] == 0
    assert record.events[0].data["source_result"]["han"]["value"] == 0


def test_unknown_serialized_root_fields_are_not_silently_dropped() -> None:
    encoded = Record("r", rules(), [], [], {}).to_dict()
    encoded["PRIVATE_SENTINEL"] = {"important": True}
    with pytest.raises(OMIError) as caught:
        Record.from_dict(encoded)
    assert caught.value.code == "unknown_field"
    assert "PRIVATE_SENTINEL" not in caught.value.message


def test_reports_do_not_count_warning_as_error_or_unchecked_level_as_checked() -> None:
    report = ValidationReport([Issue("notice", "warning", severity="warning")], ["schema"])
    assert report.valid
    assert report.to_dict()["checked_levels"] == ["schema"]
    report.raise_for_errors()
    report.issues.append(Issue("broken", "bad data", path="/events/0", event_ref="e0"))
    assert not report.valid
    with pytest.raises(OMIError) as caught:
        report.raise_for_errors()
    assert caught.value.to_dict()["event_ref"] == "e0"


def test_tile_identity_distinguishes_red_and_physical_copies() -> None:
    assert parse_tile("5mr").kind == parse_tile("5m").kind == 4
    assert parse_tile("5mr").red
    assert normalize_tile("5mr") == "5m"
    assert parse_tile("?").unknown
    assert tiles_34(["5mr", "5m", "E"])[4] == 2
    physical = tiles_136(["5mr", "5m", "5m", "5m", "E"])
    assert physical[:4] == [16, 17, 18, 19]
    assert len(set(physical)) == 5
    with pytest.raises(OMIError):
        tiles_136(["5mr", "5mr"])
    with pytest.raises(OMIError):
        tiles_34(["?"])
    with pytest.raises(OMIError):
        parse_tile("0m")
    with pytest.raises(OMIError) as caught:
        parse_tile("PRIVATE_SENTINEL")
    assert "PRIVATE_SENTINEL" not in caught.value.message


def test_rule_default_and_local_load_are_independent(tmp_path: Path) -> None:
    first = RuleSet.default()
    first.scoring["has_aka_dora"] = False
    assert RuleSet.default().scoring["has_aka_dora"] is True
    path = tmp_path / "rules.json"
    path.write_text(
        '{"id":"x","version":"1","family":"riichi","players":4,'
        '"tile_set":"riichi-136","scoring":{}}'
    )
    assert RuleSet.load(path).id == "x"
