"""The whole app of a source folder, running for a test (AppSimulation).

The app runs in the test's own process, on a simulated clock
(simulation.py). Its time passes only when the test lets it, in `wait` or
in a read of the serial line that waits, so minutes of the app's time take
a moment, and a test goes the same way every time.

    app = AppSimulation("app")
    with app.emulator(emulator.main):
        app.wait(5)
        app.tap("save")
        app.wait(5)
        assert app.value("outdoor.val") == 1250
        assert app.page == "home"

A test touches the screen, lets time pass, and looks at the app. It can also
be the MCU, in two ways. A test that plays the MCU itself reads and writes
`line`, the screen's serial line. Or `emulator` runs the project's MCU
emulator beside the test, for the length of a `with` block (nxwright/mcu/).

The emulator runs on a thread of its own, and only one of the test and the
emulator runs at a time. While the test is inside `wait`, the emulator runs
for that much of the app's time. While the test acts or looks, the emulator
stands still inside one of its own waits. One run of the emulator lasts for
the whole block, so the emulator keeps what it knows from one of the test's
actions to the next, the same way a real MCU does.

An error in the app's own code, such as a division by zero or a loop that
does not end, is an AppCodeError. The call that ran the code fails with it,
and the app stands still where the error happened, with the rest of that
event not run. The test's next action lets the app go on.

With `real_time`, the app follows the computer's clock instead, on a thread
of its own (real_time.py). The calls are the same, and a test that does all
its waiting through the app runs on either clock. A test on the computer's
clock no longer goes the same way every time.

AppSimulation has the test's calls. It leaves what differs between the two
clocks to the object that runs the app: a _SimulatedClockApp, in this
module, or a RealTimeApp. Both objects have the same members. `act` runs a
function that can run the app's code, and `look` runs one that only reads
the app. The others are `wait`, `line`, `emulator`, `sent`, `received`,
`mcu_address`, and `close`.
"""
from contextlib import contextmanager
from pathlib import Path
import sys
import threading
from unittest import mock

from nxwright import NxwrightError, mcu
from nxwright.drawing.screen_pictures import ScreenPictures
from nxwright.testing import golden_pictures, looks
from nxwright.testing.app_line import AppLine
from nxwright.testing.editor_machine import RefusedCode, ValueNotGiven, code_place
from nxwright.testing.gpio_pins import checked_level
from nxwright.testing.preview import Previews
from nxwright.testing.signal_generators import generator_settings
from nxwright.testing.simulation import Simulation, checked_points

# How much of the app's time a read of `line` without a time limit lets
# pass before it fails, in milliseconds.
MOST_LINE_WAIT = 600_000
# How long the end of an `emulator` block waits for the emulator to end, in
# seconds of real time, once its line is closed.
EMULATOR_END_WAIT = 10


class AppCodeError(NxwrightError):
    """An error in the app's own code that nxwright cannot carry on from,
    such as a division by zero or a loop that does not end.
      - `kind`: the name of the error's type, such as "ZeroDivisionError",
        or "RefusedCode" for code that nxwright itself stops;
      - `file` and `line`: where the code stopped, as a path within the
        source folder and a line counted from 1. Both are None for a line
        that has no place in the folder;
      - `event`: the event or the function that contains the line, such as
        "tick.timer";
      - `time`: the app's time when it happened, in seconds.
    The message starts with the place and the event."""

    def __init__(self, reason: str = "", kind: str = None, time: float = None):
        super().__init__(reason)
        self.kind = kind
        self.time = time

    @classmethod
    def of(cls, error: Exception, time: float) -> "AppCodeError":
        """Returns the AppCodeError for `error`, which the app's code
        raised at the app's time `time`, in seconds."""
        if isinstance(error, NxwrightError):
            reason = error.reason
        else:
            # A division by zero, for one, comes with no message of its own.
            said = ": %s" % error if str(error) else ""
            reason = "the app's code stopped with an error: %s%s" % (type(error).__name__, said)
        found = cls(reason, type(error).__name__, time)
        place = code_place(error)
        if place is not None:
            found.at_place(place.file, place.line, place.owner)
        return found

    @property
    def event(self):
        return self.owner


def error_for_the_test(error: Exception, time: float) -> Exception:
    """Returns what a test's call raises for `error`, which was raised
    while the app ran, at the app's time `time`, in seconds. An error of the
    app's code becomes an AppCodeError, with the place it stopped at.
    nxwright's other errors, such as the one for a pin that does not exist,
    are returned as they are."""
    if isinstance(error, AppCodeError):
        return error
    if isinstance(error, NxwrightError) and not isinstance(error, (RefusedCode, ValueNotGiven)):
        return error
    return AppCodeError.of(error, time)


def emulator_not_ended() -> NxwrightError:
    """Returns the error for an emulator that still runs EMULATOR_END_WAIT
    seconds after its line closed."""
    return NxwrightError(
        "the emulator has not ended %d seconds after its line closed. Please make it "
        "return once a read or a write raises mcu.LineClosed." % EMULATOR_END_WAIT)


@contextmanager
def as_the_mcu(line):
    """Within the `with` block, mcu.open returns `line`, whatever it is
    given, and sys.argv has the program's name alone, so that an emulator's
    own function runs unchanged."""
    with mock.patch.object(mcu, "open", lambda listen=None: line), \
            mock.patch.object(sys, "argv", sys.argv[:1]):
        yield


class AppSimulation:
    """The app of the source folder `source_folder`, started from
    program.nx, or on the page `page` without running program.nx.

    `line` is the screen's serial line, with the members of the line that
    mcu.open returns. A read that waits, and the line's `sleep`, let the
    app's time pass. `sent` is every byte the screen sent since the app
    started, and `received` every byte it received.

    `pinyin_table` is the table that Chinese input reads
    (pinyin_table.py). Without one the app still runs, and logs that the
    table is missing at its first pinyin command.

    With `real_time`, the app follows the computer's clock, and runs at the
    same time as the test (the module's docstring). Call `close` when the
    test is done with it, or use the AppSimulation in a `with` block.

    On real time, the screen's serial line can also go to a program over
    TCP, in place of `line` and `emulator`, which then raise NxwrightError:
      - `mcu_listen` is a port number of this computer, on which the app
        listens for the MCU's program, or 0 for a port that the system
        picks. The program can leave and connect again.
      - `mcu_connect` is the address of an MCU's program that listens,
        written as host:port.
    `mcu_address` is then the port's address, written as host:port, and
    None without such a port.

    Raises NxwrightError if the app does not build, or if the MCU's port
    cannot open, and AppCodeError if the app's start meets an error in its
    code. Raises ValueError for an MCU's port without `real_time`, and for
    both kinds of port at once."""

    def __init__(self, source_folder, page: str = None, *, pinyin_table=None,
                 real_time: bool = False, mcu_listen: int = None, mcu_connect: str = None):
        self.source_folder = Path(source_folder).resolve()
        # The pictures keep what a page without a background is drawn
        # over, the same as the simulator's panel. For that, each page is
        # passed to them just before the app leaves it (_show_pictures).
        self._previews = Previews()
        self._pictures = ScreenPictures()
        if mcu_listen is not None and mcu_connect is not None:
            raise ValueError("give mcu_listen or mcu_connect, not both")
        if real_time:
            # Imported here, because the app on real time loads the
            # debugger's loop and the serial ports, which no test on the
            # simulated clock needs.
            from nxwright.testing.real_time import RealTimeApp
            self._app = RealTimeApp(self.source_folder, page, pinyin_table, self._show_pictures,
                                    mcu_listen, mcu_connect)
        elif mcu_listen is not None or mcu_connect is not None:
            raise ValueError("an MCU port requires real_time")
        else:
            self._app = _SimulatedClockApp(self.source_folder, page, pinyin_table,
                                           self._show_pictures)

    def close(self):
        """Ends the app. On the simulated clock, there is nothing to
        end. On real time, the app's thread stops, and the MCU's port
        closes."""
        self._app.close()

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.close()

    # Touches.

    def press(self, component):
        """Presses `component`, at the middle of its place, and holds it.
        `component` is a component of the page shown: its name as the page's
        code writes it, such as "save", or its mcu.ScreenObject. Raises
        NxwrightError, and changes nothing, for a component that the page
        shown does not have, that has no place on the screen, or that is
        hidden, and while the screen is pressed already."""
        def press(simulation):
            name, x, y = _touched(simulation, component)
            _check_touch(simulation, "press", x, y)
            simulation.press(name, x, y)
        self._app.act(press)

    def press_at(self, x: int, y: int):
        """Presses the screen at the page's pixel (x, y), and holds it. The
        press reaches the topmost component that shows there, or the page.
        Raises NxwrightError for a place off the page, and while the screen
        is pressed already."""
        def press(simulation):
            _check_touch(simulation, "press", x, y)
            simulation.press(simulation.component_at(x, y), x, y)
        self._app.act(press)

    def move(self, x: int, y: int):
        """Moves the touch that is held to the page's pixel (x, y). Raises
        NxwrightError while the screen is not pressed."""
        def move(simulation):
            _check_touch(simulation, "move", x, y)
            simulation.move(x, y)
        self._app.act(move)

    def release(self):
        """Ends the touch that is held. Without one, it does nothing."""
        self._app.act(lambda simulation: simulation.release())

    def tap(self, component):
        """Presses `component`, then releases it (press)."""
        self.press(component)
        self.release()

    # Time, and the world outside the screen.

    def wait(self, seconds: float):
        """Lets `seconds` seconds of the app's time pass: its timers run,
        and an emulator beside the test runs for that long. On real time,
        the call returns `seconds` seconds later. Raises ValueError if
        `seconds` is negative."""
        if seconds < 0:
            raise ValueError("a wait cannot be negative")
        self._app.wait(seconds)

    def send(self, instruction: str):
        """Runs `instruction` the way the screen runs one that arrives on
        its serial line, such as `page settings`. The log has what the
        screen answers."""
        self._app.act(lambda simulation: simulation.serial_input(instruction))

    def set_input(self, pin: int, level: int):
        """Sets the level, 0 or 1, at the GPIO pin `pin`, from 0 to 7."""
        checked_level(pin, level)
        self._app.act(lambda simulation: simulation.set_input(pin, level))

    def set_inputs(self, levels: dict):
        """Sets the levels at several GPIO pins at once, {pin: level}."""
        self._app.act(lambda simulation: simulation.set_inputs(levels))

    def start_generator(self, settings: dict) -> int:
        """Starts a signal generator with `settings`, in the form of a
        settings file (docs/simulator.md), and returns its number."""
        checked = generator_settings(settings, "settings")
        return self._app.look(lambda simulation: simulation.start_generator(checked))

    def stop_generator(self, number: int):
        """Stops the signal generator `number`."""
        self._app.look(lambda simulation: simulation.stop_generator(number))

    def fill_waveform(self, page: str, waveform: str, channel: int, points, *,
                      wait_for_page: bool = False, every_open: bool = False):
        """Sends `points` to channel `channel` of the waveform `waveform` on
        the page `page`, in one call, as `add` instructions from a device.

        If the page is not shown, the call raises NxwrightError, unless
        `wait_for_page` or `every_open` is true. With `wait_for_page`, the
        points then wait for the page to open, and are sent once its load
        events have run. With `every_open`, they are sent now if the page is shown,
        and again each time it opens. A fill that waits or repeats is kept
        when the app starts again, and a later call on the same channel
        replaces it.

        Raises NxwrightError, and changes nothing, if the app does not have
        `page`, `page` does not have `waveform`, or `waveform` does not have
        `channel`. Raises ValueError for a point that is not a whole number
        from 0 to 255."""
        points = checked_points(points)
        self._app.act(lambda simulation: simulation.fill_waveform(
            page, waveform, channel, points, wait_for_page=wait_for_page,
            every_open=every_open))

    def start_again(self):
        """Starts the app again, the way a reset of the screen does."""
        self._app.act(lambda simulation: simulation.start_again())

    def emulator(self, main):
        """Runs an MCU emulator beside the test, for the length of a `with`
        block. `main` is the function that runs the emulator, called with
        no arguments, the same one that run_with_emulator takes. While the
        block lasts:
          - mcu.open returns the app's line, whatever it is given, with the
            bytes that the screen sent and that nobody read yet;
          - sys.argv has the program's name alone;
          - the emulator runs while the test is inside `wait`, and stands
            still otherwise (the module's docstring). On real time, the
            emulator runs at the same time as the test.
        On the simulated clock, the emulator has run up to its first
        wait when the block starts. When the block ends, the line closes
        for the emulator, the same as when a simulation ends.

        An exception that the emulator raises, other than mcu.LineClosed,
        is raised in the test: from the `wait` during which it happened, or
        when the block ends. Raises NxwrightError if an emulator is running
        already, and if the emulator has not ended EMULATOR_END_WAIT
        seconds after its line closed."""
        return self._app.emulator(main)

    # Looks.

    @property
    def page(self):
        """The name of the page shown, or None before any page shows."""
        return self._app.look(lambda simulation: simulation.page)

    @property
    def line(self):
        return self._app.line

    @property
    def mcu_address(self):
        return self._app.mcu_address

    @property
    def sent(self) -> bytes:
        return self._app.sent

    @property
    def received(self) -> bytes:
        return self._app.received

    def value(self, name: str):
        """Returns the value of `name`, written the way the code of the
        page shown writes it, such as `t0.txt`, `settings.limit.val` for a
        component of another page, or the name of a variable of program.nx.
        Raises NxwrightError if the app has no such value."""
        def value(simulation):
            values = simulation.values()
            if name not in values:
                raise NxwrightError("the app has no value `%s` on the page `%s`"
                                    % (name, simulation.page))
            return values[name]
        return self._app.look(value)

    def values(self, names: list = None) -> dict:
        """Returns {name: value} for `names`, or for every name, as the code
        of the page shown writes them. A component's name alone, such as
        "t0", gives each of its attributes. Raises NxwrightError for a name
        that the code does not know."""
        return self._app.look(lambda simulation: looks.values(simulation, names))

    def components(self) -> list:
        """Returns the components of the page shown, the page first, each a
        dict of `name`, `type`, `x`, `y`, `w`, `h`, and `shown`."""
        return self._app.look(looks.components)

    def screen(self, picture: bool = True) -> dict:
        """Returns what the screen shows: "text", its text layout; "page",
        the name of the page shown; and, when `picture`, "png", the bytes of
        a PNG picture of it."""
        return self._app.look(lambda simulation: looks.screen(
            simulation, self._previews, self._pictures, picture))

    def compare_screen(self, golden,
                       max_level_difference: int = golden_pictures.DEFAULT_LEVEL_DIFFERENCE,
                       max_changed_pixels: int = golden_pictures.DEFAULT_CHANGED_PIXELS, areas=(),
                       differences=None, allow_missing_characters: bool = False,
                       allow_font_encoding_mismatch: bool = False,
                       allow_stand_in_fonts: bool = False, allow_missing_media: bool = False,
                       allow_undrawn_components: bool = False,
                       left_out: list = None) -> golden_pictures.GoldenComparison:
        """Compares the picture that `screen` gives with the golden picture
        at the path `golden`, and returns a GoldenComparison. A test checks
        it with assertTrue(comparison.passed, comparison.summary).

        On the whole picture, a pixel has changed when its red, green, or
        blue differs by more than `max_level_difference` levels, and at most
        `max_changed_pixels` pixels may change. Each ComparedArea of `areas`
        adds a condition of its own, on a component's box or on a
        rectangle. Every condition must be met. Each note of the drawing
        also fails the comparison, unless the flag for its kind allows it
        (golden_pictures.NOTE_FLAGS).

        `left_out` lists parts of the screen that the whole picture's
        condition does not count, each a component's name or ID, or a
        rectangle, (x, y, width, height). A ComparedArea still counts every
        pixel of its own box, left out or not.

        If the comparison fails and `differences` is given, the difference
        pictures are written into that folder. While the environment
        variable NXWRIGHT_UPDATE_GOLDENS is 1, the golden picture is first
        written from the screen (golden_pictures.compare_screen).

        Raises NxwrightError if no page shows yet, or for an area or a
        part left out that cannot be placed on the screen
        (golden_pictures.condition_of, golden_pictures.left_out_boxes)."""
        flags = {"allow_missing_characters": allow_missing_characters,
                 "allow_font_encoding_mismatch": allow_font_encoding_mismatch,
                 "allow_stand_in_fonts": allow_stand_in_fonts,
                 "allow_missing_media": allow_missing_media,
                 "allow_undrawn_components": allow_undrawn_components}
        allowed = frozenset(kind for kind, flag in golden_pictures.NOTE_FLAGS.items()
                            if flags[flag])
        image, notes, conditions = self._app.look(lambda simulation: self._compared_screen(
            simulation, max_level_difference, max_changed_pixels, areas, left_out))
        return golden_pictures.compare_screen(image, notes, conditions, golden, differences,
                                              allowed)

    def generators(self) -> list:
        """Returns the running signal generators, in the order they
        started, each a dict of its `number` and its `settings`."""
        return self._app.look(lambda simulation: [
            {"number": number, "settings": settings.json_form()}
            for number, settings in simulation.generators().items()])

    def log(self, after: int = 0) -> list:
        """Returns the log's lines after line number `after`. Each is a dict
        with three members: `number` is the line's number, counted from 1
        since the app started, `time` is the app's time in milliseconds, and
        `line` is the line's text."""
        return self._app.look(lambda simulation: looks.log(simulation, after))

    def _compared_screen(self, simulation: Simulation, max_level_difference: int,
                         max_changed_pixels: int, areas, left_out) -> tuple:
        """Returns (picture, notes, conditions) for compare_screen, of the
        screen that `simulation` shows: the picture as an RGB image, the
        notes of the drawings it is made of, and the conditions. The first
        condition is the whole picture's, which leaves out the parts in
        `left_out`, and one follows for each of `areas`. All three are read
        at once, so that they describe the same screen."""
        if simulation.page is None:
            raise NxwrightError("no page shows yet, so the screen cannot be compared")
        self._show_pictures(simulation)
        image = self._pictures.image()
        components = looks.components(simulation)
        boxes = golden_pictures.left_out_boxes(left_out, components, simulation.page, image.size)
        conditions = [golden_pictures.whole_picture(image.size, max_level_difference,
                                                    max_changed_pixels, boxes)]
        conditions += [golden_pictures.condition_of(area, components, simulation.page, image.size)
                       for area in areas]
        return image, self._pictures.notes(), conditions

    def _show_pictures(self, simulation: Simulation):
        """Passes the page that `simulation` draws now to the pictures
        (`_pictures`). The object that runs the app calls this function on
        the app's thread, just before the app leaves a page."""
        self._pictures.shown(self._previews.simulation_drawing(simulation,
                                                               simulation.drawing_inputs()))


def _check_touch(simulation: Simulation, action: str, x: int, y: int):
    """Raises NxwrightError when the screen cannot take the touch
    (looks.touch_refusal)."""
    refusal = looks.touch_refusal(simulation, action, x, y)
    if refusal is not None:
        raise NxwrightError(refusal)


def _touched(simulation: Simulation, component) -> tuple:
    """Returns (name, x, y) for a press of `component`: its name on the
    page shown, and the middle of its place. `component` is a name or a
    ScreenObject (AppSimulation.press). Raises NxwrightError for one that
    cannot be pressed."""
    shown = looks.components(simulation)
    page = simulation.page
    if page is None:
        raise NxwrightError("no page shows yet, so the screen cannot be pressed")
    if isinstance(component, str):
        found = [entry for entry in shown if entry["name"] == component]
        if not found:
            raise NxwrightError("the page shown, `%s`, has no component `%s`"
                                % (page, component))
        entry = found[0]
    else:
        # The page's ID is its place among the app's pages, and a
        # component's ID its place among the page's components.
        shown_id = simulation.app["pages"].index(page)
        if component.page != shown_id or not 0 <= component.id < len(shown):
            raise NxwrightError(
                "the page shown, `%s`, has the ID %d, and has no component with the page ID %d "
                "and the component ID %d" % (page, shown_id, component.page, component.id))
        entry = shown[component.id]
    if entry["x"] is None:
        raise NxwrightError("`%s` has no place on the screen, so it cannot be pressed"
                            % entry["name"])
    if not entry["shown"]:
        raise NxwrightError("`%s` is hidden, so it cannot be pressed" % entry["name"])
    return entry["name"], entry["x"] + entry["w"] // 2, entry["y"] + entry["h"] // 2


class _SimulatedClockApp:
    """The app of an AppSimulation on the simulated clock, in the test's
    own thread (the module's docstring). `show_pictures(simulation)` is
    called for a page about to be left."""
    mcu_address = None

    def __init__(self, source_folder: Path, page, pinyin_table, show_pictures):
        self._show_pictures = show_pictures
        self._sent = bytearray()
        self._received = bytearray()
        self._emulator = None       # the _EmulatorRun of the block in progress
        self.simulation = None      # None until the app has started
        self.line = AppLine(_TestTime(self), self.receive, most_wait=MOST_LINE_WAIT,
                            user="the test")
        self.simulation = self._running(lambda: Simulation(
            source_folder, page, pinyin_table=pinyin_table, leaving=self._leaving,
            sending=self._screen_sent))
        self.line.simulation = self.simulation

    def act(self, action):
        """Returns action(simulation), which can run the app's code."""
        return self._running(lambda: action(self.simulation))

    def look(self, read):
        """Returns read(simulation), which runs none of the app's code."""
        return read(self.simulation)

    def wait(self, seconds: float):
        self.pass_time(round(seconds * 1000))

    def close(self):
        """Does nothing: the app runs only inside the test's calls."""

    @property
    def sent(self) -> bytes:
        return bytes(self._sent)

    @property
    def received(self) -> bytes:
        return bytes(self._received)

    @contextmanager
    def emulator(self, main):
        if self._emulator is not None:
            raise NxwrightError("an emulator is running already. Only one can have the line.")
        run = _EmulatorRun(self, main)
        with as_the_mcu(run.line):
            self._emulator = run
            # The emulator reads what the screen sent before it started.
            self.line.hand_over_to(run.line)
            try:
                run.start()
                yield
            except BaseException:
                # The test's own error is the one to report.
                run.close(raising=False)
                raise
            else:
                run.close(raising=True)
            finally:
                self._emulator = None
                run.line.hand_over_to(self.line)

    def pass_time(self, milliseconds: int):
        """Lets `milliseconds` of the app's time pass. An emulator beside
        the test gets that time first. The app then runs alone for the part
        that the emulator did not use, which is all of it once the emulator
        has ended."""
        if self._emulator is not None:
            milliseconds = self._emulator.give(milliseconds)
        if milliseconds > 0:
            self.advance(milliseconds)

    def advance(self, milliseconds: int):
        """Lets `milliseconds` of the app's time pass, without an emulator's
        turn."""
        self._running(lambda: self.simulation.advance(milliseconds))

    def receive(self, data: bytes):
        """Gives the screen `data`, bytes written on its serial line."""
        self._received += data
        self._running(lambda: self.simulation.serial_received(data))

    def _running(self, action):
        """Returns action(), which runs the app's code. An error of that
        code is raised as an AppCodeError (error_for_the_test)."""
        try:
            return action()
        except Exception as error:
            # The app's time is 0 while the app starts.
            time = 0.0 if self.simulation is None else self.simulation.clock / 1000
            raised = error_for_the_test(error, time)
            if raised is error:
                raise
            raise raised from error

    def _screen_sent(self, data: bytes):
        """Takes the bytes that the screen sends, for whoever has the line:
        the emulator while one runs, and the test otherwise."""
        self._sent += data
        (self.line if self._emulator is None else self._emulator.line).screen_sent(data)

    def _leaving(self):
        """Passes the page that the app is about to leave to the pictures,
        the way its code left it. Does nothing before the app has started,
        because no page shows yet."""
        if self.simulation is not None:
            self._show_pictures(self.simulation)


class _TestTime:
    """The `time` object of the test's own line (app_line.py). It lets pass
    all the time that a read or a `sleep` waits for, and the test's time is
    never over. An emulator beside the test runs during that time too."""
    over = False

    def __init__(self, app: _SimulatedClockApp):
        self._app = app

    def pass_time(self, milliseconds: int) -> int:
        self._app.pass_time(milliseconds)
        return milliseconds


class _EmulatorRun:
    """An MCU emulator running beside a test, on a thread of its own, with
    the app's serial line (AppSimulation.emulator), on the simulation's
    clock.

    Only one of the test and the emulator runs at a time, and
    `_emulators_turn` is whether that is the emulator. The test gives the
    emulator some of the app's time (give), and stands still until the
    emulator has let all of it pass, or has ended. The emulator lets time
    pass when its line waits, through this object's `pass_time`
    (app_line.py). Once the time it was given is used up, the emulator
    stands still inside `pass_time`."""

    def __init__(self, app: _SimulatedClockApp, main):
        self._app = app
        self._main = main
        self._turn = threading.Condition()
        self._emulators_turn = False
        self._given = 0             # the time the emulator may still let pass, in milliseconds
        self._closed = False        # whether the block ended, which closes the line
        self._ended = False         # whether the emulator's function has returned
        self._error = None          # what to raise in the test
        self.line = AppLine(self, app.receive)
        self.line.simulation = app.simulation
        self._thread = threading.Thread(target=self._run, name="nxwright MCU emulator",
                                        daemon=True)

    # For the test's thread.

    def start(self):
        """Starts the emulator, and lets it run up to its first wait."""
        self._thread.start()
        self.give(0)

    def give(self, milliseconds: int) -> int:
        """Lets the emulator run for `milliseconds` of the app's time, and
        returns how much of it the emulator did not use, which is all of it
        once the emulator has ended. Raises what the emulator raised, and
        an AppCodeError of the app's code that ran meanwhile."""
        with self._turn:
            if not self._ended:
                self._given = milliseconds
                self._hand_over(to_emulator=True)
                milliseconds, self._given = self._given, 0
            error, self._error = self._error, None
        if error is not None:
            raise error
        return milliseconds

    def close(self, raising: bool):
        """Closes the line for the emulator, and waits for it to end. With
        `raising`, raises what the emulator raised, and NxwrightError if it
        has not ended in time."""
        with self._turn:
            self._closed = True
            # From now on every use of the line by the emulator fails, so
            # that an emulator that does not end cannot reach the app while
            # the test goes on.
            self.line.close()
            if not self._ended:
                self._emulators_turn = True
                self._turn.notify_all()
                self._turn.wait_for(lambda: self._ended, EMULATOR_END_WAIT)
            ended, error, self._error = self._ended, self._error, None
        if not raising:
            return
        if not ended:
            raise emulator_not_ended()
        if error is not None:
            raise error

    # For the emulator's thread: the two members that its line requires of
    # its `time` (app_line.py).

    @property
    def over(self) -> bool:
        return self._closed

    def pass_time(self, milliseconds: int) -> int:
        with self._turn:
            while self._given == 0 and not self._closed:
                self._hand_over(to_emulator=False)
            if self._closed:
                return 0
            step = min(milliseconds, self._given)
            self._given -= step
        try:
            self._app.advance(step)
        except AppCodeError as error:
            # The test's wait fails with the error, and the rest of the time
            # that it gave does not pass.
            with self._turn:
                self._error, self._given = error, 0
        return step

    def _run(self):
        """Runs the emulator's function, on its thread."""
        with self._turn:
            self._turn.wait_for(lambda: self._emulators_turn)
        error = None
        try:
            self._main()
        except mcu.LineClosed:
            pass
        except BaseException as raised:
            # Whatever ends the emulator is for the test to see, the same as
            # if the emulator ran on the test's own thread.
            error = raised
        with self._turn:
            self._error = self._error or error
            self._ended = True
            self._emulators_turn = False
            self._turn.notify_all()

    def _hand_over(self, to_emulator: bool):
        """Gives the turn to the other thread, and waits for it to come
        back. `_turn` is held by the caller."""
        self._emulators_turn = to_emulator
        self._turn.notify_all()
        self._turn.wait_for(lambda: self._emulators_turn != to_emulator)
