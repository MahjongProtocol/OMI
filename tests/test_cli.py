from __future__ import annotations

import importlib
import json
import subprocess
import sys
import weakref
from pathlib import Path

import pytest

from omi.types import Event, OMIError, Record, RuleSet

ROOT = Path(__file__).resolve().parents[1]


def invoke(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "omi", *args],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    path = tmp_path / "record.json"
    Record(
        "synthetic-cli",
        RuleSet.default(),
        [{"seat": seat} for seat in range(4)],
        [Event("e0", 0, "start_game", {})],
        {"kind": "synthetic"},
    ).write(path)
    return path


def test_capabilities_is_machine_readable_and_bounds_legality_claims() -> None:
    result = invoke("capabilities")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["status"] == "experimental"
    assert data["network"] is False
    assert data["full_game_legality"] is False
    assert "schema" in data["validation_levels"]
    assert result.stderr == ""


def test_inspect_only_returns_archive_summary(archive: Path) -> None:
    result = invoke("inspect", str(archive))
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["record_id"] == "synthetic-cli"
    assert data["event_count"] == 1
    assert data["event_types"] == {"start_game": 1}
    assert "events" not in data


def test_validation_reports_only_requested_layers(archive: Path) -> None:
    result = invoke("validate", str(archive), "--levels", "schema,references")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["checked_levels"] == ["schema", "references"]


def test_structural_validation_failure_is_reported_as_json(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"format": "omi"}', encoding="utf-8")
    result = invoke("validate", str(invalid), "--levels", "schema")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["valid"] is False
    assert data["issues"]


def test_strict_io_error_uses_stderr_and_nonzero(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"format": "omi", "format": "omi"}', encoding="utf-8")
    result = invoke("inspect", str(invalid))
    assert result.returncode == 1
    assert result.stdout == ""
    assert "error" in json.loads(result.stderr)


def test_convert_requires_explicit_dialect_and_rules(tmp_path: Path) -> None:
    source = tmp_path / "input.jsonl"
    source.write_text('{"type":"start_game"}\n', encoding="utf-8")
    result = invoke("convert", str(source))
    assert result.returncode == 2
    assert "--dialect" in result.stderr
    assert "--rules" in result.stderr


def test_report_cannot_overwrite_input(archive: Path) -> None:
    before = archive.read_bytes()
    result = invoke("report", str(archive), "--output", str(archive))
    assert result.returncode == 1
    assert json.loads(result.stderr)["error"]["code"] == "cli.output_conflict"
    assert archive.read_bytes() == before


def test_report_writes_offline_markdown_without_source_payload(
    archive: Path, tmp_path: Path
) -> None:
    target = tmp_path / "report.md"
    result = invoke("report", str(archive), "--format", "markdown", "--output", str(target))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["output"] == str(target.resolve())
    content = target.read_text(encoding="utf-8")
    assert "OMI offline record report" in content
    assert "full game legality" in content
    assert "Source payload" not in content


def test_report_displays_source_knowledge_separately_from_derived_scoring(tmp_path: Path) -> None:
    path = tmp_path / "scored.json"
    record = Record(
        "synthetic-score-report",
        RuleSet.default(),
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
                        "fu": {"state": "missing"},
                        "yaku": {"state": "hidden"},
                    },
                },
                source={"payload": {"private": "do-not-report"}},
            )
        ],
        {"kind": "synthetic"},
        analyses=[
            {
                "type": "scoring",
                "event_ref": "win-0",
                "input": {"private_hand": "do-not-report"},
                "score": {
                    "status": "insufficient_information",
                    "han": None,
                    "fu": None,
                    "issues": [{"code": "missing_ura", "message": "Missing ura"}],
                },
                "provenance": {"kind": "recomputed", "provider": {"id": "test", "version": "1"}},
            }
        ],
    )
    record.write(path)
    result = invoke("report", str(path))
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    win = data["score_results"][0]
    assert win["event_ref"] == "win-0"
    assert win["source_result"]["fu"] == {"state": "missing"}
    assert win["analyses"][0]["score"]["issues"][0]["code"] == "missing_ura"
    assert "do-not-report" not in result.stdout
    assert "input" not in win["analyses"][0]
    markdown = invoke("report", str(path), "--format", "markdown")
    assert "missing_ura" in json.loads(markdown.stdout)["content"]


def test_unknown_argument_is_rejected_by_argparse() -> None:
    result = invoke("capabilities", "--invented")
    assert result.returncode == 2
    assert "unrecognized arguments" in result.stderr


@pytest.fixture
def converted_archive(tmp_path: Path) -> Path:
    target = tmp_path / "converted.omi.json"
    result = invoke(
        "convert",
        str(ROOT / "fixtures/mjai/mortal-normal.jsonl"),
        "--dialect",
        "mortal-event-v1",
        "--rules",
        "builtin:riichi4-standard",
        "--output",
        str(target),
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["output"] == str(target.resolve())
    return target


def test_synthetic_workflow_runs_all_layers_and_exports_source_round_trip(
    converted_archive: Path, tmp_path: Path
) -> None:
    result = invoke("validate", str(converted_archive))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["checked_levels"] == ["schema", "references", "replay"]
    exported = tmp_path / "mortal.jsonl"
    result = invoke(
        "export",
        str(converted_archive),
        "--dialect",
        "mortal-event-v1",
        "--output",
        str(exported),
    )
    assert result.returncode == 0, result.stderr
    source_events = [
        json.loads(line)
        for line in (ROOT / "fixtures/mjai/mortal-normal.jsonl").read_text().splitlines()
    ]
    assert [json.loads(line) for line in exported.read_text().splitlines()] == source_events


def test_observe_never_leaks_archive_or_other_concealed_hand(converted_archive: Path) -> None:
    result = invoke("observe", str(converted_archive), "--player", "0")
    assert result.returncode == 0, result.stderr
    observations = json.loads(result.stdout)["observations"]
    assert observations
    assert all(item["player"] == 0 for item in observations)
    forbidden = {
        "source",
        "record_id",
        "event_id",
        "event_ref",
        "seq",
        "analyses",
        "extensions",
        "names",
        "wall",
        "ura_indicators",
    }

    def check_keys(value: object) -> None:
        if isinstance(value, dict):
            assert forbidden.isdisjoint(value)
            for child in value.values():
                check_keys(child)
        elif isinstance(value, list):
            for child in value:
                check_keys(child)

    check_keys(observations)
    for item in observations:
        if "hands" in item:
            assert all(hand["state"] != "known" for hand in item["hands"][1:])


def test_observed_discards_export_is_causal_and_experimental(converted_archive: Path) -> None:
    result = invoke("export", str(converted_archive), "--format", "observed-discards")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["maturity"] == "experimental"
    assert data["sample_unit"] == "observed-discard"
    assert data["samples"]
    assert all(sample["action"]["type"] == "discard" for sample in data["samples"])
    assert all("reward" not in sample and "legal_mask" not in sample for sample in data["samples"])


def test_examples_run_as_real_installed_package_programs(converted_archive: Path) -> None:
    for example in ("inspect_record.py", "export_observations.py"):
        result = subprocess.run(
            [sys.executable, str(ROOT / "examples" / example), str(converted_archive)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert isinstance(json.loads(result.stdout), dict)


def test_score_surfaces_typed_domain_result() -> None:
    result = invoke("score", str(ROOT / "fixtures/scoring/riichi-ron.json"))
    data = json.loads(result.stdout)
    assert data["status"] in {"success", "unsupported"}
    assert result.returncode == (0 if data["status"] == "success" else 1)


def test_score_missing_context_reports_reason_and_never_fabricates_zero() -> None:
    result = invoke("score", str(ROOT / "fixtures/scoring/riichi-missing-ura.json"))
    data = json.loads(result.stdout)
    assert result.returncode == 1
    assert data["status"] == "insufficient_information"
    assert data["han"] is None and data["fu"] is None
    assert data["issues"][0]["code"] == "missing_ura"
    assert json.loads(result.stderr)["error"]["code"] == "cli.score_failed"


def test_scoring_example_runs_and_retains_typed_result() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "examples/scoring_report.py"),
            str(ROOT / "fixtures/scoring/riichi-ron.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] in {"success", "unsupported"}


def test_enrich_preserves_source_results_and_export_requires_loss_consent(tmp_path: Path) -> None:
    original = tmp_path / "original.omi.jsonl"
    converted = invoke(
        "convert",
        str(ROOT / "fixtures/mjai/original-scoring.jsonl"),
        "--dialect",
        "mjai-original-v1",
        "--rules",
        "builtin:riichi4-standard",
        "--output",
        str(original),
    )
    assert converted.returncode == 0, converted.stderr
    before = original.read_bytes()
    enriched = tmp_path / "enriched.omi.json"
    result = invoke("enrich", str(original), "--output", str(enriched))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["analysis_count"] >= 1
    assert original.read_bytes() == before
    report = invoke("report", str(enriched))
    assert report.returncode == 0, report.stderr
    win = json.loads(report.stdout)["score_results"][0]
    assert win["source_result"]["han"] == {"state": "known", "value": 2}
    assert win["source_result"]["fu"] == {"state": "known", "value": 30}
    assert win["analyses"][0]["score"]["status"] == "insufficient_information"
    denied = invoke("export", str(enriched), "--dialect", "mjai-original-v1")
    assert denied.returncode == 1
    assert json.loads(denied.stderr)["error"]["code"] == "conversion_loss"
    assert denied.stdout == ""
    target = tmp_path / "source.jsonl"
    losses = tmp_path / "losses.json"
    allowed = invoke(
        "export",
        str(enriched),
        "--dialect",
        "mjai-original-v1",
        "--loss-policy",
        "allow",
        "--output",
        str(target),
        "--report-output",
        str(losses),
    )
    assert allowed.returncode == 0, allowed.stderr
    assert target.is_file()
    assert any(
        item["status"] == "dropped_with_consent" for item in json.loads(losses.read_text())["items"]
    )


def test_output_alias_conflict_is_detected(archive: Path, tmp_path: Path) -> None:
    alias = tmp_path / "alias.json"
    alias.symlink_to(archive)
    result = invoke("enrich", str(archive), "--output", str(alias))
    assert result.returncode == 1
    assert json.loads(result.stderr)["error"]["code"] == "cli.output_conflict"


def test_convert_cannot_overwrite_its_rules_input(tmp_path: Path) -> None:
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps(RuleSet.default().to_dict()), encoding="utf-8")
    before = rules.read_bytes()
    result = invoke(
        "convert",
        str(ROOT / "fixtures/mjai/mortal-normal.jsonl"),
        "--dialect",
        "mortal-event-v1",
        "--rules",
        str(rules),
        "--output",
        str(rules),
    )
    assert result.returncode == 1
    assert json.loads(result.stderr)["error"]["code"] == "cli.output_conflict"
    assert rules.read_bytes() == before


def test_invalid_validation_layer_is_not_silently_ignored(archive: Path) -> None:
    result = invoke("validate", str(archive), "--levels", "schema,game-legality")
    assert result.returncode == 1
    assert json.loads(result.stderr)["error"]["code"] == "cli.levels"


def test_event_index_outside_frames_is_a_json_error(converted_archive: Path) -> None:
    result = invoke("observe", str(converted_archive), "--player", "0", "--event-index", "-1")
    assert result.returncode == 1
    assert json.loads(result.stderr)["error"]["code"] == "cli.event_index"


def test_single_observation_keeps_constant_live_frames_and_checks_complete_record(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import omi.cli as cli
    import omi.io as io
    import omi.observation as projection

    replay_module = importlib.import_module("omi.replay")

    count = 301
    record = Record(
        "resource-stream",
        RuleSet.default(),
        [{"seat": seat} for seat in range(4)],
        [Event(f"e{i}", i, "start_game", {}) for i in range(count)],
        {"kind": "synthetic"},
    )
    live: weakref.WeakSet[object] = weakref.WeakSet()
    peak = 0
    passes: list[int] = []

    class Frame:
        def __init__(self, index: int) -> None:
            self.index = index

    class View:
        def __init__(self, index: int) -> None:
            self.index = index

        def to_dict(self) -> dict[str, int]:
            return {"player": 0, "revision": self.index}

    def stream(_record: Record):
        nonlocal peak
        passes.append(0)
        for index in range(count):
            frame = Frame(index)
            live.add(frame)
            peak = max(peak, len(live))
            passes[-1] += 1
            yield frame

    monkeypatch.setattr(io, "read_record", lambda _path: record)
    monkeypatch.setattr(replay_module, "replay", stream)
    monkeypatch.setattr(projection, "observe", lambda frame, _player: View(frame.index))
    args = cli._parser().parse_args(
        ["observe", str(tmp_path / "unused.json"), "--player", "0", "--event-index", "1"]
    )
    result, status = cli._run(args)
    assert status == 0
    assert result["observations"] == [{"player": 0, "revision": 1}]
    assert peak <= 3, "Selecting one observation must not retain all archive-private Frames"
    assert passes == [count, count], "Both preflight and projection must check the entire record"


def test_selected_observation_cannot_ignore_unknown_semantics_in_suffix(
    converted_archive: Path,
) -> None:
    from omi.io import read_record

    record = read_record(converted_archive)
    record.events.append(
        Event("unknown-suffix", len(record.events), "opaque", {"source_type": "unreviewed"})
    )
    record.write(converted_archive)
    result = invoke("observe", str(converted_archive), "--player", "0", "--event-index", "0")
    assert result.returncode == 1
    assert result.stdout == ""
    assert json.loads(result.stderr)["error"]["code"] == "event.unsupported"


@pytest.mark.parametrize("file_output", [False, True])
def test_observation_output_budget_fails_before_publication(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, file_output: bool
) -> None:
    import omi.cli as cli
    import omi.io as io
    import omi.observation as projection

    replay_module = importlib.import_module("omi.replay")

    record = Record(
        "budget",
        RuleSet.default(),
        [{"seat": seat} for seat in range(4)],
        [Event(f"e{i}", i, "start_game", {}) for i in range(10)],
        {"kind": "synthetic"},
    )

    class View:
        def to_dict(self) -> dict[str, str]:
            return {"public": "x" * 200}

    monkeypatch.setattr(io, "read_record", lambda _path: record)
    monkeypatch.setattr(replay_module, "replay", lambda _record: iter(range(10)))
    monkeypatch.setattr(projection, "observe", lambda _frame, _player: View())
    monkeypatch.setattr(cli, "MAX_FILE_BYTES", 512, raising=False)
    target = tmp_path / "views.json"
    target.write_text("previous-output", encoding="utf-8")
    command = ["observe", str(tmp_path / "unused.json"), "--player", "0"]
    if file_output:
        command.extend(["--output", str(target)])
    with pytest.raises(OMIError) as caught:
        cli._run(cli._parser().parse_args(command))
    assert caught.value.code == "output_size_limit"
    assert target.read_text() == "previous-output"


def test_stdout_budget_rejects_oversized_result_before_writing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import omi.cli as cli

    monkeypatch.setattr(cli, "MAX_FILE_BYTES", 512, raising=False)
    with pytest.raises(OMIError) as caught:
        cli._emit({"result": "x" * 600})
    assert caught.value.code == "output_size_limit"
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("value", [float("nan"), 2**53, "\ud800"])
def test_stdout_uses_strict_interoperable_json(
    value: object, capsys: pytest.CaptureFixture[str]
) -> None:
    import omi.cli as cli

    with pytest.raises(OMIError):
        cli._emit({"result": value})
    assert capsys.readouterr().out == ""


def test_sharded_export_has_separate_quarantine_and_no_overwrite(converted_archive, tmp_path):
    from omi.io import read_json, read_jsonl

    folder = tmp_path / "rows"
    args = ["export", str(converted_archive), "--format", "observed-discards-jsonl"]
    assert invoke(*args).returncode == 1
    output = invoke(*args, "--output", str(folder))
    assert output.returncode == 0, output.stderr
    manifest = read_json(folder / "manifest.json")
    assert manifest["summary"] == {"samples": 1, "skipped": 2}
    assert json.loads(output.stdout)["summary"] == manifest["summary"]
    rows = read_jsonl(folder / manifest["shards"][0]["file"])
    assert [row["type"] for row in rows] == ["sample", "skipped", "skipped"]
    assert invoke(*args, "--output", str(folder)).returncode == 1


def test_optional_training_checks_and_scoring_options(tmp_path):
    from omi import migrate_record, read_record

    source = read_record(ROOT / "fixtures/scoring/explicit-context-record.json")
    native = migrate_record(source).record
    archive = tmp_path / "native.json"
    native.write(archive)
    shapes = invoke("validate", str(archive), "--shapes")
    assert shapes.returncode == 0, shapes.stdout
    assert "shapes" in json.loads(shapes.stdout)["checked_levels"]
    copies = invoke("validate", str(archive), "--copies")
    assert copies.returncode == 1
    assert json.loads(copies.stdout)["issues"][0]["code"] == "missing_tile_ids"
    assert invoke("validate", str(archive), "--levels", "schema", "--shapes").returncode == 1
    hand = invoke("enrich", str(archive), "--derive-conditions", "--hand-value-only")
    assert hand.returncode == 0, hand.stderr
    analysis = json.loads(hand.stdout)["analyses"][-1]
    assert analysis["input"]["operations"] == ["hand_value"]
    assert analysis["score"]["payments"] is None
