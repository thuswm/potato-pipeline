"""Colour groups (no VTK) and off-screen rendering (spec 14 FV-02 … FV-11, §3.10).

Images are not compared with stored images (GPU and software rendering differ slightly):
the tests check size, that something is drawn, and that options change the image.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from apb.femview import Elements, Mesh, list_results, read_field, read_mesh
from apb.femview.groups import NO_PROPERTY_COLORS, ViewOptions, groups, legend, visible_bounds
from apb.femview.mesh import auto_scale
from tests.conftest import GLOBAL_H5, MODAL_H5

# --- groups and scale (always run) ---------------------------------------------------------


def test_colour_by_property_gives_one_group_per_pid() -> None:
    mesh = read_mesh(MODAL_H5)
    labels = [label for label, _ in legend(groups(mesh, ViewOptions()))]
    assert labels == ["PID 1", "PID 2", "PID 3", "PID 4", "PID 5", "PID 6", "RBE2"]
    colors = [c for _, c in legend(groups(mesh, ViewOptions()))]
    assert len(set(colors)) == len(colors)  # RBE2 never looks like a property
    assert colors[-1] == NO_PROPERTY_COLORS["RBE2"]


def test_colour_by_type_and_uniform() -> None:
    mesh = read_mesh(MODAL_H5)
    by_type = [label for label, _ in legend(groups(mesh, ViewOptions(color_by="type")))]
    assert by_type == ["CQUAD4", "CBUSH", "RBE2"]
    uniform = {c for _, c in legend(groups(mesh, ViewOptions(color_by="uniform")))}
    assert len(uniform) == 2  # faces light, lines dark


def test_hidden_properties_and_kinds() -> None:
    mesh = read_mesh(MODAL_H5)
    shown = groups(mesh, ViewOptions(hide_pids=[1, 2, 3], hide_kinds=["RBE2", "CBUSH"]))
    assert [g.label for g in shown] == ["PID 4"]
    low, high = visible_bounds(mesh, shown)
    all_low, all_high = mesh.bounds()
    assert np.all(low >= all_low) and np.all(high <= all_high)
    assert not np.allclose(high - low, all_high - all_low)


def test_auto_scale_is_ten_percent_of_the_model() -> None:
    mesh = read_mesh(MODAL_H5)
    field = read_field(MODAL_H5, mesh, list_results(MODAL_H5)[0])
    scale = auto_scale(mesh, field)
    assert scale * field.max_magnitude() == pytest.approx(0.1 * mesh.size, rel=0.05)


def test_bounds_include_the_deformed_shape() -> None:
    mesh = read_mesh(GLOBAL_H5)
    shown = groups(mesh, ViewOptions())
    moved = mesh.xyz + np.array([0.0, 0.0, 100.0])
    _, high = visible_bounds(mesh, shown, moved)
    assert high[2] == pytest.approx(mesh.xyz[:, 2].max() + 100)


# --- rendering (needs [fem]) ---------------------------------------------------------------


def _pixels(path: Path) -> np.ndarray:
    from PIL import Image

    with Image.open(path) as img:
        return np.asarray(img.convert("RGB"))


@pytest.mark.fem
def test_model_image(tmp_path: Path) -> None:
    from apb.femview.render import ImageOptions, render_png

    mesh = read_mesh(MODAL_H5)
    out = tmp_path / "model.png"
    info = render_png(mesh, out, "iso", ImageOptions(width_px=400, height_px=250, title="Model"))
    pixels = _pixels(out)
    assert pixels.shape == (250, 400, 3)
    assert len(np.unique(pixels.reshape(-1, 3), axis=0)) > 10
    assert info.scale == 0.0
    assert info.camera.focal_point == pytest.approx(tuple(mesh.center))
    assert info.warnings == []


@pytest.mark.fem
def test_options_change_the_image(tmp_path: Path) -> None:
    from apb.femview.render import ImageOptions, render_png

    mesh = read_mesh(MODAL_H5)
    field = read_field(MODAL_H5, mesh, list_results(MODAL_H5)[0])
    small = {"width_px": 320, "height_px": 200}

    def draw(name: str, **kwargs: object) -> np.ndarray:
        deformation = kwargs.pop("deformation", None)
        out = tmp_path / f"{name}.png"
        render_png(
            mesh,
            out,
            "+x",
            ImageOptions(**small, **kwargs),  # type: ignore[arg-type]
            deformation=deformation,  # type: ignore[arg-type]
            scale=auto_scale(mesh, field),
        )
        return _pixels(out)

    base = draw("base")
    assert not np.array_equal(base, draw("mode", deformation=field))
    assert not np.array_equal(base, draw("noconstraints", constraints=False))
    assert not np.array_equal(base, draw("bytype", color_by="type"))
    assert not np.array_equal(base, draw("perspective", projection="perspective"))


@pytest.mark.fem
def test_conm2_grounded_cbush_and_nothing_visible(tmp_path: Path) -> None:
    from apb.femview.render import ImageOptions, render_png

    mesh = Mesh(
        node_ids=np.array([1, 2, 3]),
        xyz=np.array([[0.0, 0, 0], [1, 0, 0], [1, 1, 0]]),
        elements={
            "CBUSH": Elements(
                "CBUSH", np.array([10, 11]), np.array([5, 5]), np.array([[0, 1], [2, -1]])
            ),
            "CONM2": Elements("CONM2", np.array([20]), np.array([0]), np.array([[2]])),
        },
    )
    opts = ImageOptions(width_px=200, height_px=200)
    info = render_png(mesh, tmp_path / "a.png", "+z", opts)
    assert [label for label, _ in info.legend] == ["PID 5", "CONM2"]
    hidden = opts.model_copy(update={"hide_kinds": ["CBUSH", "CONM2"]})
    info = render_png(mesh, tmp_path / "b.png", "+z", hidden)
    assert info.warnings and "nothing to draw" in info.warnings[0]
    assert (tmp_path / "b.png").exists()
