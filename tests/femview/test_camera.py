"""Camera, standard views and Fit (spec 14 FV-05, FV-06)."""

from __future__ import annotations

import numpy as np
import pytest

from apb.femview.camera import STANDARD_VIEWS, Camera, fit, resolve, standard_view

LOW, HIGH = (0.0, 0.0, 0.0), (4.0, 2.0, 1.0)
CENTER = (2.0, 1.0, 0.5)


@pytest.mark.parametrize("name", STANDARD_VIEWS)
def test_standard_views_look_at_the_centre(name: str) -> None:
    cam = standard_view(name, LOW, HIGH)
    assert cam.focal_point == pytest.approx(CENTER)
    assert float(np.dot(cam.direction, cam.view_up)) == pytest.approx(0.0, abs=1e-12)


def test_plus_x_looks_along_minus_x_with_z_up() -> None:
    cam = standard_view("+x", LOW, HIGH)
    assert cam.direction == pytest.approx((-1, 0, 0))
    assert cam.view_up == pytest.approx((0, 0, 1))
    assert cam.position[0] > HIGH[0]


def test_top_view_keeps_y_up() -> None:
    cam = standard_view("+z", LOW, HIGH)
    assert cam.direction == pytest.approx((0, 0, -1))
    assert cam.view_up == pytest.approx((0, 1, 0))


def test_fit_uses_the_image_aspect() -> None:
    # from +z the box is 4 wide and 2 high; a wide image is limited by the height,
    # a square image by the width
    wide = standard_view("+z", LOW, HIGH, aspect=4.0)
    square = standard_view("+z", LOW, HIGH, aspect=1.0)
    assert wide.parallel_scale == pytest.approx(1.0 * 1.08)
    assert square.parallel_scale == pytest.approx(2.0 * 1.08)


def test_perspective_fit_moves_the_camera_back() -> None:
    ortho = standard_view("+x", LOW, HIGH)
    persp = standard_view("+x", LOW, HIGH, projection="perspective")
    half = persp.parallel_scale
    expected = half / np.tan(np.radians(30) / 2) + 2.0  # + half depth along X
    assert persp.distance == pytest.approx(expected)
    assert ortho.parallel_scale == pytest.approx(persp.parallel_scale)


def test_fit_keeps_direction_of_a_stored_camera() -> None:
    cam = Camera(position=(10, 10, 0), focal_point=(9, 9, 0), view_up=(0, 0, 1), parallel_scale=7)
    fitted = fit(cam, LOW, HIGH)
    assert fitted.direction == pytest.approx(cam.direction)
    assert fitted.focal_point == pytest.approx(CENTER)


def test_up_parallel_to_view_direction_gets_a_fallback() -> None:
    cam = Camera(position=(0, 0, 5), focal_point=(0, 0, 0), view_up=(0, 0, 1), parallel_scale=1)
    fitted = fit(cam, LOW, HIGH)
    assert float(np.dot(fitted.direction, fitted.view_up)) == pytest.approx(0.0, abs=1e-12)


def test_resolve_fits_names_but_keeps_stored_cameras() -> None:
    stored = Camera(position=(1, 2, 3), focal_point=(0, 0, 0), view_up=(0, 0, 1), parallel_scale=9)
    assert resolve(stored, LOW, HIGH) is stored
    assert resolve("iso", LOW, HIGH).focal_point == pytest.approx(CENTER)


def test_camera_round_trips_through_json() -> None:
    cam = standard_view("iso", LOW, HIGH)
    assert Camera.model_validate_json(cam.model_dump_json()) == cam


def test_unknown_view_name() -> None:
    with pytest.raises(ValueError, match="unknown view"):
        standard_view("top", LOW, HIGH)
