from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def invoke(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "omi", *args], capture_output=True, text=True, check=False
    )


def test_native_rule_listing_reports_operations_separately() -> None:
    result = invoke("rules", "list")
    assert result.returncode == 0, result.stderr
    profiles = {entry["name"]: entry for entry in json.loads(result.stdout)["profiles"]}
    assert set(profiles) == {
        "riichi4-reference",
        "riichi4-fu2",
        "riichi4-no-open-tanyao",
        "riichi3-reference",
    }
    assert profiles["riichi3-reference"]["players"] == 3
    assert profiles["riichi3-reference"]["operations"]["record"]["supported"] is True
    assert profiles["riichi3-reference"]["operations"]["hand_value"]["supported"] is False
    assert profiles["riichi3-reference"]["operations"]["settlement"]["supported"] is False
    assert profiles["riichi4-fu2"]["operations"]["hand_value"]["supported"] is True


def test_rule_show_returns_snapshot_without_interpreting_labels_as_identity() -> None:
    result = invoke("rules", "show", "riichi4-fu2")
    assert result.returncode == 0, result.stderr
    profile = json.loads(result.stdout)["profile"]
    assert profile["id"] == "omi.riichi4.fu2"
    assert profile["revision"] == "1"
    assert profile["modules"]["hand_value"]["parameters"]["double_wind_pair_fu"] == 2


def test_native_catalog_lookup_and_labels_do_not_change_canonical_identity() -> None:
    result = invoke("catalog", "lookup", "omi.riichi.award.riichi")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["concept"]["id"] == "omi.riichi.award.riichi"
    labels = invoke("catalog", "labels", "omi.riichi.award.riichi")
    assert labels.returncode == 0, labels.stderr
    assert set(json.loads(labels.stdout)["labels"]) == {"zh-Hans", "ja", "en"}
    native = invoke(
        "catalog",
        "lookup",
        "--provider",
        "mahjong-python",
        "--provider-version",
        "2.0.0",
        "--native-id",
        "1",
    )
    assert native.returncode == 0, native.stderr
    assert json.loads(native.stdout)["binding"]["concept_id"] == "omi.riichi.award.riichi"
    unknown = invoke(
        "catalog",
        "lookup",
        "--provider",
        "mahjong-python",
        "--provider-version",
        "2.0.0",
        "--native-id",
        "10000",
    )
    assert unknown.returncode == 1
    assert json.loads(unknown.stdout)["binding"] is None


def test_migration_is_explicit_and_preserves_legacy_input(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.omi.json"
    converted = invoke(
        "convert",
        str(ROOT / "fixtures/mjai/mortal-normal.jsonl"),
        "--dialect",
        "mortal-event-v1",
        "--rules",
        "builtin:riichi4-standard",
        "--output",
        str(legacy),
    )
    assert converted.returncode == 0, converted.stderr
    before = legacy.read_bytes()
    target = tmp_path / "native.omi.jsonl"
    report = tmp_path / "migration.json"
    migrated = invoke(
        "migrate", str(legacy), "--output", str(target), "--report-output", str(report)
    )
    assert migrated.returncode == 0, migrated.stderr
    assert legacy.read_bytes() == before
    manifest = json.loads(target.read_text().splitlines()[0])
    assert manifest["record"]["format_version"] == "0.2.0-draft.1"
    assert manifest["record"]["rules"]["id"] == "omi.riichi4.reference"
    assert json.loads(report.read_text())["items"]
    inspected = invoke("inspect", str(target))
    assert inspected.returncode == 0, inspected.stderr
    assert json.loads(inspected.stdout)["format_version"] == "0.2.0-draft.1"
    checked = invoke("validate", str(target))
    assert checked.returncode == 0, checked.stderr


def test_migration_requires_explicit_output_and_report() -> None:
    result = invoke("migrate", "legacy.json")
    assert result.returncode == 2
    assert "--output" in result.stderr and "--report-output" in result.stderr


def test_capabilities_separates_legacy_and_current_wire_versions() -> None:
    result = invoke("capabilities")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["format_version"] == "0.1.0-draft.1"
    assert data["current_format_version"] == "0.2.0-draft.1"
    assert data["supported_format_versions"] == ["0.1.0-draft.1", "0.2.0-draft.1"]
    sanma = next(entry for entry in data["rule_profiles"] if entry["players"] == 3)
    assert sanma["operations"]["settlement"]["supported"] is False


def test_native_mjai_conversion_uses_explicit_profile(tmp_path: Path) -> None:
    result = invoke(
        "convert",
        str(ROOT / "fixtures/mjai/mortal-normal.jsonl"),
        "--dialect",
        "mortal-event-v1",
        "--rules",
        "builtin:riichi4-fu2",
    )
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout)["record"]
    assert record["format_version"] == "0.2.0-draft.1"
    assert record["rules"]["id"] == "omi.riichi4.fu2"


def test_native_migration_cannot_change_rule_semantics(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.json"
    result = invoke(
        "convert",
        str(ROOT / "fixtures/mjai/mortal-normal.jsonl"),
        "--dialect",
        "mortal-event-v1",
        "--rules",
        "builtin:riichi4-standard",
        "--output",
        str(legacy),
    )
    assert result.returncode == 0, result.stderr
    result = invoke(
        "migrate",
        str(legacy),
        "--rules",
        "builtin:riichi4-fu2",
        "--output",
        str(tmp_path / "changed.json"),
        "--report-output",
        str(tmp_path / "report.json"),
    )
    assert result.returncode == 1
    assert json.loads(result.stderr)["error"]
    assert not (tmp_path / "changed.json").exists()


@pytest.mark.parametrize("player", [-1, 3, 4])
def test_native_sanma_observation_rejects_outside_profile_seats(
    player: int, tmp_path: Path
) -> None:
    from omi.rules import RuleProfile
    from omi.types import Event, NativeRecord

    path = tmp_path / "sanma.json"
    NativeRecord(
        "synthetic-sanma-cli",
        RuleProfile.builtin("riichi3-reference"),
        [{"seat": seat} for seat in range(3)],
        [Event("start", 0, "start_game", {})],
        {"kind": "synthetic"},
    ).write(path)
    result = invoke("observe", str(path), "--player", str(player))
    assert result.returncode == 1
    assert json.loads(result.stderr)["error"]["code"] == "cli.player"


def test_native_sanma_observation_uses_three_player_projection(tmp_path: Path) -> None:
    from omi.rules import RuleProfile
    from omi.types import Event, NativeRecord

    path = tmp_path / "sanma.json"
    NativeRecord(
        "synthetic-sanma-cli",
        RuleProfile.builtin("riichi3-reference"),
        [{"seat": seat} for seat in range(3)],
        [Event("start", 0, "start_game", {})],
        {"kind": "synthetic"},
    ).write(path)
    result = invoke("observe", str(path), "--player", "2")
    assert result.returncode == 0, result.stderr
    observation = json.loads(result.stdout)["observations"][0]
    assert observation["players"] == 3
    assert len(observation["hands"]) == 3
    assert observation["profile"] == "riichi3.conservative-player-view.v1"


def test_native_score_cli_exercises_actual_two_fu_policies() -> None:
    results = []
    for name in ("fu2", "fu4"):
        process = invoke("score", str(ROOT / f"fixtures/native-scoring/{name}-request.json"))
        result = json.loads(process.stdout)
        assert result["format_version"] == "0.2.0-draft.1"
        if result["status"] == "unsupported":
            assert any(issue["code"] == "dependency_missing" for issue in result["issues"])
            assert process.returncode == 1
            return
        assert process.returncode == 0, process.stderr
        assert result["status"] == "success"
        assert result["profile_evidence"]["substitution"] is False
        assert result["awards"][0]["concept_id"] == "omi.riichi.award.riichi"
        assert result["fu_trace"]["trace_completeness"] == "complete"
        results.append(result)
    assert [result["totals"]["fu"] for result in results] == [
        {"state": "known", "value": 40},
        {"state": "known", "value": 50},
    ]
    assert results[0]["fu_trace"]["subtotal_before_rounding"] == 40
    assert results[1]["fu_trace"]["subtotal_before_rounding"] == 42


def test_native_offline_report_retains_native_awards_totals_and_fu_trace(tmp_path: Path) -> None:
    from omi.rules import RuleProfile
    from omi.types import Event, NativeRecord

    process = invoke("score", str(ROOT / "fixtures/native-scoring/fu2-request.json"))
    score = json.loads(process.stdout)
    path = tmp_path / "native-scored.json"
    NativeRecord(
        "synthetic-native-report",
        RuleProfile.builtin("riichi4-fu2"),
        [{"seat": seat} for seat in range(4)],
        [
            Event(
                "win-0",
                0,
                "win",
                {
                    "actor": 0,
                    "target": 1,
                    "source_result": {
                        "han": {"state": "known", "value": 1},
                        "fu": {"state": "known", "value": 50},
                        "yaku": {"state": "missing"},
                    },
                },
                source={"payload": {"private": "do-not-expose-source"}},
            )
        ],
        {"kind": "synthetic"},
        analyses=[
            {
                "type": "scoring",
                "format_version": "0.2.0-draft.1",
                "event_ref": "win-0",
                "score": score,
                "input": {"private_hand": "do-not-expose-input"},
            }
        ],
    ).write(path)
    report = invoke("report", str(path))
    assert report.returncode == 0, report.stderr
    win = json.loads(report.stdout)["score_results"][0]
    assert win["source_result"]["fu"]["value"] == 50
    derived = win["analyses"][0]["score"]
    assert derived["awards"] == score["awards"]
    assert derived["totals"] == score["totals"]
    assert derived["fu_trace"] == score["fu_trace"]
    assert "do-not-expose" not in report.stdout
