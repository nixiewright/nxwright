"""The whole app of a source folder, running for a test
(nxwright/testing/app_simulation.py): its touches, its time, its looks, the
MCU's side of its serial line, an MCU emulator beside the test, and an
error in the app's own code."""
import importlib.util
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from nxwright import NxwrightError, mcu
from nxwright.testing import AppCodeError, AppSimulation, app_simulation
from nxwright.testing.app_line import MOST_CALLS_WITHOUT_WAITING
from tests.test_mcu_names import McuNameTestCase
from tests.test_simulation import SimulationTestCase, placed, table

DEMO = Path(__file__).resolve().parent.parent / "examples" / "thermostat"
APP = DEMO / "app"
# The value of the demo's `outdoor` until an MCU sends one
# (pages/lib/constants.nx).
OUTDOOR_UNKNOWN = 100000
# How long a test waits for another thread, in seconds.
_PATIENCE = 10


def demo_emulator():
    """Returns the module of the demo's MCU emulator, loaded from its file."""
    spec = importlib.util.spec_from_file_location("thermostat_mcu", DEMO / "mcu" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DemoTestCase(unittest.TestCase):
    """The demo's app, started on its page home. `screen` has the app's
    pages and components for MCU code."""

    @classmethod
    def setUpClass(cls):
        cls.screen = mcu.screen_objects(APP)

    def setUp(self):
        self.app = AppSimulation(APP)

    def place_of(self, name: str) -> tuple:
        """Returns the middle of the component `name` of the page shown."""
        [found] = [entry for entry in self.app.components() if entry["name"] == name]
        return found["x"] + found["w"] // 2, found["y"] + found["h"] // 2


class TouchTest(DemoTestCase):

    def test_a_tap_by_the_name_the_code_uses(self):
        self.assertEqual(self.app.page, "home")
        self.app.tap("navSettings")
        self.assertEqual(self.app.page, "settings")

    def test_a_tap_by_a_screen_object(self):
        self.app.tap(self.screen.component("home", "navSchedule"))
        self.assertEqual(self.app.page, "schedule")
        self.app.tap(self.screen.component("schedule", "navHome"))
        self.assertEqual(self.app.page, "home")

    def test_a_press_at_a_place(self):
        self.app.press_at(*self.place_of("navDay"))
        self.app.release()
        self.assertEqual(self.app.page, "day")

    def test_a_press_is_held_until_it_is_released(self):
        self.app.press("modeHeat")
        with self.assertRaisesRegex(NxwrightError, "^the screen is pressed already"):
            self.app.press("modeCool")
        self.app.release()
        self.app.tap("modeCool")

    def test_a_component_that_the_page_shown_does_not_have(self):
        # By a name, and by a ScreenObject of another page. The app does not
        # change.
        for component, message in (
                ("aboutCard", "^the page shown, `home`, has no component `aboutCard`$"),
                (self.screen.component("settings", "aboutCard"),
                 "^the page shown, `home`, has the ID 0, and has no component with the page ID "
                 "3 and the component ID 26$")):
            with self.subTest(component=component):
                with self.assertRaisesRegex(NxwrightError, message):
                    self.app.tap(component)
                self.assertEqual(self.app.page, "home")
        self.app.tap("navSettings")

    def test_a_component_that_cannot_be_pressed(self):
        with self.assertRaisesRegex(NxwrightError, "^`tick` has no place on the screen, so it "
                                                   "cannot be pressed$"):
            self.app.press("tick")
        self.app.send("vis navDay,0")
        with self.assertRaisesRegex(NxwrightError, "^`navDay` is hidden, so it cannot be pressed$"):
            self.app.press("navDay")
        with self.assertRaisesRegex(NxwrightError, "^the screen is not pressed: press it first$"):
            self.app.move(10, 10)


class SharedComponentTouchTest(McuNameTestCase):
    """A ScreenObject reaches the component with its ID on a page whose
    components come partly from a shared file: page0 has title, then hdr
    and btn of the shared file, then tail."""

    def test_a_tap_by_the_screen_object_of_a_shared_component(self):
        self.write("pages/page0.nx", 'on btn.up:\n  tail.txt = "btn"\n\n'
                                     'on tail.up:\n  title.txt = "tail"\n')
        screen = mcu.screen_objects(self.root)
        app = AppSimulation(self.root)
        app.tap(screen.component("page0", "btn"))
        self.assertEqual(app.value("tail.txt"), "btn")
        app.tap(mcu.ScreenObject(0, 4))
        self.assertEqual(app.value("title.txt"), "tail")


class TimeAndLooksTest(DemoTestCase):

    def test_a_timers_event_runs_during_a_wait(self):
        # Each second, the demo's timer shows the screen's clock again. The
        # clock is the check, because two minutes later it always differs,
        # at any time of day.
        before = self.app.value("clock.txt")
        self.app.wait(0.9)
        self.assertEqual(self.app.value("clock.txt"), before)
        self.app.wait(120)
        self.assertNotEqual(self.app.value("clock.txt"), before)

    def test_a_wait_cannot_be_negative(self):
        with self.assertRaisesRegex(ValueError, "^a wait cannot be negative$"):
            self.app.wait(-1)

    def test_the_values(self):
        self.assertEqual(self.app.value("title.txt"), "Living room")
        self.assertEqual(self.app.values(["title.txt", "outdoor"]),
                         {"title.txt": "Living room", "outdoor": OUTDOOR_UNKNOWN})
        with self.assertRaisesRegex(NxwrightError, "^the app has no value `nothing.val` on the "
                                                   "page `home`$"):
            self.app.value("nothing.val")

    def test_an_instruction_as_the_serial_line_brings_it(self):
        self.app.send('title.txt="Kitchen"')
        self.assertEqual(self.app.value("title.txt"), "Kitchen")
        self.app.send("page about")
        self.assertEqual(self.app.page, "about")

    def test_the_calls_of_a_script_that_makes_screenshots(self):
        # The calls that a script makes to take screenshots of an app: an
        # instruction, the log's new lines, a tap on a component found by
        # its name among the components, and the screen's picture.
        seen = len(self.app.log())
        self.app.send("get title.txt")
        new = self.app.log(seen)
        self.assertTrue(new)
        self.assertEqual(set(new[0]), {"number", "time", "line"})
        [found] = [entry for entry in self.app.components() if entry["name"] == "navSettings"]
        self.app.press_at(found["x"] + found["w"] // 2, found["y"] + found["h"] // 2)
        self.app.release()
        shown = self.app.screen()
        self.assertEqual(shown["page"], "settings")
        self.assertTrue(shown["png"].startswith(b"\x89PNG"))
        self.assertNotIn("png", self.app.screen(picture=False))

    def test_the_app_starts_again(self):
        self.app.tap("navSettings")
        self.app.start_again()
        self.assertEqual(self.app.page, "home")


class LineTest(DemoTestCase):
    """A test plays the MCU itself, on the app's line."""

    def test_an_instruction_and_the_screens_reply(self):
        title = self.screen.component("home", "title")
        self.app.line.timeout = 1
        self.app.line.write(mcu.set_attribute(title, "txt", "Kitchen"))
        self.app.line.write(mcu.get_attribute(title, "txt"))
        self.assertEqual(mcu.decode(self.app.line.read_until(mcu.END)), mcu.Text(b"Kitchen"))
        self.assertEqual(self.app.value("title.txt"), "Kitchen")
        self.assertEqual(self.app.received, mcu.set_attribute(title, "txt", "Kitchen")
                         + mcu.get_attribute(title, "txt"))
        self.assertEqual(self.app.sent, b"\x70Kitchen" + mcu.END)

    def test_a_read_that_waits_and_a_sleep_let_the_apps_time_pass(self):
        before = self.app.value("clock.txt")
        self.app.line.timeout = 60
        self.assertEqual(self.app.line.read(1), b"")
        self.app.line.sleep(60)
        self.assertNotEqual(self.app.value("clock.txt"), before)

    def test_a_test_that_never_waits_is_stopped(self):
        with self.assertRaisesRegex(NxwrightError, "^the test used the line %d times in a row "
                                                   "without waiting, so the simulation's time "
                                                   "cannot pass. Please make the test wait with "
                                                   "line.sleep, or in a read$"
                                                   % MOST_CALLS_WITHOUT_WAITING):
            while True:
                self.app.line.in_waiting

    def test_a_read_without_a_time_limit_fails_when_nothing_comes(self):
        with self.assertRaisesRegex(NxwrightError, "^the screen sent nothing in 600 seconds of "
                                                   "the app's time, and the read has no time "
                                                   "limit. Please give the line a timeout.$"):
            self.app.line.read(1)


class EmulatorTest(DemoTestCase):
    """An MCU emulator runs beside the test, and keeps running across the
    test's actions."""

    def counting(self, record: list):
        """Returns an emulator that counts the seconds, and writes its
        count into the demo's title. It adds what it did to `record`."""
        title = self.screen.component("home", "title")

        def main():
            with mcu.open() as line:
                count = 0
                record.append("opened")
                try:
                    while True:
                        line.sleep(1)
                        count += 1
                        line.write(mcu.set_attribute(title, "txt", "%d" % count))
                except mcu.LineClosed:
                    record.append("closed after %d" % count)
                    raise
        return main

    def test_the_emulator_keeps_what_it_knows_between_two_waits(self):
        record = []
        with self.app.emulator(self.counting(record)):
            # The emulator has run up to its first wait.
            self.assertEqual(record, ["opened"])
            self.app.wait(2.5)
            self.assertEqual(self.app.value("title.txt"), "2")
            # It stands still while the test acts and looks.
            self.app.tap("modeHeat")
            self.assertEqual(self.app.value("title.txt"), "2")
            self.app.wait(1)
            self.assertEqual(self.app.value("title.txt"), "3")
        # The block's end closed the emulator's line.
        self.assertEqual(record, ["opened", "closed after 3"])
        # Afterwards the app runs alone.
        self.app.wait(5)
        self.assertEqual(self.app.value("title.txt"), "3")

    def test_the_demos_emulator_with_a_tap_between_two_waits(self):
        with self.app.emulator(demo_emulator().main):
            self.assertNotEqual(self.app.value("outdoor"), OUTDOOR_UNKNOWN)
            self.app.wait(4)
            self.app.tap("navSettings")
            self.app.wait(2)
            self.assertEqual(self.app.page, "settings")
        # The emulator sends a reading as it starts, then one every 5
        # seconds, whatever the test did meanwhile.
        self.assertEqual(self.app.received.count(b"outdoor="), 2)

    def test_two_runs_go_the_same_way(self):
        def run() -> tuple:
            app = AppSimulation(APP)
            with app.emulator(self.counting([])):
                app.wait(1.5)
                app.tap("modeCool")
                app.wait(2.25)
                app.line.write(mcu.get_attribute(self.screen.component("home", "title"), "txt"))
            return app.received, app.sent, app.value("title.txt")
        first = run()
        self.assertEqual(run(), first)
        self.assertEqual(first[2], "3")

    def test_the_emulator_reads_what_the_screen_sent_before_it_started(self):
        title = self.screen.component("home", "title")
        self.app.line.write(mcu.get_attribute(title, "txt"))
        got = []

        def main():
            with mcu.open() as line:
                line.timeout = 0
                got.append(line.read_until(mcu.END))
                line.write(mcu.get_attribute(title, "font"))
                line.sleep(10)
        with self.app.emulator(main):
            pass
        self.assertEqual(got, [b"\x70Living room" + mcu.END])
        # What the emulator did not read is the test's to read.
        self.app.line.timeout = 0
        self.assertEqual(type(mcu.decode(self.app.line.read_until(mcu.END))), mcu.Number)

    def test_an_emulator_that_ends_leaves_the_app_running(self):
        def main():
            with mcu.open() as line:
                line.sleep(1)
        before = self.app.value("clock.txt")
        with self.app.emulator(main):
            self.app.wait(120)
        self.assertNotEqual(self.app.value("clock.txt"), before)

    def test_an_exception_of_the_emulator_reaches_the_test(self):
        def main():
            with mcu.open() as line:
                line.sleep(1)
                raise KeyError("the emulator's own mistake")
        with self.assertRaisesRegex(KeyError, "the emulator's own mistake"):
            with self.app.emulator(main):
                self.app.wait(0.5)
                self.app.wait(1)
                self.fail("the wait should have raised")

    def test_an_emulator_that_never_waits_is_stopped(self):
        polls = []

        def main():
            with mcu.open() as line:
                while True:
                    polls.append(line.in_waiting)
        with self.assertRaisesRegex(NxwrightError, "^the emulator used the line %d times in a "
                                                   "row without waiting" % MOST_CALLS_WITHOUT_WAITING):
            with self.app.emulator(main):
                self.fail("the block should not have started")
        self.assertEqual(len(polls), MOST_CALLS_WITHOUT_WAITING)

    def test_an_emulator_that_does_not_end_fails_the_test_and_loses_the_line(self):
        after = []
        go_on = threading.Event()

        def main():
            line = mcu.open()
            try:
                line.sleep(1)
            except mcu.LineClosed:
                pass
            # The emulator goes on after its line closed, without the line.
            go_on.wait(_PATIENCE)
            try:
                line.write(b"page about" + mcu.END)
            except mcu.LineClosed:
                after.append("closed")
        with mock.patch.object(app_simulation, "EMULATOR_END_WAIT", 0.2):
            with self.assertRaisesRegex(NxwrightError, "^the emulator has not ended 0 seconds "
                                                       "after its line closed"):
                with self.app.emulator(main):
                    self.app.wait(0.5)
        # Its later write does not reach the app.
        go_on.set()
        deadline = time.monotonic() + _PATIENCE
        while not after and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(after, ["closed"])
        self.assertEqual(self.app.page, "home")

    def test_only_one_emulator_at_a_time(self):
        with self.app.emulator(self.counting([])):
            with self.assertRaisesRegex(NxwrightError, "^an emulator is running already"):
                with self.app.emulator(self.counting([])):
                    pass

    def test_the_tests_own_error_is_the_one_reported(self):
        def main():
            with mcu.open() as line:
                line.sleep(1)
                raise KeyError("the emulator's")
        with self.assertRaisesRegex(ZeroDivisionError, "the test's"):
            with self.app.emulator(main):
                self.app.wait(0.5)
                raise ZeroDivisionError("the test's")
        # The app is the test's again.
        self.app.tap("navSettings")
        self.assertEqual(self.app.page, "settings")


class AppCodeErrorTest(unittest.TestCase):
    """An error in the app's own code reaches the test with its kind, its
    place, and its time, and the app goes on with the next action. The app
    is a copy of the demo with an error written into its page home."""

    DIVISION = "tick.tim = 1 / (tick.tim - tick.tim)"
    LOOP = "while(tick.tim > 0)\n  {\n    tick.en = 1\n  }"

    def app_with(self, heading: str, code: str, before: str = None) -> AppSimulation:
        """Returns the demo's app with `code` as the first lines of the
        event whose heading is `heading`, such as "on tick.timer:". If
        `before` is given, the heading of an event of the demo, the event
        `heading` is new, and is written above that one. `self.line` is the
        line of the code's first line."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app = Path(folder.name) / "app"
        shutil.copytree(APP, app)
        path = app / "pages" / "home.nx"
        text = path.read_text(encoding="utf-8")
        at = heading if before is None else before
        self.assertEqual(text.count(at + "\n"), 1)
        new = "%s\n  %s\n" % (heading, code)
        path.write_text(text.replace(at + "\n", new if before is None else new + "\n" + at + "\n"),
                        encoding="utf-8")
        self.line = text.split("\n").index(at) + 2
        return AppSimulation(app)

    def test_a_division_by_zero_in_a_timers_event(self):
        app = self.app_with("on tick.timer:", self.DIVISION)
        with self.assertRaises(AppCodeError) as raised:
            app.wait(2.5)
        error = raised.exception
        self.assertEqual((error.kind, error.file, error.line, error.event, error.time),
                         ("ZeroDivisionError", "pages/home.nx", self.line, "tick.timer", 1.0))
        self.assertEqual(str(error), "pages/home.nx:%d (tick.timer): the app's code stopped "
                                     "with an error: ZeroDivisionError" % self.line)
        # The app goes on with the next action, and meets the error again
        # at the timer's next turn.
        app.tap("modeCool")
        with self.assertRaises(AppCodeError) as raised:
            app.wait(5)
        self.assertEqual(raised.exception.time, 2.0)

    def test_a_loop_that_does_not_end(self):
        app = self.app_with("on tick.timer:", self.LOOP)
        with self.assertRaises(AppCodeError) as raised:
            app.wait(1)
        error = raised.exception
        self.assertEqual((error.kind, error.file, error.line, error.event, error.time),
                         ("RefusedCode", "pages/home.nx", self.line, "tick.timer", 1.0))
        self.assertEqual(str(error), "pages/home.nx:%d (tick.timer): the loop does not end"
                         % self.line)

    def test_the_rest_of_the_event_does_not_run(self):
        app = self.app_with("on tick.timer:", self.DIVISION)
        # The event's later lines show the clock again, which always
        # differs three minutes later.
        before = app.value("clock.txt")
        for _ in range(3):
            with self.assertRaises(AppCodeError):
                app.wait(60)
        self.assertEqual(app.value("clock.txt"), before)

    def test_an_error_in_a_presss_event_leaves_the_press_held(self):
        app = self.app_with("on raise.down:", self.DIVISION, before="on raise.up:")
        with self.assertRaises(AppCodeError) as raised:
            app.press("raise")
        self.assertEqual((raised.exception.event, raised.exception.line),
                         ("raise.down", self.line))
        with self.assertRaisesRegex(NxwrightError, "^the screen is pressed already"):
            app.press("lower")
        app.release()
        app.tap("lower")

    def test_an_error_in_a_releases_event(self):
        app = self.app_with("on modeHeat.up:", self.DIVISION)
        app.press("modeHeat")
        with self.assertRaises(AppCodeError) as raised:
            app.release()
        self.assertEqual(raised.exception.event, "modeHeat.up")
        # The touch has ended, so the screen takes the next one.
        app.tap("modeCool")

    def test_an_error_while_an_emulator_lets_time_pass_fails_the_tests_wait(self):
        app = self.app_with("on tick.timer:", self.DIVISION)

        def main():
            with mcu.open() as line:
                while True:
                    line.sleep(0.25)
        with app.emulator(main):
            app.wait(0.5)
            with self.assertRaises(AppCodeError) as raised:
                app.wait(2)
            self.assertEqual(raised.exception.time, 1.0)
            # The emulator is still there, and the app goes on.
            app.tap("modeCool")

    def test_an_error_in_the_code_that_an_instruction_runs(self):
        app = self.app_with("on modeHeat.up:", self.DIVISION)
        with self.assertRaises(AppCodeError) as raised:
            app.line.write(b"click modeHeat,0" + mcu.END)
        self.assertEqual(raised.exception.event, "modeHeat.up")


class FillWaveformTest(SimulationTestCase):
    """page0 has `chart`, a waveform of two channels and 10 points wide,
    and a button `go` to the page `second`. `second` has `other`, a
    waveform of one channel, and a button `back`. The load event of
    `second` clears every channel of `other`, so a fill sent before that
    event runs would be lost."""

    def setUp(self):
        super().setUp()
        self.program("page page0\n")
        self.page("page0", [table("chart", "waveform", x=0, y=0, w=10, h=50, ch=2),
                            placed("go", "button", 300, 0)], """\
on go.down:
  page second
""")
        self.page("second", [table("other", "waveform", x=0, y=0, w=10, h=50, ch=1),
                             placed("back", "button", 300, 0)], """\
on second.load:
  cle other.id,255

on back.down:
  page page0
""")

    def waves(self, app: AppSimulation) -> dict:
        """Returns the points of the waveforms on the page shown."""
        return app._app.look(lambda simulation: simulation.waves())

    def lines(self, app: AppSimulation, after: int = 0) -> list:
        return [entry["line"] for entry in app.log(after)]

    def test_a_fill_draws_the_same_as_the_points_sent_one_by_one(self):
        # With fewer points than the chart is wide, and with more, which scroll.
        for count in (6, 14):
            with self.subTest(count=count):
                points = [(point * 37) % 256 for point in range(count)]
                filled = AppSimulation(self.root)
                filled.fill_waveform("page0", "chart", 1, points)
                sent = AppSimulation(self.root)
                for point in points:
                    sent.send("add 1,1,%d" % point)
                self.assertEqual(self.waves(filled), {"chart": {1: points[-10:]}})
                self.assertEqual(filled.screen()["png"], sent.screen()["png"])

    def test_each_check_raises_and_changes_nothing(self):
        app = AppSimulation(self.root)
        lines = len(app.log())
        for arguments, error, message in (
                (("nowhere", "chart", 0, [1]), NxwrightError, r"^the app has no page `nowhere`"),
                (("page0", "go", 0, [1]), NxwrightError, r"^page `page0` has no waveform `go`"),
                (("page0", "chart", 2, [1]), NxwrightError,
                 r"^waveform `chart` of page `page0` has no channel 2\. It has 2 channels, "),
                (("second", "other", 1, [1]), NxwrightError,
                 r"^waveform `other` of page `second` has no channel 1\. It has 1 channel, "),
                (("page0", "chart", 0, [1, 256]), ValueError, r"256"),
                (("page0", "chart", 0, [-1]), ValueError, r"-1"),
                (("page0", "chart", 0, [1.5]), ValueError, r"1\.5"),
                (("page0", "chart", 0, ["3"]), ValueError, r"'3'"),
                (("page0", "chart", 0, [True]), ValueError, r"True")):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(error, message):
                    app.fill_waveform(*arguments)
                self.assertEqual(self.waves(app), {})
                self.assertEqual(len(app.log()), lines)

    def test_a_page_not_shown_raises_unless_the_fill_waits(self):
        app = AppSimulation(self.root)
        with self.assertRaisesRegex(NxwrightError, r"^page `second` is not shown"):
            app.fill_waveform("second", "other", 0, [1, 2])
        # Opened by an event's code.
        app.fill_waveform("second", "other", 0, [1, 2], wait_for_page=True)
        app.tap("go")
        self.assertEqual(self.waves(app), {"other": {0: [1, 2]}})
        # Opened by a typed instruction. The fill was sent only once, and the
        # waveform has local scope, so it opens empty.
        app.tap("back")
        app.send("page second")
        self.assertEqual(self.waves(app), {"other": {}})
        app.send("page page0")
        app.fill_waveform("second", "other", 0, [3], wait_for_page=True)
        app.send("page second")
        self.assertEqual(self.waves(app), {"other": {0: [3]}})

    def test_a_page_opened_by_waking_gets_the_fill(self):
        app = AppSimulation(self.root)
        app.send("wup=1")
        app.send("sleep=1")
        app.fill_waveform("second", "other", 0, [2, 4], wait_for_page=True)
        app.send("sleep=0")
        self.assertEqual(app.page, "second")
        self.assertEqual(self.waves(app), {"other": {0: [2, 4]}})

    def test_a_fill_waiting_for_the_page_shown_is_sent_now(self):
        app = AppSimulation(self.root)
        app.fill_waveform("page0", "chart", 0, [4], wait_for_page=True)
        self.assertEqual(self.waves(app), {"chart": {0: [4]}})
        app.tap("go")
        app.tap("back")
        self.assertEqual(self.waves(app), {})

    def test_a_repeating_fill_comes_at_each_opening_until_a_later_call(self):
        app = AppSimulation(self.root)
        app.fill_waveform("second", "other", 0, [5, 6], every_open=True)
        for _ in range(2):
            app.tap("go")
            self.assertEqual(self.waves(app), {"other": {0: [5, 6]}})
            app.tap("back")
        app.tap("go")
        # A later call on the same channel replaces the repeating fill.
        app.fill_waveform("second", "other", 0, [7])
        self.assertEqual(self.waves(app), {"other": {0: [5, 6, 7]}})
        app.tap("back")
        app.tap("go")
        self.assertEqual(self.waves(app), {"other": {}})

    def test_fills_are_kept_when_the_app_starts_again(self):
        app = AppSimulation(self.root)
        app.fill_waveform("second", "other", 0, [8], wait_for_page=True)
        app.start_again()
        app.tap("go")
        self.assertEqual(self.waves(app), {"other": {0: [8]}})
        # Starting again opens page0, which gets its repeating fill.
        app.fill_waveform("page0", "chart", 0, [9], every_open=True)
        app.start_again()
        self.assertEqual(self.waves(app), {"chart": {0: [9]}})

    def test_a_kept_fill_sends_nothing_once_its_waveform_is_gone(self):
        app = AppSimulation(self.root)
        app.fill_waveform("second", "other", 0, [8], wait_for_page=True)
        self.page("second", [placed("back", "button", 300, 0)], """\
on back.down:
  page page0
""")
        app.start_again()
        before = len(app.log())
        app.tap("go")
        self.assertEqual(self.waves(app), {})
        self.assertIn("fill_waveform sends nothing to channel 0 of second.other: the app no "
                      "longer has it", self.lines(app, before))

    def test_the_log_has_one_line_and_the_screen_answers_each_point(self):
        app = AppSimulation(self.root)
        app.send("bkcmd=3")
        before = len(app.log())
        app.fill_waveform("page0", "chart", 0, [1, 2, 3])
        self.assertEqual(self.lines(app, before),
                         ["fill_waveform sends 3 points to channel 0 of page0.chart"]
                         + ["SIM SEND: 01 ff ff ff"] * 3)

    def test_com_stop_holds_the_points(self):
        app = AppSimulation(self.root)
        app.send("com_stop")
        app.fill_waveform("page0", "chart", 0, [1, 2, 3])
        self.assertEqual(self.waves(app), {})
        app.send("com_star")
        self.assertEqual(self.waves(app), {"chart": {0: [1, 2, 3]}})
        self.assertEqual([line for line in self.lines(app) if "held" in line],
                         ["the points that fill_waveform sends to channel 0 of page0.chart are "
                          "held: the serial line is stopped",
                          "the held points that fill_waveform sent to channel 0 of page0.chart "
                          "run"])


if __name__ == "__main__":
    unittest.main()
