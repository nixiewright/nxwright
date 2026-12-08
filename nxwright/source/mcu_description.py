"""What MCU code needs to know about a source folder's project: each page
and each component with its ID, its name, and its name for MCU code
(mcu_names.py). The MCU is the program at the other end of the screen's
serial line. The screen knows a page or a component by its ID alone, so MCU
code needs the IDs to tell which component a message is about, and to
reach a component without sending its name.

describe_project reads a folder into one ProjectDescription. Everything that
nxwright writes or returns for MCU code is made from that description, so
that every output agrees on the IDs (generate.py).

A page's ID is its place in app.toml's `pages`, counted from 0. A
component's ID is its place among its page's components, counted from 1,
with the components of an included file in the place of their include
table. The description takes that order from page_toml_components
(source_folder.py), which reads a page file's tables with the build's own
functions, so the order cannot differ from the build's.

The pages' code is not compiled. A folder whose code has an error can
therefore still be described, and the description leaves out the components
that nxlang adds to a page when it compiles the page's code.
"""
from dataclasses import dataclass
import tomllib

from nxwright import NxwrightError
from nxwright.project.editor_limits import UNHELD_ATTRIBUTES, lacked_attributes, screen_holds
from nxwright.source.lint import mcu_name_findings
from nxwright.source.mcu_names import DEFAULT_NAMESPACE, MCU_NAME_KEY, MCU_NAMESPACE_KEY
from nxwright.source.page_source import page_data, page_toml_error, page_toml_path
from nxwright.source.source_folder import page_toml_components, parse_app, read_page_toml


@dataclass(frozen=True)
class ComponentDescription:
    """One component of a page, for MCU code."""
    id: int
    name: str           # its name on the screen
    mcu_name: str       # its `mcu_name`, or None when its page file gives none
    type: str           # its type as page files write it, such as "text"
    # The most bytes its `txt` can have, which is its `txt_maxl`. None for a
    # component without a text.
    text_size: int

    @property
    def exported_name(self) -> str:
        """The component's name for MCU code."""
        return self.name if self.mcu_name is None else self.mcu_name


@dataclass(frozen=True)
class PageDescription:
    """One page, for MCU code, with its components in ID order."""
    id: int
    name: str           # its name on the screen
    mcu_name: str       # its `mcu_name`, or None when its page file gives none
    components: tuple   # of ComponentDescription

    @property
    def exported_name(self) -> str:
        """The page's name for MCU code."""
        return self.name if self.mcu_name is None else self.mcu_name


@dataclass(frozen=True)
class ProjectDescription:
    """A project, for MCU code: its namespace, which is app.toml's
    `mcu_namespace` or DEFAULT_NAMESPACE, and its pages in ID order."""
    namespace: str
    pages: tuple        # of PageDescription


def describe_project(read) -> ProjectDescription:
    """Returns the ProjectDescription of the source folder whose files
    `read(path)` returns. Placeholders take the values of app.toml's
    defines, with the new values of the running command
    (defines.overriding_defines).

    Raises NxwrightError, whose place is the file at fault, for a file that
    cannot be read, for a table of a page file that the build rejects, for
    two objects of a page with the same name, and for the first problem
    with a name for MCU code (lint.mcu_name_findings)."""
    try:
        app = parse_app(read("app.toml"))
    except NxwrightError as error:
        error.file = error.file or "app.toml"
        raise
    pages = tuple(_described_page(read, number, name)
                  for number, name in enumerate(app["pages"]))
    # Found after the pages are read, because a page file that cannot be
    # read has no problems to report, and its own error comes first.
    problems = mcu_name_findings(app, read)
    if problems:
        raise NxwrightError(problems[0].message, file=problems[0].file,
                            line=problems[0].line or None)
    return ProjectDescription(app.get(MCU_NAMESPACE_KEY, DEFAULT_NAMESPACE), pages)


def _described_page(read, page_id: int, page_name: str) -> PageDescription:
    """Returns the PageDescription of the page `page_name`, whose ID is
    `page_id`, read through `read(path)`. Raises the same NxwrightError as
    describe_project."""
    page_toml = read_page_toml(read, page_name)
    components = page_toml_components(page_toml, page_name)
    try:
        data = page_data(page_toml.text, page_name, page_toml.app["defines"], page_toml.included)
    except tomllib.TOMLDecodeError as error:
        raise page_toml_error(error, page_name) from None
    # page_toml_components made one Component for each of these tables, in
    # the same order.
    tables = [data["page"]] + list(data.get("component", []))
    names = [component.name for component in components]
    repeated = [name for place, name in enumerate(names) if name in names[:place]]
    if repeated:
        raise NxwrightError("two objects are named %s" % repeated[0],
                            file=page_toml_path(page_name))
    described = tuple(
        ComponentDescription(number, component.name, table.get(MCU_NAME_KEY), component.type,
                             _text_size(component))
        for number, (component, table) in enumerate(zip(components, tables, strict=True))
        if number > 0)
    return PageDescription(page_id, page_name, tables[0].get(MCU_NAME_KEY), described)


def _text_size(component):
    """Returns the most bytes the `txt` of `component`, a
    page_source.Component, can have, or None for a component without a text.
    A component has a text when it has `txt` and `txt_maxl`. A variable has
    them only while it stores a text. A select has a `txt_maxl` that no
    screen holds, so it counts as having none."""
    lacked = lacked_attributes(component.type, component.values.get)
    if any(attribute not in component.values or attribute in lacked
           for attribute in ("txt", "txt_maxl")):
        return None
    if not all(screen_holds(component.type, "txt_maxl", series) for series in UNHELD_ATTRIBUTES):
        return None
    return component.values["txt_maxl"]
