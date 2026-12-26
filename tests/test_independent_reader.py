from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "examples/interop/read_native.mjs"
RESOURCES = ROOT / "src/omi/resources"


def run_reader(path: Path, language: str = "zh-Hans") -> subprocess.CompletedProcess[str]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("The independently authored exchange reader requires local Node.js")
    return subprocess.run(
        [node, str(READER), str(path), "--language", language],
        cwd=path.parent,
        capture_output=True,
        text=True,
        check=False,
    )


def profile() -> dict:
    return json.loads((RESOURCES / "rules/native/riichi4-reference.json").read_text())


def result_data() -> dict:
    awards = json.loads((RESOURCES / "catalogs/provider_bindings.json").read_text())
    binding = next(row for row in awards["bindings"] if row["native"]["id"] == 1)
    return {
        "type": "hand_value_result",
        "format_version": "0.2.0-draft.1",
        "status": "success",
        "profile_ref": {"id": profile()["id"], "revision": "1"},
        "module_refs": {"hand_value": {"id": "omi.riichi.hand-value", "revision": "1"}},
        "units_ref": {"id": "omi.riichi.units", "revision": "1"},
        "awards": [
            {
                "concept_id": binding["concept_id"],
                "definition_ref": binding["definition_ref"],
                "amount": 1,
                "unit": binding["unit"],
                "role": binding["role"],
                "native": {
                    "provider_id": "mahjong-python",
                    "provider_version": "2.0.0",
                    "binding_revision": "1",
                    "id": 1,
                    "name": "Riichi",
                    "amount": 1,
                    "unit": "omi.unit.riichi.han",
                },
            }
        ],
        "totals": {"han": {"state": "known", "value": 1}},
        "profile_evidence": {"requested": profile(), "effective": None, "substitution": False},
    }


def test_node_reader_preserves_award_identity_while_changing_display_language(
    tmp_path: Path,
) -> None:
    source = tmp_path / "hand-result.json"
    source.write_text(json.dumps(result_data()), encoding="utf-8")
    outputs = []
    for language in ("zh-Hans", "ja", "en"):
        process = run_reader(source, language)
        assert process.returncode == 0, process.stderr
        outputs.append(json.loads(process.stdout))
    awards = [output["results"][0]["awards"][0] for output in outputs]
    assert {award["concept_id"] for award in awards} == {"omi.riichi.award.riichi"}
    assert {award["label"] for award in awards} == {"立直", "Riichi"}
    labels = json.loads((RESOURCES / "catalogs/labels.json").read_text())
    entry = next(row for row in labels["entries"] if row["concept_id"] == awards[0]["concept_id"])
    assert [award["label"] for award in awards] == [
        entry["labels"][lang] for lang in ("zh-Hans", "ja", "en")
    ]
    assert outputs[0]["conformance"] == "exchange-and-label-lookup-only"
    assert outputs[0]["scoring_verified"] is False


def test_node_reader_accepts_native_jsonl_header_without_executing_rules(tmp_path: Path) -> None:
    rules = profile()
    rules["id"] = "local.unknown-modules"
    rules["modules"]["hand_value"] = {
        "id": "local.future-hand-module",
        "revision": "1",
        "parameters": {},
    }
    record = {
        "format": "omi",
        "format_version": "0.2.0-draft.1",
        "record_id": "synthetic-js",
        "rules": rules,
        "participants": [{"seat": seat} for seat in range(4)],
        "source": {"kind": "synthetic"},
        "profiles": ["core.record"],
        "extensions": [],
    }
    source = tmp_path / "exchange.jsonl"
    source.write_text(json.dumps({"type": "manifest", "record": record}) + "\n", encoding="utf-8")
    process = run_reader(source)
    assert process.returncode == 0, process.stderr
    data = json.loads(process.stdout)
    assert data["header"]["format_version"] == "0.2.0-draft.1"
    assert data["rule_snapshot"]["modules"]["hand_value"]["id"] == "local.future-hand-module"
    assert data["scoring_verified"] is False
    assert data["execution_support_checked"] is False


@pytest.mark.parametrize(
    "raw",
    [
        '{"format_version":"0.2.0-draft.1","format_version":"0.2.0-draft.1"}',
        '{"unsafe":9007199254740992}',
        '{"unicode":"\\ud800"}',
        '{"number":NaN}',
    ],
)
def test_node_reader_rejects_unsafe_json_without_stdout(tmp_path: Path, raw: str) -> None:
    source = tmp_path / "unsafe.json"
    source.write_text(raw, encoding="utf-8")
    process = run_reader(source)
    assert process.returncode == 1
    assert process.stdout == ""
    assert json.loads(process.stderr)["error"]


def test_node_reader_refuses_builtin_profile_identity_conflict(tmp_path: Path) -> None:
    data = result_data()
    data["profile_evidence"]["requested"]["modules"]["hand_value"]["parameters"][
        "double_wind_pair_fu"
    ] = 2
    source = tmp_path / "conflict.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    process = run_reader(source)
    assert process.returncode == 1
    assert json.loads(process.stderr)["error"]["code"] == "profile_identity_conflict"


def test_node_reader_never_guesses_unknown_native_award_mapping(tmp_path: Path) -> None:
    data = result_data()
    data["awards"][0]["native"]["id"] = 10000
    source = tmp_path / "unknown-native.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    process = run_reader(source)
    assert process.returncode == 0, process.stderr
    award = json.loads(process.stdout)["results"][0]["awards"][0]
    assert award["native_binding"] is None
    assert award["native_mapping_verified"] is False


@pytest.mark.parametrize("suffix", [".json", ".jsonl"])
def test_exchange_reader_accepts_one_seat_and_opaque_module_roundtrip(tmp_path, suffix):
    import omi

    record = omi.NativeRecord(
        "synthetic-study",
        omi.RuleProfile(
            "example.study",
            "1",
            "study",
            1,
            {"id": "example.tiles", "revision": "1"},
            {},
        ),
        [{"seat": 0}],
        [omi.Event("study", 0, "study", {"tile": "joker"})],
        {"kind": "synthetic"},
        ["core.record", "example.study"],
    )
    path = tmp_path / ("study" + suffix)
    record.write(path)
    result = run_reader(path)
    assert result.returncode == 0, result.stderr
    header = json.loads(result.stdout)["header"]
    assert header["archive_verified"] is True
    assert header["players"] == 1 and header["event_count"] == 1


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["participants"][0].update(seat=1),
        lambda r: r["participants"].pop(),
        lambda r: r["events"][2].update(event_id="e1"),
        lambda r: r["events"][1].update(seq=8),
        lambda r: r["events"][1].update(data="not an object"),
        lambda r: r["events"][1].update(source=False),
        lambda r: r["analyses"].append({"event_ref": "unknown"}),
        lambda r: r["analyses"].extend([{"id": "x"}, {"id": "x"}]),
        lambda r: r["extensions"].extend(
            [{"id": "x", "version": "1", "scope": "annotation", "critical": False, "data": {}}] * 2
        ),
        lambda r: r.update(profiles=["other"]),
        lambda r: r.update(profiles=["core.record"] * 2),
        lambda r: r.update(source=[]),
        lambda r: r["rules"].update(provenance="not an object"),
        lambda r: r.update(record_id="r" * 257),
    ],
)
def test_non_python_reader_rejects_invalid_archival_links(tmp_path, change):
    data = json.loads((ROOT / "fixtures/riichi3/nuki-source-settlement.json").read_text())
    change(data)
    path = tmp_path / "synthetic.json"
    path.write_text(json.dumps(data))
    result = run_reader(path)
    assert result.returncode == 1
    assert not result.stdout
    assert json.loads(result.stderr)["error"]


def test_reader_distinguishes_unsupported_score_from_invalid_record(tmp_path):
    from omi import enrich_scores, read_record

    record = enrich_scores(read_record(ROOT / "fixtures/riichi3/nuki-source-settlement.json"))
    record.analyses.append({"type": "example.other", "score": {"format_version": "0.2.0-draft.1"}})
    path = tmp_path / "unavailable.json"
    record.write(path)
    result = run_reader(path)
    assert result.returncode == 0, result.stderr
    results = json.loads(result.stdout)["results"]
    assert len(results) == 1
    assert results[0]["status"] == "unsupported"
    assert results[0]["units_ref"] is None and results[0]["awards"] == []
    assert results[0]["totals"]["fu"] == {"state": "missing"}
