"""What is drawn in which colour: element groups for the image and the 3D view (FV-03, FV-09).

The rendered image (:mod:`apb.femview.render`) and the browser view
(:mod:`apb.femview.scene_export`) both use these groups, so they show the same colours and
the same hidden parts. Only NumPy is used.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from apb.femview.camera import Projection
from apb.femview.mesh import Elements, FloatArray, IntArray, Mesh
from apb.figures.colors import COLORS

ColorBy = Literal["type", "property", "uniform"]

#: Colour per element kind when colouring by type (Okabe-Ito, spec 13 §3.4).
KIND_COLORS: dict[str, str] = {
    "CQUAD4": COLORS[0],  # blue
    "CBUSH": COLORS[3],  # vermillion
    "RBE2": COLORS[2],  # bluish green
    "CONM2": COLORS[5],  # reddish purple
}
#: Colours for properties, in order of the PIDs (black is kept for edges and text).
PROPERTY_COLORS: tuple[str, ...] = tuple(c for c in COLORS if c != "#000000")
#: One colour for everything (``uniform``): shells light, lines and points dark.
UNIFORM_FACE = "#A8C8E0"
UNIFORM_LINE = "#333333"
#: RBE2 and CONM2 have no property: their colours when colouring by property (not in the
#: property palette, so they never look like a property).
NO_PROPERTY_COLORS: dict[str, str] = {"RBE2": "#000000", "CONM2": "#666666"}
#: Constraint symbols.
CONSTRAINT_COLOR = COLORS[2]
#: The undeformed outline behind a deformed shape.
OUTLINE_COLOR = "#BBBBBB"
EDGE_COLOR = "#333333"


class ViewOptions(BaseModel):
    """What to draw (spec 14 §3.3), shared by the image and the 3D view.

    Attributes:
        color_by: ``type``, ``property`` or ``uniform``.
        hide_pids: Properties not drawn.
        hide_kinds: Element kinds not drawn.
        edges: Element edges on shells.
        constraints: Symbols on constrained grids.
    """

    color_by: ColorBy = "property"
    hide_pids: list[int] = []
    hide_kinds: list[str] = []
    edges: bool = True
    constraints: bool = True


class ImageOptions(ViewOptions):
    """Everything about the image besides the model, the deformation and the camera.

    Attributes:
        projection: ``orthographic`` (true proportions) or ``perspective``.
        width_px: Image width in pixels.
        height_px: Image height in pixels.
        title: Text in the upper left corner (placeholders already filled in).
        undeformed_outline: Grey outline of the undeformed shells behind a deformed shape.
        show_legend: Legend of the colours.
    """

    projection: Projection = "orthographic"
    width_px: int = Field(default=1600, ge=50, le=8000)
    height_px: int = Field(default=1000, ge=50, le=8000)
    title: str = ""
    undeformed_outline: bool = True
    show_legend: bool = True


@dataclass(frozen=True)
class Group:
    """Elements of one kind drawn in one colour.

    Attributes:
        kind: Element kind.
        label: Legend text, e.g. ``"PID 3"`` or ``"CBUSH"``.
        color: Colour as ``#rrggbb``.
        conn: Node indices per row (as in :class:`Elements`).
    """

    kind: str
    label: str
    color: str
    conn: IntArray


def groups(mesh: Mesh, options: ViewOptions) -> list[Group]:
    """The visible elements split into colour groups, shells first.

    Args:
        mesh: The model.
        options: Colouring and hidden parts.

    Returns:
        The groups; empty groups are left out.
    """
    pids = sorted(
        {
            int(p)
            for kind in ("CQUAD4", "CBUSH")
            if kind in mesh.elements
            for p in np.unique(mesh.elements[kind].pids)
        }
    )
    pid_color = {p: PROPERTY_COLORS[i % len(PROPERTY_COLORS)] for i, p in enumerate(pids)}
    hidden_pids = set(options.hide_pids)
    out: list[Group] = []
    for kind in ("CQUAD4", "CBUSH", "RBE2", "CONM2"):
        if kind not in mesh.elements or kind in options.hide_kinds:
            continue
        elements = mesh.elements[kind]
        keep = ~np.isin(elements.pids, list(hidden_pids)) if hidden_pids else None
        el = _subset(elements, keep)
        if len(el) == 0:
            continue
        if options.color_by == "property" and kind in ("CQUAD4", "CBUSH"):
            for pid in np.unique(el.pids):
                rows = el.conn[el.pids == pid]
                out.append(Group(kind, f"PID {int(pid)}", pid_color[int(pid)], rows))
        elif options.color_by == "uniform":
            color = UNIFORM_FACE if kind == "CQUAD4" else UNIFORM_LINE
            out.append(Group(kind, kind, color, el.conn))
        elif options.color_by == "property":  # RBE2, CONM2: no property
            out.append(Group(kind, kind, NO_PROPERTY_COLORS[kind], el.conn))
        else:
            out.append(Group(kind, kind, KIND_COLORS[kind], el.conn))
    return out


def visible_bounds(
    mesh: Mesh, shown: list[Group], *extra_points: FloatArray
) -> tuple[FloatArray, FloatArray]:
    """The box around the grids of the shown elements (the whole model if none).

    Args:
        mesh: The model.
        shown: The drawn groups.
        *extra_points: Other positions of all grids that must fit too (e.g. the deformed
            shape), each ``(n, 3)`` like ``mesh.xyz``.

    Returns:
        Lowest and highest corner.
    """
    used = np.concatenate([g.conn.ravel() for g in shown]) if shown else np.zeros(0, int)
    used = np.unique(used[used >= 0])
    if len(used) == 0:
        return mesh.bounds()
    pts = np.vstack([mesh.xyz[used], *(p[used] for p in extra_points)])
    return pts.min(axis=0), pts.max(axis=0)


def legend(shown: list[Group]) -> list[tuple[str, str]]:
    """Legend entries (label, colour), one per distinct label, in drawing order."""
    seen: dict[str, str] = {}
    for g in shown:
        seen.setdefault(g.label, g.color)
    return list(seen.items())


def _subset(elements: Elements, keep: np.ndarray | None) -> Elements:
    if keep is None:
        return elements
    return Elements(elements.kind, elements.eids[keep], elements.pids[keep], elements.conn[keep])
