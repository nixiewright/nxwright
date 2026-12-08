"""The Editor tool's table of the two editors it drives
(tools/editor/editor_brands.py). The tests need neither editor nor
pywinauto."""
import unittest

from nxwright.project.screen_models import MODELS
from tools.editor.editor_brands import (EDITOR_PROGRAM, NEXTION_EDITOR, TJC_EDITOR, brand_driven,
                                        brand_of_program, device_id, model_with_device_id)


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

    def test_the_nextion_editor_has_no_new_project_names(self):
        self.assertIsNone(NEXTION_EDITOR.new_project)

    def test_the_refusals_whose_tjc_form_is_not_known(self):
        self.assertEqual((TJC_EDITOR.overflow_line, TJC_EDITOR.unsupported_line,
                          TJC_EDITOR.out_of_range_line, TJC_EDITOR.temporary_line),
                         (None, None, None, None))
        self.assertEqual(TJC_EDITOR.stop_errors, ())


if __name__ == "__main__":
    unittest.main()
