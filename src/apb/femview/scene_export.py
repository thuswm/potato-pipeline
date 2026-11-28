"""The FE model as binary glTF (``.glb``) for the 3D view in the browser (spec 14 §3.5, §3.8).

Written with NumPy only (no VTK), so it runs in the tool's process even where OpenGL is
missing. Coordinates are the model's basic coordinates: the browser view (NiceGUI
``ui.scene``) is Z up like Nastran, so nothing is turned. Colours and hidden parts come
from :func:`apb.femview.groups.groups`, as in the rendered image.

The file has one position list shared by all parts and one glTF primitive per colour
group: triangles for shells (each CQUAD4 split in two), lines for CBUSH and RBE2 and for
the shell edges, points for CONM2 and constrained grids.
"""

from __future__ import annotations

import json
import struct
from typing import Any

import numpy as np
from numpy.typing import NDArray

from apb.femview.groups import CONSTRAINT_COLOR, EDGE_COLOR, ViewOptions, groups
from apb.femview.mesh import FloatArray, Mesh

_FLOAT = 5126
_UINT = 5125
_ARRAY_BUFFER = 34962
_ELEMENT_ARRAY_BUFFER = 34963
_POINTS, _LINES, _TRIANGLES = 0, 1, 4


def srgb_to_linear(color: str) -> list[float]:
    """``#rrggbb`` as linear RGBA, as glTF wants it (three.js turns it back to sRGB)."""
    rgb = np.array([int(color[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.float64) / 255
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return [*(round(float(v), 6) for v in linear), 1.0]


class _Builder:
    """Collects buffer views, accessors, materials and primitives."""

    def __init__(self) -> None:
        self.blob = bytearray()
        self.views: list[dict[str, Any]] = []
        self.accessors: list[dict[str, Any]] = []
        self.materials: list[dict[str, Any]] = []
        self.primitives: list[dict[str, Any]] = []
        self._material_index: dict[tuple[str, bool], int] = {}

    def _view(self, data: bytes, target: int) -> int:
        while len(self.blob) % 4:
            self.blob.append(0)
        self.views.append(
            {"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(data), "target": target}
        )
        self.blob.extend(data)
        return len(self.views) - 1

    def positions(self, points: FloatArray) -> int:
        data = np.ascontiguousarray(points, dtype=np.float32)
        view = self._view(data.tobytes(), _ARRAY_BUFFER)
        low = data.min(axis=0) if len(data) else np.zeros(3, np.float32)
        high = data.max(axis=0) if len(data) else np.zeros(3, np.float32)
        self.accessors.append(
            {
                "bufferView": view,
                "componentType": _FLOAT,
                "count": len(data),
                "type": "VEC3",
                "min": [float(v) for v in low],
                "max": [float(v) for v in high],
            }
        )
        return len(self.accessors) - 1

    def material(self, color: str, lit: bool) -> int:
        key = (color, lit)
        if key not in self._material_index:
            material: dict[str, Any] = {
                "pbrMetallicRoughness": {
                    "baseColorFactor": srgb_to_linear(color),
                    "metallicFactor": 0.0,
                    "roughnessFactor": 1.0,
                },
                "doubleSided": True,
            }
            if not lit:  # lines and points: flat colour
                material["extensions"] = {"KHR_materials_unlit": {}}
            self.materials.append(material)
            self._material_index[key] = len(self.materials) - 1
        return self._material_index[key]

    def primitive(self, position: int, indices: NDArray[np.integer], mode: int, color: str) -> None:
        flat = np.ascontiguousarray(indices, dtype=np.uint32).ravel()
        if len(flat) == 0:
            return
        view = self._view(flat.tobytes(), _ELEMENT_ARRAY_BUFFER)
        self.accessors.append(
            {
                "bufferView": view,
                "componentType": _UINT,
                "count": len(flat),
                "type": "SCALAR",
                "min": [int(flat.min())],
                "max": [int(flat.max())],
            }
        )
        self.primitives.append(
            {
                "attributes": {"POSITION": position},
                "indices": len(self.accessors) - 1,
                "mode": mode,
                "material": self.material(color, lit=mode == _TRIANGLES),
            }
        )

    def glb(self) -> bytes:
        while len(self.blob) % 4:
            self.blob.append(0)
        doc: dict[str, Any] = {
            "asset": {"version": "2.0", "generator": "apb.femview"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0, "name": "model"}],
            "meshes": [{"primitives": self.primitives}],
            "materials": self.materials,
            "accessors": self.accessors,
            "bufferViews": self.views,
            "buffers": [{"byteLength": len(self.blob)}],
            "extensionsUsed": ["KHR_materials_unlit"],
        }
        if not self.primitives:  # an empty mesh is not valid glTF
            doc["nodes"] = [{"name": "model"}]
            del doc["meshes"]
        text = json.dumps(doc, separators=(",", ":")).encode("utf-8")
        text += b" " * (-len(text) % 4)
        body = struct.pack("<II", len(text), 0x4E4F534A) + text
        body += struct.pack("<II", len(self.blob), 0x004E4942) + bytes(self.blob)
        return struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body


def model_glb(
    mesh: Mesh, options: ViewOptions | None = None, points: FloatArray | None = None
) -> bytes:
    """The model as binary glTF.

    Args:
        mesh: The model.
        options: Colours, hidden parts, edges and constraint markers.
        points: Grid positions to draw (e.g. the deformed shape), ``(n, 3)``; default the
            undeformed model.

    Returns:
        The ``.glb`` file content.
    """
    opts = options or ViewOptions()
    xyz = mesh.xyz if points is None else points
    builder = _Builder()
    position = builder.positions(xyz)
    for group in groups(mesh, opts):
        if group.kind == "CQUAD4":
            quads = group.conn
            tris = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
            builder.primitive(position, tris, _TRIANGLES, group.color)
            if opts.edges:
                edges = np.concatenate([quads[:, [i, (i + 1) % 4]] for i in range(4)])
                edges = np.unique(np.sort(edges, axis=1), axis=0)
                builder.primitive(position, edges, _LINES, EDGE_COLOR)
        elif group.kind in ("CBUSH", "RBE2"):
            two = group.conn[(group.conn >= 0).all(axis=1)]
            builder.primitive(position, two, _LINES, group.color)
            grounded = group.conn[(group.conn < 0).any(axis=1)].max(axis=1)
            builder.primitive(position, grounded, _POINTS, group.color)
        else:  # CONM2
            builder.primitive(position, group.conn[:, 0], _POINTS, group.color)
    if opts.constraints and len(mesh.constrained):
        builder.primitive(position, mesh.constrained, _POINTS, CONSTRAINT_COLOR)
    return builder.glb()


def read_glb(data: bytes) -> tuple[dict[str, Any], bytes]:
    """Split a ``.glb`` into its JSON document and binary buffer (for tests and checks).

    Raises:
        ValueError: If the data is not binary glTF 2.0.
    """
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2 or length != len(data):
        raise ValueError("not a binary glTF 2.0 file")
    json_len, json_type = struct.unpack_from("<II", data, 12)
    if json_type != 0x4E4F534A:
        raise ValueError("first glTF chunk is not JSON")
    doc = json.loads(data[20 : 20 + json_len])
    rest = 20 + json_len
    if rest >= len(data):
        return doc, b""
    bin_len, _ = struct.unpack_from("<II", data, rest)
    return doc, data[rest + 8 : rest + 8 + bin_len]
