"""The FE model as plain NumPy arrays (spec 14 §3.1, §3.2).

Nodes are kept in one sorted array of grid IDs with their coordinates in the basic system;
elements refer to nodes by **index** into that array, so drawing and deforming need no
look-ups. Only NumPy is used here: no reader, no renderer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from numpy.typing import NDArray

IntArray = NDArray[np.int64]
FloatArray = NDArray[np.float64]

#: Element kinds drawn by the first version (spec 14 FV-02).
ElementKind = Literal["CQUAD4", "CBUSH", "RBE2", "CONM2"]


class MeshError(ValueError):
    """The model cannot be shown (e.g. a grid outside the basic coordinate system)."""


@dataclass(frozen=True)
class Elements:
    """Elements of one kind.

    Attributes:
        kind: Nastran element name.
        eids: Element IDs, one per row of ``conn``.
        pids: Property IDs per row (0 for elements without a property: RBE2, CONM2).
        conn: Node indices per row: 4 for CQUAD4, 2 for CBUSH (``-1`` for a grounded
            end), 2 for RBE2 (one row per leg: independent, dependent node, so an RBE2
            with five dependent grids has five rows with the same EID), 1 for CONM2.
    """

    kind: ElementKind
    eids: IntArray
    pids: IntArray
    conn: IntArray

    def __len__(self) -> int:
        """Number of rows (elements; legs for RBE2)."""
        return len(self.eids)

    @property
    def count(self) -> int:
        """Number of distinct elements (an RBE2 counts once, whatever its legs)."""
        return len(np.unique(self.eids))


@dataclass(frozen=True)
class Mesh:
    """An FE model: nodes, elements, constrained nodes.

    Attributes:
        node_ids: Grid IDs, sorted ascending.
        xyz: Grid coordinates in the basic system, shape ``(n, 3)``.
        elements: Elements by kind (only kinds present in the model).
        constrained: Node indices with constrained DOFs (SPC, SPC1, GRID ``PS``).
        constrained_dofs: The constrained DOFs per entry of ``constrained``, e.g. ``"123"``.
        skipped: Element kinds found in the model but not drawn, with their count.
    """

    node_ids: IntArray
    xyz: FloatArray
    elements: dict[str, Elements] = field(default_factory=dict)
    constrained: IntArray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    constrained_dofs: tuple[str, ...] = ()
    skipped: dict[str, int] = field(default_factory=dict)

    @property
    def n_nodes(self) -> int:
        """Number of grids."""
        return len(self.node_ids)

    def index_of(self, ids: NDArray[np.integer]) -> IntArray:
        """Node indices of the given grid IDs.

        Args:
            ids: Grid IDs (any shape). ``0`` (an empty field) maps to ``-1``.

        Returns:
            Indices with the same shape as ``ids``.

        Raises:
            MeshError: If an ID is not a grid of the model.
        """
        ids = np.asarray(ids, dtype=np.int64)
        idx = np.searchsorted(self.node_ids, ids)
        idx = np.clip(idx, 0, max(self.n_nodes - 1, 0))
        found = self.node_ids[idx] == ids if self.n_nodes else np.zeros(ids.shape, bool)
        empty = ids == 0
        if not np.all(found | empty):
            missing = int(ids[~(found | empty)].flat[0])
            raise MeshError(f"grid {missing} is used by an element but not defined")
        return np.where(empty, -1, idx).astype(np.int64)

    def bounds(self) -> tuple[FloatArray, FloatArray]:
        """Lowest and highest corner of the box around all grids."""
        if self.n_nodes == 0:
            zero = np.zeros(3)
            return zero, zero
        return self.xyz.min(axis=0), self.xyz.max(axis=0)

    @property
    def center(self) -> FloatArray:
        """Centre of the box around all grids."""
        low, high = self.bounds()
        return np.asarray((low + high) / 2, dtype=np.float64)

    @property
    def size(self) -> float:
        """Diagonal of the box around all grids (the model size, spec 14 FV-04)."""
        low, high = self.bounds()
        return float(np.linalg.norm(high - low))


@dataclass(frozen=True)
class ResultCase:
    """One nodal result in a results file.

    Attributes:
        kind: ``"displacement"`` (static subcase) or ``"eigenvector"`` (mode shape).
        subcase: Subcase number.
        mode: Mode number (eigenvectors only).
        frequency: Frequency in Hz (eigenvectors only).
        domain_id: The result's domain in the file (used to read it).
    """

    kind: Literal["displacement", "eigenvector"]
    subcase: int
    mode: int | None
    frequency: float | None
    domain_id: int

    @property
    def label(self) -> str:
        """Short text for lists and titles, e.g. ``"Mode 3 - 30.97 Hz"``."""
        if self.kind == "eigenvector":
            freq = f" - {self.frequency:.2f} Hz" if self.frequency is not None else ""
            return f"Mode {self.mode}{freq}"
        return f"Subcase {self.subcase}"


@dataclass(frozen=True)
class NodalField:
    """Translations of every grid for one result case.

    Attributes:
        case: The result case.
        translations: ``(n, 3)`` T1-T3 per grid of the mesh, in the basic system (zero for
            grids without a value).
    """

    case: ResultCase
    translations: FloatArray

    def max_magnitude(self) -> float:
        """Largest translation magnitude of any grid."""
        if len(self.translations) == 0:
            return 0.0
        return float(np.linalg.norm(self.translations, axis=1).max())


#: Automatic deformation scale: the largest deformation is drawn as this part of the model
#: size (spec 14 FV-04).
AUTO_SCALE_FRACTION = 0.10


def auto_scale(mesh: Mesh, field: NodalField, fraction: float = AUTO_SCALE_FRACTION) -> float:
    """The scale factor that draws the largest deformation as ``fraction`` of the model size.

    Args:
        mesh: The model.
        field: The deformation.
        fraction: Part of the model size (box diagonal).

    Returns:
        The factor, rounded to 2 significant digits so titles stay readable; 1.0 if nothing
        moves.
    """
    largest = field.max_magnitude()
    if largest <= 0 or mesh.size <= 0:
        return 1.0
    raw = fraction * mesh.size / largest
    return float(f"{raw:.2g}")
