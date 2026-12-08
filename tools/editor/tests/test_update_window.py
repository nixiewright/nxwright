"""Closing the Update window that older releases of the TJC Editor show when
they start (tools/editor/editor.py), against stand-ins for its controls. It
needs neither the TJC Editor nor a window, only the tool's packages."""
from types import SimpleNamespace
import unittest
from unittest import mock

from tools.editor import editor
from tools.editor.editor_brands import NEXTION_EDITOR, TJC_EDITOR


class Control:
    """A control of the Update window, with its automation ID."""

    def __init__(self, automation_id: str, ticked: bool = False):
        self.element_info = SimpleNamespace(automation_id=automation_id)
        self.ticked, self.pressed = ticked, False

    def get_toggle_state(self) -> int:
        return int(self.ticked)

    def toggle(self):
        self.ticked = not self.ticked

    def invoke(self):
        self.pressed = True


class UpdateWindowTest(unittest.TestCase):

    def close(self, brand, controls):
        """Runs _close_update_window on an editor of `brand` whose only window
        is an Update window with `controls`, and returns whether the tool
        looked for that window. `controls` is a list of controls, or a
        function that returns them."""
        form = SimpleNamespace(element_info=SimpleNamespace(automation_id="download"),
                               handle=7, descendants=controls if callable(controls)
                               else lambda: controls)
        dedicated = SimpleNamespace(brand=brand, recorded=SimpleNamespace(pid=1))

        def matching(handles, wrap, matches):
            return [found for found in [form] if matches(found)]
        with mock.patch.object(editor, "shown_windows", return_value=[7]) as shown, \
                mock.patch.object(editor, "windows_matching", side_effect=matching), \
                mock.patch.object(editor, "_wait_for", return_value=True):
            editor._close_update_window(dedicated)
        return shown.called

    def test_the_tjc_editors_update_window_is_closed_and_not_shown_again(self):
        tick, later = Control("checkBox1"), Control("button3")
        self.close(TJC_EDITOR, [tick, Control("button1"), later])
        self.assertTrue(tick.ticked)
        self.assertTrue(later.pressed)

    def test_a_box_ticked_already_stays_ticked(self):
        tick, later = Control("checkBox1", ticked=True), Control("button3")
        self.close(TJC_EDITOR, [tick, later])
        self.assertTrue(tick.ticked)
        self.assertTrue(later.pressed)

    def test_a_window_without_its_controls_stops_the_command(self):
        with self.assertRaisesRegex(editor.EditorError, "the TJC Editor's Update window has no "
                                                        "control `button3`"):
            self.close(TJC_EDITOR, [Control("checkBox1")])

    def test_a_window_torn_down_while_read_is_left_to_the_next_look(self):
        def torn_down():
            raise editor.COMError(-2147220991, "the element is not available", None)
        self.close(TJC_EDITOR, torn_down)

    def test_it_is_closed_while_waiting_for_the_main_window(self):
        # An older release makes its main window only once the Update window
        # has closed.
        dedicated = object.__new__(editor.DedicatedEditor)
        dedicated.recorded, dedicated._main_window = SimpleNamespace(pid=1), None
        dedicated.app = SimpleNamespace(window=lambda handle: SimpleNamespace(
            wrapper_object=lambda: "the main window"))
        closed = []

        def sole(windows, main_id, info):
            return SimpleNamespace(handle=5) if closed else None
        with mock.patch.object(editor, "_close_update_window",
                               side_effect=lambda found: closed.append(found)), \
                mock.patch.object(editor, "sole_window_with_id", side_effect=sole), \
                mock.patch.object(editor, "Desktop"), \
                mock.patch.object(editor, "STARTING_WAIT", 2):
            self.assertEqual(dedicated.main_window(), "the main window")
        self.assertIs(closed[0], dedicated)

    def test_the_nextion_editor_is_not_searched(self):
        self.assertFalse(self.close(NEXTION_EDITOR, [Control("checkBox1"), Control("button3")]))


if __name__ == "__main__":
    unittest.main()
