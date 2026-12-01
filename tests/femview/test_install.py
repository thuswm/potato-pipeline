"""The missing-[fem] message and its install command (spec 14 §3.12)."""

from __future__ import annotations

import importlib.metadata
import sys

import pytest

from apb.femview import install


def test_requirement_comes_from_the_package_metadata() -> None:
    requirement = install.fem_requirement()
    assert requirement.startswith("pyvista>=")
    assert " " not in requirement


def test_requirement_falls_back_to_plain_pyvista(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(name: str) -> list[str]:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "requires", missing)
    assert install.fem_requirement() == "pyvista"


def test_command_names_this_python_quoted() -> None:
    command = install.install_command()
    assert command == f'"{sys.executable}" -m pip install "{install.fem_requirement()}"'
    assert install.install_command(r"C:\my tools\.venv\Scripts\python.exe").startswith(
        r'"C:\my tools\.venv\Scripts\python.exe" -m pip install "pyvista'
    )


def test_message_says_what_and_how() -> None:
    message = install.no_fem_message()
    assert "[fem]" in message
    assert "restart the tool" in message
    assert message.endswith(install.install_command())
    assert "analysis-pipeline-builder[fem]" not in message  # not on PyPI


def test_switch_hides_pyvista(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(install.TEST_NO_FEM, "1")
    assert not install.have_fem()
