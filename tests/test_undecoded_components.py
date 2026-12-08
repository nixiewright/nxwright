"""Tests a source folder with a component that a decompile kept without
knowing its type (page_source.UNDECODED_KEY). The code a decompile writes can
call the methods of such a component, so the folder's code calls two of them.
The build, `nxwright check`, the language server, the simulator, and the
folder's tests all report the same error, about the component, and none of
them reports the code."""
import unittest

from nxwright import NxwrightError
from nxwright.source.lint import ERROR, Finding
from nxwright.source.project_files import build
from nxwright.testing import AppSimulation, SourceFolderRunner
from tests.test_folder_check import FolderTestCase, edited_page_file
from tests.test_language_server import LiveCheckTestCase

# A component of type 70, the way a decompile keeps it from a TFT file.
UNDECODED = {"name": "type70_9", "type": 70, "undecoded": True, "defaults": False,
             "x": 10, "y": 60, "w": 131, "h": 131, "buffsize": 50000, "write": 0, "close": 0}
REFUSAL = ("component `type70_9` is of type 70, which nxwright does not know, so it cannot be "
           "built. Remove it, or replace it with a component nxwright knows.")
PAGE_FILE = "pages/page0.page.toml"
CODE_FILE = "pages/page0.nx"


class UndecodedFolder:
    """Adds the component UNDECODED to page0 of the test's source folder,
    with code on page0 that calls two of its methods. The folder is in
    Nextion's language, which is the language a decompile writes."""
    language = "nextion"

    def setUp(self):
        super().setUp()
        self.write(PAGE_FILE, edited_page_file(self.text(PAGE_FILE),
                                               lambda tables: tables.append(dict(UNDECODED))))
        self.write(CODE_FILE, "on title.up:\n  type70_9.write(title.txt)\n  type70_9.close()\n")
        # The line of the component's table header, counted from 1.
        lines = self.text(PAGE_FILE).split("\n")
        self.table_line = lines.index('name = "type70_9"')


class RefusalTest(UndecodedFolder, FolderTestCase):

    def test_the_build_refuses_the_component_and_not_its_code(self):
        with self.assertRaises(NxwrightError) as raised:
            build(self.root, self.root.parent / "app.HMI")
        error = raised.exception
        self.assertEqual((error.file, error.line, error.reason),
                         (PAGE_FILE, self.table_line, REFUSAL))

    def test_check_finds_only_the_component(self):
        self.assertEqual(self.findings(), [Finding(PAGE_FILE, self.table_line, ERROR, REFUSAL)])

    def test_a_test_of_the_folder_is_refused(self):
        with self.assertRaises(NxwrightError) as raised:
            SourceFolderRunner(self.root).run("page0", [("title", "up")])
        error = raised.exception
        self.assertEqual((error.file, error.line, error.reason),
                         (PAGE_FILE, self.table_line, REFUSAL))

    def test_a_test_of_another_page_is_refused_too(self):
        # The build refuses the whole folder, and so does the simulation.
        with self.assertRaises(NxwrightError) as raised:
            SourceFolderRunner(self.root).compile("second")
        self.assertEqual(raised.exception.reason, REFUSAL)

    def test_the_simulation_of_the_app_is_refused(self):
        # On the simulated clock, and in real time, which `nxwright simulate` uses.
        for real_time in (False, True):
            with self.subTest(real_time=real_time), \
                    self.assertRaises(NxwrightError) as raised:
                AppSimulation(self.root, real_time=real_time)
            self.assertEqual(raised.exception.reason, REFUSAL)


class LanguageServerTest(UndecodedFolder, LiveCheckTestCase):

    def test_the_component_is_reported_and_its_code_is_not(self):
        self.change(CODE_FILE, self.text(CODE_FILE), "textDocument/didOpen")
        self.assertEqual(self.published(), {self.uri(PAGE_FILE): [(self.table_line - 1, 1,
                                                                   REFUSAL)]})


if __name__ == "__main__":
    unittest.main()
