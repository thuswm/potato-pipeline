"""The optional part [fem]: PyVista renders off-screen in this environment (spec 14 §3.10).

This checks the test set-up itself (plain VTK with a graphics card, or ``vtk-osmesa`` in CI);
the FE view tests proper follow in ``apb.femview``'s own test modules.
"""

from __future__ import annotations

import pytest


@pytest.mark.fem
def test_pyvista_renders_off_screen() -> None:
    import numpy as np
    import pyvista as pv

    plotter = pv.Plotter(off_screen=True, window_size=(200, 100))
    plotter.set_background("white")
    plotter.add_mesh(pv.Plane(), color="red")
    image = plotter.screenshot(return_img=True)
    plotter.close()
    assert image.shape[:2] == (100, 200)
    assert len(np.unique(image.reshape(-1, image.shape[-1]), axis=0)) > 1
