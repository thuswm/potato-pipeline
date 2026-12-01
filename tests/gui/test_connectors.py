"""Browser tests of right-angled connectors (spec 15 §3.2, CS-10 … CS-12)."""

from __future__ import annotations

import json
from pathlib import Path

from tests.gui.test_browser import node, page, save_file, server, workdir  # noqa: F401


def _paths(pg) -> list[str]:
    return pg.locator(".drawflow svg.connection .main-path").evaluate_all(
        "els => els.map(e => e.getAttribute('d'))"
    )


def _set_style(pg, label: str) -> None:
    pg.get_by_role("button", name="Pipeline", exact=True).click()
    pg.get_by_text("Variables and settings…").click()
    pg.locator(".apb-connector-style").click()
    pg.locator(".q-menu").get_by_text(label, exact=True).click()
    pg.get_by_role("button", name="Apply").click()
    pg.wait_for_timeout(500)


def _saved(folder: Path) -> dict:
    return json.loads((folder / "fastener_loads.apb.json").read_text(encoding="utf-8"))


def test_style_setting_switches_the_drawing_and_is_saved(page, workdir: Path):  # noqa: F811
    assert all(" C " in d for d in _paths(page))  # the example: curved
    _set_style(page, "Right-angled")
    paths = _paths(page)
    assert paths and not any(" C " in d for d in paths)
    assert all(" Q " in d or d.count(" L ") == 1 for d in paths)  # corners, or straight
    assert any(d.count(" L ") == 1 and " Q " not in d for d in paths)  # level: one straight line
    save_file(page)
    assert _saved(workdir)["settings"]["connector_style"] == "right_angled"
    _set_style(page, "Curved")
    assert all(" C " in d for d in _paths(page))


def _vertical_x(d: str) -> float | None:
    """x of the vertical part of a forward right-angled path (None if straight/backward)."""
    import re

    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", d)]
    sx, sy, ex, ey = nums[0], nums[1], nums[-2], nums[-1]
    if abs(sy - ey) < 1 or ex - sx < 40:
        return None
    # the first corner: "M sx sy L ax ay Q cx cy …" → cx is the vertical part
    return nums[4]


def test_vertical_part_can_be_dragged_and_is_saved(page, workdir: Path):  # noqa: F811
    _set_style(page, "Right-angled")
    svg = page.locator(".drawflow svg.connection").all()
    target = None
    for s in svg:
        x = _vertical_x(s.locator(".main-path").get_attribute("d"))
        if x is not None:
            target = (s, x)
            break
    assert target is not None
    s, x = target
    path = s.locator(".main-path")
    d0 = path.get_attribute("d")
    # A screen point on the vertical part: the middle of the path's bounding box in y.
    box = path.bounding_box()
    # Find the vertical part on screen by scanning the path's box for the ew-resize hover.
    y = box["y"] + box["height"] / 2
    hit = None
    for i in range(int(box["width"]) + 1):
        page.mouse.move(box["x"] + i, y)
        if path.evaluate("e => e.classList.contains('apb-bendable')"):
            hit = box["x"] + i
            break
    assert hit is not None, "no draggable vertical part found"
    page.mouse.down()
    page.mouse.move(hit + 25, y, steps=5)
    page.mouse.up()
    page.wait_for_timeout(400)
    d1 = path.get_attribute("d")
    assert d1 != d0
    assert _vertical_x(d1) != x
    save_file(page)
    bends = [c.get("bend") for c in _saved(workdir)["connections"] if c.get("bend") is not None]
    assert len(bends) == 1
    assert 0.05 <= bends[0] <= 0.95 and bends[0] != 0.5

    # Opened again, the connector is drawn with its bend.
    page.reload()
    page.wait_for_selector(".drawflow-node")
    page.wait_for_timeout(800)
    want = _vertical_x(d1)
    assert want is not None
    found = [_vertical_x(d) for d in _paths(page)]
    assert any(v is not None and abs(v - want) < 1 for v in found)
