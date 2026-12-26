from __future__ import annotations

import json
from copy import deepcopy
from types import SimpleNamespace
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from omi.observation import observe, project, project_history
from omi.replay import Frame, replay
from omi.rules import RuleProfile, public_rule_context
from omi.types import Event, NativeRecord, OMIError


def native_frame(preset: str = "riichi3-reference") -> Frame:
    rules = RuleProfile.builtin(preset)
    frame = Frame.for_players(rules.players, public_rule_context(rules))
    frame.hands = [["1p", "5pr", "?"], ["2s", "3s"], ["E", "S"]]
    if rules.players == 4:
        frame.hands.append(["N", "P"])
    frame.scores = [35000] * rules.players
    frame.riichi_sticks = 0
    frame.phase = "awaiting_discard"
    frame.current_actor = 0
    frame.round_wind = "E"
    frame.hand_number = 1
    frame.dealer = 0
    frame.honba = 0
    frame.indicators = ["F"]
    frame.last_draw = {"actor": 0, "tile": "5pr"}
    return frame


def test_native_sanma_projects_only_three_seats_and_public_extraction() -> None:
    frame = native_frame()
    frame.nuki[0] = [{"actor": 0, "tile": "N", "source": {"private": "secret"}}]
    view = observe(frame, 1).to_dict()
    assert view["profile"] == "riichi3.conservative-player-view.v1"
    assert view["players"] == 3
    assert view["public_rules"] == public_rule_context(RuleProfile.builtin("riichi3-reference"))
    assert view["nuki"] == [[{"actor": 0, "tile": {"state": "known", "value": "N"}}], [], []]
    for key in ("hands", "rivers", "melds", "nuki", "riichi_declared", "riichi_accepted"):
        assert len(view[key]) == 3
    assert view["hands"][0] == {"state": "hidden"}
    assert view["last_draw"]["value"]["tile"] == {"state": "hidden"}


def test_native_four_player_public_rule_context_has_a_new_view_revision() -> None:
    view = project(native_frame("riichi4-reference"), 0)
    assert view["profile"] == "riichi4.conservative-player-view.v2"
    assert view["players"] == 4
    assert view["public_rules"]["modules"]["hand_value"]["parameters"]["double_wind_pair_fu"] == 4
    assert "nuki" not in view
    assert "revision" not in view and "history" not in view


def test_legacy_observation_wire_has_no_native_fields_or_changed_values() -> None:
    legacy = Frame()
    old_shaped = SimpleNamespace(**legacy.to_dict())
    assert observe(legacy, 0).to_dict() == observe(old_shaped, 0).to_dict()
    view = observe(legacy, 0).to_dict()
    assert view["profile"] == "riichi4.conservative-player-view.v1"
    assert not {"players", "public_rules", "nuki"} & set(view)
    assert view["hands"] == [{"state": "missing"}] + [{"state": "hidden"}] * 3
    assert view["scores"] == {"state": "missing"}


@pytest.mark.parametrize("player", [-1, 3, True, 0.0, "0", None])
def test_sanma_rejects_a_fourth_observer_and_noninteger_seats(player: Any) -> None:
    with pytest.raises(OMIError):
        observe(native_frame(), player)


@pytest.mark.parametrize(
    "field", ["hands", "rivers", "melds", "nuki", "riichi_declared", "riichi_accepted", "scores"]
)
def test_native_public_vectors_must_match_the_explicit_player_count(field: str) -> None:
    frame = native_frame()
    getattr(frame, field).append([] if field in ("hands", "rivers", "melds", "nuki") else 0)
    with pytest.raises(OMIError):
        project(frame, 0)


@pytest.mark.parametrize("field", ["visible_revisions", "visible_history"])
def test_observer_history_vectors_must_match_the_explicit_player_count(field: str) -> None:
    frame = native_frame()
    getattr(frame, field).append([] if field == "visible_history" else 0)
    with pytest.raises(OMIError):
        observe(frame, 0)


@pytest.mark.parametrize("field", ["current_actor", "dealer"])
def test_native_public_seat_metadata_uses_three_seat_bounds(field: str) -> None:
    frame = native_frame()
    setattr(frame, field, 3)
    with pytest.raises(OMIError):
        project(frame, 0)


def test_rules_are_semantics_only_and_descriptor_pollution_does_not_enter_input() -> None:
    clean = native_frame("riichi4-reference")
    renamed_data = RuleProfile.builtin("riichi4-reference").to_dict()
    renamed_data["id"] = "caller.profile.private-description"
    renamed_data["revision"] = "caller-revision"
    renamed_data["provenance"] = {"source": "private-record", "label": "private-label"}
    renamed = deepcopy(clean)
    renamed.public_rules = public_rule_context(RuleProfile.from_dict(renamed_data))
    assert project(clean, 0) == project(renamed, 0)
    polluted = deepcopy(clean)
    assert polluted.public_rules is not None
    polluted.public_rules.update(
        id="private-record", provenance={"source": "private-source"}, labels={"en": "secret"}
    )
    polluted.public_rules["tile_inventory_ref"]["source"] = "private-source"
    for module in polluted.public_rules["modules"].values():
        module.update(seq=123, source={"private": "secret"}, provenance={"label": "secret"})
    assert observe(clean, 0).to_dict() == observe(polluted, 0).to_dict()


def test_rule_input_is_independent_of_source_key_order_and_returns_fresh_values() -> None:
    frame = native_frame("riichi4-reference")
    original = project(frame, 0)
    assert frame.public_rules is not None
    modules = frame.public_rules["modules"]
    frame.public_rules["modules"] = dict(reversed(modules.items()))
    for module in modules.values():
        module["parameters"] = dict(reversed(module["parameters"].items()))
    assert json.dumps(project(frame, 0)) == json.dumps(original)
    snapshot = project(frame, 0)
    snapshot["public_rules"]["modules"].clear()
    assert project(frame, 0) == original
    modules["record"]["parameters"]["chi_allowed"] = 1
    with pytest.raises(OMIError):
        project(frame, 0)


@pytest.mark.parametrize(
    "mutation", ["unknown_slot", "unknown_module", "unknown_parameter", "bad_value"]
)
def test_unknown_rule_semantics_are_refused_without_echoing_private_payload(mutation: str) -> None:
    frame = native_frame("riichi4-reference")
    assert frame.public_rules is not None
    modules = frame.public_rules["modules"]
    if mutation == "unknown_slot":
        modules["private-secret-slot"] = deepcopy(modules["record"])
    elif mutation == "unknown_module":
        modules["record"]["id"] = "private-secret-module"
    elif mutation == "unknown_parameter":
        modules["record"]["parameters"]["private-secret-parameter"] = "secret"
    else:
        modules["hand_value"]["parameters"]["double_wind_pair_fu"] = {"private-secret": 2}
    with pytest.raises(OMIError) as error:
        observe(frame, 0)
    assert "private-secret" not in str(error.value.to_dict())


def test_actual_fu_semantics_change_actor_input_without_profile_naming() -> None:
    reference = project(native_frame("riichi4-reference"), 0)
    fu2 = project(native_frame("riichi4-fu2"), 0)
    assert reference != fu2
    assert (
        reference["public_rules"]["modules"]["hand_value"]["parameters"]["double_wind_pair_fu"] == 4
    )
    assert fu2["public_rules"]["modules"]["hand_value"]["parameters"]["double_wind_pair_fu"] == 2
    assert "id" not in reference["public_rules"] and "provenance" not in reference["public_rules"]


@pytest.mark.parametrize("parameter", ["kiriage", "open_tanyao"])
def test_native_rule_switch_visible_before_any_choice(parameter: str) -> None:
    reference = native_frame("riichi4-reference")
    changed = deepcopy(reference)
    assert changed.public_rules is not None
    params = changed.public_rules["modules"]["hand_value"]["parameters"]
    params[parameter] = not params[parameter]
    view = observe(changed, 0).to_dict()
    original = observe(reference, 0).to_dict()
    assert view["public_rules"]["modules"]["hand_value"]["parameters"] == params
    assert view.pop("public_rules") != original.pop("public_rules")
    assert view == original


@pytest.mark.parametrize("corruption", ["missing", "players", "inventory", "modules", "family"])
def test_sanma_requires_matching_public_rule_context(corruption: str) -> None:
    frame = native_frame()
    assert frame.public_rules is not None
    if corruption == "missing":
        frame.public_rules = None
    elif corruption == "players":
        frame.public_rules = public_rule_context(RuleProfile.builtin("riichi4-reference"))
    elif corruption == "inventory":
        frame.public_rules["tile_inventory_ref"] = []
    elif corruption == "modules":
        frame.public_rules["modules"] = None
    else:
        frame.public_rules["family"] = "secret"
    with pytest.raises(OMIError) as error:
        observe(frame, 0)
    assert "secret" not in str(error.value.to_dict())


@pytest.mark.parametrize(
    "entry",
    [
        {"type": "start_hand", "dealer": {"state": "known", "value": 3}},
        {"type": "start_hand", "round_wind": "private-source"},
        {"type": "draw", "actor": 3, "tile": "1s"},
        {"type": "draw_end", "deltas": [0, 0, 0, 0]},
        {"type": "win", "actor": 1, "target": 3},
        {"type": "chi", "actor": 1, "target": 0},
    ],
)
def test_sanma_rechecks_nested_public_history(entry: dict[str, Any]) -> None:
    frame = native_frame()
    frame.visible_history[0] = [entry]
    with pytest.raises(OMIError):
        observe(frame, 0)


@pytest.mark.parametrize("field", ["phase", "round_wind"])
def test_free_text_cannot_replace_a_public_symbol(field: str) -> None:
    frame = native_frame()
    setattr(frame, field, "private-source")
    with pytest.raises(OMIError) as error:
        project(frame, 0)
    assert "private-source" not in str(error.value.to_dict())


def test_only_the_extracting_seat_can_have_a_public_north() -> None:
    frame = native_frame()
    frame.nuki[0] = [{"actor": 1, "tile": "N"}]
    with pytest.raises(OMIError):
        project(frame, 0)
    frame = native_frame("riichi4-reference")
    frame.nuki[0] = [{"actor": 0, "tile": "N"}]
    with pytest.raises(OMIError):
        project(frame, 0)


@given(
    private_hand=st.lists(st.text(max_size=10), max_size=20),
    private_draw=st.text(max_size=10),
    private_count=st.integers(min_value=0, max_value=100),
)
def test_sanma_hidden_contents_and_replacement_draw_do_not_change_actor_input(
    private_hand: list[str], private_draw: str, private_count: int
) -> None:
    clean = native_frame()
    clean.nuki[1] = [{"actor": 1, "tile": "N"}]
    clean.last_draw = {"actor": 1, "tile": "5sr"}
    clean.visible_history[0] = [
        {"type": "nuki", "actor": 1, "tile": "N"},
        {"type": "draw", "actor": 1, "tile": "5sr"},
    ]
    clean.visible_revisions[0] = 8
    changed = deepcopy(clean)
    changed.hands[1] = private_hand
    changed.hands[2] = list(reversed(private_hand))
    changed.unknown_hand_counts[1:] = [private_count, private_count]
    assert changed.last_draw is not None
    changed.last_draw["tile"] = private_draw
    changed.visible_history[0][-1]["tile"] = private_draw
    changed.visible_history[0][-1].update(source={"wall": private_hand}, seq=private_count)
    assert observe(clean, 0).to_dict() == observe(changed, 0).to_dict()


def test_sanma_own_red_missing_and_public_north_remain_distinct() -> None:
    frame = native_frame()
    own = project(frame, 0)["hands"][0]["value"]
    assert own[1] == {"state": "known", "value": "5pr"}
    assert own[2] == {"state": "missing"}
    changed = deepcopy(frame)
    assert changed.hands[0] is not None
    changed.hands[0][1] = "5p"
    assert project(frame, 0) != project(changed, 0)
    changed = deepcopy(frame)
    changed.nuki[1].append({"actor": 1, "tile": "N"})
    assert project(frame, 0) != project(changed, 0)


def test_nuki_history_has_an_idempotent_allowlist_and_no_hidden_origin() -> None:
    raw = {
        "actor": 1,
        "tile": "N",
        "from_draw": True,
        "slot": 13,
        "source": {"record_id": "private-source"},
        "event_id": "secret",
        "seq": 99,
        "nuki_yaku": "private-label",
        "payment_compensation": 4000,
    }
    safe = project_history("nuki", raw, 0, players=3)
    assert safe == {"type": "nuki", "actor": 1, "tile": {"state": "known", "value": "N"}}
    assert project_history("nuki", safe, 0, players=3) == safe


def test_sanma_closed_kan_has_no_red_composition_in_state_or_history() -> None:
    clean = native_frame()
    changed = deepcopy(clean)
    for frame, tiles in ((clean, ["5p"] * 4), (changed, ["5pr", "5p", "5p", "5p"])):
        frame.melds[1] = [{"type": "closed_kan", "actor": 1, "consumed": tiles, "tiles": tiles}]
        frame.visible_history[0] = [{"type": "closed_kan", "actor": 1, "consumed": tiles}]
    assert observe(clean, 0).to_dict() == observe(changed, 0).to_dict()


def test_native_nuki_rules_history_and_returned_dicts_are_detached() -> None:
    frame = native_frame()
    frame.nuki[1] = [{"actor": 1, "tile": "N"}]
    frame.visible_history[0] = [{"type": "nuki", "actor": 1, "tile": "N"}]
    observation = observe(frame, 0)
    original = observation.to_dict()
    frame.nuki[1].clear()
    frame.visible_history[0].clear()
    assert frame.public_rules is not None
    frame.public_rules["modules"]["record"]["parameters"]["nuki"] = "none"
    assert observation.to_dict() == original
    altered = observation.to_dict()
    altered["nuki"][1].clear()
    altered["public_rules"]["modules"].clear()
    assert observation.to_dict() == original


def test_native_three_player_initial_scores_missing_and_known_zero_differ() -> None:
    profile = RuleProfile.builtin("riichi3-reference")
    record = NativeRecord(
        "synthetic",
        profile,
        [{"seat": seat} for seat in range(3)],
        [Event("e0", 0, "start_game", {})],
        {"synthetic": True},
    )
    initial = next(replay(record))
    assert initial.players == 3
    view = observe(initial, 0).to_dict()
    assert view["scores"] == {"state": "missing"}
    assert view["riichi_sticks"] == {"state": "missing"}
    assert view["nuki"] == [[], [], []]
    initial.scores = [0, 0, 0]
    initial.riichi_sticks = 0
    assert project(initial, 0)["scores"] == {"state": "known", "value": [0, 0, 0]}
    assert project(initial, 0)["riichi_sticks"] == {"state": "known", "value": 0}


def test_native_recent_history_remains_bounded_and_sanitized() -> None:
    frame = native_frame()
    frame.visible_history[0] = [
        {"type": "nuki", "actor": 1, "tile": "N", "source": {"private": "secret"}}
        for _ in range(200)
    ]
    frame.visible_revisions[0] = 201
    view = observe(frame, 0).to_dict()
    assert view["revision"] == 201
    assert len(view["history"]) == view["history_limit"] == 128
    assert view["history_scope"] == "recent-visible-events"
    assert all(
        entry == {"type": "nuki", "actor": 1, "tile": {"state": "known", "value": "N"}}
        for entry in view["history"]
    )
