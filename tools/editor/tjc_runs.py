"""Running the Editor tool's commands on a dedicated TJC Editor, for the
scripts that read facts off the TJC Editor's files (stamp_numbers.py and
x_series.py). The scripts run with nxwright's own Python, and run editor.py
with the tool's Python, which has pywinauto."""
import os
from pathlib import Path
import subprocess

from tools.editor.editor_brands import EDITOR_PROGRAM, TJC_EDITOR, installed_program

NXWRIGHT_FOLDER = Path(__file__).resolve().parents[2]
TOOL_PYTHON = Path(__file__).resolve().parent / "build" / "venv" / "Scripts" / "python.exe"
EDITOR_SCRIPT = Path(__file__).resolve().parent / "editor.py"


class Stopped(Exception):
    """Raised when a step of a script fails. The message gives the step and the
    reason."""


def tjc_environment(editor_name: str) -> dict:
    """Returns the environment in which the Editor tool drives the installed
    TJC Editor, as the dedicated TJC Editor named `editor_name`. Raises Stopped
    when the TJC Editor is not installed."""
    program = installed_program(TJC_EDITOR)
    if program is None:
        raise Stopped("the TJC Editor is not installed")
    return dict(os.environ, **{EDITOR_PROGRAM: str(program), "NXWRIGHT_EDITOR_NAME": editor_name})


def run_tool(environment: dict, *command: str, check: bool = True) -> str:
    """Runs the Editor tool's `command` with the tool's Python, in
    `environment`, and returns what the command printed. Raises Stopped if
    the tool's Python is missing, or if `check` is true and the command
    fails."""
    if not TOOL_PYTHON.is_file():
        raise Stopped("the Editor tool's Python is missing: %s. Run tools/editor/bootstrap.py "
                      "to set it up." % TOOL_PYTHON)
    done = subprocess.run([str(TOOL_PYTHON), str(EDITOR_SCRIPT), *command], cwd=NXWRIGHT_FOLDER,
                          env=environment, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    if check and done.returncode != 0:
        raise Stopped("editor.py %s: %s" % (command[0], (done.stderr or done.stdout).strip()))
    return done.stdout
