"""Block *FE view*: an image of the FE model, a deformed shape or a mode shape (spec 14).

The block uses the tool package :mod:`apb.femview` only (spec 00 §6.1 rule 4). The image
is drawn in a child process (spec 14 §3.8), so a computer without usable OpenGL gives a
block error instead of a crash of the tool.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any, Literal

import h5py
from pydantic import BaseModel, ConfigDict, Field

from apb.engine.block import Block, FilePath, RunContext, file_types
from apb.engine.store import StoredFigure
from apb.engine.types import Port, PortType
from apb.femview.camera import STANDARD_VIEWS, Camera
from apb.femview.contour import QUANTITY_LABELS, Contour, Quantity, Side, is_stress, mess_version
from apb.femview.groups import ImageOptions
from apb.femview.install import have_fem
from apb.femview.render_job import Job
from apb.femview.runner import RenderError, render_in_child
from apb.figures.size import CM_PER_INCH, DEFAULT_WIDTH_CM
from apb.units import QuantityKind, UnitSystem, unit_label

#: Default titles per ``show`` when the title is empty (spec 14 FV-08). The model has none:
#: the report caption says what it is.
DEFAULT_TITLES: dict[str, str] = {
    "model": "",
    "deformed": "Subcase {subcase} - deformed",
    "mode": "Mode {mode} - {frequency} Hz",
}

SHOW_LABELS: dict[str, str] = {"model": "Model", "deformed": "Deformed shape", "mode": "Mode shape"}
KIND_NAMES = ("CQUAD4", "CBUSH", "RBE2", "CONM2")

_MODE_BY = re.compile(r"^\s*max\s+([TR][123])\s*$", re.IGNORECASE)


class FemViewParams(BaseModel):
    """Parameters of :class:`FemView` (spec 14 §3.3)."""

    model_config = ConfigDict(extra="forbid")

    file: FilePath = Field(
        default="",
        description="Nastran .h5 result file; empty if the file comes from a connected "
        "analysis block",
        json_schema_extra=file_types(".h5"),
    )
    show: Literal["model", "deformed", "mode"] = Field(
        default="model",
        description="The model, the deformed shape of a subcase, or a mode shape",
        json_schema_extra={"apb_labels": dict(SHOW_LABELS)},
    )
    subcase: int | None = Field(
        default=None, ge=1, description="Subcase of the deformed shape; empty = the first"
    )
    mode: str = Field(
        default="",
        description="Mode number, or 'max T1' … 'max R3' for the mode with the largest "
        "effective mass in that direction; empty = the first",
    )
    scale: float | None = Field(
        default=None,
        gt=0,
        description="Deformation scale factor; empty = automatic (largest deformation = 10 % "
        "of the model size)",
    )
    undeformed_outline: bool = Field(
        default=True, description="Grey outline of the undeformed model behind the deformation"
    )
    color_by: Literal["property", "type", "uniform"] = Field(
        default="property",
        title="Colour by",
        json_schema_extra={
            "apb_labels": {"property": "Property", "type": "Element type", "uniform": "One colour"}
        },
    )
    contour: Literal["none"] | Quantity = Field(
        default="none",
        title="Result colours",
        description="Displacement or stress as colours on the model, instead of Colour by; "
        "drawn by potato-mess",
        json_schema_extra={"apb_labels": {"none": "None", **QUANTITY_LABELS}},
    )
    side: Side = Field(
        default="max",
        title="Shell side",
        description="Side of the shells the stress is taken from. A component (X, Y, XY) has a "
        "sign, so there 'Larger of both' means Z1",
        json_schema_extra={"apb_labels": {"max": "Larger of both", "z1": "Z1", "z2": "Z2"}},
    )
    averaged: bool = Field(
        default=False,
        title="Average at the grids",
        description="Off: one value per element, at its centre, as Nastran prints it",
    )
    legend_min: float | None = Field(
        default=None, title="Legend from", description="Lowest value; empty = from the results"
    )
    legend_max: float | None = Field(
        default=None, title="Legend to", description="Highest value; empty = from the results"
    )
    legend_bands: int | None = Field(
        default=None,
        ge=2,
        le=30,
        title="Legend colours",
        description="Number of colour bands; empty = smooth",
    )
    hide_pids: list[int] = Field(
        default_factory=list, title="Hide properties", description="PIDs not drawn"
    )
    hide_kinds: list[Literal["CQUAD4", "CBUSH", "RBE2", "CONM2"]] = Field(
        default_factory=list, title="Hide element types"
    )
    edges: bool = Field(default=True, description="Element edges on shells")
    constraints: bool = Field(
        default=True, description="Symbols on constrained grids (SPC, SPC1, GRID PS)"
    )
    projection: Literal["orthographic", "perspective"] = Field(
        default="orthographic", description="Orthographic keeps true proportions"
    )
    camera: Camera | Literal["iso", "+x", "-x", "+y", "-y", "+z", "-z"] = Field(
        default="iso",
        description="A standard view (fitted to the model) or a view set with Set view…",
    )
    title: str = Field(
        default="",
        description="Text in the image with {mode}, {frequency}, {subcase}, {scale}; "
        "empty = per Show (none for the model)",
    )
    width_px: int = Field(default=1600, ge=200, le=8000, title="Width [px]")
    height_px: int = Field(default=1000, ge=200, le=8000, title="Height [px]")
    width_cm: float = Field(
        default=DEFAULT_WIDTH_CM, gt=0, le=30, title="Width [cm]", description="In the report"
    )


def parse_mode(text: str) -> tuple[int | None, str | None]:
    """Split the ``mode`` parameter into a mode number or a direction (FV-10).

    Args:
        text: ``""``, a number such as ``"3"``, or ``"max T1"`` … ``"max R3"``.

    Returns:
        ``(mode, direction)``; at most one of them is set.

    Raises:
        ValueError: For any other text.
    """
    value = text.strip()
    if not value:
        return None, None
    if value.isdigit() and int(value) > 0:
        return int(value), None
    if match := _MODE_BY.match(value):
        return None, match.group(1).upper()
    raise ValueError(
        f"Mode {text!r}: type a mode number, e.g. 3, or 'max T1' … 'max R3' for the mode "
        "with the largest effective mass in that direction"
    )


def make_contour(params: FemViewParams, units: UnitSystem | None) -> Contour | None:
    """The result colours of the block's parameters, or ``None`` (spec 14 §3.13).

    Raises:
        ValueError: If the legend runs backwards.
    """
    if params.contour == "none":
        return None
    low, high = params.legend_min, params.legend_max
    if low is not None and high is not None and low >= high:
        raise ValueError(f"Legend from {low:g} to {high:g}: the first must be the smaller one")
    kind = QuantityKind.STRESS if is_stress(params.contour) else QuantityKind.LENGTH
    # Mode shapes have no physical size, so their displacement has no unit.
    physical = params.show != "mode"
    return Contour(
        quantity=params.contour,
        side=params.side,
        averaged=params.averaged,
        legend_min=low,
        legend_max=high,
        legend_bands=params.legend_bands,
        unit=unit_label(kind, units) if units is not None and physical else "",
    )


def make_job(params: FemViewParams, h5: Path, units: UnitSystem | None = None) -> Job:
    """The render job for the block's parameters (spec 14 §3.8).

    Args:
        params: Block parameters.
        h5: The resolved results file.
        units: Unit system of the results, for the legend of the result colours.

    Returns:
        The job; image and result file names are relative to the work folder.
    """
    mode, mode_by = parse_mode(params.mode) if params.show == "mode" else (None, None)
    contour = make_contour(params, units)
    title = params.title or DEFAULT_TITLES[params.show]
    if not title and contour is not None:
        title = "Subcase {subcase}"  # colours on the undeformed model: say of what
    image = ImageOptions(
        color_by=params.color_by,
        hide_pids=params.hide_pids,
        hide_kinds=list(params.hide_kinds),
        edges=params.edges,
        constraints=params.constraints,
        projection=params.projection,
        width_px=params.width_px,
        height_px=params.height_px,
        undeformed_outline=params.undeformed_outline,
    )
    return Job(
        h5=str(h5),
        png="view.png",
        result="result.json",
        show=params.show,
        subcase=params.subcase
        if params.show == "deformed" or (contour is not None and params.show == "model")
        else None,
        mode=mode,
        mode_by=mode_by,  # checked by parse_mode
        scale=params.scale,
        camera=params.camera,
        title=title,
        image=image,
        contour=contour,
    )


class FemView(Block[FemViewParams]):
    """An image of the FE model from an MSC Nastran .h5 file (spec 14)."""

    type_id = "fem.view"
    category = "Figures"
    title = "FE view"
    description = (
        "An image of the FE model for the report: the model with its boundary conditions, "
        "the deformed shape of a subcase or a mode shape, seen from a view you set once. "
        "Needs the optional part [fem]."
    )
    inputs = (Port("file", PortType.TEXT, label="Result file", optional=True),)
    outputs = (Port("figure", PortType.FIGURE, label="Figure"),)
    Params = FemViewParams
    advanced_params = (
        "averaged",
        "legend_bands",
        "undeformed_outline",
        "edges",
        "hide_kinds",
        "width_px",
        "height_px",
        "width_cm",
    )

    @classmethod
    def missing_extra(cls) -> str | None:
        """``"fem"`` when PyVista is not installed (spec 14 §3.12)."""
        return None if have_fem() else "fem"

    def input_files(self, params: FemViewParams, ctx: RunContext) -> list[Path]:
        """The .h5 file: a changed file means a new image."""
        return [ctx.resolve_path(params.file)] if params.file else []

    def run(self, params: FemViewParams, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
        """Draw the image in a child process."""
        name = inputs.get("file") or params.file
        if not name:
            raise ValueError(
                "No result file: type the path of the .h5 file or connect an analysis block"
            )
        h5 = ctx.resolve_path(str(name))
        if not h5.is_file():
            raise ValueError(f"Result file not found: {h5}")
        if not h5py.is_hdf5(h5):
            raise ValueError(f"{h5.name} is not an HDF5 file; the FE view reads the .h5")
        job = make_job(params, h5, ctx.default_unit_system)
        with tempfile.TemporaryDirectory(prefix="apb-femview-") as folder:
            try:
                done = render_in_child(job, Path(folder))
            except RenderError as exc:
                for line in exc.log.splitlines()[-20:]:
                    ctx.log(line)
                raise ValueError(str(exc)) from None
            png = done.png.read_bytes()
        result = done.result
        for line in done.log.splitlines()[-20:]:
            ctx.log(line)
        what = SHOW_LABELS[params.show]
        if params.show == "mode":
            what += f" {result.mode} ({result.frequency:.2f} Hz)" if result.frequency else ""
        elif params.show == "deformed":
            what += f" of subcase {result.subcase}"
        if result.scale:
            what += f", scale {result.scale:g}"
        if job.contour is not None:
            what += f", colours {job.contour.legend_title()} (potato-mess {mess_version()})"
        view = params.camera if isinstance(params.camera, str) else "set view"
        ctx.log(f"{what}; view {view}; {params.width_px} x {params.height_px} px from {h5.name}")
        for warning in result.warnings:
            ctx.log(f"WARNING: {warning}")
        dpi = max(1, round(params.width_px / (params.width_cm / CM_PER_INCH)))
        return {"figure": StoredFigure(png, dpi=dpi, width_cm=params.width_cm)}


BLOCKS: tuple[type[Block[Any]], ...] = (FemView,)

__all__ = ["BLOCKS", "KIND_NAMES", "STANDARD_VIEWS", "FemView", "FemViewParams", "make_job"]
