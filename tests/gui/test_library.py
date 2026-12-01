"""Browser tests of the block library (spec 06 §3.9): blocks look, expand/collapse, drag."""

from __future__ import annotations

from playwright.sync_api import expect

from tests.gui.test_browser import counts, page, server, workdir  # noqa: F401


def _bg(locator) -> str:
    return locator.evaluate("el => getComputedStyle(el).backgroundColor")


def test_entries_have_the_canvas_header_colour(page):  # noqa: F811
    """GUI-39: a library entry and a canvas block of one category share the header colour."""
    entry = page.locator(".apb-lib-block", has_text="Nastran HDF5 results").first
    head = page.locator(".drawflow-node.apb-cat-input .apb-head").first
    assert _bg(entry) == _bg(head) == "rgb(230, 240, 255)"
    figures = page.locator(".apb-lib-block", has_text="Graph").first
    assert _bg(figures) == "rgb(243, 232, 255)"  # new colour for Figures
    checks = page.locator(".apb-lib-block", has_text="Requirement check").first
    assert _bg(checks) == "rgb(224, 242, 241)"  # new colour for Checks


def test_expand_and_collapse_all(page):  # noqa: F811
    """GUI-40: the buttons open/close every category; with a search only the matching ones."""
    entries = page.locator(".apb-lib-block")
    total = entries.count()
    page.locator(".apb-lib-collapse").click()
    expect(page.locator(".apb-lib-block:visible")).to_have_count(0)
    page.locator(".apb-lib-expand").click()
    expect(page.locator(".apb-lib-block:visible")).to_have_count(total)

    page.get_by_placeholder("Search…").fill("graph")
    expect(page.locator(".apb-lib-block:visible")).to_have_count(1)
    page.locator(".apb-lib-collapse").click()
    expect(page.locator(".apb-lib-block:visible")).to_have_count(0)
    page.locator(".apb-lib-expand").click()
    expect(page.locator(".apb-lib-block:visible")).to_have_count(1)


def _drop(pg, title: str, x: float, y: float) -> None:
    canvas = pg.locator(".apb-canvas")
    pg.locator(".apb-lib-block", has_text=title).first.drag_to(
        canvas, target_position={"x": x, "y": y}
    )
    pg.wait_for_timeout(500)


def test_drag_places_the_block_where_it_is_dropped(page):  # noqa: F811
    """GUI-41: the block's top-left corner lands at the drop point, also after zooming."""
    canvas = page.locator(".apb-canvas")
    box = canvas.bounding_box()
    nodes, _ = counts(page)

    _drop(page, "Read CSV", 120, 380)
    assert counts(page)[0] == nodes + 1
    b = page.locator(".drawflow-node").last.bounding_box()
    assert abs(b["x"] - (box["x"] + 120)) < 4
    assert abs(b["y"] - (box["y"] + 380)) < 4
    expect(page.locator(".apb-panel")).to_contain_text("Read CSV")

    # Zoomed out (Ctrl + wheel): the corner still lands at the drop point.
    page.mouse.move(box["x"] + 300, box["y"] + 200)
    page.keyboard.down("Control")
    page.mouse.wheel(0, 200)
    page.keyboard.up("Control")
    page.wait_for_timeout(300)
    _drop(page, "Graph", 400, 300)
    assert counts(page)[0] == nodes + 2
    b = page.locator(".drawflow-node").last.bounding_box()
    assert abs(b["x"] - (box["x"] + 400)) < 4
    assert abs(b["y"] - (box["y"] + 300)) < 4


def test_click_still_adds_a_block(page):  # noqa: F811
    nodes, _ = counts(page)
    page.locator(".apb-lib-block", has_text="Read CSV").first.click()
    page.wait_for_timeout(400)
    assert counts(page)[0] == nodes + 1
