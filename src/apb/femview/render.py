"""Draw the FE model to a PNG, off-screen, with PyVista (spec 14 §3.4, FV-02 … FV-11).

This is the only module that imports PyVista/VTK. It runs in a child process
(:mod:`apb.femview.render_job`, spec 14 §3.8): where OpenGL is missing VTK crashes the
process instead of raising an error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pyvista as pv
from pydantic import Field

from apb.femview.camera import Camera, Projection, resolve
from apb.femview.groups import (
    CONSTRAINT_COLOR,
    EDGE_COLOR,
    OUTLINE_COLOR,
    Group,
    ViewOptions,
    groups,
    legend,
    visible_bounds,
)
from apb.femview.mesh import FloatArray, Mesh, NodalField

#: Line widths in pixels at the default image size.
SHELL_EDGE_WIDTH = 0.5
CBUSH_WIDTH = 3.0
RBE2_WIDTH = 1.5
OUTLINE_WIDTH = 0.8
#: Point size of CONM2 and grounded CBUSH ends, in pixels.
POINT_SIZE = 12.0
#: Size of a constraint symbol as part of the model size.
CONSTRAINT_SIZE = 0.025
FONT_SIZE = 12
#: Share of ambient light on shells: faces turned away from the light stay readable.
AMBIENT = 0.45
#: Legend size per entry, as part of the image (width, height).
LEGEND_WIDTH = 0.09
LEGEND_ROW = 0.028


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


@dataclass
class RenderInfo:
    """What was drawn.

    Attributes:
        camera: The camera used (after *Fit* for a standard view name).
        scale: The deformation scale factor (0 for the undeformed model).
        legend: Legend entries (label, colour).
        warnings: Things the user should know (e.g. nothing visible).
    """

    camera: Camera
    scale: float
    legend: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def render_png(
    mesh: Mesh,
    out: Path,
    camera: Camera | str = "iso",
    options: ImageOptions | None = None,
    deformation: NodalField | None = None,
    scale: float = 1.0,
) -> RenderInfo:
    """Draw the model and write the image as PNG.

    Args:
        mesh: The model.
        out: The PNG file to write.
        camera: A standard view name (fitted to the visible model) or a stored camera.
        options: What to draw; defaults when ``None``.
        deformation: Deformed shape or mode shape to draw, ``None`` for the model.
        scale: Factor applied to ``deformation``.

    Returns:
        What was drawn.
    """
    opts = options or ImageOptions()
    shown = groups(mesh, opts)
    warnings: list[str] = []
    if not shown:
        warnings.append("nothing to draw: all elements are hidden or the model has none")
    points = mesh.xyz
    if deformation is not None:
        points = mesh.xyz + scale * deformation.translations

    # PyVista's decorators confuse mypy; the plotter is used through Any.
    plotter: Any = pv.Plotter(off_screen=True, window_size=[opts.width_px, opts.height_px])
    try:
        plotter.set_background("white")
        if deformation is not None and opts.undeformed_outline:
            _add_outline(plotter, mesh.xyz, shown)
        for group in shown:
            _add_group(plotter, points, group, opts.edges)
        if opts.constraints and len(mesh.constrained):
            _add_constraints(plotter, points, mesh, opts)
        if opts.show_legend and shown:
            entries = legend(shown)
            plotter.add_legend(
                labels=[[label, color] for label, color in entries],
                bcolor="white",
                face="rectangle",
                loc="upper right",
                size=(LEGEND_WIDTH, LEGEND_ROW * len(entries) + 0.01),
            )
        if opts.title:
            plotter.add_text(opts.title, position="upper_left", font_size=FONT_SIZE, color="k")
        if deformation is not None:
            plotter.add_text(
                f"Deformation scale {scale:g}",
                position="lower_right",
                font_size=FONT_SIZE - 2,
                color="k",
            )
        plotter.add_axes(color="black", line_width=2)

        low, high = visible_bounds(mesh, shown, points)
        aspect = opts.width_px / opts.height_px
        cam = resolve(camera, low, high, aspect, opts.projection)
        _apply_camera(plotter, cam, opts.projection)
        out.parent.mkdir(parents=True, exist_ok=True)
        plotter.screenshot(str(out), transparent_background=False)
    finally:
        plotter.close()
    return RenderInfo(cam, scale if deformation is not None else 0.0, legend(shown), warnings)


# --- building the scene -------------------------------------------------------------------


def _add_group(plotter: Any, points: FloatArray, group: Group, edges: bool) -> None:
    if group.kind == "CQUAD4":
        plotter.add_mesh(
            _faces(points, group.conn),
            color=group.color,
            show_edges=edges,
            edge_color=EDGE_COLOR,
            line_width=SHELL_EDGE_WIDTH,
            ambient=AMBIENT,
            diffuse=1.0 - AMBIENT,
            specular=0.0,
        )
    elif group.kind in ("CBUSH", "RBE2"):
        two = group.conn[(group.conn >= 0).all(axis=1)]
        if len(two):
            width = CBUSH_WIDTH if group.kind == "CBUSH" else RBE2_WIDTH
            plotter.add_mesh(_lines(points, two), color=group.color, line_width=width)
        grounded = group.conn[(group.conn < 0).any(axis=1)].max(axis=1)
        if len(grounded):
            _add_points(plotter, points[grounded], group.color)
    else:  # CONM2
        _add_points(plotter, points[group.conn[:, 0]], group.color)


def _add_outline(plotter: Any, xyz: FloatArray, shown: list[Group]) -> None:
    for group in shown:
        if group.kind == "CQUAD4":
            plotter.add_mesh(
                _faces(xyz, group.conn).extract_all_edges(),
                color=OUTLINE_COLOR,
                line_width=OUTLINE_WIDTH,
            )
        elif group.kind in ("CBUSH", "RBE2"):
            two = group.conn[(group.conn >= 0).all(axis=1)]
            if len(two):
                plotter.add_mesh(_lines(xyz, two), color=OUTLINE_COLOR, line_width=OUTLINE_WIDTH)


def _add_points(plotter: Any, pts: FloatArray, color: str) -> None:
    plotter.add_points(
        np.asarray(pts, dtype=np.float64),
        color=color,
        point_size=POINT_SIZE,
        render_points_as_spheres=True,
    )


def _add_constraints(plotter: Any, points: FloatArray, mesh: Mesh, opts: ImageOptions) -> None:
    """A cone under each constrained grid; the DOFs as text (once if all are the same)."""
    size = max(mesh.size, 1e-9) * CONSTRAINT_SIZE
    pts = points[mesh.constrained]
    cone = pv.Cone(
        center=(0.0, 0.0, -size / 2), direction=(0.0, 0.0, 1.0), height=size, radius=size * 0.4
    )
    cloud = pv.PolyData(np.asarray(pts, dtype=np.float64))
    plotter.add_mesh(cloud.glyph(geom=cone, orient=False, scale=False), color=CONSTRAINT_COLOR)
    dofs = set(mesh.constrained_dofs)
    if len(dofs) == 1:
        plotter.add_text(
            f"Constrained DOFs {next(iter(dofs))}",
            position="lower_left",
            font_size=FONT_SIZE - 2,
            color=CONSTRAINT_COLOR,
        )
    else:
        plotter.add_point_labels(
            pts,
            list(mesh.constrained_dofs),
            font_size=FONT_SIZE - 2,
            text_color=CONSTRAINT_COLOR,
            show_points=False,
            shape=None,
            always_visible=True,
        )


def _faces(points: FloatArray, conn: np.ndarray) -> pv.PolyData:
    cells = np.hstack([np.full((len(conn), 1), conn.shape[1]), conn]).ravel()
    return pv.PolyData(np.asarray(points, dtype=np.float64), faces=cells)


def _lines(points: FloatArray, conn: np.ndarray) -> pv.PolyData:
    cells = np.hstack([np.full((len(conn), 1), 2), conn]).ravel()
    return pv.PolyData(np.asarray(points, dtype=np.float64), lines=cells)


def _apply_camera(plotter: Any, cam: Camera, projection: Projection) -> None:
    vtk_cam: Any = plotter.camera
    vtk_cam.position = cam.position
    vtk_cam.focal_point = cam.focal_point
    vtk_cam.up = cam.view_up
    vtk_cam.view_angle = cam.view_angle
    if projection == "orthographic":
        plotter.enable_parallel_projection()
        vtk_cam.parallel_scale = cam.parallel_scale
    else:
        plotter.disable_parallel_projection()
    plotter.renderer.reset_camera_clipping_range()
