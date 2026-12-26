"""Exercise documented local CLI and SDK journeys using temporary outputs."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    import omi
    from omi.io import read_json, read_jsonl, read_record

    with tempfile.TemporaryDirectory(prefix="omi-quickstart-") as directory:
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

        capabilities = cli("capabilities")
        assert not capabilities["network"] and not capabilities["full_game_legality"]
        source = ROOT / "fixtures/mjai/mortal-normal.jsonl"
        normal = workspace / "normal.omi.jsonl"
        cli(
            "convert",
            source,
            "--dialect",
            "mortal-event-v1",
            "--rules",
            "builtin:riichi4-standard",
            "--output",
            normal,
            "--report-output",
            workspace / "conversion.json",
        )
        validation = cli("validate", normal)
        assert validation["valid"]
        assert validation["checked_levels"] == ["schema", "references", "replay"]
        summary = cli("inspect", normal)
        views = cli("observe", normal, "--player", "0")["observations"]
        assert len(views) == summary["event_count"]
        assert all(view["history_limit"] == 128 for view in views)
        exported = workspace / "roundtrip.mjai.jsonl"
        cli("export", normal, "--dialect", "mortal-event-v1", "--output", exported)
        assert read_jsonl(source) == read_jsonl(exported)
        samples = cli("export", normal, "--format", "observed-discards")
        assert samples["samples"]

        scored = cli("score", ROOT / "fixtures/scoring/riichi-ron.json")
        assert (scored["han"], scored["fu"], scored["payments"]["main"]) == (1, 40, 1300)
        bonus = cli("score", ROOT / "fixtures/scoring/riichi-ron-ura.json")
        assert (bonus["han"], bonus["fu"], bonus["payments"]["main"]) == (2, 40, 2600)
        missing = cli("score", ROOT / "fixtures/scoring/riichi-missing-ura.json", expected=1)
        assert missing["status"] == "insufficient_information"
        assert missing["payments"] is None

        enriched = workspace / "enriched.json"
        original = workspace / "original.json"
        cli(
            "convert",
            ROOT / "fixtures/mjai/original-scoring.jsonl",
            "--dialect",
            "mjai-original-v1",
            "--rules",
            "builtin:riichi4-standard",
            "--output",
            original,
        )
        cli("enrich", original, "--output", enriched)
        source_result = cli("report", enriched)["score_results"][0]["source_result"]
        assert source_result["han"] == {"state": "known", "value": 2}
        assert source_result["fu"] == {"state": "known", "value": 30}
        report = workspace / "report.md"
        cli("report", enriched, "--format", "markdown", "--output", report)
        assert "Scoring results" in report.read_text()
        cli("export", enriched, "--dialect", "mjai-original-v1", expected=1)
        downgrade = cli(
            "export", enriched, "--dialect", "mjai-original-v1", "--loss-policy", "allow"
        )
        assert any(
            item["status"] == "dropped_with_consent" for item in downgrade["report"]["items"]
        )

        conflict = workspace / "conflict.json"
        cli("enrich", ROOT / "fixtures/scoring/explicit-context-record.json", "--output", conflict)
        conflict_report = cli("report", conflict)
        assert conflict_report["score_results"][0]["analyses"][0]["conflicts"]
        calculated = read_record(conflict).analyses[0]["score"]
        assert calculated["status"] == "success"

        imported = omi.import_mjai(source, dialect="mortal-event-v1", rules=omi.RuleSet.default())
        omi.validate(imported.record).raise_for_errors()
        assert omi.build_dataset([imported.record]).samples
        assert (
            omi.score(
                omi.ScoreRequest.from_dict(read_json(ROOT / "fixtures/scoring/riichi-ron.json"))
            ).payments["main"]
            == 1300
        )

        for example, input_path in [
            ("inspect_record.py", normal),
            ("scoring_report.py", ROOT / "fixtures/scoring/riichi-ron.json"),
            ("export_observations.py", normal),
        ]:
            process = subprocess.run(
                [sys.executable, str(ROOT / "examples" / example), str(input_path)],
                cwd=workspace,
                capture_output=True,
                text=True,
                check=True,
            )
            json.loads(process.stdout)
            assert not process.stderr

        print(
            json.dumps(
                {
                    "status": "passed",
                    "format_version": omi.FORMAT_VERSION,
                    "events": summary["event_count"],
                    "observations": len(views),
                    "discard_samples": len(samples["samples"]),
                    "scoring": {"han": 1, "fu": 40, "ron_points": 1300},
                    "missing_ura": missing["status"],
                    "roundtrip": "equal",
                    "source_conflict": "preserved_and_reported",
                    "examples": 3,
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
