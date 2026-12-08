"""`nxwright simulate` (nxwright/testing/simulation_server.py): the app of a
source folder, running for a program that connects to it and drives it with
JSON messages, and the C++ test library that does so for a firmware's tests
(nxwright/mcu/cpp/nxwright_testing.h).

The C++ tests need a C++ compiler and the header of nlohmann/json
(tests/cpp_compiler.py), and are skipped without them."""
import base64
import contextlib
import io
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

import nxwright
from nxwright.cli import main
from nxwright.source.generate_cpp import LIBRARY_FOLDER
from nxwright.testing.simulation_server import CALLS, PROTOCOL, SimulationServer
from tests.cpp_compiler import CppTestCase
from tests.test_app_simulation import APP

_PATIENCE = 30
# What the tests write into the demo's page home. Each second, the timer's
# event sends the bytes 41 42 on the serial line, and a release of the
# button modeHeat divides by zero.
SENDS = "printh 41 42"
DIVISION = "tick.tim = 1 / (tick.tim - tick.tim)"


def demo_copy(folder: Path) -> Path:
    """Returns a copy of the demo's app in `folder`, with SENDS in its
    timer's event and DIVISION in the release of modeHeat."""
    app = folder / "app"
    shutil.copytree(APP, app)
    path = app / "pages" / "home.nx"
    text = path.read_text(encoding="utf-8")
    for heading, code in (("on tick.timer:", SENDS), ("on modeHeat.up:", DIVISION)):
        if text.count(heading + "\n") != 1:
            raise AssertionError("the demo has no event %s" % heading)
        text = text.replace(heading + "\n", "%s\n  %s\n" % (heading, code))
    path.write_text(text, encoding="utf-8")
    return app


class Program:
    """A program connected to a simulation, which says one message and
    reads its answer."""

    def __init__(self, port: int):
        self._connection = socket.create_connection(("127.0.0.1", port), timeout=_PATIENCE)
        self._file = self._connection.makefile("rwb")
        self.said = []      # each message, then its answer, as the bytes that travelled

    def say(self, message) -> dict:
        """Sends `message`, a dict, or bytes as they are, and returns the
        answer."""
        line = self.send(message)
        answer = self._file.readline()
        self.said += [line, answer]
        return json.loads(answer)

    def send(self, message) -> bytes:
        """Sends `message`, a dict, or bytes as they are, without reading
        an answer. Returns the bytes sent, without their line feed."""
        line = message if isinstance(message, bytes) else json.dumps(message).encode("utf-8")
        self._file.write(line + b"\n")
        self._file.flush()
        return line

    def call(self, number: int, call: str, /, **arguments):
        """Makes the call `call`, and returns its result. The call must
        succeed."""
        answer = self.say({"id": number, "call": call, "arguments": arguments})
        if answer != {"id": number, "result": answer.get("result")}:
            raise AssertionError(answer)
        return answer["result"]

    def ended(self) -> bool:
        """Whether the simulation ended the connection."""
        return self._file.readline() == b""

    def close(self):
        self._file.close()
        self._connection.close()


class ServerTestCase(unittest.TestCase):
    """A server on a copy of the demo (demo_copy), on a free port."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._folder.cleanup)
        cls.app = demo_copy(Path(cls._folder.name))
        cls.server = SimulationServer(cls.app)
        cls.addClassCleanup(cls.server.close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    def connected(self, greet: bool = True) -> Program:
        program = Program(self.server.port)
        self.addCleanup(program.close)
        if greet:
            self.assertEqual(program.say({"protocol": PROTOCOL, "role": "test"}),
                             {"protocol": PROTOCOL})
        return program


class ProtocolTest(ServerTestCase):

    def test_the_first_message_and_its_answer(self):
        program = self.connected(greet=False)
        self.assertEqual(program.say({"protocol": 1, "role": "test"}), {"protocol": 1})
        self.assertEqual(program.call(1, "page"), "home")

    def test_a_version_that_the_simulation_does_not_know(self):
        program = self.connected(greet=False)
        self.assertEqual(program.say({"protocol": 2, "role": "test"}), {
            "protocol": 1, "error": {"message": "this simulation uses version 1 of the "
                                                "protocol, not version 2"}})
        self.assertTrue(program.ended())

    def test_a_first_message_that_is_not_a_greeting(self):
        for first, message in (
                (b"hello", 'the first message must be a JSON object that gives the '
                           'protocol\'s version, such as {"protocol": 1, "role": "test"}'),
                (b'{"protocol": 1, "role": "mcu"}', 'the role of a program must be "test", '
                                                     'not "mcu"')):
            with self.subTest(first=first):
                program = self.connected(greet=False)
                self.assertEqual(program.say(first),
                                 {"protocol": 1, "error": {"message": message}})
                self.assertTrue(program.ended())

    def test_the_touches(self):
        program = self.connected()
        self.assertIsNone(program.call(1, "tap", component="navSettings"))
        self.assertEqual(program.call(2, "page"), "settings")
        # By the page's ID and the component's ID: navHome is component 3.
        program.call(3, "tap", page=3, id=3)
        self.assertEqual(program.call(4, "page"), "home")
        [day] = [entry for entry in program.call(5, "components") if entry["name"] == "navDay"]
        program.call(6, "press_at", x=day["x"] + 5, y=day["y"] + 5)
        program.call(7, "move", x=day["x"] + 6, y=day["y"] + 5)
        program.call(8, "release")
        self.assertEqual(program.call(9, "page"), "day")
        program.call(10, "send", instruction="page home")
        program.call(11, "press", component="modeCool")
        program.call(12, "release")

    def test_time_and_the_looks(self):
        program = self.connected()
        # The demo's timer shows the screen's clock again each second. Two
        # minutes later the clock always differs, at any time of day.
        before = program.call(1, "value", name="clock.txt")
        program.call(2, "wait", seconds=120)
        self.assertNotEqual(program.call(3, "value", name="clock.txt"), before)
        self.assertEqual(program.call(4, "values", names=["title.txt"]),
                         {"title.txt": "Living room"})
        self.assertIn("title.txt", program.call(5, "values"))
        shown = program.call(6, "screen")
        self.assertEqual(shown["page"], "home")
        self.assertTrue(base64.b64decode(shown["png"]).startswith(b"\x89PNG"))
        self.assertNotIn("png", program.call(7, "screen", picture=False))
        self.assertEqual(set(program.call(8, "log")[0]), {"number", "time", "line"})
        self.assertEqual(program.call(9, "generators"), [])
        program.call(10, "set_input", pin=0, level=1)
        program.call(11, "set_inputs", levels={"1": 0})
        program.call(12, "start_again")
        self.assertEqual(program.call(13, "page"), "home")

    def test_the_serial_lines_bytes_in_order(self):
        program = self.connected()
        get = b"get title.txt\xff\xff\xff"
        program.call(1, "write", data=get.hex(" "))
        program.call(2, "write", data=b"get tick.tim\xff\xff\xff".hex())
        self.assertEqual(bytes.fromhex(program.call(3, "read", wait=0)["data"]),
                         b"\x70Living room\xff\xff\xff\x71\xe8\x03\x00\x00\xff\xff\xff")
        self.assertEqual(program.call(4, "read", wait=0), {"data": ""})

    def test_a_read_waits_while_the_apps_time_passes(self):
        # The timer's event sends two bytes each second. No call lets time
        # pass but the read itself.
        program = self.connected()
        self.assertEqual(program.call(1, "read", wait=0.5), {"data": ""})
        self.assertEqual(program.call(2, "read", wait=5), {"data": "41 42"})
        self.assertEqual(program.call(3, "read", wait=5), {"data": "41 42"})

    def test_an_error_of_the_apps_code(self):
        program = self.connected()
        program.call(1, "press", component="modeHeat")
        answer = program.say({"id": 2, "call": "release"})
        line = (self.app / "pages" / "home.nx").read_text(encoding="utf-8").split("\n").index(
            "  " + DIVISION) + 1
        self.assertEqual(answer, {"id": 2, "error": {
            "message": "pages/home.nx:%d (modeHeat.up): the app's code stopped with an error: "
                       "ZeroDivisionError" % line,
            "app_code": {"kind": "ZeroDivisionError", "file": "pages/home.nx", "line": line,
                         "event": "modeHeat.up", "time": 0.0}}})
        # The app goes on with the next call.
        self.assertEqual(program.call(3, "page"), "home")

    def test_a_call_that_cannot_be_run(self):
        program = self.connected()
        for message, said in (
                ({"id": 1, "call": "fly"}, 'unknown call "fly"'),
                ({"id": 1, "call": ["tap"]}, 'unknown call ["tap"]'),
                ({"id": 1}, "unknown call null"),
                ({"id": 2, "call": "tap", "arguments": {"component": 5}},
                 "`component` must be text"),
                ({"id": 3, "call": "tap", "arguments": {"component": "nothere"}},
                 "the page shown, `home`, has no component `nothere`"),
                ({"id": 4, "call": "wait", "arguments": {"seconds": -1}},
                 "`seconds` must be a number of seconds, 0 or more"),
                (b'{"id": 4, "call": "wait", "arguments": {"seconds": Infinity}}',
                 "`seconds` must be a number of seconds, 0 or more"),
                # Half of a pair of UTF-16 units, which UTF-8 cannot write.
                (b'{"id": 4, "call": "tap", "arguments": {"component": "\\ud800"}}',
                 "the page shown, `home`, has no component `\ud800`"),
                ({"id": 5, "call": "write", "arguments": {"data": "zz"}},
                 '`data` must be bytes in hexadecimal, such as "70 61 ff"'),
                ({"id": 6, "call": "page", "arguments": []}, "`arguments` must be a JSON object"),
                ({"id": 7, "call": "values", "arguments": {"names": "title"}},
                 "`names` must be a list of names, or be left out for every name")):
            with self.subTest(message=message):
                number = json.loads(message)["id"] if isinstance(message, bytes) else message["id"]
                self.assertEqual(program.say(message), {"id": number, "error": {"message": said}})
        self.assertEqual(program.say(b"not json"), {
            "id": None, "error": {"message": "a message must be one JSON object on one line"}})
        # The connection is still good.
        self.assertEqual(program.call(8, "page"), "home")

    def test_an_argument_of_any_kind_gets_an_answer(self):
        # Whatever a program sends as an argument, the simulation answers,
        # and serves the next call.
        arguments = ("component", "page", "id", "x", "y", "seconds", "instruction", "pin",
                     "level", "levels", "settings", "number", "name", "names", "picture",
                     "after", "data", "wait")
        values = (None, True, 1.5, -1, 10 ** 30, "x", [], [[]], {}, {"x": []})
        program = self.connected()
        number = 0
        for call in sorted(CALLS):
            for value in values:
                number += 1
                given = dict.fromkeys(arguments, value)
                if value == 10 ** 30:
                    # A wait of that length is one the app would really make.
                    given.update(seconds=0, wait=0)
                answer = program.say({"id": number, "call": call, "arguments": given})
                self.assertEqual(answer["id"], number, (call, value))
            # A call that started something leaves the app as the next call
            # expects it.
            program.say({"id": 0, "call": "release"})
        self.assertEqual(program.call(number + 1, "page"), "home")

    def test_a_version_of_another_kind_than_a_whole_number(self):
        for version in (True, 1.0, "1", None):
            with self.subTest(version=version):
                program = self.connected(greet=False)
                answer = program.say({"protocol": version, "role": "test"})
                self.assertEqual(answer["protocol"], 1)
                self.assertIn("error", answer)
                self.assertTrue(program.ended())

    def test_each_program_gets_the_app_started_afresh(self):
        first = self.connected()
        first.call(1, "tap", component="navSettings")
        first.call(2, "wait", seconds=30)
        first.close()
        second = self.connected()
        self.assertEqual(second.call(1, "page"), "home")
        self.assertEqual(second.call(2, "read", wait=0), {"data": ""})

    def test_a_second_program_waits_for_the_first_to_leave(self):
        first = self.connected()
        second = Program(self.server.port)
        self.addCleanup(second.close)
        answers = []
        waiting = threading.Thread(
            target=lambda: answers.append(second.say({"protocol": 1, "role": "test"})))
        waiting.start()
        waiting.join(0.5)
        self.assertEqual(answers, [])
        first.close()
        waiting.join(_PATIENCE)
        self.assertEqual(answers, [{"protocol": 1}])

    def test_two_runs_give_the_same_messages(self):
        def run() -> list:
            program = self.connected()
            program.call(1, "wait", seconds=2.5)
            program.call(2, "tap", component="modeCool")
            program.call(3, "read", wait=0)
            program.call(4, "value", name="title.txt")
            program.call(5, "write", data=b"get tick.tim\xff\xff\xff".hex())
            program.call(6, "read", wait=1)
            program.close()
            return program.said
        first = run()
        self.assertEqual(run(), first)
        self.assertEqual(json.loads(first[7]), {"id": 3, "result": {"data": "41 42 41 42"}})


class CommandTest(unittest.TestCase):
    """The command prints the port it listens on, and takes --define."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = Path(folder.name) / "app"
        shutil.copytree(APP, self.app)

    def started(self, *options: str):
        """Starts the command on the copy of the demo, on a free port.
        Returns (its process, the port it printed)."""
        process = subprocess.Popen(
            [sys.executable, "-m", "nxwright", "simulate", str(self.app), "--listen", "0",
             *options],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            cwd=Path(nxwright.__file__).parent.parent)
        self.addCleanup(process.stderr.close)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.kill)
        said = process.stdout.readline()
        self.assertRegex(said, r"^Listening on 127\.0\.0\.1:\d+\n$", process.stderr)
        return process, int(said.strip().rpartition(":")[2])

    def test_the_command_serves_a_program(self):
        _, port = self.started()
        program = Program(port)
        self.addCleanup(program.close)
        self.assertEqual(program.say({"protocol": 1, "role": "test"}), {"protocol": 1})
        self.assertEqual(program.call(1, "value", name="title.txt"), "Living room")

    def test_a_define_given_to_the_command(self):
        # The demo's title takes its colour from the define TEXT. Pure red is
        # 63488 as the screen stores a colour.
        _, port = self.started("--define", "TEXT=#ff0000")
        program = Program(port)
        self.addCleanup(program.close)
        program.say({"protocol": 1, "role": "test"})
        self.assertEqual(program.call(1, "value", name="title.pco"), 63488)

    def run_command(self, arguments: list) -> tuple:
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main(arguments)
        return code, output.getvalue(), errors.getvalue()

    def test_a_folder_that_is_not_a_source_folder(self):
        code, _, errors = self.run_command(["simulate", str(self.app.parent), "--listen", "0"])
        self.assertEqual((code, errors), (1, "nxwright simulate: %s has no app.toml\n"
                                          % self.app.parent))

    def test_the_command_can_be_stopped(self):
        # The interrupt stands in for Ctrl+C. It arrives while the command
        # waits for a program, and then while it waits for a program's next
        # message.
        script = (
            "import socket, sys, threading, _thread\n"
            "from nxwright.cli import main\n"
            "from nxwright.testing import simulation_server\n"
            "def connect_then_interrupt(port):\n"
            "    if sys.argv[2] == 'connected':\n"
            "        connection = socket.create_connection(('127.0.0.1', port))\n"
            "        connection.sendall(b'{\"protocol\": 1, \"role\": \"test\"}\\n')\n"
            "        connection.recv(100)\n"
            "    threading.Timer(1, _thread.interrupt_main).start()\n"
            "listen = simulation_server.SimulationServer.__init__\n"
            "def listening(self, *given, **options):\n"
            "    listen(self, *given, **options)\n"
            "    threading.Thread(target=connect_then_interrupt, args=(self.port,)).start()\n"
            "simulation_server.SimulationServer.__init__ = listening\n"
            "sys.exit(main(['simulate', sys.argv[1], '--listen', '0']))\n")
        for state in ("waiting", "connected"):
            with self.subTest(state=state):
                done = subprocess.run([sys.executable, "-c", script, str(self.app), state],
                                      capture_output=True, text=True, timeout=_PATIENCE,
                                      cwd=Path(nxwright.__file__).parent.parent)
                self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_port_that_cannot_be_listened_on(self):
        code, _, errors = self.run_command(["simulate", str(self.app), "--listen", "65536"])
        self.assertEqual((code, errors), (1, "nxwright simulate: --listen must be a port between "
                                             "0 and 65535\n"))
        with socket.create_server(("127.0.0.1", 0)) as taken:
            port = taken.getsockname()[1]
            code, _, errors = self.run_command(["simulate", str(self.app), "--listen", str(port)])
        self.assertEqual(code, 1)
        self.assertTrue(errors.startswith("nxwright simulate: failed to listen on port %d: "
                                          % port), errors)

    def test_an_app_that_does_not_start(self):
        (self.app / "pages" / "home.nx").write_text("on home.load:\n  nothing.val = 1\n",
                                                    encoding="utf-8")
        _, port = self.started()
        program = Program(port)
        self.addCleanup(program.close)
        answer = program.say({"protocol": 1, "role": "test"})
        self.assertEqual(answer["protocol"], 1)
        self.assertIn("home.nx", answer["error"]["message"])
        self.assertTrue(program.ended())


CPP_PROGRAM = """\
#include <stdio.h>
#include <string.h>

#include "nxwright_testing.h"
#include "screen.h"

static int failures = 0;

static void Check(bool passed, const char* what) {
  if (!passed) {
    printf("FAILED: %s\\n", what);
    ++failures;
  }
}

// A small piece of firmware, written for any line with Write and Read. It
// asks the screen for the title's text, and waits for the answer.
template <typename LineType>
static bool TitleIs(LineType& line, const char* expected) {
  uint8_t buffer[64];
  const size_t length =
      nxwright::mcu::Get(buffer, sizeof buffer, nxwright::screen::home::title, "txt");
  line.Write(buffer, length);
  uint8_t reply[64];
  size_t count = 0;
  while (nxwright::mcu::MessageLength(reply, count) == 0) {
    const int read = line.Read(reply + count, sizeof reply - count, 1000);
    if (read <= 0) return false;
    count += static_cast<size_t>(read);
  }
  nxwright::mcu::Message message;
  return nxwright::mcu::Decode(reply, nxwright::mcu::MessageLength(reply, count), &message) &&
         message.kind == nxwright::mcu::MessageKind::kText &&
         message.length == strlen(expected) && memcmp(message.data, expected, message.length) == 0;
}

static void Test(const char* address) {
  nxwright::testing::Simulation app(address);
  Check(app.Page() == "home", "the page shown at the start");
  app.Tap(nxwright::screen::home::navSettings);
  Check(app.Page() == "settings", "a tap by an entry of the header");
  app.Tap("navHome");
  Check(app.Page() == "home", "a tap by a name");

  Check(TitleIs(app.line(), "Living room"), "the firmware's question and the screen's answer");

  // The timer's event sends 41 42 each second. Only the read lets the
  // app's time pass here.
  uint8_t bytes[8];
  Check(app.line().Read(bytes, sizeof bytes, 100) == 0, "a read whose wait is too short");
  Check(app.line().Read(bytes, sizeof bytes, 5000) == 2 && bytes[0] == 0x41 && bytes[1] == 0x42,
        "a read that waits while the app's time passes");

  const nlohmann::json clock = app.Value("clock.txt");
  app.Wait(120);
  Check(app.Value("clock.txt") != clock, "a wait lets the timers run");
  Check(app.Value("title.txt") == "Living room", "a text value");

  bool refused = false;
  try {
    app.Tap("nothere");
  } catch (const nxwright::testing::AppCodeError&) {
  } catch (const nxwright::testing::Error& error) {
    refused = strstr(error.what(), "has no component `nothere`") != nullptr;
  }
  Check(refused, "a component that the page shown does not have");

  bool stopped = false;
  try {
    app.Tap(nxwright::screen::home::modeHeat);
  } catch (const nxwright::testing::AppCodeError& error) {
    stopped = error.kind == "ZeroDivisionError" && error.file == "pages/home.nx" &&
              error.line > 0 && error.event == "modeHeat.up";
  }
  Check(stopped, "an error of the app's code, with its parts");
  Check(app.Page() == "home", "the app goes on after the error");

  // Nothing is sent on the page about, so a read without limit fails.
  app.Send("page about");
  while (app.line().Read(bytes, sizeof bytes, 0) > 0) {
  }
  Check(app.line().most_wait_seconds() == 600, "the limit of a read without limit");
  app.line().set_most_wait_seconds(3);
  bool failed = false;
  try {
    app.line().Read(bytes, sizeof bytes, -1);
  } catch (const nxwright::testing::Error& error) {
    failed = strcmp(error.what(), "the screen sent nothing in 3 seconds of the app's time, and "
                                  "the read has no time limit. Please give the read a time "
                                  "limit.") == 0;
  }
  Check(failed, "a read without limit that gets no byte");
}

int main(int argc, char** argv) {
  if (argc < 2) return 2;
  try {
    Test(argv[1]);
  } catch (const std::exception& error) {
    printf("FAILED: %s\\n", error.what());
    ++failures;
  }
  printf("%d failures\\n", failures);
  return failures == 0 ? 0 : 1;
}
"""


class CppTestLibraryTest(ServerTestCase, CppTestCase):
    """A C++ test drives the app through the library, with a generated
    header, and a small piece of firmware talks to the screen on its line."""

    def setUp(self):
        CppTestCase.setUp(self)
        self.require_json()
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main(["generate", "cpp", str(self.app), "-o", str(self.folder / "screen.h")])
        self.assertEqual(code, 0, errors.getvalue())

    def test_a_cpp_test_drives_the_app(self):
        done, program = self.compiled(CPP_PROGRAM, [LIBRARY_FOLDER, self.folder], sockets=True,
                                      json=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        ran = subprocess.run([str(program), "127.0.0.1:%d" % self.server.port],
                             capture_output=True, text=True, timeout=_PATIENCE)
        self.assertEqual((ran.returncode, ran.stdout), (0, "0 failures\n"), ran.stderr)

    def test_a_build_without_the_json_library(self):
        done, _ = self.compiled(CPP_PROGRAM, [LIBRARY_FOLDER, self.folder], sockets=True)
        if done.returncode == 0:
            self.skipTest("the compiler finds nlohmann/json by itself")
        self.assertIn("nxwright_testing.h requires the JSON library nlohmann/json",
                      done.stdout + done.stderr)

    def test_a_simulation_that_is_not_there(self):
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        done, program = self.compiled(CPP_PROGRAM, [LIBRARY_FOLDER, self.folder], sockets=True,
                                      json=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        ran = subprocess.run([str(program), "127.0.0.1:%d" % port], capture_output=True,
                             text=True, timeout=_PATIENCE)
        self.assertEqual(ran.returncode, 1)
        self.assertTrue(ran.stdout.startswith(
            "FAILED: could not connect to the simulation at 127.0.0.1:%d: " % port), ran.stdout)


if __name__ == "__main__":
    unittest.main()
