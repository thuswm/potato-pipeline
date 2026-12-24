"""Result colours in the FE view, drawn by potato-mess (spec 14 §3.13)."""

from __future__ import annotations

import io
import shutil
from pathlib import Path

import h5py
import pytest

from apb.blocks.fem.view import FemView, FemViewParams, make_job
from apb.blocks.nastran.h5reader import read_result
from apb.engine import RunContext
from apb.femview import contour as contour_module
from apb.femview.camera import Camera
from apb.femview.contour import TEST_NO_MESS, Contour, have_mess, mess_view, no_mess_message
from apb.femview.render_job import InputError
from apb.units import UnitSystem
from tests.conftest import MODAL_H5, STRESS_DIR

PLATE_H5 = Path(__file__).resolve().parents[2] / "examples" / "data" / "synthetic_plate.h5"


@pytest.fixture
def plate(tmp_path: Path) -> Path:
    """The generated plate with shell stresses, without its CONM2 (not as Nastran writes it)."""
    path = tmp_path / "plate.h5"
    shutil.copy(PLATE_H5, path)
    with h5py.File(path, "a") as h5:
        del h5["NASTRAN/INPUT/ELEMENT/CONM2"]
    return path


def draw(path: Path, tmp_path: Path, **params: object) -> tuple[bytes, list[str]]:
    lines: list[str] = []
    ctx = RunContext(block_id="v", pipeline_dir=tmp_path, output_dir=tmp_path)
    ctx.log = lines.append  # type: ignore[method-assign, assignment]
    settings = FemViewParams.model_validate(
        {"file": str(path), "width_px": 400, "height_px": 300, **params}
    )
    figure = FemView().run(settings, {}, ctx)["figure"]
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png")
    return buffer.getvalue(), lines


# --- without potato-mess (always run) ------------------------------------------------------


@pytest.mark.parametrize(
    ("quantity", "side", "name", "title"),
    [
        ("displacement", "z2", "displacement:magnitude", "Displacement"),
        ("displacement_z", "max", "displacement:T3", "Displacement Z"),
        ("von_mises", "max", "shell_stress:von_mises", "Stress von Mises max(Z1, Z2)"),
        ("von_mises", "z2", "shell_stress:von_mises2", "Stress von Mises Z2"),
        ("stress_x", "max", "shell_stress:sx1", "Stress X Z1"),
        ("stress_xy", "z2", "shell_stress:sxy2", "Stress XY Z2"),
    ],
)
def test_names_and_legend_titles(quantity: str, side: str, name: str, title: str) -> None:
    contour = Contour.model_validate({"quantity": quantity, "side": side, "unit": "u"})
    assert contour.mess_name() == name
    assert contour.legend_title() == f"{title} [u]"


def test_old_pipelines_have_no_contour_and_do_not_need_potato_mess() -> None:
    assert make_job(FemViewParams(), MODAL_H5, UnitSystem.SI).contour is None


def test_legend_unit_follows_the_unit_system() -> None:
    def unit(units: UnitSystem, **params: object) -> str:
        job = make_job(FemViewParams.model_validate(params), PLATE_H5, units)
        assert job.contour is not None
        return job.contour.unit

    assert unit(UnitSystem.SI, contour="von_mises") == "Pa"
    assert unit(UnitSystem.SI_MM, contour="von_mises") == "MPa"
    assert unit(UnitSystem.SI_MM, contour="displacement", show="deformed") == "mm"
    assert unit(UnitSystem.SI, contour="displacement", show="mode") == ""  # no physical size


def test_legend_must_not_run_backwards() -> None:
    with pytest.raises(ValueError, match="the first must be the smaller"):
        make_job(FemViewParams(contour="von_mises", legend_min=5, legend_max=1), PLATE_H5)


def test_view_for_potato_mess() -> None:
    camera = Camera(position=(1, 2, 3), focal_point=(0, 0, 0), view_up=(0, 0, 1), parallel_scale=2)
    params = FemViewParams(
        show="mode", mode="max T1", contour="displacement", camera=camera, legend_bands=8,
        hide_kinds=["RBE2"], title="Mode {mode}, {frequency} Hz, scale {scale}",
    )  # fmt: skip
    view, case = mess_view(make_job(params, MODAL_H5))
    assert view["mode"] == case["mode"] == 7 and "subcase" not in view
    assert view["title"] == f"Mode 7, {case['frequency']:.2f} Hz, scale {{scale}}"
    assert view["contour"] == "displacement:magnitude" and view["legend_bands"] == 8
    assert view["hide_types"] == ["RBE2"] and view["camera"]["parallel_scale"] == 2


def test_colours_on_the_undeformed_model_use_the_subcase() -> None:
    view, _ = mess_view(make_job(FemViewParams(contour="von_mises", subcase=2), PLATE_H5))
    assert view["show"] == "model" and view["subcase"] == 2 and view["title"] == "Subcase 2"


def test_unknown_title_placeholder_is_an_input_error() -> None:
    with pytest.raises(InputError, match="use only"):
        mess_view(make_job(FemViewParams(contour="von_mises", title="{load}"), PLATE_H5))


def test_missing_potato_mess_is_a_clear_block_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(TEST_NO_MESS, "1")
    monkeypatch.setattr("apb.femview.runner.have_fem", lambda: True)
    assert not have_mess()
    with pytest.raises(ValueError, match="not publicly available yet"):
        draw(PLATE_H5, tmp_path, contour="von_mises")


def test_old_potato_mess_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(contour_module, "mess_version", lambda: "0.11.0")
    assert not have_mess()
    assert "0.12 or later; version 0.11.0 is installed" in no_mess_message()


# --- with potato-mess ----------------------------------------------------------------------


@pytest.mark.mess
def test_every_field_sent_is_known_to_potato_mess() -> None:
    from potato_mess import api

    view, _ = mess_view(make_job(FemViewParams(contour="von_mises"), PLATE_H5))
    assert set(view) <= set(api.view_schema()["properties"])


@pytest.mark.mess
def test_stress_images_follow_the_settings(plate: Path, tmp_path: Path) -> None:
    stress, lines = draw(plate, tmp_path, show="deformed", contour="von_mises")
    assert any("colours Stress von Mises" in line for line in lines)
    bands, _ = draw(plate, tmp_path, show="deformed", contour="von_mises", legend_bands=5)
    averaged, _ = draw(plate, tmp_path, show="deformed", contour="von_mises", averaged=True)
    model, _ = draw(plate, tmp_path, contour="stress_x", side="z2")
    assert len({stress, bands, averaged, model}) == 4


@pytest.mark.mess
def test_result_that_is_not_in_the_file_says_so(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"modal\.h5.*is STRESS requested"):
        draw(MODAL_H5, tmp_path, show="mode", contour="von_mises")


# --- real Nastran stresses, not part of this project ---------------------------------------

needs_stress_data = pytest.mark.skipif(STRESS_DIR is None, reason="APB_STRESS_DATA is not set")


@needs_stress_data
@pytest.mark.parametrize(("job", "count"), [("full", 3000), ("local", 1000)])
def test_real_corner_stresses_are_read(job: str, count: int) -> None:
    assert STRESS_DIR is not None
    table = read_result(STRESS_DIR / f"stress_strain_{job}.h5", "ELEMENTAL/STRESS/QUAD_CN")
    assert table["EID"].nunique() == count
    assert set(table["SUBCASE"]) == {1}


@needs_stress_data
@pytest.mark.mess
def test_real_stress_images(tmp_path: Path) -> None:
    """All elements with stresses, and only some of them (the others are grey)."""
    assert STRESS_DIR is not None
    images = set()
    for job in ("full", "local"):
        path = STRESS_DIR / f"stress_strain_{job}.h5"
        png, lines = draw(path, tmp_path, show="deformed", contour="von_mises")
        assert any("colours Stress von Mises" in line for line in lines)
        images.add(png)
    assert len(images) == 2
