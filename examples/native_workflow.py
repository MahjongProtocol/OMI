"""Exercise native Fu policies, stable labels, explicit migration and sanma records.

Run with the scoring extra installed:
uv run --extra scoring python examples/native_workflow.py --output-dir /tmp/omi-native-demo
Output filenames must be unused; input archives and source assertions are preserved.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

from omi.catalog import label
from omi.io import (
    MAX_FILE_BYTES,
    encode_json,
    read_json,
    read_record,
    sha256_source_bytes,
    write_json,
    write_record,
)
from omi.migration import migrate_record
from omi.observation import observe
from omi.replay import replay
from omi.scoring import ScoreRequest, enrich_scores, score
from omi.types import CURRENT_FORMAT_VERSION, OMIError
from omi.validation import validate

ROOT = Path(__file__).resolve().parents[1]


def demonstrate(fixtures: Path, workspace: Path) -> dict[str, Any]:
    workspace.mkdir(parents=True, exist_ok=True)
    source = fixtures / "scoring/explicit-context-record.json"
    sanma_source = fixtures / "riichi3/nuki-source-settlement.json"
    targets = {
        "migrated": workspace / "migrated-native.jsonl",
        "migration_report": workspace / "migration-report.json",
        "enriched": workspace / "enriched-native.json",
        "fu2": workspace / "fu2-result.json",
        "fu4": workspace / "fu4-result.json",
    }
    if any(target.exists() for target in targets.values()):
        raise OMIError("demo.output_exists", "Use an output directory without existing demo files")
    results = []
    presentations = []
    for name in ("fu2", "fu4"):
        request = ScoreRequest.from_dict(
            read_json(fixtures / f"native-scoring/{name}-request.json")
        )
        result = score(request)
        if result.status != "success":
            raise OMIError(
                "demo.scoring_unavailable",
                "This demo requires successful native scoring; install the declared scoring "
                "extra and inspect the typed score result",
            )
        encoded = result.to_dict()
        if (
            encoded["format_version"] != CURRENT_FORMAT_VERSION
            or encoded["profile_evidence"]["substitution"]
        ):
            raise OMIError(
                "demo.profile_substitution", "Native scoring did not preserve the requested profile"
            )
        write_json(encoded, targets[name])
        results.append(encoded)
        presentations.append(
            [
                {
                    "concept_id": award["concept_id"],
                    "definition_ref": award["definition_ref"],
                    "labels": {
                        language: label(award["concept_id"], language)
                        for language in ("zh-Hans", "ja", "en")
                    },
                }
                for award in encoded["awards"]
            ]
        )
    if results[0]["totals"]["fu"] == results[1]["totals"]["fu"]:
        raise OMIError(
            "demo.fu_fixture", "The example fixture must exercise different actual Fu policies"
        )

    legacy = read_record(source)
    original_digest = sha256_source_bytes(source)
    migrated = migrate_record(legacy)
    for key in ("events", "source", "analyses"):
        if migrated.record.to_dict()[key] != legacy.to_dict()[key]:
            raise OMIError("demo.migration", "Migration changed original archive assertions")
    write_record(migrated.record, targets["migrated"])
    write_json(migrated.report.to_dict(), targets["migration_report"])
    enriched = enrich_scores(migrated.record)
    if [event.to_dict() for event in enriched.events] != [
        event.to_dict() for event in legacy.events
    ]:
        raise OMIError("demo.source_changed", "Enrichment changed source events")
    write_record(enriched, targets["enriched"])
    if sha256_source_bytes(source) != original_digest:
        raise OMIError("demo.source_changed", "The input archive was modified")

    sanma = read_record(sanma_source)
    validate(sanma).raise_for_errors()
    nuki_view = None
    for event, frame in zip(sanma.events, replay(sanma), strict=True):
        if event.type == "nuki":
            nuki_view = observe(frame, 2).to_dict()
    if nuki_view is None or nuki_view["players"] != 3 or len(nuki_view["hands"]) != 3:
        raise OMIError("demo.sanma", "Expected a three-player public North-extraction view")
    sanma_enriched = enrich_scores(sanma)
    sanma_scores = [
        item["score"]
        for item in sanma_enriched.analyses
        if item.get("type") == "scoring" and "score" in item
    ]
    if not sanma_scores or any(
        item["status"] != "unsupported" or item["payments"] is not None for item in sanma_scores
    ):
        raise OMIError(
            "demo.sanma_payment", "Three-player profiles must not fabricate hand value or payments"
        )
    return {
        "status": "passed",
        "format_version": CURRENT_FORMAT_VERSION,
        "fu_policy_results": results,
        "award_presentations": presentations,
        "migration": {
            "source_preserved": True,
            "source_scores_not_overwritten": True,
            "analyses_before": len(legacy.analyses),
            "analyses_after": len(enriched.analyses),
            "report": migrated.report.to_dict(),
        },
        "sanma": {
            "players": 3,
            "nuki_observation": nuki_view,
            "scoring_results": sanma_scores,
            "payment_engine_implemented": False,
        },
        "outputs": {name: str(target.resolve()) for name, target in targets.items()},
        "limitations": [
            "Experimental OMI integration profiles; no certified rulebook equivalence",
            "No complete game legality or robbed-North/kan adjudication",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    try:
        if args.output_dir is None:
            with tempfile.TemporaryDirectory(prefix="omi-native-example-") as directory:
                result = demonstrate(args.fixtures, Path(directory))
                result["outputs"] = {
                    "lifetime": "temporary demo workspace removed after verification"
                }
        else:
            result = demonstrate(args.fixtures, args.output_dir)
        output = encode_json(result, compact=True) + b"\n"
        if len(output) > MAX_FILE_BYTES:
            raise OMIError("output_size_limit", "Demo output exceeds the supported size limit")
        print(output.decode("utf-8"), end="")
        return 0
    except OMIError as error:
        import sys

        print(json.dumps({"error": error.to_dict()}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
