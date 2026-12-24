"""Browser tests of groups on the canvas (spec 15 §3.3, CS-20 … CS-26)."""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import expect

from tests.gui.test_browser import counts, drag, node, page, save_file, server, workdir  # noqa: F401

ALLOWABLES = ("Tension allowable", "Shear allowable", "Safety factor")


def _saved(folder: Path) -> dict:
    return json.loads((folder / "fastener_loads.apb.json").read_text(encoding="utf-8"))


def _group(pg, labels: tuple[str, ...], name: str) -> None:
    node(pg, labels[0]).locator(".apb-head").click()
    for label in labels[1:]:
        node(pg, label).locator(".apb-head").click(modifiers=["Control"])
    if len(labels) > 1:
        pg.locator(".apb-group-button").click()
    else:
        pg.keyboard.press("Control+g")  # one block: no multi-select panel, the shortcut
    box = pg.locator(".apb-group-name input")
    box.fill(name)
    box.press("Enter")
    pg.wait_for_timeout(800)


def test_group_open_leave_and_ungroup(page, workdir: Path):  # noqa: F811
    nodes, _ = counts(page)
    _group(page, ALLOWABLES, "Allowables")
    assert counts(page)[0] == nodes - 2  # three blocks became one group block
    group = node(page, "Allowables")
    expect(group).to_have_class(__import__("re").compile("apb-kind-group"))
    expect(group.locator(".apb-sub")).to_have_text("Group · 3 blocks")
    # One output port per inside source: three constants feed Fastener margins.
    assert group.locator(".outputs .output").count() == 3
    expect(group.locator(".apb-out").first).to_contain_text("allowable")
    for label in ALLOWABLES:
        expect(node(page, label)).to_have_count(0)

    save_file(page)
    groups = _saved(workdir)["groups"]
    assert [g["name"] for g in groups] == ["Allowables"] and len(groups[0]["blocks"]) == 3

    # Open: the blocks inside and three stubs to "Fastener margins".
    group.locator(".apb-head").dblclick()
    page.wait_for_timeout(800)
    expect(page.locator(".apb-pathbar")).to_be_visible()
    expect(page.locator(".apb-pathbar-name")).to_have_text("Allowables")
    assert counts(page)[0] == 6
    expect(page.locator(".apb-kind-stub")).to_have_count(3)
    expect(page.locator(".apb-kind-stub").first).to_contain_text("to Fastener margins")

    # Esc goes back; the group is selected.
    page.locator(".apb-canvas").focus()
    page.keyboard.press("Escape")
    page.wait_for_timeout(800)
    expect(page.locator(".apb-pathbar")).to_be_hidden()
    assert counts(page)[0] == nodes - 2
    expect(page.locator(".apb-group-label input")).to_have_value("Allowables")

    page.locator(".apb-ungroup").click()
    page.wait_for_timeout(800)
    assert counts(page) == (nodes, counts(page)[1])
    for label in ALLOWABLES:
        expect(node(page, label)).to_have_count(1)
    save_file(page)
    assert _saved(workdir)["groups"] == []


def test_connector_dropped_on_a_group_asks_for_the_port_inside(page):  # noqa: F811
    _group(page, ("Fastener report",), "Report group")
    _, lines = counts(page)
    source = node(page, "Critical fastener").locator(".outputs .output").first
    drag(page, source, node(page, "Report group").locator(".apb-head"))
    menu = page.locator(".apb-group-ports")
    expect(menu).to_be_visible()
    choice = menu.locator(".apb-group-port-choice")
    expect(choice.first).to_contain_text("Fastener report")
    choice.first.click()
    page.wait_for_timeout(800)
    assert counts(page)[1] == lines + 1  # a new line into the group's new input port


def test_connector_dropped_on_a_full_group_says_why(page):  # noqa: F811
    _group(page, ("Fastener margins",), "Margins group")
    _, lines = counts(page)
    source = node(page, "Safety factor").locator(".outputs .output").first
    drag(page, source, node(page, "Margins group").locator(".apb-head"))
    message = "All matching inputs in 'Margins group' are already connected."
    expect(page.get_by_text(message)).to_be_visible()
    expect(page.locator(".apb-group-ports")).to_have_count(0)
    assert counts(page)[1] == lines


def test_a_group_cannot_contain_a_group(page):  # noqa: F811
    _group(page, ("Tension allowable", "Shear allowable"), "Pair group")
    node(page, "Pair group").locator(".apb-head").click()
    node(page, "Safety factor").locator(".apb-head").click(modifiers=["Control"])
    page.locator(".apb-group-button").click()
    expect(page.get_by_text("A group cannot contain a group.")).to_be_visible()


def test_group_block_shows_the_run_state_of_its_blocks(page):  # noqa: F811
    """CS-25: after a run the group block is done like its blocks."""
    from tests.gui.test_browser import run_all

    _group(page, ALLOWABLES, "Allowables")
    run_all(page)
    expect(node(page, "Allowables")).to_have_class(
        __import__("re").compile("apb-state-done"), timeout=30000
    )


def test_use_outside_the_group_adds_a_port(page):  # noqa: F811
    """§3.3.5: an inside output that nothing outside uses yet becomes a group port."""
    _group(page, ("Fastener report",), "Report group")
    group = node(page, "Report group")
    assert group.locator(".outputs .output").count() == 0
    group.locator(".apb-head").dblclick()
    page.wait_for_timeout(800)
    node(page, "Fastener report").locator(".apb-head").click()
    page.locator(".apb-use-outside").first.click()
    page.wait_for_timeout(600)
    expect(page.locator(".apb-kind-stub", has_text="not used outside yet")).to_have_count(1)
    page.locator(".apb-pathbar-back").click()
    page.wait_for_timeout(800)
    assert node(page, "Report group").locator(".outputs .output").count() == 1
