"""Reading the FE model and nodal results from MSC Nastran .h5 files (spec 14 §3.2)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import h5py
import numpy as np
import pytest

from apb.femview import MeshError, list_results, read_field, read_mesh
from tests.conftest import GLOBAL_H5, LOCAL_H5, MODAL_H5

# --- the example files ---------------------------------------------------------------------


def test_modal_model() -> None:
    mesh = read_mesh(MODAL_H5)
    assert mesh.n_nodes == 3008
    assert np.all(np.diff(mesh.node_ids) > 0)
    quads = mesh.elements["CQUAD4"]
    assert quads.conn.shape == (3000, 4)
    assert set(np.unique(quads.pids)) == {1, 2, 3, 4}
    assert mesh.elements["CBUSH"].conn.shape == (44, 2)
    assert mesh.elements["RBE2"].count == 40
    assert "CONM2" not in mesh.elements
    # the first CQUAD4 uses grids 1, 2, 31, 30 (looked up by index)
    assert list(mesh.node_ids[quads.conn[0]]) == [1, 2, 31, 30]
    assert len(mesh.constrained) == 40
    assert set(mesh.constrained_dofs) == {"123456"}
    assert mesh.skipped == {}


def test_global_loads_model_has_conm2() -> None:
    mesh = read_mesh(GLOBAL_H5)
    conm2 = mesh.elements["CONM2"]
    assert list(conm2.eids) == [6, 9, 12, 16]
    assert list(mesh.node_ids[conm2.conn[:, 0]]) == [72, 75, 78, 81]
    assert "CQUAD4" not in mesh.elements
    assert mesh.size == pytest.approx(np.hypot(0.6, 3.7))


def test_rbe2_legs_point_from_independent_to_dependent_grid() -> None:
    mesh = read_mesh(MODAL_H5)
    rbe2 = mesh.elements["RBE2"]
    first = rbe2.conn[rbe2.eids == 3001]
    assert len(first) == 1
    assert mesh.node_ids[first[0, 0]] == 16


def test_modes_with_frequency() -> None:
    cases = list_results(MODAL_H5)
    assert [c.mode for c in cases] == list(range(1, 11))
    assert all(c.kind == "eigenvector" for c in cases)
    assert cases[0].frequency == pytest.approx(25.711863)
    assert cases[0].label == "Mode 1 - 25.71 Hz"


def test_eigenvector_field() -> None:
    mesh = read_mesh(MODAL_H5)
    case = list_results(MODAL_H5)[0]
    field = read_field(MODAL_H5, mesh, case)
    assert field.translations.shape == (3008, 3)
    assert field.max_magnitude() > 0


def test_static_subcases() -> None:
    for path in (GLOBAL_H5, LOCAL_H5):
        cases = list_results(path)
        assert cases and all(c.kind == "displacement" for c in cases)
        mesh = read_mesh(path)
        field = read_field(path, mesh, cases[0])
        assert field.translations.shape == (mesh.n_nodes, 3)
        # local_loads.h5 (fake data) has zero displacements; global_loads.h5 has some
        assert (field.max_magnitude() > 0) == (path == GLOBAL_H5)
        assert cases[0].label == f"Subcase {cases[0].subcase}"


# --- special cases with a small generated file --------------------------------------------

_GRID = np.dtype([("ID", "<i8"), ("CP", "<i8"), ("X", "<f8", (3,)), ("CD", "<i8"), ("PS", "<i8")])
_SPC = np.dtype([("SID", "<i8"), ("G", "<i8"), ("C", "<i8"), ("D", "<f8")])
_CTRIA3 = np.dtype([("EID", "<i8"), ("PID", "<i8"), ("G", "<i8", (3,))])


def _write(path: Path, grids: list[tuple[int, int, tuple[float, ...], int, int]]) -> Path:
    with h5py.File(path, "w") as h5:
        h5["NASTRAN/INPUT/NODE/GRID"] = np.array(grids, dtype=_GRID)
        h5["NASTRAN/INPUT/CONSTRAINT/SPC"] = np.array([(1, 2, 3, 0.0)], dtype=_SPC)
        h5["NASTRAN/INPUT/ELEMENT/CTRIA3"] = np.array([(1, 1, (1, 2, 3))], dtype=_CTRIA3)
    return path


def test_ps_and_spc_merge_and_other_elements_are_skipped(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "small.h5",
        [(3, 0, (0, 1, 0), 0, 0), (1, 0, (0, 0, 0), 0, 0), (2, 0, (1, 0, 0), 0, 12)],
    )
    mesh = read_mesh(path)
    assert list(mesh.node_ids) == [1, 2, 3]  # sorted, coordinates follow
    assert list(mesh.xyz[2]) == [0, 1, 0]
    assert list(mesh.node_ids[mesh.constrained]) == [2]
    assert mesh.constrained_dofs == ("123",)  # PS 12 + SPC 3
    assert mesh.skipped == {"CTRIA3": 1}
    assert mesh.elements == {}
    assert list_results(path) == []


def test_grid_outside_basic_system_stops(tmp_path: Path) -> None:
    path = _write(tmp_path / "cyl.h5", [(1, 0, (0, 0, 0), 0, 0), (1001, 5, (1, 0, 0), 0, 0)])
    with pytest.raises(MeshError, match="grid 1001 uses coordinate system 5"):
        read_mesh(path)


def test_file_without_grids(tmp_path: Path) -> None:
    path = tmp_path / "empty.h5"
    with h5py.File(path, "w"):
        pass
    with pytest.raises(MeshError, match="no grids"):
        read_mesh(path)


# --- spec 00 §6.1 rule 7: the tool package does not load the pipeline ---------------------


def test_femview_imports_nothing_from_the_pipeline() -> None:
    code = (
        "import sys, apb.femview\n"
        "bad = sorted(m for m in sys.modules if m.split('.')[:2] in "
        "(['apb','engine'], ['apb','blocks'], ['apb','gui']))\n"
        "heavy = [m for m in ('pyvista', 'vtk', 'matplotlib', 'nicegui') if m in sys.modules]\n"
        "print(bad, heavy); sys.exit(1 if bad or heavy else 0)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
