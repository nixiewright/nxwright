"""A page file's includes: a `[[component]]` table that holds only
`include = "<path>"`, and optionally `follow_page_lock`, stands for the component tables of that file, a
`.components.toml` file, as if they were written in its place. The path is
relative to the page file, and stays inside the source folder. An included
file holds only `[[component]]` tables, and includes no other file.

with_includes puts the included tables in place, as text, so that every
reader of a page file reads the tables in their order, and their lines,
as one text. That text is a PageText, which gives the file and line each of
its lines came from (place_of)."""
import re
import tomllib

from nxwright import NxwrightError
from nxwright.project.toml_lines import KEY_LINE, error_line, table_line
from nxwright.source.nx_files import resolve

INCLUDED_SUFFIX = ".components.toml"
INCLUDE_KEY = "include"
FOLLOW_PAGE_LOCK_KEY = "follow_page_lock"
_TABLE_HEADER = re.compile(r"\s*\[")
_COMPONENT_HEADER = re.compile(r"\s*\[\[component\]\]\s*(#.*)?$")
_INCLUDE_LINE = re.compile(r"^\s*%s\s*=" % INCLUDE_KEY, re.MULTILINE)


class PageText(str):
    """A page file's text with its includes in place. `places` gives the
    (path, line from 1) of each of its lines, and `included` the paths of
    the files it includes, in order."""
    places: tuple
    included: tuple


def with_includes(read, path: str, text: str) -> str:
    """Returns the page file `path`'s `text`, each include table replaced by
    the lines of its file, as a PageText. A text without includes, or that
    is not TOML, is returned as it is, for the page's own checks to report.
    `read(path)` returns a file of the folder. Raises NxwrightError, whose
    place is the include's line or the included file, for an include that
    cannot be read."""
    if not _INCLUDE_LINE.search(text):
        return text
    try:
        components = tomllib.loads(text).get("component")
    except tomllib.TOMLDecodeError:
        return text
    if not isinstance(components, list) or not any(
            isinstance(table, dict) and INCLUDE_KEY in table for table in components):
        return text
    lines = text.split("\n")
    headers = [number for number, line in enumerate(lines) if _TABLE_HEADER.match(line)]
    starts = [number for number in headers if _COMPONENT_HEADER.match(lines[number])]
    if len(starts) != len(components):
        raise NxwrightError("a page file with includes must start each component's table "
                            "with a [[component]] line", file=path)
    ends = dict(zip(headers, headers[1:] + [len(lines)]))
    kept, places, included, done = [], [], [], 0
    for table, start in zip(components, starts):
        if not (isinstance(table, dict) and INCLUDE_KEY in table):
            continue
        line = _include_line(lines, start, ends[start])
        included_path = _included_path(table, path, line)
        kept += lines[done:start]
        places += [(path, number + 1) for number in range(done, start)]
        included_lines = _included_lines(read, included_path, path, line)
        kept += included_lines
        places += [(included_path, number + 1) for number in range(len(included_lines))]
        included.append(included_path)
        done = ends[start]
    kept += lines[done:]
    places += [(path, number + 1) for number in range(done, len(lines))]
    expanded = PageText("\n".join(kept))
    expanded.places, expanded.included = tuple(places), tuple(included)
    return expanded


def place_of(text: str, path: str, line):
    """Returns the (path, line) that line `line`, from 1, of a page file's
    `text` came from: an included file's line for a PageText, else `path`
    and `line` as they are."""
    places = getattr(text, "places", None)
    if places and line and line <= len(places):
        return places[line - 1]
    return path, line


def included_files(text: str) -> tuple:
    """Returns the paths of the files a page file's `text` includes."""
    return getattr(text, "included", ())


def _include_line(lines: list, start: int, end: int) -> int:
    """Returns the line, from 1, of the `include` key of the table whose
    lines are `start` to `end`, or of its header."""
    for number in range(start + 1, end):
        found = KEY_LINE.match(lines[number])
        if found and found[1] == INCLUDE_KEY:
            return number + 1
    return start + 1


def _included_path(table: dict, path: str, line: int) -> str:
    """Returns the path of the file an include `table` of the page file
    `path` gives, on line `line`. Raises NxwrightError for a table with
    other keys, and for a path that is not a .components.toml file of the
    folder."""
    others = sorted(set(table) - {INCLUDE_KEY, FOLLOW_PAGE_LOCK_KEY})
    if others:
        raise NxwrightError("a table with `include` holds only `%s` besides, but this one has %s"
                            % (FOLLOW_PAGE_LOCK_KEY, ", ".join(others)), file=path, line=line)
    if not isinstance(table.get(FOLLOW_PAGE_LOCK_KEY, True), bool):
        raise NxwrightError("`%s` must be true or false" % FOLLOW_PAGE_LOCK_KEY,
                            file=path, line=line)
    if not isinstance(table[INCLUDE_KEY], str):
        raise NxwrightError("`include` must be a path in quotes", file=path, line=line)
    return resolve(path, table[INCLUDE_KEY], line, INCLUDED_SUFFIX)


def _included_lines(read, included: str, path: str, line: int) -> list:
    """Returns the lines of the included file `included`, which line `line`
    of the page file `path` includes. Raises NxwrightError for a file that
    cannot be read, is not TOML, or holds anything but component tables
    without includes."""
    try:
        text = read(included)
    except NxwrightError as error:
        if error.file is None:
            error.at_place(path, line)
        raise
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise NxwrightError(str(error), file=included, line=error_line(error)) from None
    components = data.get("component", [])
    if set(data) - {"component"} or not isinstance(components, list):
        raise NxwrightError("an included file holds only [[component]] tables", file=included)
    lines = text.split("\n")
    if len([line for line in lines if _COMPONENT_HEADER.match(line)]) != len(components):
        raise NxwrightError("an included file must start each component's table with a "
                            "[[component]] line", file=included)
    for index, table in enumerate(components):
        if isinstance(table, dict) and INCLUDE_KEY in table:
            raise NxwrightError("an included file cannot include another",
                                file=included, line=table_line(text, index) or None)
    return lines
