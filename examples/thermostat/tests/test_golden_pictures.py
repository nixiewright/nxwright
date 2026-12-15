"""These tests compare each page, as the screen shows it, with its golden
picture in `goldens/`. A test fails when a page looks different from its
picture, for example after a picture was replaced by an older version, or
after a change moved a component.

When a page is meant to look different, write its picture again, and check
the new one before you commit it:

    nxwright test examples/thermostat/tests --update-goldens

A failed test writes the screen, and a picture of the changes in magenta,
into `differences/`."""
from pathlib import Path
import unittest

from nxwright.testing import AppSimulation, ComparedArea

from screen import APP

HERE = Path(__file__).resolve().parent
GOLDENS = HERE / "goldens"
DIFFERENCES = HERE / "differences"
# The home page shows the time, so each test starts the screen's clock at
# the same moment: 07:00 on 1 January 2027.
CLOCK = {"rtc0": 2027, "rtc1": 1, "rtc2": 1, "rtc3": 7, "rtc4": 0, "rtc5": 0}


class GoldenPicturesTest(unittest.TestCase):

    def shown(self, page: str) -> AppSimulation:
        """Starts the app, sets its clock, and opens `page`."""
        app = AppSimulation(APP)
        for name, value in CLOCK.items():
            app.send("%s=%d" % (name, value))
        app.send("page %s" % page)
        return app

    def assert_matches(self, app: AppSimulation, page: str, **conditions):
        comparison = app.compare_screen(GOLDENS / ("%s.png" % page), differences=DIFFERENCES,
                                        **conditions)
        self.assertTrue(comparison.passed, comparison.summary)

    def test_home(self):
        # The room's temperature must match exactly, even where the whole
        # page allows a level or two.
        self.assert_matches(self.shown("home"), "home",
                            areas=[ComparedArea(component="roomText", max_level_difference=0)])

    def test_schedule(self):
        self.assert_matches(self.shown("schedule"), "schedule")

    def test_day(self):
        self.assert_matches(self.shown("day"), "day")

    def test_settings(self):
        self.assert_matches(self.shown("settings"), "settings")

    def test_about(self):
        self.assert_matches(self.shown("about"), "about")
