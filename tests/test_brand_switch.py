"""Tests switching a source folder to a screen of the other brand:
the candidates (screen_models.models_like), the preview of a change of
screen (device_change.preview_device_change), the questions of
`nxwright device --brand` (brand_switch.chosen_model), and the command."""
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from nxwright import NxwrightError, cli
from nxwright.project.device_settings import DeviceSettings
from nxwright.project.screen_models import (BIGGER_SIZE, NEXTION, NONE_AS_BIG, SAME_SIZE, TJC,
                                            model_named, models_like)
from nxwright.source.brand_switch import NoAnswer, chosen_model
from nxwright.source.device_change import DevicePreview, preview_device_change
from nxwright.source.source_folder import new_source_folder, read_app

VIDEO = 'name = "v0"\ntype = "video"\nx = 0\ny = 0\nw = 100\nh = 100\n'


def names(match) -> list:
    return [model.name for model in match.models]


class ModelsLikeTest(unittest.TestCase):

    def test_a_nextion_model_has_tjc_models_of_its_size(self):
        # Every Nextion size exists on TJC. Models of the NX8048P050's series
        # come first.
        match = models_like(model_named("NX8048P050"), TJC)
        self.assertEqual(match.kind, SAME_SIZE)
        self.assertEqual(names(match), ["TJC8048X250", "TJC8048X350", "TJC8048X550",
                                        "TJC8048X750", "TJC8048T050", "TJC8048K050"])

    def test_the_diagonal_narrows_the_candidates(self):
        # Six Nextion models are 240 x 320, of 2.4 and 2.8 inches.
        match = models_like(model_named("TJC3224T124"), NEXTION)
        self.assertEqual(match.kind, SAME_SIZE)
        self.assertEqual(names(match), ["NX3224F024", "NX3224T024", "NX3224K024"])

    def test_without_the_diagonal_every_model_of_the_size_is_a_candidate(self):
        match = models_like(model_named("TJC3224T022"), NEXTION)
        self.assertEqual(names(match), ["NX3224T024", "NX3224T028", "NX3224F024",
                                        "NX3224F028", "NX3224K024", "NX3224K028"])

    def test_the_closest_bigger_size(self):
        # No Nextion model is 128 x 160. 240 x 320 is the smallest that holds it.
        match = models_like(model_named("TJC1612T118"), NEXTION)
        self.assertEqual(match.kind, BIGGER_SIZE)
        self.assertEqual({(model.width, model.height) for model in match.models}, {(240, 320)})
        self.assertEqual(names(match)[:2], ["NX3224F024", "NX3224F028"])

    def test_none_as_big_gives_the_biggest(self):
        # No Nextion model is 854 pixels tall.
        match = models_like(model_named("TJC8548X250"), NEXTION)
        self.assertEqual(match.kind, NONE_AS_BIG)
        self.assertEqual(names(match), ["NX1060P070", "NX1060P101"])


class FolderTestCase(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "app"

    def make(self, model: str):
        new_source_folder(self.folder, DeviceSettings(model_named(model), 0, "iso-8859-1"),
                          "nxlang")

    def add(self, table: str):
        """Adds the component `table`, in a page file's form, to page0."""
        with open(self.folder / "pages" / "page0.page.toml", "a", encoding="utf-8",
                  newline="\n") as file:
            file.write("\n[[component]]\n" + table)

    def files(self) -> dict:
        return {path: path.read_bytes() for path in self.folder.rglob("*") if path.is_file()}


class PreviewTest(FolderTestCase):

    def test_a_video_on_x2_and_nothing_written(self):
        self.make("NX8048P050")
        self.add(VIDEO)
        before = self.files()
        preview = preview_device_change(self.folder, "TJC8048X250")
        self.assertEqual(len(preview.refusals), 1)
        self.assertIn("component `v0` is of type `video`, which is not available on the "
                      "TJC8048X250", preview.refusals[0])
        self.assertEqual(preview.past_the_edge, [])
        self.assertEqual(self.files(), before)

    def test_past_the_edge_of_a_p_screen_which_the_build_does_not_reject(self):
        self.make("NX8048P050")
        self.add('name = "t0"\ntype = "text"\nx = 600\ny = 0\nw = 100\nh = 30\n')
        preview = preview_device_change(self.folder, "TJC4827X543")
        self.assertEqual(preview.refusals, [])
        self.assertEqual(preview.past_the_edge, [
            "pages/page0.page.toml: component `t0` reaches past the screen, which is 480 by "
            "272 at this rotation"])

    def test_past_the_edge_of_a_t_screen_is_listed_once(self):
        # The T series rejects the component, so only the refusals list it.
        self.make("NX8048P050")
        self.add('name = "t0"\ntype = "text"\nx = 600\ny = 0\nw = 100\nh = 30\n')
        preview = preview_device_change(self.folder, "TJC4827T043")
        self.assertEqual(len(preview.refusals), 1)
        self.assertIn("component `t0` reaches past the screen", preview.refusals[0])
        self.assertEqual(preview.past_the_edge, [])


class ChosenModelTest(FolderTestCase):

    def answers(self, *given):
        """Returns an `ask` that gives each of `given` in turn, and the
        questions it was asked."""
        asked, left = [], list(given)

        def ask(question):
            asked.append(question)
            return left.pop(0)
        return ask, asked

    def test_a_choice_among_several(self):
        self.make("NX8048P050")
        ask, asked = self.answers("3")
        said = []
        self.assertEqual(chosen_model(self.folder, "tjc", ask, said.append), "TJC8048X550")
        self.assertEqual(asked, ["Which one? [1-6]: "])
        self.assertEqual(said[0], "TJC screens of 800 x 480, like the NX8048P050:")
        self.assertIn("same series", said[1])
        self.assertNotIn("same series", said[5])

    def test_the_closest_bigger_size_is_asked_about(self):
        self.make("TJC1612T118")
        ask, asked = self.answers("y", "1")
        said = []
        self.assertEqual(chosen_model(self.folder, "Nextion", ask, said.append), "NX3224F024")
        self.assertEqual(asked[0], "Switch to a screen of 240 x 320? [y/N]: ")
        self.assertTrue(said[0].startswith("Warning: no Nextion screen is 128 x 160"))

    def test_an_invalid_answer_asks_again(self):
        self.make("TJC1612T118")
        ask, asked = self.answers("maybe", "y", "1")
        said = []
        chosen_model(self.folder, "Nextion", ask, said.append)
        self.assertEqual(asked[1], asked[0])
        self.assertIn('Invalid answer to "Switch to a screen of 240 x 320?": maybe. '
                      'Valid answers: y, n', said)

    def test_none_as_big_can_be_stopped(self):
        self.make("TJC8548X250")
        ask, _ = self.answers("n")
        with self.assertRaisesRegex(NxwrightError, "switch stopped"):
            chosen_model(self.folder, "Nextion", ask, lambda line: None)

    def test_the_preview_is_asked_about(self):
        self.make("NX8048P050")
        self.add(VIDEO)
        ask, asked = self.answers("1", "n")
        said = []
        with self.assertRaisesRegex(NxwrightError, "switch stopped"):
            chosen_model(self.folder, "TJC", ask, said.append)
        self.assertEqual(asked[1], "Switch to the TJC8048X250 anyway? [y/N]: ")
        self.assertIn("On the TJC8048X250, the build would fail with these errors:", said)

    def test_a_change_that_cannot_be_made_lets_the_user_pick_another(self):
        # A real case is a picture the new screen cannot store. Here a
        # stand-in preview makes the first candidate fail instead.
        from nxwright.source import brand_switch
        real = brand_switch.preview_device_change

        def preview(folder, screen):
            if screen == "TJC8048X250":
                return DevicePreview([], [], "the picture is partly transparent")
            return real(folder, screen)
        self.make("NX8048P050")
        ask, asked = self.answers("1", "2")
        said = []
        with mock.patch.object(brand_switch, "preview_device_change", preview):
            self.assertEqual(chosen_model(self.folder, "TJC", ask, said.append), "TJC8048X550")
        self.assertIn("Cannot switch to the TJC8048X250: the picture is partly transparent",
                      said)
        self.assertEqual(asked, ["Which one? [1-6]: ", "Which one? [1-5]: "])

    def test_the_last_candidate_left_is_asked_about(self):
        # The TJC1612T118, at 128 x 160, has six Nextion candidates. Stand-in
        # previews make every one but the last fail.
        from nxwright.source import brand_switch
        real = brand_switch.preview_device_change

        def preview(folder, screen):
            if screen != "NX3224K028":
                return DevicePreview([], [], "the picture is partly transparent")
            return real(folder, screen)
        self.make("TJC1612T118")
        ask, asked = self.answers("y", "1", "1", "1", "1", "1", "n")
        with (mock.patch.object(brand_switch, "preview_device_change", preview),
              self.assertRaisesRegex(NxwrightError, "switch stopped")):
            chosen_model(self.folder, "Nextion", ask, lambda line: None)
        self.assertEqual(asked[-1], "Switch to the NX3224K028 instead? [y/N]: ")

    def test_without_a_terminal_the_candidates_are_listed(self):
        self.make("NX8048P050")
        with self.assertRaises(NoAnswer) as raised:
            chosen_model(self.folder, "TJC", None, lambda line: None)
        self.assertIn("1. TJC8048X250", str(raised.exception))
        self.assertIn("pass --screen with one of these models", str(raised.exception))

    def test_the_folders_own_brand_and_an_unknown_brand(self):
        self.make("NX8048P050")
        with self.assertRaisesRegex(NxwrightError, "the NX8048P050 is already a Nextion screen"):
            chosen_model(self.folder, "nextion", None, lambda line: None)
        with self.assertRaisesRegex(NxwrightError, "invalid brand: Acme"):
            chosen_model(self.folder, "Acme", None, lambda line: None)


class DeviceCommandTest(FolderTestCase):

    def run_device(self, *arguments) -> tuple:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["device", str(self.folder), *arguments])
        return code, out.getvalue() + err.getvalue()

    def test_a_switch_writes_what_screen_writes(self):
        self.make("NX8048P050")
        with mock.patch.object(cli, "_terminal_asker", return_value=lambda question: "3"):
            code, _ = self.run_device("--brand", "TJC")
        self.assertEqual(code, 0)
        self.assertEqual(read_app(self.folder)["screen"], "TJC8048X550")

    def test_without_a_terminal_nothing_is_written(self):
        self.make("NX8048P050")
        before = self.files()
        with mock.patch.object(cli, "_terminal_asker", return_value=None):
            code, output = self.run_device("--brand", "TJC")
        self.assertEqual(code, cli.NO_ANSWER_EXIT_CODE)
        self.assertIn("pass --screen with one of these models", output)
        self.assertEqual(self.files(), before)

    def test_brand_cannot_be_combined_with_another_option(self):
        self.make("NX8048P050")
        code, output = self.run_device("--brand", "TJC", "--rotation", "90")
        self.assertNotEqual(code, 0)
        self.assertIn("--brand cannot be combined with --screen, --rotation, or --encoding",
                      output)


if __name__ == "__main__":
    unittest.main()
