"""The TFT files of the TJC Editor's releases from 1.60.2 to 1.68.2, which
nxwright reads and decompiles by the rules of the Nextion Editor version each
follows (firmware_versions.nextion_rules_of).

The probes of each release (tools/tft/probing/tjc_editor_*_probes.py) keep
the user code that the release writes for a project of program.s, on T0, K0,
T1, and X5, and on each of X2, X3, and X7 that the release has. The tests
decode each file by the rules of its release and series, and check that its
program.s decodes to the same source as the user code that nxwright
compiles for the same project with 1.68.2's numbers.
test_decompiling_numbers.py checks the Nextion Editor's older releases the
same way.
"""
from dataclasses import replace
import importlib
import pkgutil
import unittest

from nxwright.project.screen_models import NEXTION, TJC, model_named
from nxwright.tft import frame
from nxwright.tft.decompiling import numbers
from nxwright.tft.decompiling.code import decoded_lines
from nxwright.tft.decompiling.decoded_file import CodeRun, decoded_user_code
from nxwright.tft.firmware_versions import TJC_RELEASES_PROBED, nextion_rules_of
from nxwright.tft.tft_file import layout_of, split_blocks
from tools.tft import probing
from tools.tft.probing.probe_runner import TJC_BASE_MODELS, TJC_SERIES_MODELS
from tools.tft.probing.statement_probes import program_blocks
from tests.tft.unit_inputs import decoded_file_of, piece, probe_project, user_code_of

# The module of the probes of each TJC Editor release, oldest first.
_MODULES = sorted((importlib.import_module("tools.tft.probing." + module.name)
                   for module in pkgutil.iter_modules(probing.__path__)
                   if module.name.startswith("tjc_editor_") and "component" not in module.name),
                  key=lambda module: module.VERSION)


def _program_probes(module) -> list:
    """Returns the probes of program.s of a release's module: on T0, K0, T1,
    and X5, then on each of X2, X3, and X7 that the release has."""
    return module.PROBES + [probes[0] for probes in module.X_SERIES_PROBES.values()]


def _model_lacked_operands(module, probe) -> frozenset:
    """Returns the system variables of its series that the model of
    `probe`, of the TJC Editor release of `module`, does not have
    (numbers.model_lacked_operands)."""
    for series, probes in module.X_SERIES_PROBES.items():
        if probe is probes[0]:
            return numbers.model_lacked_operands(model_named(TJC_SERIES_MODELS[series]),
                                                 module.VERSION)
    return frozenset()


class RulesTest(unittest.TestCase):
    """The Nextion Editor version whose rules a TJC Editor version follows."""

    def test_the_version_of_the_same_number(self):
        for version in ((1, 60, 2), (1, 61, 7), (1, 64, 1), (1, 65, 1), (1, 66, 4), (1, 67, 3)):
            with self.subTest(version=version):
                self.assertEqual(nextion_rules_of(TJC, version, "T"), version)

    def test_where_the_tjc_editor_is_ahead(self):
        # P's cdx.dll from 1.67.6 on, and T1's beep from 1.65.5 on and its
        # GPIO commands from 1.67.2 on.
        self.assertEqual(nextion_rules_of(TJC, (1, 67, 6), "P"), (1, 68, 1))
        self.assertEqual(nextion_rules_of(TJC, (1, 65, 5), "F"), (1, 67, 1))
        self.assertEqual(nextion_rules_of(TJC, (1, 65, 4), "F"), (1, 65, 4))
        self.assertEqual(nextion_rules_of(TJC, (1, 67, 2), "F"), (1, 68, 1))
        self.assertEqual(nextion_rules_of(TJC, (1, 67, 2), "T"), (1, 67, 2))
        self.assertEqual(nextion_rules_of(TJC, (1, 68, 3), "T"), (1, 68, 2))

    def test_outside_the_releases_probed(self):
        self.assertEqual((TJC_RELEASES_PROBED[0], TJC_RELEASES_PROBED[-1]),
                         ((1, 60, 2), (1, 68, 3)))
        self.assertIsNone(nextion_rules_of(TJC, (1, 60, 1), "T"))
        # A later version follows the newest rules, the same as a later version
        # of the Nextion Editor. read_decoded still fails on its files.
        self.assertEqual(nextion_rules_of(TJC, (1, 68, 4), "T"), (1, 68, 2))
        self.assertEqual(nextion_rules_of(NEXTION, (1, 60, 1), "T"), (1, 60, 1))


class NumbersTest(unittest.TestCase):
    """The steps of the numbers that only the TJC Editor's files show."""

    def test_p_of_1_64(self):
        # It has beep, meup, gets, sets, and beepset, but not getv.
        older = numbers.commands("P", (1, 64, 1))
        self.assertTrue({"beep", "meup", "gets", "sets", "beepset"} <= set(older))
        self.assertNotIn("getv", older)
        self.assertNotIn("beep", numbers.commands("P", (1, 63, 3)))

    def test_x3_before_1_68_1(self):
        # X3 lacks the system variables of the GPIO pins, the PWM outputs, and
        # the clock in 1.60.2 and 1.61.7, and only the clock's from 1.63.1 to
        # 1.67.6. Each system variable above the missing ones is numbered one
        # lower for each missing one. The numbers below are the ones the TJC
        # Editor 1.60.2, 1.63.1, and 1.67.6 wrote.
        x3, x2 = model_named("TJC8048X350"), model_named("TJC8048X250")
        cases = (((1, 60, 2), {"tch3": (4, 0x18), "baud": (4, 0x1d), "spay": (4, 0x26),
                               "volume": (8, 0x11), "BLUE": (4, 0x19)},
                  {"pio0", "pwm4", "pwmf", "rtc0", "rtc6", "scache"}),
                 ((1, 63, 1), {"tch3": (4, 0x1b), "pio0": (4, 0x15), "baud": (4, 0x29),
                               "spay": (4, 0x33), "scache": (8, 0x11), "volume": (8, 0x12),
                               "BLUE": (4, 0x25)}, {"rtc0", "rtc6"}),
                 ((1, 67, 6), {"pio0": (4, 0x15), "baud": (4, 0x29), "spay": (4, 0x33),
                               "volume": (8, 0x12), "BLUE": (4, 0x25)}, {"rtc0", "rtc6"}),
                 ((1, 68, 1), {"rtc0": (4, 0x14), "baud": (4, 0x30)}, set()))
        for version, numbered, lacked in cases:
            with self.subTest(version=version):
                found = numbers.operands("P", nextion_rules_of(TJC, version, "P"),
                                         numbers.model_lacked_operands(x3, version))
                self.assertEqual({name: found[name] for name in numbered}, numbered)
                self.assertEqual(lacked & set(found), set())
                self.assertEqual(numbers.model_lacked_operands(x2, version), frozenset())

    def test_t1_before_1_63(self):
        # The TJC Editor's T1 lacks getv, repo, wepo, and piccolor before
        # 1.63, and spstr before 1.61.1, in addition to what F lacks before 1.65.
        lacked = {"getv", "repo", "wepo", "piccolor", "xnum", "cuts", "gets", "sets", "beep",
                  "cfgpio"}
        self.assertEqual(lacked & set(numbers.commands("F", (1, 61, 7))), set())
        self.assertNotIn("spstr", numbers.commands("F", (1, 60, 2)))
        self.assertIn("spstr", numbers.commands("F", (1, 61, 7)))


class ReleasesTest(unittest.TestCase):
    """The probes each TJC Editor release keeps."""

    def test_each_release_has_its_probes(self):
        self.assertEqual([module.VERSION for module in _MODULES], list(TJC_RELEASES_PROBED[:-1]))
        for module in _MODULES:
            with self.subTest(module.__name__):
                self.assertEqual(sorted(probe.base for probe in module.PROBES),
                                 ["F", "K", "P", "T"])

    def test_program_s_of_each_release(self):
        checked = 0
        for module in _MODULES:
            for probe in _program_probes(module):
                version = nextion_rules_of(TJC, module.VERSION, probe.base)
                project = probe_project(probe)
                decoded, attribute_of_entry = decoded_file_of(project)
                skipped = layout_of(version).first_blocks - 1
                blocks = split_blocks(piece(probe, "program-s"))[skipped:]
                appended = numbers.as_written(frame.APPENDED_PAGE_0[probe.base], probe.base,
                                              version)
                ours = split_blocks(program_blocks(project)["program-s"])
                with self.subTest(probe.name):
                    self.assertEqual(blocks[-2:], [appended, b""])
                    theirs = replace(decoded, version=version,
                                     model_lacked_operands=_model_lacked_operands(module, probe))
                    self.assertEqual(
                        decoded_lines(CodeRun(0, blocks[:-2]), None, theirs, attribute_of_entry),
                        decoded_lines(CodeRun(0, ours), None, decoded, attribute_of_entry))
                checked += 1
        # T0, K0, T1, and X5 in each release; X3 in each, X2 from 1.64.1, and
        # X7 from 1.66.1.
        self.assertEqual(checked, 4 * 13 + 13 + 10 + 8)

    def test_each_file_decodes_whole(self):
        for module in _MODULES:
            for probe in _program_probes(module):
                version = nextion_rules_of(TJC, module.VERSION, probe.base)
                model = model_named(TJC_BASE_MODELS[probe.base])
                with self.subTest(probe.name):
                    decoded = decoded_user_code(user_code_of(probe, version), probe.base,
                                                model.name, 0, "iso-8859-1", version)
                    self.assertEqual([page.objects[0].name.text for page in decoded.pages],
                                     ["page0"])


if __name__ == "__main__":
    unittest.main()
