"""Names for MCU code (source/mcu_names.py): a page file's `mcu_name`, and
app.toml's `mcu_namespace`. The build does not use them, the checks warn
about a problem with one, and every edit of the two files keeps them."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import tomllib
import unittest

from nxwright.cli import main
from nxwright.language_server.page_components import (copy_components, place_components,
                                                       reorder_components)
from nxwright.language_server.page_editing import properties
from nxwright.language_server.rename import rename
from nxwright.source.lint import WARNING
from nxwright.source.page_edits import attribute_edits
from nxwright.source.page_renaming import rename_page
from nxwright.source.project_files import build
from nxwright.source.references import text_with_edits
from nxwright.source.source_folder import add_page, folder_reader, read_page_components
from nxwright.testing.simulation import Simulation
from tests.test_folder_check import assert_warnings_by_page_match
from tests.test_page_components import applied
from tests.test_page_includes import HEADER, INCLUDE, IncludeTestCase
from tests.tft.made_tft import made_tft
from tests.tft.stand_in_firmware import stand_in_firmware

DEMO = Path(__file__).resolve().parent.parent / "examples" / "thermostat" / "app"
PAGE0 = "pages/page0.page.toml"
SECOND = "pages/second.page.toml"
NOT_VALID = "which is not valid. Use letters, digits, and `_`, and do not start with a digit."


def with_line_after(text: str, line: str, new_line: str) -> str:
    """Returns `text` with `new_line` added after its one line `line`."""
    if text.count(line + "\n") != 1:
        raise AssertionError("%r is not one line of the text" % line)
    return text.replace(line + "\n", line + "\n" + new_line + "\n")


class McuNameTestCase(IncludeTestCase):
    """page0 has the text "title", the text "hdr" and the button "btn" of
    the shared file HEADER, then the text "tail". The page "second" has a
    text "title"."""

    def give(self, path: str, name: str, value: str):
        """Gives the table named `name`, in the file `path`, the `mcu_name`
        `value`, written as TOML, such as '"save"'."""
        self.write(path, with_line_after(self.text(path), 'name = "%s"' % name,
                                         "mcu_name = %s" % value))

    def set_namespace(self, value: str):
        """Gives app.toml the `mcu_namespace` `value`, written as TOML."""
        self.write("app.toml", with_line_after(self.text("app.toml"), "format = 1",
                                               "mcu_namespace = %s" % value))

    def line_of_name(self, path: str, name: str) -> int:
        """Returns the line, from 1, of the `mcu_name` of the table named
        `name` in the file `path`."""
        return self.line_of(path, 'name = "%s"' % name) + 1

    def name_warnings(self) -> list:
        """Returns (file, line, message) of each mcu-name warning, after
        checking that the folder has no other finding."""
        found = self.findings()
        self.assertEqual([finding for finding in found
                          if (finding.severity, finding.rule) != (WARNING, "mcu-name")], [])
        return [(finding.file, finding.line, finding.message) for finding in found]


class WarningTest(McuNameTestCase):
    """Each problem with a name for MCU code is a warning of the checks, on
    the line that gives the name."""

    def test_valid_names_get_no_warning(self):
        self.give(PAGE0, "page0", '"home"')
        self.give(PAGE0, "title", '"heading"')
        self.give(HEADER, "hdr", '"_bar2"')
        self.set_namespace('"panel"')
        self.assertEqual(self.name_warnings(), [])

    def test_a_name_that_is_not_text(self):
        self.give(PAGE0, "title", "5")
        self.assertEqual(self.name_warnings(), [
            (PAGE0, self.line_of_name(PAGE0, "title"),
             "component `title` has an `mcu_name` that is not text. Write it in quotes, as in "
             '`mcu_name = "save"`.')])

    def test_a_name_of_another_form(self):
        for value in ("my-name", "2nd", "café", ""):
            with self.subTest(value=value):
                self.write(PAGE0, self.base + "\n" + INCLUDE)
                self.give(PAGE0, "title", json.dumps(value, ensure_ascii=False))
                self.assertEqual(self.name_warnings(), [
                    (PAGE0, self.line_of_name(PAGE0, "title"),
                     "component `title` has the `mcu_name` `%s`, %s" % (value, NOT_VALID))])

    def test_the_name_of_the_pages_own_entry(self):
        self.give(PAGE0, "page0", '"self"')
        self.give(PAGE0, "tail", '"self"')
        self.assertEqual(self.name_warnings(), [
            (PAGE0, self.line_of_name(PAGE0, name),
             "%s `%s` has the `mcu_name` `self`, which MCU code uses for the page itself. "
             "Choose another name." % (kind, name))
            for kind, name in (("page", "page0"), ("component", "tail"))])

    def test_two_components_with_the_same_mcu_name(self):
        self.give(PAGE0, "title", '"save"')
        self.give(PAGE0, "tail", '"save"')
        self.assertEqual(self.name_warnings(), [
            (PAGE0, self.line_of_name(PAGE0, name),
             "components `%s` and `%s` of page `page0` would both be `save` in MCU code. Change "
             "the `mcu_name` of `%s`." % (name, other, name))
            for name, other in (("title", "tail"), ("tail", "title"))])

    def test_an_mcu_name_that_is_another_components_name(self):
        # Only the component with the `mcu_name` has a line to change.
        self.give(PAGE0, "title", '"tail"')
        self.assertEqual(self.name_warnings(), [
            (PAGE0, self.line_of_name(PAGE0, "title"),
             "components `title` and `tail` of page `page0` would both be `tail` in MCU code. "
             "Change the `mcu_name` of `title`.")])

    def test_a_component_can_have_its_pages_name(self):
        self.give(PAGE0, "title", '"page0"')
        self.assertEqual(self.name_warnings(), [])

    def test_two_pages_with_the_same_name(self):
        self.give(PAGE0, "page0", '"second"')
        self.assertEqual(self.name_warnings(), [
            (PAGE0, 3, "pages `page0` and `second` would both be `second` in MCU code. Change "
                       "the `mcu_name` of `page0`.")])
        self.give(SECOND, "second", '"main"')
        self.assertEqual(self.name_warnings(), [])
        self.write(PAGE0, self.text(PAGE0).replace('mcu_name = "second"', 'mcu_name = "main"'))
        self.assertEqual([(file, line) for file, line, _ in self.name_warnings()],
                         [(PAGE0, 3), (SECOND, 3)])

    def test_a_problem_in_a_shared_file_is_reported_once_in_that_file(self):
        self.include_on_second()
        self.give(HEADER, "btn", '"9x"')
        self.assertEqual(self.name_warnings(), [
            (HEADER, self.line_of_name(HEADER, "btn"),
             "component `btn` has the `mcu_name` `9x`, %s" % NOT_VALID)])

    def test_a_shared_component_with_the_name_of_one_of_a_pages_own(self):
        # Only page0 has a component named tail.
        self.include_on_second()
        self.give(HEADER, "hdr", '"tail"')
        self.assertEqual(self.name_warnings(), [
            (HEADER, self.line_of_name(HEADER, "hdr"),
             "components `hdr` and `tail` of page `page0` would both be `tail` in MCU code. "
             "Change the `mcu_name` of `hdr`.")])

    def test_the_namespace(self):
        for value, message in (
                ("5", '`mcu_namespace` is not text. Write it in quotes, as in `mcu_namespace = '
                      '"screen"`.'),
                ('"my screen"', "`mcu_namespace` is `my screen`, %s" % NOT_VALID),
                ('"mcu"', "`mcu_namespace` is `mcu`, which nxwright uses for its own MCU code. "
                          "Choose another name."),
                ('"testing"', "`mcu_namespace` is `testing`, which nxwright uses for its own MCU "
                              "code. Choose another name."),
                ('"ScreenObjectId"', "`mcu_namespace` is `ScreenObjectId`, which nxwright uses "
                                     "for its own MCU code. Choose another name.")):
            with self.subTest(value=value):
                text = self.text("app.toml")
                self.set_namespace(value)
                self.assertEqual(self.name_warnings(), [("app.toml", 2, message)])
                self.write("app.toml", text)

    def test_neither_key_takes_a_defines_value(self):
        # The text between the two % signs stays as it is, and is not a
        # valid name, whether or not app.toml declares the define.
        self.write("app.toml", self.text("app.toml") + '\n[defines]\nNAME = "save"\n')
        self.give(PAGE0, "title", '"%NAME%"')
        self.give(PAGE0, "tail", '"%OTHER%"')
        self.set_namespace('"%OTHER%"')
        self.assertEqual(self.name_warnings(), [
            ("app.toml", 2, "`mcu_namespace` is `%%OTHER%%`, %s" % NOT_VALID),
            (PAGE0, self.line_of_name(PAGE0, "title"),
             "component `title` has the `mcu_name` `%%NAME%%`, %s" % NOT_VALID),
            (PAGE0, self.line_of_name(PAGE0, "tail"),
             "component `tail` has the `mcu_name` `%%OTHER%%`, %s" % NOT_VALID)])

    def test_the_warnings_of_each_page_and_the_shared_ones(self):
        # A problem in a page's own file, in a file two pages include, in
        # app.toml, and between two pages.
        self.include_on_second()
        self.give(PAGE0, "title", '"a b"')
        self.give(HEADER, "btn", '"self"')
        self.give(SECOND, "second", '"page0"')
        self.set_namespace('"mcu"')
        assert_warnings_by_page_match(self, {"mcu-name"})
        self.assertEqual(len(self.name_warnings()), 4)


class EditorLanguageWarningTest(McuNameTestCase):
    """The warnings are the same in a folder in strict Nextion syntax."""
    language = "nextion"

    def test_the_warnings_of_each_page_and_the_shared_ones(self):
        self.give(PAGE0, "title", '"a b"')
        self.set_namespace('"mcu"')
        assert_warnings_by_page_match(self, {"mcu-name"})
        self.assertEqual(len(self.name_warnings()), 2)


class CommandTest(McuNameTestCase):
    """`nxwright check`, `nxwright build`, and `nxwright compile` print a
    warning for each kind of problem, and the last two go on. Each place is
    under the folder as the command line gave it."""

    def setUp(self):
        super().setUp()
        self.set_namespace('"mcu"')
        self.give(PAGE0, "page0", '"second"')
        self.give(PAGE0, "title", "5")
        self.give(HEADER, "btn", '"9x"')
        self.give(PAGE0, "tail", '"self"')
        page0 = self.root / "pages" / "page0.page.toml"
        self.warnings = [
            "%s:2: %%s`mcu_namespace` is `mcu`, which nxwright uses for its own MCU code. "
            "Choose another name." % (self.root / "app.toml"),
            "%s:3: %%spages `page0` and `second` would both be `second` in MCU code. Change "
            "the `mcu_name` of `page0`." % page0,
            "%s:%d: %%scomponent `title` has an `mcu_name` that is not text. Write it in "
            'quotes, as in `mcu_name = "save"`.' % (page0, self.line_of_name(PAGE0, "title")),
            "%s:%d: %%scomponent `btn` has the `mcu_name` `9x`, %s"
            % (self.root / HEADER, self.line_of_name(HEADER, "btn"), NOT_VALID),
            "%s:%d: %%scomponent `tail` has the `mcu_name` `self`, which MCU code uses for the "
            "page itself. Choose another name." % (page0, self.line_of_name(PAGE0, "tail"))]

    def run_command(self, arguments: list) -> tuple:
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main(arguments)
        return code, output.getvalue(), errors.getvalue()

    def test_check_prints_each_warning_with_its_place(self):
        code, output, _ = self.run_command(["check", str(self.root)])
        self.assertEqual(code, 0)
        self.assertEqual(output, "".join(warning % "warning: " + "\n" for warning in self.warnings)
                         + "0 errors, 5 warnings\n")

    def test_build_prints_each_warning_and_goes_on(self):
        project = self.root.parent / "app.HMI"
        code, _, errors = self.run_command(["build", str(self.root), str(project)])
        self.assertEqual(code, 0, errors)
        self.assertTrue(project.is_file())
        for warning in self.warnings:
            self.assertIn("nxwright build: warning: %s\n" % (warning % ""), errors)

    def compiled(self, name: str) -> tuple:
        """Compiles the folder into the TFT file `name`. Returns (the
        command's exit code, what it printed as errors, the file's bytes)."""
        firmware = self.root.parent / "firmware.tft"
        firmware.write_bytes(made_tft("P"))
        with stand_in_firmware(self.root.parent / "cache"):
            code, _, errors = self.run_command(
                ["compile", str(self.root), str(self.root.parent / name), "--firmware",
                 str(firmware), "--no-backup"])
        return code, errors, (self.root.parent / name).read_bytes()

    def test_compile_prints_each_warning_and_writes_the_same_tft_file(self):
        code, errors, with_problems = self.compiled("problems.tft")
        self.assertEqual(code, 0, errors)
        for warning in self.warnings:
            self.assertIn("nxwright compile: warning: %s\n" % (warning % ""), errors)
        # Without the keys, the TFT file is the same, byte for byte.
        for path in ("app.toml", PAGE0, HEADER):
            self.write(path, "".join(line for line in self.text(path).splitlines(keepends=True)
                                     if not line.startswith("mcu_name")))
        code, errors, without = self.compiled("without.tft")
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(with_problems, without)


class DemoBuildTest(unittest.TestCase):
    """The build writes the same project file whatever the keys are. The
    demo has defines, an [mcu] table, and components with placeholders."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.source = self.folder / "app"
        shutil.copytree(DEMO, self.source)
        self.written = {path: (self.source / path).read_text(encoding="utf-8")
                        for path in ("app.toml", "pages/home.page.toml")}

    def built(self, name: str, namespace: str = None, page: str = None,
              component: str = None) -> bytes:
        """Returns the project file built from the demo, as `name`, once
        app.toml has the `mcu_namespace` `namespace`, the page home the
        `mcu_name` `page`, and its text "title" the `mcu_name` `component`,
        each written as TOML, or left out when None."""
        texts = dict(self.written)
        if namespace is not None:
            texts["app.toml"] = with_line_after(texts["app.toml"], "format = 1",
                                                "mcu_namespace = %s" % namespace)
        for table, value in (("home", page), ("title", component)):
            if value is not None:
                texts["pages/home.page.toml"] = with_line_after(
                    texts["pages/home.page.toml"], 'name = "%s"' % table,
                    "mcu_name = %s" % value)
        for path, text in texts.items():
            (self.source / path).write_text(text, encoding="utf-8", newline="\n")
        build(self.source, self.folder / name)
        return (self.folder / name).read_bytes()

    def test_the_project_file_is_the_same_with_the_keys_and_with_malformed_ones(self):
        without = self.built("without.HMI")
        self.assertEqual(self.built("with.HMI", '"thermostat"', '"main"', '"heading"'), without)
        self.assertEqual(self.built("malformed.HMI", "5", '"self"', '"%MISSING%"'), without)
        self.assertEqual(self.built("clash.HMI", '"mcu"', '"schedule"', '"clock"'), without)


class KeepTest(McuNameTestCase):
    """The commands and the edits that rewrite app.toml or a page file keep
    the keys, and what reads the folder is not stopped by them."""

    def setUp(self):
        super().setUp()
        self.give(PAGE0, "page0", '"home"')
        self.give(PAGE0, "title", '"heading"')
        self.give(PAGE0, "tail", '"footer"')
        self.give(HEADER, "hdr", '"bar"')

    def apply(self, edits: dict):
        for path, file_edits in edits.items():
            self.write(path, applied(self.text(path), file_edits))

    def mcu_names(self, path: str) -> list:
        """Returns the (name, mcu_name) of each table of the file `path`."""
        data = tomllib.loads(self.text(path))
        tables = ([data["page"]] if "page" in data else []) + data.get("component", [])
        return [(table.get("name"), table.get("mcu_name")) for table in tables
                if "include" not in table]

    def test_a_command_that_rewrites_app_toml_keeps_the_namespace(self):
        # A malformed value is kept too, for the checks to warn about.
        for value, kept in (('"panel"', "panel"), ("5", 5), ('"my screen"', "my screen")):
            with self.subTest(value=value):
                self.set_namespace(value)
                page = add_page(self.root)
                app = tomllib.loads(self.text("app.toml"))
                self.assertEqual(app["pages"][-1], page)
                self.assertEqual(app["mcu_namespace"], kept)
                self.write("app.toml", self.text("app.toml").replace(
                    "mcu_namespace = %s\n" % value, ""))

    def test_setting_an_attribute(self):
        edits = attribute_edits(self.index(), self.read(), "page0", "title", {"txt": "new"})
        self.apply({PAGE0: edits})
        self.assertEqual(self.mcu_names(PAGE0),
                         [("page0", "home"), ("title", "heading"), ("tail", "footer")])
        self.assertEqual(tomllib.loads(self.text(PAGE0))["component"][0]["txt"], "new")

    def test_setting_an_attribute_in_a_shared_file(self):
        edits = attribute_edits(self.index(), self.read(), "page0", "hdr", {"txt": "new"})
        self.apply({HEADER: edits})
        self.assertEqual(self.mcu_names(HEADER), [("hdr", "bar"), ("btn", None)])

    def test_moving_components_in_the_preview(self):
        self.apply(place_components(self.index(), self.read(), "page0",
                                    {"hdr": {"x": 5, "y": 6, "w": 7, "h": 8},
                                     "tail": {"x": 1, "y": 2, "w": 3, "h": 4}}))
        self.assertEqual(self.mcu_names(HEADER), [("hdr", "bar"), ("btn", None)])
        self.assertEqual(self.mcu_names(PAGE0),
                         [("page0", "home"), ("title", "heading"), ("tail", "footer")])

    def test_a_component_moved_in_the_id_order_takes_its_name_along(self):
        self.apply({PAGE0: reorder_components(self.index(), self.read(), "page0", ["tail"],
                                              "back")})
        self.assertEqual(self.mcu_names(PAGE0),
                         [("page0", "home"), ("tail", "footer"), ("title", "heading")])

    def test_a_copied_component_has_its_name(self):
        copied = copy_components(self.index(), self.read(), "page0", ["tail"])
        self.assertIn('mcu_name = "footer"\n', copied["text"])

    def test_renaming_a_component_keeps_its_mcu_name(self):
        line = self.line_of(PAGE0, 'name = "title"') - 1
        found = rename(self.index(), PAGE0, line, 9, "heading2", folder_reader(self.root),
                       lambda path: (self.root / path).is_file())
        for path, edits in found["edits"].items():
            self.write(path, text_with_edits(self.text(path), edits))
        self.assertEqual(self.mcu_names(PAGE0),
                         [("page0", "home"), ("heading2", "heading"), ("tail", "footer")])

    def test_renaming_a_page_keeps_its_mcu_name(self):
        self.set_namespace('"panel"')
        rename_page(self.root, "page0", "first")
        self.assertEqual(self.mcu_names("pages/first.page.toml")[0], ("first", "home"))
        self.assertEqual(tomllib.loads(self.text("app.toml"))["mcu_namespace"], "panel")

    def test_the_attributes_of_a_component_leave_the_name_out(self):
        found = properties(self.index(), self.read(), "page0", "title")
        self.assertNotIn("mcu_name", json.dumps(found))

    def test_the_simulation_and_the_page_preview_read_the_folder(self):
        _, components = read_page_components(folder_reader(self.root), "page0")
        self.assertEqual([component.name for component in components],
                         ["page0", "title", "hdr", "btn", "tail"])
        self.assertNotIn("mcu_name", components[1].values)
        self.assertEqual(Simulation(self.root).values()["hdr.txt"], "head")
        self.assertEqual(self.name_warnings(), [])


if __name__ == "__main__":
    unittest.main()
