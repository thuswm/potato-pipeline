"""Read the FE model and nodal results from an MSC Nastran ``.h5`` file (spec 14 §3.2).

Only h5py and NumPy are used. Element kinds the first version does not draw are counted in
:attr:`Mesh.skipped`, so a model with other elements still shows what it can. Grids must be
in the basic coordinate system (``CP = CD = 0``) for now.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

import h5py
import numpy as np

from apb.femview.mesh import Elements, IntArray, Mesh, MeshError, NodalField, ResultCase

_INPUT = "NASTRAN/INPUT"
_RESULT = "NASTRAN/RESULT"
_INDEX = "INDEX/NASTRAN/RESULT"

#: Result datasets under ``RESULT/NODAL`` and the kind they give.
_NODAL = {"DISPLACEMENT": "displacement", "EIGENVECTOR": "eigenvector"}

_DRAWN = ("CQUAD4", "CBUSH", "RBE2", "CONM2")


def read_mesh(path: Path | str) -> Mesh:
    """Read grids, the drawn element kinds and the constrained grids.

    Args:
        path: The ``.h5`` file.

    Returns:
        The model.

    Raises:
        MeshError: If the file has no grids, a grid is not in the basic system, or an
            element refers to an undefined grid.
        OSError: If the file cannot be opened.
    """
    with h5py.File(path, "r") as h5:
        grid = _dataset(h5, f"{_INPUT}/NODE/GRID")
        if grid is None or len(grid) == 0:
            raise MeshError(f"{Path(path).name} contains no grids (NASTRAN/INPUT/NODE/GRID)")
        _check_basic(grid)
        order = np.argsort(grid["ID"], kind="stable")
        node_ids = np.asarray(grid["ID"][order], dtype=np.int64)
        xyz = np.asarray(grid["X"][order], dtype=np.float64).reshape(-1, 3)
        mesh = Mesh(node_ids=node_ids, xyz=xyz)

        elements: dict[str, Elements] = {}
        if (rows := _dataset(h5, f"{_INPUT}/ELEMENT/CQUAD4")) is not None:
            elements["CQUAD4"] = Elements(
                "CQUAD4", _ints(rows["EID"]), _ints(rows["PID"]), mesh.index_of(rows["G"])
            )
        if (rows := _dataset(h5, f"{_INPUT}/ELEMENT/CBUSH")) is not None:
            ends = np.stack([rows["GA"], rows["GB"]], axis=1)
            elements["CBUSH"] = Elements(
                "CBUSH", _ints(rows["EID"]), _ints(rows["PID"]), mesh.index_of(ends)
            )
        if (rbe2 := _rbe2(h5, mesh)) is not None:
            elements["RBE2"] = rbe2
        if (rows := _dataset(h5, f"{_INPUT}/ELEMENT/CONM2")) is not None:
            eids = _ints(rows["EID"])
            elements["CONM2"] = Elements(
                "CONM2", eids, np.zeros_like(eids), mesh.index_of(rows["G"]).reshape(-1, 1)
            )
        constrained, dofs = _constraints(h5, mesh, grid)
        return Mesh(
            node_ids=node_ids,
            xyz=xyz,
            elements=elements,
            constrained=constrained,
            constrained_dofs=dofs,
            skipped=_skipped(h5),
        )


def list_results(path: Path | str) -> list[ResultCase]:
    """The nodal results in the file: static subcases and modes, in file order.

    Args:
        path: The ``.h5`` file.

    Returns:
        One entry per subcase (displacements) and per mode (eigenvectors).
    """
    with h5py.File(path, "r") as h5:
        domains = _domains(h5)
        frequencies = _frequencies(h5)
        cases: list[ResultCase] = []
        for name, kind in _NODAL.items():
            index = _dataset(h5, f"{_INDEX}/NODAL/{name}")
            if index is not None:
                domain_ids = [int(d) for d in index["DOMAIN_ID"]]
            elif (data := h5.get(f"{_RESULT}/NODAL/{name}")) is not None:
                domain_ids = [int(d) for d in np.unique(data["DOMAIN_ID"])]
            else:
                continue
            for domain_id in domain_ids:
                subcase, mode, eigr = domains.get(domain_id, (0, 0, 0.0))
                if kind == "eigenvector":
                    freq = frequencies.get(mode)
                    if freq is None and eigr > 0:
                        freq = float(np.sqrt(eigr) / (2 * np.pi))
                    cases.append(ResultCase("eigenvector", subcase, mode, freq, domain_id))
                else:
                    cases.append(ResultCase("displacement", subcase, None, None, domain_id))
        return cases


def read_field(path: Path | str, mesh: Mesh, case: ResultCase) -> NodalField:
    """Read the translations of one result case for every grid of the mesh.

    Args:
        path: The ``.h5`` file.
        mesh: The model read from the same file.
        case: One entry of :func:`list_results`.

    Returns:
        The translations, zero for grids without a value.

    Raises:
        MeshError: If the result is not in the file.
    """
    name = "DISPLACEMENT" if case.kind == "displacement" else "EIGENVECTOR"
    with h5py.File(path, "r") as h5:
        data = h5.get(f"{_RESULT}/NODAL/{name}")
        if data is None:
            raise MeshError(f"the file has no {name.lower()} results")
        index = _dataset(h5, f"{_INDEX}/NODAL/{name}")
        rows: Any
        if index is not None:
            hit = np.flatnonzero(index["DOMAIN_ID"] == case.domain_id)
            if len(hit) == 0:
                raise MeshError(f"{case.label} is not in the file")
            start, length = int(index["POSITION"][hit[0]]), int(index["LENGTH"][hit[0]])
            rows = data[start : start + length]
        else:
            all_rows = data[()]
            rows = all_rows[all_rows["DOMAIN_ID"] == case.domain_id]
    translations = np.zeros((mesh.n_nodes, 3), dtype=np.float64)
    ids = np.asarray(rows["ID"], dtype=np.int64)
    idx = np.clip(np.searchsorted(mesh.node_ids, ids), 0, max(mesh.n_nodes - 1, 0))
    known = mesh.node_ids[idx] == ids  # scalar points and the like have no grid
    values = np.stack([rows["X"], rows["Y"], rows["Z"]], axis=1).astype(np.float64)
    translations[idx[known]] = values[known]
    return NodalField(case, translations)


# --- helpers ------------------------------------------------------------------------------


def _dataset(h5: h5py.File, path: str) -> Any:
    """The dataset's rows, or ``None`` when it is not in the file."""
    node = h5.get(path)
    if node is None or not isinstance(node, h5py.Dataset):
        return None
    return node[()]


def _ints(values: Any) -> IntArray:
    return np.asarray(values, dtype=np.int64)


def _check_basic(grid: Any) -> None:
    """Stop when a grid uses another coordinate system (spec 14 §3.2)."""
    for column in ("CP", "CD"):
        other = np.flatnonzero(grid[column] != 0)
        if len(other):
            i = other[0]
            raise MeshError(
                f"grid {int(grid['ID'][i])} uses coordinate system {int(grid[column][i])}; "
                "the FE view supports the basic system only for now"
            )


def _rbe2(h5: h5py.File, mesh: Mesh) -> Elements | None:
    """RBE2 as legs: one row per dependent grid (independent, dependent)."""
    rb = _dataset(h5, f"{_INPUT}/ELEMENT/RBE2/RB")
    gm = _dataset(h5, f"{_INPUT}/ELEMENT/RBE2/GM")
    if rb is None or gm is None:
        return None
    lengths = np.asarray(rb["GM_LEN"], dtype=np.int64)
    starts = np.asarray(rb["GM_POS"], dtype=np.int64)
    legs = np.concatenate([np.arange(s, s + n) for s, n in zip(starts, lengths, strict=True)])
    dependent = np.asarray(gm["ID"], dtype=np.int64)[legs] if len(legs) else np.zeros(0, int)
    independent = np.repeat(np.asarray(rb["GN"], dtype=np.int64), lengths)
    eids = np.repeat(_ints(rb["EID"]), lengths)
    conn = mesh.index_of(np.stack([independent, dependent], axis=1).reshape(-1, 2))
    return Elements("RBE2", eids, np.zeros_like(eids), conn)


def _constraints(h5: h5py.File, mesh: Mesh, grid: Any) -> tuple[IntArray, tuple[str, ...]]:
    """Constrained grids with their DOFs from SPC, SPC1 and GRID ``PS`` (all sets)."""
    dofs: dict[int, set[str]] = {}

    def add(ids: Any, components: Any) -> None:
        for gid, comp in zip(np.atleast_1d(ids), np.atleast_1d(components), strict=True):
            text = str(int(comp)) if int(comp) > 0 else ""
            if text:
                dofs.setdefault(int(gid), set()).update(text)

    ps = np.asarray(grid["PS"])
    if np.any(ps > 0):
        add(grid["ID"][ps > 0], ps[ps > 0])
    if (spc := _dataset(h5, f"{_INPUT}/CONSTRAINT/SPC")) is not None:
        add(spc["G"], spc["C"])
    ident = _dataset(h5, f"{_INPUT}/CONSTRAINT/SPC1/SPC1_G/IDENTITY")
    g = _dataset(h5, f"{_INPUT}/CONSTRAINT/SPC1/SPC1_G/G")
    if ident is not None and g is not None:
        for row in ident:
            ids = g["ID"][int(row["G_POS"]) : int(row["G_POS"]) + int(row["G_LEN"])]
            add(ids, np.full(len(ids), row["C"]))
    thru = _dataset(h5, f"{_INPUT}/CONSTRAINT/SPC1/SPC1_THRU")
    if thru is not None and {"FIRST", "SECOND"} <= set(thru.dtype.names or ()):
        for row in thru:
            ids = mesh.node_ids[(mesh.node_ids >= row["FIRST"]) & (mesh.node_ids <= row["SECOND"])]
            add(ids, np.full(len(ids), row["C"]))
    if not dofs:
        return np.zeros(0, dtype=np.int64), ()
    gids = np.array(sorted(dofs), dtype=np.int64)
    gids = gids[np.isin(gids, mesh.node_ids)]
    return mesh.index_of(gids), tuple("".join(sorted(dofs[int(i)])) for i in gids)


def _skipped(h5: h5py.File) -> dict[str, int]:
    """Element kinds in the file that are not drawn, with their count."""
    group = h5.get(f"{_INPUT}/ELEMENT")
    if group is None:
        return {}
    skipped: dict[str, int] = {}
    for name, node in group.items():
        if name in _DRAWN:
            continue
        if isinstance(node, h5py.Dataset):
            skipped[name] = len(node)
        else:  # a group (e.g. RBE3): count the table with element IDs
            tables = [d for d in node.values() if isinstance(d, h5py.Dataset)]
            with_eid = [d for d in tables if "EID" in (d.dtype.names or ())]
            skipped[name] = len(with_eid[0]) if with_eid else 0
    return skipped


def _domains(h5: h5py.File) -> dict[int, tuple[int, int, float]]:
    """Result domain ID -> (subcase, mode, eigenvalue) from ``RESULT/DOMAINS``."""
    rows = _dataset(h5, f"{_RESULT}/DOMAINS")
    if rows is None:
        return {}
    return {
        int(r["ID"]): (int(r["SUBCASE"]), int(r["MODE"]), float(r["TIME_FREQ_EIGR"])) for r in rows
    }


def _frequencies(h5: h5py.File) -> dict[int, float]:
    """Mode number -> frequency in Hz from ``RESULT/SUMMARY/EIGENVALUE``."""
    rows = _dataset(h5, f"{_RESULT}/SUMMARY/EIGENVALUE")
    if rows is None:
        return {}
    return {int(r["MODE"]): float(r["FREQ"]) for r in rows}


#: Directions for "the mode with the largest effective mass" (spec 14 FV-10).
MASS_DIRECTIONS = ("T1", "T2", "T3", "R1", "R2", "R3")


def largest_mass_mode(path: Path | str, direction: str) -> int:
    """The mode with the largest effective mass fraction in one direction (FV-10).

    Args:
        path: The ``.h5`` file of a modal analysis with ``MEFFMASS`` output.
        direction: One of :data:`MASS_DIRECTIONS`.

    Returns:
        The mode number.

    Raises:
        MeshError: If the direction is unknown or the file has no effective mass fractions.
    """
    if direction not in MASS_DIRECTIONS:
        raise MeshError(f"unknown direction {direction!r}; use one of {', '.join(MASS_DIRECTIONS)}")
    with h5py.File(path, "r") as h5:
        rows = _dataset(h5, f"{_RESULT}/MODAL/MODAL_MASS_FRACTION")
    if rows is None or len(rows) == 0:
        raise MeshError(
            f"{Path(path).name} has no effective mass fractions (MEFFMASS output), so the mode "
            f"with the largest mass in {direction} is not known; choose the mode by number"
        )
    column = np.asarray(rows[f"{direction}_FRAC"], dtype=np.float64)
    return int(rows["MODE"][int(np.argmax(column))])


@functools.lru_cache(maxsize=8)
def _cached_mesh(path: str, mtime_ns: int, size: int) -> Mesh:
    return read_mesh(path)


@functools.lru_cache(maxsize=8)
def _cached_results(path: str, mtime_ns: int, size: int) -> tuple[ResultCase, ...]:
    return tuple(list_results(path))


def cached_mesh(path: Path | str) -> Mesh:
    """:func:`read_mesh`, kept per file and modification time (spec 14 §3.6).

    Used by the GUI (panel, view dialog) so a second look at the same file does not read
    it again; a changed file is read anew.
    """
    stat = Path(path).stat()
    return _cached_mesh(str(Path(path).resolve()), stat.st_mtime_ns, stat.st_size)


def cached_results(path: Path | str) -> list[ResultCase]:
    """:func:`list_results`, kept per file and modification time (spec 14 §3.6)."""
    stat = Path(path).stat()
    return list(_cached_results(str(Path(path).resolve()), stat.st_mtime_ns, stat.st_size))
