"""The screen's messages, for MCU code: cutting the bytes that the screen
sent into messages, and decoding a message.

A message is what the screen sends on its serial line. Its first byte gives
its kind, and FF FF FF ends it. A few messages have a fixed length, and
their bytes can be FF too, such as the reply to a `get` of -1. So a message
cannot always be cut at the first FF FF FF (REPLY_LENGTHS).

    waiting += line.read(line.in_waiting or 1)
    messages, waiting = mcu.split_messages(waiting)
    for message in messages:
        decoded = mcu.decode(message)
        if isinstance(decoded, mcu.Touch) and decoded.pressed:
            ...

This module uses only Python's standard library, the same as the rest of
nxwright.mcu.
"""
from dataclasses import dataclass

from nxwright.mcu.objects import END, ScreenObject

# The messages of a fixed length, by their first byte, with how many bytes
# follow that byte before the FF FF FF, as the vendor's instruction set
# documents them. They are a touch (0x65), the page's ID (0x66), a touch's
# place (0x67, and 0x68 while asleep), and a number (0x71). Their bytes may be
# FF, as in the reply to `get` of -1, so such a message cannot be cut at the
# first FF FF FF.
REPLY_LENGTHS = {0x65: 3, 0x66: 1, 0x67: 5, 0x68: 5, 0x71: 4}
# The first byte of the messages that decode returns as a type of their own.
_TOUCH, _PAGE_SHOWN, _TEXT, _NUMBER = 0x65, 0x66, 0x70, 0x71


@dataclass(frozen=True)
class Touch:
    """A component was pressed or released, and its event sends its ID
    (0x65). `object` has the page's ID and the component's ID alone, and is
    equal to the ScreenObject of that component."""
    object: ScreenObject
    pressed: bool       # True for a press, False for a release


@dataclass(frozen=True)
class PageShown:
    """The page that the screen shows, which it sends in reply to `sendme`
    (0x66). `page` has the page's ID alone, and is equal to the ScreenObject
    of that page."""
    page: ScreenObject


@dataclass(frozen=True)
class Number:
    """A number, such as the reply to a `get` of a number (0x71)."""
    value: int


@dataclass(frozen=True)
class Text:
    """A text, such as the reply to a `get` of a text (0x70). `data` is the
    text's bytes, in the project's encoding."""
    data: bytes


@dataclass(frozen=True)
class Other:
    """Any other message: its first byte, `code`, and the bytes between that
    byte and the FF FF FF, `data`. The screen's "ready", for example, is
    code 0x88 with no data."""
    code: int
    data: bytes


def piece_end(data: bytes, lengths: dict):
    """Returns where the first piece in `data` ends, just after its FF FF FF,
    or None if it has not ended yet. If the piece's first byte is in
    `lengths`, that many bytes follow it before its FF FF FF, whatever they
    are. Any other piece ends at its first FF FF FF. The lengths are
    REPLY_LENGTHS for what a screen sends, and none for instructions."""
    length = lengths.get(data[0]) if data else None
    if length is not None:
        end = 1 + length + len(END)
        return end if len(data) >= end else None
    end = data.find(END)
    return None if end < 0 else end + len(END)


def split_messages(data: bytes) -> tuple:
    """Returns (the whole messages at the start of `data`, the bytes after
    them). `data` is bytes that the screen sent. Each message has its
    FF FF FF, and the bytes after them are the start of a message that is
    not complete yet."""
    messages = []
    while (end := piece_end(data, REPLY_LENGTHS)) is not None:
        messages.append(bytes(data[:end]))
        data = data[end:]
    return messages, bytes(data)


def decode(message: bytes):
    """Decodes `message`, one whole message of the screen, and returns a
    Touch, a PageShown, a Number, a Text, or an Other for any other message.
    Raises ValueError if `message` is not exactly one of the messages that
    split_messages returns: fewer bytes, more bytes, or bytes that do not
    end with FF FF FF."""
    if (len(message) <= len(END) or not message.endswith(END)
            or piece_end(message, REPLY_LENGTHS) != len(message)):
        raise ValueError("not one whole message of the screen: %s" % message.hex(" "))
    code, data = message[0], message[1:-len(END)]
    if code == _TOUCH:
        return Touch(ScreenObject(data[0], data[1]), data[2] != 0)
    if code == _PAGE_SHOWN:
        return PageShown(ScreenObject(data[0]))
    if code == _NUMBER:
        return Number(int.from_bytes(data, "little", signed=True))
    if code == _TEXT:
        return Text(bytes(data))
    return Other(code, bytes(data))
