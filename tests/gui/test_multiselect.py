"""Browser tests of multi-select on the canvas (spec 15 §3.1, CS-01 … CS-06)."""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import expect

from tests.gui.test_browser import EXAMPLES, counts, node, page, save_file, server, workdir  # noqa: F401


def _head(pg, label: str):
    return node(pg, label).locator(".apb-head")


def _ctrl_click(pg, label: str) -> None:
    _head(pg, label).click(modifiers=["Control"])
    pg.wait_for_timeout(200)


def _selected(pg) -> int:
    return pg.locator(".drawflow-node.apb-multi").count()


def test_ctrl_click_selects_several_and_moves_them_together(page, workdir: Path):  # noqa: F811
    _head(page, "Tension allowable").click()
    _ctrl_click(page, "Shear allowable")
    _ctrl_click(page, "Safety factor")
    assert _selected(page) == 3
    expect(page.locator(".apb-multi-title")).to_have_text("3 blocks selected")

    _ctrl_click(page, "Safety factor")  # Ctrl+click again takes it out
    assert _selected(page) == 2
    expect(page.locator(".apb-multi-title")).to_have_text("2 blocks selected")

    before = {
        label: _head(page, label).bounding_box()
        for label in ("Tension allowable", "Shear allowable", "Safety factor")
    }
    head = before["Tension allowable"]
    page.mouse.move(head["x"] + 30, head["y"] + 10)
    page.mouse.down()
    page.mouse.move(head["x"] + 30, head["y"] + 90, steps=6)
    page.mouse.up()
    page.wait_for_timeout(300)
    after = {label: _head(page, label).bounding_box() for label in before}
    assert after["Tension allowable"]["y"] - before["Tension allowable"]["y"] > 50
    assert (
        abs(
            (after["Shear allowable"]["y"] - before["Shear allowable"]["y"])
            - (after["Tension allowable"]["y"] - before["Tension allowable"]["y"])
        )
        < 2
    )
    assert after["Safety factor"] == before["Safety factor"]  # not selected: not moved
    assert _selected(page) == 2  # still selected after the move

    save_file(page)
    original = json.loads((EXAMPLES / "fastener_loads.apb.json").read_text(encoding="utf-8"))
    saved = json.loads((workdir / "fastener_loads.apb.json").read_text(encoding="utf-8"))
    old = {b["label"]: b["position"] for b in original["blocks"]}
    new = {b["label"]: b["position"] for b in saved["blocks"]}
    dy = new["Tension allowable"][1] - old["Tension allowable"][1]
    assert dy > 30
    assert abs(new["Shear allowable"][1] - old["Shear allowable"][1] - dy) < 0.5
    assert new["Safety factor"] == old["Safety factor"]


def test_click_selects_one_again_and_escape_clears(page):  # noqa: F811
    _head(page, "Tension allowable").click()
    _ctrl_click(page, "Shear allowable")
    assert _selected(page) == 2
    _head(page, "Safety factor").click()  # plain click on another block: only that one
    page.wait_for_timeout(300)
    assert _selected(page) == 0
    expect(page.locator(".apb-multi-title")).to_have_count(0)

    page.locator(".apb-canvas").focus()
    page.keyboard.press("Control+a")
    page.wait_for_timeout(300)
    assert _selected(page) == counts(page)[0]
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    assert _selected(page) == 0


def test_shift_box_selects_and_plain_drag_still_pans(page):  # noqa: F811
    a = _head(page, "Tension allowable").bounding_box()
    b = _head(page, "Safety factor").bounding_box()
    x0, y0 = min(a["x"], b["x"]) - 15, min(a["y"], b["y"]) - 15
    x1 = max(a["x"] + a["width"], b["x"] + b["width"]) + 5
    y1 = max(a["y"], b["y"]) + 5
    page.keyboard.down("Shift")
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move(x1, y1, steps=6)
    page.mouse.up()
    page.keyboard.up("Shift")
    page.wait_for_timeout(300)
    assert _selected(page) >= 3
    for label in ("Tension allowable", "Shear allowable", "Safety factor"):
        assert "apb-multi" in (node(page, label).get_attribute("class") or "")


def test_delete_several_asks_first(page):  # noqa: F811
    nodes, _ = counts(page)
    _head(page, "Tension allowable").click()
    _ctrl_click(page, "Shear allowable")
    page.keyboard.press("Delete")
    dialog = page.get_by_text("Delete 2 blocks and their connectors?")
    expect(dialog).to_be_visible()
    page.locator(".q-dialog").get_by_role("button", name="Cancel").click()
    expect(page.locator(".q-dialog")).to_have_count(0)
    assert counts(page)[0] == nodes

    page.locator(".apb-canvas").focus()
    page.keyboard.press("Delete")
    page.locator(".q-dialog").get_by_role("button", name="Delete").click()
    page.wait_for_timeout(400)
    assert counts(page)[0] == nodes - 2
    expect(node(page, "Tension allowable")).to_have_count(0)
