"""Projects for TJC screens: the TJC Editor's marks in the project files
nxwright builds, extract without warnings, and moving a folder between
brands. Also their TFT files, compiled with the stand-in TJC Editor's
firmware (tests/tft/stand_in_firmware.py), and what nxwright refuses or warns
about for a TJC model."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest import mock

from nxwright import NxwrightError
from nxwright.project.container import HmiContainer
from nxwright.project.device_settings import DeviceSettings
from nxwright.project.page_block import parse_page
from nxwright.project.screen_models import TJC, model_named
from nxwright.source.device_change import change_device
from nxwright.source.project_files import build, extract
from nxwright.source.source_folder import new_source_folder
from nxwright.source.unknown_content import unknown_in_project_file
from nxwright.tft.commands import compile as compile_command
from nxwright.tft.commands import listing as listing_command
from nxwright.tft.commands import upload as upload_command
from nxwright.tft.commands.rescue import compile_rescue
from nxwright.tft.decompiling import DecodeError, decoded_file
from nxwright.tft.decompiling.decoded_file import read_decoded
from nxwright.tft.decompiling.round_trip import round_trip
from nxwright.tft.frame import SINE_TABLE
from nxwright.tft.tft_file import TftFileError, read_tft
from tests.tft.stand_in_firmware import stand_in_firmware, write_editor_folder
from tests.tft.upload_stand_in import StandInScreen

# The demo's source folder, for a Nextion screen of the P series.
_DEMO = Path(__file__).resolve().parents[1] / "examples" / "thermostat" / "app"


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

    def compiled(self, model: str = "TJC3224T024", **sources) -> compile_command.Compiled:
        """Compiles a new source folder for `model` with the stand-in TJC
        Editor's firmware. The stand-in TJC Editor is installed in the folder
        "tjc", unless `sources` gives stand_in_firmware other arguments."""
        self.make(model)
        sources = sources or {"tjc_installed": write_editor_folder(self.folder / "tjc", tjc=True)}
        with stand_in_firmware(**sources):
            return compile_command.compile_folder(self.source, self.folder / "app.tft")

    def test_the_compile_writes_a_tjc_file(self):
        compiled = self.compiled()
        tft = read_tft(compiled.data, "app.tft")
        self.assertEqual((compiled.data[3], tft.brand, tft.version), (ord("T"), TJC, (1, 68, 3)))
        self.assertIn("the installed TJC Editor", compiled.firmware_source)
        # The first block's regions: the 0 word, the int area, the page list,
        # an empty one, then the table of sines.
        first = tft.user_code.blocks[0]
        self.assertEqual(struct.unpack_from("<I", first)[0], 5)
        self.assertTrue(first.endswith(SINE_TABLE))
        self.assertEqual(compiled.warnings, (
            "compiling for TJC screens is experimental: nxwright's TFT files have only been "
            "compared with those of the TJC Editor 1.68.3 for a few blank projects",))

    def test_the_sine_table_is_the_tjc_editors(self):
        # The SHA-256 of the TJC Editor 1.68.3's static.bin.
        self.assertEqual(hashlib.sha256(SINE_TABLE).hexdigest(),
                         "d07be2d4af3f0bd72a55b94d469808d3c4d5ab40ee723554c2259d4e4b70a836")

    def test_the_firmware_of_another_brand_is_refused(self):
        with self.assertRaisesRegex(NxwrightError, "is a folder of the Nextion Editor, so its "
                                    "firmware cannot be used for TJC screens"):
            self.make("TJC3224T024")
            with stand_in_firmware():
                compile_command.compile_folder(self.source, self.folder / "app.tft",
                                               editor_folder=write_editor_folder(
                                                   self.folder / "nextion"))

    def test_no_tjc_firmware_is_downloaded(self):
        with self.assertRaises(compile_command.FirmwareMissing) as raised:
            self.compiled(cache=None)
        self.assertEqual((raised.exception.brand, raised.exception.version), (TJC, "1.68.3"))
        self.assertIn("http://wiki.tjc1688.com/download/usart_hmi.html", str(raised.exception))

    def test_json_gives_the_brand_of_the_firmware_missing(self):
        self.make("TJC3224T024")
        printed = io.StringIO()
        with stand_in_firmware(), redirect_stdout(printed), redirect_stderr(io.StringIO()):
            code = compile_command.main([str(self.source), str(self.folder / "app.tft"), "--json"])
        self.assertEqual(code, 1)
        self.assertEqual([json.loads(line) for line in printed.getvalue().splitlines()],
                         [{"event": "firmware-missing", "version": "1.68.3", "brand": "TJC"}])

    def test_a_tjc_file_of_another_version_is_refused(self):
        data = bytearray(self.compiled().data)
        data[0x17] = 2
        with self.assertRaisesRegex(TftFileError, "made by the TJC Editor 1.68.2, but nxwright "
                                    "reads only the files of the TJC Editor 1.68.3"):
            read_tft(bytes(data), "app.tft", check=False)

    def test_a_project_of_the_series_x3_is_built_but_not_compiled(self):
        self.make("TJC8048X343")
        project = self.built()
        # Manifest byte 11 gives X3's series code, 2.
        self.assertEqual(HmiContainer.from_file(project).blocks["main.HMI"][11], 2)
        self.assertEqual(unknown_in_project_file(project), [])
        with self.assertRaisesRegex(NxwrightError, "cannot compile for the TJC8048X343: the X3 "
                                    "series is not supported yet"):
            with stand_in_firmware():
                compile_command.compile_folder(self.source, self.folder / "app.tft")

    def test_the_series_x2_and_rescue_are_refused(self):
        with self.assertRaisesRegex(NxwrightError, "cannot compile for the TJC8048X243: the X2 "
                                    "series is not supported yet"):
            compile_command.refuse_series_not_compiled(model_named("TJC8048X243"))
        with self.assertRaisesRegex(NxwrightError, "cannot write the rescue file of the "
                                    "TJC3224T024"):
            compile_rescue(model_named("TJC3224T024"), self.folder / "rescue.tft")

    def test_an_upload_to_a_tjc_screen_warns_first(self):
        file = self.folder / "app.tft"
        file.write_bytes(self.compiled().data)
        printed = io.StringIO()
        with redirect_stdout(printed), redirect_stderr(io.StringIO()):
            code = upload_command.main([str(file), "--port", "COM5", "--baud", "9600", "--find",
                                        "--json"],
                                       open_port=lambda name: StandInScreen("TJC3224T024_011R"),
                                       pause_of=lambda rate: 0, settle=0, answer_wait=0.05)
        self.assertEqual(code, 0)
        found = json.loads(printed.getvalue().splitlines()[0])
        self.assertEqual(found["warnings"], ["uploading to TJC screens is experimental: nxwright "
                                             "has not been tested with a real TJC screen yet"])

    def test_a_tjc_file_of_each_series_is_decompiled_and_compiled_again(self):
        for model in ("TJC3224T024", "TJC3224K024", "TJC3224T124", "TJC8048X543"):
            # Each model starts in a new, empty folder.
            self.tearDown()
            self.setUp()
            with self.subTest(model=model):
                data = self.compiled(model).data
                result = round_trip(data, "app.tft", self.folder / "out")
                self.assertEqual((result.mismatches, result.unchecked_reason, result.warning),
                                 ([], None, None))
                self.assertIn('screen = "%s"' % model,
                              (self.folder / "out" / "app.toml").read_text(encoding="utf-8"))
                # The page file has no header_21, because its page header is the one
                # the build writes for a TJC screen.
                self.assertNotIn("header_21", (self.folder / "out" / "pages"
                                               / "page0.page.toml").read_text(encoding="utf-8"))
                # The TJC file is decoded the same way as a Nextion Editor 1.68.2
                # file, so the decoded file gives that version.
                self.assertEqual(read_decoded(read_tft(data, "app.tft")).version, (1, 68, 2))

    def test_the_demo_moved_to_a_tjc_screen_is_decompiled_and_compiled_again(self):
        shutil.copytree(_DEMO, self.source)
        change_device(self.source, screen="TJC8048X550")
        with stand_in_firmware(tjc_installed=write_editor_folder(self.folder / "tjc", tjc=True)):
            data = compile_command.compile_folder(self.source, self.folder / "app.tft").data
            result = round_trip(data, "app.tft", self.folder / "out")
        self.assertEqual((result.mismatches, result.unchecked_reason), ([], None))

    def test_tft_listing_lists_a_tjc_file(self):
        file = self.folder / "app.tft"
        file.write_bytes(self.compiled().data)
        printed = io.StringIO()
        with redirect_stdout(printed), redirect_stderr(io.StringIO()):
            self.assertEqual(listing_command.main([str(file)]), 0)
        self.assertIn("page0", printed.getvalue())

    def test_a_tjc_version_without_its_nextion_rules_is_not_decoded(self):
        tft = read_tft(self.compiled().data, "app.tft")
        with mock.patch.object(decoded_file, "TJC_FILES_LIKE_NEXTION", {}), \
                self.assertRaisesRegex(DecodeError, "the file was made by the TJC Editor 1.68.3, "
                                       "whose files nxwright cannot decode"):
            read_decoded(tft)


if __name__ == "__main__":
    unittest.main()
