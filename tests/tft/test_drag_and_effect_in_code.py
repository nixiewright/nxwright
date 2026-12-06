"""Code that reads a component's drag, effect, first, or time on T, K, and
F, in the match check and in the statement encoder
(component_types.code_entry).

Those series have none of the four, but the Nextion Editor 1.68.2 compiles
code that reads one, and writes the entry number that the attribute has on
P: 4 for a drag, 15 for an effect, 16 for a first, and 17 for a time
(ResearchNotes/tft/attributes-in-code.md). The probes that read them keep
the Nextion Editor's blocks for those lines as their fixtures
(tests/tft/test_other_attributes.py).

Each page here has a text t0 that can be dragged, a text t1 with an opening
effect, and a timer tm0. The page has 33 entries and a text has 41, so the
first entry of t0 is 33 and that of t1 is 74.
"""
import unittest

from nxwright.tft.compile_context import CompileContext
from nxwright.tft.matching import Need, matched_rules, project_needs, unmatched
from nxwright.tft.statements import CodePlace, StatementError, encode_line
from tools.tft.probing.text_probes import text_component
from tools.tft.probing.timer_probes import timer_component
from tests.tft.unit_inputs import page, project_of

_SYS0 = "05 00 00 00 00"
_PLACE = CodePlace(0, "page0", "up")
# Each read, with the entry the Nextion Editor wrote for it on T, K, and F.
_READS = {"sys0=t0.drag": 0x25, "sys0=t0.effect": 0x30, "sys0=t1.drag": 0x4E,
          "sys0=t1.effect": 0x59, "sys0=t1.first": 0x5A, "sys0=t1.time": 0x5B}


class DragAndEffectInCodeTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.rules = matched_rules()
        cls.projects = {
            series: project_of(page(
                text_component("t0", y=10, drag=1),
                text_component("t1", y=50, effect=1, first=40, time=500), timer_component(),
                series=series, code="on page0.up:\n  sys0=1\n", strict=True),
                series=series, strict=True, fonts=0)
            for series in ("T", "K", "F")}

    def covered(self, line: str, series: str) -> bool:
        context = next(need.context for need in project_needs(self.projects[series])
                       if need.kind == "code" and need.subject == "event")
        need = Need("code", "event", line, context=context, series=series)
        return unmatched([need], self.rules) == []

    def encoded(self, line: str, series: str) -> str:
        return encode_line(line, _PLACE, CompileContext(self.projects[series])).hex(" ")

    def test_a_read_is_the_entry_that_p_gives_the_attribute(self):
        for series in self.projects:
            for line, entry in _READS.items():
                with self.subTest(line, series=series):
                    self.assertTrue(self.covered(line, series))
                    self.assertEqual(self.encoded(line, series),
                                     "%s 3d 01 %02x 00 00 00" % (_SYS0, entry))

    def test_a_set_is_not_covered(self):
        # Code cannot change any of the four on T, K, or F. nxwright's build
        # rejects a line that sets one, and the match check does not cover it.
        for series in self.projects:
            for line in ("t0.drag=1", "t1.effect=sys0", "t1.first=10", "t1.time=sys0"):
                with self.subTest(line, series=series):
                    self.assertFalse(self.covered(line, series))

    def test_a_component_without_the_attribute_has_no_entry_of_it(self):
        # A timer has no drag and no effect. A text without an opening effect
        # has no first and no time.
        for series in self.projects:
            for line in ("sys0=tm0.drag", "sys0=tm0.effect", "sys0=t0.first", "sys0=t0.time"):
                with self.subTest(line, series=series):
                    self.assertFalse(self.covered(line, series))
                    with self.assertRaisesRegex(StatementError, "is not encoded"):
                        self.encoded(line, series)


if __name__ == "__main__":
    unittest.main()
