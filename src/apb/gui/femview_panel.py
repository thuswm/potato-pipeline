"""Property panel of the FE view block (spec 14 §3.3, §3.5, §3.9).

*Show* is chosen with buttons and only its fields are shown (the panel is rebuilt when it
changes). Subcases, modes and properties are offered from the result file, read once per
file and modification time. The view is a standard view button or a view set in the
*Set view…* dialog. Standard widgets come from :class:`apb.gui.forms.ParamForm`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from nicegui import ui

from apb.blocks.fem.view import SHOW_LABELS, FemViewParams
from apb.femview import cached_mesh, cached_results
from apb.femview.camera import STANDARD_VIEWS
from apb.femview.contour import QUANTITY_LABELS, have_mess, is_stress, no_mess_message
from apb.femview.install import have_fem, no_fem_message
from apb.femview.nastran_h5 import MASS_DIRECTIONS
from apb.gui.forms import ParamForm, PickFile

SHOW_ICONS: dict[str, str] = {"model": "view_in_ar", "deformed": "open_in_full", "mode": "waves"}
VIEW_LABELS: dict[str, str] = {
    "iso": "Iso",
    "+x": "+X",
    "-x": "-X",
    "+y": "+Y",
    "-y": "-Y",
    "+z": "+Z",
    "-z": "-Z",
}
VIEW_HELP: dict[str, str] = {
    "iso": "Isometric view",
    "+x": "From +X (looking along -X)",
    "-x": "From -X",
    "+y": "From +Y",
    "-y": "From -Y",
    "+z": "From above (+Z)",
    "-z": "From below (-Z)",
}


def fields_for(show: str, contour: str = "none") -> tuple[list[str], list[str]]:
    """The main and the *Advanced* fields for a *Show* value and the result colours.

    Args:
        show: ``model``, ``deformed`` or ``mode``.
        contour: The *Result colours* value; with colours their fields replace *Colour by*.

    Returns:
        ``(main, advanced)`` parameter names drawn by :class:`ParamForm` (``show``,
        ``subcase``, ``mode``, ``camera`` and ``contour`` have their own widgets).
    """
    main = ["scale"] if show != "model" else []
    advanced = []
    if contour == "none":
        main += ["color_by"]
    else:
        main += (["side"] if is_stress(contour) else []) + ["legend_min", "legend_max"]
        advanced += (["averaged"] if is_stress(contour) else []) + ["legend_bands"]
    main += ["hide_pids", "constraints", "projection", "title"]
    advanced += ["undeformed_outline"] if show != "model" else []
    advanced += ["edges", "hide_kinds", "width_px", "height_px", "width_cm"]
    return main, advanced


class FemViewPanel:
    """Builds the panel of one FE view block.

    Args:
        params: Stored parameters of the block (kept up to date by ``on_change``).
        on_change: Called with ``(name, value)`` to store a parameter.
        pick_file: Asks the user for a file.
        result_file: Returns the result file the block reads (connected or typed), or
            ``None`` when not known.
        connected: Returns ``(block name, file)`` when a block delivers the file.
        resolve_path: Full path of a stored file parameter (for the line under the field).
        rebuild: Rebuilds the whole panel (after *Show* changed).
        set_view: Opens the *Set view…* dialog, or ``None`` while there is none.
    """

    def __init__(
        self,
        params: dict[str, Any],
        *,
        on_change: Callable[[str, Any], None],
        pick_file: PickFile | None,
        result_file: Callable[[], Path | None],
        connected: Callable[[], tuple[str, str | None] | None],
        resolve_path: Callable[[str, bool], Path | None] | None,
        rebuild: Callable[[], None],
        set_view: Callable[[], Any] | None = None,
    ) -> None:
        self.params = params
        self.on_change = on_change
        self.result_file = result_file
        self.rebuild = rebuild
        self.set_view = set_view
        link = connected()
        replaced: dict[str, tuple[str, str, str]] = {}
        if link is not None:
            name, delivered = link
            replaced["file"] = (name, Path(delivered).name if delivered else "", delivered or "")
        self.form = ParamForm(
            FemViewParams,
            params,
            on_change,
            pick_file,
            choices=self._choices,
            replaced=replaced,
            resolve_path=resolve_path,
        )

    @property
    def show(self) -> str:
        """The chosen *Show* value."""
        value = str(self.params.get("show") or "model")
        return value if value in SHOW_LABELS else "model"

    @property
    def contour(self) -> str:
        """The chosen *Result colours* value."""
        value = str(self.params.get("contour") or "none")
        return value if value in QUANTITY_LABELS else "none"

    def build(self) -> None:
        """Create the panel in the current NiceGUI context."""
        if not have_fem():
            ui.label(no_fem_message()).classes(
                "text-xs text-amber-800 bg-amber-50 rounded p-2 apb-femview-nofem"
            )
        self.form.field("file")
        self._show_buttons()
        if self.show == "deformed" or (self.show == "model" and self.contour != "none"):
            self._subcase_select()
        elif self.show == "mode":
            self._mode_select()
        main, advanced = fields_for(self.show, self.contour)
        if "scale" in main:
            self.form.field(main.pop(0))
        self._view_buttons()
        self._contour_select()
        for name in main:
            self.form.field(name)
        self.form.advanced(advanced)

    # ---- the result file ------------------------------------------------------------------

    def _file(self) -> Path | None:
        path = self.result_file()
        return path if path is not None and path.is_file() else None

    def _cases(self) -> list[Any]:
        path = self._file()
        if path is None:
            return []
        try:
            return cached_results(path)
        except Exception:  # unreadable file: free input
            return []

    def _choices(self, name: str) -> list[Any] | None:
        """PIDs of the model for *Hide properties*."""
        path = self._file()
        if name != "hide_pids" or path is None:
            return None
        try:
            mesh = cached_mesh(path)
        except Exception:
            return None
        pids: set[int] = set()
        for kind in ("CQUAD4", "CBUSH"):
            if kind in mesh.elements:
                pids.update(int(p) for p in np.unique(mesh.elements[kind].pids))
        return sorted(pids) or None

    # ---- show -----------------------------------------------------------------------------

    def _show_buttons(self) -> None:
        ui.label("Show").classes("text-xs text-slate-600")
        with ui.row().classes("w-full gap-1 apb-femview-show"):
            for show, label in SHOW_LABELS.items():
                chosen = show == self.show
                ui.button(
                    label, icon=SHOW_ICONS[show], on_click=lambda _e, s=show: self._set_show(s)
                ).props(
                    f"dense no-caps {'unelevated' if chosen else 'flat'} "
                    f'color={"primary" if chosen else "grey-8"} aria-label="{label}"'
                ).classes("apb-femview-show-button" + (" apb-chosen" if chosen else ""))

    def _set_show(self, show: str) -> None:
        if show != self.show:
            self.on_change("show", show)
            self.rebuild()

    def _subcase_select(self) -> None:
        subcases = [c.subcase for c in self._cases() if c.kind == "displacement"]
        options: dict[Any, str] = {None: "First subcase"}
        options.update({s: f"Subcase {s}" for s in subcases})
        value = self.params.get("subcase")
        if value is not None and value not in options:
            options[value] = f"Subcase {value} (not in the file)"
        select = (
            ui.select(options, value=value, label="Subcase")
            .props("dense outlined options-dense")
            .classes("w-full apb-femview-subcase")
        )
        select.on_value_change(lambda e: self.on_change("subcase", e.value))

    def _mode_select(self) -> None:
        modes = [c for c in self._cases() if c.kind == "eigenvector"]
        options: dict[str, str] = {"": "First mode"}
        options.update({str(c.mode): c.label for c in modes})
        options.update({f"max {d}": f"Largest effective mass in {d}" for d in MASS_DIRECTIONS})
        value = str(self.params.get("mode") or "")
        if value not in options:
            options[value] = value
        select = (
            ui.select(options, value=value, label="Mode", new_value_mode="add-unique")
            .props("dense outlined options-dense")
            .classes("w-full apb-femview-mode")
        )
        select.tooltip("A mode of the file, or the mode with the largest effective mass")
        select.on_value_change(lambda e: self.on_change("mode", str(e.value or "")))

    # ---- result colours -------------------------------------------------------------------

    def _contour_select(self) -> None:
        """*Result colours*: disabled with the reason while potato-mess is missing."""
        available = have_mess()
        select = (
            ui.select(
                {"none": "None", **QUANTITY_LABELS}, value=self.contour, label="Result colours"
            )
            .props("dense outlined options-dense")
            .classes("w-full mt-1 apb-femview-contour")
        )
        select.on_value_change(lambda e: self._set_contour(str(e.value)))
        if not available:
            if self.contour == "none":  # a stored choice can still be taken away
                select.disable()
            ui.label(no_mess_message()).classes(
                "text-[10px] text-slate-500 break-words apb-femview-nomess"
            )
        elif is_stress(self.contour) and self.contour != "von_mises":
            ui.label("In each element's own coordinate system").classes(
                "text-[10px] text-slate-500"
            )

    def _set_contour(self, contour: str) -> None:
        if contour != self.contour:
            self.on_change("contour", contour)
            self.rebuild()

    # ---- view -----------------------------------------------------------------------------

    def _view_buttons(self) -> None:
        camera = self.params.get("camera", "iso")
        custom = not isinstance(camera, str)
        with ui.row().classes("w-full items-center justify-between no-wrap mt-1"):
            ui.label("View").classes("text-xs text-slate-600")
            ui.label(
                "set with Set view…" if custom else f"standard: {VIEW_LABELS.get(camera, camera)}"
            ).classes("text-[10px] text-slate-500 apb-femview-view-state")
        with ui.row().classes("w-full gap-1 no-wrap apb-femview-views"):
            for name in STANDARD_VIEWS:
                chosen = name == camera
                ui.button(VIEW_LABELS[name], on_click=lambda _e, n=name: self._set_camera(n)).props(
                    f"dense no-caps size=sm {'unelevated' if chosen else 'outline'} "
                    f'color={"primary" if chosen else "grey-8"} aria-label="{VIEW_HELP[name]}"'
                ).classes("px-1 apb-femview-view").tooltip(VIEW_HELP[name])
        if self.set_view is not None:
            ui.button("Set view…", icon="3d_rotation", on_click=self.set_view).props(
                "dense flat no-caps size=sm"
            ).classes("apb-femview-set-view")

    def _set_camera(self, name: str) -> None:
        self.on_change("camera", name)
        self.rebuild()
