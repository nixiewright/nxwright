"""The release check (tools/editor/latest_release.py): reading Nextion's
answer to the Nextion Editor's check for a newer version, and the version
nxwright is tested with (tools/editor/tested_editor.toml). It needs no
network: the answers are short ones written for the tests, in the form
Nextion's server gives, fields that each start with &*@."""
from pathlib import Path
import re
import unittest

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
        self.assertEqual(said, "Nextion offers the Nextion Editor 1.69.0; nxwright is tested with "
                               "1.68.2. Its release notes:\nv1.69.0 Update List\n- timers changed")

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
