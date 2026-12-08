"""Tests the language server's requests that let VS Code switch a source
folder to a screen of the other brand. nxwright/brandSwitch gives the
screens to choose from, and nxwright/devicePreview gives what the build
would report after a change of screen. Also tests the folder's brand in
nxwright/project, which the Project section shows."""
from pathlib import Path
import tempfile
import unittest

from nxwright.language_server.server import _OWN
from nxwright.project.device_settings import DeviceSettings
from nxwright.project.screen_models import BIGGER_SIZE, SAME_SIZE, model_named
from nxwright.source.source_folder import new_source_folder
from tests.language_server_connection import initialized


def request(method: str, **params) -> dict:
    connection = initialized()
    connection.handle({"jsonrpc": "2.0", "id": 2, "method": _OWN + method, "params": params})
    return connection.sent[-1]


class BrandSwitchRequestsTest(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "app"

    def make(self, model: str):
        new_source_folder(self.folder, DeviceSettings(model_named(model), 0, "iso-8859-1"),
                          "nxlang")

    def test_the_candidates_of_a_nextion_folder(self):
        self.make("NX8048P050")
        found = request("brandSwitch", folder=str(self.folder))["result"]
        self.assertEqual((found["brand"], found["kind"], found["screen"], found["size"]),
                         ("TJC", SAME_SIZE, "NX8048P050", "800 x 480"))
        self.assertEqual(found["models"][0], {"name": "TJC8048X250", "size": "800 x 480",
                                              "specs": model_named("TJC8048X250").specs,
                                              "sameSeries": True})
        self.assertFalse(found["models"][-1]["sameSeries"])

    def test_the_closest_bigger_size_of_a_tjc_folder(self):
        self.make("TJC1612T118")
        found = request("brandSwitch", folder=str(self.folder))["result"]
        self.assertEqual((found["brand"], found["kind"]), ("Nextion", BIGGER_SIZE))
        self.assertEqual({model["size"] for model in found["models"]}, {"240 x 320"})

    def test_the_preview_of_a_video_on_x2(self):
        self.make("NX8048P050")
        with open(self.folder / "pages" / "page0.page.toml", "a", encoding="utf-8",
                  newline="\n") as file:
            file.write('\n[[component]]\nname = "v0"\ntype = "video"\nx = 0\ny = 0\nw = 100\n'
                       'h = 100\n')
        preview = request("devicePreview", folder=str(self.folder),
                          screen="TJC8048X250")["result"]
        self.assertEqual(len(preview["refusals"]), 1)
        self.assertIn("not available on the TJC8048X250", preview["refusals"][0])
        self.assertEqual((preview["pastTheEdge"], preview["impossible"]), ([], None))

    def test_the_project_gives_the_brand(self):
        self.make("TJC8048X550")
        project = request("project", folder=str(self.folder))["result"]
        self.assertEqual(project["brand"], "TJC")


if __name__ == "__main__":
    unittest.main()
