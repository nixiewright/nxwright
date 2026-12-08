"""nxwright's C++ MCU library (nxwright/mcu/cpp/) and the C++ outputs of
`nxwright generate` (source/generate_cpp.py).

The tests that compile a program need a C++ compiler (tests/cpp_compiler.py),
and are skipped without one. tests/mcu_scenarios.json has the exact bytes
of each operation, which the Python library gives too
(tests/test_mcu_objects.py)."""
import contextlib
import io
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import unittest

from nxwright.cli import main
from nxwright.mcu import END
from nxwright.source.generate_cpp import LIBRARY_FOLDER, MARK
from tests.cpp_compiler import CppTestCase
from tests.test_mcu_names import HEADER, PAGE0, SECOND, McuNameTestCase
from tests.test_mcu_objects import data, scenarios

CORE = LIBRARY_FOLDER / "nxwright_mcu.h"

# The start of every test program: the library, and a check that counts
# its failures.
PROGRAM_START = """\
#include <stdio.h>
#include <string.h>

#include "nxwright_mcu.h"

static int failures = 0;

// The helpers are inline, so that a program that does not use one of them
// compiles without a warning.
inline void Check(bool passed, const char* what) {
  if (!passed) {
    printf("FAILED: %s\\n", what);
    ++failures;
  }
}

inline bool Same(const uint8_t* left, size_t left_length, const uint8_t* right,
                 size_t right_length) {
  return left_length == right_length && memcmp(left, right, left_length) == 0;
}
"""
PROGRAM_END = """\
  printf("%d failures\\n", failures);
  return failures == 0 ? 0 : 1;
}
"""


def byte_array(name: str, content: bytes) -> str:
    """Returns the C++ lines that define the bytes `content` as the array
    `name`, with their count as `name`_length. The array ends with one more
    byte, because C++ has no array without elements."""
    return ("  const uint8_t %s[] = {%s0};\n  const size_t %s_length = %d;\n"
            % (name, "".join("0x%02x, " % byte for byte in content), name, len(content)))


def number_literal(value: int) -> str:
    """Returns `value` as C++ writes an int32_t. The lowest one has no
    literal of its own."""
    return "(-2147483647 - 1)" if value == -2147483648 else "%d" % value


def scenario_program() -> str:
    """Returns a C++ program that runs every scenario of the scenario file
    on the library's core, and exits with 1 if one of them fails."""
    lines = [PROGRAM_START, "int main() {\n  uint8_t buffer[256];\n"]
    found = scenarios()
    for number, scenario in enumerate(found["instructions"]):
        target = "nxwright::ScreenObjectId{%d, %d}" % (scenario["page"], scenario["id"])
        attribute = '"%s"' % scenario["attribute"]
        if scenario["operation"] == "set_number":
            call = "nxwright::mcu::SetNumber(buffer, sizeof buffer, %s, %s, %s)" % (
                target, attribute, number_literal(scenario["number"]))
            setup = ""
        elif scenario["operation"] == "set_text":
            setup = byte_array("text", data(scenario["text"]))
            call = ("nxwright::mcu::SetText(buffer, sizeof buffer, %s, %s, "
                    "reinterpret_cast<const char*>(text), text_length)" % (target, attribute))
        else:
            call = "nxwright::mcu::Get(buffer, sizeof buffer, %s, %s)" % (target, attribute)
            setup = ""
        lines.append("  {\n" + setup + "    const size_t length = %s;\n" % call)
        if scenario.get("error"):
            lines.append('    Check(length == 0, "instruction %d fails");\n  }\n' % number)
        else:
            lines.append(byte_array("expected", data(scenario["bytes"]))
                         + '    Check(Same(buffer, length, expected, expected_length), '
                         '"instruction %d");\n  }\n' % number)
    for number, scenario in enumerate(found["streams"]):
        lines.append("  {\n" + byte_array("stream", data(scenario["bytes"]))
                     + "    size_t place = 0;\n    size_t length = 0;\n")
        for message in scenario["messages"]:
            lines.append(
                "    {\n" + byte_array("message", data(message))
                + "      length = nxwright::mcu::MessageLength(stream + place, stream_length - "
                "place);\n"
                + '      Check(Same(stream + place, length, message, message_length), '
                '"stream %d, a message");\n      place += length;\n    }\n' % number)
        lines.append(
            byte_array("rest", data(scenario["rest"]))
            + "    Check(nxwright::mcu::MessageLength(stream + place, stream_length - place) "
            '== 0, "stream %d, no message is left");\n' % number
            + '    Check(Same(stream + place, stream_length - place, rest, rest_length), '
            '"stream %d, the rest");\n    (void)length;\n  }\n' % number)
    for number, scenario in enumerate(found["messages"]):
        lines.append("  {\n" + byte_array("message", data(scenario["bytes"]))
                     + "    nxwright::mcu::Message decoded;\n"
                     "    const bool whole = nxwright::mcu::Decode(message, message_length, "
                     "&decoded);\n")
        what = '"message %d"' % number
        if scenario.get("error"):
            lines.append("    Check(!whole, %s);\n  }\n" % what)
            continue
        if "touch" in scenario:
            touch = scenario["touch"]
            test = ("decoded.kind == nxwright::mcu::MessageKind::kTouch && decoded.object == "
                    "nxwright::ScreenObjectId{%d, %d} && decoded.pressed == %s"
                    % (touch["page"], touch["id"], "true" if touch["pressed"] else "false"))
        elif "page_shown" in scenario:
            test = ("decoded.kind == nxwright::mcu::MessageKind::kPageShown && decoded.object "
                    "== nxwright::ScreenObjectId{%d, 0}" % scenario["page_shown"])
        elif "number" in scenario:
            test = ("decoded.kind == nxwright::mcu::MessageKind::kNumber && decoded.number == "
                    "%s" % number_literal(scenario["number"]))
        else:
            kind, content = ("kText", scenario["text"]) if "text" in scenario else (
                "kOther", scenario["other"]["data"])
            lines.append(byte_array("content", data(content)))
            test = ("decoded.kind == nxwright::mcu::MessageKind::%s && Same(decoded.data, "
                    "decoded.length, content, content_length)" % kind)
            if kind == "kOther":
                test += " && decoded.code == 0x%02x" % scenario["other"]["code"]
        lines.append("    Check(whole && %s, %s);\n  }\n" % (test, what))
    return "".join(lines) + PROGRAM_END


class CoreTest(CppTestCase):
    """The core gives the bytes of every scenario, the same as the Python
    library."""

    def test_the_scenarios(self):
        output = self.run_program(scenario_program(), [LIBRARY_FOLDER])
        self.assertEqual(output, "0 failures\n")

    def test_a_buffer_that_is_too_small(self):
        # p[1].b[5].val=30 and its FF FF FF are 19 bytes.
        program = PROGRAM_START + """\
int main() {
  uint8_t buffer[32];
  const nxwright::ScreenObjectId object = {1, 5};
  Check(nxwright::mcu::SetNumber(buffer, 19, object, "val", 30) == 19, "it fits exactly");
  Check(nxwright::mcu::SetNumber(buffer, 18, object, "val", 30) == 0, "one byte short");
  Check(nxwright::mcu::SetNumber(buffer, 0, object, "val", 30) == 0, "no room at all");
  Check(nxwright::mcu::SetText(buffer, 18, object, "txt", "Hello") == 0, "a text too long");
  Check(nxwright::mcu::Get(buffer, 5, object, "txt") == 0, "a get too long");
  // p[1].b[5].txt="Hi" and its FF FF FF are 21 bytes.
  Check(nxwright::mcu::SetText(buffer, 32, object, "txt", "Hi") == 21, "a text that ends "
        "with a zero byte");
  Check(nxwright::mcu::SetText(buffer, 20, object, "txt", "Hi") == 0, "that text, one byte "
        "short");
""" + PROGRAM_END
        self.assertEqual(self.run_program(program, [LIBRARY_FOLDER]), "0 failures\n")


PC_PROGRAM = """\
#include <stdio.h>
#include <stdlib.h>

#include "nxwright_mcu_pc.h"

// Sets a number, waits for one message, and says what it was. Then reads
// once more with a short wait, asks for a number, and reads until the line
// closes. Its one argument, if any, is the port to listen on.
int main(int argc, char** argv) {
  nxwright::mcu::SimulatorLine line;
  if (!line.Open(argc > 1 ? atoi(argv[1]) : 0)) {
    printf("not open: %s\\n", line.error().c_str());
    return 2;
  }
  const nxwright::ScreenObjectId object = {1, 5};
  uint8_t buffer[64];
  size_t length = nxwright::mcu::SetNumber(buffer, sizeof buffer, object, "val", 30);
  if (!line.Write(buffer, length)) return 3;
  uint8_t waiting[64];
  size_t count = 0;
  size_t whole = 0;
  while (whole == 0) {
    const int read = line.Read(waiting + count, sizeof waiting - count, 20000);
    if (read <= 0) return 4;
    count += static_cast<size_t>(read);
    whole = nxwright::mcu::MessageLength(waiting, count);
  }
  nxwright::mcu::Message message;
  if (!nxwright::mcu::Decode(waiting, whole, &message)) return 5;
  printf("touch %d %d %d\\n", message.object.page, message.object.id, message.pressed ? 1 : 0);
  printf("nothing came: %d\\n", line.Read(waiting, sizeof waiting, 50));
  length = nxwright::mcu::Get(buffer, sizeof buffer, object, "val");
  if (!line.Write(buffer, length)) return 6;
  const int closed = line.Read(waiting, sizeof waiting, 20000);
  printf("closed: %d, open: %d\\n", closed, line.is_open() ? 1 : 0);
  printf("%s\\n", line.error().c_str());
  return 0;
}
"""


class PcPartTest(CppTestCase):
    """The part for a program on a computer carries the bytes over a
    connection. A Python socket stands in for the simulator."""

    PATIENCE = 30

    def program(self) -> Path:
        done, program = self.compiled(PC_PROGRAM, [LIBRARY_FOLDER], sockets=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return program

    def started(self, program: Path, arguments: list, address: str):
        """Starts `program` with `arguments`, and with `address` in the
        environment variable that gives the simulation's address."""
        process = subprocess.Popen([str(program), *arguments], stdout=subprocess.PIPE,
                                   text=True, env={**os.environ, "NXWRIGHT_MCU": address})
        self.addCleanup(process.kill)
        self.addCleanup(process.stdout.close)
        return process

    def received(self, connection: socket.socket, count: int) -> bytes:
        """Returns the next `count` bytes that the program sent."""
        found = b""
        while len(found) < count:
            piece = connection.recv(count - len(found))
            self.assertTrue(piece, "the program closed the line early")
            found += piece
        return found

    def exchange(self, connection: socket.socket, process) -> str:
        """Plays the simulator's part on `connection`. Returns what the
        program printed."""
        connection.settimeout(self.PATIENCE)
        with connection:
            self.assertEqual(self.received(connection, 19), b"p[1].b[5].val=30" + END)
            connection.sendall(b"\x65\x01\x05\x01" + END)
            self.assertEqual(self.received(connection, 20), b"get p[1].b[5].val" + END)
        output, _ = process.communicate(timeout=self.PATIENCE)
        self.assertEqual(process.returncode, 0, output)
        return output

    def test_the_program_connects_to_the_address_in_the_environment(self):
        with socket.create_server(("127.0.0.1", 0)) as listening:
            listening.settimeout(self.PATIENCE)
            process = self.started(self.program(),
                                   [], "127.0.0.1:%d" % listening.getsockname()[1])
            connection, _ = listening.accept()
            self.assertEqual(self.exchange(connection, process),
                             "touch 1 5 1\nnothing came: 0\nclosed: -1, open: 0\n"
                             "the simulation closed the line. If an error in the app's code "
                             "ended the simulation, `nxwright simulate` printed the error in "
                             "its terminal.\n")

    def test_the_program_listens_on_a_port(self):
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        process = self.started(self.program(), [str(port)], "")
        deadline = time.monotonic() + self.PATIENCE
        while True:
            try:
                connection = socket.create_connection(("127.0.0.1", port), timeout=1)
                break
            except OSError:
                self.assertLess(time.monotonic(), deadline, "the program never listened")
                time.sleep(0.05)
        self.assertEqual(self.exchange(connection, process).split("\n")[0], "touch 1 5 1")

    def test_without_an_address_or_a_port(self):
        process = self.started(self.program(), [], "")
        output, _ = process.communicate(timeout=self.PATIENCE)
        self.assertEqual((process.returncode, output), (
            2, "not open: no port number to listen on, and the environment variable "
               "NXWRIGHT_MCU gives no address of a simulation. Give Open a port number, then "
               "connect the simulator's MCU port to it over TCP.\n"))

    def test_an_address_that_nothing_listens_at(self):
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        process = self.started(self.program(), [], "127.0.0.1:%d" % port)
        output, _ = process.communicate(timeout=self.PATIENCE)
        self.assertEqual(process.returncode, 2, output)
        self.assertTrue(output.startswith(
            "not open: could not connect to the simulation at 127.0.0.1:%d, the address that "
            "NXWRIGHT_MCU gives: " % port), output)


class CoreSourceTest(unittest.TestCase):
    """The core's header keeps to what a microcontroller's compiler has.
    These tests read the header, and need no compiler."""

    def setUp(self):
        self.text = CORE.read_text(encoding="utf-8")
        # The code alone, without its comments.
        self.code = re.sub(r"//[^\n]*", "", self.text)

    def test_it_includes_only_c_headers(self):
        self.assertEqual(re.findall(r"#include\s*(\S+)", self.code),
                         ["<stddef.h>", "<stdint.h>"])

    def test_it_allocates_no_memory_and_throws_no_exception(self):
        for word in ("new", "delete", "malloc", "calloc", "realloc", "free", "throw", "try",
                     "catch", "std"):
            with self.subTest(word=word):
                self.assertIsNone(re.search(r"\b%s\b" % word, self.code))


class HeaderTestCase(McuNameTestCase):
    """The folder of McuNameTestCase, with a C++ header written beside it."""

    def setUp(self):
        super().setUp()
        self.output = self.root.parent / "screen.h"

    def run_command(self, arguments: list) -> tuple:
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main(arguments)
        return code, output.getvalue(), errors.getvalue()

    def header(self, *options: str) -> tuple:
        """Runs the command for the C++ header. Returns (the header's text,
        the command's warnings)."""
        code, output, errors = self.run_command(
            ["generate", "cpp", str(self.root), "-o", str(self.output), *options])
        self.assertEqual(code, 0, errors)
        return self.output.read_text(encoding="utf-8"), errors


class HeaderTest(HeaderTestCase):
    """What the header contains. These tests need no compiler."""

    def test_an_entry_for_each_page_and_component(self):
        self.give(PAGE0, "page0", '"home"')
        self.give(HEADER, "btn", '"save"')
        text, warnings = self.header()
        self.assertEqual(warnings, "")
        self.assertTrue(text.startswith(MARK + "\n"))
        self.assertIn("namespace nxwright {\nnamespace screen {\n", text)
        self.assertIn("""\
namespace home {

/// Page "page0".
constexpr ScreenObject self = {0, 0};
/// Text "title" on page "page0". Its text can have 10 bytes at most.
constexpr ScreenObject title = {0, 1};
/// Text "hdr" on page "page0". Its text can have 10 bytes at most.
constexpr ScreenObject hdr = {0, 2};
/// Button "btn" on page "page0". Its text can have 10 bytes at most.
constexpr ScreenObject save = {0, 3};
/// Text "tail" on page "page0". Its text can have 10 bytes at most.
constexpr ScreenObject tail = {0, 4};

}  // namespace home
""", text)
        self.assertIn("namespace second {\n\n/// Page \"second\".\n"
                      "constexpr ScreenObject self = {1, 0};\n", text)
        # Without options, an entry is its two IDs.
        self.assertNotIn("name;", text)
        self.assertNotIn("text_size", text)

    def test_the_options_add_a_field_to_every_entry(self):
        self.write(SECOND, self.text(SECOND) + '\n[[component]]\nname = "count"\n'
                                               'type = "variable"\n')
        names, _ = self.header("--with", "names")
        self.assertIn("  const char* name;", names)
        self.assertIn('constexpr ScreenObject self = {1, 0, "second"};', names)
        self.assertIn('constexpr ScreenObject count = {1, 2, "count"};', names)
        sizes, _ = self.header("--with", "text-sizes")
        self.assertIn("  int32_t text_size;", sizes)
        self.assertIn("constexpr ScreenObject title = {1, 1, 10};", sizes)
        self.assertIn("constexpr ScreenObject count = {1, 2, ::nxwright::mcu::kNoText};", sizes)
        self.assertIn("constexpr ScreenObject self = {1, 0, ::nxwright::mcu::kNoText};", sizes)
        both, _ = self.header("--with", "text-sizes", "--with", "names")
        self.assertIn('constexpr ScreenObject title = {1, 1, "title", 10};', both)
        # The comments are the same with every option.
        for text in (names, sizes, both):
            self.assertIn('/// Text "title" on page "second". Its text can have 10 bytes at most.\n', text)
            self.assertIn('/// Variable "count" on page "second".\n', text)

    def test_a_name_on_the_screen_is_written_as_its_bytes(self):
        self.give(SECOND, "title", '"heading"')
        self.write(SECOND, self.text(SECOND).replace('name = "title"', 'name = "café \\\\?"'))
        text, _ = self.header("--with", "names")
        self.assertIn('constexpr ScreenObject heading = {1, 1, "caf\\351 \\134\\077"};', text)

    def test_names_that_cpp_cannot_use_are_left_out_with_a_warning(self):
        # A name with another character, one that starts with a digit, a
        # keyword, and the two names that the header uses itself.
        for name in ("b 0", "2nd", "class", "self", "ScreenObject"):
            with self.subTest(name=name):
                self.write(SECOND, self.text(SECOND).replace('name = "title"',
                                                             'name = "%s"' % name))
                text, warnings = self.header()
                self.assertEqual(
                    warnings, "nxwright generate: warning: component `%s` of page `second` is "
                              "left out, because `%s` is not a name that C++ accepts. Rename "
                              "the component, or give it an `mcu_name`.\n" % (name, name))
                self.assertIn("namespace second {\n\n/// Page \"second\".\n"
                              "constexpr ScreenObject self = {1, 0};\n\n}", text)
                self.write(SECOND, self.text(SECOND).replace('name = "%s"' % name,
                                                             'name = "title"'))

    def test_an_mcu_name_brings_the_component_back(self):
        self.write(SECOND, self.text(SECOND).replace('name = "title"', 'name = "b 0"'))
        self.give(SECOND, "b 0", '"save"')
        text, warnings = self.header()
        self.assertEqual(warnings, "")
        self.assertIn('/// Text "b 0" on page "second". Its text can have 10 bytes at most.\n'
                      "constexpr ScreenObject save = {1, 1};\n", text)

    def test_the_warning_about_an_mcu_name_advises_changing_it(self):
        self.give(SECOND, "title", '"class"')
        _, warnings = self.header()
        self.assertEqual(
            warnings, "nxwright generate: warning: component `title` of page `second` is left "
                      "out, because `class` is not a name that C++ accepts. Change its "
                      "`mcu_name`.\n")

    def test_a_page_that_cpp_cannot_use_is_left_out_with_its_components(self):
        self.give(SECOND, "second", '"class"')
        text, warnings = self.header()
        self.assertEqual(
            warnings, "nxwright generate: warning: page `second` and its components are left "
                      "out, because `class` is not a name that C++ accepts. Change its "
                      "`mcu_name`.\n")
        self.assertNotIn("second", text)
        self.assertIn("namespace page0 {", text)

    def test_a_namespace_that_cpp_cannot_use_stops_the_command(self):
        self.set_namespace('"class"')
        code, _, errors = self.run_command(
            ["generate", "cpp", str(self.root), "-o", str(self.output)])
        self.assertEqual((code, errors), (
            1, "nxwright generate: `mcu_namespace` is `class`, which C++ does not accept as a "
               "name. Change it in app.toml.\n"))
        self.assertFalse(self.output.exists())

    def test_a_header_the_command_wrote_is_replaced_and_any_other_file_is_not(self):
        self.header()
        self.give(PAGE0, "title", '"heading"')
        code, output, _ = self.run_command(
            ["generate", "cpp", str(self.root), "-o", str(self.output)])
        self.assertEqual((code, output), (0, "Wrote %s\n" % self.output))
        self.assertIn("constexpr ScreenObject heading = {0, 1};", self.output.read_text("utf-8"))
        code, output, _ = self.run_command(
            ["generate", "cpp", str(self.root), "-o", str(self.output)])
        self.assertEqual((code, output), (0, "%s is unchanged\n" % self.output))
        # A header of the firmware's own, in a temporary folder.
        self.output.write_text("#include <stdint.h>\n", encoding="utf-8")
        code, _, errors = self.run_command(
            ["generate", "cpp", str(self.root), "-o", str(self.output)])
        self.assertEqual((code, errors), (
            1, "nxwright generate: %s exists, and `nxwright generate` did not write it, so it "
               "was not replaced. Give another file, or remove this one.\n" % self.output))
        self.assertEqual(self.output.read_text(encoding="utf-8"), "#include <stdint.h>\n")


class LibraryCommandTest(HeaderTestCase):
    """`nxwright generate cpp-library` copies the library, or prints its
    folder. These tests need no compiler."""

    def test_the_copy(self):
        folder = self.root.parent / "include"
        folder.mkdir()
        code, output, errors = self.run_command(["generate", "cpp-library", "-o", str(folder)])
        self.assertEqual((code, errors), (0, ""))
        # The core, the part for a program on a computer, and the test
        # library.
        names = ["nxwright_mcu.h", "nxwright_mcu_pc.h", "nxwright_testing.h"]
        self.assertEqual(output, "".join("Wrote %s\n" % (folder / name) for name in names))
        self.assertEqual(sorted(path.name for path in folder.iterdir()), names)
        for name in names:
            self.assertEqual((folder / name).read_text(encoding="utf-8"),
                             MARK + "\n//\n" + (LIBRARY_FOLDER / name).read_text(encoding="utf-8"))
        # A second run leaves the copies untouched.
        code, output, _ = self.run_command(["generate", "cpp-library", "-o", str(folder)])
        self.assertEqual((code, output), (
            0, "".join("%s is unchanged\n" % (folder / name) for name in names)))

    def test_a_file_of_the_firmware_is_not_replaced(self):
        folder = self.root.parent / "include"
        folder.mkdir()
        (folder / "nxwright_mcu.h").write_text("// mine\n", encoding="utf-8")
        code, _, errors = self.run_command(["generate", "cpp-library", "-o", str(folder)])
        self.assertEqual(code, 1)
        self.assertIn("did not write it, so it was not replaced", errors)
        self.assertEqual((folder / "nxwright_mcu.h").read_text(encoding="utf-8"), "// mine\n")

    def test_the_printed_folder(self):
        code, output, errors = self.run_command(["generate", "cpp-library", "--print-path"])
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(output, "%s\n" % LIBRARY_FOLDER)
        self.assertTrue((Path(output.strip()) / "nxwright_mcu.h").is_file())

    def test_what_the_library_kind_does_not_accept(self):
        folder = self.root.parent / "include"
        folder.mkdir()
        for arguments, reason in (
                ([str(self.root), "-o", str(folder)], "a source folder"),
                (["-o", str(folder), "--define", "A=1"], "--define"),
                (["-o", str(folder), "--with", "names"], "--with")):
            with self.subTest(reason=reason):
                code, _, errors = self.run_command(["generate", "cpp-library", *arguments])
                self.assertEqual((code, errors), (
                    1, "nxwright generate: `generate cpp-library` does not accept %s, because "
                       "nxwright's C++ library is the same for every project\n" % reason))
        for arguments in ([], ["-o", str(folder), "--print-path"]):
            with self.subTest(arguments=arguments):
                code, _, errors = self.run_command(["generate", "cpp-library", *arguments])
                self.assertEqual(code, 1)
                self.assertIn("pass either -o FOLDER, to copy the library's headers", errors)
        self.assertEqual(list(folder.iterdir()), [])


class CompiledHeaderTest(HeaderTestCase, CppTestCase):
    """Programs that use a generated header compile, and run."""

    def setUp(self):
        HeaderTestCase.setUp(self)
        CppTestCase.setUp(self)
        self.give(PAGE0, "page0", '"home"')
        self.write(SECOND, self.text(SECOND) + '\n[[component]]\nname = "count"\n'
                                               'type = "variable"\n')

    def program(self, body: str) -> str:
        return (PROGRAM_START + '#include "screen.h"\n\nint main() {\n  uint8_t buffer[64];\n'
                + body + "  (void)buffer;\n" + PROGRAM_END)

    def test_the_entries_reach_the_library(self):
        self.header()
        body = """\
  const size_t length = nxwright::mcu::SetNumber(
      buffer, sizeof buffer, nxwright::screen::second::count, "val", 7);
  Check(Same(buffer, length, reinterpret_cast<const uint8_t*>("p[1].b[2].val=7\\xff\\xff\\xff"),
             18), "an entry is given to the library");
  const nxwright::ScreenObjectId title = nxwright::screen::home::title;
  Check(title.page == 0 && title.id == 1, "an entry converts to its IDs");
  Check(nxwright::screen::home::self.id == 0, "the page is its own object 0");
  static_assert(sizeof(nxwright::screen::ScreenObject) == 2, "an entry is two bytes");
"""
        self.assertEqual(self.run_program(self.program(body), [LIBRARY_FOLDER, self.root.parent]),
                         "0 failures\n")

    def test_the_header_compiles_with_the_part_for_a_computer(self):
        # The program of docs/mcu-cpp.md, which is not run: nothing listens.
        self.header()
        source = """\
#include <stdio.h>

#include "nxwright_mcu_pc.h"
#include "screen.h"

int main() {
  nxwright::mcu::SimulatorLine line;
  if (!line.Open(7000)) {
    fprintf(stderr, "%s\\n", line.error().c_str());
    return 1;
  }
  uint8_t buffer[64];
  size_t length = nxwright::mcu::SetText(
      buffer, sizeof buffer, nxwright::screen::home::title, "txt", "Hello");
  line.Write(buffer, length);
}
"""
        done, _ = self.compiled(source, [LIBRARY_FOLDER, self.root.parent], sockets=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_messages_are_cut_and_compared_with_an_entry(self):
        # The loop of docs/mcu-cpp.md: a press of second.count, then "ready".
        self.header()
        body = """\
  uint8_t waiting[] = {0x65, 1, 2, 1, 0xff, 0xff, 0xff, 0x88, 0xff, 0xff, 0xff, 0x70, 'a'};
  size_t count = sizeof waiting;
  int presses = 0;
  int others = 0;
  size_t length = nxwright::mcu::MessageLength(waiting, count);
  while (length > 0) {
    nxwright::mcu::Message message;
    if (nxwright::mcu::Decode(waiting, length, &message) &&
        message.kind == nxwright::mcu::MessageKind::kTouch &&
        message.object == nxwright::screen::second::count && message.pressed) {
      ++presses;
    } else {
      ++others;
    }
    memmove(waiting, waiting + length, count - length);
    count -= length;
    length = nxwright::mcu::MessageLength(waiting, count);
  }
  Check(presses == 1 && others == 1, "the two whole messages");
  Check(count == 2 && waiting[0] == 0x70, "the start of a third message is left");
"""
        self.assertEqual(self.run_program(self.program(body), [LIBRARY_FOLDER, self.root.parent]),
                         "0 failures\n")

    def test_the_fields_of_the_options(self):
        self.header("--with", "names", "--with", "text-sizes")
        body = """\
  Check(strcmp(nxwright::screen::home::self.name, "page0") == 0, "a page's name");
  Check(strcmp(nxwright::screen::second::title.name, "title") == 0, "a component's name");
  Check(nxwright::screen::second::title.text_size == 10, "the size of a text");
  Check(nxwright::screen::second::count.text_size == nxwright::mcu::kNoText,
        "an object without a text");
  Check(nxwright::screen::home::self.text_size == -1, "a page has no text");
"""
        self.assertEqual(self.run_program(self.program(body), [LIBRARY_FOLDER, self.root.parent]),
                         "0 failures\n")

    def test_a_field_whose_option_was_not_given_does_not_compile(self):
        for option, body in (
                ("names", "  Check(nxwright::screen::second::title.name != nullptr, "
                          '"name");\n'),
                ("text-sizes", "  Check(nxwright::screen::second::title.text_size == 10, "
                               '"size");\n')):
            with self.subTest(option=option):
                self.header()
                done, _ = self.compiled(self.program(body), [LIBRARY_FOLDER, self.root.parent])
                self.assertNotEqual(done.returncode, 0)
                self.header("--with", option)
                done, _ = self.compiled(self.program(body), [LIBRARY_FOLDER, self.root.parent])
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_program_compiles_against_the_copy_and_against_the_printed_folder(self):
        self.header()
        body = "  Check(nxwright::screen::home::title.id == 1, \"an entry\");\n"
        copy = self.root.parent / "include"
        copy.mkdir()
        self.assertEqual(self.run_command(["generate", "cpp-library", "-o", str(copy)])[0], 0)
        _, printed, _ = self.run_command(["generate", "cpp-library", "--print-path"])
        for library in (copy, Path(printed.strip())):
            with self.subTest(library=library):
                self.assertEqual(
                    self.run_program(self.program(body), [library, self.root.parent]),
                    "0 failures\n")


if __name__ == "__main__":
    unittest.main()
