"""A page file's includes. An include table is a `[[component]]` table whose
keys are `include = "<path>"` and, optionally, `follow_page_lock`. It stands
for the component tables of the `.components.toml` file at that path, as if
they were written in its place. The path is relative to the page file, and
must stay inside the source folder. An included file can have only
`[[component]]` tables, and cannot include another file.

read_included reads the files that a page file includes. Functions that read
a page's tables are passed those files along with the page file's text.
with_included_tables then replaces each include table in the page file's
parsed data with the tables of its file. table_place returns the file and
the line of one of the page's tables, which is where an error about that
table is reported. table_key_place returns the line of one of the table's
keys instead."""
from dataclasses import dataclass
import tomllib

from nxwright import NxwrightError
from nxwright.project.toml_lines import error_line, table_key_line, table_line
from nxwright.source.nx_files import resolve

INCLUDED_SUFFIX = ".components.toml"
INCLUDE_KEY = "include"
FOLLOW_PAGE_LOCK_KEY = "follow_page_lock"


@dataclass(frozen=True)
class IncludedFile:
    """The path and the text of a file that a page file includes."""
    path: str   # within the source folder
    text: str


def read_included(read, path: str, text: str) -> tuple:
    """Returns an IncludedFile for each include table of the page file
    `path`, whose text is `text`, in the tables' order. `read(path)` returns
    the text of a file of the folder. If `text` is not TOML, returns an
    empty tuple, because the functions that parse the page file report that
    error.

    Raises NxwrightError for an include table with a key other than
    `include` and `follow_page_lock`, and for an included file that cannot
    be read, is not TOML, contains anything other than component tables, or
    includes another file. An error about an include table, or about a file
    that cannot be read, is placed at the include's line in the page file.
    An error inside an included file is placed in that file."""
    # Most page files include nothing, and the build reads each page file
    # several times, so a text that cannot have an include table is not
    # parsed here. A text can have one only if it contains the word
    # `include`, or a backslash, because a quoted key can spell `include`
    # with an escape, as in "incl\u0075de".
    if INCLUDE_KEY not in text and "\\" not in text:
        return ()
    try:
        components = tomllib.loads(text).get("component")
    except tomllib.TOMLDecodeError:
        return ()
    if not isinstance(components, list):
        return ()
    included = []
    # A component's table is numbered from 1, after [page] (table_place).
    for number, table in enumerate(components, start=1):
        if not _is_include(table):
            continue
        try:
            included_path = _included_path(table, path)
            included.append(IncludedFile(included_path, _included_text(read, included_path)))
        except NxwrightError as error:
            # An error about the include table itself arrives without a
            # line. The line is looked up only now, because the search reads
            # the whole text, and a valid include never needs it.
            if error.file in (None, path):
                error.at_place(path, table_key_line(text, number, INCLUDE_KEY) or None)
            raise
    return tuple(included)


def with_included_tables(data: dict, included: tuple) -> dict:
    """Returns the parsed page file `data` with each include table of its
    `component` list replaced by the component tables of its file.
    `included` is what read_included returned for the page file. A caller
    that reads the page file without the files it includes passes an empty
    `included`, and each include table then stays as it is."""
    components = data.get("component")
    if not included or not isinstance(components, list):
        return data
    files, tables = iter(included), []
    for table in components:
        file = next(files, None) if _is_include(table) else None
        tables += [table] if file is None else _component_tables(file)
    return dict(data, component=tables)


def table_place(path: str, text: str, included: tuple, table: int) -> tuple:
    """Returns the (file, line) of the header of one of a page's tables.
    `path` is the page file, `text` is its text, and `included` is the files
    it includes (read_included). `table` is the table's number among the
    page's tables: 0 for [page], then the components in ID order, with the
    components of an included file in the place of its include table. The
    line counts from 1. It is None for a table that is in none of these
    files, such as a generated variable's table."""
    file, file_text, number = _table_in_its_file(path, text, included, table)
    return file, (table_line(file_text, number) or None) if number is not None else None


def table_key_place(path: str, text: str, included: tuple, table: int, key: str) -> tuple:
    """Returns the (file, line) where one of a page's tables gives `key`.
    `path`, `text`, `included`, and `table` are the same as for table_place.
    If the table does not give the key, the line is the table's header. The
    line is None for a table that is in none of the page's files."""
    file, file_text, number = _table_in_its_file(path, text, included, table)
    return file, (table_key_line(file_text, number, key) or None) if number is not None else None


def _table_in_its_file(path: str, text: str, included: tuple, table: int) -> tuple:
    """Returns (file, the file's text, the table's number in that file) for
    one of a page's tables, with the arguments of table_place. The number
    counts the file's own table headers from 0 (toml_lines.table_line). For
    a table that is in none of the page's files, the file is the page file
    and the number is None."""
    if not included or table == 0:
        return path, text, table
    files, first = iter(included), 1
    # `own` is the number of `component` in the page file. `first` is the
    # number, among the page's tables, of the first table that `component`
    # stands for.
    for own, component in enumerate(tomllib.loads(text).get("component", []), start=1):
        file = next(files, None) if _is_include(component) else None
        count = 1 if file is None else len(_component_tables(file))
        if table < first + count:
            if file is None:
                return path, text, own
            return file.path, file.text, table - first
        first += count
    return path, text, None


def _is_include(table) -> bool:
    """Whether `table`, an entry of a page file's parsed `component` list, is an
    include table."""
    return isinstance(table, dict) and INCLUDE_KEY in table


def _component_tables(file: IncludedFile) -> list:
    """Returns the component tables of an included file, parsed. Each call
    parses the text again, so that no caller shares the tables of another."""
    return tomllib.loads(file.text).get("component", [])


def _included_path(table: dict, path: str) -> str:
    """Returns the path of the file that an include `table` of the page file
    `path` gives. Raises NxwrightError, without a line, for a table with a
    key other than `include` and `follow_page_lock`, and for a path that is
    not a .components.toml file of the folder."""
    others = sorted(set(table) - {INCLUDE_KEY, FOLLOW_PAGE_LOCK_KEY})
    if others:
        raise NxwrightError("an include table can have only the keys `%s` and `%s`, but this "
                            "one also has %s" % (INCLUDE_KEY, FOLLOW_PAGE_LOCK_KEY, ", ".join(
                                "`%s`" % key for key in others)))
    if not isinstance(table.get(FOLLOW_PAGE_LOCK_KEY, True), bool):
        raise NxwrightError("`%s` must be true or false" % FOLLOW_PAGE_LOCK_KEY)
    if not isinstance(table[INCLUDE_KEY], str):
        raise NxwrightError("`include` must be a path in quotes")
    return resolve(path, table[INCLUDE_KEY], None, INCLUDED_SUFFIX)


def _included_text(read, included: str) -> str:
    """Returns the text of the included file `included`. Raises
    NxwrightError for a file that cannot be read, is not TOML, contains
    anything other than component tables, or includes another file. The
    error for a file that cannot be read has no place, and the others have
    the included file as their place."""
    text = read(included)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise NxwrightError(str(error), file=included, line=error_line(error)) from None
    components = data.get("component", [])
    if set(data) - {"component"} or not isinstance(components, list):
        raise NxwrightError("an included file can have only `[[component]]` tables",
                            file=included)
    for index, table in enumerate(components):
        if _is_include(table):
            raise NxwrightError("an included file cannot include another",
                                file=included, line=table_line(text, index) or None)
    return text
