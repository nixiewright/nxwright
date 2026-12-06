"""The lists of bugs in NEXTION_BUGS.md, which tools/nextion_bugs.py writes
from the list of the Nextion Editor's bugs
(tools/tft/probing/matched_editor_bugs.py) and the list of the firmware's
bugs (tools/screen/matched_firmware_bugs.py)."""
import unittest

from tools.nextion_bugs import DOCUMENT, editor_block, firmware_block, with_bugs
from tools.screen import matched_firmware_bugs
from tools.tft.probing import matched_editor_bugs


class NextionBugsTest(unittest.TestCase):

    def test_the_documents_lists_are_up_to_date(self):
        text = DOCUMENT.read_text(encoding="utf-8")
        self.assertEqual(with_bugs(text), text,
                         "the lists of NEXTION_BUGS.md are out of date: run "
                         "`python -m tools.nextion_bugs` from nxwright's folder")

    def test_the_rest_of_the_file_is_left_as_it_is(self):
        editor, firmware = editor_block(), firmware_block()
        text = ("# Title\n\nBefore.\n\n%s\nold\n%s\n\nBetween.\n\n%s\nold\n%s\n\nAfter.\n"
                % (editor.splitlines()[0], editor.splitlines()[-1],
                   firmware.splitlines()[0], firmware.splitlines()[-1]))
        self.assertEqual(with_bugs(text), "# Title\n\nBefore.\n\n%s\n\nBetween.\n\n%s\n\nAfter.\n"
                         % (editor, firmware))

    def test_a_file_without_a_blocks_markers_raises_an_error(self):
        editor, firmware = editor_block(), firmware_block()
        for text in ("# Title\n", editor, firmware,
                     "%s\n%s\n%s\n" % (editor.splitlines()[-1], editor.splitlines()[0],
                                       firmware)):
            with self.subTest(text=text[:40]):
                with self.assertRaisesRegex(ValueError, "must contain the line"):
                    with_bugs(text)

    def test_every_bug_of_the_nextion_editor_is_in_its_block(self):
        block = editor_block()
        for bug in matched_editor_bugs.BUGS:
            with self.subTest(bug.title):
                self.assertIn("### %s\n\n%s\n\n**In nxlang:** %s\n"
                              % (bug.title, bug.what, bug.in_nxlang), block)

    def test_every_bug_of_the_firmware_is_in_its_block(self):
        block = firmware_block()
        for bug in matched_firmware_bugs.BUGS:
            with self.subTest(bug.title):
                self.assertIn("### %s\n\n%s\n" % (bug.title, bug.what), block)

    def test_each_bug_has_a_title_of_its_own(self):
        titles = [bug.title for bug in matched_editor_bugs.BUGS + matched_firmware_bugs.BUGS]
        self.assertTrue(all(title.strip() for title in titles))
        self.assertEqual(len(titles), len(set(titles)))

    def test_each_bug_of_the_nextion_editor_says_what_nxlang_does(self):
        for bug in matched_editor_bugs.BUGS:
            with self.subTest(bug.title):
                self.assertTrue(bug.in_nxlang.strip())


if __name__ == "__main__":
    unittest.main()
