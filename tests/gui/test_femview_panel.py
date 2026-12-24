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
    # The last change is drawn too, also when it came while the previous one was drawing.
    expect(node(page, "FE view")).to_have_class(re.compile("apb-state-done"), timeout=30000)

    save_file(page)
    saved = json.loads((workdir / "fastener_loads.apb.json").read_text(encoding="utf-8"))
    view = next(b for b in saved["blocks"] if b["type_id"] == "fem.view")
    assert view["params"]["show"] == "mode"
    assert view["params"]["mode"] == "max T1"
    assert view["params"]["camera"] == "+x"


@pytest.mark.fem
def test_set_view_dialog_stores_the_browser_camera(page, workdir: Path):  # noqa: F811
    """Spec 14 §3.5: 3D view, standard views, Use this view stores the camera and draws."""
    page.locator(".q-drawer .q-item", has_text="FE view").first.click()
    page.wait_for_selector(".drawflow-node:has(.apb-label:text-is('FE view'))")
    select(page, "FE view")
    box = page.get_by_label("File", exact=True)
    box.fill("fem/modal.h5")
    box.blur()
    page.wait_for_timeout(400)
    page.get_by_role("button", name="Set view…").click()
    dialog = page.locator(".apb-femview-editor")
    expect(dialog).to_be_visible(timeout=15000)
    expect(dialog.locator(".apb-femview-scene canvas")).to_be_visible()
    image = dialog.locator(".apb-femview-image img")
    expect(image).to_have_attribute("src", re.compile("^data:image/png"), timeout=30000)
    first = image.get_attribute("src")

    dialog.locator(".apb-femview-editor-view", has_text="+Z").click()
    page.wait_for_timeout(400)
    # Turn the model a little with the mouse, then store the view.
    scene = dialog.locator(".apb-femview-scene canvas").bounding_box()
    page.mouse.move(scene["x"] + scene["width"] / 2, scene["y"] + scene["height"] / 2)
    page.mouse.down()
    page.mouse.move(
        scene["x"] + scene["width"] / 2 + 60, scene["y"] + scene["height"] / 2 + 40, steps=6
    )
    page.mouse.up()
    page.wait_for_timeout(300)
    dialog.locator(".apb-femview-use-view").click()
    expect(dialog.get_by_text("View stored")).to_be_visible(timeout=30000)
    assert image.get_attribute("src") != first
    dialog.get_by_role("button", name="Close", exact=True).last.click()
    page.wait_for_timeout(500)
    assert "set with Set view" in page.locator(".apb-femview-view-state").inner_text()

    save_file(page)
    saved = json.loads((workdir / "fastener_loads.apb.json").read_text(encoding="utf-8"))
    camera = next(b for b in saved["blocks"] if b["type_id"] == "fem.view")["params"]["camera"]
    assert set(camera) >= {"position", "focal_point", "view_up", "parallel_scale"}
    # from above, then turned: the camera is above the model but no longer straight above
    assert camera["position"][2] > camera["focal_point"][2]
    assert abs(camera["view_up"][2]) > 0.01


def test_without_fem_a_notice_says_once_how_to_install(workdir: Path):  # noqa: F811
    """Spec 14 §3.12: notice with the command on opening (once per session), library mark."""
    from playwright import sync_api

    from apb.femview.install import TEST_NO_FEM
    from tests.gui.test_browser import launch_gui

    url = launch_gui(workdir, "test_case.apb.json", {TEST_NO_FEM: "1"})
    try:
        with sync_api.sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:  # browser not installed
                pytest.skip(f"Playwright browser not available: {exc}")
            pg = browser.new_page(viewport={"width": 1500, "height": 900})
            pg.goto(url)
            notice = pg.locator(".apb-fem-notice")
            expect(notice).to_be_visible(timeout=15000)
            command = notice.locator(".apb-fem-command").inner_text()
            assert '-m pip install "pyvista' in command
            assert command.startswith('"')
            expect(notice.get_by_role("button", name="Copy")).to_be_visible()
            notice.get_by_role("button", name="Close").click()
            expect(notice).to_be_hidden()
            entry = pg.locator(".q-drawer .q-item", has_text="FE view").first
            expect(entry.locator(".apb-missing-extra")).to_have_text("[fem]")

            # Once per session: opening the page again does not show it again.
            pg.reload()
            pg.wait_for_selector(".drawflow-node")
            pg.wait_for_timeout(1000)
            expect(pg.locator(".apb-fem-notice")).to_have_count(0)
            browser.close()
    finally:
        url.proc.terminate()
        url.proc.wait(timeout=10)


def _fem_view_with(page, file: str) -> None:  # noqa: F811
    page.locator(".q-drawer .q-item", has_text="FE view").first.click()
    page.wait_for_selector(".drawflow-node:has(.apb-label:text-is('FE view'))")
    select(page, "FE view")
    box = page.get_by_label("File", exact=True)
    box.fill(file)
    box.blur()
    page.wait_for_timeout(400)


@pytest.mark.mess
def test_result_colours_replace_colour_by(page, workdir: Path):  # noqa: F811
    """Spec 14 §3.13: stress fields only with a stress, stored in the pipeline file."""
    _fem_view_with(page, "fem/modal.h5")
    expect(page.get_by_label("Colour by")).to_have_count(1)
    expect(page.get_by_label("Shell side")).to_have_count(0)
    page.locator(".apb-femview-contour").click()
    page.locator(".q-menu").get_by_text("Stress X (element)").click()
    expect(page.get_by_label("Shell side")).to_have_count(1)
    expect(page.get_by_label("Colour by")).to_have_count(0)
    expect(page.locator(".apb-femview-subcase")).to_have_count(1)
    expect(page.get_by_text("In each element's own coordinate system")).to_be_visible()
    save_file(page)
    saved = json.loads((workdir / "fastener_loads.apb.json").read_text(encoding="utf-8"))
    view = next(b for b in saved["blocks"] if b["type_id"] == "fem.view")
    assert view["params"]["contour"] == "stress_x"


def test_result_colours_are_off_without_potato_mess(workdir: Path):  # noqa: F811
    from playwright import sync_api

    from apb.femview.contour import TEST_NO_MESS
    from tests.gui.test_browser import launch_gui

    url = launch_gui(workdir, "fastener_loads.apb.json", {TEST_NO_MESS: "1"})
    try:
        with sync_api.sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:  # browser not installed
                pytest.skip(f"Playwright browser not available: {exc}")
            pg = browser.new_page(viewport={"width": 1500, "height": 900})
            pg.goto(url)
            pg.wait_for_selector(".drawflow-node")
            _fem_view_with(pg, "fem/modal.h5")
            expect(pg.locator(".apb-femview-nomess")).to_contain_text("not publicly available yet")
            select_box = pg.locator(".apb-femview-contour")
            expect(select_box).to_have_class(re.compile("q-field--disabled"))
            browser.close()
    finally:
        url.proc.terminate()
        url.proc.wait(timeout=10)
