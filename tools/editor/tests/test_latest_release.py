"""Tests the release check, tools/editor/latest_release.py, which asks
Nextion's and TJC's servers for the newest release of their editors. The
tests cover how the script reads the servers' answers, and the versions
nxwright is tested with, in tools/editor/tested_editor.toml. They need no
network, and use short answers written for the tests in the servers' form."""
import contextlib
import http.client
import io
from pathlib import Path
import re
import unittest
from unittest import mock
import urllib.error

from nxwright.tft.firmware_versions import TJC_SERIES_PROBED_SINCE, version_text
from tools.editor import latest_release

_NXWRIGHT = Path(__file__).resolve().parents[3]


def answer(**fields) -> str:
    """Returns an answer of `fields`, in the order given, after the two
    byte order marks the server's answers start with."""
    return "\ufeff\ufeff" + "".join("&*@%s=%s" % field for field in fields.items())


class ReadAnswerTest(unittest.TestCase):

    def test_the_recorded_version(self):
        text = answer(ver="1.68.2", exeadd="http://nextion.tech/download/nextion-setup-v1-68-2.exe",
                      uptext="v1.68.2 Update List\r\n- a change")
        self.assertEqual(latest_release.check(text, "1.68.2"),
                         (0, "Nextion offers the Nextion Editor 1.68.2, the version nxwright is "
                             "tested with."))

    def test_a_newer_version_gives_its_notes(self):
        text = answer(ver="1.69.0", exeadd="http://nextion.tech/download/nextion-setup-v1-69-0.exe",
                      uptext="v1.69.0 Update List\r\n- timers changed", mesg="Hello Nextion.")
        code, said = latest_release.check(text, "1.68.2")
        self.assertEqual(code, 1)
        self.assertEqual(said, "Nextion offers the Nextion Editor 1.69.0, but nxwright is tested "
                               "with 1.68.2. Release notes:\nv1.69.0 Update List\n- timers changed")

    def test_a_version_and_an_installer_that_disagree(self):
        text = answer(ver="1.69.0", exeadd="http://nextion.tech/download/nextion-setup-v1-68-2.exe")
        self.assertEqual(latest_release.check(text, "1.68.2")[0], 2)

    def test_an_answer_without_its_installer(self):
        self.assertEqual(latest_release.check(answer(ver="1.68.2"), "1.68.2")[0], 2)

    def test_an_answer_without_fields(self):
        for text in ("", "<html>Not found</html>"):
            with self.subTest(text=text):
                code, said = latest_release.check(text, "1.68.2")
                self.assertEqual(code, 2)
                self.assertIn("could not be read", said)


class ReadTjcAnswerTest(unittest.TestCase):
    """Tests the check of the TJC Editor, whose server answers in the same
    form as Nextion's, and how the script's argument picks the editor to
    check."""

    def check(self, text: str) -> tuple:
        return latest_release.check(text, "1.68.3", latest_release.TJC_EDITOR)

    def test_the_recorded_version(self):
        text = answer(ver="1.68.3",
                      exeadd="http://filedown.tjc1688.com/USARTHMI/USARTHMIsetup_1.68.3.exe")
        self.assertEqual(self.check(text), (0, "TJC offers the TJC Editor 1.68.3, the version "
                                               "nxwright is tested with."))

    def test_a_newer_version_gives_its_notes(self):
        text = answer(ver="1.69.0",
                      exeadd="http://filedown.tjc1688.com/USARTHMI/USARTHMIsetup_1.69.0.exe",
                      uptext="1.69.0\r\n1.修复已知bug。")
        self.assertEqual(self.check(text), (1, "TJC offers the TJC Editor 1.69.0, but nxwright is "
                                               "tested with 1.68.3. Release notes:\n"
                                               "1.69.0\n1.修复已知bug。"))

    def test_a_version_and_an_installer_that_disagree(self):
        text = answer(ver="1.69.0",
                      exeadd="http://filedown.tjc1688.com/USARTHMI/USARTHMIsetup_1.68.3.exe")
        code, said = self.check(text)
        self.assertEqual(code, 2)
        self.assertIn("TJC's answer could not be read", said)

    def test_an_answer_without_a_version(self):
        for text in ("", answer(ver="1.68"),
                     # Nextion's installer is not TJC's.
                     answer(ver="1.68.3",
                            exeadd="http://nextion.tech/download/nextion-setup-v1-68-3.exe")):
            with self.subTest(text=text):
                self.assertEqual(self.check(text)[0], 2)

    def test_a_line_of_the_notes_that_a_workflow_would_run(self):
        # GitHub's runner reads a line of the log that starts with :: as a
        # command, so the script puts a space before it.
        text = answer(ver="1.69.0",
                      exeadd="http://filedown.tjc1688.com/USARTHMI/USARTHMIsetup_1.69.0.exe",
                      uptext="1.69.0\r\n::error::a line\r\nok ::")
        self.assertTrue(self.check(text)[1].endswith("1.69.0\n ::error::a line\nok ::"))

    def test_each_argument_asks_its_editor_s_server(self):
        for arguments, address in (([], "https://nextion.tech/ver/"),
                                   (["nextion"], "https://nextion.tech/ver/"),
                                   (["tjc"], "http://hmi.tjc1688.com/ver/")):
            with self.subTest(arguments=arguments), \
                    mock.patch.object(latest_release.urllib.request, "urlopen",
                                      side_effect=OSError("no network in the tests")) as asked, \
                    contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())):
                self.assertEqual(latest_release.main(arguments), 3)
                self.assertTrue(asked.call_args.args[0].full_url.startswith(address))

    def test_another_editor_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            latest_release.main(["usart"])

    def test_the_editor_to_check(self):
        # Each editor's version comes from its own key of tested_editor.toml.
        self.assertEqual(latest_release._tested(latest_release.TJC_EDITOR),
                         latest_release.tested_tjc_version())
        self.assertEqual(latest_release._tested(latest_release.NEXTION_EDITOR),
                         latest_release.tested_version())
        self.assertEqual(set(latest_release.EDITORS), {"nextion", "tjc"})


class NoAnswerTest(unittest.TestCase):
    """Tests that the script exits with 3 when the server cannot be reached,
    so that the weekly workflow only warns, and with 2 when the server
    rejects the request, so that the workflow fails."""

    def run_check(self, failure: Exception) -> tuple:
        """Returns (the exit code, what was printed) when asking TJC's server
        fails with `failure`."""
        # main() calls reconfigure() on standard output, which a StringIO lacks.
        printed = io.TextIOWrapper(io.BytesIO())
        with mock.patch.object(latest_release.urllib.request, "urlopen", side_effect=failure), \
                contextlib.redirect_stdout(printed):
            code = latest_release.main(["tjc"])
            printed.flush()
            return code, printed.buffer.getvalue().decode("utf-8")

    def http_error(self, code: int, reason: str) -> urllib.error.HTTPError:
        return urllib.error.HTTPError("http://hmi.tjc1688.com/ver/ver.php", code, reason, None,
                                      None)

    def test_an_outage_exits_with_3(self):
        for failure in (urllib.error.URLError(TimeoutError("timed out")),
                        TimeoutError("timed out"),
                        # An answer cut off before its end.
                        http.client.IncompleteRead(b"&*@ver=1.6", 400),
                        self.http_error(502, "Bad Gateway"),
                        self.http_error(503, "Service Unavailable")):
            with self.subTest(failure=failure):
                code, printed = self.run_check(failure)
                self.assertEqual(code, 3)
                self.assertTrue(printed.startswith("TJC's server could not be reached: "))

    def test_a_rejected_request_exits_with_2(self):
        for failure in (self.http_error(404, "Not Found"), self.http_error(403, "Forbidden")):
            with self.subTest(failure=failure):
                code, printed = self.run_check(failure)
                self.assertEqual(code, 2)
                self.assertIn("TJC's server rejected the request: HTTP Error %d" % failure.code,
                              printed)
                self.assertIn("The address where the TJC Editor checks for a newer version may "
                              "have changed.", printed)


def _without_tjc_version(text: str) -> str:
    """Returns `text` without the TJC Editor's tested version wherever the
    version directly follows "TJC Editor". A document may give the version
    only in that place."""
    return text.replace("TJC Editor %s" % latest_release.tested_tjc_version(), "TJC Editor")


def _versions_in(text: str) -> set:
    """Returns the versions in `text`, such as "1.68.2". A version has exactly
    three numbers, so an IP address such as 127.0.0.1 has no version in it.
    A version that ends a sentence still counts, even with the period after
    it."""
    return set(re.findall(r"(?<!\d)(?<!\d\.)\d+\.\d+\.\d+(?!\.?\d)", text))


class TestedVersionTest(unittest.TestCase):

    def test_finds_versions_but_not_ip_addresses(self):
        self.assertEqual(_versions_in("Open 127.0.0.1:8080 with version 1.68.2. Or 1.60.1, "
                                      "or 10.0.0.255."), {"1.68.2", "1.60.1"})

    def test_the_recorded_versions_have_three_numbers(self):
        self.assertRegex(latest_release.tested_version(), r"^\d+\.\d+\.\d+$")
        self.assertRegex(latest_release.tested_tjc_version(), r"^\d+\.\d+\.\d+$")

    def test_both_readmes_give_the_recorded_version(self):
        # nxwright's README and the Editor tool's README must give the version
        # that tested_editor.toml records, so that the three files cannot drift
        # apart.
        version = latest_release.tested_version()
        for readme, said in ((_NXWRIGHT / "README.md",
                              "nxwright is tested with projects saved by Nextion Editor %s."),
                             (_NXWRIGHT / "tools" / "editor" / "README.md",
                              "the Nextion Editor %s, the version nxwright is tested with.")):
            with self.subTest(readme=readme.name):
                text = readme.read_text(encoding="utf-8")
                self.assertIn(said % version, text)
                others = set(re.findall(r"tested with[^.]*?(\d+\.\d+\.\d+)",
                                        _without_tjc_version(text))) - {version}
                self.assertEqual(others, set())

    def test_the_screens_and_commands_docs_give_only_the_recorded_versions(self):
        # These two documents give the version in several sentences, so the
        # test looks at every version in them. The only other versions
        # allowed are 1.60.1, the oldest Nextion Editor version whose files
        # the decompile reads, and the TJC Editor's tested version. That
        # version may come right after "TJC Editor", or end the range
        # "1.60.2 to ... of the TJC Editor". The sentence that gives the
        # oldest versions read of the TJC series X2, X3, and X7 may contain
        # those versions, which firmware_versions.TJC_SERIES_PROBED_SINCE
        # gives.
        version = latest_release.tested_version()
        tjc_versions_read = "1.60.2 to %s of the TJC Editor" % latest_release.tested_tjc_version()
        since = {series: version_text(first) for series, first in TJC_SERIES_PROBED_SINCE.items()}
        x_series_read = ("from %(X3)s on for X3, from %(X2)s on for X2, and from %(X7)s on for X7"
                         % since)
        for name in ("screens.md", "commands.md"):
            with self.subTest(document=name):
                text = (_NXWRIGHT / "docs" / name).read_text(encoding="utf-8")
                text = text.replace(tjc_versions_read, "of the TJC Editor")
                text = text.replace(x_series_read, "")
                self.assertEqual(_versions_in(_without_tjc_version(text)), {"1.60.1", version})

    def test_the_tjc_version_is_allowed_only_after_tjc_editor(self):
        tjc = latest_release.tested_tjc_version()
        self.assertEqual(_without_tjc_version("It is tested with the TJC Editor %s." % tjc),
                         "It is tested with the TJC Editor.")
        self.assertEqual(_without_tjc_version("It is tested with version %s." % tjc),
                         "It is tested with version %s." % tjc)


if __name__ == "__main__":
    unittest.main()
