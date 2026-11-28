"""Browser test of the FE view panel (spec 14 §3.5): show buttons, choices, views, preview."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.gui.test_browser import node, page, save_file, select, server, workdir  # noqa: F401


@pytest.mark.fem
def test_femview_panel_choices_views_and_live_preview(page, workdir: Path):  # noqa: F811
    page.locator(".q-drawer .q-item", has_text="FE view").first.click()
    page.wait_for_selector(".drawflow-node:has(.apb-label:text-is('FE view'))")
    select(page, "FE view")
    assert page.locator(".apb-femview-show-button").count() == 3
    assert page.locator(".apb-femview-view").count() == 7
    assert "standard: Iso" in page.locator(".apb-femview-view-state").inner_text()

    box = page.get_by_label("File", exact=True)
    box.fill("fem/modal.h5")
    box.blur()
    page.wait_for_timeout(400)

    # Mode shape: the modes of the file and "largest effective mass" are offered.
    page.get_by_role("button", name="Mode shape").click()
    page.wait_for_timeout(500)
    assert "apb-chosen" in page.locator(".apb-femview-show-button").nth(2).get_attribute("class")
    page.locator(".apb-femview-mode").click()
    menu = page.locator(".q-menu")
    expect(menu.get_by_text("Mode 1 - 25.71 Hz")).to_be_visible()
    menu.get_by_text("Largest effective mass in T1").click()
    page.wait_for_timeout(300)
    assert page.get_by_label("Scale").count() == 1  # only for deformed and mode shapes

    # A standard view button stores the view; the live preview draws the image.
    page.get_by_role("button", name="From +X (looking along -X)").click()
    page.wait_for_timeout(400)
    assert "standard: +X" in page.locator(".apb-femview-view-state").inner_text()
    expect(page.locator(".q-tab-panels img").first).to_be_visible(timeout=30000)
    expect(node(page, "FE view")).to_have_class(re.compile("apb-state-done"))

    save_file(page)
    saved = json.loads((workdir / "fastener_loads.apb.json").read_text(encoding="utf-8"))
    view = next(b for b in saved["blocks"] if b["type_id"] == "fem.view")
    assert view["params"]["show"] == "mode"
    assert view["params"]["mode"] == "max T1"
    assert view["params"]["camera"] == "+x"
