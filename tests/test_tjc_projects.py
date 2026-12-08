"""Projects for TJC screens: the TJC Editor's marks in the project files
nxwright builds, extract without warnings, moving a folder between brands,
and what nxwright refuses for a TJC model until it writes TJC TFT files."""
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from nxwright import NxwrightError
from nxwright.project.container import HmiContainer
from nxwright.project.device_settings import DeviceSettings
from nxwright.project.page_block import parse_page
from nxwright.project.screen_models import model_named
from nxwright.source.device_change import change_device
from nxwright.source.project_files import build, extract
from nxwright.source.source_folder import new_source_folder
from nxwright.source.unknown_content import unknown_in_project_file
from nxwright.tft.commands import compile as compile_command
from nxwright.tft.commands.rescue import compile_rescue
from nxwright.tft.decompiling import DecodeError
from nxwright.tft.decompiling.decoded_file import read_decoded
from nxwright.tft.tft_file import read_tft
from tests.tft.made_tft import made_tft


class TjcProjectTest(unittest.TestCase):

    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.folder = Path(self._folder.name)
        self.source = self.folder / "app"
        self.page_file = self.source / "pages" / "page0.page.toml"

    def tearDown(self):
        self._folder.cleanup()

    def make(self, model: str):
        new_source_folder(self.source, DeviceSettings(model_named(model), 0, "iso-8859-1"),
                          "nextion")

    def built(self) -> Path:
        project = self.folder / "app.HMI"
        build(self.source, project)
        return project

    def keep_header_21(self, hex_bytes: str):
        """Gives page0 header bytes 21 and 22 of its own, under header_21."""
        text = self.page_file.read_text(encoding="utf-8")
        self.page_file.write_text(text.replace("[page]\n", '[page]\nheader_21 = { bytes = "%s" }\n'
                                               % hex_bytes, 1), encoding="utf-8", newline="\n")

    def page_header(self, project: Path) -> tuple:
        page = parse_page(HmiContainer.from_file(project).blocks["0.pa"])
        return bytes(page.unknown_16[5:7]).hex(), bytes(page.unknown_40[:4]).hex()

    def test_the_project_has_the_tjc_editors_marks(self):
        self.make("TJC3224T024")
        project = self.built()
        header = HmiContainer.from_file(project).blocks["main.HMI"][:96]
        # As the TJC Editor 1.68.3 writes them: the version's 0x44 and 3, and
        # U, its brand's letter.
        self.assertEqual((header[9], header[14], header[36]), (0x44, 0x55, 3))
        # The TJC Editor's page header gives 55 21 and 01 44 03, then the
        # encoding: 3 for iso-8859-1.
        self.assertEqual(self.page_header(project), ("5521", "01440303"))
        self.assertEqual(unknown_in_project_file(project), [])

    def test_extract_keeps_no_header_21_of_the_brands_own(self):
        self.make("TJC3224T024")
        project = self.built()
        extracted = self.folder / "extracted"
        self.assertEqual(extract(project, extracted), [])
        self.assertNotIn("header_21",
                         (extracted / "pages" / "page0.page.toml").read_text(encoding="utf-8"))

    def test_a_nextion_project_keeps_its_marks(self):
        self.make("NX3224T024")
        self.assertEqual(self.page_header(self.built()), ("4f21", "01440203"))

    def test_moving_to_the_other_brand_gives_the_pages_its_letter(self):
        self.make("NX3224T024")
        self.keep_header_21("4f22")
        change_device(self.source, screen="TJC3224T024")
        self.assertIn('header_21 = { bytes = "5522" }', self.page_file.read_text(encoding="utf-8"))
        self.assertEqual(self.page_header(self.built()), ("5522", "01440303"))
        change_device(self.source, screen="NX3224T024")
        self.assertIn('header_21 = { bytes = "4f22" }', self.page_file.read_text(encoding="utf-8"))
        self.assertEqual(self.page_header(self.built()), ("4f22", "01440203"))

    def test_moving_keeps_a_header_21_of_another_letter(self):
        self.make("NX3224T024")
        self.keep_header_21("7a21")
        change_device(self.source, screen="TJC3224T024")
        self.assertIn('header_21 = { bytes = "7a21" }', self.page_file.read_text(encoding="utf-8"))

    def test_the_compile_refuses_a_tjc_model_before_looking_for_firmware(self):
        self.make("TJC3224T024")
        with mock.patch.object(compile_command, "find_firmware",
                               side_effect=AssertionError("looked for firmware")):
            with self.assertRaisesRegex(NxwrightError, "cannot compile for the TJC3224T024: "
                                        "nxwright does not support compiling for TJC screens"):
                compile_command.compile_folder(self.source, self.folder / "app.tft")
            with self.assertRaisesRegex(NxwrightError, "cannot compile for the TJC3224T024"):
                compile_rescue(model_named("TJC3224T024"), self.folder / "rescue.tft")

    def test_the_decoder_refuses_a_tjc_file(self):
        # A Nextion file given a TJC device ID. tft-listing reads files
        # without checking their checksums, so the ID is all that tells.
        data = bytearray(made_tft("T"))
        data[0x2E:0x32] = model_named("TJC3224T024").device_id
        with self.assertRaisesRegex(DecodeError, "nxwright cannot decode TJC files yet"):
            read_decoded(read_tft(bytes(data), "the file", check=False))


if __name__ == "__main__":
    unittest.main()
