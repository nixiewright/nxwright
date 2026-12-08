"""The check of what a screen's series refuses on a page, as the Editor's
compile refuses it: a component of a type the series lacks, one holding a
choice the series refuses, or one holding a value outside its range on the
series (check_series_components).

It reads the attributes' choices from nxwright's descriptions
(attribute_descriptions.py). project/ imports nothing of source/, so the
check sits here, beside its one caller, source_folder.py, rather than with
the other page checks, in project/editor_limits.py."""
from nxwright import NxwrightError, after_start
from nxwright.project.attribute_descriptions import describe
from nxwright.project.attribute_ranges import ranges_on_series
from nxwright.project.attribute_values import number_from_bytes
from nxwright.project.editor_limits import object_label, object_lacked_attributes
from nxwright.project.memory_table import memory_table
from nxwright.project.object_types import TYPE_NAMES
from nxwright.project.page_block import PageBlock
from nxwright.project.screen_models import ScreenModel

# Choices the Editor's compile refused on a series that the memory table
# lacks ("Out of range"), as the memory probe tries a single other value of
# each attribute. By series: {attribute: (values refused)}, refused on every
# type whose attribute has them among its choices. The Basic, Enhanced, and
# Discovery series refused a `sta` of 3, nothing, so the page shows
# through, on each of their types with that choice. They refused a slider's
# `psta` of 2, a square knob, the only type with that choice. (Worked out
# from the Editor 1.68.2.)
CHOICES_REFUSED_BY_SERIES = {series: {"sta": (3,), "psta": (2,)} for series in ("T", "K", "F")}


def check_series_components(page: PageBlock, screen: ScreenModel, where: str):
    """Raises NxwrightError for the first object of the page that cannot be
    compiled for `screen`, the folder's screen model. The page itself counts
    as one of the objects. An object cannot be compiled if it is:
      - of a type the series refuses ("Unsupported component was found for
        this series device"), or of a type that `screen` lacks although its
        series has it, such as the video on TJC's X3
        (ScreenModel.types_lacked);
      - set to a choice the series was seen to refuse ("Out of range"), on an
        attribute with choices. These choices come from the memory table
        (memory_table.SeriesCosts, `refused` and `refused_values`) and from
        CHOICES_REFUSED_BY_SERIES;
      - set to a value outside the attribute's range on the series
        (attribute_ranges.ranges_on_series, "Out of range").
    The memory table's other refused values are each a sample past an
    attribute's range, so they are checked through the ranges. The message
    starts with `where`, the file at fault, unless `where` is empty
    (after_start). The error's `table` is the object's number in the page,
    counted from 0 for the page."""
    costs = memory_table().series[screen.series]
    for index, page_object in enumerate(page.objects):
        type_name = TYPE_NAMES.get(int.from_bytes(page_object.attribute("type") or b"", "little"))
        label = object_label(page_object, index)
        if type_name in costs.refused or type_name in screen.types_lacked:
            # The Nextion Editor refuses to compile such a component
            # ("Unsupported component was found for this series device"), and so
            # does the TJC Editor ("发现当前硬件系列不支持的控件").
            problem = ("%s is of type `%s`, which is not available on the %s"
                       % (label, type_name, screen.name))
        else:
            problem = (_refused_choice(page_object, type_name,
                                       costs.refused_values.get(type_name, {}), label,
                                       screen.name)
                       or _refused_choice(page_object, type_name,
                                          CHOICES_REFUSED_BY_SERIES.get(screen.series, {}),
                                          label, screen.name)
                       or _outside_range(page_object, type_name,
                                         ranges_on_series(type_name or "", screen.series),
                                         label, screen.name))
        if problem is not None:
            error = NxwrightError(after_start(where, problem))
            error.table = index
            raise error


def _refused_choice(page_object, type_name: str, refused: dict, label: str, model: str):
    """Returns why `page_object`, of the type `type_name`, holds a choice
    the series refuses, among `refused`, {attribute: (values refused)}; or
    None. Only an attribute with choices, as nxwright's descriptions of the
    attributes list them, and only a value among them, is taken. `label` is
    the object as a message gives it (editor_limits.object_label), and
    `model` the screen's model."""
    for attribute, values in refused.items():
        described = describe(type_name, attribute)
        stored = page_object.attribute(attribute)
        if described is None or stored is None:
            continue
        value = int.from_bytes(stored, "little")
        if value in described.choices and value in values:
            # The Nextion Editor's compile refuses such a value ("Out of range").
            return ("attribute `%s` of %s cannot be %d on the %s"
                    % (attribute, label, value, model))
    return None


def _outside_range(page_object, type_name: str, ranges: dict, label: str, model: str):
    """Returns why `page_object`, of the type `type_name`, holds a value
    outside its range on the series, among `ranges`, {attribute: (lowest,
    highest)}; or None. An attribute the object lacks by its choices
    (editor_limits.PRESENT_WHILE) is not checked: a slider has a ch only
    with a colour behind its track, and no probe tried another. `label` and
    `model` are as _refused_choice takes them."""
    if not ranges:
        return None
    lacked = object_lacked_attributes(page_object, type_name)
    for attribute, (lowest, highest) in ranges.items():
        stored = page_object.attribute(attribute)
        if stored is None or attribute in lacked:
            continue
        value = number_from_bytes(stored)
        if not lowest <= value <= highest:
            # The Nextion Editor's compile refuses such a value ("Out of range").
            return ("attribute `%s` of %s must be between %d and %d on the %s"
                    % (attribute, label, lowest, highest, model))
    return None
