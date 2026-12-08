"""A headless simulation: the app of a source folder running in the MCP
server's own process, without VS Code.

It runs the app with an AppSimulation, the class that a test uses
(testing/app_simulation.py), and gives the actions and the looks the names
and the units of an agent's tools. For example, a press is at a place, and
a wait is in milliseconds. The simulation's time moves only when a tool
lets it: a wait of 500 ms runs, at once, whatever falls due in the next
500 ms of the app's time. Its SD cards are kept in memory. Its pinyin
table, for Chinese input, is the installed Nextion Editor's when one is
found, the same default as a simulation in VS Code.

An error in the app's code, such as a division by zero, raises
AppCodeError, an NxwrightError whose message gives the file, the line, and
the event where the code stopped. The simulation stays as the error left
it, and goes on with the next action.
"""
from pathlib import Path

from nxwright import NxwrightError
from nxwright.mcp_server.simulations import DrivenSimulation
from nxwright.testing.app_simulation import AppSimulation
from nxwright.testing.pinyin_table import installed_pinyin_table, read_pinyin_table


class HeadlessSimulation(DrivenSimulation):
    """The app of `source_folder`, started from program.nx, or on `page`
    without running program.nx. Raises NxwrightError when the app does not
    build, as the simulator in VS Code refuses it."""

    where = "headless"

    def __init__(self, source_folder: Path, page: str = None):
        super().__init__(Path(source_folder).resolve())
        self._app = AppSimulation(self.source_folder, page, pinyin_table=_pinyin_table())

    # Actions.

    def press(self, x: int, y: int):
        self._app.press_at(x, y)

    def move(self, x: int, y: int):
        self._app.move(x, y)

    def release(self):
        self._app.release()

    def wait(self, milliseconds: int):
        self._app.wait(milliseconds / 1000)

    def send(self, instruction: str):
        self._app.send(instruction)

    def set_input(self, pin: int, level: int):
        self._app.set_input(pin, level)

    def set_inputs(self, levels: dict):
        self._app.set_inputs(levels)

    def start_again(self):
        self._app.start_again()

    def start_generator(self, settings: dict) -> int:
        return self._app.start_generator(settings)

    def stop_generator(self, number: int):
        self._app.stop_generator(number)

    def stop(self):
        self._app = None

    # Looks.

    def screen(self, picture: bool = True) -> dict:
        return self._app.screen(picture)

    def components(self) -> list:
        return self._app.components()

    def values(self, names: list = None) -> dict:
        return self._app.values(names)

    def generators(self) -> list:
        return self._app.generators()

    def log(self, after: int = 0) -> list:
        return self._app.log(after)


def _pinyin_table():
    """The installed Nextion Editor's pinyin table, or None. One that cannot
    be read leaves the simulation without a table: the app still runs, and
    its log says so at its first pinyin command."""
    installed = installed_pinyin_table()
    if installed is None:
        return None
    try:
        return read_pinyin_table(installed)
    except NxwrightError:
        return None
