"""Synthetic cross-family records keep their own symbols and event semantics."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import omi
from omi.cli import main
from omi.types import NativeRecord

ROOT = Path(__file__).resolve().parents[1]


def independent_archive() -> NativeRecord:
    return NativeRecord(
        "synthetic-exchange",
        omi.RuleProfile(
            "example.table",
            "1",
            "example.local",
            2,
            {"id": "example.pieces", "revision": "1"},
            {"record": {"id": "example.turn", "revision": "3", "parameters": {"hand_size": 16}}},
            {"kind": "synthetic"},
        ),
        [{"seat": 0}, {"seat": 1}],
        [
            omi.Event("a", 0, "deal", {"hand_size": 16}),
            omi.Event("b", 1, "exchange", {"tiles": ["梅", "蘭", "菊"]}),
        ],
        {"kind": "synthetic"},
        ["core.record", "example.local.record"],
        [
            {
                "id": "example.opaque",
                "version": "2",
                "scope": "semantic",
                "critical": True,
                "data": {},
            }
        ],
        [{"id": "b", "event_ref": "b", "type": "example.note", "score": {"state": "missing"}}],
    )


@pytest.mark.parametrize("suffix", [".json", ".jsonl"])
def test_archive_only_interchanges_unknown_game_without_authorizing_execution(tmp_path, suffix):
    record = independent_archive()
    expected = record.to_dict()
    path = tmp_path / ("record" + suffix)
    omi.write_record(record, path)
    restored = omi.read_record(path)
    assert restored.to_dict() == expected
    report = omi.validate_archive(restored)
    assert report.valid and report.checked_levels == ["schema", "archive"]
    assert not omi.validate(restored).valid
    with pytest.raises(omi.OMIError):
        next(omi.replay(restored))
    with pytest.raises(omi.OMIError):
        next(omi.iter_visible_events(restored, 0))
    assert "skipped" in next(omi.iter_dataset([restored]))
    assert restored.to_dict() == expected


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda r: r["profiles"].remove("core.record"), "reference.profile"),
        (lambda r: r["participants"][1].update(seat=0), "reference.seats"),
        (lambda r: r["participants"][1].update(seat=False), "schema.invalid"),
        (lambda r: r["events"][0].update(event_id="b"), "reference.event_id"),
        (lambda r: r["events"][1].update(seq=3), "reference.sequence"),
        (lambda r: r["analyses"][0].update(event_ref="missing"), "reference.event_ref"),
        (lambda r: r["analyses"].append({"id": "b"}), "reference.analysis_id"),
        (lambda r: r["extensions"].extend(r["extensions"]), "reference.extension_id"),
        (lambda r: r.update(format_version="0.9"), "schema.version"),
    ],
)
def test_archive_identifiers_still_have_to_be_consistent(change, code):
    data = independent_archive().to_dict()
    change(data)
    report = omi.validate_archive(data)
    assert not report.valid
    assert code in {issue.code for issue in report.issues}


def test_archive_only_cannot_redefine_builtin_rule_identity():
    raw = independent_archive().to_dict()
    raw["rules"] = omi.RuleProfile.builtin("riichi4-reference").to_dict()
    raw["participants"] = [{"seat": seat} for seat in range(4)]
    raw["rules"]["modules"]["record"]["parameters"]["riichi_deposit"] = 0
    report = omi.validate_archive(raw)
    assert not report.valid
    assert "rules.identity_conflict" in {issue.code for issue in report.issues}


def test_archive_only_cli_makes_its_narrow_scope_visible(tmp_path, capsys):
    path = tmp_path / "other.JSONL"
    omi.write_record(independent_archive(), path)
    assert main(["validate", str(path), "--archive-only"]) == 0
    assert json.loads(capsys.readouterr().out)["checked_levels"] == ["schema", "archive"]
    assert main(["validate", str(path)]) == 1
    assert not json.loads(capsys.readouterr().out)["valid"]
    for other in (["--levels", "replay"], ["--copies"], ["--shapes"], ["--learning"]):
        assert main(["validate", str(path), "--archive-only", *other]) == 1
        assert json.loads(capsys.readouterr().err)["error"]["code"] == "cli.levels"


def test_archive_check_does_not_migrate_legacy():
    raw = omi.read_record(ROOT / "fixtures/scoring/explicit-context-record.json")
    assert not omi.validate_archive(raw).valid
    assert omi.validate_archive(omi.migrate_record(raw).record).valid
