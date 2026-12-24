"""Groups in the editor: ports, views, ungroup (spec 15 §3.3)."""

from __future__ import annotations

import pytest

from apb.engine import default_registry
from apb.engine.model import PortRef
from apb.gui.editor import ConnectionKey, EditError, EditorState
from apb.gui.groups import SEP, no_input_reason, port_label, real_connections


@pytest.fixture
def state() -> EditorState:
    """csv feeds sort1 and sort2; sort1 -> sort3; sort3 and sort2 feed stack.

    The tests group sort1, sort2, sort3: csv and stack stay outside.
    """
    s = EditorState(default_registry())
    for block_id, (type_id, x, y) in {
        "csv": ("table.read_csv", 0, 0),
        "sort1": ("table.sort", 300, 0),
        "sort2": ("table.sort", 300, 200),
        "sort3": ("table.sort", 600, 0),
        "stack": ("table.concat", 900, 100),
    }.items():
        block = s.add_block(type_id, x, y)
        s.pipeline.blocks[-1] = block.model_copy(update={"id": block_id})

    def link(a: str, ap: str, b: str, bp: str) -> None:
        s.connect(ConnectionKey(a, ap, b, bp))

    link("csv", "table", "sort1", "table")
    link("csv", "table", "sort2", "table")
    link("sort1", "table", "sort3", "table")
    link("sort3", "table", "stack", "tables")
    link("sort2", "table", "stack", "tables")
    return s


def test_group_ports_one_per_source_port(state):
    group = state.make_group(["sort1", "sort2", "sort3"], "Sorting")
    assert group.position == (300, 0)  # top-left corner of the blocks
    spec = state.view(None).spec
    node = next(n for n in spec["nodes"] if n["id"] == group.id)
    assert node["kind"] == "group" and node["type_title"] == "Group · 3 blocks"
    # One input: csv feeds two blocks inside -> one port, "(+1)".
    assert [p["name"] for p in node["inputs"]] == ["in:csv.table"]
    assert node["inputs"][0]["label"] == f"Sort{SEP}Table (+1)"
    # Outputs: sort3 and sort2 feed stack; ordered by the height of the inside block.
    assert [p["name"] for p in node["outputs"]] == ["out:sort3.table", "out:sort2.table"]
    # The main canvas shows csv, stack and the group; not the blocks inside.
    assert {n["id"] for n in spec["nodes"]} == {"csv", "stack", group.id}
    drawn = {
        (c["source_block"], c["source_port"], c["target_block"], c["target_port"])
        for c in spec["connections"]
    }
    assert drawn == {
        ("csv", "table", group.id, "in:csv.table"),  # two real connectors, one line
        (group.id, "out:sort3.table", "stack", "tables"),
        (group.id, "out:sort2.table", "stack", "tables"),
    }


def test_inside_view_has_stubs(state):
    group = state.make_group(["sort1", "sort2", "sort3"])
    assert group.name == "Group 1"
    view = state.view(group.id)
    ids = {n["id"] for n in view.spec["nodes"]}
    assert ids == {"sort1", "sort2", "sort3", "stub-in-0", "stub-out-0", "stub-out-1"}
    stub = next(n for n in view.spec["nodes"] if n["id"] == "stub-in-0")
    assert stub["label"] == f"from Read CSV{SEP}Table"
    out = next(n for n in view.spec["nodes"] if n["id"] == "stub-out-0")
    assert out["label"] == f"to {port_label(state, PortRef(block='stack', port='tables'))}"
    drawn = {(c["source_block"], c["target_block"]) for c in view.spec["connections"]}
    assert drawn == {
        ("stub-in-0", "sort1"),
        ("stub-in-0", "sort2"),
        ("sort1", "sort3"),
        ("sort3", "stub-out-0"),
        ("sort2", "stub-out-1"),
    }
    assert view.endpoint("stub-in-0", "out").port == PortRef(block="csv", port="table")
    assert view.spec["view"] == group.id


def test_real_connections_behind_a_line(state):
    group = state.make_group(["sort1", "sort2", "sort3"])
    main = state.view(None)
    into = {
        "source_block": "csv",
        "source_port": "table",
        "target_block": group.id,
        "target_port": "in:csv.table",
    }
    assert {c.target.block for c in real_connections(state, main, into)} == {"sort1", "sort2"}
    out = {
        "source_block": group.id,
        "source_port": "out:sort2.table",
        "target_block": "stack",
        "target_port": "tables",
    }
    assert [(c.source.block, c.target.block) for c in real_connections(state, main, out)] == [
        ("sort2", "stack")
    ]


def test_ungroup_gives_back_exactly_what_was_there(state):
    before = state.pipeline.model_copy(deep=True)
    group = state.make_group(["sort1", "sort2", "sort3"])
    state.move_group(group.id, 500, 400)
    ids = state.ungroup(group.id)
    assert sorted(ids) == ["sort1", "sort2", "sort3"]
    assert state.pipeline.groups == []
    assert state.pipeline.connections == before.connections
    pos = {b.id: b.position for b in state.pipeline.blocks}
    assert pos["sort1"] == (500, 400) and pos["sort2"] == (500, 600) and pos["sort3"] == (800, 400)
    assert pos["csv"] == (0, 0)


def test_one_level_and_unknown_blocks(state):
    group = state.make_group(["sort1", "sort2"])
    with pytest.raises(EditError, match="cannot contain a group"):
        state.make_group([group.id, "csv"])
    with pytest.raises(EditError, match="cannot contain a group"):
        state.make_group(["sort1", "csv"])  # sort1 is already in a group
    with pytest.raises(EditError, match="No block"):
        state.make_group(["nope"])


def test_deleting_blocks_and_groups(state):
    group = state.make_group(["sort1", "sort2"])
    state.remove_block("sort1")
    assert state.group(group.id).blocks == ["sort2"]
    state.remove_block("sort2")
    assert state.pipeline.groups == []  # the last block went: the group went
    group = state.make_group(["sort3", "stack"])
    state.delete_group(group.id)
    assert {b.id for b in state.pipeline.blocks} == {"csv"}


def test_exposed_output_is_a_port_before_it_is_used(state):
    group = state.make_group(["sort1"])
    node = next(n for n in state.view(None).spec["nodes"] if n["id"] == group.id)
    assert [p["name"] for p in node["outputs"]] == ["out:sort1.table"]  # used by sort3
    state.disconnect(ConnectionKey("sort1", "table", "sort3", "table"))
    node = next(n for n in state.view(None).spec["nodes"] if n["id"] == group.id)
    assert node["outputs"] == []
    state.set_exposed(group.id, PortRef(block="sort1", port="table"), True)
    node = next(n for n in state.view(None).spec["nodes"] if n["id"] == group.id)
    assert [p["name"] for p in node["outputs"]] == ["out:sort1.table"]
    inside = state.view(group.id).spec
    assert any(n["label"] == "not used outside yet" for n in inside["nodes"])
    with pytest.raises(EditError, match="not in this group"):
        state.set_exposed(group.id, PortRef(block="csv", port="table"), True)


def test_worst_state_of_a_group():
    from apb.gui.app import worst_state

    assert worst_state(["done", "stale", "done"]) == "stale"
    assert worst_state(["done", "error", "running"]) == "error"
    assert worst_state(["done", "skipped"]) == "done"
    assert worst_state(["skipped", "skipped"]) == "skipped"
    assert worst_state([]) == "idle"


def test_no_input_reason_tells_connected_from_wrong_type(state):
    """§3.3.5: why a connector dropped on the group finds no input."""
    group = state.make_group(["sort1", "sort2", "sort3"], "Sorting")
    table = no_input_reason(state, group, PortRef(block="csv", port="table"))
    assert table == "All matching inputs in 'Sorting' are already connected."
    const = state.add_block("table.constant", 0, 400)
    port = state.ports(const)[1][0]
    reason = no_input_reason(state, group, PortRef(block=const.id, port=port.name))
    assert reason == f"No block in 'Sorting' has an input for this output (type {port.type})."
