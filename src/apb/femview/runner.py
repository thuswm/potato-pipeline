"""Start the render child process and turn its result into an image or a clear error.

VTK crashes the whole process where OpenGL is missing (spec 14 §3.4), so images are only
ever drawn in a child process (:mod:`apb.femview.render_job`, spec 14 §3.8). This module
does not import PyVista.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from apb.femview.contour import have_mess, no_mess_message
from apb.femview.install import have_fem, no_fem_message
from apb.femview.render_job import EXIT_INPUT, EXIT_NO_FEM, EXIT_OK, Job, JobResult

#: Time limit for one image in seconds (spec 14 open question 7: fixed for now).
TIME_LIMIT_S = 120.0

#: Shown after a crash; ``{code}`` is the exit code.
CRASH_MESSAGE = (
    "The FE view could not be drawn: no usable OpenGL on this computer (exit {code}). "
    "See README: FE view without a graphics card."
)


class RenderError(Exception):
    """The image could not be drawn.

    Attributes:
        log: Everything the child process wrote to stderr (for the block log).
    """

    def __init__(self, message: str, log: str = "") -> None:
        super().__init__(message)
        self.log = log


@dataclass(frozen=True)
class Rendered:
    """A drawn image.

    Attributes:
        png: The image file.
        result: What was drawn.
        log: What the child wrote to stderr (usually empty).
    """

    png: Path
    result: JobResult
    log: str


def render_in_child(job: Job, folder: Path, time_limit: float = TIME_LIMIT_S) -> Rendered:
    """Draw the job's image in a child process.

    ``job.png`` and ``job.result`` relative paths are taken inside ``folder``; the job file
    is written there as ``job.json``.

    Args:
        job: What to draw.
        folder: Work folder of the child (created if missing).
        time_limit: Seconds before the child is ended.

    Returns:
        The image and what was drawn.

    Raises:
        RenderError: With a message for the user (missing ``[fem]``, input error, crash,
            time limit).
    """
    if not have_fem():
        raise RenderError(no_fem_message())
    if job.contour is not None and not have_mess():
        raise RenderError(no_mess_message())
    folder.mkdir(parents=True, exist_ok=True)
    png = _inside(folder, job.png)
    result_file = _inside(folder, job.result)
    for old in (png, result_file):
        old.unlink(missing_ok=True)  # never mistake an old image for a new one
    job = job.model_copy(update={"png": str(png), "result": str(result_file)})
    job_file = folder / "job.json"
    job_file.write_text(job.model_dump_json(by_alias=True, indent=2), encoding="utf-8")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-m", "apb.femview.render_job", str(job_file)],
            cwd=folder,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=time_limit,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        log = _text(exc.stderr)
        raise RenderError(
            f"The FE view took longer than {time_limit:g} s and was stopped.", log
        ) from exc
    log = proc.stderr.strip()
    last = log.splitlines()[-1] if log else ""
    code = proc.returncode
    if code == EXIT_OK and png.exists() and result_file.exists():
        result = JobResult.model_validate_json(result_file.read_text(encoding="utf-8"))
        return Rendered(png, result, log)
    if code == EXIT_INPUT:
        raise RenderError(last or "The FE view job was not valid.", log)
    if code == EXIT_NO_FEM:
        raise RenderError(last or no_fem_message(), log)
    if code == 1 and "Traceback" in log:  # an unexpected Python error, not a crash
        raise RenderError(f"The FE view failed: {last}", log)
    raise RenderError(CRASH_MESSAGE.format(code=_code_text(code)), log)


def _inside(folder: Path, name: str) -> Path:
    path = Path(name)
    return path if path.is_absolute() else folder / path


def _text(data: str | bytes | None) -> str:
    if data is None:
        return ""
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else data


def _code_text(code: int) -> str:
    """Exit code as the user may know it: Windows status codes in hex."""
    if code > 0xFFFF:  # e.g. 3221225477 = 0xC0000005, access violation
        return f"0x{code:08X}"
    return str(code)
