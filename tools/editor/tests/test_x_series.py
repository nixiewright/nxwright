"""Tests tools/editor/x_series.py, which compares the X series' project
files with X5's, and tools/editor/stamp_numbers.py, which makes the table
of the TJC Editor's stamp numbers. The tests make their own blocks and
rows, and stand in for the Editor tool, so they need neither the TJC Editor
nor pywinauto."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.editor import stamp_numbers, tjc_runs, x_series


class DifferingRunsTest(unittest.TestCase):

    def test_runs_of_bytes_that_differ(self):
        self.assertEqual(x_series.differing_runs(bytes([0, 1, 2, 3, 4]), bytes([0, 9, 9, 3, 7])),
                         ["bytes 1 to 2: 01 02 on X5, 09 09 here",
                          "bytes 4 to 4: 04 on X5, 07 here"])

    def test_bytes_that_differ_by_model_are_skipped(self):
        self.assertEqual(x_series.differing_runs(bytes(4), bytes([1, 0, 2, 0]), {0, 2}), [])

    def test_another_size(self):
        self.assertEqual(x_series.differing_runs(bytes(2), bytes(3)),
                         ["sizes 2 on X5 and 3 here", "bytes 2 to 2: nothing on X5, 00 here"])


class CompareProjectsTest(unittest.TestCase):

    def test_the_manifest_s_series_code_device_id_and_stamp_are_skipped(self):
        x5 = bytearray(24)
        other = bytearray(x5)
        other[0:4] = b"\x01\x02\x03\x04"        # the stamp
        other[11] = 4                          # the series code
        other[16:20] = b"\x05\x06\x07\x08"      # the device ID
        self.assertEqual(x_series.compare_projects({"main.HMI": bytes(x5)},
                                                   {"main.HMI": bytes(other)}), [])
        other[13] = 2                          # the encoding
        self.assertEqual(x_series.compare_projects({"main.HMI": bytes(x5)},
                                                   {"main.HMI": bytes(other)}),
                         ["block main.HMI, bytes 13 to 13: 00 on X5, 02 here"])

    def test_blocks_only_one_side_has(self):
        self.assertEqual(x_series.compare_projects({"a.i": b"", "b.i": b""},
                                                   {"b.i": b"", "c.i": b""}),
                         ["block a.i: only on X5", "block c.i: not on X5"])


class TableTextTest(unittest.TestCase):

    def test_a_row_and_the_turned_model(self):
        row = {"series": "T0", "name": "TJC3224T024", "series_code": 0,
               "device_id": "ac 40 6c 87", "stamp_number": "0x32F2D7AC", "inch": 2.4,
               "width": 240, "height": 320, "flash": "4M", "ram": "3584B", "frequency": "48M"}
        text = stamp_numbers.table_text([row], {0: "0x32F2D7AC", 90: "0x32F2D7AC"})
        self.assertIn("| T0 | TJC3224T024 | 0 | ac 40 6c 87 | 0x32F2D7AC | 2.4 | 240x320 | 4M "
                      "| 3584B | 48M |", text)
        self.assertIn("at each rotation: 0x32F2D7AC at 0 degrees, 0x32F2D7AC at 90 degrees.",
                      text)


class CloseEditorTest(unittest.TestCase):
    """Tests that stamp_numbers.py and x_series.py close their TJC Editor at
    the end, even when a step fails, and that a failed `quit` only prints a
    warning."""

    def commands_of(self, script, make):
        """Calls `make`, a function of `script`, with an output folder, and
        returns the commands it runs. A stand-in for run_tool records each
        command, and fails the first one that creates or opens a project."""
        commands = []

        def run_tool(environment, *command, check=True):
            commands.append(command[0])
            if command[0] in ("new", "open"):
                raise tjc_runs.Stopped("stopped by the test")
            return ""

        with (tempfile.TemporaryDirectory() as folder,
              mock.patch.object(script, "tjc_environment", return_value={}),
              mock.patch.object(script, "run_tool", run_tool),
              mock.patch.object(tjc_runs, "run_tool", run_tool)):
            with self.assertRaisesRegex(tjc_runs.Stopped, "stopped by the test"):
                make(Path(folder) / "output")
        return commands

    def test_stamp_numbers(self):
        self.assertEqual(self.commands_of(stamp_numbers, stamp_numbers.make_projects),
                         ["hold", "new", "close-message", "quit", "release"])

    def test_x_series(self):
        self.assertEqual(self.commands_of(x_series, lambda output: x_series.save_projects(
                             Path("x5.HMI"), output)),
                         ["hold", "open", "close-message", "quit", "release"])

    def test_a_failed_quit_is_a_warning(self):
        commands = []

        def run_tool(environment, *command, check=True):
            commands.append(command[0])
            if command[0] == "quit":
                raise tjc_runs.Stopped("editor.py quit: a dialog is open")
            return ""

        errors = io.StringIO()
        with mock.patch.object(tjc_runs, "run_tool", run_tool), contextlib.redirect_stderr(errors):
            tjc_runs.close_editor({}, "holder")
        self.assertEqual(commands, ["close-message", "quit", "release"])
        self.assertIn("the TJC Editor is still running. editor.py quit: a dialog is open",
                      errors.getvalue())


if __name__ == "__main__":
    unittest.main()
