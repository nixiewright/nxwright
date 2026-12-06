"""A page file's includes (page_includes.py): a `[[component]]` table that
holds only `include` stands for the component tables of a .components.toml
file, as if they were written in its place."""
from pathlib import Path
import tomllib
import unittest

from nxwright import NxwrightError
from nxwright.language_server.file_texts import FileTexts
from nxwright.language_server.page_components import (copy_components, delete_components,
                                                       group_components, place_components,
                                                       reorder_components)
from nxwright.language_server.page_editing import properties
from nxwright.language_server.rename import rename
from nxwright.language_server.symbols import file_symbols
from nxwright.source.definitions import definitions
from nxwright.source.folder_index import FolderIndex
from nxwright.source.page_edits import attribute_edits, component_file
from nxwright.source.project_files import build
from nxwright.source.resource_removal import resource_uses
from nxwright.source.source_folder import (folder_reader, nxlang_switch_files,
                                           read_page_components)
from nxwright.testing.simulation import Simulation
from tests.test_folder_check import FolderTestCase
from tests.test_page_components import applied

HEADER = "pages/header.components.toml"
HEADER_TABLES = ('[[component]]\nname = "hdr"\ntype = "text"\nx = 0\ny = 40\nw = 100\nh = 30\n'
                 'txt = "head"\n\n'
                 '[[component]]\nname = "btn"\ntype = "button"\nx = 0\ny = 80\nw = 100\n'
                 'h = 30\n')
INCLUDE = '[[component]]\ninclude = "header.components.toml"\n'
TAIL = '[[component]]\nname = "tail"\ntype = "text"\nx = 0\ny = 120\nw = 100\nh = 30\n'


class IncludeTestCase(FolderTestCase):
    """page0 holds the text "title", the components of HEADER, then the text
    "tail". With `inline`, its page file holds HEADER's tables itself."""

    def setUp(self):
        super().setUp()
        self.base = self.text("pages/page0.page.toml")
        self.write(HEADER, HEADER_TABLES)
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE + "\n" + TAIL)
        self.documents = FileTexts()

    def inline(self):
        self.write("pages/page0.page.toml", self.base + "\n" + HEADER_TABLES + "\n" + TAIL)

    def include_on_second(self):
        self.write("pages/second.page.toml", self.text("pages/second.page.toml") + "\n" + INCLUDE)

    def index(self) -> FolderIndex:
        return FolderIndex(self.root, self.documents.read)

    def read(self):
        return self.documents.folder_reader(self.root)

    def errors(self) -> list:
        return [(finding.place, finding.message) for finding in self.check().errors()]

    def line_of(self, path: str, text: str) -> int:
        """Returns the line, from 1, of the first line of `path` that is `text`."""
        return self.text(path).split("\n").index(text) + 1


class BuildTest(IncludeTestCase):

    def test_built_as_if_written_in_place(self):
        build(self.root, Path(self._folder.name) / "included.HMI")
        self.inline()
        build(self.root, Path(self._folder.name) / "inline.HMI")
        self.assertEqual((Path(self._folder.name) / "included.HMI").read_bytes(),
                         (Path(self._folder.name) / "inline.HMI").read_bytes())

    def test_the_components_take_the_include_tables_place(self):
        _, components = read_page_components(folder_reader(self.root), "page0")
        self.assertEqual([component.name for component in components],
                         ["page0", "title", "hdr", "btn", "tail"])

    def test_several_includes_anywhere_in_the_order(self):
        self.write("pages/bar.components.toml", TAIL.replace("tail", "bar"))
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE.replace("header", "bar")
                   + "\n" + TAIL + "\n" + INCLUDE)
        _, components = read_page_components(folder_reader(self.root), "page0")
        self.assertEqual([component.name for component in components],
                         ["page0", "title", "bar", "tail", "hdr", "btn"])
        self.assertEqual(self.errors(), [])

    def test_the_simulator_and_the_code_use_included_components(self):
        self.write("pages/page0.nx", 'on page0.load:\n  hdr.txt = "on"\n')
        simulation = Simulation(self.root)
        self.assertEqual(simulation.values()["hdr.txt"], "on")


class ErrorTest(IncludeTestCase):

    def test_a_missing_file(self):
        self.write(HEADER, "")
        (self.root / HEADER).unlink()
        self.assertEqual(self.errors(), [
            ("pages/page0.page.toml:%d" % self.line_of("pages/page0.page.toml",
                                                       'include = "header.components.toml"'),
             "%s does not exist" % HEADER)])

    def test_a_name_the_page_has(self):
        self.write(HEADER, HEADER_TABLES.replace('"btn"', '"title"'))
        self.assertEqual(self.errors(), [
            ("%s:10" % HEADER, "two objects are named title")])

    def test_a_value_the_build_rejects(self):
        self.write(HEADER, HEADER_TABLES + "xcen = 5\n")
        self.assertEqual(self.errors()[0][0], "%s:10" % HEADER)

    def test_an_included_file_includes_no_other(self):
        self.write(HEADER, HEADER_TABLES + "\n" + INCLUDE)
        self.assertEqual(self.errors(), [
            ("%s:18" % HEADER, "an included file cannot include another")])

    def test_an_include_table_holds_nothing_else(self):
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE + 'name = "x"\n')
        self.assertEqual(self.errors(), [
            ("pages/page0.page.toml:%d" % self.line_of("pages/page0.page.toml",
                                                       'include = "header.components.toml"'),
             "an include table can have only the keys `include` and `follow_page_lock`, but "
             "this one also has `name`")])

    def test_follow_page_lock_is_true_or_false(self):
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE + 'follow_page_lock = 1\n')
        self.assertEqual(self.errors(), [
            ("pages/page0.page.toml:%d" % self.line_of("pages/page0.page.toml",
                                                       'include = "header.components.toml"'),
             "`follow_page_lock` must be true or false")])

    def test_follow_page_lock_builds_as_without_it(self):
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE
                   + "follow_page_lock = false\n\n" + TAIL)
        build(self.root, Path(self._folder.name) / "included.HMI")
        self.inline()
        build(self.root, Path(self._folder.name) / "inline.HMI")
        self.assertEqual((Path(self._folder.name) / "included.HMI").read_bytes(),
                         (Path(self._folder.name) / "inline.HMI").read_bytes())

    def test_a_file_of_another_kind(self):
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE.replace(
            "header.components.toml", "header.toml"))
        self.assertEqual(self.errors(), [
            ("pages/page0.page.toml:%d" % self.line_of("pages/page0.page.toml",
                                                       'include = "header.toml"'),
             "included files must use the `.components.toml` extension")])

    def test_an_included_file_that_is_not_toml(self):
        self.write(HEADER, "[[component]\n")
        self.assertEqual([place for place, _ in self.errors()], ["%s:1" % HEADER])

    def test_an_included_file_holds_only_components(self):
        self.write(HEADER, "[page]\n" + HEADER_TABLES)
        self.assertEqual(self.errors(), [
            (HEADER, "an included file can have only `[[component]]` tables")])


class EditTest(IncludeTestCase):

    def apply(self, edits: dict):
        for path, file_edits in edits.items():
            self.write(path, applied(self.text(path), file_edits))

    def test_an_attribute_is_set_in_the_included_file(self):
        page_text = self.text("pages/page0.page.toml")
        self.assertEqual(component_file(self.index(), "page0", "hdr"), HEADER)
        edits = attribute_edits(self.index(), self.read(), "page0", "hdr", {"txt": "new"})
        self.apply({HEADER: edits})
        self.assertEqual(tomllib.loads(self.text(HEADER))["component"][0]["txt"], "new")
        self.assertEqual(self.text("pages/page0.page.toml"), page_text)

    def test_the_properties_and_the_outline_give_the_included_file(self):
        self.assertEqual(properties(self.index(), self.read(), "page0", "hdr")["path"], HEADER)
        self.assertEqual([symbol.name for symbol in file_symbols(self.index(), HEADER)],
                         ["hdr", "btn"])
        page = file_symbols(self.index(), "pages/page0.page.toml")[0]
        self.assertEqual([symbol.name for symbol in page.children], ["title", "tail"])

    def test_a_move_in_the_preview(self):
        edits = place_components(self.index(), self.read(), "page0",
                                 {"btn": {"x": 5, "y": 6, "w": 7, "h": 8},
                                  "tail": {"x": 1, "y": 2, "w": 3, "h": 4}})
        self.assertEqual(sorted(edits), [HEADER, "pages/page0.page.toml"])
        self.apply(edits)
        btn = tomllib.loads(self.text(HEADER))["component"][1]
        self.assertEqual([btn[key] for key in "xywh"], [5, 6, 7, 8])

    def test_a_rename_changes_the_table_and_the_code(self):
        self.include_on_second()
        self.write("pages/page0.nx", 'on page0.load:\n  hdr.txt = "a"\n')
        self.write("pages/second.nx", 'on second.load:\n  hdr.txt = "b"\n')
        line = self.line_of(HEADER, 'name = "hdr"') - 1
        found = rename(self.index(), HEADER, line, 9, "heading", folder_reader(self.root),
                       lambda path: (self.root / path).is_file())
        self.assertEqual(sorted(found["edits"]), [HEADER, "pages/page0.nx", "pages/second.nx"])

    def test_ctrl_click_opens_the_included_table(self):
        self.write("pages/page0.nx", 'on page0.load:\n  hdr.txt = "a"\n')
        found = definitions(self.index(), "pages/page0.nx", 1, 3)
        self.assertEqual([(place.path, place.line) for place in found],
                         [(HEADER, self.line_of(HEADER, 'name = "hdr"') - 1)])

    def test_deleted_from_the_included_file(self):
        found = delete_components(self.index(), self.read(), "page0", ["btn"])
        self.assertEqual(list(found["edits"]), [HEADER])
        self.apply(found["edits"])
        self.assertEqual([table["name"] for table in
                          tomllib.loads(self.text(HEADER))["component"]], ["hdr"])

    def test_a_group_in_a_shared_file_takes_a_number_no_including_page_uses(self):
        self.include_on_second()
        self.write("pages/second.page.toml", self.text("pages/second.page.toml")
                   + '\n[[component]]\nname = "own"\ntype = "text"\nx = 0\ny = 0\nw = 10\n'
                   'h = 10\ngroupid0 = 1\n')
        self.apply(group_components(self.index(), self.read(), "page0", ["hdr", "btn"], True))
        tables = tomllib.loads(self.text(HEADER))["component"]
        self.assertEqual([table["groupid0"] for table in tables], [2, 2])

    def lock_second(self, follow: str = ""):
        locked = self.text("pages/second.page.toml").replace(
            'name = "second"\n', 'name = "second"\nlocked = true\n', 1)
        self.write("pages/second.page.toml", locked + "\n" + INCLUDE + follow)

    def test_a_locked_page_that_includes_the_file_rejects_the_edit(self):
        self.lock_second()
        with self.assertRaisesRegex(NxwrightError, "^hdr is in pages/header.components.toml, "
                                                   "which the locked page second includes$"):
            attribute_edits(self.index(), self.read(), "page0", "hdr", {"txt": "new"})

    def test_a_locked_page_that_does_not_follow_its_lock_allows_the_edit(self):
        self.lock_second("follow_page_lock = false\n")
        self.assertTrue(attribute_edits(self.index(), self.read(), "page0", "hdr", {"txt": "new"}))

    def test_a_delete_from_a_file_other_pages_include(self):
        self.include_on_second()
        with self.assertRaisesRegex(NxwrightError, "^btn is in pages/header.components.toml, "
                                                   "which other pages include too$"):
            delete_components(self.index(), self.read(), "page0", ["btn"])

    def test_an_include_moves_as_one_table(self):
        self.apply({"pages/page0.page.toml": reorder_components(
            self.index(), self.read(), "page0", ["tail"], "backward")})
        _, components = read_page_components(folder_reader(self.root), "page0")
        self.assertEqual([component.name for component in components],
                         ["page0", "title", "tail", "hdr", "btn"])
        with self.assertRaisesRegex(NxwrightError, "^hdr is in pages/header.components.toml: "
                                                   "move its include table in the page file "
                                                   "instead$"):
            reorder_components(self.index(), self.read(), "page0", ["hdr"], "forward")

    def test_copied_from_the_included_file(self):
        copied = copy_components(self.index(), self.read(), "page0", ["btn", "tail"])
        self.assertEqual(copied["text"], HEADER_TABLES.split("\n\n")[1] + "\n" + TAIL)

    def test_a_resource_used_in_an_included_file(self):
        self.write(HEADER, HEADER_TABLES + 'font = "NotoSans24"\n')
        _, _, uses = resource_uses(self.root, "font", "NotoSans24")
        self.assertIn((HEADER, self.line_of(HEADER, 'font = "NotoSans24"')),
                      [(use.path, use.line) for use in uses])


class TablesAsWrittenTest(IncludeTestCase):
    """A page file with an include builds the same project file as one with
    the included tables written in the include's place, whichever valid TOML
    form its tables are written in."""

    def assert_built_as_inline(self, own_tables: str, header_tables: str = HEADER_TABLES):
        """Builds page0 with an include of a file that contains
        `header_tables`, followed by `own_tables`. Builds it again with
        HEADER_TABLES written in the include's place, and asserts that the
        two project files are identical."""
        self.write(HEADER, header_tables)
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE + "\n" + own_tables)
        build(self.root, Path(self._folder.name) / "included.HMI")
        self.write("pages/page0.page.toml",
                   self.base + "\n" + HEADER_TABLES + "\n" + own_tables)
        build(self.root, Path(self._folder.name) / "inline.HMI")
        self.assertEqual((Path(self._folder.name) / "included.HMI").read_bytes(),
                         (Path(self._folder.name) / "inline.HMI").read_bytes())

    def test_a_header_written_with_spaces(self):
        self.assert_built_as_inline(TAIL.replace("[[component]]", "[[ component ]]"))

    def test_a_header_with_spaces_in_the_included_file(self):
        self.assert_built_as_inline(
            TAIL, HEADER_TABLES.replace("[[component]]", "[[ component ]]"))

    def test_an_include_key_written_with_an_escape(self):
        self.assert_built_as_inline(TAIL)
        included = (Path(self._folder.name) / "included.HMI").read_bytes()
        self.write("pages/page0.page.toml", self.base + "\n" + INCLUDE.replace(
            "include =", '"incl\\u0075de" =') + "\n" + TAIL)
        build(self.root, Path(self._folder.name) / "escaped.HMI")
        self.assertEqual((Path(self._folder.name) / "escaped.HMI").read_bytes(), included)

    def test_a_text_with_a_line_that_looks_like_a_header(self):
        self.assert_built_as_inline(
            TAIL + 'txt_maxl = 30\ntxt = """\n[[component]]\n"""\n')

    def test_an_error_in_a_table_after_the_include(self):
        self.write("pages/page0.page.toml", self.text("pages/page0.page.toml") + "xcen = 5\n")
        self.assertEqual(self.errors()[0][0], "pages/page0.page.toml:%d" % (
            self.line_of("pages/page0.page.toml", 'name = "tail"') - 1))


class SharedFileTest(IncludeTestCase):
    """What the check and the readers of a page's tables do with a file
    that page0 and second both include."""

    def setUp(self):
        super().setUp()
        self.include_on_second()

    def findings(self, rule: str) -> list:
        return [(finding.file, finding.line) for finding in self.check().findings()
                if finding.rule == rule]

    def test_an_error_in_the_shared_file_is_reported_once(self):
        self.write(HEADER, HEADER_TABLES + "xcen = 5\n")
        self.assertEqual([place for place, _ in self.errors()], ["%s:10" % HEADER])

    def test_an_error_in_a_file_included_at_different_places_is_reported_once(self):
        # btn has ID 4 on page0 and ID 3 on second. The message gives its
        # name, which is the same on both pages.
        self.write("pages/page0.page.toml", self.base + "\n" + TAIL + "\n" + INCLUDE)
        self.write(HEADER, HEADER_TABLES + "xcen = 5\n")
        self.assertEqual(self.errors(), [("%s:10" % HEADER, "btn: xcen must be from 0 to 2")])

    def test_an_error_in_a_shared_code_file_is_reported_once(self):
        self.write("pages/lib/shared.nx", "function broken()\n  sys0 = 1\n")
        for page in ("page0", "second"):
            self.write("pages/%s.nx" % page, 'include "lib/shared.nx"\n')
        self.assertEqual([place for place, _ in self.errors()], ["pages/lib/shared.nx:1"])

    def test_a_read_of_an_attribute_the_screen_lacks(self):
        self.use_screen("NX4832F035")
        self.write("pages/page0.nx", "on page0.load:\n  sys0 = hdr.aph\n")
        self.assertEqual(
            [(finding.file, finding.line, finding.message) for finding in self.check().findings()
             if finding.rule == "attribute-reads-0"],
            [("pages/page0.nx", 2,
              "`hdr.aph` reads as 0: the NX4832F035 does not have attribute `aph`")])

    def test_an_event_of_a_shared_component_in_a_shared_code_file(self):
        self.write("pages/lib/shared.nx", 'on hdr.up:\n  hdr.txt = "up"\n')
        for page in ("page0", "second"):
            self.write("pages/%s.nx" % page, 'include "lib/shared.nx"\n')
        self.assertEqual(self.check().findings(), [])

    def test_an_event_that_a_shared_components_type_lacks(self):
        self.write(HEADER, HEADER_TABLES.replace(
            'txt = "head"\n', 'txt = "head"\nevents = ["down", "up", "timer"]\n'))
        self.write("pages/page0.nx", "on hdr.timer:\n  sys0 = 2\n")
        self.assertEqual(self.findings("event-never-runs"), [("pages/page0.nx", 1)])

    def test_the_placeholder_of_a_component_after_the_include(self):
        self.write("app.toml", self.text("app.toml") + "\n[defines]\nLEFT = 12\n")
        self.write("pages/page0.page.toml", self.text("pages/page0.page.toml").replace(
            '"tail"\ntype = "text"\nx = 0', '"tail"\ntype = "text"\nx = "%LEFT%"'))
        shown = {entry["name"]: entry["value"] for entry in properties(
            self.index(), self.read(), "page0", "tail")["attributes"]}
        self.assertEqual(shown["x"], "%LEFT%")
        shown = {entry["name"]: entry["value"] for entry in properties(
            self.index(), self.read(), "page0", "btn")["attributes"]}
        self.assertEqual(shown["x"], 0)


class NxlangSwitchTest(IncludeTestCase):
    """The switch to nxlang of a folder whose code uses an included
    component."""
    language = "nextion"

    def test_code_that_uses_an_included_component(self):
        self.write("pages/page0.nx", "on page0.load:\n  sys0=hdr.x+hdr.y*2\n")
        files = nxlang_switch_files(self.root)
        self.assertIn("sys0=(hdr.x+hdr.y)*2", files["pages/page0.nx"])


if __name__ == "__main__":
    unittest.main()
