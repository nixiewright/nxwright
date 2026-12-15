"""What every module of the page drawing shares:
  - a rectangle in the form the drawing writes, {"x", "y", "w", "h"}
    (box_of, PLACE, part_within);
  - the width of a component's border (border_width);
  - the ID that stands for no picture or font (NO_RESOURCE);
  - the most pixels that a picture the drawing makes may have
    (MOST_PICTURE_PIXELS);
  - the kinds of a drawing's notes (NoteKind).
page_drawing.py imports the drawing module of each type of component.
These live apart from page_drawing.py, so that those modules can use them
without importing page_drawing.py back.
"""
from enum import Enum


class NoteKind(Enum):
    """What a note of a drawing is about (ComponentPainter.note). Each value
    is the text that a drawing writes in its "noteKinds" for a note of that
    kind.
      - MISSING_CHARACTERS: a font lacks some characters of a text, and the
        drawing shows in their place what the screen shows.
      - FONT_ENCODING_MISMATCH: a font is in another encoding than the
        project's. The screen and the drawing both look up the text's bytes
        in the font without converting them, so both show other characters.
      - STAND_IN_FONT: a text cannot be drawn in its own font, because the
        font is missing or cannot be read, or the text cannot be written in
        the font. It is drawn in an ordinary font, or not drawn.
      - MISSING_MEDIA: a picture, a video, or an animation that the folder
        does not have, or that cannot be read. It is drawn as an outline,
        or not drawn.
      - UNDRAWN_COMPONENT: a picture or a text too large to draw, or a QR
        code whose text cannot be made into one. It is not drawn.
    Only the first two are drawn as the screen draws them."""
    MISSING_CHARACTERS = "missing characters"
    FONT_ENCODING_MISMATCH = "font encoding mismatch"
    STAND_IN_FONT = "stand-in font"
    MISSING_MEDIA = "missing media"
    UNDRAWN_COMPONENT = "undrawn component"


# A picture or font ID meaning "none".
NO_RESOURCE = 65535


# The keys of a rectangle, as the drawing writes one, in their order.
PLACE = ("x", "y", "w", "h")


# The most pixels a picture the drawing makes, of a text or of a QR code,
# may hold: four times the largest screen's.
MOST_PICTURE_PIXELS = 4 * 1280 * 800


def border_width(values: dict) -> int:
    """The width of the border a component's `style` draws inside its
    rectangle, as ComponentPainter.border draws it: `borderw` for a border
    (`style` 1) on a colour, never past the component's middle; a pixel for
    a 3D style's edges on a colour; else 0. A checkbox has no `sta`, its
    background being its colour."""
    style, sta = values.get("style"), values.get("sta")
    if style == 1 and sta in (1, None):
        return max(min(values.get("borderw", 0), values.get("w", 0) // 2,
                       values.get("h", 0) // 2), 0)
    if style in (2, 3, 4) and sta == 1:
        return 1
    return 0


def box_of(x: int, y: int, w: int, h: int) -> dict:
    """Returns the rectangle at (x, y), `w` wide and `h` high, as the drawing
    writes one."""
    return {"x": x, "y": y, "w": w, "h": h}


def part_within(box: dict, inside: dict):
    """The part of the rectangle `box` within the rectangle `inside`, or
    None for none."""
    left, top = max(box["x"], inside["x"]), max(box["y"], inside["y"])
    right = min(box["x"] + box["w"], inside["x"] + inside["w"])
    bottom = min(box["y"] + box["h"], inside["y"] + inside["h"])
    return box_of(left, top, right - left, bottom - top) if right > left and bottom > top else None
