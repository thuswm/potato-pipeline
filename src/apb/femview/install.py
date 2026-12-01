"""Whether the optional part ``[fem]`` is installed, and how to add it (spec 14 §3.12).

The install command names the Python running the tool by its full path, so it works from
any folder, without an activated environment, and installs into the right environment.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import sys

#: Distribution name of the tool (``pyproject.toml``).
DISTRIBUTION = "analysis-pipeline-builder"

#: Test switch: when set, PyVista counts as missing (browser tests of the notice).
TEST_NO_FEM = "APB_TEST_NO_FEM"


def have_fem() -> bool:
    """True when PyVista (the optional part ``[fem]``) is installed."""
    if os.environ.get(TEST_NO_FEM):
        return False
    return importlib.util.find_spec("pyvista") is not None


def fem_requirement() -> str:
    """The PyVista requirement of ``[fem]`` from the package metadata, e.g. ``pyvista>=0.49.3``.

    Returns:
        The requirement without spaces, or plain ``pyvista`` when the metadata cannot be read.
    """
    try:
        requirements = importlib.metadata.requires(DISTRIBUTION) or []
    except importlib.metadata.PackageNotFoundError:
        return "pyvista"
    for requirement in requirements:
        spec, _, marker = requirement.partition(";")
        spec = spec.replace(" ", "")
        if "extra" in marker and "fem" in marker and spec.lower().startswith("pyvista"):
            return spec
    return "pyvista"


def install_command(python: str | None = None) -> str:
    r"""The command that adds ``[fem]`` to the environment of ``python``.

    Args:
        python: The Python executable (default: the one running this code).

    Returns:
        E.g. ``"C:\work\.venv\Scripts\python.exe" -m pip install "pyvista>=0.49.3"``.
    """
    return f'"{python or sys.executable}" -m pip install "{fem_requirement()}"'


def no_fem_message(python: str | None = None) -> str:
    """The text shown when ``[fem]`` is missing (block error, panel hint, notice).

    Args:
        python: The Python executable named in the command (default: this one).
    """
    return (
        "The FE view needs the optional part [fem] (PyVista/VTK, about 800 MB), which is "
        "not installed. Install it with this command, then restart the tool: "
        + install_command(python)
    )
