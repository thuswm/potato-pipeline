"""Result colours (contours) in the FE view, drawn by potato-mess (spec 14 §3.13).

potato-mess is an optional addition: without it everything but the result colours works.
Only its stable module ``potato_mess.api`` is used, and only in the render child process
(:func:`draw_contour`), because importing it loads VTK. The rest of this module does not
import it.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from apb.femview.install import have_fem

if TYPE_CHECKING:
    from apb.femview.render_job import Job, JobResult

#: Test switch: when set, potato-mess counts as missing.
TEST_NO_MESS = "APB_TEST_NO_MESS"

#: The first potato-mess version with the legend settings used here.
MIN_VERSION = (0, 12)

Quantity = Literal[
    "displacement",
    "displacement_x",
    "displacement_y",
    "displacement_z",
    "von_mises",
    "stress_x",
    "stress_y",
    "stress_xy",
]
Side = Literal["max", "z1", "z2"]

#: Quantity -> name in the panel and above the legend.
QUANTITY_LABELS: dict[str, str] = {
    "displacement": "Displacement",
    "displacement_x": "Displacement X",
    "displacement_y": "Displacement Y",
    "displacement_z": "Displacement Z",
    "von_mises": "Stress von Mises",
    "stress_x": "Stress X (element)",
    "stress_y": "Stress Y (element)",
    "stress_xy": "Stress XY (element)",
}

_DISPLACEMENT = {
    "displacement": "magnitude",
    "displacement_x": "T1",
    "displacement_y": "T2",
    "displacement_z": "T3",
}
_STRESS = {"von_mises": "von_mises", "stress_x": "sx", "stress_y": "sy", "stress_xy": "sxy"}


class Contour(BaseModel):
    """Result colours of one image.

    Attributes:
        quantity: What the colours show.
        side: Shell side of a stress. ``max`` is the larger of both sides for von Mises and
            side Z1 for a component, which has a sign.
        averaged: Values averaged at the grids instead of one per element.
        legend_min: Lowest legend value; ``None``: from the results.
        legend_max: Highest legend value; ``None``: from the results.
        legend_bands: Number of colours; ``None``: smooth.
        unit: Unit written above the legend, or empty.
    """

    quantity: Quantity
    side: Side = "max"
    averaged: bool = False
    legend_min: float | None = None
    legend_max: float | None = None
    legend_bands: int | None = Field(default=None, ge=2, le=30)
    unit: str = ""

    def mess_name(self) -> str:
        """The contour as potato-mess names it, e.g. ``shell_stress:von_mises``."""
        if self.quantity in _DISPLACEMENT:
            return f"displacement:{_DISPLACEMENT[self.quantity]}"
        base = _STRESS[self.quantity]
        if self.quantity == "von_mises":
            return f"shell_stress:{base}{ {'max': '', 'z1': '1', 'z2': '2'}[self.side] }"
        return f"shell_stress:{base}{'2' if self.side == 'z2' else '1'}"

    def legend_title(self) -> str:
        """Text above the legend: quantity, shell side and unit."""
        text = QUANTITY_LABELS[self.quantity].removesuffix(" (element)")
        if is_stress(self.quantity):
            if self.quantity == "von_mises" and self.side == "max":
                text += " max(Z1, Z2)"
            else:
                text += " Z2" if self.side == "z2" else " Z1"
        return f"{text} [{self.unit}]" if self.unit else text


def is_stress(quantity: str) -> bool:
    """Whether a quantity is a stress (and so has a shell side)."""
    return quantity in _STRESS


def mess_version() -> str | None:
    """The installed potato-mess version, or ``None``."""
    if os.environ.get(TEST_NO_MESS) or importlib.util.find_spec("potato_mess") is None:
        return None
    try:
        return importlib.metadata.version("potato-mess")
    except importlib.metadata.PackageNotFoundError:
        return None


def have_mess() -> bool:
    """Whether result colours can be drawn: potato-mess (new enough) and PyVista."""
    return have_fem() and _new_enough(mess_version())


def _new_enough(version: str | None) -> bool:
    match = re.match(r"(\d+)\.(\d+)", version or "")
    return match is not None and (int(match[1]), int(match[2])) >= MIN_VERSION


def no_mess_message() -> str:
    """Why result colours are not available and how to add them."""
    need = ".".join(str(n) for n in MIN_VERSION)
    version = mess_version()
    if version is not None and not _new_enough(version):
        state = f"version {version} is installed"
    else:
        state = "which is not installed (it is not publicly available yet)"
    return (
        f"Result colours need potato-mess {need} or later; {state}. With its folder on this "
        "computer, install it with this command, then restart the tool: "
        f'"{sys.executable}" -m pip install "<potato-mess folder>[render]"'
    )


def mess_view(job: Job) -> tuple[dict[str, Any], dict[str, Any]]:
    """Translate a job to a potato-mess view.

    Args:
        job: A job with a contour.

    Returns:
        The view (fields of ``potato_mess.api.view_schema()``) and the result case drawn
        (``mode``, ``frequency``, ``subcase``).

    Raises:
        apb.femview.render_job.InputError: If the file lacks the case, or the title is wrong.
    """
    from apb.femview.render_job import fill_title, select_case

    contour = job.contour
    assert contour is not None
    show: Literal["mode", "deformed"] = (
        "mode" if job.show == "mode" else "deformed"
    )  # a contour needs a result case
    case = select_case(job.h5, show, job.subcase, job.mode, job.mode_by)
    known = {"mode": case.mode, "frequency": case.frequency, "subcase": case.subcase}
    fill_title(job.title, scale=0.0, **known)  # type: ignore[arg-type]  # checks the text
    # potato-mess fills in the scale: only it knows the automatic one.
    title = fill_title(
        job.title.replace("{scale}", "{{scale}}"),
        scale=0.0,
        **known,  # type: ignore[arg-type]
    )
    camera = job.camera if isinstance(job.camera, str) else job.camera.model_dump(mode="json")
    view: dict[str, Any] = {
        "show": job.show,
        "scale": job.scale,
        "undeformed_outline": job.image.undeformed_outline,
        "contour": contour.mess_name(),
        "averaged": contour.averaged,
        "hide_pids": list(job.image.hide_pids),
        "hide_types": list(job.image.hide_kinds),
        "edges": job.image.edges,
        "constraints": job.image.constraints,
        "projection": job.image.projection,
        "camera": camera,
        "title": title,
        "width_px": job.image.width_px,
        "height_px": job.image.height_px,
        "legend_min": contour.legend_min,
        "legend_max": contour.legend_max,
        "legend_bands": contour.legend_bands,
        "legend_title": contour.legend_title(),
    }
    view["mode" if show == "mode" else "subcase"] = case.mode if show == "mode" else case.subcase
    return view, known


def draw_contour(job: Job) -> JobResult:
    """Draw the image of a job with a contour (in this process, which loads VTK).

    Raises:
        apb.femview.render_job.InputError: With the reason, if the image cannot be drawn.
    """
    from potato_mess import api

    from apb.femview.render_job import InputError, JobResult

    view, known = mess_view(job)
    try:
        png = api.render_result(job.h5, view, safe=False)  # already in a child process
    except (ValueError, KeyError) as exc:
        text = str(exc.args[0]) if exc.args else str(exc)
        raise InputError(f"{Path(job.h5).name}: {text}".replace("\n", " ")) from exc
    Path(job.png).write_bytes(png)
    title = str(view["title"]).replace("{scale}", "automatic")
    result = JobResult(title=title, scale=job.scale or 0.0, **known)
    Path(job.result).write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result
