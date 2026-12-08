"""The Editor tool's table of the two editors it drives
(tools/editor/editor_brands.py). The tests need neither editor nor
pywinauto."""
import importlib.util
import sys
import unittest
from unittest import mock

from nxwright.project.screen_models import MODELS, NEXTION, model_named
from tools.editor import editor_brands
from tools.editor.editor_brands import (EDITOR_PROGRAM, NEXTION_EDITOR, TJC_EDITOR, brand_driven,
                                        brand_of_program, device_id, model_with_device_id)


class OtherSystemsTest(unittest.TestCase):

    def test_the_module_loads_without_the_windows_registry(self):
        # nxwright's tests load this module on Linux and macOS too, where Python
        # has no winreg and installed_program finds no editor. The test loads a
        # separate copy of the module, so that the editors the other tests
        # imported stay the same objects. Those tests compare editors by
        # identity.
        spec = importlib.util.spec_from_file_location("editor_brands_elsewhere",
                                                      editor_brands.__file__)
        copy = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"winreg": None}), \
                mock.patch.object(sys, "platform", "linux"):
            spec.loader.exec_module(copy)
            self.assertIsNone(copy.installed_program(copy.TJC_EDITOR))


class BrandOfProgramTest(unittest.TestCase):

    def test_each_editor_by_its_programs_file_name(self):
        for program, brand in ((r"C:\Program Files (x86)\Nextion Editor\Nextion Editor.exe",
                                NEXTION_EDITOR),
                               # The program's name in the zips of older releases.
                               (r"C:\Releases\1.63.3\NextionEditor.exe", NEXTION_EDITOR),
                               (r"C:\Program Files (x86)\TJC Editor\USART HMI.exe", TJC_EDITOR),
                               (r"C:\TJC\usart hmi.EXE", TJC_EDITOR)):
            with self.subTest(program=program):
                self.assertIs(brand_of_program(program), brand)

    def test_another_program_is_refused(self):
        with self.assertRaisesRegex(ValueError, r"editor\.exe is not a program the tool knows: "
                                                r"it drives the Nextion Editor .*TJC Editor"):
            brand_of_program(r"C:\Tools\editor.exe")

    def test_the_editor_driven(self):
        self.assertIs(brand_driven({}), NEXTION_EDITOR)
        self.assertIs(brand_driven({EDITOR_PROGRAM: ""}), NEXTION_EDITOR)
        self.assertIs(brand_driven({EDITOR_PROGRAM: r"C:\TJC Editor\USART HMI.exe"}), TJC_EDITOR)
        with self.assertRaises(ValueError):
            brand_driven({EDITOR_PROGRAM: r"C:\Tools\editor.exe"})


class DeviceIdTest(unittest.TestCase):

    def test_the_rule_gives_every_nextion_models_device_id(self):
        for model in MODELS:
            with self.subTest(model=model.name):
                self.assertEqual(device_id(model.name), model.device_id)

    def test_a_tjc_models_device_id(self):
        # As a project the TJC Editor 1.68.3 saved for TJC3224K024 gives it.
        self.assertEqual(device_id("TJC3224K024"), bytes.fromhex("cfd5a443"))

    def test_the_model_with_a_device_id(self):
        models = TJC_EDITOR.new_project.models["X5"]
        self.assertEqual(model_with_device_id(models, device_id("TJC4827X543")), "TJC4827X543")
        self.assertIsNone(model_with_device_id(models, device_id("TJC3224T024")))


class TableTest(unittest.TestCase):

    def test_the_tjc_editors_models_by_series(self):
        models = TJC_EDITOR.new_project.models
        self.assertEqual(tuple(models), TJC_EDITOR.series)
        self.assertEqual({series: len(names) for series, names in models.items()},
                         {"T0": 8, "T1": 11, "K0": 8, "X2": 20, "X3": 9, "X5": 8, "X7": 16})
        names = [name for series in models.values() for name in series]
        self.assertEqual(len(set(names)), 80)
        # No two models share a device ID, so a device ID tells the model.
        self.assertEqual(len({device_id(name) for name in names}), 80)

    def test_the_nextion_editors_models_by_series(self):
        # Every model of every series, each listed once, in its own series.
        listed = NEXTION_EDITOR.new_project.models
        self.assertEqual(tuple(listed), NEXTION_EDITOR.series)
        for series, names in listed.items():
            for name in names:
                with self.subTest(name=name):
                    self.assertEqual(model_named(name).series, series)
        self.assertEqual(sorted(name for names in listed.values() for name in names),
                         sorted(model.name for model in MODELS if model.brand is NEXTION))

    def test_the_tjc_editors_compile_stops_are_not_known(self):
        self.assertEqual(TJC_EDITOR.stop_errors, ())


if __name__ == "__main__":
    unittest.main()
