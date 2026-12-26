from copy import deepcopy

import pytest

from omi.types import FORMAT_VERSION, RuleSet
from omi.validation import validate


def record_data():
    return {
        "format": "omi",
        "format_version": FORMAT_VERSION,
        "record_id": "synthetic-validation",
        "rules": RuleSet.default().to_dict(),
        "participants": [{"seat": seat} for seat in range(4)],
        "events": [{"event_id": "start", "seq": 0, "type": "start_game", "data": {}}],
        "source": {"kind": "synthetic"},
        "profiles": ["core.record", "riichi4.record"],
        "extensions": [],
        "analyses": [],
    }


def test_schema_accepts_minimal_record_and_reports_checked_layers():
    report = validate(record_data(), levels=("schema", "references"))
    assert report.valid
    assert report.checked_levels == ["schema", "references"]


@pytest.mark.parametrize(
    "change",
    [
        lambda record: record.update(unrecognized=True),
        lambda record: record["events"][0]["data"].update(actor=0),
        lambda record: record["events"][0].update(unrecognized=True),
        lambda record: record["rules"].update(unrecognized=True),
    ],
)
def test_schema_rejects_unknown_structural_fields(change):
    data = record_data()
    change(data)
    report = validate(data, levels=("schema",))
    assert not report.valid
    assert all(issue.code == "schema.invalid" for issue in report.issues)


def test_schema_knowledge_wrappers_do_not_zero_fill():
    data = record_data()
    data["events"].append(
        {
            "event_id": "win",
            "seq": 1,
            "type": "win",
            "data": {
                "actor": 0,
                "target": 1,
                "source_result": {
                    "han": {"state": "missing", "value": 0},
                    "fu": {"state": "known", "value": 0},
                    "yaku": {"state": "not_applicable"},
                },
            },
        }
    )
    assert not validate(data, levels=("schema",)).valid
    del data["events"][1]["data"]["source_result"]["han"]["value"]
    assert validate(data, levels=("schema",)).valid


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        (lambda data: data["participants"].append({"seat": 0}), "reference.seats"),
        (lambda data: data["events"].append(deepcopy(data["events"][0])), "reference.event_id"),
        (lambda data: data["events"][0].update(seq=1), "reference.sequence"),
        (
            lambda data: data.update(profiles=["core.record", "unregistered.record"]),
            "reference.profile",
        ),
    ],
)
def test_references_reject_ambiguous_identity_and_order(mutation, code):
    data = record_data()
    mutation(data)
    report = validate(data, levels=("schema", "references"))
    assert code in {issue.code for issue in report.issues}


def test_replay_refuses_unsupported_explicit_rule_values():
    data = record_data()
    data["rules"]["scoring"]["has_open_tanyao"] = False
    assert validate(data, levels=("schema", "references")).valid
    report = validate(data, levels=("schema", "references", "replay"))
    assert "rules.unsupported" in {issue.code for issue in report.issues}
    assert "replay" not in report.checked_levels


def test_custom_scoring_can_archive_but_cannot_execute():
    data = record_data()
    data["rules"]["scoring"]["unrecognized"] = True
    assert validate(data, levels=("schema", "references")).valid
    assert not validate(data).valid


@pytest.mark.parametrize("critical", [False, True])
def test_semantic_extension_never_executes_even_if_noncritical(critical):
    data = record_data()
    data["extensions"] = [
        {
            "id": "example.custom",
            "version": "1",
            "scope": "semantic",
            "critical": critical,
            "data": {},
        }
    ]
    assert validate(data, levels=("schema", "references")).valid
    report = validate(data)
    assert "extension.unsupported" in {issue.code for issue in report.issues}
    assert "replay" not in report.checked_levels


def test_opaque_semantics_preserve_archive_but_refuse_replay():
    data = record_data()
    data["events"][0].update(
        type="opaque", data={"source_type": "custom"}, source={"custom": {"field": 7}}
    )
    assert validate(data, levels=("schema", "references")).valid
    assert "event.unsupported" in {issue.code for issue in validate(data).issues}


@pytest.mark.parametrize("unsafe", [float("nan"), float("inf"), 9007199254740992, "\ud800"])
def test_raw_dict_validation_rejects_noninteroperable_json(unsafe):
    data = record_data()
    data["source"]["unsafe"] = unsafe
    assert not validate(data, levels=("schema",)).valid


def test_resource_mirrors_match_and_schema_has_no_remote_refs():
    import json
    from importlib.resources import files
    from pathlib import Path

    root = Path(__file__).parents[1]
    for local, bundled in [
        ("schemas/0.1.0-draft.1/record.schema.json", "record.schema.json"),
        ("registry/rules/riichi4-standard.json", "rules/riichi4-standard.json"),
    ]:
        assert (root / local).read_text("utf-8") == files("omi.resources").joinpath(
            bundled
        ).read_text("utf-8")
    schema = json.loads((root / "schemas/0.1.0-draft.1/record.schema.json").read_text("utf-8"))

    def check(value):
        if isinstance(value, dict):
            if "$ref" in value:
                assert value["$ref"].startswith("#/")
            for item in value.values():
                check(item)
        elif isinstance(value, list):
            for item in value:
                check(item)

    check(schema)


def test_schema_errors_do_not_echo_private_instance_values():
    data = record_data()
    data["events"][0].update(type="draw", data={"actor": 0, "tile": "PRIVATE_SENTINEL"})
    report = validate(data, levels=("schema",))
    assert not report.valid
    assert "PRIVATE_SENTINEL" not in str(report.to_dict())


def test_annotation_scope_cannot_claim_execution_support():
    from omi.validation import execution_issues

    data = record_data()
    data["extensions"] = [
        {
            "id": "unknown.annotation",
            "version": "1",
            "scope": "annotation",
            "critical": False,
            "data": {},
        }
    ]
    assert validate(data, levels=("schema", "references")).valid
    assert "extension.unsupported" in {issue.code for issue in execution_issues(data)}


def test_cyclic_or_excessively_deep_python_dict_is_reported():
    data = record_data()
    data["source"]["cycle"] = data["source"]
    report = validate(data, levels=("schema",))
    assert not report.valid


def test_validation_limits_match_json_io_depth():
    data = record_data()
    value = data["source"]
    for _ in range(64):
        value["child"] = {}
        value = value["child"]
    assert not validate(data, levels=("schema",)).valid


@pytest.mark.parametrize("value", [9007199254740992.0, -9007199254740992.0])
def test_integral_float_cannot_bypass_safe_integer_range(value):
    data = record_data()
    data["source"]["number"] = value
    assert not validate(data, levels=("schema",)).valid


def test_validation_catches_replay_error_as_issue(monkeypatch):
    import sys
    from types import ModuleType

    from omi.types import OMIError

    module = ModuleType("omi.replay")

    def failing_replay(record):
        raise OMIError("replay.test_failure", "Synthetic transition failure", "/events/0", "start")

    module.replay = failing_replay
    monkeypatch.setitem(sys.modules, "omi.replay", module)
    report = validate(record_data())
    assert not report.valid
    assert report.checked_levels == ["schema", "references", "replay"]
    assert report.issues[0].code == "replay.test_failure"
    assert report.issues[0].event_ref == "start"


def test_archive_validation_does_not_import_replay(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "omi.replay", None)
    assert validate(record_data(), levels=("schema", "references")).valid


def test_explicit_scoring_conditions_have_closed_boolean_shape():
    data = record_data()
    data["events"][0].update(
        type="win",
        data={"actor": 0, "target": 0, "scoring_conditions": {"riichi": False, "haitei": True}},
    )
    assert validate(data, levels=("schema",)).valid
    data["events"][0]["data"]["scoring_conditions"]["unregistered"] = False
    assert not validate(data, levels=("schema",)).valid


EVENT_PAYLOADS = {
    "start_game": {},
    "start_hand": {
        "hand_id": "hand-1",
        "round_wind": "E",
        "hand_number": 1,
        "honba": 0,
        "riichi_sticks": 0,
        "dealer": 0,
        "scores": [25000] * 4,
        "hands": [["?"] * 13 for _ in range(4)],
        "dora_indicator": "1m",
    },
    "draw": {"actor": 0, "tile": "?"},
    "discard": {"actor": 0, "tile": "1m", "tsumogiri": False},
    "chi": {"actor": 1, "target": 0, "tile": "1m", "consumed": ["2m", "3m"]},
    "pon": {"actor": 1, "target": 0, "tile": "1m", "consumed": ["1m", "1m"]},
    "open_kan": {"actor": 1, "target": 0, "tile": "1m", "consumed": ["1m"] * 3},
    "closed_kan": {"actor": 1, "consumed": ["1m"] * 4},
    "added_kan": {"actor": 1, "tile": "1m", "consumed": ["1m"] * 3},
    "riichi_declared": {"actor": 0},
    "riichi_accepted": {"actor": 0},
    "dora": {"tile": "1m"},
    "win": {"actor": 0, "target": 1},
    "draw_end": {},
    "end_hand": {},
    "end_game": {},
    "opaque": {"source_type": "unsupported-source-event"},
}


@pytest.mark.parametrize("event_type", EVENT_PAYLOADS)
def test_every_event_payload_is_closed_and_shape_valid(event_type):
    data = record_data()
    payload = deepcopy(EVENT_PAYLOADS[event_type])
    data["events"][0].update(type=event_type, data=payload)
    assert validate(data, levels=("schema",)).valid
    payload["unrecognized"] = True
    assert not validate(data, levels=("schema",)).valid


@pytest.mark.parametrize(
    "event_type", [name for name, payload in EVENT_PAYLOADS.items() if payload]
)
def test_required_event_payload_member_cannot_be_omitted(event_type):
    data = record_data()
    payload = deepcopy(EVENT_PAYLOADS[event_type])
    del payload[next(iter(payload))]
    data["events"][0].update(type=event_type, data=payload)
    assert not validate(data, levels=("schema",)).valid


@pytest.mark.parametrize("state", ["missing", "hidden", "not_applicable"])
def test_nonknown_knowledge_states_are_exact_single_member_wrappers(state):
    data = record_data()
    wrappers = {name: {"state": state} for name in ["han", "fu", "yaku"]}
    data["events"][0].update(type="win", data={"actor": 0, "target": 1, "source_result": wrappers})
    assert validate(data, levels=("schema",)).valid
    wrappers["han"]["value"] = 0
    assert not validate(data, levels=("schema",)).valid


def test_known_result_preserves_zero_and_requires_explicit_value():
    data = record_data()
    wrappers = {
        "han": {"state": "known", "value": 0},
        "fu": {"state": "known", "value": 0},
        "yaku": {"state": "known", "value": []},
    }
    data["events"][0].update(type="win", data={"actor": 0, "target": 1, "source_result": wrappers})
    assert validate(data, levels=("schema",)).valid
    del wrappers["han"]["value"]
    assert not validate(data, levels=("schema",)).valid


@pytest.mark.parametrize(
    "mutation",
    [
        lambda rules: rules["scoring"].update(has_aka_dora=1),
        lambda rules: rules["scoring"].update(has_daichisei=0),
        lambda rules: rules.update(players=4.0),
    ],
)
def test_exact_execution_rules_do_not_coerce_json_scalar_types(mutation):
    from omi.validation import execution_issues

    data = record_data()
    mutation(data["rules"])
    assert validate(data, levels=("schema", "references")).valid
    assert "rules.unsupported" in {issue.code for issue in execution_issues(data)}


@pytest.mark.parametrize("location", ["source", "event_source", "analyses", "extension", "scoring"])
@pytest.mark.parametrize("invalid", [float("nan"), "cycle"])
def test_diagnostic_paths_never_echo_private_metadata_keys(location, invalid):
    data = record_data()
    metadata = {}
    if location == "source":
        data["source"] = metadata
    elif location == "event_source":
        data["events"][0]["source"] = metadata
    elif location == "analyses":
        data["analyses"] = [metadata]
    elif location == "extension":
        data["extensions"] = [
            {
                "id": "annotation",
                "version": "1",
                "scope": "annotation",
                "critical": False,
                "data": metadata,
            }
        ]
    else:
        data["rules"]["scoring"] = metadata
    metadata["PRIVATE_KEY_SENTINEL"] = metadata if invalid == "cycle" else invalid
    report = validate(data, levels=("schema",))
    assert not report.valid
    assert "PRIVATE_KEY_SENTINEL" not in str(report.to_dict())
    assert "*" in report.issues[0].path


def test_generic_core_archive_can_describe_five_players_without_execution():
    from omi.validation import execution_issues

    data = record_data()
    data["profiles"] = ["core.record"]
    data["rules"].update(
        id="five-player-custom", family="custom", players=5, tile_set="custom-tiles"
    )
    data["participants"] = [{"seat": seat} for seat in range(5)]
    data["events"][0].update(type="opaque", data={"source_type": "custom-start"})
    assert validate(data, levels=("schema", "references")).valid
    assert "rules.unsupported" in {issue.code for issue in execution_issues(data)}
    report = validate(data)
    assert not report.valid
    assert "replay" not in report.checked_levels


def test_generic_contiguous_seat_checks_do_not_allocate_declared_player_count():
    data = record_data()
    data["profiles"] = ["core.record"]
    data["rules"].update(family="custom", players=9007199254740991, tile_set="custom")
    report = validate(data, levels=("schema", "references"))
    assert "reference.seats" in {issue.code for issue in report.issues}


def test_typed_record_with_extreme_source_depth_reports_instead_of_crashing():
    from omi.types import Record

    record = Record.from_dict(record_data())
    node = record.source
    for _ in range(2000):
        node["child"] = {}
        node = node["child"]
    assert not validate(record, levels=("schema",)).valid


def test_mathematically_integral_player_count_can_archive_without_type_coercion_to_execute():
    from omi.validation import supported_rules

    data = record_data()
    data["profiles"] = ["core.record"]
    data["rules"]["players"] = 4.0
    assert validate(data, levels=("schema", "references")).valid
    assert not supported_rules(data["rules"])


def test_supported_rules_accepts_presets_and_refuses_nonjson_or_extreme_input():
    from omi.validation import supported_rules

    assert supported_rules(RuleSet.default())
    assert supported_rules(RuleSet.default().to_dict())
    assert not supported_rules({"number": float("nan")})
    deeply_nested = {}
    node = deeply_nested
    for _ in range(2000):
        node["child"] = {}
        node = node["child"]
    assert not supported_rules(deeply_nested)


@pytest.mark.parametrize("location", ["source", "participant", "yaku", "nested_scoring"])
def test_metadata_key_with_trusted_field_name_is_still_masked(location):
    data = record_data()
    metadata = {"tile": float("nan")}
    if location == "source":
        data["source"] = metadata
    elif location == "participant":
        data["participants"][0]["source"] = metadata
    elif location == "yaku":
        data["events"][0].update(
            type="win",
            data={
                "actor": 0,
                "target": 1,
                "source_result": {
                    "han": {"state": "missing"},
                    "fu": {"state": "missing"},
                    "yaku": {"state": "known", "value": [metadata]},
                },
            },
        )
    else:
        data["rules"]["scoring"]["has_aka_dora"] = metadata
    report = validate(data, levels=("schema",))
    assert not report.valid
    assert report.issues[0].path.endswith("/*")
    assert "/tile" not in report.issues[0].path


@pytest.mark.parametrize("event_type", ["draw", "discard", "win", "end_hand"])
def test_riichi_specific_events_require_four_player_rules_even_without_profile(event_type):
    data = record_data()
    data["profiles"] = ["core.record"]
    data["rules"].update(id="three-player", family="custom", players=3, tile_set="custom")
    data["participants"] = [{"seat": seat} for seat in range(3)]
    data["events"][0].update(type=event_type, data=deepcopy(EVENT_PAYLOADS[event_type]))
    if event_type == "draw":
        data["events"][0]["data"]["actor"] = 2
    assert validate(data, levels=("schema",)).valid
    report = validate(data, levels=("schema", "references"))
    assert "reference.profile" in {issue.code for issue in report.issues}


@pytest.mark.parametrize("event_type", ["start_game", "end_game", "opaque"])
def test_core_lifecycle_and_opaque_events_can_archive_with_generic_rules(event_type):
    data = record_data()
    data["profiles"] = ["core.record"]
    data["rules"].update(id="three-player", family="custom", players=3, tile_set="custom")
    data["participants"] = [{"seat": seat} for seat in range(3)]
    data["events"][0].update(type=event_type, data=deepcopy(EVENT_PAYLOADS[event_type]))
    assert validate(data, levels=("schema", "references")).valid
