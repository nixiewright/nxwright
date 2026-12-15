"""Component types: the attributes and events a newly added component of each
type has. Their readable names are project/object_types.py's.

The defaults come from a sample project with one newly added component of each
type (see `nxwright defaults`). They are written as TOML, one table per type name:

  [button]
  events = [
      "down",
      "up",
  ]

  [button.attributes]
  vscope = 0
  ...

The attributes are in stored order, with their default values as numbers or
strings. Attributes that are always derived ("type", "id", "objname", "endx",
"endy") are not listed.
"""
from dataclasses import dataclass
import functools
from pathlib import Path
import tomllib
from typing import Optional

import tomli_w

from nxwright import NxwrightError, after_start
from nxwright.project.attribute_values import number_from_bytes
from nxwright.project.editor_limits import SERIES_NEW_COMPONENT_VALUES
from nxwright.project.object_types import TYPE_NAMES, TYPES_BY_NAME
from nxwright.project.page_block import Attribute, Event
from nxwright.project.page_text import expected_width, is_string_attribute, text_form_number
from nxwright.project.screen_models import NEXTION, TJC, Brand, ScreenModel
from nxwright.project.toml_lines import error_line

# What the Editor names a newly added component of each type, followed by a
# number, as in the page of tests/fixtures/every-component: t0 for a text,
# wav0 for an audio component. Pages are not named so.
NAME_PREFIXES = {
    0: "s", 1: "h", 2: "gm", 3: "v", 4: "wav", 5: "tc", 51: "tm", 52: "va", 53: "bt", 54: "n",
    55: "g", 56: "c", 57: "r", 58: "qr", 59: "x", 60: "exp", 61: "cb", 62: "slt", 63: "fs",
    65: "fbrowser", 66: "data", 67: "sw", 68: "select", 98: "b", 106: "j", 109: "m", 112: "p",
    113: "q", 116: "t", 122: "z",
}
# Attributes every object derives, never stored as defaults.
DERIVED_ATTRIBUTES = ("type", "id", "objname", "endx", "endy")
# Where a component sits: differs between components of one type, and is
# written in page files even when equal to the default.
PLACEMENT_ATTRIBUTES = ("x", "y", "w", "h")
_ENCODING = "latin-1"


@dataclass
class TypeDefaults:
    """What a newly added component of one type has."""
    attributes: list    # (name, stored bytes) in stored order, derived ones left out
    events: list        # event names, in stored order

    def names(self) -> list:
        """Returns the attribute names, in stored order."""
        return [name for name, _ in self.attributes]


def defaults_from_pages(pages: list) -> dict:
    """Returns {type number: TypeDefaults} from the pages of a sample project.

    Raises NxwrightError when two components of one type differ in anything
    but their name, ID, and placement.
    """
    found = {}
    for page in pages:
        for page_object in page.objects:
            object_type = page_object.attribute("type")[0]
            defaults = TypeDefaults(
                [(item.name, item.value) for item in page_object.items
                 if isinstance(item, Attribute) and item.name not in DERIVED_ATTRIBUTES],
                [item.name for item in page_object.items if isinstance(item, Event)])
            earlier = found.setdefault(object_type, defaults)
            if _without_placement(earlier) != _without_placement(defaults):
                raise NxwrightError("the sample has two components of type %s that differ"
                                    % TYPE_NAMES.get(object_type, object_type))
    return found


def _without_placement(defaults: TypeDefaults) -> tuple:
    """Returns (attributes, events) without x, y, w, and h, which may differ
    between two components of one type."""
    return ([(name, value) for name, value in defaults.attributes
             if name not in PLACEMENT_ATTRIBUTES],
            defaults.events)


def defaults_to_toml(defaults: dict, header: str) -> str:
    """Returns `defaults` ({type number: TypeDefaults}) as the TOML text this
    module describes, starting with `header` as comment lines.

    Raises NxwrightError for a type with no readable name in TYPE_NAMES.
    """
    tables = {}
    for object_type in sorted(defaults):
        name = TYPE_NAMES.get(object_type)
        if name is None:
            raise NxwrightError("type %d has no readable name" % object_type)
        type_defaults = defaults[object_type]
        tables[name] = {"events": type_defaults.events,
                        "attributes": {attribute: _value(attribute, value, object_type)
                                       for attribute, value in type_defaults.attributes}}
    comments = "\n".join("# " + line if line else "#" for line in header.split("\n"))
    return comments + "\n\n" + tomli_w.dumps(tables)


# nxwright's own component defaults. A new source folder for a Nextion screen
# gets a copy of them, except on a series that has defaults of its own
# (screen_defaults_text).
DEFAULTS_FILE = Path(__file__).resolve().parent / "component_defaults.toml"


@functools.cache
def _nxwright_defaults_text() -> str:
    """Returns the text of nxwright's own component defaults (DEFAULTS_FILE), read once."""
    return DEFAULTS_FILE.read_text(encoding="utf-8")


@functools.cache
def nxwright_defaults() -> dict:
    """Returns nxwright's own component defaults (DEFAULTS_FILE), parsed
    once, in the form defaults_from_toml returns. Every caller gets the same
    dict, so a caller must not change it."""
    return defaults_from_toml(_nxwright_defaults_text(), str(DEFAULTS_FILE))


# The TJC Editor's defaults that differ from the Nextion Editor's on every
# series: {type name: {attribute: value}}. A gauge's sta is not here,
# because it differs from nxwright's own in both editors, on the series T,
# K, and F (TJC's T0, K0, and T1). editor_limits.SERIES_NEW_COMPONENT_VALUES
# has that value.
_TJC_DIFFERENCES = {"qr-code": {"txt": "http://tjc1688.com"}}
_TJC_HEADER = ("Defaults of newly added components, per type: what a source folder leaves out.\n"
               "nxwright's own defaults, with the TJC Editor's values where they differ from "
               "the Nextion Editor's.")
_NEXTION_SERIES_HEADER = ("Defaults of newly added components, per type: what a source folder "
                          "leaves out.\n"
                          "nxwright's own defaults, with the Nextion Editor's values where they "
                          "differ on this screen's series.")


def screen_defaults_text(model: Optional[ScreenModel]) -> str:
    """Returns the text of the defaults file that a new source folder gets
    for `model`, its screen model. The text is nxwright's own defaults
    (DEFAULTS_FILE), with the Nextion Editor's or the TJC Editor's values
    where they differ: on every TJC series (_TJC_DIFFERENCES), and on the
    series that SERIES_NEW_COMPONENT_VALUES lists. For a Nextion screen of
    any other series, the text is DEFAULTS_FILE's unchanged. The same is
    true when `model` is None, because nxwright does not know the model."""
    return _defaults_text(*_defaults_kind(model))


def screen_defaults(model: Optional[ScreenModel]) -> dict:
    """Returns the component defaults of screen_defaults_text(model), parsed
    once a run, in the form defaults_from_toml returns. Every caller gets the
    same dict, so a caller must not change it."""
    return _defaults(*_defaults_kind(model))


def _defaults_kind(model: Optional[ScreenModel]) -> tuple:
    """Returns (brand, series) of `model`. The series is the model's series
    if SERIES_NEW_COMPONENT_VALUES lists it, and None otherwise. Models
    with the same brand and series have the same defaults, so _defaults_text
    is cached by this pair. Series with the same differences give the same
    text, which _parsed_defaults parses once for all of them."""
    if model is None:
        return NEXTION, None
    return (TJC if model.brand == TJC else NEXTION,
            model.series if model.series in SERIES_NEW_COMPONENT_VALUES else None)


@functools.cache
def _defaults_text(brand: Brand, series: Optional[str]) -> str:
    """Returns screen_defaults_text of a model of `brand` and `series`
    (_defaults_kind)."""
    if brand != TJC and series is None:
        return _nxwright_defaults_text()
    differences = dict(_TJC_DIFFERENCES if brand == TJC else {},
                       **SERIES_NEW_COMPONENT_VALUES.get(series, {}))
    defaults = {}
    for object_type, type_defaults in nxwright_defaults().items():
        values = differences.get(TYPE_NAMES[object_type], {})
        defaults[object_type] = TypeDefaults(
            [(name, _value_bytes(values[name], value) if name in values else value)
             for name, value in type_defaults.attributes],
            list(type_defaults.events))
    return defaults_to_toml(defaults, _TJC_HEADER if brand == TJC else _NEXTION_SERIES_HEADER)


def _value_bytes(value, stored: bytes) -> bytes:
    """Returns `value`, a number or text, as the bytes an attribute stores.
    `stored` is the attribute's value in nxwright's own defaults, and a
    number gets as many bytes as `stored` has."""
    if isinstance(value, str):
        return value.encode(_ENCODING)
    return value.to_bytes(len(stored), "little")


def _defaults(brand: Brand, series: Optional[str]) -> dict:
    """Returns screen_defaults of a model of `brand` and `series`
    (_defaults_kind)."""
    if brand != TJC and series is None:
        return nxwright_defaults()
    return _parsed_defaults(_defaults_text(brand, series))


@functools.cache
def _parsed_defaults(text: str) -> dict:
    """Returns the defaults in `text`, which _defaults_text returned. Each
    text is parsed once a run, and every model whose defaults have that text
    gets the same dict."""
    return defaults_from_toml(text, "a screen's defaults")


def folder_defaults(text: str) -> dict:
    """Returns the component defaults in `text`, the text of a source
    folder's defaults.toml, in the form defaults_from_toml returns. Extract,
    decompile, and `nxwright new` write the defaults of the folder's screen
    model into the folder (screen_defaults_text). When `text` is still what
    they wrote, this returns the dict from screen_defaults instead of
    parsing `text` again. That dict is parsed once a run and shared by
    every caller, so a caller must not change it.

    Raises NxwrightError when the text does not contain valid defaults. The
    error's place is defaults.toml, at the line where the text stops being
    TOML if the text is not TOML."""
    for kind in [(brand, series) for brand in (NEXTION, TJC)
                 for series in (None, *SERIES_NEW_COMPONENT_VALUES)]:
        if text == _defaults_text(*kind):
            return _defaults(*kind)
    try:
        return defaults_from_toml(text, "")
    except NxwrightError as error:
        error.at_place("defaults.toml", error.line)
        raise


def defaults_from_toml(text: str, source: str) -> dict:
    """Returns {type number: TypeDefaults} read from TOML that defaults_to_toml
    wrote.

    Raises NxwrightError when the text does not contain valid defaults. Each
    message starts with `source`, the file's name. A caller that sets the
    error's place itself passes an empty `source`. The message is then the
    problem alone, and if the text is not TOML, the error's `line` is the
    line where the text stops being TOML.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise NxwrightError(after_start(source, str(error)),
                            line=None if source else error_line(error)) from None
    defaults = {}
    for name, table in data.items():
        object_type = TYPES_BY_NAME.get(name)
        if object_type is None or not isinstance(table, dict) or set(table) != {"events", "attributes"}:
            raise NxwrightError(after_start(
                source, "[%s] is not a component type's defaults" % name))
        if not isinstance(table["attributes"], dict):
            raise NxwrightError(after_start(source, "[%s] attributes must be a table" % name))
        attributes = [(attribute, _bytes(attribute, value, object_type, source, name))
                      for attribute, value in table["attributes"].items()]
        events = table["events"]
        if not isinstance(events, list) or not all(isinstance(event, str) for event in events):
            raise NxwrightError(after_start(
                source, "[%s] events must be a list of names" % name))
        defaults[object_type] = TypeDefaults(attributes, events)
    return defaults


def _value(attribute: str, value: bytes, object_type: int):
    """Returns an attribute's stored bytes as its TOML value: a string, or a
    little-endian number of the attribute's expected width."""
    if is_string_attribute(object_type, attribute):
        return value.decode(_ENCODING)
    if len(value) != expected_width(object_type, attribute):
        raise NxwrightError("type %s: attribute %s has an unexpected size"
                            % (TYPE_NAMES.get(object_type, object_type), attribute))
    return number_from_bytes(value)


def _text_bytes(text: str, where: str) -> bytes:
    """Returns the bytes a text of the file holds, each written as the
    character of its value, U+0000 to U+00FF (_ENCODING). Raises
    NxwrightError, naming `where`, for another character, which is no byte."""
    try:
        return text.encode(_ENCODING)
    except UnicodeEncodeError as error:
        raise NxwrightError("%s holds U+%04X, where the file writes each byte of a text as a "
                            "character from U+0000 to U+00FF"
                            % (where, ord(text[error.start]))) from None


def _bytes(attribute: str, value, object_type: int, source: str, type_name: str) -> bytes:
    """Returns an attribute's TOML value as its stored bytes: the reverse of _value."""
    where = after_start(source, "[%s.attributes] %s" % (type_name, attribute))
    if is_string_attribute(object_type, attribute):
        if not isinstance(value, str):
            raise NxwrightError("%s must be a string" % where)
        return _text_bytes(value, where)
    if isinstance(value, str):
        number = text_form_number(object_type, attribute, value,
                                  lambda text: _text_bytes(text, where))
        value = value if number is None else number
    width = expected_width(object_type, attribute)
    if width is None or not isinstance(value, int) or isinstance(value, bool):
        raise NxwrightError("%s must be a number of a known width" % where)
    # Imported here rather than at the top of the module, because
    # attribute_descriptions imports this module to read nxwright's own defaults.
    from nxwright.project.attribute_descriptions import allowed_number_bytes
    return allowed_number_bytes(object_type, attribute, value, width, where)
