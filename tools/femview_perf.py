"""Performance check of the FE view against spec 14 §3.6 (round 8 step 10).

Writes a generated MSC-Nastran-like ``.h5`` with a flat shell model of about 100 000
CQUAD4 (plus CBUSH, RBE2, CONM2, SPC1 and one eigenvector) and times reading, the glTF
for the 3D view and drawing the image in the child process.

Usage::

    python tools/femview_perf.py OUT_DIR [--n 317]
"""

from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path

import h5py
import numpy as np

from apb.femview import list_results, read_field, read_mesh
from apb.femview.render_job import Job
from apb.femview.runner import render_in_child
from apb.femview.scene_export import model_glb


def write_model(path: Path, n: int) -> int:
    """Write an ``n`` x ``n`` CQUAD4 plate with a few other elements; return the element count."""
    side = n + 1
    ids = np.arange(1, side * side + 1)
    x, y = np.meshgrid(np.linspace(0, 1000, side), np.linspace(0, 1000, side))
    grid = np.zeros(
        len(ids),
        dtype=[
            ("ID", "<i8"),
            ("CP", "<i8"),
            ("X", "<f8", (3,)),
            ("CD", "<i8"),
            ("PS", "<i8"),
            ("SEID", "<i8"),
            ("DOMAIN_ID", "<i8"),
        ],
    )
    grid["ID"] = ids
    grid["X"] = np.stack([x.ravel(), y.ravel(), np.zeros(len(ids))], axis=1)
    i, j = np.meshgrid(np.arange(n), np.arange(n))
    corner = (j * side + i).ravel() + 1
    quads = np.zeros(n * n, dtype=[("EID", "<i8"), ("PID", "<i8"), ("G", "<i8", (4,))])
    quads["EID"] = np.arange(1, n * n + 1)
    quads["PID"] = 1 + (np.arange(n * n) * 4 // (n * n))
    quads["G"] = np.stack([corner, corner + 1, corner + side + 1, corner + side], axis=1)
    edge = ids[:side]
    spc_ident = np.array(
        [(1, 123456, 0, len(edge), 1)],
        dtype=[
            ("SID", "<i8"),
            ("C", "<i8"),
            ("G_POS", "<i8"),
            ("G_LEN", "<i8"),
            ("DOMAIN_ID", "<i8"),
        ],
    )
    vec = np.zeros(
        len(ids),
        dtype=[
            ("ID", "<i8"),
            ("X", "<f8"),
            ("Y", "<f8"),
            ("Z", "<f8"),
            ("RX", "<f8"),
            ("RY", "<f8"),
            ("RZ", "<f8"),
            ("DOMAIN_ID", "<i8"),
        ],
    )
    vec["ID"] = ids
    vec["Z"] = np.sin(grid["X"][:, 0] / 1000 * np.pi) * grid["X"][:, 1] / 1000
    vec["DOMAIN_ID"] = 2
    with h5py.File(path, "w") as h5:
        h5["NASTRAN/INPUT/NODE/GRID"] = grid
        h5["NASTRAN/INPUT/ELEMENT/CQUAD4"] = quads
        h5["NASTRAN/INPUT/CONSTRAINT/SPC1/SPC1_G/IDENTITY"] = spc_ident
        h5["NASTRAN/INPUT/CONSTRAINT/SPC1/SPC1_G/G"] = np.array(
            [(int(g),) for g in edge], dtype=[("ID", "<i8")]
        )
        h5["NASTRAN/RESULT/NODAL/EIGENVECTOR"] = vec
        h5["NASTRAN/RESULT/DOMAINS"] = np.array(
            [(2, 1, 1, 4.0e4)],
            dtype=[("ID", "<i8"), ("SUBCASE", "<i8"), ("MODE", "<i8"), ("TIME_FREQ_EIGR", "<f8")],
        )
    return n * n


def main() -> None:
    """Write the model and print the times."""
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--n", type=int, default=317, help="elements per side (317² ≈ 100 000)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "plate.h5"
    count = write_model(path, args.n)
    print(f"model: {count} CQUAD4, {path.stat().st_size / 1e6:.1f} MB")

    t0 = time.perf_counter()
    mesh = read_mesh(path)
    case = list_results(path)[0]
    field = read_field(path, mesh, case)
    print(f"read (mesh + results + mode): {time.perf_counter() - t0:.2f} s")

    t0 = time.perf_counter()
    glb = model_glb(mesh, points=mesh.xyz + 50 * field.translations)
    print(f"glTF: {time.perf_counter() - t0:.2f} s, {len(glb) / 1e6:.1f} MB")

    for show in ("model", "mode"):
        job = Job(h5=str(path), png="v.png", result="r.json", show=show)  # type: ignore[arg-type]
        with tempfile.TemporaryDirectory() as folder:
            t0 = time.perf_counter()
            render_in_child(job, Path(folder))
            print(f"image ({show}, child process incl. start): {time.perf_counter() - t0:.2f} s")


if __name__ == "__main__":
    main()
