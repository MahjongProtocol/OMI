"""Native archive shape and trusted record-module reference boundaries."""

from copy import deepcopy

import pytest

from omi.validation import validate

NATIVE_VERSION = "0.2.0-draft.1"


def native_data(players=4):
    return {
        "format": "omi",
        "format_version": NATIVE_VERSION,
        "record_id": "synthetic-native",
        "rules": {
            "id": "synthetic.riichi-profile",
            "revision": "1",
            "family": "riichi",
            "players": players,
            "tile_inventory_ref": {
                "id": "omi.tiles.riichi136.red3" if players == 4 else "omi.tiles.riichi108.red2",
                "revision": "1",
            },
            "modules": {
                "record": {
                    "id": "omi.riichi.record",
                    "revision": "1",
                    "parameters": {
                        "chi_allowed": players == 4,
                        "nuki": "none" if players == 4 else "north-own-draw",
                        "riichi_deposit": 1000,
                        "closed_kan_visibility": "kind-only",
                    },
                },
            },
            "provenance": {},
        },
        "participants": [{"seat": seat} for seat in range(players)],
        "events": [{"event_id": "start", "seq": 0, "type": "start_game", "data": {}}],
        "source": {"kind": "synthetic"},
        "profiles": ["core.record"],
        "extensions": [],
        "analyses": [],
    }


def test_native_shape_archives_unknown_family_and_semantic_modules():
    data = native_data(players=7)
    data["rules"].update(
        family="unknown-family",
        modules={
            "unrecognized-slot": {
                "id": "unknown.module",
                "revision": "20",
                "parameters": {"source-name": [1, 2]},
            }
        },
    )
    data["events"][0].update(type="unrecognized-event", data={"native-fan": 8})
    assert validate(data, levels=("schema",)).valid


@pytest.mark.parametrize(
    "mutation",
    [
        lambda data: data.update(unrecognized=True),
        lambda data: data["rules"].update(scoring={}),
        lambda data: data["rules"]["tile_inventory_ref"].update(path="/tmp/never-read"),
        lambda data: data["rules"]["modules"]["record"].update(unknown=True),
        lambda data: data["events"][0].update(unknown=True),
    ],
)
def test_native_core_envelopes_remain_closed(mutation):
    data = native_data()
    mutation(data)
    assert not validate(data, levels=("schema",)).valid


def test_native_known_record_module_validates_vector_lengths_and_seat_ranges():
    data = native_data(players=3)
    data["events"][0].update(
        type="start_hand",
        data={
            "hand_id": "hand-1",
            "round_wind": "E",
            "hand_number": 1,
            "honba": 0,
            "riichi_sticks": 0,
            "dealer": 2,
            "scores": [35000] * 3,
            "hands": [["?"] * 13 for _ in range(3)],
            "dora_indicator": "?",
        },
    )
    assert validate(data, levels=("schema", "references")).valid
    data["events"][0]["data"]["scores"].append(35000)
    assert not validate(data, levels=("schema", "references")).valid
    data["events"][0]["data"]["scores"].pop()
    data["events"][0]["data"]["dealer"] = 3
    assert not validate(data, levels=("schema", "references")).valid


@pytest.mark.parametrize("tile", ["2m", "5m", "5mr", "8m"])
def test_native_three_player_record_rejects_unavailable_inventory_symbols(tile):
    data = native_data(players=3)
    data["events"][0].update(type="draw", data={"actor": 0, "tile": tile})
    assert validate(data, levels=("schema",)).valid
    assert not validate(data, levels=("schema", "references")).valid


def test_native_nuki_has_explicit_closed_north_extraction_payload():
    data = native_data(players=3)
    data["events"][0].update(type="nuki", data={"actor": 2, "tile": "N"})
    assert validate(data, levels=("schema", "references")).valid
    data["events"][0]["data"]["tile"] = "S"
    assert not validate(data, levels=("schema", "references")).valid
    del data["events"][0]["data"]["tile"]
    assert not validate(data, levels=("schema", "references")).valid


@pytest.mark.parametrize("players,event_type", [(3, "chi"), (4, "nuki")])
def test_native_events_follow_declared_record_module_parameters(players, event_type):
    data = native_data(players=players)
    payload = (
        {"actor": 1, "tile": "N"}
        if event_type == "nuki"
        else {"actor": 1, "target": 0, "tile": "1p", "consumed": ["2p", "3p"]}
    )
    data["events"][0].update(type=event_type, data=payload)
    assert validate(data, levels=("schema",)).valid
    assert not validate(data, levels=("schema", "references")).valid


@pytest.mark.parametrize("event_type", ["custom.draw", "riichi4.draw", "opaque"])
def test_native_unknown_semantics_never_guess_into_known_transitions(event_type):
    data = native_data()
    payload = {"source_type": "custom"} if event_type == "opaque" else {"actor": 0, "tile": "1m"}
    data["events"][0].update(type=event_type, data=payload)
    assert validate(data, levels=("schema",)).valid
    assert not validate(data).valid


def test_native_unknown_module_reference_is_archival_but_never_executable():
    data = native_data()
    data["rules"]["modules"]["record"]["revision"] = "999"
    assert validate(data, levels=("schema",)).valid
    report = validate(data)
    assert not report.valid
    assert "replay" not in report.checked_levels


def test_native_identity_and_order_integrity_are_generic():
    data = native_data()
    data["events"].append(deepcopy(data["events"][0]))
    report = validate(data, levels=("schema", "references"))
    codes = {issue.code for issue in report.issues}
    assert "reference.event_id" in codes
    assert "reference.sequence" in codes


def test_native_version_dispatch_does_not_fetch_unknown_schema():
    data = native_data()
    data["format_version"] = "https://example.invalid/untrusted-schema"
    report = validate(data, levels=("schema",))
    assert not report.valid
    assert "schema.version" in {issue.code for issue in report.issues}
    assert "example.invalid" not in str(report.to_dict())


def test_native_private_parameter_names_never_appear_in_diagnostics():
    data = native_data()
    data["rules"]["modules"]["record"]["parameters"]["PRIVATE_SENTINEL"] = float("nan")
    report = validate(data, levels=("schema",))
    assert not report.valid
    assert "PRIVATE_SENTINEL" not in str(report.to_dict())


def test_native_unknown_semantic_payload_members_are_not_silently_ignored():
    data = native_data()
    data["events"][0].update(type="draw", data={"actor": 0, "tile": "1m", "unrecognized": True})
    assert validate(data, levels=("schema",)).valid
    assert not validate(data, levels=("schema", "references")).valid


def test_native_inventories_limit_known_copies_without_exposing_tiles():
    data = native_data()
    data["events"][0].update(type="closed_kan", data={"actor": 0, "consumed": ["5mr"] * 4})
    report = validate(data, levels=("schema", "references"))
    assert "reference.inventory" in {issue.code for issue in report.issues}
    assert "5mr" not in str(report.to_dict())


def test_native_schema_resources_match_public_files_and_use_only_local_refs():
    import json
    from importlib.resources import files
    from pathlib import Path

    from jsonschema import Draft202012Validator

    def check_refs(value):
        if isinstance(value, dict):
            if "$ref" in value:
                assert value["$ref"].startswith("#/")
            for item in value.values():
                check_refs(item)
        elif isinstance(value, list):
            for item in value:
                check_refs(item)

    root = Path(__file__).parents[1] / "schemas" / NATIVE_VERSION
    for public in root.glob("*.json"):
        packaged = files("omi.resources").joinpath("nativeSchemas", public.name).read_text("utf-8")
        assert public.read_text("utf-8") == packaged
        schema = json.loads(packaged)
        Draft202012Validator.check_schema(schema)
        check_refs(schema)


def test_native_objects_use_exact_version_and_reference_dispatch():
    from omi.types import NativeRecord, parse_record

    data = native_data()
    record = parse_record(data)
    assert isinstance(record, NativeRecord)
    assert record.to_dict() == data
    assert validate(record, levels=("schema", "references")).valid


@pytest.mark.parametrize("scope,critical", [("annotation", False), ("semantic", False)])
def test_native_extensions_never_authorize_execution(scope, critical):
    from omi.validation import execution_issues

    data = native_data()
    data["extensions"] = [
        {
            "id": "unknown-extension",
            "version": "1",
            "scope": scope,
            "critical": critical,
            "data": {},
        }
    ]
    assert validate(data, levels=("schema", "references")).valid
    assert "extension.unsupported" in {issue.code for issue in execution_issues(data)}


def test_native_private_provenance_and_parameter_field_names_are_masked_even_if_known():
    for location in ["provenance", "parameters"]:
        data = native_data()
        payload = (
            data["rules"]["provenance"]
            if location == "provenance"
            else data["rules"]["modules"]["record"]["parameters"]
        )
        payload["actor"] = float("nan")
        report = validate(data, levels=("schema",))
        assert not report.valid
        assert report.issues[0].path.endswith("/*")


def test_native_payload_schema_selection_requires_exact_trusted_module_identity(monkeypatch):
    import omi.rules as rules

    original_resolve = rules.resolve_module

    def unknown_descriptor(profile, operation):
        descriptor = original_resolve(profile, operation)
        descriptor["id"] = "unknown.riichi-like-record"
        return descriptor

    monkeypatch.setattr(rules, "resolve_module", unknown_descriptor)
    report = validate(native_data(), levels=("schema", "references"))
    assert not report.valid
    assert "rules.unsupported_module" in {issue.code for issue in report.issues}


def test_native_hand_number_is_bounded_by_resolved_player_count():
    data = native_data(players=3)
    data["events"][0].update(
        type="start_hand",
        data={
            "hand_id": "hand-1",
            "round_wind": "E",
            "hand_number": 4,
            "honba": 0,
            "riichi_sticks": 0,
            "dealer": 0,
            "scores": [35000] * 3,
            "hands": [["?"] * 13 for _ in range(3)],
            "dora_indicator": "?",
        },
    )
    assert validate(data, levels=("schema",)).valid
    assert not validate(data, levels=("schema", "references")).valid
    data["events"][0]["data"]["hand_number"] = 3
    assert validate(data, levels=("schema", "references")).valid


@pytest.mark.parametrize("players", [3, 4])
def test_native_start_can_omit_all_hands_but_supplied_vectors_are_strict(players):
    data = native_data(players)
    data["events"][0].update(
        type="start_hand",
        data={
            "hand_id": "hand-1",
            "round_wind": "E",
            "hand_number": 1,
            "honba": 0,
            "riichi_sticks": 0,
            "dealer": 0,
            "scores": [25000] * players,
            "dora_indicator": "1p",
        },
    )
    assert validate(data, levels=("schema", "references")).valid
    payload = data["events"][0]["data"]
    for invalid in (None, [], [["?"] * 13] * (players - 1), [["?"] * 12] * players):
        payload["hands"] = invalid
        assert not validate(data, levels=("schema", "references")).valid
    del payload["hands"]
    payload["dora_indicator"] = "unknown"
    assert not validate(data, levels=("schema", "references")).valid
