"""Comparing what the screen shows with a golden picture: a PNG of the
screen that a test saved earlier (AppSimulation.compare_screen).

Two pictures are compared by their pixels, never by the bytes of their
files, because different builds of Pillow compress with different
libraries, so the same pixels do not always give the same PNG bytes.

A condition sets two limits on an area of the picture. The first is a
level difference: how far a pixel's red, green, or blue may differ from
the golden picture's before the pixel counts as changed. It allows for the
small drift that a new version of Pillow can give where colours are
blended or shapes smoothed. The second is how many pixels of the area may
change. Allowing a few also covers a change in how Pillow draws the edges
of smoothed shapes. The whole picture always has a condition, and a test
can add more, each on a component's box or on a rectangle (ComparedArea).
A test can also leave parts of the picture, such as a clock, out of the
whole picture's condition (left_out_boxes). The other conditions still count
every pixel in their boxes.

compare_pictures compares two pictures, with no simulation involved.
compare_screen compares the picture of a simulation's screen with a golden
picture's file. It also fails on the drawing's notes that the test does
not allow, and while NXWRIGHT_UPDATE_GOLDENS is 1, it first writes the
golden picture. `nxwright test --update-goldens` sets that variable.
"""
from dataclasses import dataclass, field, replace
import os
from pathlib import Path

from PIL import Image, ImageChops

from nxwright import NxwrightError
from nxwright.drawing.drawing_shared import NoteKind

# The environment variable that makes compare_screen write each golden
# picture from the screen, and its value for doing so.
UPDATE_GOLDENS = "NXWRIGHT_UPDATE_GOLDENS"
_UPDATING = "1"
# A condition's defaults: a pixel may differ by 2 levels, and none may change.
DEFAULT_LEVEL_DIFFERENCE = 2
DEFAULT_CHANGED_PIXELS = 0
# The argument of compare_screen that allows each kind of note.
NOTE_FLAGS = {NoteKind.MISSING_CHARACTERS: "allow_missing_characters",
              NoteKind.FONT_ENCODING_MISMATCH: "allow_font_encoding_mismatch",
              NoteKind.STAND_IN_FONT: "allow_stand_in_fonts",
              NoteKind.MISSING_MEDIA: "allow_missing_media",
              NoteKind.UNDRAWN_COMPONENT: "allow_undrawn_components"}
# The colour of a changed pixel in a picture of the changes, and how much of
# the screen's own colour the other pixels keep there.
_CHANGED_COLOUR = (255, 0, 255)
_FADED_SCREEN = 0.3
# The colour of the parts left out, in a picture of the changes.
_LEFT_OUT_COLOUR = (160, 160, 160)


@dataclass(frozen=True)
class ComparedArea:
    """A condition on a part of the picture, checked in addition to the
    whole picture's. The part is either a `component` of the page shown, by
    its name or its ID, or a `rectangle`, as (x, y, width, height). Within
    it, a pixel counts as changed when it differs by more than
    `max_level_difference` levels, and at most `max_changed_pixels` pixels
    may change."""
    component: str | int | None = None
    rectangle: tuple | None = None
    max_level_difference: int = DEFAULT_LEVEL_DIFFERENCE
    max_changed_pixels: int = DEFAULT_CHANGED_PIXELS

    def __post_init__(self):
        if (self.component is None) == (self.rectangle is None):
            raise NxwrightError("a ComparedArea must have either a component or a rectangle, "
                                "not both")
        if self.rectangle is not None:
            _check_rectangle(self.rectangle, "a ComparedArea's rectangle")


@dataclass(frozen=True)
class Condition:
    """A condition whose area has been found on the picture. `area`
    describes what it covers for a failure message, such as "component
    `t0`", and `box` is (left, top, right, bottom) within the picture.
    `left_out` lists boxes, in the same form, whose pixels the condition
    does not count. Only the whole picture's condition has any, and they
    are the parts a test left out."""
    area: str
    box: tuple
    max_level_difference: int
    max_changed_pixels: int
    left_out: tuple = ()


@dataclass(frozen=True)
class FailedCondition:
    """A condition that was not met: its `changed_pixels`, and the
    `largest_difference` of a channel in its area, in levels."""
    condition: Condition
    changed_pixels: int
    largest_difference: int

    def sentence(self) -> str:
        """Says how the condition failed, for a test's failure message."""
        condition = self.condition
        return ("%s: %d pixels differ by more than %d levels, and the limit is %d. The largest "
                "difference is %d levels." % (condition.area, self.changed_pixels,
                                              condition.max_level_difference,
                                              condition.max_changed_pixels,
                                              self.largest_difference))


@dataclass(frozen=True)
class GoldenComparison:
    """The result of comparing the screen with a golden picture. It passes
    when it has none of these:
      - `not_compared`: why the pixels could not be compared, such as a
        missing golden picture.
      - `failed`: the conditions that were not met, as FailedCondition.
      - `notes`: the drawing's notes that the test did not allow, as
        {line: NoteKind}.
    `golden` is the golden picture's path, and `written`, the paths of the
    difference pictures written."""
    golden: Path
    not_compared: str | None = None
    failed: tuple = ()
    notes: dict = field(default_factory=dict)
    written: tuple = ()

    @property
    def passed(self) -> bool:
        return self.not_compared is None and not self.failed and not self.notes

    @property
    def summary(self) -> str:
        """Says how the comparison ended, for a test's failure message: each
        failed condition and each note, and the difference pictures."""
        if self.passed:
            return "The screen matches the golden picture %s." % self.golden
        lines = ["The comparison with the golden picture %s failed:" % self.golden]
        if self.not_compared is not None:
            lines.append("- %s" % self.not_compared)
        lines += ["- %s" % failed.sentence() for failed in self.failed]
        lines += ["- %s (pass %s=True to allow this kind of note)" % (line, NOTE_FLAGS[kind])
                  for line, kind in self.notes.items()]
        if self.written:
            lines.append("Pictures of the differences: %s"
                         % ", ".join(str(path) for path in self.written))
        return "\n".join(lines)


def compare_pictures(screen: Image.Image, golden: Image.Image, conditions: list,
                     golden_path: Path) -> GoldenComparison:
    """Compares `screen` with `golden`, two RGB pictures of the same size,
    over each Condition of `conditions`, and returns the result. The result
    has no notes and no difference pictures, because compare_screen adds
    those."""
    differences = channel_differences(screen, golden)
    failed = []
    for condition in conditions:
        counted, changed = _counted(differences, condition)
        count = changed.histogram()[255]
        if count > condition.max_changed_pixels:
            failed.append(FailedCondition(condition, count, counted.getextrema()[1]))
    return GoldenComparison(golden_path, failed=tuple(failed))


def channel_differences(screen: Image.Image, golden: Image.Image) -> Image.Image:
    """Returns a picture of mode "L" that gives, for each pixel, the largest
    difference between the two RGB pictures in its red, green, or blue, in
    levels."""
    red, green, blue = ImageChops.difference(screen, golden).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def condition_of(area: ComparedArea, components: list, page: str, size: tuple) -> Condition:
    """Returns the Condition of `area`, its box cut to the picture of `size`,
    (width, height). `components` lists the components of `page`, the page
    shown, in the form AppSimulation.components returns, so entry n is the
    component whose ID is n. Raises NxwrightError for a component that the page
    does not have, or that has no place on the screen, and for an area with
    no pixel on the picture."""
    if area.rectangle is not None:
        x, y, width, height = area.rectangle
        named = "rectangle (%d, %d, %d, %d)" % (x, y, width, height)
    else:
        entry = _component_entry(area.component, components, page)
        named = "component `%s`" % entry["name"]
        if entry["x"] is None:
            raise NxwrightError("`%s` has no place on the screen, so it cannot be compared"
                                % entry["name"])
        x, y, width, height = entry["x"], entry["y"], entry["w"], entry["h"]
    box = (max(x, 0), max(y, 0), min(x + width, size[0]), min(y + height, size[1]))
    if box[2] <= box[0] or box[3] <= box[1]:
        raise NxwrightError("%s does not cover any pixel of the %d by %d screen"
                            % (named, size[0], size[1]))
    return Condition(named, box, area.max_level_difference, area.max_changed_pixels)


def whole_picture(size: tuple, max_level_difference: int, max_changed_pixels: int,
                  left_out: tuple = ()) -> Condition:
    """Returns the condition on the whole of a picture of `size`. The
    condition does not count the pixels in the `left_out` boxes
    (left_out_boxes), and its `area` says how many pixels those boxes
    cover, counting once a pixel that two boxes share."""
    area = "the whole picture"
    if left_out:
        covered = Image.new("L", tuple(size), 0)
        for box in left_out:
            covered.paste(255, box)
        area += ", but for %d pixels left out" % covered.histogram()[255]
    return Condition(area, (0, 0) + tuple(size), max_level_difference, max_changed_pixels,
                     tuple(left_out))


def left_out_boxes(left_out, components: list, page: str, size: tuple) -> tuple:
    """Returns the box of each item of `left_out`, cut to the picture of
    `size`, or () if `left_out` is None. An item is a component's name or
    ID, or a rectangle of four whole numbers, (x, y, width, height), and
    condition_of finds its box the same way as a ComparedArea's. Raises
    NxwrightError if `left_out` is not a list or an item has another form,
    and passes on the errors of condition_of."""
    if left_out is None:
        return ()
    if not isinstance(left_out, list):
        raise NxwrightError("left_out must be a list of components and rectangles, not %r"
                            % (left_out,))
    boxes = []
    for item in left_out:
        if isinstance(item, (str, int)):
            area = ComparedArea(component=item)
        elif isinstance(item, (tuple, list)):
            _check_rectangle(item, "a rectangle of left_out")
            area = ComparedArea(rectangle=tuple(item))
        else:
            raise NxwrightError("an item of left_out must be a component's name or ID, or a "
                                "rectangle, (x, y, width, height), not %r" % (item,))
        boxes.append(condition_of(area, components, page, size).box)
    return tuple(boxes)


def compare_screen(screen: Image.Image, notes: dict, conditions: list, golden: Path,
                   differences: Path = None, allowed: frozenset = frozenset()) -> GoldenComparison:
    """Compares `screen`, an RGB picture, with the golden picture at
    `golden`, over each Condition of `conditions`, and returns the result.
    The drawing's `notes`, {line: the value of its NoteKind}, fail the
    comparison, except those whose NoteKind is in `allowed`. While
    NXWRIGHT_UPDATE_GOLDENS is 1, the golden picture is first written from
    `screen`, unless no condition checks any of the pixels that differ
    (_update). If the comparison fails and `differences` is given, the
    difference pictures are written into that folder (_write_differences)."""
    golden = Path(golden)
    if os.environ.get(UPDATE_GOLDENS) == _UPDATING:
        _update(golden, screen, conditions)
    kinds = {line: NoteKind(kind) for line, kind in notes.items()}
    kept = {line: kind for line, kind in kinds.items() if kind not in allowed}
    if not golden.is_file():
        result = GoldenComparison(golden, not_compared=(
            "The golden picture does not exist. To write it, run the tests with `nxwright test "
            "--update-goldens`, or with the environment variable %s set to 1." % UPDATE_GOLDENS))
        expected = None
    else:
        expected = _read(golden)
        if expected.size != screen.size:
            result = GoldenComparison(golden, not_compared=(
                "The screen is %d by %d pixels, and the golden picture %d by %d."
                % (screen.size + expected.size)))
            expected = None
        else:
            result = compare_pictures(screen, expected, conditions, golden)
    result = replace(result, notes=kept)
    if result.passed or differences is None:
        return result
    left_out = tuple(box for condition in conditions for box in condition.left_out)
    return replace(result, written=_write_differences(Path(differences), golden, screen,
                                                      expected, result.failed, left_out))


def _component_entry(component, components: list, page: str) -> dict:
    """Returns the entry of `components` for `component`, a name or an ID."""
    if isinstance(component, int):
        if not 0 <= component < len(components):
            raise NxwrightError("the page shown, `%s`, has no component with the ID %d"
                                % (page, component))
        return components[component]
    found = [entry for entry in components if entry["name"] == component]
    if not found:
        raise NxwrightError("the page shown, `%s`, has no component `%s`" % (page, component))
    return found[0]


def _check_rectangle(rectangle, what: str):
    """Raises NxwrightError unless `rectangle` is four whole numbers, (x, y,
    width, height), in a tuple or a list. `what` says which rectangle, for
    the message."""
    if not (isinstance(rectangle, (tuple, list)) and len(rectangle) == 4
            and all(isinstance(number, int) for number in rectangle)):
        raise NxwrightError("%s must be four whole numbers, (x, y, width, height), not %r"
                            % (what, rectangle))


def _counted(differences: Image.Image, condition: Condition) -> tuple:
    """Returns (counted, changed) for `condition`. `counted` is the part of
    `differences` (channel_differences) inside the condition's box, with
    the boxes it leaves out set to 0. `changed` is the mask of the pixels
    of `counted` that the condition counts as changed (_changed_mask)."""
    counted = differences.crop(condition.box)
    left, top = condition.box[:2]
    for box in condition.left_out:
        counted.paste(0, (box[0] - left, box[1] - top, box[2] - left, box[3] - top))
    return counted, _changed_mask(counted, condition.max_level_difference)


def _changed_mask(differences: Image.Image, max_level_difference: int) -> Image.Image:
    """Returns a picture of mode "L" that is 255 where `differences` is more
    than `max_level_difference`, and 0 elsewhere."""
    return differences.point(lambda level: 255 if level > max_level_difference else 0)


def _read(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGB")


def _update(golden: Path, screen: Image.Image, conditions: list):
    """Writes `screen` to `golden`, unless the picture there already has the
    same size and no condition checks any of the pixels that differ. A
    pixel is unchecked when it is in a box that one of `conditions` leaves
    out, and outside the boxes of the conditions that leave nothing out.
    This way, an update on another machine leaves alone a file whose PNG
    bytes differ but whose pixels do not, and an update does not rewrite a
    picture for a change that no condition checks."""
    if golden.is_file():
        kept = _read(golden)
        if kept.size == screen.size:
            differing = _changed_mask(channel_differences(kept, screen), 0)
            unchecked = differing.copy()
            for condition in conditions:
                for box in condition.left_out:
                    unchecked.paste(0, box)
            for condition in conditions:
                if not condition.left_out:
                    unchecked.paste(differing.crop(condition.box), condition.box[:2])
            if unchecked.getbbox() is None:
                return
    golden.parent.mkdir(parents=True, exist_ok=True)
    screen.save(golden, "PNG")


def _write_differences(folder: Path, golden: Path, screen: Image.Image, expected,
                       failed: tuple, left_out: tuple) -> tuple:
    """Writes the screen into `folder` as <name>.screen.png, where <name> is
    the golden picture's file name without its extension. If `expected`,
    the golden picture, is given, it also writes <name>.changes.png: the
    screen faded, with the `left_out` boxes in grey, and in magenta each
    pixel that one of the `failed` conditions counts as changed. Returns
    the paths written."""
    folder.mkdir(parents=True, exist_ok=True)
    written = [folder / ("%s.screen.png" % golden.stem)]
    screen.save(written[0], "PNG")
    if expected is not None:
        differences = channel_differences(screen, expected)
        marked = Image.new("L", screen.size, 0)
        for each in failed:
            box = each.condition.box
            changed = _counted(differences, each.condition)[1]
            marked.paste(ImageChops.lighter(marked.crop(box), changed), box[:2])
        changes = Image.blend(Image.new("RGB", screen.size, (255, 255, 255)), screen,
                              _FADED_SCREEN)
        for box in left_out:
            changes.paste(_LEFT_OUT_COLOUR, box)
        changes.paste(_CHANGED_COLOUR, (0, 0) + screen.size, marked)
        written.append(folder / ("%s.changes.png" % golden.stem))
        changes.save(written[1], "PNG")
    return tuple(written)
