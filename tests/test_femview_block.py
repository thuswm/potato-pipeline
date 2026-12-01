"""Block fem.view (spec 14 §3.3, §3.8, §3.9)."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

from apb.blocks.fem.view import FemView, FemViewParams, make_job, parse_mode
from apb.engine import RunContext, default_registry
from apb.femview import largest_mass_mode, runner
from apb.femview.camera import Camera
from apb.figures import figure_dpi, figure_width_cm
from tests.conftest import GLOBAL_H5, MODAL_H5


def ctx(tmp_path: Path) -> RunContext:
    return RunContext(block_id="v", pipeline_dir=tmp_path, output_dir=tmp_path)


def png(fig: object) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png")  # type: ignore[attr-defined]
    return buf.getvalue()


# --- parameters and job (always run) -------------------------------------------------------


def test_registered_in_figures() -> None:
    assert default_registry().get("fem.view") is FemView
    assert FemView.category == "Figures"


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", (None, None)), ("3", (3, None)), ("max T1", (None, "T1")), (" MAX r3 ", (None, "R3"))],
)
def test_parse_mode(text: str, expected: tuple[int | None, str | None]) -> None:
    assert parse_mode(text) == expected


@pytest.mark.parametrize("text", ["0", "max T4", "first", "-1"])
def test_parse_mode_rejects(text: str) -> None:
    with pytest.raises(ValueError, match="type a mode number"):
        parse_mode(text)


def test_job_from_parameters() -> None:
    params = FemViewParams(
        show="mode", mode="max T2", subcase=4, hide_kinds=["RBE2"], camera="+y", width_px=800
    )
    job = make_job(params, MODAL_H5)
    assert job.mode is None and job.mode_by == "T2"
    assert job.subcase is None  # only used for deformed shapes
    assert job.title == "Mode {mode} - {frequency} Hz"
    assert job.image.hide_kinds == ["RBE2"] and job.image.width_px == 800
    assert job.camera == "+y"
    assert make_job(FemViewParams(), MODAL_H5).title == ""
    assert make_job(FemViewParams(title="T {scale}"), MODAL_H5).title == "T {scale}"


def test_stored_camera_survives_the_pipeline_file() -> None:
    cam = Camera(position=(1, 2, 3), focal_point=(0, 0, 0), view_up=(0, 0, 1), parallel_scale=2)
    params = FemViewParams(camera=cam)
    again = FemViewParams.model_validate_json(params.model_dump_json())
    assert again.camera == cam
    assert FemViewParams.model_validate({"camera": "-z"}).camera == "-z"


def test_largest_mass_mode() -> None:
    assert largest_mass_mode(MODAL_H5, "T1") == 7
    from apb.femview import MeshError

    with pytest.raises(MeshError, match="no effective mass fractions"):
        largest_mass_mode(GLOBAL_H5, "T1")


def test_missing_file_messages(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="No result file"):
        FemView().run(FemViewParams(), {}, ctx(tmp_path))
    with pytest.raises(ValueError, match="not found"):
        FemView().run(FemViewParams(file="nothing.h5"), {}, ctx(tmp_path))
    (tmp_path / "text.h5").write_text("no hdf5", encoding="utf-8")
    with pytest.raises(ValueError, match="not an HDF5 file"):
        FemView().run(FemViewParams(file="text.h5"), {}, ctx(tmp_path))


def test_without_fem_the_block_says_how_to_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "have_fem", lambda: False)
    with pytest.raises(ValueError) as err:
        FemView().run(FemViewParams(file=str(MODAL_H5)), {}, ctx(tmp_path))
    assert f'"{sys.executable}" -m pip install "pyvista' in str(err.value)


# --- drawing (needs [fem]) -----------------------------------------------------------------

SMALL = {"width_px": 400, "height_px": 250}


@pytest.mark.fem
@pytest.mark.parametrize(
    ("show", "path", "extra"),
    [
        ("model", MODAL_H5, {}),
        ("mode", MODAL_H5, {"mode": "max T1"}),
        ("deformed", GLOBAL_H5, {"camera": "-y", "color_by": "type"}),
    ],
)
def test_each_show_gives_a_figure(
    tmp_path: Path, show: str, path: Path, extra: dict[str, object]
) -> None:
    lines: list[str] = []
    run_ctx = ctx(tmp_path)
    run_ctx.log_callback = lines.append
    params = FemViewParams(show=show, **SMALL, width_cm=10, **extra)  # type: ignore[arg-type]
    out = FemView().run(params, {"file": str(path)}, run_ctx)
    fig = out["figure"]
    assert png(fig).startswith(b"\x89PNG")
    assert figure_width_cm(fig) == 10
    assert figure_dpi(fig) == round(400 / (10 / 2.54))
    log = "\n".join(lines)
    if show == "mode":
        assert "Mode shape 7 (" in log and "scale" in log
    if show == "deformed":
        assert "of subcase 1" in log
    assert list(tmp_path.iterdir()) == []  # work files are not left in the output folder


@pytest.mark.fem
def test_figure_goes_into_the_report(tmp_path: Path) -> None:
    from docx import Document

    from apb.blocks.report.block import WordReport, WordReportParams

    fig = FemView().run(
        FemViewParams(**SMALL, width_cm=12), {"file": str(MODAL_H5)}, ctx(tmp_path)
    )["figure"]
    params = WordReportParams(
        output_file="r.docx", sections=[{"kind": "figure", "item": "fe", "caption": "Model"}]
    )
    run_ctx = ctx(tmp_path)
    run_ctx.input_names = {"items": ["fe"]}
    WordReport().run(params, {"items": [fig]}, run_ctx)
    doc = Document(str(tmp_path / "r.docx"))
    shapes = doc.inline_shapes
    assert len(shapes) == 1
    assert shapes[0].width.cm == pytest.approx(12, abs=0.05)


@pytest.mark.fem
def test_input_error_is_a_block_error(tmp_path: Path) -> None:
    params = FemViewParams(show="mode", mode="42")
    with pytest.raises(ValueError, match=r"mode 42 is not in the file"):
        FemView().run(params, {"file": str(MODAL_H5)}, ctx(tmp_path))
