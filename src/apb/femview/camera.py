"""Camera values, standard views and *Fit* (spec 14 §3.3, FV-05, FV-06).

The camera uses VTK's terms so the renderer can apply it as it is: a position, the point
looked at (focal point), the up direction, the half height of the view in model units for
the orthographic projection (``parallel_scale``) and the vertical opening angle for the
perspective projection (``view_angle``). Values are in the model's basic coordinates, so a
stored view still fits when the model changes a little. Only NumPy is used.
"""

from __future__ import annotations

from typing import Literal, get_args

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pydantic import BaseModel, Field

Vector = tuple[float, float, float]
Projection = Literal["orthographic", "perspective"]
StandardView = Literal["iso", "+x", "-x", "+y", "-y", "+z", "-z"]

#: Names accepted as a camera (spec 14 §3.3).
STANDARD_VIEWS: tuple[str, ...] = get_args(StandardView)

#: Margin around the model after *Fit* (1.0 = touching the image border).
FIT_MARGIN = 1.08

# Direction from the model to the camera, and the up direction, per standard view.
# Nastran models are usually Z up, so the side views keep Z up; the top and bottom views
# keep Y up.
_VIEWS: dict[str, tuple[Vector, Vector]] = {
    "iso": ((1.0, 1.0, 1.0), (0.0, 0.0, 1.0)),
    "+x": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "-x": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "+y": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "-y": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "+z": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    "-z": ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
}


class Camera(BaseModel):
    """A camera in the model's basic coordinates.

    Attributes:
        position: Where the camera is.
        focal_point: The point it looks at (the centre of the image).
        view_up: The direction shown as up in the image.
        parallel_scale: Half the image height in model units (orthographic projection).
        view_angle: Vertical opening angle in degrees (perspective projection).
    """

    position: Vector
    focal_point: Vector
    view_up: Vector
    parallel_scale: float = Field(gt=0)
    view_angle: float = Field(default=30.0, gt=0, lt=180)

    @property
    def direction(self) -> NDArray[np.float64]:
        """Unit vector from the camera to the focal point."""
        return _unit(np.subtract(self.focal_point, self.position))

    @property
    def distance(self) -> float:
        """Distance from the camera to the focal point."""
        return float(np.linalg.norm(np.subtract(self.focal_point, self.position)))


def standard_view(
    name: str,
    low: ArrayLike,
    high: ArrayLike,
    aspect: float = 1.6,
    projection: Projection = "orthographic",
) -> Camera:
    """A standard view of the box ``low``-``high``, fitted to the image.

    Args:
        name: One of :data:`STANDARD_VIEWS`.
        low: Lowest corner of the model box.
        high: Highest corner of the model box.
        aspect: Image width / height.
        projection: The projection the camera is fitted for.

    Returns:
        The fitted camera.

    Raises:
        ValueError: If ``name`` is not a standard view.
    """
    if name not in _VIEWS:
        raise ValueError(f"unknown view {name!r}; use one of {', '.join(STANDARD_VIEWS)}")
    to_camera, up = _VIEWS[name]
    center = (np.asarray(low, float) + np.asarray(high, float)) / 2
    start = Camera(
        position=_vec(center + np.asarray(to_camera)),
        focal_point=_vec(center),
        view_up=up,
        parallel_scale=1.0,
    )
    return fit(start, low, high, aspect, projection)


def fit(
    camera: Camera,
    low: ArrayLike,
    high: ArrayLike,
    aspect: float = 1.6,
    projection: Projection = "orthographic",
) -> Camera:
    """Keep the view direction, centre the model and zoom so it fills the image.

    Args:
        camera: The camera whose direction and up vector are kept.
        low: Lowest corner of the model box.
        high: Highest corner of the model box.
        aspect: Image width / height.
        projection: Perspective moves the camera so the model fits the opening angle.

    Returns:
        The fitted camera.
    """
    low_a, high_a = np.asarray(low, float), np.asarray(high, float)
    center = (low_a + high_a) / 2
    forward = camera.direction
    up = _orthogonal_up(np.asarray(camera.view_up, float), forward)
    right = np.cross(forward, up)
    corners = (
        np.array(
            [
                [x, y, z]
                for x in (low_a[0], high_a[0])
                for y in (low_a[1], high_a[1])
                for z in (low_a[2], high_a[2])
            ]
        )
        - center
    )
    half_h = float(np.abs(corners @ up).max())
    half_w = float(np.abs(corners @ right).max())
    half_d = float(np.abs(corners @ forward).max())
    scale = max(half_h, half_w / aspect, 1e-9) * FIT_MARGIN
    if projection == "perspective":
        distance = scale / np.tan(np.radians(camera.view_angle) / 2) + half_d
    else:
        distance = max(2.0 * (half_d + scale), 1e-6)  # outside the model; no effect on size
    return Camera(
        position=_vec(center - forward * distance),
        focal_point=_vec(center),
        view_up=_vec(up),
        parallel_scale=scale,
        view_angle=camera.view_angle,
    )


def resolve(
    camera: Camera | str,
    low: ArrayLike,
    high: ArrayLike,
    aspect: float = 1.6,
    projection: Projection = "orthographic",
) -> Camera:
    """The camera to draw with: a standard view name is fitted, a stored camera is kept.

    Args:
        camera: A standard view name or a stored camera (spec 14 §3.3: *Fit* only for
            standard view names).
        low: Lowest corner of the model box.
        high: Highest corner of the model box.
        aspect: Image width / height.
        projection: The projection.

    Returns:
        The camera.
    """
    if isinstance(camera, str):
        return standard_view(camera, low, high, aspect, projection)
    return camera


def _unit(v: ArrayLike) -> NDArray[np.float64]:
    a = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(a))
    if n == 0:
        raise ValueError("camera position and focal point are the same")
    return a / n


def _orthogonal_up(up: NDArray[np.float64], forward: NDArray[np.float64]) -> NDArray[np.float64]:
    """The part of ``up`` at right angles to the view direction (a fallback if parallel)."""
    ortho = up - forward * float(up @ forward)
    if np.linalg.norm(ortho) < 1e-9:
        fallback = np.array([0.0, 1.0, 0.0]) if abs(forward[1]) < 0.9 else np.array([1.0, 0, 0])
        ortho = fallback - forward * float(fallback @ forward)
    return _unit(ortho)


def _vec(v: ArrayLike) -> Vector:
    a = np.asarray(v, dtype=np.float64)
    return (float(a[0]), float(a[1]), float(a[2]))


# --- the browser's 3D view (NiceGUI ui.scene, three.js) -----------------------------------


class BrowserView(BaseModel):
    """The camera of the 3D view in the browser, as three.js keeps it.

    Attributes:
        position: Camera position.
        target: The point the orbit controls turn around (the focal point).
        up: Camera up direction.
        zoom: three.js zoom; for the orthographic camera the visible height is
            ``base_height / zoom``.
    """

    position: Vector
    target: Vector
    up: Vector
    zoom: float = Field(default=1.0, gt=0)


def to_browser(camera: Camera, base_height: float) -> BrowserView:
    """The browser camera showing the same view as ``camera``.

    Args:
        camera: The camera.
        base_height: Visible height of the browser's orthographic camera at zoom 1 (its
            ``size``).

    Returns:
        The browser camera (zoom only matters for the orthographic projection).
    """
    return BrowserView(
        position=camera.position,
        target=camera.focal_point,
        up=camera.view_up,
        zoom=base_height / (2 * camera.parallel_scale),
    )


def from_browser(
    view: BrowserView, base_height: float, projection: Projection, view_angle: float = 30.0
) -> Camera:
    """The camera for the image from what the browser shows (*Use this view*, FV-05).

    For the perspective projection the zoom is not used: three.js orbit controls move the
    camera instead. ``parallel_scale`` is then set to the height seen at the focal point,
    so switching to orthographic later shows about the same part of the model.

    Args:
        view: The browser camera.
        base_height: Visible height of the orthographic camera at zoom 1.
        projection: The projection of the browser view.
        view_angle: Vertical opening angle of the perspective camera in degrees.

    Returns:
        The camera (up made at right angles to the view direction).
    """
    position = np.asarray(view.position, dtype=np.float64)
    target = np.asarray(view.target, dtype=np.float64)
    forward = _unit(target - position)
    up = _orthogonal_up(np.asarray(view.up, dtype=np.float64), forward)
    if projection == "orthographic":
        scale = base_height / (2 * view.zoom)
    else:
        scale = float(np.linalg.norm(target - position)) * np.tan(np.radians(view_angle) / 2)
    return Camera(
        position=_vec(position),
        focal_point=_vec(target),
        view_up=_vec(up),
        parallel_scale=max(scale, 1e-9),
        view_angle=view_angle,
    )
