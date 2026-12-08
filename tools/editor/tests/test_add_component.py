"""Tests for the parts of add-component (tools/editor/editor.py) that need
neither an editor nor a window: where to click a row of the toolbox, which
item of the component list a click added, and how the messages shown while
adding are answered."""
from types import SimpleNamespace
import unittest
from unittest import mock

from tools.editor import editor
from tools.editor.editor_brands import NEXTION_EDITOR, TJC_EDITOR


class ToolboxPlaceTest(unittest.TestCase):
    """The toolbox of the TJC Editor 1.68.3 is 372 pixels high at 96 DPI,
    and lists 30 rows of 24 pixels."""

    def test_a_row_in_sight_is_clicked_without_scrolling(self):
        self.assertEqual(editor._toolbox_place(0, 30, 372), (0, 12))
        self.assertEqual(editor._toolbox_place(14, 30, 372), (0, 348))

    def test_a_row_below_is_scrolled_up_to_the_last_row_in_sight(self):
        self.assertEqual(editor._toolbox_place(15, 30, 372), (1, 348))
        self.assertEqual(editor._toolbox_place(20, 30, 372), (6, 348))

    def test_the_last_rows_are_clicked_where_the_list_stops_scrolling(self):
        # The list scrolls at most 30 * 24 - 372 = 348 pixels, so its last
        # row ends at its bottom.
        self.assertEqual(editor._toolbox_place(29, 30, 372), (15, 360))
        self.assertEqual(editor._toolbox_place(28, 30, 372), (14, 348))

    def test_a_list_that_fits_never_scrolls(self):
        self.assertEqual(editor._toolbox_place(4, 5, 372), (0, 108))


class AddedItemTest(unittest.TestCase):

    def test_the_item_the_click_added(self):
        self.assertEqual(editor._added_item(["page0(页面)", ""],
                                            ["page0(页面)", "t0(文本)", ""]), "t0(文本)")

    def test_none_before_the_list_has_changed(self):
        self.assertIsNone(editor._added_item(["page0(页面)", ""], ["page0(页面)", ""]))

    def test_none_while_the_new_item_has_no_type_yet(self):
        # The Nextion Editor 1.68.2 listed "b" before "b0(Button)".
        self.assertIsNone(editor._added_item(["page0(Page)", ""], ["page0(Page)", "b", ""]))


class AddingNoticeTest(unittest.TestCase):
    """The message an editor shows when a component it adds also adds
    pictures to the project, as a file stream does in the TJC Editor 1.68.3,
    and a Gmov in the Nextion Editor 1.68.2."""

    def answer(self, brand, words: str):
        """Runs _answer_adding_notice on an editor of `brand` with one message
        open, which says `words`, and returns whether its OK was pressed."""
        ok = SimpleNamespace(element_info=SimpleNamespace(automation_id="pp2"))
        form = SimpleNamespace(handle=9, descendants=lambda: [ok])
        dedicated = SimpleNamespace(brand=brand, main_window=lambda: None)
        with mock.patch.object(editor, "_message_forms", return_value=[form]), \
                mock.patch.object(editor, "_words_of", return_value=words), \
                mock.patch.object(editor, "_press_in_background", return_value=[]) as press, \
                mock.patch.object(editor, "_wait_for", return_value=True):
            editor._answer_adding_notice(dedicated)
        return press.called

    def test_the_notice_of_pictures_added_is_answered(self):
        self.assertTrue(self.answer(TJC_EDITOR, "USART HMI X 已向工程中添加如下图片: 0,1"))

    def test_any_other_message_is_left(self):
        self.assertFalse(self.answer(TJC_EDITOR, "USART HMI X 页面已锁定！"))

    def test_the_nextion_editors_notice_is_answered(self):
        self.assertTrue(self.answer(NEXTION_EDITOR, "Nextion Editor X Below pictures are added "
                                                    "to the project:\r\n0,1"))

    def test_an_editor_without_such_a_notice_is_not_searched(self):
        self.assertFalse(self.answer(SimpleNamespace(adding_notice=None),
                                     "USART HMI X 已向工程中添加如下图片: 0,1"))


class WhileAddingTest(unittest.TestCase):
    """What the wait for the added component does with a window that
    blocks the main window."""

    def test_a_notice_that_shows_as_the_block_is_seen_is_answered(self):
        # The notice showed after it was looked for, and before the main
        # window was seen blocked: it is looked for again.
        dedicated = SimpleNamespace(stop_if_blocked=mock.Mock(
            side_effect=editor.EditorError("a dialog is open")))
        with mock.patch.object(editor, "_answer_adding_notice", return_value=True), \
                mock.patch.object(editor, "_stop_on_unsupported_type") as unsupported:
            editor._answer_or_stop(dedicated, "文件浏览器")
        unsupported.assert_not_called()

    def test_another_block_stops_the_command(self):
        dedicated = SimpleNamespace(stop_if_blocked=mock.Mock(
            side_effect=editor.EditorError("a dialog is open")))
        with mock.patch.object(editor, "_answer_adding_notice", return_value=False), \
                mock.patch.object(editor, "_stop_on_unsupported_type"), \
                self.assertRaisesRegex(editor.EditorError, "a dialog is open"):
            editor._answer_or_stop(dedicated, "文本")


class LateNoticeTest(unittest.TestCase):
    """The TJC Editor 1.68.3 showed a file browser's notice only after it
    listed the file browser."""

    def test_a_notice_that_shows_late_is_answered(self):
        with mock.patch.object(editor, "_answer_adding_notice",
                               side_effect=[False, False, True]) as answer, \
                mock.patch.object(editor, "_LATE_NOTICE_WAIT", 5):
            editor._answer_late_notice(SimpleNamespace())
        self.assertEqual(answer.call_count, 3)

    def test_no_notice_ends_the_wait(self):
        with mock.patch.object(editor, "_answer_adding_notice", return_value=False), \
                mock.patch.object(editor, "_LATE_NOTICE_WAIT", 0.2):
            editor._answer_late_notice(SimpleNamespace())


class UnsupportedTypeTest(unittest.TestCase):
    """The message an editor shows when the model does not have the type of
    the row clicked, which its toolbox greys out."""

    def stop(self, brand, words: str):
        """Runs _stop_on_unsupported_type on an editor of `brand` with one
        message open, which says `words`, and returns whether it closed it."""
        form = SimpleNamespace(handle=9)
        dedicated = SimpleNamespace(brand=brand, main_window=lambda: None)
        with mock.patch.object(editor, "_message_forms", return_value=[form]), \
                mock.patch.object(editor, "_words_of", return_value=words), \
                mock.patch.object(editor, "_close_window") as close, \
                mock.patch.object(editor, "_wait_for", return_value=True):
            editor._stop_on_unsupported_type(dedicated, "Switch")
        return close.called

    def test_the_message_is_closed_and_the_command_stops(self):
        for brand, words in ((NEXTION_EDITOR, "Nextion Editor X This device does not support "
                                              "this component"),
                             (TJC_EDITOR, "USART HMI X 当前所选硬件系列不支持此控件")):
            with self.subTest(brand=brand.name), \
                    self.assertRaisesRegex(editor.EditorError, "the model of the project "
                                                               "shown does not have the type "
                                                               "'Switch'"):
                self.stop(brand, words)

    def test_any_other_message_is_left(self):
        self.assertFalse(self.stop(TJC_EDITOR, "USART HMI X 页面已锁定！"))


class AddComponentRefusalTest(unittest.TestCase):

    def test_an_editor_whose_toolbox_is_not_known(self):
        dedicated = SimpleNamespace(brand=SimpleNamespace(toolbox=None, name="an editor"))
        with self.assertRaisesRegex(editor.EditorError, "add-component works only with an editor "
                                                        "whose toolbox the tool knows, but the "
                                                        "dedicated Editor is an editor"):
            editor.add_component(dedicated, None, "page0", "Text")

    def test_a_type_the_toolbox_does_not_list(self):
        with self.assertRaisesRegex(editor.EditorError, "the toolbox has no type 'Txt'. Valid "
                                                        "types: Text, Scrolling text,"):
            editor.add_component(SimpleNamespace(brand=NEXTION_EDITOR), None, "page0", "Txt")


class ToolboxNamesTest(unittest.TestCase):

    def test_the_tjc_editors_toolbox_lists_its_30_types(self):
        self.assertEqual(len(TJC_EDITOR.toolbox), 30)
        self.assertEqual((TJC_EDITOR.toolbox[0], TJC_EDITOR.toolbox[-1]), ("文本", "外部图片"))

    def test_the_nextion_editors_toolbox_lists_the_same_types_in_english(self):
        self.assertEqual(len(NEXTION_EDITOR.toolbox), 30)
        self.assertEqual((NEXTION_EDITOR.toolbox[0], NEXTION_EDITOR.toolbox[-1]),
                         ("Text", "ExPicture"))

    def test_each_editor_lists_the_page_in_its_own_words(self):
        self.assertEqual((NEXTION_EDITOR.page_item, TJC_EDITOR.page_item), ("Page", "页面"))


if __name__ == "__main__":
    unittest.main()
