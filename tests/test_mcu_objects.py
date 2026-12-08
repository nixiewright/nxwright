"""References to pages and components for MCU code, the instructions that
reach a component through one, and the screen's messages (nxwright/mcu/).

tests/mcu_scenarios.json has the exact bytes of each operation. A library
in any other language has to give the same bytes."""
import json
from pathlib import Path
import unittest

from nxwright import NxwrightError, mcu
from nxwright.mcu.messages import REPLY_LENGTHS
from nxwright.testing.simulation import Simulation
from tests.test_mcu_names import DEMO, HEADER, PAGE0, SECOND, McuNameTestCase

SCENARIOS = Path(__file__).resolve().parent / "mcu_scenarios.json"


def scenarios() -> dict:
    return json.loads(SCENARIOS.read_text(encoding="utf-8"))


def data(written: str) -> bytes:
    """Returns the bytes that the scenario file writes as `written`, in
    hexadecimal."""
    return bytes.fromhex(written)


class ScenarioTest(unittest.TestCase):
    """The Python library gives the bytes of every scenario."""

    def test_the_instructions(self):
        for scenario in scenarios()["instructions"]:
            with self.subTest(scenario=scenario):
                target = mcu.ScreenObject(scenario["page"], scenario["id"])
                if scenario.get("error"):
                    self.assertEqual(scenario["operation"], "set_text")
                    with self.assertRaises(ValueError):
                        mcu.set_attribute(target, scenario["attribute"], data(scenario["text"]))
                    continue
                if scenario["operation"] == "set_number":
                    built = mcu.set_attribute(target, scenario["attribute"], scenario["number"])
                elif scenario["operation"] == "set_text":
                    built = mcu.set_attribute(target, scenario["attribute"],
                                              data(scenario["text"]))
                else:
                    self.assertEqual(scenario["operation"], "get")
                    built = mcu.get_attribute(target, scenario["attribute"])
                self.assertEqual(built, data(scenario["bytes"]))

    def test_the_streams(self):
        for scenario in scenarios()["streams"]:
            with self.subTest(scenario=scenario):
                messages, rest = mcu.split_messages(data(scenario["bytes"]))
                self.assertEqual(messages, [data(message) for message in scenario["messages"]])
                self.assertEqual(rest, data(scenario["rest"]))

    def test_the_messages(self):
        for scenario in scenarios()["messages"]:
            with self.subTest(scenario=scenario):
                message = data(scenario["bytes"])
                if scenario.get("error"):
                    with self.assertRaises(ValueError):
                        mcu.decode(message)
                    continue
                decoded = mcu.decode(message)
                if "touch" in scenario:
                    touch = scenario["touch"]
                    expected = mcu.Touch(mcu.ScreenObject(touch["page"], touch["id"]),
                                         touch["pressed"])
                elif "page_shown" in scenario:
                    expected = mcu.PageShown(mcu.ScreenObject(scenario["page_shown"]))
                elif "number" in scenario:
                    expected = mcu.Number(scenario["number"])
                elif "text" in scenario:
                    expected = mcu.Text(data(scenario["text"]))
                else:
                    expected = mcu.Other(scenario["other"]["code"],
                                         data(scenario["other"]["data"]))
                self.assertEqual(decoded, expected)
                self.assertIs(type(decoded), type(expected))

    def test_every_kind_of_scenario_is_there(self):
        # A scenario file that lost a part would pass the tests above.
        found = scenarios()
        self.assertEqual({scenario["operation"] for scenario in found["instructions"]},
                         {"set_number", "set_text", "get"})
        kinds = {key for scenario in found["messages"] for key in scenario} - {"bytes"}
        self.assertEqual(kinds, {"touch", "page_shown", "number", "text", "other", "error"})
        self.assertTrue(any(scenario["rest"] for scenario in found["streams"]))
        # Each message of a fixed length is cut in a stream, so that a
        # library with another length for one of them fails.
        cut = {data(message)[0] for scenario in found["streams"]
               for message in scenario["messages"]}
        self.assertLessEqual(set(REPLY_LENGTHS), cut)


class InstructionTest(unittest.TestCase):

    def test_a_text_as_a_str_is_encoded_with_the_objects_codec(self):
        latin = mcu.ScreenObject(0, 2)
        self.assertEqual(mcu.set_attribute(latin, "txt", "café"),
                         b'p[0].b[2].txt="caf\xe9"' + mcu.END)
        utf8 = mcu.ScreenObject(0, 2, codec="utf-8")
        self.assertEqual(mcu.set_attribute(utf8, "txt", "café"),
                         b'p[0].b[2].txt="caf\xc3\xa9"' + mcu.END)

    def test_a_str_is_escaped_the_same_way_as_bytes(self):
        target = mcu.ScreenObject(0, 2)
        for text in ('say "hi"', "a\\b", "one\r\ntwo", ""):
            with self.subTest(text=text):
                self.assertEqual(mcu.set_attribute(target, "txt", text),
                                 mcu.set_attribute(target, "txt", text.encode("ascii")))

    def test_a_character_the_codec_lacks(self):
        with self.assertRaises(UnicodeEncodeError):
            mcu.set_attribute(mcu.ScreenObject(0, 2), "txt", "中")

    def test_a_value_that_is_neither_a_number_nor_a_text(self):
        for value in (1.5, True, None, [1]):
            with self.subTest(value=value):
                with self.assertRaisesRegex(TypeError, "^the value of an attribute must be a whole "
                                                       "number or text, not "):
                    mcu.set_attribute(mcu.ScreenObject(0, 2), "val", value)

    def test_objects_with_the_same_ids_are_equal(self):
        named = mcu.ScreenObject(1, 5, name="save", text_size=10, codec="utf-8")
        self.assertEqual(named, mcu.ScreenObject(1, 5))
        self.assertEqual(hash(named), hash(mcu.ScreenObject(1, 5)))
        self.assertNotEqual(named, mcu.ScreenObject(1, 6))
        self.assertEqual(mcu.ScreenObject(3), mcu.ScreenObject(3, 0))


class ScreenObjectsTest(McuNameTestCase):
    """screen_objects finds each page and each component of a folder by its
    name for MCU code."""

    def test_pages_and_components_by_their_names(self):
        self.include_on_second()
        self.give(PAGE0, "page0", '"home"')
        self.give(PAGE0, "tail", '"footer"')
        self.give(HEADER, "btn", '"save"')
        self.set_namespace('"panel"')
        screen = mcu.screen_objects(self.root)
        self.assertEqual(screen.namespace, "panel")
        home = screen.page("home")
        self.assertEqual((home.page, home.id, home.name, home.text_size), (0, 0, "page0", None))
        self.assertEqual(screen.page("second"), mcu.ScreenObject(1, 0))
        footer = screen.component("home", "footer")
        self.assertEqual((footer.page, footer.id, footer.name, footer.text_size),
                         (0, 4, "tail", 10))
        # A shared component has one name, and its ID on each page.
        self.assertEqual(screen.component("home", "save"), mcu.ScreenObject(0, 3))
        self.assertEqual(screen.component("second", "save"), mcu.ScreenObject(1, 3))
        self.assertEqual(screen.component("second", "save").name, "btn")

    def test_a_name_that_no_programming_language_accepts(self):
        self.write(SECOND, self.text(SECOND).replace('name = "title"', 'name = "b 0"'))
        self.assertEqual(mcu.screen_objects(self.root).component("second", "b 0"),
                         mcu.ScreenObject(1, 1))

    def test_a_name_the_project_does_not_have(self):
        self.give(PAGE0, "page0", '"home"')
        screen = mcu.screen_objects(self.root)
        with self.assertRaisesRegex(LookupError, "^the project has no page `page0`. Its pages "
                                                 r"are `home`, `second`\.$"):
            screen.page("page0")
        with self.assertRaisesRegex(LookupError, "^the project has no page `none`"):
            screen.component("none", "title")
        with self.assertRaisesRegex(LookupError, "^page `second` has no component `tail`. Its "
                                                 r"components are `title`\.$"):
            screen.component("second", "tail")

    def test_a_folder_with_a_problem_is_refused(self):
        self.give(PAGE0, "title", '"tail"')
        with self.assertRaisesRegex(NxwrightError, "would both be `tail` in MCU code"):
            mcu.screen_objects(self.root)

    def test_the_codec_is_the_projects(self):
        self.write("app.toml", self.text("app.toml").replace('encoding = "iso-8859-1"',
                                                             'encoding = "utf-8"'))
        title = mcu.screen_objects(str(self.root)).component("page0", "title")
        self.assertEqual(mcu.set_attribute(title, "txt", "café"),
                         b'p[0].b[1].txt="caf\xc3\xa9"' + mcu.END)


class SimulationTest(unittest.TestCase):
    """The instructions do what they say on a simulation of the demo, and
    its replies decode."""

    def setUp(self):
        self.sent = bytearray()
        self.simulation = Simulation(DEMO, sending=self.sent.extend)
        self.screen = mcu.screen_objects(DEMO)
        self.sent.clear()

    def replies(self, instruction: bytes) -> list:
        """Sends `instruction`, and returns what the screen's messages
        decode to."""
        self.simulation.serial_received(instruction)
        messages, rest = mcu.split_messages(bytes(self.sent))
        self.sent.clear()
        self.assertEqual(rest, b"")
        return [mcu.decode(message) for message in messages]

    def test_a_text_is_set_and_read_back(self):
        title = self.screen.component("home", "title")
        for text in ("Bedroom", 'say "hi"', "a\\b", "café", ""):
            with self.subTest(text=text):
                self.assertEqual(self.replies(mcu.set_attribute(title, "txt", text)), [])
                self.assertEqual(self.simulation.values()["title.txt"], text)
                self.assertEqual(self.replies(mcu.get_attribute(title, "txt")),
                                 [mcu.Text(text.encode("latin-1"))])

    def test_a_line_end_is_written_with_its_escape(self):
        hint = self.screen.component("home", "followCaption")
        self.assertEqual(self.replies(mcu.set_attribute(hint, "txt", "one\r\ntwo")), [])
        self.assertEqual(self.simulation.values()["followCaption.txt"], "one\r\ntwo")

    def test_a_number_is_set_and_read_back(self):
        tick = self.screen.component("home", "tick")
        self.assertEqual(self.replies(mcu.set_attribute(tick, "tim", 400)), [])
        self.assertEqual(self.simulation.values()["tick.tim"], 400)
        self.assertEqual(self.replies(mcu.get_attribute(tick, "tim")), [mcu.Number(400)])

    def test_the_page_itself(self):
        home = self.screen.page("home")
        self.assertEqual(self.replies(mcu.get_attribute(home, "id")), [mcu.Number(0)])

    def test_the_page_shown_decodes(self):
        self.assertEqual(self.replies(b"sendme" + mcu.END),
                         [mcu.PageShown(self.screen.page("home"))])


if __name__ == "__main__":
    unittest.main()
