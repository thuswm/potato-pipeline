"""FE view: read an FE model with its results and draw images of it (spec 14).

A separable tool package (spec 00 §6.1): it imports nothing from ``apb.engine``,
``apb.blocks`` or ``apb.gui`` and exchanges plain data (NumPy arrays, paths, PNG bytes).
PyVista/VTK (the optional part ``[fem]``) is imported only by the rendering module, which
runs in a child process (spec 14 §3.8).
"""

from apb.femview.mesh import Elements, Mesh, MeshError, NodalField, ResultCase
from apb.femview.nastran_h5 import (
    cached_mesh,
    cached_results,
    largest_mass_mode,
    list_results,
    read_field,
    read_mesh,
)

__all__ = [
    "Elements",
    "Mesh",
    "MeshError",
    "NodalField",
    "ResultCase",
    "cached_mesh",
    "cached_results",
    "largest_mass_mode",
    "list_results",
    "read_field",
    "read_mesh",
]
