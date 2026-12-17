"""The app of a source folder on the computer's clock, without VS Code
(nxwright/testing/real_time.py): in a Python test, and in
`nxwright simulate --real-time`, where an MCU's program can have the
screen's serial line over TCP.

The tests run a copy of the demo whose timer runs every 100 milliseconds,
so that their waits stay short. They wait for what they expect, each for
up to _PATIENCE seconds, and do not rely on how fast the computer is.

The C++ test needs a C++ compiler (tests/cpp_compiler.py), and is skipped
without one."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import nxwright
from nxwright import NxwrightError, mcu
from nxwright.cli import main
from nxwright.debug_adapter.live import LiveSimulation
from nxwright.source.generate_cpp import LIBRARY_FOLDER
from nxwright.testing import AppCodeError, AppSimulation
from nxwright.testing.simulation_server import SimulationServer
from tests.cpp_compiler import CppTestCase
from tests.test_app_simulation import APP
from tests.test_simulation_server import Program

_PATIENCE = 30
# What the tests write into the event of the demo's timer.
SENDS = "printh 41 42"
DIVISION = "tick.tim = 1 / (tick.tim - tick.tim)"
# Each run of the timer makes its period one millisecond longer, so the
# period says how many times the timer has run.
COUNTS = "tick.tim = tick.tim + 1"
PERIOD = 100
GET_PERIOD = b"get tick.tim" + mcu.END


def fast_demo(folder: Path, timer: str = None, release: str = None) -> Path:
    """Returns a copy of the demo's app in `folder`, whose timer runs every
    PERIOD milliseconds. `timer` is written as the first line of the
    timer's event, and `release` as the first line of the release of the
    button modeHeat."""
    app = folder / "app"
    shutil.copytree(APP, app)
    page = app / "pages" / "home.page.toml"
    text = page.read_text(encoding="utf-8")
    slow = 'name = "tick"\ntype = "timer"\ntim = 1000\n'
    if text.count(slow) != 1:
        raise AssertionError("the demo's timer is not as the tests expect it")
    page.write_text(text.replace(slow, slow.replace("1000", str(PERIOD))), encoding="utf-8")
    code = app / "pages" / "home.nx"
    text = code.read_text(encoding="utf-8")
    for heading, line in (("on tick.timer:", timer), ("on modeHeat.up:", release)):
        if line is not None:
            if text.count(heading + "\n") != 1:
                raise AssertionError("the demo has no event %s" % heading)
            text = text.replace(heading + "\n", "%s\n  %s\n" % (heading, line))
    code.write_text(text, encoding="utf-8")
    return app


def line_of(app: Path, code: str) -> int:
    """Returns the line of `code` in the page home of the copy `app`,
    counted from 1."""
    lines = (app / "pages" / "home.nx").read_text(encoding="utf-8").split("\n")
    return lines.index("  " + code) + 1


def period_from(reply: bytes) -> int:
    """Returns the timer's period that `reply` gives, the screen's reply to
    GET_PERIOD."""
    [message], _ = mcu.split_messages(reply)
    return mcu.decode(message).value


class FastDemoTestCase(unittest.TestCase):
    """`folder` is a temporary folder for a copy of the demo."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def real_time_app(self, app: Path, **options) -> AppSimulation:
        started = AppSimulation(app, real_time=True, **options)
        self.addCleanup(started.close)
        return started

    def read_from(self, connection: socket.socket, count: int) -> bytes:
        """Returns the next `count` bytes that the screen sends on
        `connection`."""
        connection.settimeout(_PATIENCE)
        data = b""
        while len(data) < count:
            piece = connection.recv(count - len(data))
            self.assertTrue(piece, "the simulation closed the MCU's port")
            data += piece
        return data


class EitherClockTest(FastDemoTestCase):

    def test_a_test_that_waits_through_the_app_runs_on_either_clock(self):
        app = fast_demo(self.folder, timer=COUNTS)
        title = mcu.screen_objects(app).component("home", "title")

        def run(started: AppSimulation) -> list:
            seen = [started.page]
            started.tap("navSettings")
            seen.append(started.page)
            started.tap(mcu.screen_objects(app).component("settings", "navHome"))
            started.line.timeout = _PATIENCE
            started.line.write(mcu.set_attribute(title, "txt", "Kitchen"))
            started.line.write(mcu.get_attribute(title, "txt"))
            seen.append(started.line.read_until(mcu.END))
            started.wait(PERIOD / 1000 * 3.5)
            # The timer has run during the wait.
            seen.append(started.value("tick.tim") > PERIOD)
            started.press("modeCool")
            started.release()
            seen += [started.value("title.txt"), started.screen(picture=False)["page"],
                     [entry["name"] for entry in started.components()][:3]]
            return seen

        on_simulated_clock = run(AppSimulation(app))
        self.assertEqual(on_simulated_clock[:4], ["home", "settings", b"\x70Kitchen" + mcu.END,
                                                  True])
        self.assertEqual(run(self.real_time_app(app)), on_simulated_clock)


class FillWaveformOnRealTimeTest(FastDemoTestCase):

    def test_a_fill_on_the_page_shown(self):
        app = self.real_time_app(fast_demo(self.folder))
        app.tap("navDay")
        app.fill_waveform("day", "chart", 0, [10, 20, 30])
        # The page draws its own curve when it opens, so the fill comes last.
        self.assertEqual(app._app.look(lambda simulation: simulation.waves())["chart"][0][-3:],
                         [10, 20, 30])


class RealTimeTest(FastDemoTestCase):

    def test_the_apps_timers_run_without_a_call_of_the_test(self):
        app = self.real_time_app(fast_demo(self.folder, timer=SENDS))
        deadline = time.monotonic() + _PATIENCE
        while app.sent.count(b"AB") < 3 and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertGreaterEqual(app.sent.count(b"AB"), 3)

    def test_a_wait_takes_that_long(self):
        app = self.real_time_app(fast_demo(self.folder))
        started = time.monotonic()
        app.wait(0.3)
        self.assertGreaterEqual(time.monotonic() - started, 0.3)

    def test_a_read_with_a_time_limit_and_no_byte(self):
        app = self.real_time_app(fast_demo(self.folder))
        app.line.timeout = 0.1
        self.assertEqual(app.line.read(1), b"")
        self.assertEqual(app.line.in_waiting, 0)

    def test_an_emulator_runs_at_the_same_time_as_the_test(self):
        folder = fast_demo(self.folder)
        title = mcu.screen_objects(folder).component("home", "title")
        record = []

        def emulator():
            with mcu.open() as line:
                line.write(mcu.set_attribute(title, "txt", "Kitchen"))
                line.write(mcu.get_attribute(title, "txt"))
                record.append(line.read_until(mcu.END))
                try:
                    while True:
                        line.sleep(0.05)
                except mcu.LineClosed:
                    record.append("closed")
                    raise
        app = self.real_time_app(folder)
        with app.emulator(emulator):
            deadline = time.monotonic() + _PATIENCE
            while not record and time.monotonic() < deadline:
                app.wait(0.05)
            self.assertEqual(app.value("title.txt"), "Kitchen")
            with self.assertRaisesRegex(NxwrightError, "^an emulator is running already"):
                with app.emulator(emulator):
                    pass
        self.assertEqual(record, [b"\x70Kitchen" + mcu.END, "closed"])
        # The line is the test's again.
        app.line.timeout = _PATIENCE
        app.line.write(mcu.get_attribute(title, "txt"))
        self.assertEqual(app.line.read_until(mcu.END), b"\x70Kitchen" + mcu.END)

    def test_an_exception_of_the_emulator_reaches_the_test(self):
        def emulator():
            raise RuntimeError("the sensor is gone")
        app = self.real_time_app(fast_demo(self.folder))
        with self.assertRaisesRegex(RuntimeError, "^the sensor is gone$"):
            with app.emulator(emulator):
                app.wait(_PATIENCE)

    def test_an_app_that_was_closed(self):
        app = self.real_time_app(fast_demo(self.folder))
        app.close()
        for call in (lambda: app.page, lambda: app.tap("modeCool"), lambda: app.wait(1)):
            with self.assertRaisesRegex(NxwrightError, "^the app has ended, so it cannot be "
                                                       "used$"):
                call()

    def test_an_app_that_does_not_build(self):
        app = fast_demo(self.folder, timer="nothing.val = 1")
        with self.assertRaisesRegex(NxwrightError, "nothing"):
            AppSimulation(app, real_time=True)

    def test_an_mcu_port_requires_real_time(self):
        for options in ({"mcu_listen": 0}, {"mcu_connect": "127.0.0.1:7000"},
                        {"real_time": True, "mcu_listen": 0, "mcu_connect": "127.0.0.1:7000"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                AppSimulation(APP, **options)


class RealTimeErrorTest(FastDemoTestCase):
    """An error in the app's code, on real time."""

    def test_the_call_that_was_running_fails_with_the_error(self):
        folder = fast_demo(self.folder, release=DIVISION)
        app = self.real_time_app(folder)
        app.press("modeHeat")
        with self.assertRaises(AppCodeError) as raised:
            app.release()
        error = raised.exception
        self.assertEqual((error.kind, error.file, error.line, error.event),
                         ("ZeroDivisionError", "pages/home.nx", line_of(folder, DIVISION),
                          "modeHeat.up"))
        # The app goes on with the next action.
        self.assertEqual(app.page, "home")
        app.tap("navSettings")
        self.assertEqual(app.page, "settings")

    def test_the_next_call_fails_when_none_was_running(self):
        app = self.real_time_app(fast_demo(self.folder, timer=DIVISION))
        # The timer's first run meets the error, with no call running. The
        # next call fails with it, whenever it comes.
        time.sleep(PERIOD / 1000 * 4)
        first = None
        deadline = time.monotonic() + _PATIENCE
        while first is None and time.monotonic() < deadline:
            try:
                app.page
            except AppCodeError as error:
                first = error
            else:
                # A computer under load has not run the timer yet.
                time.sleep(0.05)
        self.assertEqual(first.event, "tick.timer")
        # The error is raised once. The app stands still at it, so the timer
        # does not run again, and a look meets no second error.
        time.sleep(PERIOD / 1000 * 4)
        self.assertEqual(app.page, "home")
        # An action lets the app go on, and the timer meets the error again.
        with self.assertRaises(AppCodeError) as second:
            app.wait(_PATIENCE)
        self.assertGreater(second.exception.time, first.time)

    def test_a_read_and_a_sleep_of_the_line_fail_as_soon_as_the_error_happens(self):
        app = self.real_time_app(fast_demo(self.folder, timer=DIVISION))
        app.line.timeout = _PATIENCE
        for wait in (lambda: app.line.read(1), lambda: app.line.sleep(_PATIENCE)):
            started = time.monotonic()
            with self.assertRaises(AppCodeError):
                wait()
            self.assertLess(time.monotonic() - started, _PATIENCE / 2)

    def test_a_wait_fails_as_soon_as_the_error_happens(self):
        app = self.real_time_app(fast_demo(self.folder, timer=DIVISION))
        started = time.monotonic()
        with self.assertRaises(AppCodeError):
            app.wait(_PATIENCE)
        self.assertLess(time.monotonic() - started, _PATIENCE / 2)


class McuPortTest(FastDemoTestCase):
    """A Python socket is the MCU's program, on the MCU's port of an app on
    real time."""

    def test_the_app_listens_for_the_mcus_program(self):
        app = self.real_time_app(fast_demo(self.folder, timer=COUNTS), mcu_listen=0)
        host, _, port = app.mcu_address.rpartition(":")
        self.assertEqual(host, "127.0.0.1")
        with socket.create_connection((host, int(port)), timeout=_PATIENCE) as program:
            program.sendall(GET_PERIOD)
            first = period_from(self.read_from(program, 8))
        # The program left. The app goes on, and takes the next program.
        with socket.create_connection((host, int(port)), timeout=_PATIENCE) as program:
            deadline = time.monotonic() + _PATIENCE
            second = first
            while second <= first and time.monotonic() < deadline:
                program.sendall(GET_PERIOD)
                second = period_from(self.read_from(program, 8))
            self.assertGreater(second, first)
        self.assertIn(GET_PERIOD, app.received)

    def test_the_app_connects_to_the_mcus_program(self):
        with socket.create_server(("127.0.0.1", 0)) as listening:
            listening.settimeout(_PATIENCE)
            address = "127.0.0.1:%d" % listening.getsockname()[1]
            app = self.real_time_app(fast_demo(self.folder), mcu_connect=address)
            self.assertEqual(app.mcu_address, address)
            program, _ = listening.accept()
            with program:
                program.sendall(GET_PERIOD)
                self.assertEqual(period_from(self.read_from(program, 8)), PERIOD)

    def test_the_line_belongs_to_the_port(self):
        app = self.real_time_app(fast_demo(self.folder), mcu_listen=0)
        said = ("^the screen's serial line belongs to the program on the MCU port %s, so "
                "nothing else can use it$" % app.mcu_address)
        with self.assertRaisesRegex(NxwrightError, said):
            app.line
        with self.assertRaisesRegex(NxwrightError, said):
            with app.emulator(lambda: None):
                pass

    def test_a_port_that_cannot_open(self):
        folder = fast_demo(self.folder)
        with socket.create_server(("127.0.0.1", 0)) as taken:
            port = taken.getsockname()[1]
            with self.assertRaisesRegex(NxwrightError, "^failed to listen on port %d for the "
                                                       "MCU's program: " % port):
                AppSimulation(folder, real_time=True, mcu_listen=port)
        # Nothing listens on that port now.
        with self.assertRaisesRegex(NxwrightError, "^failed to connect to the MCU's program at "
                                                   "127.0.0.1:%d: " % port):
            AppSimulation(folder, real_time=True, mcu_connect="127.0.0.1:%d" % port)


class WithoutRecordingTest(FastDemoTestCase):

    def test_a_simulation_without_a_debugger_records_no_step(self):
        news = []
        live = LiveSimulation(fast_demo(self.folder), notify=lambda kind, body: news.append(kind),
                              record=False)
        self.addCleanup(live.end)
        live.start(stop_on_entry=False)
        pages = []
        live.act(lambda simulation: simulation.serial_input("page settings"))
        live.look(lambda simulation: pages.append(simulation.page))
        deadline = time.monotonic() + _PATIENCE
        while not pages and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(pages, ["settings"])
        self.assertEqual((live.recorder.steps, live.recorder.runs, live.present), ([], [], None))
        self.assertNotIn("stopped", news)


class CommandTestCase(FastDemoTestCase):

    def started(self, app: Path, *options: str):
        """Starts `nxwright simulate` on `app` with `options`, and returns
        its process. The test reads what it prints from `process.stdout`."""
        process = subprocess.Popen(
            [sys.executable, "-m", "nxwright", "simulate", str(app), *options],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            cwd=Path(nxwright.__file__).parent.parent)
        self.addCleanup(process.stderr.close)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.kill)
        return process

    def port_printed(self, process, start: str) -> int:
        """Returns the port of the line that the command prints next, which
        must start with `start`."""
        said = process.stdout.readline()
        self.assertTrue(said.startswith(start + " 127.0.0.1:"), said or process.stderr.read())
        return int(said.strip().rpartition(":")[2])

    def free_port(self) -> int:
        with socket.create_server(("127.0.0.1", 0)) as free:
            return free.getsockname()[1]

    def assert_nothing_listens_on(self, port: int):
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=_PATIENCE).close()


class CommandWithATestTest(CommandTestCase):

    def test_the_mcus_port_opens_and_closes_with_the_app(self):
        mcu_port = self.free_port()
        process = self.started(fast_demo(self.folder), "--listen", "0", "--real-time",
                               "--mcu-listen", str(mcu_port))
        port = self.port_printed(process, "Listening on")
        # No test has started the app yet.
        self.assert_nothing_listens_on(mcu_port)
        test = Program(port)
        self.assertEqual(test.say({"protocol": 1, "role": "test"}), {"protocol": 1})
        self.assertEqual(self.port_printed(process, "MCU port listening on"), mcu_port)
        with socket.create_connection(("127.0.0.1", mcu_port), timeout=_PATIENCE) as program:
            program.sendall(GET_PERIOD)
            self.assertEqual(period_from(self.read_from(program, 8)), PERIOD)
            # The test drives the app meanwhile, but the line is the port's.
            test.call(1, "tap", component="navSettings")
            self.assertEqual(test.call(2, "page"), "settings")
            said = ("the screen's serial line belongs to the program on the MCU port "
                    "127.0.0.1:%d, so nothing else can use it" % mcu_port)
            for number, call, arguments in ((3, "write", {"data": "00"}), (4, "read", {"wait": 0})):
                self.assertEqual(test.say({"id": number, "call": call, "arguments": arguments}),
                                 {"id": number, "error": {"message": said}})
        test.close()
        # The app ended with its test, and so did the port. The next test
        # gets both again.
        test = Program(port)
        self.addCleanup(test.close)
        self.assertEqual(test.say({"protocol": 1, "role": "test"}), {"protocol": 1})
        self.assertEqual(self.port_printed(process, "MCU port listening on"), mcu_port)
        self.assertEqual(test.call(1, "page"), "home")

    def test_a_wait_on_real_time_takes_that_long(self):
        process = self.started(fast_demo(self.folder, timer=SENDS), "--listen", "0",
                               "--real-time")
        test = Program(self.port_printed(process, "Listening on"))
        self.addCleanup(test.close)
        test.say({"protocol": 1, "role": "test"})
        started = time.monotonic()
        test.call(1, "wait", seconds=0.3)
        self.assertGreaterEqual(time.monotonic() - started, 0.3)
        self.assertEqual(test.call(2, "read", wait=_PATIENCE)["data"][:5], "41 42")


class ServerTest(CommandTestCase):

    def test_an_app_whose_test_is_lost_as_it_starts_is_closed(self):
        # The server fails between the app's start and its first answer, the
        # same as when the test has gone by then. The app must not be left
        # running, with its MCU port.
        def lost(app):
            raise OSError("the test is gone")
        mcu_port = self.free_port()
        server = SimulationServer(fast_demo(self.folder), real_time=True, mcu_listen=mcu_port,
                                  started=lost)
        self.addCleanup(server.close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        test = Program(server.port)
        self.addCleanup(test.close)
        test.send({"protocol": 1, "role": "test"})
        self.assertTrue(test.ended())
        self.assert_nothing_listens_on(mcu_port)


class CommandWithoutATestTest(CommandTestCase):

    def test_the_app_runs_before_and_between_the_mcus_programs(self):
        process = self.started(fast_demo(self.folder, timer=COUNTS), "--real-time",
                               "--mcu-listen", "0")
        port = self.port_printed(process, "MCU port listening on")
        self.assertEqual(process.stdout.readline(), "The app is running\n")
        # The timer runs before any program has connected.
        time.sleep(PERIOD / 1000 * 4)
        periods = []
        for _ in range(2):
            with socket.create_connection(("127.0.0.1", port), timeout=_PATIENCE) as program:
                deadline = time.monotonic() + _PATIENCE
                while time.monotonic() < deadline:
                    program.sendall(GET_PERIOD)
                    period = period_from(self.read_from(program, 8))
                    if period > max(periods, default=PERIOD):
                        break
                periods.append(period)
        self.assertGreater(periods[0], PERIOD)
        self.assertGreater(periods[1], periods[0])

    def test_the_command_connects_to_the_mcus_program(self):
        with socket.create_server(("127.0.0.1", 0)) as listening:
            listening.settimeout(_PATIENCE)
            address = "127.0.0.1:%d" % listening.getsockname()[1]
            process = self.started(fast_demo(self.folder), "--real-time", "--mcu-connect",
                                   address)
            program, _ = listening.accept()
            with program:
                self.assertEqual(process.stdout.readline(), "MCU port connected to %s\n" % address)
                program.sendall(GET_PERIOD)
                self.assertEqual(period_from(self.read_from(program, 8)), PERIOD)

    def test_an_error_of_the_apps_code_is_printed_and_ends_the_command(self):
        app = fast_demo(self.folder, timer=DIVISION)
        process = self.started(app, "--real-time", "--mcu-listen", "0")
        port = self.port_printed(process, "MCU port listening on")
        with socket.create_connection(("127.0.0.1", port), timeout=_PATIENCE) as program:
            program.settimeout(_PATIENCE)
            # The MCU's program sees its line close.
            while program.recv(100):
                pass
        self.assertEqual(process.wait(_PATIENCE), 1)
        self.assertEqual(process.stdout.read(), "The app is running\n")
        self.assertEqual(process.stderr.read(),
                         "nxwright simulate: %s:%d (tick.timer): the app's code stopped with an "
                         "error: ZeroDivisionError\n"
                         % (app / "pages" / "home.nx", line_of(app, DIVISION)))

    def test_the_options_that_do_not_go_together(self):
        for options, said in (
                ([], "missing port for a test. Pass --listen, or pass --real-time to run the app "
                     "without a test."),
                (["--listen", "0", "--mcu-listen", "0"], "--mcu-listen requires --real-time"),
                (["--listen", "0", "--mcu-connect", "127.0.0.1:7000"],
                 "--mcu-connect requires --real-time"),
                (["--real-time", "--mcu-listen", "0", "--mcu-connect", "127.0.0.1:7000"],
                 "pass --mcu-listen or --mcu-connect, not both"),
                (["--real-time", "--mcu-listen", "65536"],
                 "--mcu-listen must be a port between 0 and 65535"),
                (["--real-time", "--mcu-connect", "nowhere"],
                 "'nowhere' is not an address. Please provide a host and a port number, such as "
                 "127.0.0.1:7000")):
            with self.subTest(options=options):
                output, errors = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    code = main(["simulate", str(APP), *options])
                self.assertEqual((code, output.getvalue(), errors.getvalue()),
                                 (1, "", "nxwright simulate: %s\n" % said))


CPP_FIRMWARE = """\
#include <stdio.h>
#include <string.h>

#include "nxwright_mcu_pc.h"
#include "screen.h"

// A firmware compiled for a PC: it sets the title, and asks for it back.
int main() {
  nxwright::mcu::SimulatorLine line;
  if (!line.Open()) {
    printf("%s\\n", line.error().c_str());
    return 1;
  }
  uint8_t buffer[64];
  size_t length = nxwright::mcu::SetText(buffer, sizeof buffer, nxwright::screen::home::title,
                                         "txt", "Kitchen");
  line.Write(buffer, length);
  length = nxwright::mcu::Get(buffer, sizeof buffer, nxwright::screen::home::title, "txt");
  line.Write(buffer, length);
  uint8_t reply[64];
  size_t count = 0;
  while (nxwright::mcu::MessageLength(reply, count) == 0) {
    const int read = line.Read(reply + count, sizeof reply - count, 30000);
    if (read <= 0) {
      printf("no reply: %s\\n", line.error().c_str());
      return 1;
    }
    count += static_cast<size_t>(read);
  }
  nxwright::mcu::Message message;
  if (!nxwright::mcu::Decode(reply, nxwright::mcu::MessageLength(reply, count), &message)) {
    return 1;
  }
  printf("%.*s\\n", static_cast<int>(message.length),
         reinterpret_cast<const char*>(message.data));
  return 0;
}
"""


class CppFirmwareTest(CommandTestCase, CppTestCase):

    def setUp(self):
        CppTestCase.setUp(self)
        self.app = fast_demo(self.folder)
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main(["generate", "cpp", str(self.app), "-o", str(self.folder / "screen.h")])
        self.assertEqual(code, 0, errors.getvalue())

    def test_a_firmware_compiled_for_a_pc_talks_to_the_app(self):
        done, program = self.compiled(CPP_FIRMWARE, [LIBRARY_FOLDER, self.folder], sockets=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        process = self.started(self.app, "--real-time", "--mcu-listen", "0")
        port = self.port_printed(process, "MCU port listening on")
        ran = subprocess.run([str(program)], capture_output=True, text=True, timeout=_PATIENCE,
                             env={**os.environ,
                                  "NXWRIGHT_MCU": "127.0.0.1:%d" % port})
        self.assertEqual((ran.returncode, ran.stdout), (0, "Kitchen\n"), ran.stderr)


if __name__ == "__main__":
    unittest.main()
