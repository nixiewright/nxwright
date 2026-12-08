"""Tests of the tool's `new` and `change-model` commands
(tools/editor/editor.py): what they refuse before touching the editor, how
`new` names the project in the work folder and checks the project made, and
which commands read only the Nextion Editor. They need neither the TJC
Editor nor a window, only the tool's packages."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from nxwright.project.device_settings import HEADER_SIZE
from tools.editor import editor
from tools.editor.editor_brands import NEXTION_EDITOR, TJC_EDITOR, device_id


def manifest(model: str, rotation: int) -> bytes:
    """A manifest that gives `model` and `rotation`, in degrees, as the
    tool reads them, and nothing else."""
    header = bytearray(HEADER_SIZE)
    header[12] = rotation // 90
    header[16:20] = device_id(model)
    return bytes(header)


class RefusedFirstTest(unittest.TestCase):
    """What new_project refuses before it touches the editor: the stand-in
    editor fails the test if any of its windows is looked at."""

    def refused(self, brand, series: str, tile: int) -> str:
        def touched():
            self.fail("the editor was touched")
        dedicated = SimpleNamespace(brand=brand, stop_on_crash=touched, main_window=touched)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(editor.EditorError) as raised:
                editor.new_project(dedicated, Path(folder), Path(folder) / "new.HMI", series,
                                   tile, 0)
        return str(raised.exception)

    def test_the_nextion_editor(self):
        self.assertEqual(self.refused(NEXTION_EDITOR, "T", 1),
                         "new works only with the TJC Editor, but the dedicated Editor is the "
                         "Nextion Editor")

    def test_a_series_the_editor_does_not_have(self):
        self.assertEqual(self.refused(TJC_EDITOR, "P", 1),
                         "invalid series for the TJC Editor: P. Valid values: T0, T1, K0, X2, "
                         "X3, X5, X7")

    def test_a_tile_before_the_first(self):
        self.assertEqual(self.refused(TJC_EDITOR, "X5", 0),
                         "--tile must be at least 1, because the tiles are counted from 1")

    def test_an_output_that_exists(self):
        def touched():
            self.fail("the editor was touched")
        dedicated = SimpleNamespace(brand=TJC_EDITOR, stop_on_crash=touched, main_window=touched)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "new.HMI"
            output.write_bytes(b"kept")
            with self.assertRaisesRegex(editor.EditorError, "exists already"):
                editor.new_project(dedicated, Path(folder), output, "X5", 1, 0)
            self.assertEqual(output.read_bytes(), b"kept")


class ChangeModelRefusedFirstTest(unittest.TestCase):
    """What change_model refuses before it touches the editor."""

    def refused(self, brand, series: str, tile: int) -> str:
        def touched():
            self.fail("the editor was touched")
        dedicated = SimpleNamespace(brand=brand, stop_on_crash=touched, main_window=touched)
        with self.assertRaises(editor.EditorError) as raised:
            editor.change_model(dedicated, Path("records"), series, tile)
        return str(raised.exception)

    def test_the_nextion_editor(self):
        self.assertEqual(self.refused(NEXTION_EDITOR, "T", 1),
                         "change-model works only with the TJC Editor, but the dedicated "
                         "Editor is the Nextion Editor")

    def test_a_series_or_a_tile_the_editor_does_not_have(self):
        self.assertEqual(self.refused(TJC_EDITOR, "E", 1),
                         "invalid series for the TJC Editor: E. Valid values: T0, T1, K0, X2, "
                         "X3, X5, X7")
        self.assertEqual(self.refused(TJC_EDITOR, "X2", 0),
                         "--tile must be at least 1, because the tiles are counted from 1")


class MadeModelTest(unittest.TestCase):
    """The check of the project made: its model must be one of the series',
    at the rotation asked for, as the tiles give no model names."""

    def made(self, header: bytes, rotation: int = 90) -> str:
        project = SimpleNamespace(blocks={"main.HMI": header})
        with mock.patch.object(editor.HmiContainer, "from_file", return_value=project):
            return editor._made_model(Path("made.HMI"), TJC_EDITOR.new_project.models["X5"], "X5",
                                      2, rotation)

    def test_a_model_of_the_series(self):
        # As the TJC Editor 1.68.3 made it from tile 2 of X5, at 90 degrees.
        self.assertEqual(self.made(manifest("TJC4827X543", 90)), "TJC4827X543")

    def test_a_model_of_another_series(self):
        # As when the press of the series' button took only after the tile's.
        with self.assertRaisesRegex(editor.EditorError, r"made from tile 2 of the X5 series, "
                                                        r"has the device ID .*, which matches "
                                                        r"none of the series' models"):
            self.made(manifest("TJC4827X343", 90))

    def test_another_rotation(self):
        with self.assertRaisesRegex(editor.EditorError, "gives the rotation 0, not 90"):
            self.made(manifest("TJC4827X543", 0))

    def test_no_manifest(self):
        with self.assertRaisesRegex(editor.EditorError, "has no manifest"):
            self.made(b"")


class WorkFolderTest(unittest.TestCase):

    def test_a_free_name(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder) / "work"
            self.assertEqual(editor._free_name(work, "x5.HMI"), work / "x5.HMI")
            (work / "x5.HMI").write_bytes(b"")
            self.assertEqual(editor._free_name(work, "x5.HMI"), work / "x5 (2).HMI")

    def test_only_a_file_in_the_work_folder_is_deleted(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder) / "work"
            work.mkdir()
            inside, outside = work / "made.HMI", Path(folder) / "made.HMI"
            inside.write_bytes(b"")
            outside.write_bytes(b"")
            editor._delete_from_work(work, outside)
            editor._delete_from_work(work, inside)
            self.assertEqual((inside.exists(), outside.exists()), (False, True))


class NextionOnlyTest(unittest.TestCase):

    def test_attributes_and_catalog_read_only_the_nextion_editor(self):
        editor._refuse_other_than_nextion(SimpleNamespace(brand=NEXTION_EDITOR), "attributes")
        with self.assertRaisesRegex(editor.EditorError, "catalog works only with the Nextion "
                                                        "Editor, but the dedicated Editor is "
                                                        "the TJC Editor"):
            editor._refuse_other_than_nextion(SimpleNamespace(brand=TJC_EDITOR), "catalog")


if __name__ == "__main__":
    unittest.main()
