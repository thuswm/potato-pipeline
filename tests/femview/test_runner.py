"""The render child process and its errors (spec 14 §3.8, §3.9)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from apb.femview import runner
from apb.femview.render_job import (
    EXIT_INPUT,
    NO_FEM_MESSAGE,
    InputError,
    Job,
    fill_title,
    main,
)
from apb.femview.runner import RenderError, render_in_child
from tests.conftest import GLOBAL_H5, MODAL_H5

# --- without the child (always run) --------------------------------------------------------


def test_fill_title() -> None:
    title = fill_title(
        "Mode {mode} - {frequency} Hz, scale {scale}",
        mode=3,
        frequency=30.969067,
        subcase=1,
        scale=48.0,
    )
    assert title == "Mode 3 - 30.97 Hz, scale 48"
    assert fill_title("Subcase {subcase}", mode=None, frequency=None, subcase=2, scale=0) == (
        "Subcase 2"
    )


def test_fill_title_rejects_unknown_placeholders() -> None:
    with pytest.raises(InputError, match="use only"):
        fill_title("Load {case}", mode=None, frequency=None, subcase=1, scale=1)


def test_bad_job_file_is_an_input_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "job.json"
    bad.write_text("{}", encoding="utf-8")
    assert main([str(bad)]) == EXIT_INPUT
    assert "cannot read the job file" in capsys.readouterr().err


def test_job_round_trips_with_the_test_crash_alias() -> None:
    job = Job(h5="a.h5", png="v.png", result="r.json", test_crash=True)
    data = json.loads(job.model_dump_json(by_alias=True))
    assert data["_test_crash"] is True
    assert Job.model_validate(data).test_crash


def test_without_fem_no_child_is_started(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "have_fem", lambda: False)
    with pytest.raises(RenderError) as err:
        render_in_child(Job(h5=str(MODAL_H5), png="v.png", result="r.json"), tmp_path)
    assert str(err.value) == NO_FEM_MESSAGE
    assert "[fem]" in NO_FEM_MESSAGE
    assert not (tmp_path / "job.json").exists()


def test_a_crash_becomes_a_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the child crashes before it imports PyVista, so this runs without [fem] too
    monkeypatch.setattr(runner, "have_fem", lambda: True)
    job = Job(h5=str(MODAL_H5), png="v.png", result="r.json", test_crash=True)
    with pytest.raises(RenderError, match="no usable OpenGL on this computer"):
        render_in_child(job, tmp_path)
    assert not (tmp_path / "v.png").exists()


def test_time_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "have_fem", lambda: True)
    job = Job(h5=str(MODAL_H5), png="v.png", result="r.json")
    with pytest.raises(RenderError, match=r"longer than 0\.01 s"):
        render_in_child(job, tmp_path, time_limit=0.01)


# --- with the child drawing (needs [fem]) --------------------------------------------------

SMALL = {"width_px": 320, "height_px": 200}


@pytest.mark.fem
def test_model_in_child(tmp_path: Path) -> None:
    job = Job(h5=str(MODAL_H5), png="view.png", result="result.json", image=SMALL)
    done = render_in_child(job, tmp_path)
    assert done.png == tmp_path / "view.png"
    assert done.png.stat().st_size > 1000
    assert done.result.scale == 0
    assert done.result.camera.parallel_scale > 0
    assert (tmp_path / "job.json").exists()


@pytest.mark.fem
def test_mode_with_title(tmp_path: Path) -> None:
    job = Job(
        h5=str(MODAL_H5),
        png="view.png",
        result="result.json",
        show="mode",
        mode=3,
        title="Mode {mode} - {frequency} Hz (scale {scale})",
        image=SMALL,
    )
    result = render_in_child(job, tmp_path).result
    assert result.mode == 3
    assert result.frequency == pytest.approx(30.969067)
    assert result.scale > 0
    assert result.title == f"Mode 3 - 30.97 Hz (scale {result.scale:g})"


@pytest.mark.fem
def test_fixed_scale_and_zero_deformation_warning(tmp_path: Path) -> None:
    from tests.conftest import LOCAL_H5

    job = Job(
        h5=str(LOCAL_H5), png="v.png", result="r.json", show="deformed", scale=5.0, image=SMALL
    )
    result = render_in_child(job, tmp_path).result
    assert result.scale == 5.0
    assert result.subcase == 1
    assert any("zero everywhere" in w for w in result.warnings)


@pytest.mark.fem
def test_missing_subcase_and_mode(tmp_path: Path) -> None:
    job = Job(h5=str(GLOBAL_H5), png="v.png", result="r.json", show="deformed", subcase=7)
    with pytest.raises(RenderError, match=r"subcase 7 is not in the file \(it has 1\)"):
        render_in_child(job, tmp_path)
    job = Job(h5=str(GLOBAL_H5), png="v.png", result="r.json", show="mode")
    with pytest.raises(RenderError, match="has no mode shapes"):
        render_in_child(job, tmp_path)
