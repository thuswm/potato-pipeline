"""The *Set view…* dialog of the FE view block (spec 14 §3.5, FV-05, FV-06).

Left: the model in the browser's 3D view (NiceGUI ``ui.scene``, three.js) from a glTF file
written without VTK; rotate, pan and zoom as on the canvas. Right: the image as the block
draws it (in a child process). *Use this view* stores the browser camera in the block and
draws the image from it; the image on the right is what goes into the report.
"""

from __future__ import annotations

import base64
import tempfile
import uuid
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import Response
from nicegui import app, run, ui
from pydantic import ValidationError

from apb.blocks.fem.view import FemViewParams, make_job, parse_mode
from apb.femview import cached_mesh, read_field
from apb.femview.camera import (
    STANDARD_VIEWS,
    BrowserView,
    Camera,
    fit,
    from_browser,
    resolve,
    standard_view,
    to_browser,
)
from apb.femview.groups import ViewOptions, groups, visible_bounds
from apb.femview.install import have_fem
from apb.femview.mesh import Mesh, auto_scale
from apb.femview.render_job import select_case
from apb.femview.runner import RenderError, render_in_child
from apb.femview.scene_export import model_glb
from apb.gui.femview_panel import VIEW_LABELS
from apb.units import UnitSystem

#: Width of the 3D view in pixels; its height follows the image's aspect ratio, so the
#: browser shows exactly what the image will show.
SCENE_WIDTH = 620

_VIEW_LABELS = {
    "iso": "Iso",
    "+x": "+X",
    "-x": "-X",
    "+y": "+Y",
    "-y": "-Y",
    "+z": "+Z",
    "-z": "-Z",
}

#: glTF files served to the browser, newest last (a few dialogs' worth).
_GLB: OrderedDict[str, bytes] = OrderedDict()
_GLB_KEEP = 4


@app.get("/apb/femview/{key}.glb")
def _serve_glb(key: str) -> Response:
    """Serve a model written for the 3D view."""
    data = _GLB.get(key)
    if data is None:
        return Response(status_code=404)
    return Response(content=data, media_type="model/gltf-binary")


def _publish(data: bytes) -> str:
    key = uuid.uuid4().hex
    _GLB[key] = data
    while len(_GLB) > _GLB_KEEP:
        _GLB.popitem(last=False)
    return f"/apb/femview/{key}.glb"


class FemViewEditor:
    """The *Set view…* dialog of one FE view block.

    Args:
        params: Stored parameters of the block.
        on_change: Called with ``(name, value)`` to store a parameter.
        result_file: The result file the block reads.
        on_close: Called after the dialog closed (e.g. to rebuild the panel).
        units: Unit system of the pipeline, for the legend of result colours.
    """

    def __init__(
        self,
        params: dict[str, Any],
        *,
        on_change: Callable[[str, Any], None],
        result_file: Path | None,
        on_close: Callable[[], None],
        units: UnitSystem | None = None,
    ) -> None:
        self.params = params
        self.on_change = on_change
        self.result_file = result_file
        self.on_close = on_close
        self.units = units
        self.scene: Any = None
        self.webgl = True

    # ---- model ----------------------------------------------------------------------------

    def _settings(self) -> FemViewParams:
        try:
            return FemViewParams.model_validate(self.params)
        except ValidationError:
            return FemViewParams()

    def _load(self) -> tuple[Mesh, str, str]:
        """Read the model and the deformation chosen in the panel; publish the glTF.

        Returns:
            The model, the URL of its glTF and a note on the deformation shown.
        """
        assert self.result_file is not None
        settings = self._settings()
        mesh = cached_mesh(self.result_file)
        points = mesh.xyz
        note = ""
        if settings.show != "model":
            mode, mode_by = parse_mode(settings.mode) if settings.show == "mode" else (None, None)
            case = select_case(self.result_file, settings.show, settings.subcase, mode, mode_by)
            field = read_field(self.result_file, mesh, case)
            scale = settings.scale or auto_scale(mesh, field)
            points = mesh.xyz + scale * field.translations
            note = f"{case.label}, scale {scale:g}"
        options = ViewOptions(
            color_by=settings.color_by,
            hide_pids=settings.hide_pids,
            hide_kinds=list(settings.hide_kinds),
            edges=settings.edges,
            constraints=settings.constraints,
        )
        self.low, self.high = visible_bounds(mesh, groups(mesh, options), points)
        return mesh, _publish(model_glb(mesh, options, points)), note

    # ---- dialog ---------------------------------------------------------------------------

    async def open(self) -> None:
        """Open the dialog (a message instead when there is no result file yet)."""
        if self.result_file is None or not self.result_file.is_file():
            ui.notify("Choose the result file (.h5) first", type="warning")
            return
        try:
            mesh, self.url, note = await run.io_bound(self._load)
        except Exception as exc:  # unreadable file, missing mode …: say so
            ui.notify(f"The model cannot be shown: {exc}", type="negative", multi_line=True)
            return
        self.mesh = mesh
        settings = self._settings()
        self.aspect = settings.width_px / settings.height_px
        self.projection = settings.projection
        self.base_height = max(mesh.size, 1e-6) * 1.5

        with (
            ui.dialog().props("persistent maximized=false") as self.dialog,
            ui.card().classes("apb-femview-editor max-w-none").style("width: min(1320px, 96vw)"),
        ):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label("Set view").classes("text-lg font-medium")
                if note:
                    ui.label(note).classes("text-sm text-slate-500")
                ui.space()
                ui.button(icon="close", on_click=self._close).props(
                    'flat round dense aria-label="Close"'
                )
            with ui.row().classes("w-full no-wrap gap-4 items-start"):
                with ui.column().classes("gap-1"):
                    self._toolbar()
                    self.scene_box = ui.column().classes("gap-0")
                    ui.label(
                        "Rotate: left drag · pan: right drag or Shift + drag · zoom: wheel"
                    ).classes("text-xs text-slate-500")
                with ui.column().classes("gap-1 grow"):
                    ui.label("Image (what goes into the report)").classes("text-sm text-slate-600")
                    self.image = ui.image().classes("w-full border apb-femview-image")
                    self.image.style(f"aspect-ratio: {self.aspect:.4f}")
                    self.status = ui.label("").classes("text-xs text-slate-500")
                    with ui.row().classes("gap-2"):
                        ui.button(
                            "Use this view", icon="photo_camera", on_click=self._use_view
                        ).props("unelevated no-caps").classes("apb-femview-use-view")
                        ui.button("Close", on_click=self._close).props("flat no-caps")
        self.dialog.open()
        await self._build_scene(self._start_camera())
        await self._draw(None)

    def _toolbar(self) -> None:
        with ui.row().classes("items-center gap-1 no-wrap"):
            for name in STANDARD_VIEWS:
                ui.button(VIEW_LABELS[name], on_click=lambda _e, n=name: self._standard(n)).props(
                    "dense outline no-caps size=sm color=grey-8"
                ).classes("px-1 apb-femview-editor-view")
            ui.button("Fit", icon="fit_screen", on_click=self._fit).props(
                "dense flat no-caps size=sm"
            ).classes("apb-femview-fit")
            toggle = ui.toggle(
                {"orthographic": "Orthographic", "perspective": "Perspective"},
                value=self.projection,
            ).props("dense no-caps size=sm")
            toggle.classes("apb-femview-projection")
            toggle.on_value_change(lambda e: self._set_projection(str(e.value)))

    def _start_camera(self) -> Camera:
        camera = self.params.get("camera", "iso")
        stored: Camera | str
        try:
            stored = camera if isinstance(camera, str) else Camera.model_validate(camera)
        except ValidationError:
            stored = "iso"
        if isinstance(stored, str) and stored not in STANDARD_VIEWS:
            stored = "iso"
        return resolve(stored, self.low, self.high, self.aspect, self.projection)

    async def _build_scene(self, camera: Camera) -> None:
        self.scene_box.clear()
        size = self.mesh.size or 1.0
        if self.projection == "orthographic":
            cam = ui.scene.orthographic_camera(
                size=self.base_height, near=-size * 50, far=size * 50
            )
        else:
            cam = ui.scene.perspective_camera(
                fov=camera.view_angle, near=size * 0.001, far=size * 100
            )
        height = round(SCENE_WIDTH / self.aspect)
        with self.scene_box:
            self.scene = ui.scene(
                SCENE_WIDTH, height, grid=False, camera=cam, background_color="#ffffff"
            ).classes("border apb-femview-scene")
            with self.scene:
                self.scene.gltf(self.url)
        try:
            await self.scene.initialized()
        except RuntimeError:
            self.webgl = False
            self.scene_box.clear()
            with self.scene_box:
                ui.label(
                    "This browser cannot show 3D (no WebGL). The standard view buttons still "
                    "work; the image on the right shows the result."
                ).classes("text-sm text-amber-800 bg-amber-50 p-2 rounded").style(
                    f"width: {SCENE_WIDTH}px"
                )
            self.camera = camera
            return
        await self._apply(camera)

    async def _apply(self, camera: Camera) -> None:
        self.camera = camera
        if not self.webgl or self.scene is None:
            return
        view = to_browser(camera, self.base_height)
        self.scene.move_camera(*view.position, *view.target, *view.up, duration=0)
        await ui.run_javascript(
            f"const s = getElement({self.scene.id}); s.camera.zoom = {view.zoom!r}; "
            "s.camera.updateProjectionMatrix(); s.controls.update();"
        )

    async def _read(self) -> Camera:
        """The camera the browser shows now."""
        if not self.webgl or self.scene is None:
            return self.camera
        data = await ui.run_javascript(
            f"const s = getElement({self.scene.id}); const c = s.camera; "
            "const t = s.controls.target; "
            "return {position: [c.position.x, c.position.y, c.position.z], "
            "up: [c.up.x, c.up.y, c.up.z], target: [t.x, t.y, t.z], zoom: c.zoom};"
        )
        view = BrowserView.model_validate(data)
        return from_browser(view, self.base_height, self.projection, self.camera.view_angle)

    async def _standard(self, name: str) -> None:
        await self._apply(standard_view(name, self.low, self.high, self.aspect, self.projection))

    async def _fit(self) -> None:
        camera = await self._read()
        await self._apply(fit(camera, self.low, self.high, self.aspect, self.projection))

    async def _set_projection(self, projection: str) -> None:
        if projection == self.projection:
            return
        camera = await self._read()
        self.projection = "perspective" if projection == "perspective" else "orthographic"
        self.on_change("projection", self.projection)
        fitted = fit(camera, self.low, self.high, self.aspect, self.projection)
        await self._build_scene(fitted)

    async def _use_view(self) -> None:
        camera = await self._read()
        self.on_change("camera", camera.model_dump())
        await self._draw(camera)

    async def _draw(self, camera: Camera | None) -> None:
        """Draw the block's image (with ``camera``, else the stored one) on the right."""
        if not have_fem():
            from apb.femview.install import no_fem_message

            self.status.text = no_fem_message()
            return
        assert self.result_file is not None
        settings = self._settings()
        if camera is not None:
            settings = settings.model_copy(update={"camera": camera})
        try:
            job = make_job(settings, self.result_file, self.units)
        except ValueError as exc:  # e.g. a legend that runs backwards
            self.status.text = str(exc)
            return
        self.status.text = "Drawing…"

        def draw() -> bytes:
            with tempfile.TemporaryDirectory(prefix="apb-femview-") as folder:
                return render_in_child(job, Path(folder)).png.read_bytes()

        try:
            png = await run.io_bound(draw)
        except RenderError as exc:
            self.status.text = str(exc)
            return
        self.image.set_source("data:image/png;base64," + base64.b64encode(png).decode("ascii"))
        self.status.text = "Drawn from the stored view" if camera is None else "View stored"

    def _close(self) -> None:
        self.dialog.close()
        self.dialog.delete()
        self.on_close()
