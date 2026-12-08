"""Running a source folder's app with its MCU emulator, in a test.

An MCU emulator is a Python program that takes the microcontroller's place
at the other end of the screen's serial line (nxwright/mcu/). In the
simulator, the app and the emulator are two programs joined by a connection,
and both run in real time.

run_with_emulator runs the two in the test's own process, for a number of
seconds of the simulation's time (simulation.py), with the emulator's line
joined to the app directly. When the emulator waits in a read or a `sleep`,
that time passes without a real wait. A test can therefore run the app for
minutes of the simulation's time in a moment, and the run goes the same way
every time.

This works for an emulator that does all its waiting through the line. One
that calls time.sleep waits for real, and the simulation's time stands still
meanwhile.

The test cannot act during the run. To press a component or look at the app
while an emulator runs, a test uses AppSimulation (app_simulation.py), whose
emulator has the same kind of line (app_line.py).
"""
import sys
from pathlib import Path
from unittest import mock

from nxwright import NxwrightError, mcu
from nxwright.testing.app_line import MOST_CALLS_WITHOUT_WAITING as _MOST_CALLS_WITHOUT_WAITING
from nxwright.testing.app_line import AppLine, FixedTime
from nxwright.testing.simulation import Simulation


def run_with_emulator(source_folder, main, seconds: float) -> "EmulatorRun":
    """Runs the app of the source folder `source_folder` with an MCU emulator
    for `seconds` seconds of the simulation's time, and returns what
    happened, as an EmulatorRun.

    `main` is the function that runs the emulator, and is called with no
    arguments. While `main` runs:
      - mcu.open returns a line joined to the app, whatever it is given. The
        app has started by then, and what it sent when it started waits in
        the line.
      - sys.argv has the program's name alone, so that an emulator that
        reads a port number from the command line finds none.

    Only a read that waits and a `sleep` let the simulation's time pass. An
    emulator that goes on using the line without either, such as a loop that
    polls `in_waiting`, would never end, so the line stops it with
    NxwrightError after _MOST_CALLS_WITHOUT_WAITING uses of the line in a
    row.

    Once `seconds` have passed, the line closes, the same as when a
    simulation ends. The emulator's next `sleep` or write then raises
    mcu.LineClosed, and so does its next read once no byte is left to return.
    A LineClosed that `main` does not catch ends the emulator, and does not
    reach the test. If `main` returns before the time is over, the app runs
    on alone for the rest of the time.

    Raises NxwrightError if the app does not build, or its start fails."""
    # The line is closed once `seconds` of the simulation's time have passed.
    time = FixedTime(lambda milliseconds: line.simulation.advance(milliseconds), seconds)
    line = AppLine(time, lambda data: line.simulation.serial_received(data))
    line.simulation = Simulation(Path(source_folder), sending=line.screen_sent)
    with mock.patch.object(mcu, "open", lambda listen=None: line), \
            mock.patch.object(sys, "argv", sys.argv[:1]):
        try:
            main()
        except mcu.LineClosed:
            pass
    # What is left of the run's time passes without the emulator, even if
    # the emulator closed its line.
    time.pass_time(time.left)
    return EmulatorRun(line)


class EmulatorRun:
    """What happened while an app ran with its MCU emulator
    (run_with_emulator):
      - `received`: the bytes the screen received from the emulator;
      - `sent`: the bytes the screen sent;
      - `page`: the name of the page shown at the end;
      - `value(name)`: a value at the end."""

    def __init__(self, line: AppLine):
        self._simulation = line.simulation
        self.received = bytes(line.received)
        self.sent = bytes(line.sent)

    @property
    def page(self) -> str:
        return self._simulation.page

    def value(self, name: str):
        """Returns the value of `name` at the end of the run. `name` is
        written the way the code of the page shown writes it, such as
        `t0.txt`, `settings.limit.val` for a component of another page, or
        the name of a variable of program.nx. Raises NxwrightError if the app
        has no such value."""
        values = self._simulation.values()
        if name not in values:
            raise NxwrightError("the app has no value named %s on the page %s"
                                % (name, self._simulation.page))
        return values[name]
