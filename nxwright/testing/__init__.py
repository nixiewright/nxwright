"""Testing a screen's code on a PC, without the screen.

  - SourceFolderRunner: compiles a source folder's pages and runs their events,
    or runs code against its libraries.
  - EditorMachine: runs Editor code, as the screen would. RefusedCode, and
    UnreadableLine, a kind of it, stop a run that meets code nxwright
    refuses, or a line it cannot read; ValueNotGiven, one whose code reads
    a value the run was not given.
  - AppSimulation: the whole app of a source folder, running for a test,
    which touches it, lets its time pass, looks at it, and plays the MCU or
    runs the project's MCU emulator beside it. AppCodeError is an error in
    the app's own code, with the place it stopped at. The app runs on a
    simulated clock, or on the computer's (real_time.py).
  - run_with_emulator: runs a source folder's app with its MCU emulator for
    a set time, on the simulation's clock, and returns what happened, as an
    EmulatorRun.
  - ComparedArea and GoldenComparison: for AppSimulation.compare_screen,
    which compares the screen with a golden picture (golden_pictures.py). A
    ComparedArea sets limits on a part of the screen, and a GoldenComparison
    is the result.
  - simulation.py: runs a source folder's app as the screen does: program.nx,
    pages and their changes, presses, timers, and the simulation's time,
    for the simulator and the MCP server. It is internal: this package does
    not export it, and its interface may change.
  - recording.py: records a run, step by step, for the debugger.

`nxwright test <folder>` runs a folder of unittest tests written with the
classes this package exports.
"""
from nxwright.testing.app_simulation import AppCodeError, AppSimulation
from nxwright.testing.editor_machine import (EditorMachine, RefusedCode, UnreadableLine,
                                             ValueNotGiven)
from nxwright.testing.emulator_run import EmulatorRun, run_with_emulator
from nxwright.testing.golden_pictures import ComparedArea, GoldenComparison
from nxwright.testing.source_runner import SourceFolderRunner

__all__ = ["AppCodeError", "AppSimulation", "ComparedArea", "EditorMachine", "EmulatorRun",
           "GoldenComparison", "RefusedCode", "SourceFolderRunner", "UnreadableLine",
           "ValueNotGiven", "run_with_emulator"]
