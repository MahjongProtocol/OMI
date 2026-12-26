"""Language-neutral cases for authors of third-party archive readers."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import omi

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "conformance"


def test_exchange_vectors_cover_distinct_scopes_and_both_bindings(tmp_path):
    cases = json.loads((VECTORS / "cases.json").read_text())["cases"]
    assert {item["scope"] for item in cases} == {"archive", "replay", "invalid"}
    assert len({item["name"] for item in cases}) == len(cases)
    assert len([case for case in cases if case["scope"] == "archive"]) >= 3
    node = shutil.which("node")
    for item in cases:
        path = VECTORS / item["file"]
        raw = json.loads(path.read_text())
        archive = omi.validate_archive(raw)
        assert archive.valid == (item["scope"] != "invalid"), item["name"]
        if not archive.valid:
            assert archive.issues[0].code == item["error"]
        else:
            record = omi.read_record(path)
            assert record.rules.players == item["players"]
            assert record.rules.family == item["family"]
            assert len(record.events) == item["events"]
            assert record.to_dict() == raw
            replay = omi.validate(record)
            assert replay.valid == (item["scope"] == "replay")
            if replay.valid:
                assert omi.audit_learning(record).valid
                assert omi.audit_shapes(record).valid
                view = next(omi.iter_decisions(record))["observation"]
                assert view == json.loads((VECTORS / item["first_view"]).read_text())
                assert view["revision"] == 3
            else:
                with pytest.raises(omi.OMIError):
                    next(omi.iter_visible_events(record, 0))
                assert not omi.build_dataset([record]).samples
            copy = tmp_path / (item["name"] + ".jsonl")
            omi.write_record(record, copy)
            assert omi.read_record(copy).to_dict() == raw
        if node:
            for variant in [path, copy] if archive.valid else [path]:
                p = subprocess.run(
                    [node, ROOT / "examples/interop/read_native.mjs", variant],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                assert (p.returncode == 0) == archive.valid, item["name"]
                if archive.valid:
                    out = json.loads(p.stdout)
                    assert out["header"]["event_count"] == item["events"]
                    assert out["rule_snapshot"] == raw["rules"]
                    assert not out["execution_support_checked"]
                else:
                    assert json.loads(p.stderr)["error"]["code"] == item["error"]


def test_same_face_vectors_share_inputs_but_have_distinct_exact_labels():
    records = [omi.read_record(VECTORS / f"riichi-{kind}.json") for kind in ("draw", "held")]
    views = [next(omi.iter_decisions(r)) for r in records]
    assert views[0]["observation"] == views[1]["observation"]
    assert [v["action"]["tsumogiri"] for v in views] == [True, False]
    assert all(v["action"]["tile"] == "7m" for v in views)
    assert all(omi.audit_copies(r).valid for r in records)
    assert all(len(list(omi.iter_transitions(r, 0, scope="game"))) == 1 for r in records)


def test_rule_revision_two_vector_exercises_claims_and_separate_ledger():
    record = omi.read_record(VECTORS / "double-chankan.json")
    assert record.rules.modules["record"]["revision"] == "2"
    assert omi.audit_copies(record).valid
    assert omi.audit_shapes(record).valid
    values = omi.enrich_scores(record, derive_conditions=True, hand_value_only=True)
    assert [
        x["score"]["totals"]["han"]["value"] for x in values.analyses if x.get("type") == "scoring"
    ] == [6, 5]
    assert omi.ron_ledger(record)["hands"][0]["matches_source"] is True
    ledger = omi.chip_ledger(record, responsibility={"e16": None, "e17": None})
    assert ledger["net_chips_x2"] == [0, -10, 8, 2]
    roles = omi.training_bundle(record)["decisions"]
    assert roles[-1]["event_ref"] == roles[-2]["event_ref"] == "e15"
    assert roles[-1]["revision"] == roles[-2]["revision"] == 16
    assert len(roles[-1]["action"]) == 1


def test_node_and_python_reject_modified_configured_profile(tmp_path):
    raw = json.loads((VECTORS / "double-chankan.json").read_text())
    raw["rules"]["modules"]["match"]["parameters"]["length"] = "east"
    assert not omi.validate_archive(raw).valid
    node = shutil.which("node")
    if node is None:
        pytest.skip("node required")
    path = tmp_path / "mismatch.json"
    path.write_text(json.dumps(raw))
    p = subprocess.run(
        [node, ROOT / "examples/interop/read_native.mjs", path], capture_output=True, check=False
    )
    assert (
        p.returncode == 1 and json.loads(p.stderr)["error"]["code"] == "profile_identity_conflict"
    )
