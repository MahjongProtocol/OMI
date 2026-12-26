"""Local command-line tools with machine-readable results and explicit scope."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

from omi.io import MAX_FILE_BYTES, encode_json
from omi.objective import Objective
from omi.rules import RuleProfile
from omi.types import FORMAT_VERSION, OMIError, Record, RuleSet

if TYPE_CHECKING:
    from omi.types import NativeRecord

_DIALECTS = ("mjai-original-v1", "mortal-event-v1", "riichilab-log-v1")
_LEVELS = ("schema", "references", "replay")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="omi", description="Experimental, offline Mahjong interoperability tools."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Summarize a local OMI archive.")
    inspect.add_argument("input", type=Path)

    convert = commands.add_parser("convert", help="Import one explicitly selected mjai dialect.")
    convert.add_argument("input", type=Path)
    convert.add_argument("--dialect", choices=_DIALECTS, required=True)
    convert.add_argument(
        "--rules", required=True, help="Local rule snapshot JSON or explicit builtin:NAME"
    )
    convert.add_argument("--output", type=Path)
    convert.add_argument("--report-output", type=Path)

    validate = commands.add_parser("validate", help="Check selected structural/transition layers.")
    validate.add_argument("input", type=Path)
    validate.add_argument(
        "--levels", help="Comma-separated check layers (default schema,references,replay)"
    )

    validate.add_argument(
        "--shapes", action="store_true", help="Audit riichi waits and winning shapes."
    )
    validate.add_argument(
        "--archive-only",
        action="store_true",
        help="Native envelope and links across families, without execution.",
    )
    validate.add_argument(
        "--learning", action="store_true", help="Audit decision and outcome evidence."
    )
    validate.add_argument("--copies", action="store_true", help="Audit complete source tile IDs.")

    observe = commands.add_parser("observe", help="Project causal, allowlisted actor observations.")
    observe.add_argument("input", type=Path)
    observe.add_argument("--player", type=int, required=True)
    observe.add_argument(
        "--event-index", type=int, help="Zero-based position; otherwise all frames"
    )
    observe.add_argument("--output", type=Path)

    score = commands.add_parser("score", help="Score an explicit complete local hand request.")
    score.add_argument("input", type=Path)
    score.add_argument("--output", type=Path)

    enrich = commands.add_parser("enrich", help="Add independent scoring analyses to an archive.")
    enrich.add_argument("input", type=Path)
    enrich.add_argument("--output", type=Path)
    enrich.add_argument(
        "--derive-conditions",
        action="store_true",
        help="Assume complete native four-player histories.",
    )
    enrich.add_argument(
        "--hand-value-only",
        action="store_true",
        help="Compute native hand values without payments.",
    )

    agent = commands.add_parser(
        "agent", help="Offline single-seat JSONL session on stdin and stdout."
    )
    agent.add_argument("--rules", required=True)
    agent.add_argument("--player", required=True, type=int)
    settle = commands.add_parser(
        "settle", help="Evaluate an explicit objective on adjudicated final scores."
    )
    settle.add_argument("input", type=Path)
    settle.add_argument("--final-scores", type=int, nargs="+", required=True)
    settle.add_argument("--net-chips-x2", type=int, nargs="+")
    settle.add_argument("--output", type=Path)
    export = commands.add_parser("export", help="Export mjai, observed discards or seat streams.")
    for tool in (agent, settle, export):
        tool.add_argument(
            "--objective",
            required=tool is settle,
            help="1146, 2246, 15-5, 10-5, or an objective JSON file",
        )
        tool.add_argument("--chip-pt", type=int, help="PT per chip for a named placement preset")

    export.add_argument("input", type=Path)
    export.add_argument(
        "--format",
        choices=("mjai", "observed-discards", "observed-discards-jsonl", "seat-streams"),
        default="mjai",
    )
    export.add_argument("--dialect", choices=_DIALECTS)
    export.add_argument("--loss-policy", choices=("fail", "allow"), default="fail")
    export.add_argument("--output", type=Path)
    export.add_argument("--report-output", type=Path)

    report = commands.add_parser("report", help="Produce an offline record report.")
    report.add_argument("input", type=Path)
    report.add_argument("--format", choices=("json", "markdown"), default="json")
    report.add_argument("--output", type=Path)
    commands.add_parser(
        "capabilities", help="Describe implemented boundaries and optional features."
    )
    migrate = commands.add_parser(
        "migrate", help="Explicitly migrate a local archive without changing rules."
    )
    migrate.add_argument("input", type=Path)
    migrate.add_argument(
        "--rules", help="Optional matching native profile; migration cannot change semantics"
    )
    migrate.add_argument("--output", type=Path, required=True)
    migrate.add_argument("--report-output", type=Path, required=True)

    rules = commands.add_parser("rules", help="Inspect finite local semantic rule profiles.")
    rule_commands = rules.add_subparsers(dest="rules_command", required=True)
    rule_commands.add_parser("list", help="List built-in profiles and per-operation support.")
    compose = rule_commands.add_parser("compose", help="Create a riichi record revision 2 profile.")
    compose.add_argument("--players", choices=(3, 4), type=int, default=4)
    compose.add_argument("--no-red", action="store_true")
    compose.add_argument("--record-only", action="store_true")
    compose.add_argument("--rob-north", action="store_true")
    compose.add_argument("--no-rob-added-kan", action="store_true")
    compose.add_argument("--kan-dora", choices=("immediate", "delayed_open"), default="immediate")
    compose.add_argument(
        "--dealer-first-discard", choices=("actual", "always_hand"), default="actual"
    )
    compose.add_argument("--match", type=Path, help="Public match parameters as JSON")
    compose.add_argument("--hand", type=Path, help="Hand value overrides as JSON")
    compose.add_argument("--output", type=Path)
    rule_show = rule_commands.add_parser(
        "show", help="Show an exact built-in or local profile snapshot."
    )
    rule_show.add_argument("profile", help="Built-in profile name/id or local JSON path")

    catalog = commands.add_parser(
        "catalog", help="Look up stable award identities and presentation labels."
    )
    catalog_commands = catalog.add_subparsers(dest="catalog_command", required=True)
    lookup = catalog_commands.add_parser(
        "lookup", help="Look up an exact concept or native provider code."
    )
    lookup.add_argument("concept", nargs="?")
    lookup.add_argument("--provider")
    lookup.add_argument("--provider-version")
    lookup.add_argument("--native-id", type=int)
    lookup.add_argument("--binding-revision", default="1")
    labels = catalog_commands.add_parser(
        "labels", help="Display labels without changing canonical identity."
    )
    labels.add_argument("concept")
    labels.add_argument("--language")
    labels.add_argument("--fallback", default="en")
    return parser


def _emit(data: Any, *, error: bool = False) -> None:
    output = _bounded_json(data)
    (sys.stderr if error else sys.stdout).write(output.decode("utf-8"))


def _bounded_json(data: Any) -> bytes:
    output = encode_json(data, compact=True) + b"\n"
    if len(output) > MAX_FILE_BYTES:
        raise OMIError("output_size_limit", "JSON output exceeds the supported size limit")
    return output


def _check_outputs(source: Path, *outputs: Path | None) -> None:
    seen = [source]
    for output in outputs:
        if output is None:
            continue
        for other in seen:
            same_path = output.resolve() == other.resolve()
            same_file = output.exists() and other.exists() and output.samefile(other)
            if same_path or same_file:
                raise OMIError(
                    "cli.output_conflict", "Output must differ from input and other output files"
                )
        seen.append(output)


def _save_json(data: Any, target: Path | None) -> Any:
    if target is None:
        return data
    from omi.io import write_text

    write_text(_bounded_json(data).decode("utf-8"), target)
    return {"output": str(target.resolve())}


def _load_rules(value: str) -> RuleSet | RuleProfile:
    if value == "builtin:riichi4-standard":
        return RuleSet.default()
    if value.startswith("builtin:"):
        return RuleProfile.builtin(value.removeprefix("builtin:"))
    from omi.io import read_json

    raw = read_json(Path(value))
    if isinstance(raw, dict) and "modules" in raw:
        return RuleProfile.from_dict(raw)
    return RuleSet.from_dict(raw)


def _levels(value: str) -> tuple[str, ...]:
    levels = tuple(value.split(","))
    if (
        not levels
        or any(level not in _LEVELS for level in levels)
        or len(set(levels)) != len(levels)
    ):
        raise OMIError("cli.levels", "Use unique comma-separated schema,references,replay layers")
    return levels


def _summary(record: Record | NativeRecord) -> dict[str, Any]:
    rules = record.rules.to_dict()
    revision_key = "revision" if "revision" in rules else "version"
    return {
        "format": "omi",
        "format_version": record.to_dict()["format_version"],
        "record_id": record.record_id,
        "rules": {"id": rules["id"], revision_key: rules[revision_key]},
        "profiles": record.profiles,
        "participant_count": len(record.participants),
        "event_count": len(record.events),
        "event_types": dict(sorted(Counter(event.type for event in record.events).items())),
        "analysis_count": len(record.analyses),
        "extension_count": len(record.extensions),
    }


def _capabilities() -> dict[str, Any]:
    from omi.types import CURRENT_FORMAT_VERSION

    return {
        "status": "experimental",
        "format_version": FORMAT_VERSION,
        "current_format_version": CURRENT_FORMAT_VERSION,
        "supported_format_versions": [FORMAT_VERSION, CURRENT_FORMAT_VERSION],
        "network": False,
        "full_game_legality": False,
        "archive_bindings": ["json", "jsonl"],
        "validation_levels": list(_LEVELS),
        "archive_only": {"version": CURRENT_FORMAT_VERSION, "executes_rules": False},
        "optional_audits": ["copies", "shapes", "learning"],
        "agent": {
            "protocol": "riichi.local-agent.v1",
            "transport": "stdio-jsonl",
            "legal_actions": "host-supplied",
        },
        "riichi": {"record_revisions": ["1", "2"], "red_fives": [True, False], "players": [3, 4]},
        "learning": {
            "objectives": ["1146", "2246", "15-5", "10-5"],
            "branches": "learning.branches.experimental.v1",
            "forecasts": "learning.forecast.experimental.v1",
            "compact": "learning.seat-streams.experimental.v1",
            "decisions": "learning.decision.experimental.v1",
            "outcomes": "learning.outcome.experimental.v1",
            "transitions": "learning.recorded-transition.experimental.v1",
            "predictions": "learning.prediction.experimental.v1",
            "conditioned_predictions": "learning.prediction.experimental.v2",
            "episode_scopes": ["hand", "game"],
            "legal_actions_generated": False,
            "full_visible_stream": True,
        },
        "validation_scope": {
            "schema": "shape only",
            "references": "local identity and order checks",
            "replay": "bounded riichi transitions for declared three- and four-player profiles",
        },
        "adapters": {"mjai": {"import": list(_DIALECTS), "export": list(_DIALECTS)}},
        "rules": [f"{RuleSet.default().id}@{RuleSet.default().version}"],
        "rule_profiles": _rule_profiles(),
        "observation": "riichi4.conservative-player-view.v1",
        "native_observations": [
            "riichi4.conservative-player-view.v2",
            "riichi3.conservative-player-view.v1",
        ],
        "catalog": {
            "revision": "1",
            "languages": ["zh-Hans", "ja", "en"],
            "implies_execution": False,
        },
        "dataset": "observed discards as bounded JSON or sharded JSONL; reactions excluded",
        "scoring": {
            "provider": "mahjong-python",
            "dependency_installed": importlib.util.find_spec("mahjong") is not None,
            "dependency_optional": True,
            "scope": "declared supported complete riichi4 hand contexts",
            "statuses": [
                "success",
                "invalid_hand",
                "no_yaku",
                "insufficient_information",
                "unsupported",
            ],
        },
        "unimplemented": [
            "online platform connectors",
            "legal action generation",
            "furiten and ron legality",
            "full game simulation",
            "complete RL trajectories from incomplete source records",
            "Chinese competition scoring",
            "three-player hand value and payments",
            "robbed closed kan and independent claim eligibility",
            "accredited or globally adopted standard",
        ],
    }


def _profile_entry(name: str, profile: RuleProfile) -> dict[str, Any]:
    from omi.rules import operation_issues

    operations = {}
    for operation in ("record", "hand_value", "settlement"):
        issues = operation_issues(profile, operation)
        operations[operation] = {
            "supported": not issues,
            "issues": [issue.to_dict() for issue in issues],
        }
    return {
        "name": name,
        "profile_ref": {"id": profile.id, "revision": profile.revision},
        "players": profile.players,
        "operations": operations,
    }


def _rule_profiles() -> list[dict[str, Any]]:
    from omi.rules import BUILTIN_PROFILES

    return [_profile_entry(name, RuleProfile.builtin(name)) for name in BUILTIN_PROFILES]


def _rules_command(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    if args.rules_command == "compose":
        from omi.io import read_json
        from omi.rules import riichi_rules

        for path in (args.hand, args.match):
            if path is not None:
                _check_outputs(path, args.output)

        def fields(path: Path | None) -> dict[str, Any] | None:
            if path is None:
                return None
            raw = read_json(path)
            if not isinstance(raw, dict):
                raise OMIError("cli.rules", "Expected a parameter object")
            return raw

        profile = riichi_rules(
            players=args.players,
            red_fives=not args.no_red,
            scoring=False if args.record_only else None,
            rob_added_kan=not args.no_rob_added_kan,
            rob_north=args.rob_north,
            kan_dora=args.kan_dora,
            dealer_first_discard=args.dealer_first_discard,
            hand=fields(args.hand),
            match=fields(args.match),
        )
        return _save_json(profile.to_dict(), args.output), 0
    if args.rules_command == "list":
        return {"profiles": _rule_profiles()}, 0
    from omi.rules import BUILTIN_PROFILES

    value = args.profile.removeprefix("builtin:")
    profile = (
        RuleProfile.builtin(value)
        if value in BUILTIN_PROFILES or value.startswith("omi.")
        else RuleProfile.load(Path(value))
    )
    return {"profile": profile.to_dict(), "capabilities": _profile_entry(value, profile)}, 0


def _catalog_command(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    from omi.catalog import award_concept, label, load_catalog, resolve_native_award

    if args.catalog_command == "labels":
        concept = award_concept(args.concept)
        languages = (args.language,) if args.language else ("zh-Hans", "ja", "en")
        return {
            "concept_id": concept["id"],
            "labels": {
                language: label(args.concept, language, args.fallback) for language in languages
            },
            "fallback": args.fallback,
        }, 0
    native_fields = (args.provider, args.provider_version, args.native_id)
    if args.concept is not None:
        if any(field is not None for field in native_fields):
            raise OMIError(
                "cli.catalog", "Choose a concept lookup or an explicit provider/native-code lookup"
            )
        concept = award_concept(args.concept)
        definitions = [
            entry
            for entry in load_catalog("awards")["definitions"]
            if entry["concept_id"] == args.concept
        ]
        return {"concept": concept, "definitions": definitions}, 0
    if any(field is None for field in native_fields):
        raise OMIError(
            "cli.catalog", "Native lookup requires --provider, --provider-version and --native-id"
        )
    binding = resolve_native_award(
        args.provider, args.provider_version, args.native_id, args.binding_revision
    )
    return {"binding": binding, "resolved": binding is not None}, 0 if binding is not None else 1


def _report(record: Record | NativeRecord) -> dict[str, Any]:
    from omi.validation import validate

    return {
        "title": "OMI offline record report",
        "summary": _summary(record),
        "validation": validate(record).to_dict(),
        "analysis_summary": {
            "count": len(record.analyses),
            "source_results_preserved": True,
        },
        "score_results": _score_results(record),
        "unlinked_scoring_analyses": [
            _scoring_analysis(analysis)
            for analysis in record.analyses
            if analysis.get("type") == "scoring" and "event_ref" not in analysis
        ],
        "limitations": [
            "OMI is an experimental specification and local reference implementation.",
            "Schema, replay and scoring do not establish full game legality.",
            "Derived scoring analyses are separate from archived source results.",
        ],
    }


def _scoring_analysis(analysis: dict[str, Any]) -> dict[str, Any]:
    """Keep result details and provenance without source payloads or private inputs."""
    result = {
        key: copy.deepcopy(analysis[key])
        for key in (
            "type",
            "format_version",
            "event_ref",
            "status",
            "issues",
            "conflicts",
            "conflicts_checked",
        )
        if key in analysis
    }
    score = analysis.get("score")
    if isinstance(score, dict):
        result["score"] = {
            key: copy.deepcopy(score[key])
            for key in (
                "status",
                "han",
                "fu",
                "yaku",
                "bonuses",
                "yakuman_multiplier",
                "payments",
                "fu_details",
                "decomposition",
                "knowledge",
                "issues",
                "provider",
                "rules",
                "type",
                "format_version",
                "profile_ref",
                "module_refs",
                "units_ref",
                "awards",
                "totals",
                "fu_trace",
                "profile_evidence",
            )
            if key in score
        }
    provenance = analysis.get("provenance")
    if isinstance(provenance, dict):
        result["provenance"] = {
            key: copy.deepcopy(provenance[key])
            for key in ("kind", "provider", "rules", "input_basis")
            if key in provenance
        }
    return result


def _score_results(record: Record | NativeRecord) -> list[dict[str, Any]]:
    results = []
    for event in record.events:
        if event.type != "win":
            continue
        source = event.data.get("source_result", {})
        analyses = [
            _scoring_analysis(analysis)
            for analysis in record.analyses
            if analysis.get("type") == "scoring" and analysis.get("event_ref") == event.event_id
        ]
        results.append(
            {
                "event_ref": event.event_id,
                "actor": event.data["actor"],
                "target": event.data["target"],
                "source_result": {
                    key: copy.deepcopy(source.get(key, {"state": "missing"}))
                    for key in ("yaku", "han", "fu")
                },
                "source_settlement": {
                    key: {"state": "known", "value": copy.deepcopy(event.data[key])}
                    if key in event.data
                    else {"state": "missing"}
                    for key in ("scores", "deltas")
                },
                "analysis_state": "known" if analyses else "missing",
                "analyses": analyses,
            }
        )
    return results


def _markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    validation = report["validation"]
    lines = [
        "# OMI offline record report",
        "",
        f"Events: {summary['event_count']}; participants: {summary['participant_count']}; "
        f"analyses: {summary['analysis_count']}.",
        "",
        "## Validation",
        "",
        f"Passed requested checks: {str(validation['valid']).lower()}.",
        "Checked layers: " + ", ".join(validation["checked_levels"]) + ".",
        "",
    ]
    for issue in validation["issues"]:
        # Indented literal JSON prevents archive-derived text from becoming Markdown links.
        lines.extend(["", "    " + json.dumps(issue, ensure_ascii=False, sort_keys=True)])
    lines.extend(["", "## Scoring results", ""])
    if not report["score_results"]:
        lines.append("No archived win events.")
    for result in report["score_results"]:
        lines.extend(["", "    " + json.dumps(result, ensure_ascii=False, sort_keys=True)])
    if report["unlinked_scoring_analyses"]:
        lines.extend(["", "Scoring analyses without a win-event reference:", ""])
        for analysis in report["unlinked_scoring_analyses"]:
            lines.extend(["", "    " + json.dumps(analysis, ensure_ascii=False, sort_keys=True)])
    lines.extend(["", "## Scope", ""])
    lines.extend("- " + limit for limit in report["limitations"])
    return "\n".join(lines).rstrip() + "\n"


def _objective(args: argparse.Namespace) -> Objective | None:
    if args.objective is None:
        if args.chip_pt is not None:
            raise OMIError("cli.objective", "Select a named objective for chip PT")
        return None
    if args.objective in ("1146", "2246", "15-5", "10-5"):
        return Objective.builtin(
            args.objective, chip_pt=args.chip_pt if args.chip_pt is not None else 0
        )
    if args.chip_pt is not None:
        raise OMIError("cli.objective", "File objectives specify their own chip PT")
    from omi.io import read_json

    path = Path(args.objective)
    _check_outputs(path, getattr(args, "output", None))
    return Objective.from_dict(read_json(path))


def _agent(args: argparse.Namespace) -> int:
    from omi.agent import RiichiSession
    from omi.io import MAX_LINE_BYTES, _decode
    from omi.types import Event

    rules = _load_rules(args.rules)
    if not isinstance(rules, RuleProfile):
        raise OMIError("cli.rules", "A native rule profile is required")
    session = RiichiSession(rules, args.player, objective=_objective(args))
    while raw := sys.stdin.buffer.readline(MAX_LINE_BYTES + 2):
        line = raw.removesuffix(b"\n")
        if len(line) > MAX_LINE_BYTES:
            raise OMIError("line_size_limit", "Agent message is too large")
        item = _decode(line)
        if not isinstance(item, dict):
            raise OMIError("session.message", "Expected a JSON object")
        op = item.get("op")
        response: dict[str, Any]
        if (
            op in ("feed", "feed_mjai")
            and set(item) == {"op", "events"}
            and isinstance(item["events"], list)
        ):
            if op == "feed":
                session.feed(Event.from_dict(x) for x in item["events"])
            else:
                session.feed_mjai(item["events"])
            response = {"ok": True}
        elif op == "request" and set(item) == {"op", "candidates"}:
            response = session.request(item["candidates"])
        elif op == "submit" and set(item) == {"op", "request_id", "index"}:
            response = {"proposal": session.submit(item["request_id"], item["index"])}
        elif op == "prediction" and set(item) == {"op", "request_id", "estimate"}:
            response = {"analysis": session.prediction(item["request_id"], item["estimate"])}
        elif op == "evidence" and set(item) == {"op", "request_id", "resolution", "basis"}:
            response = {
                "analysis": session.evidence(
                    item["request_id"], resolution=item["resolution"], basis=item["basis"]
                )
            }
        else:
            raise OMIError("session.message", "Unknown or malformed session operation")
        payload = encode_json(response, compact=True)
        if len(payload) > MAX_LINE_BYTES:
            raise OMIError("line_size_limit", "Agent response is too large")
        sys.stdout.buffer.write(payload + b"\n")
        sys.stdout.buffer.flush()
    return 0


def _run(args: argparse.Namespace) -> tuple[Any, int]:
    from omi.io import read_json, read_record, write_json, write_jsonl, write_record, write_text

    command = args.command
    if command == "capabilities":
        return _capabilities(), 0
    if command == "rules":
        return _rules_command(args)
    if command == "catalog":
        return _catalog_command(args)
    outputs = [getattr(args, name, None) for name in ("output", "report_output")]
    _check_outputs(args.input, *outputs)
    if command == "migrate":
        from omi.migration import migrate_record

        profile = None
        if args.rules is not None:
            if not args.rules.startswith("builtin:"):
                _check_outputs(Path(args.rules), *outputs)
            selected = _load_rules(args.rules)
            if not isinstance(selected, RuleProfile):
                raise OMIError("cli.rules", "Migration requires a native semantic profile")
            profile = selected
        migrated = migrate_record(read_record(args.input), profile=profile)
        write_record(migrated.record, args.output)
        write_json(migrated.report.to_dict(), args.report_output)
        return {
            "output": str(args.output.resolve()),
            "report_output": str(args.report_output.resolve()),
            "report": migrated.report.to_dict(),
        }, 0
    if command == "convert":
        if not args.rules.startswith("builtin:"):
            _check_outputs(Path(args.rules), *outputs)
        from omi.adapters.mjai import import_mjai

        imported = import_mjai(args.input, dialect=args.dialect, rules=_load_rules(args.rules))
        result: dict[str, Any] = {
            "record": imported.record.to_dict(),
            "report": imported.report.to_dict(),
        }
        if args.output is not None:
            write_record(imported.record, args.output)
            result = {"output": str(args.output.resolve()), "report": imported.report.to_dict()}
        if args.report_output is not None:
            write_json(imported.report.to_dict(), args.report_output)
            result["report_output"] = str(args.report_output.resolve())
        return result, 0
    if command == "validate":
        from omi.copies import audit_copies
        from omi.decisions import audit_learning
        from omi.shapes import audit_shapes
        from omi.types import parse_record
        from omi.validation import validate, validate_archive

        raw = (
            read_record(args.input)
            if args.input.suffix.lower() == ".jsonl"
            else read_json(args.input)
        )
        audits = [
            audit
            for enabled, audit in (
                (args.copies, audit_copies),
                (args.shapes, audit_shapes),
                (args.learning, audit_learning),
            )
            if enabled
        ]
        if args.archive_only:
            if args.levels is not None or audits:
                raise OMIError("cli.levels", "Archive-only checks cannot include semantic checks")
            validation = validate_archive(raw)
        else:
            levels = _LEVELS if args.levels is None else _levels(args.levels)
            if audits and "replay" not in levels:
                raise OMIError("cli.levels", "Optional audits require replay")
            validation = validate(raw, levels=levels)
        if validation.valid and audits:
            checked = parse_record(raw) if isinstance(raw, dict) else raw
            for audit in audits:
                audit_report = audit(checked)
                validation.issues.extend(audit_report.issues)
                for level in audit_report.checked_levels:
                    if level not in validation.checked_levels:
                        validation.checked_levels.append(level)
        return validation.to_dict(), 0 if validation.valid else 1
    if command == "score":
        from omi.scoring import ScoreRequest, score

        scored = score(ScoreRequest.from_dict(read_json(args.input)))
        return _save_json(scored.to_dict(), args.output), 0 if scored.status == "success" else 1

    record = read_record(args.input)
    if command == "settle":
        objective = _objective(args)
        assert objective is not None
        outcome = objective.outcome(
            record, final_scores=args.final_scores, net_chips_x2=args.net_chips_x2
        )
        return _save_json({"objective": objective.to_dict(), "outcome": outcome}, args.output), 0
    if command == "inspect":
        return _summary(record), 0
    if command == "observe":
        from omi.observation import observe
        from omi.replay import replay
        from omi.validation import validate

        if not 0 <= args.player < record.rules.players:
            raise OMIError(
                "cli.player", "Player is outside the record's explicit rule-profile seats"
            )
        if args.event_index is not None and not 0 <= args.event_index < len(record.events):
            raise OMIError("cli.event_index", "Event index is outside the replay frames")
        # Check the suffix before publishing any selected or complete player view.
        validate(record).raise_for_errors()
        observations: list[dict[str, Any]] = []
        output_bytes = len(encode_json({"observations": []}, compact=True)) + 1
        for index, frame in enumerate(replay(record)):
            if args.event_index is not None and index != args.event_index:
                continue
            observation = observe(frame, args.player).to_dict()
            output_bytes += len(encode_json(observation, compact=True)) + bool(observations)
            if output_bytes > MAX_FILE_BYTES:
                raise OMIError(
                    "output_size_limit", "Observation output exceeds the supported size limit"
                )
            observations.append(observation)
        return _save_json({"observations": observations}, args.output), 0
    if command == "enrich":
        from omi.scoring import enrich_scores

        enriched = enrich_scores(
            record, derive_conditions=args.derive_conditions, hand_value_only=args.hand_value_only
        )
        if args.output is not None:
            write_record(enriched, args.output)
            return {
                "output": str(args.output.resolve()),
                "analysis_count": len(enriched.analyses),
            }, 0
        return enriched.to_dict(), 0
    if command == "export":
        if args.format == "seat-streams":
            from omi.training import training_bundle

            if (
                args.dialect is not None
                or args.report_output is not None
                or args.loss_policy != "fail"
            ):
                raise OMIError("cli.export", "Dialect and loss options require mjai export")
            return _save_json(training_bundle(record, objective=_objective(args)), args.output), 0
        if args.objective is not None or args.chip_pt is not None:
            raise OMIError("cli.export", "Use seat-streams for objective context")
        if args.format in ("observed-discards", "observed-discards-jsonl"):
            from omi.dataset import build_dataset, write_dataset

            if (
                args.dialect is not None
                or args.report_output is not None
                or args.loss_policy != "fail"
            ):
                raise OMIError(
                    "cli.export", "Dialect and loss/report options apply only to mjai export"
                )
            if args.format == "observed-discards-jsonl":
                if args.output is None:
                    raise OMIError("cli.export", "JSONL shards require --output NEW_DIRECTORY")
                manifest = write_dataset(record, args.output)
                return {
                    "output": str(args.output.resolve()),
                    "shards": len(manifest["shards"]),
                    "summary": manifest["summary"],
                }, 0
            samples = build_dataset([record]).to_dict()
            return _save_json(samples, args.output), 0
        if args.dialect is None:
            raise OMIError("cli.dialect", "mjai export requires an explicit --dialect")
        from omi.adapters.mjai import export_mjai

        exported = export_mjai(record, dialect=args.dialect, loss_policy=args.loss_policy)
        result = {"events": exported.events, "report": exported.report.to_dict()}
        if args.output is not None:
            # mjai is an event-line binding; the stdout envelope remains JSON.
            write_jsonl(exported.events, args.output)
            result = {"output": str(args.output.resolve()), "report": exported.report.to_dict()}
        if args.report_output is not None:
            write_json(exported.report.to_dict(), args.report_output)
            result["report_output"] = str(args.report_output.resolve())
        return result, 0
    if command == "report":
        report = _report(record)
        if args.format == "markdown":
            text = _markdown(report)
            if args.output is not None:
                write_text(text, args.output)
                return {"output": str(args.output.resolve())}, 0
            return {"format": "markdown", "content": text}, 0
        return _save_json(report, args.output), 0
    raise OMIError("cli.command", "Unknown command")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "agent":
            return _agent(args)
        result, status = _run(args)
        _emit(result)
        if status != 0:
            _emit(
                {
                    "error": {
                        "code": f"cli.{args.command}_failed",
                        "message": "Requested check did not succeed; see the JSON result",
                    }
                },
                error=True,
            )
        return status
    except OMIError as error:
        _emit({"error": error.to_dict()}, error=True)
        return 1
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
        _emit({"error": {"code": "cli.input", "message": str(error)}}, error=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
