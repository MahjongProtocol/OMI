"""Verify native CLI/SDK exchange journeys from an unrelated working directory.

Requires local Node.js for the independent exchange/label reader. --core-only
checks typed provider unavailability and never installs the scoring extra.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from importlib.resources import files
from pathlib import Path
from typing import Any

from omi import audit_learning, iter_decisions, iter_outcomes, iter_transitions, iter_visible_events
from omi.catalog import label
from omi.io import read_json, read_jsonl, read_record, write_json
from omi.types import CURRENT_FORMAT_VERSION, FORMAT_VERSION

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-only", action="store_true")
    args = parser.parse_args()
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Local Node.js is required to verify independent exchange")
    with tempfile.TemporaryDirectory(prefix="omi-native-verification-") as directory:
        workspace = Path(directory)

        def cli(*arguments: str | Path, expected: int = 0) -> dict[str, Any]:
            process = subprocess.run(
                [sys.executable, "-m", "omi", *map(str, arguments)],
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
            )
            assert process.returncode == expected, process.stderr
            if expected == 0:
                assert not process.stderr, process.stderr
            else:
                assert "error" in json.loads(process.stderr)
            return json.loads(process.stdout) if process.stdout else {}

        def node_read(source: Path, language: str = "zh-Hans") -> dict[str, Any]:
            process = subprocess.run(
                [
                    node,
                    str(ROOT / "examples/interop/read_native.mjs"),
                    str(source),
                    "--language",
                    language,
                    "--resources",
                    str(files("omi.resources")),
                ],
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
            )
            assert process.returncode == 0, process.stderr
            assert not process.stderr
            data = json.loads(process.stdout)
            assert data["conformance"] == "exchange-and-label-lookup-only"
            assert data["scoring_verified"] is False
            assert data["execution_support_checked"] is False
            return data

        capabilities = cli("capabilities")
        assert capabilities["format_version"] == FORMAT_VERSION
        assert capabilities["current_format_version"] == CURRENT_FORMAT_VERSION
        profiles = cli("rules", "list")["profiles"]
        sanma_support = next(item for item in profiles if item["players"] == 3)
        assert sanma_support["operations"]["record"]["supported"]
        assert not sanma_support["operations"]["hand_value"]["supported"]
        assert not sanma_support["operations"]["settlement"]["supported"]
        profile = cli("rules", "show", "riichi4-fu2")["profile"]
        assert profile["modules"]["hand_value"]["parameters"]["double_wind_pair_fu"] == 2
        languages = cli("catalog", "labels", "omi.riichi.award.riichi")["labels"]
        assert set(languages) == {"zh-Hans", "ja", "en"}
        binding = cli(
            "catalog",
            "lookup",
            "--provider",
            "mahjong-python",
            "--provider-version",
            "2.0.0",
            "--native-id",
            "1",
        )["binding"]
        assert binding["concept_id"] == "omi.riichi.award.riichi"

        exchange = ROOT / "conformance"
        assert cli("validate", exchange / "flower-replacement.json", "--archive-only")["valid"]
        claimed = exchange / "double-chankan.json"
        assert cli("validate", claimed, "--copies", "--shapes", "--learning")["valid"]
        assert node_read(claimed)["header"]["archive_verified"]
        pack = cli(
            "export", claimed, "--format", "seat-streams", "--objective", "1146", "--chip-pt", "3"
        )
        assert pack["objective"]["chip_pt"] == 3
        assert pack["decisions"][-1]["revision"] == pack["decisions"][-2]["revision"]
        policy = subprocess.run(
            [node, str(ROOT / "examples/interop/local_policy.mjs"), sys.executable],
            cwd=workspace,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        assert json.loads(policy.stdout)["verified"]
        controlled = exchange / "riichi-held.json"
        assert cli("validate", controlled, "--shapes", "--copies", "--learning")["valid"]
        sample = read_record(controlled)
        options = sample.analyses[0]["candidates"]["value"]
        sample.analyses.append(
            {
                "type": "learning.prediction.experimental.v1",
                "event_ref": "e2",
                "actor": 0,
                "metric": "selection_probability",
                "model_ref": {"id": "example.equal", "revision": "1"},
                "perspective": "actor",
                "scale": 2,
                "entries": [{"action": option, "amount": 1} for option in options],
            }
        )
        audit_learning(sample).raise_for_errors()
        (transition,) = iter_transitions(sample, 0, scope="game")
        assert transition["decision"]["observation"] == read_json(
            exchange / "riichi-before-discard.json"
        )
        assert transition["terminated"] == {"state": "known", "value": True}
        assert transition["decision"]["predictions"][0]["scale"] == 2

        source = ROOT / "fixtures/mjai/mortal-normal.jsonl"
        native = workspace / "native.jsonl"
        cli(
            "convert",
            source,
            "--dialect",
            "mortal-event-v1",
            "--rules",
            "builtin:riichi4-reference",
            "--output",
            native,
        )
        assert cli("validate", native)["valid"]
        views = cli("observe", native, "--player", "0")["observations"]
        assert all(view["profile"] == "riichi4.conservative-player-view.v2" for view in views)
        assert all(view["players"] == 4 for view in views)
        training_dir = workspace / "training"
        summary = cli(
            "export", native, "--format", "observed-discards-jsonl", "--output", training_dir
        )
        assert summary["summary"] == {"samples": 1, "skipped": 2}
        manifest = read_json(training_dir / "manifest.json")
        rows = read_jsonl(training_dir / manifest["shards"][0]["file"])
        assert rows[0]["sample"]["observation"] == views[2]
        training = read_record(native)
        training.analyses.extend(
            [
                {
                    "type": "learning.decision.experimental.v1",
                    "event_ref": training.events[2].event_id,
                    "actor": 0,
                    "basis": "source",
                    "resolution": "applied",
                    "candidates": {"state": "missing"},
                    "response": {"state": "known", "value": rows[0]["sample"]["action"]},
                },
                {
                    "type": "learning.outcome.experimental.v1",
                    "event_ref": training.events[-1].event_id,
                    "basis": "simulation",
                    "policy_ref": {"id": "synthetic.match", "revision": "1"},
                    "measures": {"total_pt": {"state": "missing"}},
                },
            ]
        )
        first = next(iter_decisions(training))
        assert first["observation"] == views[2]
        assert first["revision"] == 3
        assert list(iter_visible_events(training, 0))[2]["event"] == views[2]["history"][-1]
        assert list(iter_outcomes(training))[-1]["results"] == training.analyses[-1:]
        exported = workspace / "roundtrip.jsonl"
        export_report = cli("export", native, "--dialect", "mortal-event-v1", "--output", exported)[
            "report"
        ]
        assert read_jsonl(source) == read_jsonl(exported)
        exchanged = node_read(native)
        assert exchanged["header"]["format_version"] == CURRENT_FORMAT_VERSION
        assert exchanged["rule_snapshot"] == read_record(native).rules.to_dict()

        legacy = workspace / "legacy.json"
        cli(
            "convert",
            source,
            "--dialect",
            "mortal-event-v1",
            "--rules",
            "builtin:riichi4-standard",
            "--output",
            legacy,
        )
        before = read_record(legacy).to_dict()
        migrated = workspace / "migrated.jsonl"
        migration_report = workspace / "migration-report.json"
        cli("migrate", legacy, "--output", migrated, "--report-output", migration_report)
        after = read_record(migrated).to_dict()
        assert after["format_version"] == CURRENT_FORMAT_VERSION
        for field in ("events", "source", "analyses"):
            assert after[field] == before[field]
        assert read_record(legacy).to_dict() == before
        assert read_json(migration_report)["items"]

        sanma = ROOT / "fixtures/riichi3/nuki-source-settlement.json"
        assert cli("validate", sanma)["valid"]
        sanma_view = cli("observe", sanma, "--player", "2", "--event-index", "3")["observations"][0]
        assert sanma_view["players"] == 3 and len(sanma_view["hands"]) == 3
        enriched_sanma = workspace / "sanma-enriched.json"
        cli("enrich", sanma, "--output", enriched_sanma)
        sanma_scores = [
            item["score"]
            for item in read_record(enriched_sanma).analyses
            if item.get("type") == "scoring" and "score" in item
        ]
        assert sanma_scores and all(
            item["status"] == "unsupported" and item["payments"] is None for item in sanma_scores
        )

        score_summary = []
        for policy in ("fu2", "fu4"):
            scored = cli(
                "score",
                ROOT / f"fixtures/native-scoring/{policy}-request.json",
                expected=1 if args.core_only else 0,
            )
            if args.core_only:
                assert scored["status"] == "unsupported"
                assert scored["payments"] is None
                assert any(issue["code"] == "dependency_missing" for issue in scored["issues"])
                score_summary.append({"policy": policy, "status": scored["status"]})
                continue
            assert scored["status"] == "success"
            assert scored["profile_evidence"]["substitution"] is False
            result_file = workspace / f"{policy}-result.json"
            write_json(scored, result_file)
            identity_sequences = []
            for language in ("zh-Hans", "ja", "en"):
                read = node_read(result_file, language)["results"][0]
                assert read["profile_ref"] == scored["profile_ref"]
                identity_sequences.append(
                    [(item["concept_id"], item["definition_ref"]) for item in read["awards"]]
                )
                for item in read["awards"]:
                    assert item["label"] == label(item["concept_id"], language)
            assert identity_sequences[0] == identity_sequences[1] == identity_sequences[2]
            score_summary.append(
                {
                    "policy": policy,
                    "status": scored["status"],
                    "fu": scored["totals"]["fu"],
                    "profile_ref": scored["profile_ref"],
                }
            )
        if not args.core_only:
            assert score_summary[0]["fu"] != score_summary[1]["fu"]
            process = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "examples/native_workflow.py"),
                    "--output-dir",
                    str(workspace / "demo"),
                ],
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
            )
            assert process.returncode == 0, process.stderr
            assert json.loads(process.stdout)["status"] == "passed"
        print(
            json.dumps(
                {
                    "status": "passed",
                    "format_version": CURRENT_FORMAT_VERSION,
                    "core_only": args.core_only,
                    "native_observations": len(views),
                    "archive_and_learning": "passed",
                    "source_events_roundtrip": "equal",
                    "external_rules_requirement_report": export_report,
                    "migration_source_assertions": "preserved",
                    "fu_policies": score_summary,
                    "sanma_record": "validated-without-payment-engine",
                    "independent_reader": "exchange-and-label-lookup-only",
                    "independent_scoring_verification": False,
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
