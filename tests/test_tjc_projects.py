"""Projects for TJC screens: the TJC Editor's marks in the project files
nxwright builds, extract without warnings, and moving a folder between
brands. Also their TFT files, compiled with the stand-in TJC Editor's
firmware (tests/tft/stand_in_firmware.py), and what nxwright refuses or warns
about for a TJC model."""
from contextlib import redirect_stderr, redirect_stdout
import dataclasses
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
from nxwright.tft.commands import read as read_command
from nxwright.tft.commands import rescue as rescue_command
from nxwright.tft.commands import upload as upload_command
from nxwright.tft.commands.rescue import compile_rescue
from nxwright.tft.decompiling import DecodeError, decoded_file
from nxwright.tft.decompiling.decoded_file import read_decoded
from nxwright.tft.decompiling.round_trip import round_trip
from nxwright.tft.frame import SINE_TABLE
from nxwright.tft.matching import project_needs, refuse_unmatched
from nxwright.tft.project import Project
from nxwright.tft.tft_file import TftFileError, layout_of, read_tft
from tests.tft.made_tft import made_tft, made_user_code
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

    def test_a_qr_code_and_a_gauge_at_the_tjc_editor_s_defaults(self):
        # A new folder for TJC's T0 gives a QR code the TJC Editor's text,
        # and a gauge a sta of 1. Extracting the built project writes the same
        # defaults, so the page file again leaves both out.
        self.make("TJC3224T024")
        with open(self.page_file, "a", encoding="utf-8", newline="\n") as page_file:
            page_file.write('\n[[component]]\nname = "qr0"\ntype = "qr-code"\n'
                            'x = 0\ny = 0\nw = 100\nh = 100\n'
                            '\n[[component]]\nname = "z0"\ntype = "gauge"\n'
                            'x = 120\ny = 0\nw = 100\nh = 100\n')
        project = self.built()
        page = parse_page(HmiContainer.from_file(project).blocks["0.pa"])
        self.assertEqual((page.objects[1].attribute("txt"), page.objects[2].attribute("sta")),
                         (b"http://tjc1688.com", b"\x01"))
        extracted = self.folder / "extracted"
        self.assertEqual(extract(project, extracted), [])
        self.assertEqual((extracted / "defaults.toml").read_bytes(),
                         (self.source / "defaults.toml").read_bytes())
        self.assertEqual((extracted / "pages" / "page0.page.toml").read_bytes(),
                         self.page_file.read_bytes())

    def test_moving_to_the_other_brand_keeps_the_folder_s_defaults(self):
        # nxwright device leaves defaults.toml as it is, so a component that
        # leaves an attribute out keeps that attribute's value.
        self.make("TJC3224T024")
        defaults = (self.source / "defaults.toml").read_bytes()
        change_device(self.source, screen="NX3224T024")
        self.assertEqual((self.source / "defaults.toml").read_bytes(), defaults)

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
        self.assertEqual(compiled.warnings, ())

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

    def test_a_tjc_file_of_a_later_version_is_read_but_not_decoded(self):
        # A later version's file is read with the newest layout, the same as a
        # later Nextion Editor's, but it is not decoded, because a later version
        # may number its commands differently.
        data = bytearray(self.compiled().data)
        data[0x17] = 4
        tft = read_tft(bytes(data), "app.tft", check=False)
        self.assertEqual((tft.version, tft.layout), ((1, 68, 4), layout_of((1, 68, 2))))
        with self.assertRaisesRegex(DecodeError, "made by the TJC Editor 1.68.4, but nxwright "
                                    "decompiles only files made by the TJC Editor 1.68.3 or "
                                    "older"):
            read_decoded(tft)

    def test_a_project_of_the_series_x3_is_built(self):
        self.make("TJC8048X343")
        project = self.built()
        # Manifest byte 11 gives X3's series code, 2.
        self.assertEqual(HmiContainer.from_file(project).blocks["main.HMI"][11], 2)
        self.assertEqual(unknown_in_project_file(project), [])

    def test_the_x_series_compile_with_their_own_code_and_main_firmware_file(self):
        for model, code, main in (("TJC8048X243", 4, "4.cc"), ("TJC8048X343", 2, "2.cc"),
                                  ("TJC8048X743", 5, "5.cc")):
            # Each model starts in a new, empty folder.
            self.tearDown()
            self.setUp()
            with self.subTest(model=model):
                compiled = self.compiled(model)
                tft = read_tft(compiled.data, "app.tft")
                self.assertEqual((tft.series, tft.series_code, compiled.data[0x15]),
                                 ("P", code, code))
                self.assertEqual([row.name for row in tft.table[:3]],
                                 ["input.bin", main, "cdx.dll"])
                self.assertEqual(compiled.warnings, ())

    def test_the_x_series_firmware_is_found_in_a_folder_then_in_the_cache(self):
        self.make("TJC8048X743")
        cache = self.folder / "cache"
        with stand_in_firmware(cache=cache):
            given = compile_command.compile_folder(
                self.source, self.folder / "app.tft",
                editor_folder=write_editor_folder(self.folder / "tjc", tjc=True))
            again = compile_command.compile_folder(self.source, self.folder / "app.tft")
        self.assertIn("the TJC Editor folder", given.firmware_source)
        self.assertIn("the cache", again.firmware_source)
        self.assertTrue((cache / "firmware" / "TJC-1.68.3" / "5.cc").is_file())
        self.assertEqual(given.data, again.data)

    def test_the_firmware_of_another_x_series_is_refused(self):
        x2 = self.folder / "x2.tft"
        x2.write_bytes(made_tft("P", version=(1, 68, 3), brand=TJC, series_code=4))
        self.make("TJC8048X743")
        with stand_in_firmware(), self.assertRaisesRegex(
                NxwrightError, "x2.tft is a TFT file of the X2 series, whose firmware is not the "
                "X7 series'"):
            compile_command.compile_folder(self.source, self.folder / "app.tft", x2)

    def test_an_x_series_code_is_read_in_a_tjc_file_alone(self):
        x3 = made_tft("P", version=(1, 68, 3), brand=TJC, series_code=2)
        self.assertEqual((read_tft(x3, "x3.tft").series, read_tft(x3, "x3.tft").series_code),
                         ("P", 2))
        with self.assertRaisesRegex(TftFileError, "x2.tft: header 1 gives series code 4, which "
                                    "is no series nxwright knows"):
            read_tft(made_tft("P", series_code=4), "x2.tft")

    def add(self, table: str):
        """Adds the component `table`, in a page file's form, to page0."""
        with open(self.page_file, "a", encoding="utf-8", newline="\n") as file:
            file.write("\n[[component]]\n" + table)

    def test_the_x_series_refuse_the_types_they_lack(self):
        video = 'name = "v0"\ntype = "video"\nx = 0\ny = 0\nw = 100\nh = 100\n'
        audio = 'name = "a0"\ntype = "audio"\n'
        lacked = (("TJC8048X243", (("v0", "video", video), ("a0", "audio", audio))),
                  ("TJC8048X343", (("v0", "video", video),)),
                  ("TJC8048X743", (("v0", "video", video),)))
        for model, components in lacked:
            for name, kind, table in components:
                # Each component starts in a new, empty folder.
                self.tearDown()
                self.setUp()
                with self.subTest(model=model, component=kind):
                    self.make(model)
                    self.add(table)
                    with self.assertRaisesRegex(NxwrightError, "component `%s` is of type `%s`, "
                                                "which is not available on the %s"
                                                % (name, kind, model)):
                        self.built()

    def test_the_other_tjc_series_take_these_types(self):
        video = 'name = "v0"\ntype = "video"\nx = 0\ny = 0\nw = 100\nh = 100\n'
        audio = 'name = "a0"\ntype = "audio"\n'
        for model, table in (("TJC8048X543", video), ("TJC8048X543", audio),
                             ("TJC8048X343", audio), ("TJC8048X743", audio)):
            # Each component starts in a new, empty folder.
            self.tearDown()
            self.setUp()
            with self.subTest(model=model, component=table.split("\n")[1]):
                self.make(model)
                self.add(table)
                self.built()

    def test_the_compile_of_a_project_file_refuses_a_type_its_model_lacks(self):
        # Builds a project file on X5, which has the video, and switches it to
        # X2's model. The source folder's check never sees this file, so only
        # the compile's own check can refuse the video.
        self.make("TJC8048X543")
        self.add('name = "v0"\ntype = "video"\nx = 0\ny = 0\nw = 100\nh = 100\n')
        project = Project.from_file(self.built())
        refuse_unmatched(project_needs(project))
        on_x2 = dataclasses.replace(project, settings=dataclasses.replace(
            project.settings, model=model_named("TJC8048X243")))
        with self.assertRaisesRegex(NxwrightError, r"type video \(page0: v0\)"):
            refuse_unmatched(project_needs(on_x2))

    def test_moving_a_video_to_x2_is_reported(self):
        self.make("TJC8048X543")
        self.add('name = "v0"\ntype = "video"\nx = 0\ny = 0\nw = 100\nh = 100\n')
        change = change_device(self.source, screen="TJC8048X250")
        self.assertTrue(any("component `v0` is of type `video`, which is not available on the "
                            "TJC8048X250" in refusal for refusal in change.refusals),
                        change.refusals)

    def test_the_build_checks_a_tjc_page_s_memory(self):
        self.make("TJC4832T035")
        for number in range(4):
            self.add('name = "t%d"\ntype = "text"\nx = 0\ny = 0\nw = 10\nh = 10\n'
                     'txt_maxl = 1000\n' % number)
        with self.assertRaisesRegex(NxwrightError, "passes the TJC4832T035's 3584, and the TJC "
                                    "Editor's compile refuses it"):
            self.built()

    def test_a_tjc_folder_within_its_memory_gets_no_memory_warning(self):
        self.make("TJC4832T035")
        self.add('name = "t0"\ntype = "text"\nx = 0\ny = 0\nw = 10\nh = 10\n')
        # build returns the project's memory, with a `warning` when it could
        # not count the memory.
        memory = build(self.source, self.folder / "app.HMI")
        self.assertEqual((memory.memory, memory.warning), (3584, None))

    def test_the_rescue_file_of_each_tjc_series(self):
        tjc = write_editor_folder(self.folder / "tjc", tjc=True)
        for model, code in (("TJC3224T024", 0), ("TJC3224K024", 1), ("TJC3224T124", 100),
                            ("TJC8048X243", 4), ("TJC8048X343", 2), ("TJC8048X543", 3),
                            ("TJC8048X743", 5)):
            with self.subTest(model=model), stand_in_firmware(tjc_installed=tjc):
                rescue = compile_rescue(model_named(model), self.folder / "rescue.tft")
                tft = read_tft(rescue.data, "rescue.tft")
                self.assertEqual((tft.brand, tft.series_code, tft.device_id),
                                 (TJC, code, model_named(model).device_id))
                self.assertEqual(rescue.warnings, (
                    "rescue files for TJC screens are experimental: no rescue file of "
                    "nxwright's has been tested on a real TJC screen yet",))

    def test_the_rescue_command_prints_the_warning(self):
        tjc = write_editor_folder(self.folder / "tjc", tjc=True)
        said = io.StringIO()
        with stand_in_firmware(tjc_installed=tjc), redirect_stdout(io.StringIO()), \
                redirect_stderr(said):
            code = rescue_command.main([str(self.folder / "rescue.tft"), "--screen",
                                        "TJC3224T024"])
        self.assertEqual(code, 0)
        self.assertIn("nxwright rescue: warning: rescue files for TJC screens are experimental",
                      said.getvalue())

    def test_an_upload_to_a_tjc_screen_gives_no_warning(self):
        # nxwright's upload has been tested on a real TJC3224T022, with and
        # without `--full`, so an upload to any TJC screen gives no warning.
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
        self.assertEqual(found["warnings"], [])

    def test_a_tjc_file_of_each_series_is_decompiled_and_compiled_again(self):
        for model in ("TJC3224T024", "TJC3224K024", "TJC3224T124", "TJC8048X543",
                      "TJC8048X243"):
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

    def test_tft_read_names_the_editor_and_the_tjc_series(self):
        for model, series, editor in (("NX3224T024", "T", "the Nextion Editor 1.68.2"),
                                      ("TJC3224T024", "T0 (T)", "the TJC Editor 1.68.3"),
                                      ("TJC8048X243", "X2 (P)", "the TJC Editor 1.68.3")):
            # Each model starts in a new, empty folder.
            self.tearDown()
            self.setUp()
            with self.subTest(model=model):
                sources = ({"installed": write_editor_folder(self.folder / "nextion")}
                           if model.startswith("NX") else {})
                tft = read_tft(self.compiled(model, **sources).data, "app.tft")
                self.assertEqual(read_command.describe(tft)[0],
                                 "app.tft: %d bytes, series %s, written by %s"
                                 % (len(tft.data), series, editor))

    def test_tft_listing_lists_a_tjc_file(self):
        file = self.folder / "app.tft"
        file.write_bytes(self.compiled().data)
        printed = io.StringIO()
        with redirect_stdout(printed), redirect_stderr(io.StringIO()):
            self.assertEqual(listing_command.main([str(file)]), 0)
        self.assertIn("page0", printed.getvalue())

    def test_a_tjc_model_in_a_file_of_a_version_tjc_never_wrote_is_not_decoded(self):
        # The file has the Nextion Editor's brand letter, so read_tft reads it
        # at 1.60.1. Its model is a TJC model, though, and the TJC Editor's
        # rules begin at 1.60.2.
        code = made_user_code(first_blocks=[bytes(16), b"page 0"], index_entry=12)
        data = made_tft("T", code, version=(1, 60, 1), macros_unset=True, first_blocks=2,
                        device_id=model_named("TJC4832T035").device_id)
        with self.assertRaisesRegex(DecodeError, "the file was made by the TJC Editor 1.60.1, "
                                    "whose files nxwright cannot decode"):
            read_decoded(read_tft(data, "app.tft"))


if __name__ == "__main__":
    unittest.main()
