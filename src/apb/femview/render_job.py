"""Child process that draws one FE view image (spec 14 §3.8).

Run as ``python -I -m apb.femview.render_job job.json``. It reads the job, reads the model
and results itself, draws the image and writes ``result.json``. Exit codes:

* 0 - image written,
* 2 - input error (message on the last line of stderr),
* 4 - PyVista/VTK (the optional part ``[fem]``) not installed, or potato-mess for a contour,
* anything else - a crash (no usable OpenGL) or an unexpected error.

PyVista is imported only inside :func:`main`, so this module can be imported (for the job
models) without it.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from apb.femview.camera import Camera
from apb.femview.contour import Contour, draw_contour, have_mess, no_mess_message
from apb.femview.groups import ImageOptions
from apb.femview.install import no_fem_message
from apb.femview.mesh import ResultCase

EXIT_OK = 0
EXIT_INPUT = 2
EXIT_NO_FEM = 4

Show = Literal["model", "deformed", "mode"]


class Job(BaseModel):
    """What to draw (``job.json``).

    Attributes:
        h5: The results file.
        png: The image to write.
        result: The result file to write.
        show: ``model``, ``deformed`` (a subcase) or ``mode``.
        subcase: Subcase for ``deformed`` (``None``: the first).
        mode: Mode number for ``mode`` (``None``: the first).
        mode_by: Instead of ``mode``: the mode with the largest effective mass fraction in
            this direction (``T1`` … ``R3``, spec 14 FV-10).
        scale: Deformation scale; ``None`` for automatic.
        camera: Standard view name or stored camera.
        title: Title; ``{mode}``, ``{frequency}``, ``{subcase}``, ``{scale}`` are filled in
            here, because the automatic scale is only known after reading the results.
        image: Image options (its ``title`` is replaced by ``title`` above).
        contour: Result colours, drawn by potato-mess (spec 14 §3.13); ``None``: none.
        test_crash: Tests only: crash the process like VTK without OpenGL does.
    """

    h5: str
    png: str
    result: str
    show: Show = "model"
    subcase: int | None = None
    mode: int | None = None
    mode_by: Literal["T1", "T2", "T3", "R1", "R2", "R3"] | None = None
    scale: float | None = None
    camera: Camera | str = "iso"
    title: str = ""
    image: ImageOptions = ImageOptions()
    contour: Contour | None = None
    test_crash: bool = Field(default=False, alias="_test_crash")

    model_config = {"populate_by_name": True}


class JobResult(BaseModel):
    """What was drawn (``result.json``).

    Attributes:
        title: The title with the placeholders filled in.
        scale: The deformation scale used (0 for the model).
        subcase: The subcase drawn, if any.
        mode: The mode drawn, if any.
        frequency: Its frequency in Hz.
        camera: The camera used (after *Fit* for a standard view); ``None`` with a contour.
        skipped: Element kinds not drawn, with their count.
        warnings: Things for the block log.
    """

    title: str
    scale: float = 0.0
    subcase: int | None = None
    mode: int | None = None
    frequency: float | None = None
    camera: Camera | None = None
    skipped: dict[str, int] = {}
    warnings: list[str] = []


class InputError(Exception):
    """The job asks for something the file does not have (exit 2)."""


def fill_title(
    template: str, *, mode: int | None, frequency: float | None, subcase: int | None, scale: float
) -> str:
    """Fill the title placeholders; unknown values become empty text.

    Args:
        template: Text with ``{mode}``, ``{frequency}``, ``{subcase}``, ``{scale}``.
        mode: Mode number.
        frequency: Frequency in Hz (written with 2 decimals).
        subcase: Subcase number.
        scale: Deformation scale (written with ``:g``).

    Returns:
        The title.

    Raises:
        InputError: If the template has an unknown placeholder or a stray brace.
    """
    values = {
        "mode": "" if mode is None else str(mode),
        "frequency": "" if frequency is None else f"{frequency:.2f}",
        "subcase": "" if subcase is None else str(subcase),
        "scale": f"{scale:g}",
    }
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError) as exc:
        raise InputError(
            f"title {template!r}: use only {{mode}}, {{frequency}}, {{subcase}}, {{scale}}"
        ) from exc


def select_case(
    h5: str | Path,
    show: Show,
    subcase: int | None = None,
    mode: int | None = None,
    mode_by: str | None = None,
) -> ResultCase:
    """The result case to draw for a deformed shape or a mode shape.

    Shared by the child process and the 3D view dialog, so both show the same case.

    Args:
        h5: The results file.
        show: ``deformed`` or ``mode``.
        subcase: Wanted subcase (``deformed``); ``None`` for the first.
        mode: Wanted mode (``mode``); ``None`` for the first.
        mode_by: Instead of ``mode``: largest effective mass in this direction.

    Returns:
        The case.

    Raises:
        InputError: If the file does not have it.
        apb.femview.mesh.MeshError: If ``mode_by`` cannot be resolved.
    """
    from apb.femview.nastran_h5 import cached_results, largest_mass_mode

    is_mode = show == "mode"
    kind = "eigenvector" if is_mode else "displacement"
    cases = [c for c in cached_results(h5) if c.kind == kind]
    if not cases:
        what = "mode shapes" if is_mode else "static displacements"
        raise InputError(f"{Path(h5).name} has no {what}")
    wanted = mode if is_mode else subcase
    if is_mode and mode_by is not None:
        wanted = largest_mass_mode(h5, mode_by)
    if wanted is None:
        return cases[0]
    hits = [c for c in cases if (c.mode if is_mode else c.subcase) == wanted]
    if not hits:
        have = ", ".join(str(c.mode if is_mode else c.subcase) for c in cases)
        raise InputError(
            f"{'mode' if is_mode else 'subcase'} {wanted} is not in the file (it has {have})"
        )
    return hits[0]


def run(job: Job) -> JobResult:
    """Draw the image of a job (in this process; PyVista must be importable).

    Args:
        job: The job.

    Returns:
        The result (also written to ``job.result``).

    Raises:
        InputError: If the file lacks the subcase or mode, or the title is wrong.
        apb.femview.mesh.MeshError: If the model cannot be shown.
    """
    from apb.femview.mesh import NodalField, auto_scale
    from apb.femview.nastran_h5 import read_field, read_mesh
    from apb.femview.render import render_png

    mesh = read_mesh(job.h5)
    deformation: NodalField | None = None
    scale = 0.0
    mode = frequency = subcase = None
    if job.show != "model":
        case = select_case(job.h5, job.show, job.subcase, job.mode, job.mode_by)
        deformation = read_field(job.h5, mesh, case)
        scale = job.scale if job.scale is not None else auto_scale(mesh, deformation)
        mode, frequency, subcase = case.mode, case.frequency, case.subcase
    title = fill_title(job.title, mode=mode, frequency=frequency, subcase=subcase, scale=scale)
    options = job.image.model_copy(update={"title": title})
    info = render_png(mesh, Path(job.png), job.camera, options, deformation, scale)
    warnings = list(info.warnings)
    if mesh.skipped:
        kinds = ", ".join(f"{k} ({n})" for k, n in sorted(mesh.skipped.items()))
        warnings.append(f"not drawn (element types not supported yet): {kinds}")
    if deformation is not None and deformation.max_magnitude() == 0:
        warnings.append("the deformation is zero everywhere")
    result = JobResult(
        title=title,
        scale=info.scale,
        subcase=subcase,
        mode=mode,
        frequency=frequency,
        camera=info.camera,
        skipped=mesh.skipped,
        warnings=warnings,
    )
    Path(job.result).write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    """Entry point of the child process.

    Args:
        argv: Command-line arguments (default ``sys.argv[1:]``): the job file.

    Returns:
        The exit code.
    """
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m apb.femview.render_job JOB.json", file=sys.stderr)
        return EXIT_INPUT
    try:
        job = Job.model_validate_json(Path(args[0]).read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        print(f"cannot read the job file: {exc}", file=sys.stderr)
        return EXIT_INPUT
    if job.test_crash:
        import faulthandler

        faulthandler._sigsegv()  # type: ignore[attr-defined]  # a real crash, as VTK without OpenGL
    try:
        import pyvista  # noqa: F401
    except ImportError:
        print(no_fem_message(), file=sys.stderr)
        return EXIT_NO_FEM
    if job.contour is not None and not have_mess():
        print(no_mess_message(), file=sys.stderr)
        return EXIT_NO_FEM
    from apb.femview.mesh import MeshError

    try:
        run(job) if job.contour is None else draw_contour(job)
    except (InputError, MeshError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_INPUT
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
