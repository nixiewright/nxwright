"""The screen model table and the device settings, against manifests the
model's editor saved: one per model (fixtures/manifests/<model>.main), and one
per device setting changed alone (fixtures/manifests/settings-*.main)."""
from pathlib import Path
import unittest

from nxwright import NxwrightError
from nxwright.project.device_settings import (DeviceSettings, manifest_header,
                                              read_device_settings)
from nxwright.project.resources import encode_manifest, parse_manifest
from nxwright.project.screen_copy import FORMAT_COMPRESSED, FORMAT_RAW, FORMAT_RAW_WITH_HEADER
from nxwright.project.screen_models import (MODELS, NEXTION, TJC, ScreenModel, device_id_of,
                                            model_named, model_with_id, models_of)
from nxwright.project.stamp import stamp_number, with_model_manifest_stamp

MANIFESTS = Path(__file__).resolve().parent / "fixtures" / "manifests"


def manifest_of(name: str) -> bytes:
    return (MANIFESTS / (name + ".main")).read_bytes()


class ScreenModelTest(unittest.TestCase):

    def test_the_table_holds_each_model_once(self):
        self.assertEqual((len(models_of(NEXTION)), len(models_of(TJC))), (27, 80))
        self.assertEqual(len({model.name for model in MODELS}), 107)
        self.assertEqual(len({model.device_id for model in MODELS}), 107)

    def test_each_models_manifest_names_it_and_gives_its_stamp_number(self):
        for model in MODELS:
            with self.subTest(model=model.name):
                manifest = manifest_of(model.name)
                self.assertEqual(model_with_id(manifest[16:20]), model)
                self.assertEqual(stamp_number(manifest), model.stamp_number)

    def test_the_editors_manifests_are_written_back_byte_for_byte(self):
        # The header from the settings, the Editor's resource list, then the
        # stamp from the table: no reference manifest is needed.
        for model in MODELS:
            with self.subTest(model=model.name):
                manifest = manifest_of(model.name)
                settings = read_device_settings(manifest)
                written = with_model_manifest_stamp(
                    encode_manifest(manifest_header(settings),
                                    parse_manifest(manifest).resources), model.stamp_number)
                self.assertEqual(written, manifest)

    def test_the_picture_format_follows_the_series(self):
        for name, kind in (("NX4832T035", FORMAT_RAW), ("NX8048K050", FORMAT_RAW),
                           ("NX3224F024", FORMAT_RAW_WITH_HEADER), ("NX8048P050", FORMAT_COMPRESSED),
                           ("NX4880E043", FORMAT_COMPRESSED)):
            with self.subTest(model=name):
                self.assertEqual(model_named(name).picture_format, kind)

    def test_the_specs_the_editor_lists(self):
        # One model of each series, as the Nextion Editor's Device window lists it.
        for name, specs in (
                ("NX3224T024", "2.4 inch, 240 x 320, flash 4 MB, RAM 3.5 KB, 48 MHz"),
                ("NX4832F035", "3.5 inch, 320 x 480, flash 16 MB, RAM 3.5 KB, 64 MHz"),
                ("NX8048K070", "7.0 inch, 800 x 480, flash 32 MB, RAM 8 KB, 108 MHz"),
                ("NX1060P101", "10.1 inch, 1024 x 600, flash 128 MB, RAM 512 KB, 200 MHz"),
                ("NX4880E043", "4.3 inch, 480 x 800, flash 128 MB, RAM 512 KB, 200 MHz")):
            with self.subTest(model=name):
                self.assertEqual(model_named(name).specs, specs)

    def test_an_unknown_model_is_refused_by_name(self):
        with self.assertRaisesRegex(NxwrightError, "unknown screen model 'NX9999X999'"):
            model_named("NX9999X999")

    def test_each_device_id_is_the_crc_of_the_models_full_name(self):
        # The device IDs read off the manifests the Nextion Editor saved.
        saved = {"NX3224T024": "a77796f5", "NX3224T028": "3b384314", "NX4024T032": "a94d496d",
                 "NX4832T035": "18c03bb2", "NX4827T043": "b16e29ca", "NX8048T050": "e33aad87",
                 "NX8048T070": "ccbd1f08", "NX3224F024": "bcc1495b", "NX3224F028": "208e9cba",
                 "NX4832F035": "0376e41c", "NX3224K024": "01937e5c", "NX3224K028": "9ddcabbd",
                 "NX4024K032": "0fa9a1c4", "NX4832K035": "be24d31b", "NX4827K043": "178ac163",
                 "NX8048K050": "45de452e", "NX8048K070": "6a59f7a1", "NX4827P043": "da691118",
                 "NX8048P043": "23a359a8", "NX8048P050": "883d9555", "NX8048P070": "a7ba27da",
                 "NX1060P070": "c27334c4", "NX1060P101": "a04fc44f", "NX4848E021": "fe0a77a2",
                 "NX4848E028": "4bb13d0b", "NX4848E040": "65afb221", "NX4880E043": "7c0da0b7"}
        self.assertEqual({model.name: model.device_id.hex() for model in models_of(NEXTION)},
                         saved)
        # The device ID of a TJC model, read off a project the TJC Editor saved.
        self.assertEqual(device_id_of("TJC3224T024_011").hex(), "69314cea")

    def test_a_nextion_models_series_comes_from_its_name(self):
        for model in models_of(NEXTION):
            with self.subTest(model=model.name):
                self.assertEqual((model.series, model.brand_series), (model.name[6], None))

    def test_a_tjc_model_has_the_series_of_its_nextion_twin(self):
        # The TJC Editor's own series, its series code, and the Nextion
        # series whose behaviour it has, as the TJC Editor's projects and TFT
        # files gave them.
        for name, brand_series, series, code in (
                ("TJC3224T024", "T0", "T", 0), ("TJC3224K024", "K0", "K", 1),
                ("TJC3224T124", "T1", "F", 100), ("TJC8048X543", "X5", "P", 3),
                ("TJC8048X243", "X2", "P", 4), ("TJC8048X343", "X3", "P", 2),
                ("TJC8048X743", "X7", "P", 5)):
            with self.subTest(model=name):
                model = model_named(name)
                self.assertEqual((model.brand, model.brand_series, model.series,
                                  model.series_code), (TJC, brand_series, series, code))
        self.assertEqual(model_named("TJC8048X543").specs,
                         "X5, 4.3 inch, 800 x 480, flash 128 MB, RAM 512 KB, 200 MHz")
        self.assertEqual(model_named("TJC2424T112").specs,
                         "T1, 1.28 inch, 240 x 240, flash 4 MB, RAM 3.5 KB, 64 MHz")

    def test_a_model_of_another_brand_gives_its_series_and_code(self):
        coded = ScreenModel("TJC8048X243", device_id_of("TJC8048X243_011"), 0, 800, 480, 4.3, 16,
                            524288, 200, TJC, "P", 4, "X2")
        self.assertEqual(coded.series_code, 4)
        with self.assertRaisesRegex(ValueError, "missing series for the TJC model TJC3224T024"):
            ScreenModel("TJC3224T024", device_id_of("TJC3224T024_011"), 0, 240, 320, 2.4, 4, 3584,
                        48, TJC)


class DeviceSettingsTest(unittest.TestCase):
    """The settings-*.main manifests: an NX3224T024 project with one setting
    changed each, but for the memory size, which needs an Intelligent screen."""

    def settings(self, name: str) -> DeviceSettings:
        return read_device_settings(manifest_of("settings-" + name))

    def test_each_setting(self):
        default = self.settings("default")
        self.assertEqual((default.model.name, default.rotation, default.encoding),
                         ("NX3224T024", 0, "iso-8859-1"))
        self.assertEqual(self.settings("password-abc").password_hash, bytes.fromhex("2c8b519c"))
        memory = self.settings("memory-file-storage-size-123456bytes")
        self.assertEqual((memory.model.name, memory.memory_file_storage_size),
                         ("NX4827P043", 123456))
        self.assertTrue(
            self.settings("ignore-image-resources-at-compile-time").ignore_image_resources)
        self.assertTrue(
            self.settings("ignore-library-resouces-at-compile-time").ignore_library_resources)
        self.assertEqual(self.settings("encoding-utf-8").encoding, "utf-8")

    def test_the_header_is_written_back(self):
        for path in sorted(MANIFESTS.glob("settings-*.main")):
            with self.subTest(manifest=path.stem):
                manifest = path.read_bytes()
                header = bytearray(manifest_header(read_device_settings(manifest)))
                # The stamp and the resource count depend on the whole manifest.
                header[0:4], header[28:32] = manifest[0:4], manifest[28:32]
                self.assertEqual(bytes(header), manifest[:96])

    def test_an_unknown_device_has_no_settings(self):
        self.assertIsNone(read_device_settings(bytes(96)))

    def test_a_page_is_the_screen_turned_as_the_project_is(self):
        model = model_named("NX4832T035")
        for rotation, size in ((0, (320, 480)), (90, (480, 320)), (180, (320, 480)),
                               (270, (480, 320))):
            with self.subTest(rotation=rotation):
                self.assertEqual(DeviceSettings(model, rotation, "iso-8859-1").page_size, size)

    def test_a_series_that_is_not_the_models_is_refused(self):
        header = bytearray(manifest_of("NX8048P050")[:96])
        header[11] = 0
        with self.assertRaisesRegex(NxwrightError, "names NX8048P050 but series 0"):
            read_device_settings(bytes(header))


if __name__ == "__main__":
    unittest.main()
