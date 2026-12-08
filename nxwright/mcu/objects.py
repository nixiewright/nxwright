"""References to a project's pages and components, for MCU code, and the
instructions that set and read an attribute through a reference.

The screen knows a page or a component by its ID, a number. A page's ID is
its place among the project's pages, counted from 0. A component's ID is
its place among its page's components, counted from 1, and the page itself
has ID 0 on its own page. A ScreenObject is those two numbers. With them,
an instruction reaches a component without its name, as in
`p[1].b[5].txt="Hello"`.

screen_objects reads a source folder, and returns a ScreenObjects. That
object finds a page or a component by its name for MCU code. That name is the
page's or the component's `mcu_name` when its page file gives one, and its
name otherwise (docs/source-folder.md).

    screen = mcu.screen_objects("../app")
    save = screen.component("home", "save")
    line.write(mcu.set_attribute(save, "txt", "Saved"))
    line.write(mcu.get_attribute(save, "txt"))

Importing this module loads only Python's standard library. screen_objects
loads the rest of nxwright when it is called, because it reads the folder
the same way as `nxwright generate`.
"""
from dataclasses import dataclass, field
from pathlib import Path

# The three bytes that end each instruction, and each message of the screen.
END = b"\xff\xff\xff"
# The codec of a ScreenObject that was not read from a source folder: the
# one of the Nextion Editor's default encoding, iso-8859-1.
_DEFAULT_CODEC = "latin-1"


@dataclass(frozen=True)
class ScreenObject:
    """A page or a component of the screen, as its page's ID and its own
    ID. A page is its own object 0. Two ScreenObjects with the same two IDs
    are equal, whatever else they have.

    One that screen_objects read from a source folder also has its name on
    the screen, the most bytes its text can have, and Python's codec for
    the project's encoding, which set_attribute encodes a text with."""
    page: int
    id: int = 0
    name: str = field(default=None, compare=False)
    # The most bytes the object's `txt` can have, its `txt_maxl`. None for an
    # object without a text, and for one that was not read from a folder.
    text_size: int = field(default=None, compare=False)
    codec: str = field(default=_DEFAULT_CODEC, compare=False)


class ScreenObjects:
    """The pages and the components of a project, found by their names for
    MCU code. `namespace` is the project's `mcu_namespace`, or "screen"
    without one."""

    def __init__(self, namespace: str, pages: dict, components: dict):
        """`pages` is {page's name for MCU code: its ScreenObject}, and
        `components` is {page's name for MCU code: {component's name for
        MCU code: its ScreenObject}}."""
        self.namespace = namespace
        self._pages = pages
        self._components = components

    def page(self, name: str) -> ScreenObject:
        """Returns the page whose name for MCU code is `name`. Raises
        LookupError if the project has no such page."""
        if name not in self._pages:
            raise LookupError("the project has no page `%s`. Its pages are %s."
                              % (name, _listed(self._pages)))
        return self._pages[name]

    def component(self, page: str, name: str) -> ScreenObject:
        """Returns the component whose name for MCU code is `name`, on the
        page whose name for MCU code is `page`. Raises LookupError if the
        project has no such page, or the page no such component."""
        self.page(page)
        if name not in self._components[page]:
            raise LookupError("page `%s` has no component `%s`. Its components are %s."
                              % (page, name, _listed(self._components[page])))
        return self._components[page][name]


def _listed(names) -> str:
    """Returns `names` as a message lists them: `a`, `b`, `c`."""
    return ", ".join("`%s`" % name for name in names) or "none"


def screen_objects(source_folder) -> ScreenObjects:
    """Returns the ScreenObjects of the source folder at the path
    `source_folder`. Raises nxwright.NxwrightError, which is a ValueError,
    for a folder that makes `nxwright generate` fail, such as one with a
    name for MCU code that is not valid."""
    # Imported here, so that importing nxwright.mcu loads only Python's
    # standard library.
    from nxwright.project.device_settings import DEFAULT_ENCODING, TextCodec
    from nxwright.source.mcu_description import describe_project
    from nxwright.source.source_folder import folder_reader, parse_app

    read = folder_reader(Path(source_folder))
    description = describe_project(read)
    codec = TextCodec(parse_app(read("app.toml")).get("encoding", DEFAULT_ENCODING)).codec_name
    pages, components = {}, {}
    for page in description.pages:
        pages[page.exported_name] = ScreenObject(page.id, 0, page.name, None, codec)
        components[page.exported_name] = {
            component.exported_name: ScreenObject(page.id, component.id, component.name,
                                                  component.text_size, codec)
            for component in page.components}
    return ScreenObjects(description.namespace, pages, components)


def set_attribute(target: ScreenObject, attribute: str, value) -> bytes:
    """Returns the instruction that sets the attribute `attribute` of
    `target` to `value`, with its FF FF FF, such as `p[1].b[5].val=30` or
    `p[1].b[5].txt="Hello"`. A whole number is written as it is. A text, as
    a str or as bytes, is written in quotes. A str is encoded with the
    target's codec, and bytes are sent as they are.

    The attribute's name is not checked against the component. If the
    component does not have the attribute, the screen answers with its own
    error.

    Raises TypeError for a value that is neither a whole number nor a
    text. Raises ValueError for a text whose bytes contain FF FF FF, where
    the screen would end the instruction. Raises UnicodeEncodeError, which
    is a ValueError, for a str that the codec cannot encode, and for an
    attribute's name that is not ASCII."""
    if isinstance(value, bool) or not isinstance(value, (int, str, bytes)):
        raise TypeError("the value of an attribute must be a whole number or text, not %r"
                        % (value,))
    if isinstance(value, int):
        written = b"%d" % value
    elif isinstance(value, str):
        written = b'"' + _escaped(value, "\\", '"', "\r\n", "\\r").encode(target.codec) + b'"'
    else:
        written = b'"' + _escaped(value, b"\\", b'"', b"\r\n", b"\\r") + b'"'
    if END in written:
        raise ValueError("a text cannot contain the bytes FF FF FF, which end the instruction")
    return _reached(target, attribute) + b"=" + written + END


def get_attribute(target: ScreenObject, attribute: str) -> bytes:
    """Returns the instruction that reads the attribute `attribute` of
    `target`, with its FF FF FF, such as `get p[1].b[5].txt`. The screen
    answers with a number or a text (messages.decode). Raises
    UnicodeEncodeError for an attribute's name that is not ASCII."""
    return b"get " + _reached(target, attribute) + END


def _reached(target: ScreenObject, attribute: str) -> bytes:
    """Returns an attribute of `target` as an instruction writes it, by the
    two IDs, such as `p[1].b[5].txt`."""
    return b"p[%d].b[%d].%s" % (target.page, target.id, attribute.encode("ascii"))


def _escaped(text, backslash, quote, line_end, line_end_escape):
    """Returns `text`, a str or bytes, as it goes between the quotes of an
    instruction. The other arguments are a backslash, a double quote, a
    carriage return with a line feed, and that pair's escape, of the same
    type as `text`. The screen reads three escapes in a quoted text: a
    backslash before a backslash or a double quote, and `\\r` for a
    carriage return with a line feed."""
    return (text.replace(backslash, backslash + backslash).replace(quote, backslash + quote)
            .replace(line_end, line_end_escape))
