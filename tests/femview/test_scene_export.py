"""glTF for the 3D view and the browser camera (spec 14 §3.5, §3.8): no VTK needed."""

from __future__ import annotations

import numpy as np
import pytest

from apb.femview import list_results, read_field, read_mesh
from apb.femview.camera import BrowserView, from_browser, standard_view, to_browser
from apb.femview.groups import ViewOptions
from apb.femview.scene_export import model_glb, read_glb, srgb_to_linear
from tests.conftest import GLOBAL_H5, MODAL_H5


def _accessor_array(doc: dict, blob: bytes, index: int) -> np.ndarray:
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    dtype = np.float32 if acc["componentType"] == 5126 else np.uint32
    width = 3 if acc["type"] == "VEC3" else 1
    data = np.frombuffer(blob, dtype=dtype, count=acc["count"] * width, offset=view["byteOffset"])
    return data.reshape(-1, 3) if width == 3 else data


def test_modal_model_as_glb() -> None:
    mesh = read_mesh(MODAL_H5)
    doc, blob = read_glb(model_glb(mesh))
    assert doc["asset"]["version"] == "2.0"
    prims = doc["meshes"][0]["primitives"]
    modes = [p["mode"] for p in prims]
    # 4 shell properties (triangles + edges each), 2 CBUSH properties, RBE2, constraints
    assert modes.count(4) == 4
    assert modes.count(1) == 4 + 2 + 1
    assert modes.count(0) == 1
    positions = _accessor_array(doc, blob, 0)
    assert positions.shape == (3008, 3)
    np.testing.assert_allclose(positions, mesh.xyz, atol=1e-6)  # Z up, not turned
    triangles = sum(doc["accessors"][p["indices"]]["count"] for p in prims if p["mode"] == 4)
    assert triangles == 3000 * 2 * 3
    for view in doc["bufferViews"]:
        assert view["byteOffset"] % 4 == 0


def test_options_and_deformed_points() -> None:
    mesh = read_mesh(MODAL_H5)
    plain = read_glb(model_glb(mesh, ViewOptions(edges=False, constraints=False)))[0]
    assert [p["mode"] for p in plain["meshes"][0]["primitives"]].count(1) == 3  # no edges
    assert 0 not in [p["mode"] for p in plain["meshes"][0]["primitives"]]
    field = read_field(MODAL_H5, mesh, list_results(MODAL_H5)[0])
    moved = mesh.xyz + 2.0 * field.translations
    doc, blob = read_glb(model_glb(mesh, points=moved))
    np.testing.assert_allclose(_accessor_array(doc, blob, 0), moved, atol=1e-5)


def test_conm2_points_and_empty_model() -> None:
    mesh = read_mesh(GLOBAL_H5)
    doc, _ = read_glb(model_glb(mesh))
    assert 0 in [p["mode"] for p in doc["meshes"][0]["primitives"]]
    hidden = ViewOptions(hide_kinds=["CBUSH", "RBE2", "CONM2"], constraints=False)
    empty, _ = read_glb(model_glb(mesh, hidden))
    assert "meshes" not in empty


def test_colours_are_linear() -> None:
    assert srgb_to_linear("#ffffff") == [1.0, 1.0, 1.0, 1.0]
    assert srgb_to_linear("#000000")[:3] == [0.0, 0.0, 0.0]
    assert srgb_to_linear("#808080")[0] == pytest.approx(0.2158605, abs=1e-6)


def test_browser_camera_round_trip_orthographic() -> None:
    cam = standard_view("iso", (0, 0, 0), (4, 2, 1))
    view = to_browser(cam, base_height=10.0)
    assert view.zoom == pytest.approx(10.0 / (2 * cam.parallel_scale))
    back = from_browser(view, 10.0, "orthographic")
    assert back.position == pytest.approx(cam.position)
    assert back.focal_point == pytest.approx(cam.focal_point)
    assert back.view_up == pytest.approx(cam.view_up)
    assert back.parallel_scale == pytest.approx(cam.parallel_scale)


def test_browser_camera_perspective_and_up_correction() -> None:
    view = BrowserView(position=(0, -10, 0), target=(0, 0, 0), up=(0, 0.5, 1), zoom=3)
    cam = from_browser(view, 10.0, "perspective", view_angle=30)
    assert cam.view_up == pytest.approx((0, 0, 1))  # made at right angles to the view
    assert cam.parallel_scale == pytest.approx(10 * np.tan(np.radians(15)))
