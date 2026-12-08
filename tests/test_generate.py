"""`nxwright generate` (source/generate.py), and the description of a
project that its outputs are written from (source/mcu_description.py)."""
import contextlib
import io
import json
from pathlib import Path
import unittest

from nxwright import NxwrightError
from nxwright.cli import main
from nxwright.project.replacing import is_project_file
from nxwright.source.generate import generate
from nxwright.source.mcu_description import describe_project
from nxwright.source.project_files import build
from nxwright.source.source_folder import folder_reader, read_folder_source
from tests.test_mcu_names import DEMO, HEADER, NOT_VALID, PAGE0, SECOND, McuNameTestCase

VARIABLES = ('\n[[component]]\nname = "count"\ntype = "variable"\n'
             '\n[[component]]\nname = "note"\ntype = "variable"\nsta = 1\ntxt_maxl = 12\n'
             '\n[[component]]\nname = "choice"\ntype = "select"\nx = 0\ny = 200\nw = 100\n'
             'h = 60\n')


class DemoDescriptionTest(unittest.TestCase):
    """The description of the demo gives each page and each component the
    ID that it has in the built project."""

    def setUp(self):
        self.read = folder_reader(DEMO)
        self.description = describe_project(self.read)

    def test_the_pages_are_in_the_order_of_app_toml(self):
        self.assertEqual(self.description.namespace, "screen")
        self.assertEqual([(page.id, page.name, page.mcu_name) for page in self.description.pages],
                         [(0, "home", None), (1, "schedule", None), (2, "day", None),
                          (3, "settings", None), (4, "about", None)])

    def test_each_id_is_the_id_in_the_built_page(self):
        folder = read_folder_source(self.read)
        for page in self.description.pages:
            with self.subTest(page=page.name):
                built = {}
                for page_object in folder.build_page(page.id, []).objects:
                    built[page_object.attribute("objname").decode("latin-1")] = \
                        page_object.attribute("id")[0]
                self.assertEqual(built[page.name], 0)
                self.assertEqual([component.id for component in page.components],
                                 [built[component.name] for component in page.components])
                self.assertEqual([component.id for component in page.components],
                                 list(range(1, len(page.components) + 1)))

    def test_a_component_has_its_type_and_the_size_of_its_text(self):
        home = {component.name: component for component in self.description.pages[0].components}
        self.assertEqual((home["title"].type, home["title"].text_size), ("text", 20))
        self.assertEqual((home["navHome"].type, home["navHome"].text_size), ("button", 10))
        self.assertEqual((home["tick"].type, home["tick"].text_size), ("timer", None))
        self.assertEqual((home["stateIcon"].type, home["stateIcon"].text_size),
                         ("picture", None))
        self.assertEqual(home["title"].exported_name, "title")


class GenerateTestCase(McuNameTestCase):
    """The folder of McuNameTestCase, with an output file beside it."""

    def setUp(self):
        super().setUp()
        self.output = self.root.parent / "screen.json"

    def run_command(self, arguments: list) -> tuple:
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main(arguments)
        return code, output.getvalue(), errors.getvalue()

    def generated(self, *options: str) -> dict:
        """Runs the command for the JSON output, and returns the output's
        data."""
        code, output, errors = self.run_command(
            ["generate", "json", str(self.root), "-o", str(self.output), *options])
        self.assertEqual((code, errors), (0, ""), output)
        return json.loads(self.output.read_text(encoding="utf-8"))


class JsonTest(GenerateTestCase):

    def test_ordinary_names(self):
        self.assertEqual(self.generated(), {
            "generated_by": "nxwright generate", "format": 1, "namespace": "screen",
            "pages": [
                {"id": 0, "name": "page0", "components": [
                    {"id": 1, "name": "title", "type": "text", "text_size": 10},
                    {"id": 2, "name": "hdr", "type": "text", "text_size": 10},
                    {"id": 3, "name": "btn", "type": "button", "text_size": 10},
                    {"id": 4, "name": "tail", "type": "text", "text_size": 10}]},
                {"id": 1, "name": "second", "components": [
                    {"id": 1, "name": "title", "type": "text", "text_size": 10}]}]})

    def test_the_names_for_mcu_code(self):
        self.give(PAGE0, "page0", '"home"')
        self.give(PAGE0, "tail", '"footer"')
        self.give(HEADER, "btn", '"save"')
        self.include_on_second()
        self.set_namespace('"panel"')
        data = self.generated()
        self.assertEqual(data["namespace"], "panel")
        page0, second = data["pages"]
        self.assertEqual((page0["name"], page0["mcu_name"]), ("page0", "home"))
        self.assertNotIn("mcu_name", second)
        self.assertEqual([(component["id"], component["name"], component.get("mcu_name"))
                          for component in page0["components"]],
                         [(1, "title", None), (2, "hdr", None), (3, "btn", "save"),
                          (4, "tail", "footer")])
        # The shared button has the same name for MCU code on the second
        # page, where its ID is another.
        self.assertEqual([(component["id"], component["name"], component.get("mcu_name"))
                          for component in second["components"]],
                         [(1, "title", None), (2, "hdr", None), (3, "btn", "save")])

    def test_the_size_of_a_text_is_absent_for_a_component_without_one(self):
        self.write(SECOND, self.text(SECOND) + VARIABLES)
        components = {component["name"]: component
                      for component in self.generated()["pages"][1]["components"]}
        self.assertEqual(components["title"]["text_size"], 10)
        # A variable has a text only while it stores one.
        self.assertEqual(components["count"], {"id": 2, "name": "count", "type": "variable"})
        self.assertEqual(components["note"],
                         {"id": 3, "name": "note", "type": "variable", "text_size": 12})
        # No screen holds a select's txt_maxl.
        self.assertEqual(components["choice"], {"id": 4, "name": "choice", "type": "select"})

    def test_a_text_size_that_takes_a_defines_value(self):
        self.write("app.toml", self.text("app.toml") + "\n[defines]\nROOM = 30\n")
        self.write(SECOND, self.text(SECOND) + 'txt_maxl = "%ROOM%"\n')

        def size(*options: str) -> int:
            return self.generated(*options)["pages"][1]["components"][0]["text_size"]
        self.assertEqual(size(), 30)
        self.assertEqual(size("--define", "ROOM=40"), 40)

    def test_the_json_output_does_not_accept_with(self):
        # The option adds fields to the C++ header (tests/test_mcu_cpp.py).
        code, _, errors = self.run_command(
            ["generate", "json", str(self.root), "-o", str(self.output), "--with", "names"])
        self.assertEqual((code, errors), (
            1, "nxwright generate: `generate json` does not accept --with, because the JSON "
               "output always has every field\n"))
        self.assertFalse(self.output.exists())


class RefusalTest(GenerateTestCase):
    """The command stops, and writes nothing, for a folder that it cannot
    describe."""

    def refusal(self) -> str:
        """Runs the command, which must fail and write nothing. Returns the
        error it printed, without the command's name."""
        code, output, errors = self.run_command(
            ["generate", "json", str(self.root), "-o", str(self.output)])
        self.assertEqual((code, output), (1, ""))
        self.assertFalse(self.output.exists())
        self.assertTrue(errors.startswith("nxwright generate: "), errors)
        return errors[len("nxwright generate: "):].rstrip("\n")

    def test_each_problem_with_a_name_for_mcu_code(self):
        page0 = self.root / "pages" / "page0.page.toml"
        # The line that an `mcu_name` of title is written on.
        title = self.line_of(PAGE0, 'name = "title"') + 1
        for give, expected in (
                (lambda: self.give(PAGE0, "title", "5"),
                 "%s:%d: component `title` has an `mcu_name` that is not text. Write it in "
                 'quotes, as in `mcu_name = "save"`.' % (page0, title)),
                (lambda: self.give(HEADER, "btn", '"9x"'),
                 "%s:%d: component `btn` has the `mcu_name` `9x`, %s"
                 % (self.root / HEADER, self.line_of(HEADER, 'name = "btn"') + 1, NOT_VALID)),
                (lambda: self.give(PAGE0, "page0", '"self"'),
                 "%s:3: page `page0` has the `mcu_name` `self`, which MCU code uses for the "
                 "page itself. Choose another name." % page0),
                (lambda: self.give(PAGE0, "title", '"tail"'),
                 "%s:%d: components `title` and `tail` of page `page0` would both be `tail` in "
                 "MCU code. Change the `mcu_name` of `title`." % (page0, title)),
                (lambda: self.give(PAGE0, "page0", '"second"'),
                 "%s:3: pages `page0` and `second` would both be `second` in MCU code. Change "
                 "the `mcu_name` of `page0`." % page0),
                (lambda: self.set_namespace("5"),
                 '%s:2: `mcu_namespace` is not text. Write it in quotes, as in `mcu_namespace '
                 '= "screen"`.' % (self.root / "app.toml")),
                (lambda: self.set_namespace('"my screen"'),
                 "%s:2: `mcu_namespace` is `my screen`, %s" % (self.root / "app.toml", NOT_VALID)),
                (lambda: self.set_namespace('"mcu"'),
                 "%s:2: `mcu_namespace` is `mcu`, which nxwright uses for its own MCU code. "
                 "Choose another name." % (self.root / "app.toml"))):
            with self.subTest(expected=expected):
                texts = {path: self.text(path) for path in ("app.toml", PAGE0, HEADER)}
                give()
                try:
                    self.assertEqual(self.refusal(), expected)
                finally:
                    for path, text in texts.items():
                        self.write(path, text)

    def test_a_page_file_that_the_build_rejects(self):
        self.write(SECOND, self.text(SECOND) + '\n[[component]]\nname = "odd"\n'
                                               'type = "nothing"\n')
        self.assertEqual(self.refusal(), "%s: odd: unknown type 'nothing'"
                         % (self.root / "pages" / "second.page.toml"))

    def test_two_components_with_the_same_name(self):
        self.write(SECOND, self.text(SECOND) + "\n" + self.text(SECOND).split("\n\n", 1)[1])
        self.assertEqual(self.refusal(), "%s: two objects are named title"
                         % (self.root / "pages" / "second.page.toml"))

    def test_the_build_still_writes_the_project_file(self):
        # The same folder builds, because the build does not use the names.
        self.give(PAGE0, "title", '"9x"')
        self.refusal()
        build(self.root, self.root.parent / "app.HMI")
        self.assertTrue(is_project_file(self.root.parent / "app.HMI"))


class ReplacingTest(GenerateTestCase):
    """The command replaces only a file that it wrote."""

    def test_a_file_the_command_wrote_is_replaced(self):
        first = self.generated()
        self.give(PAGE0, "title", '"heading"')
        code, output, _ = self.run_command(
            ["generate", "json", str(self.root), "-o", str(self.output)])
        self.assertEqual((code, output), (0, "Wrote %s\n" % self.output))
        second = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertNotEqual(first, second)
        self.assertEqual(second["pages"][0]["components"][0]["mcu_name"], "heading")
        # Nothing is left beside the output.
        self.assertEqual([path.name for path in self.root.parent.iterdir()
                          if path.name.startswith("screen.json")], ["screen.json"])

    def test_any_other_file_is_left_as_it_is(self):
        # Files of a temporary folder: a text, JSON without the mark, and
        # JSON whose mark is another value.
        for content in ("notes\n", '{"pages": []}\n', '{"generated_by": "someone else"}\n',
                        '["nxwright generate"]\n'):
            with self.subTest(content=content):
                self.output.write_text(content, encoding="utf-8")
                code, output, errors = self.run_command(
                    ["generate", "json", str(self.root), "-o", str(self.output)])
                self.assertEqual((code, output), (1, ""))
                self.assertEqual(
                    errors, "nxwright generate: %s exists, and `nxwright generate` did not "
                            "write it, so it was not replaced. Give another file, or remove "
                            "this one.\n" % self.output)
                self.assertEqual(self.output.read_text(encoding="utf-8"), content)

    def test_a_folder_at_the_output(self):
        self.output.mkdir()
        with self.assertRaisesRegex(NxwrightError, r"screen\.json is a folder\. Give the file "
                                                   r"to write\.$"):
            generate("json", self.root, self.output)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_an_output_in_a_folder_that_does_not_exist(self):
        code, _, errors = self.run_command(
            ["generate", "json", str(self.root), "-o", str(self.root.parent / "none" / "a.json")])
        self.assertEqual((code, errors), (1, "nxwright generate: the folder %s does not exist\n"
                                          % (self.root.parent / "none")))

    def test_a_folder_that_is_not_a_source_folder(self):
        code, _, errors = self.run_command(
            ["generate", "json", str(self.root.parent), "-o", str(self.output)])
        self.assertEqual((code, errors), (1, "nxwright generate: %s has no app.toml\n"
                                          % self.root.parent))
        self.assertFalse(self.output.exists())

    def test_a_kind_that_describes_no_project_is_not_written(self):
        for kind in ("cpp-library", "jsn"):
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValueError, "^generate writes the kind json or "
                                                        "cpp, not "):
                    generate(kind, self.root, self.output)
                self.assertFalse(self.output.exists())

    def test_a_file_that_already_has_the_content_is_left_untouched(self):
        self.generated()
        before = self.output.stat()
        code, output, _ = self.run_command(
            ["generate", "json", str(self.root), "-o", str(self.output)])
        self.assertEqual((code, output), (0, "%s is unchanged\n" % self.output))
        after = self.output.stat()
        self.assertEqual((before.st_mtime_ns, before.st_ino), (after.st_mtime_ns, after.st_ino))
        self.assertEqual(generate("json", self.root, self.output).files,
                         ((self.output, False),))


if __name__ == "__main__":
    unittest.main()
