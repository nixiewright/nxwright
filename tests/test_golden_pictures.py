"""Comparing what the screen shows with a golden picture
(nxwright/testing/golden_pictures.py, AppSimulation.compare_screen, and
`nxwright test --update-goldens`)."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from PIL import Image

from nxwright import NxwrightError
from nxwright.cli import main
from nxwright.drawing.drawing_shared import NoteKind
from nxwright.drawing.screen_pictures import ScreenPictures
from nxwright.testing import AppSimulation, ComparedArea
from nxwright.testing.golden_pictures import (NOTE_FLAGS, UPDATE_GOLDENS, compare_pictures,
                                              condition_of, whole_picture)
from tests.test_folder_check import FolderTestCase

GREY = (100, 100, 100)


def picture(changes: dict = None, size: tuple = (10, 10)) -> Image.Image:
    """A grey RGB picture of `size`, with the pixels of `changes`, {(x, y):
    colour}, in their colours."""
    made = Image.new("RGB", size, GREY)
    for place, colour in (changes or {}).items():
        made.putpixel(place, colour)
    return made


def failed_areas(comparison) -> list:
    return [failed.condition.area for failed in comparison.failed]


@contextlib.contextmanager
def updating():
    """Sets NXWRIGHT_UPDATE_GOLDENS to 1 for the block."""
    with mock.patch.dict(os.environ, {UPDATE_GOLDENS: "1"}):
        yield


class ComparingPicturesTest(unittest.TestCase):
    """Two pictures compared without a simulation."""

    def compare(self, screen, conditions):
        return compare_pictures(screen, picture(), conditions, Path("golden.png"))

    def test_a_pixel_changes_past_the_level_difference(self):
        # A pixel that differs by exactly the level difference allowed has
        # not changed. One level more, in any of its channels, and it has.
        whole = [whole_picture((10, 10), 2, 0)]
        self.assertTrue(self.compare(picture({(3, 3): (102, 98, 100)}), whole).passed)
        comparison = self.compare(picture({(3, 3): (100, 100, 103)}), whole)
        self.assertEqual([(failed.changed_pixels, failed.largest_difference)
                          for failed in comparison.failed], [(1, 3)])

    def test_the_number_of_changed_pixels_allowed(self):
        whole = [whole_picture((10, 10), 0, 2)]
        self.assertTrue(self.compare(picture({(0, 0): (0, 0, 0), (1, 0): (0, 0, 0)}),
                                     whole).passed)
        self.assertFalse(self.compare(picture({(0, 0): (0, 0, 0), (1, 0): (0, 0, 0),
                                               (2, 0): (0, 0, 0)}), whole).passed)

    def test_a_condition_counts_only_the_pixels_in_its_rectangle(self):
        area = condition_of(ComparedArea(rectangle=(0, 0, 5, 5)), [], "page0", (10, 10))
        self.assertTrue(self.compare(picture({(5, 5): (0, 0, 0)}), [area]).passed)
        self.assertFalse(self.compare(picture({(4, 4): (0, 0, 0)}), [area]).passed)

    def test_a_rectangle_at_the_edge_is_cut_to_the_picture(self):
        area = condition_of(ComparedArea(rectangle=(-5, 8, 10, 10)), [], "page0", (10, 10))
        self.assertEqual(area.box, (0, 8, 5, 10))

    def test_the_summary_says_how_each_condition_failed(self):
        conditions = [whole_picture((10, 10), 2, 0),
                      condition_of(ComparedArea(rectangle=(0, 0, 2, 2), max_changed_pixels=1),
                                   [], "page0", (10, 10))]
        comparison = self.compare(picture({(0, 0): (0, 0, 0), (1, 1): (90, 100, 100)}),
                                  conditions)
        self.assertEqual(comparison.summary.splitlines(), [
            "The comparison with the golden picture golden.png failed:",
            "- the whole picture: 2 pixels differ by more than 2 levels, and the limit is 0. "
            "The largest difference is 100 levels.",
            "- rectangle (0, 0, 2, 2): 2 pixels differ by more than 2 levels, and the limit is "
            "1. The largest difference is 100 levels."])

    def test_a_left_out_box_is_not_counted_by_the_whole_picture(self):
        whole = whole_picture((10, 10), 2, 0, ((0, 0, 5, 5),))
        self.assertTrue(self.compare(picture({(1, 1): (0, 0, 0)}), [whole]).passed)
        # A pixel left out does not count toward the largest difference either.
        comparison = self.compare(picture({(1, 1): (0, 0, 0), (6, 6): (110, 100, 100)}),
                                  [whole])
        self.assertEqual([(failed.changed_pixels, failed.largest_difference)
                          for failed in comparison.failed], [(1, 10)])
        # An area over the left-out box still counts its pixels.
        area = condition_of(ComparedArea(rectangle=(0, 0, 5, 5)), [], "page0", (10, 10))
        self.assertEqual(failed_areas(self.compare(picture({(1, 1): (0, 0, 0)}),
                                                   [whole, area])),
                         ["rectangle (0, 0, 5, 5)"])

    def test_the_pixels_left_out(self):
        # A pixel that two boxes cover counts once.
        self.assertEqual(whole_picture((10, 10), 2, 0, ((0, 0, 5, 5), (3, 3, 8, 8))).area,
                         "the whole picture, but for 46 pixels left out")
        # A whole picture left out has nothing to count.
        whole = whole_picture((10, 10), 0, 0, ((0, 0, 10, 10),))
        self.assertTrue(self.compare(picture({(1, 1): (0, 0, 0)}), [whole]).passed)

    def test_an_area_gives_a_component_or_a_rectangle(self):
        for area in ({}, {"component": "t0", "rectangle": (0, 0, 1, 1)},
                     {"rectangle": (0, 0, 1)}, {"rectangle": (0, 0, 1.5, 1)}):
            with self.subTest(area=area), self.assertRaises(NxwrightError):
                ComparedArea(**area)


class CompareScreenTest(FolderTestCase):
    """AppSimulation.compare_screen, on the folder of FolderTestCase. Its page
    "page0" has a timer, "tm0", besides "title". The page "second" has a
    text "other", and a text in a font the folder does not have and a
    picture it does not have, which the drawing notes."""

    def setUp(self):
        super().setUp()
        self.write("pages/page0.page.toml", self.text("pages/page0.page.toml")
                   + '\n[[component]]\nname = "tm0"\ntype = "timer"\n')
        self.write("pages/second.page.toml", self.text("pages/second.page.toml")
                   + '\n[[component]]\nname = "other"\ntype = "text"\nx = 0\ny = 40\nw = 100\n'
                     'h = 30\ntxt = "x"\n'
                   + '\n[[component]]\nname = "unknownFont"\ntype = "text"\nx = 0\ny = 80\n'
                     'w = 100\nh = 30\nfont = 7\ntxt = "x"\n'
                   + '\n[[component]]\nname = "unknownPicture"\ntype = "picture"\nx = 0\n'
                     'y = 120\nw = 40\nh = 40\npic = 9\n')
        self.app = AppSimulation(self.root)
        self.goldens = self.root.parent / "goldens"
        self.golden = self.goldens / "page0.png"

    def write_golden(self):
        with updating():
            self.assertTrue(self.app.compare_screen(self.golden).passed)

    def test_the_screen_as_it_was(self):
        self.write_golden()
        comparison = self.app.compare_screen(self.golden)
        self.assertTrue(comparison.passed, comparison.summary)
        self.assertEqual(comparison.summary,
                         "The screen matches the golden picture %s." % self.golden)

    def test_a_change_in_a_component(self):
        # The whole picture allows the change, and the component's condition
        # does not. The component is given by its name or by its ID.
        self.write_golden()
        self.app.send('title.txt="changed"')
        for component in ("title", 1):
            with self.subTest(component=component):
                comparison = self.app.compare_screen(
                    self.golden, max_changed_pixels=3000,
                    areas=[ComparedArea(component=component)])
                self.assertEqual(failed_areas(comparison), ["component `title`"])
        # Elsewhere, the component's condition holds.
        self.assertTrue(self.app.compare_screen(
            self.golden, max_changed_pixels=3000,
            areas=[ComparedArea(rectangle=(200, 200, 100, 100))]).passed)

    def test_a_golden_picture_not_written_yet(self):
        comparison = self.app.compare_screen(self.golden)
        self.assertFalse(comparison.passed)
        self.assertIn("--update-goldens", comparison.not_compared)
        self.assertFalse(self.golden.exists())

    def test_a_golden_picture_of_another_size(self):
        self.goldens.mkdir()
        picture().save(self.golden)
        comparison = self.app.compare_screen(self.golden)
        self.assertEqual(comparison.not_compared,
                         "The screen is 800 by 480 pixels, and the golden picture 10 by 10.")

    def test_the_pictures_of_the_differences(self):
        self.write_golden()
        differences = self.root.parent / "differences"
        self.assertTrue(self.app.compare_screen(self.golden, differences=differences).passed)
        self.assertFalse(differences.exists())
        self.app.send('title.txt="changed"')
        self.app.send("cls 2016")
        # The whole picture allows the change of colour, and the title's
        # condition fails. Only the title's changed pixels are marked.
        comparison = self.app.compare_screen(self.golden, max_changed_pixels=800 * 480,
                                             areas=[ComparedArea(component="title")],
                                             differences=differences)
        self.assertEqual(comparison.written, (differences / "page0.screen.png",
                                              differences / "page0.changes.png"))
        self.assertIn(str(differences / "page0.changes.png"), comparison.summary)
        with Image.open(differences / "page0.changes.png") as changes:
            marked = [(x, y) for x in range(800) for y in range(480)
                      if changes.getpixel((x, y)) == (255, 0, 255)]
        self.assertTrue(marked)
        self.assertTrue(all(x < 100 and y < 30 for x, y in marked))
        with Image.open(differences / "page0.screen.png") as screen:
            self.assertEqual(screen.getpixel((400, 400)), (0, 255, 0))

    def test_the_notes_of_the_drawing(self):
        self.app.send("page second")
        golden = self.goldens / "second.png"
        with updating():
            comparison = self.app.compare_screen(golden)
        self.assertEqual(list(comparison.notes.values()),
                         [NoteKind.STAND_IN_FONT, NoteKind.MISSING_MEDIA])
        self.assertIn("pass allow_stand_in_fonts=True to allow this kind of note",
                      comparison.summary)
        comparison = self.app.compare_screen(golden, allow_stand_in_fonts=True)
        self.assertEqual(list(comparison.notes.values()), [NoteKind.MISSING_MEDIA])
        self.assertTrue(self.app.compare_screen(golden, allow_stand_in_fonts=True,
                                                allow_missing_media=True).passed)

    def test_each_flag_allows_its_own_kind_of_note(self):
        self.write_golden()
        for kind, flag in NOTE_FLAGS.items():
            other = next(each for each in NOTE_FLAGS.values() if each != flag)
            with self.subTest(kind=kind), mock.patch.object(
                    ScreenPictures, "notes", return_value={"title: noted": kind.value}):
                self.assertEqual(self.app.compare_screen(self.golden).notes,
                                 {"title: noted": kind})
                self.assertTrue(self.app.compare_screen(self.golden, **{flag: True}).passed)
                self.assertFalse(self.app.compare_screen(self.golden, **{other: True}).passed)

    def test_an_area_that_cannot_be_compared(self):
        self.write_golden()
        for area, message in (
                (ComparedArea(component="other"), "has no component `other`"),
                (ComparedArea(component="tm0"), "`tm0` has no place on the screen"),
                (ComparedArea(component=3), "has no component with the ID 3"),
                (ComparedArea(rectangle=(800, 0, 10, 10)), "does not cover any pixel")):
            with self.subTest(area=area), self.assertRaisesRegex(NxwrightError, message):
                self.app.compare_screen(self.golden, areas=[area])

    def test_parts_left_out(self):
        self.write_golden()
        self.app.send('title.txt="changed"')
        self.assertFalse(self.app.compare_screen(self.golden).passed)
        for part in ("title", 1, (0, 0, 100, 30), [0, 0, 100, 30]):
            with self.subTest(part=part):
                comparison = self.app.compare_screen(self.golden, left_out=[part])
                self.assertTrue(comparison.passed, comparison.summary)
        # An area of its own still checks the part.
        comparison = self.app.compare_screen(self.golden, left_out=["title"],
                                             areas=[ComparedArea(component="title")])
        self.assertEqual(failed_areas(comparison), ["component `title`"])

    def test_parts_that_cannot_be_left_out(self):
        self.write_golden()
        for left_out, message in (
                (["other"], "has no component `other`"),
                (["tm0"], "`tm0` has no place on the screen"),
                ([3], "has no component with the ID 3"),
                ([(800, 0, 10, 10)], "does not cover any pixel"),
                ([(0, 0, 1)], "a rectangle of left_out must be four whole numbers"),
                ([1.5], "an item of left_out must be"),
                ("title", "left_out must be a list"),
                ((0, 0, 100, 30), "left_out must be a list")):
            with self.subTest(left_out=left_out), self.assertRaisesRegex(NxwrightError, message):
                self.app.compare_screen(self.golden, left_out=left_out)

    def test_a_part_left_out_in_the_picture_of_the_changes(self):
        # When the title is only left out, it shows in grey, with no
        # magenta. When an area also checks the title, every one of its
        # pixels is marked in magenta over the grey, because `cls` painted
        # over the whole screen and changed them all.
        self.write_golden()
        differences = self.root.parent / "differences"
        self.app.send('title.txt="changed"')
        self.app.send("cls 2016")
        changes = differences / "page0.changes.png"
        for areas, title_shown in (([], {(160, 160, 160)}),
                                   ([ComparedArea(component="title")], {(255, 0, 255)})):
            with self.subTest(areas=areas):
                self.app.compare_screen(self.golden, left_out=["title"], areas=areas,
                                        differences=differences)
                with Image.open(changes) as written:
                    title = {written.getpixel((x, y)) for x in range(100) for y in range(30)}
                    self.assertEqual(written.getpixel((400, 400)), (255, 0, 255))
                self.assertEqual(title, title_shown)

    def test_an_update_and_parts_left_out(self):
        # A golden picture that differs only in a part left out is left as
        # it is, unless an area of its own checks the part.
        self.write_golden()
        stored = self.golden.read_bytes()
        self.app.send('title.txt="changed"')
        with updating():
            self.assertTrue(self.app.compare_screen(self.golden, left_out=["title"]).passed)
        self.assertEqual(self.golden.read_bytes(), stored)
        with updating():
            self.assertTrue(self.app.compare_screen(
                self.golden, left_out=["title"], areas=[ComparedArea(component="title")]).passed)
        self.assertNotEqual(self.golden.read_bytes(), stored)
        # A change elsewhere is written.
        stored = self.golden.read_bytes()
        self.app.send("cls 2016")
        with updating():
            self.app.compare_screen(self.golden, left_out=["title"])
        self.assertNotEqual(self.golden.read_bytes(), stored)

    def test_an_update_leaves_a_golden_picture_with_the_same_pixels(self):
        self.write_golden()
        # The same pixels, written with other bytes.
        with Image.open(self.golden) as written:
            written.load()
        written.save(self.golden, compress_level=0)
        stored = self.golden.read_bytes()
        self.write_golden()
        self.assertEqual(self.golden.read_bytes(), stored)
        # A change is written.
        self.app.send('title.txt="changed"')
        self.write_golden()
        self.assertNotEqual(self.golden.read_bytes(), stored)
        self.assertTrue(self.app.compare_screen(self.golden).passed)


class UpdateGoldensOptionTest(unittest.TestCase):
    """`nxwright test --update-goldens` sets NXWRIGHT_UPDATE_GOLDENS to 1 for
    the tests it runs, and puts it back afterwards."""

    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.tests = Path(self._folder.name)
        self.seen = self.tests / "seen.txt"
        (self.tests / "test_seen.py").write_text(
            "import os\nimport unittest\n\n\nclass SeenTest(unittest.TestCase):\n\n"
            "    def test_seen(self):\n"
            "        with open(%r, 'w', encoding='utf-8') as seen:\n"
            "            seen.write(os.environ.get(%r, 'unset'))\n"
            % (str(self.seen), UPDATE_GOLDENS), encoding="utf-8")

    def tearDown(self):
        self._folder.cleanup()

    def run_tests(self, *options) -> int:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main(["test", str(self.tests), *options])

    def test_the_variable_while_the_tests_run(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(UPDATE_GOLDENS, None)
            self.assertEqual(self.run_tests("--update-goldens"), 0)
            self.assertEqual(self.seen.read_text(encoding="utf-8"), "1")
            self.assertNotIn(UPDATE_GOLDENS, os.environ)
            self.assertEqual(self.run_tests(), 0)
            self.assertEqual(self.seen.read_text(encoding="utf-8"), "unset")
            # A value set before is put back.
            os.environ[UPDATE_GOLDENS] = "0"
            self.run_tests("--update-goldens")
            self.assertEqual(os.environ[UPDATE_GOLDENS], "0")
