"""Names for MCU code. The MCU is the program at the other end of the
screen's serial line: a microcontroller's firmware, or a program that takes
its place. Code generated for the MCU gives each page and each component a
name (generate.py).

Two keys of a source folder set those names:
  - `mcu_name`, in the [page] table or a [[component]] table of a page file,
    is the page's or the component's name for MCU code. Without the key, the
    name for MCU code is the table's `name`. This module calls the result
    the exported name.
  - `mcu_namespace`, in app.toml, is the name that the generated code of the
    whole project is under. Without the key, it is DEFAULT_NAMESPACE.

Neither key is filled in from app.toml's defines. The build does not use
the keys, so a problem with one never stops it. This module finds the
problems, and lint.py reports them as warnings (rule mcu-name).
"""
import re

MCU_NAME_KEY = "mcu_name"
MCU_NAMESPACE_KEY = "mcu_namespace"
DEFAULT_NAMESPACE = "screen"

# The form of both keys' values: a name that most programming languages
# accept.
_FORM = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_FORM_RULE = "Use letters, digits, and `_`, and do not start with a digit."
# The name that MCU code uses for a page itself, beside the names of the
# page's components.
PAGE_ENTRY = "self"
# The names that nxwright's own code for the MCU has beside a project's
# namespace.
_LIBRARY_NAMES = ("mcu", "testing", "ScreenObjectId")


def page_name_problems(tables: list) -> list:
    """Returns the problems with the `mcu_name` keys of one page, as
    [(table number, message)]. `tables` is the page's tables: [page] first,
    then the components in ID order, with the tables of an included file in
    the place of their include table. A table's number is its place in
    `tables`. The problems are an `mcu_name` that is not valid, and two
    components of the page that have the same exported name. A table that
    the build rejects for its name is left out."""
    found = []
    for number, table in enumerate(tables):
        if _is_named(table) and MCU_NAME_KEY in table:
            problem = _mcu_name_problem(table[MCU_NAME_KEY])
            if problem is not None:
                found.append((number, "%s `%s` has %s" % ("page" if number == 0 else "component",
                                                          table["name"], problem)))
    of_page = " of page `%s`" % tables[0]["name"] if tables and _is_named(tables[0]) else ""
    components = [(number, table["name"], table)
                  for number, table in enumerate(tables[1:], start=1) if _is_named(table)]
    for number, name, mcu_name, other in _clashes(components):
        found.append((number, "components `%s` and `%s`%s would both be `%s` in MCU code. Change "
                              "the `mcu_name` of `%s`." % (name, other, of_page, mcu_name, name)))
    return sorted(found)


def page_clashes(page_tables: dict) -> list:
    """Returns the pages that have the same exported name as another page,
    as [(page name, message)]. `page_tables` is {page name: its [page]
    table}, in the order of app.toml's `pages`. A page whose file cannot be
    read is given without its table, as None, and has its own name as its
    exported name. A page is reported if its own `mcu_name` makes the two
    names equal."""
    pages = [(name, name, table if isinstance(table, dict) else {})
             for name, table in page_tables.items()]
    return [(name, "pages `%s` and `%s` would both be `%s` in MCU code. Change the `mcu_name` "
                   "of `%s`." % (name, other, mcu_name, name))
            for name, _, mcu_name, other in _clashes(pages)]


def mcu_namespace_problem(value):
    """Returns what is wrong with `value`, app.toml's `mcu_namespace`, as a
    message, or None when it is valid."""
    if not isinstance(value, str):
        return ("`%s` is not text. Write it in quotes, as in `%s = \"screen\"`."
                % (MCU_NAMESPACE_KEY, MCU_NAMESPACE_KEY))
    if not _FORM.fullmatch(value):
        return "`%s` is `%s`, which is not valid. %s" % (MCU_NAMESPACE_KEY, value, _FORM_RULE)
    if value in _LIBRARY_NAMES:
        return ("`%s` is `%s`, which nxwright uses for its own MCU code. Choose another name."
                % (MCU_NAMESPACE_KEY, value))
    return None


def _mcu_name_problem(value):
    """Returns what is wrong with `value`, a table's `mcu_name`, as the end
    of a message that starts with the page or the component, or None when
    it is valid."""
    if not isinstance(value, str):
        return ("an `%s` that is not text. Write it in quotes, as in `%s = \"save\"`."
                % (MCU_NAME_KEY, MCU_NAME_KEY))
    if not _FORM.fullmatch(value):
        return "the `%s` `%s`, which is not valid. %s" % (MCU_NAME_KEY, value, _FORM_RULE)
    if value == PAGE_ENTRY:
        return ("the `%s` `%s`, which MCU code uses for the page itself. Choose another name."
                % (MCU_NAME_KEY, value))
    return None


def _has_valid_mcu_name(table: dict) -> bool:
    return MCU_NAME_KEY in table and _mcu_name_problem(table[MCU_NAME_KEY]) is None


def _is_named(table) -> bool:
    """Whether `table`, an entry of a page file's parsed data, is a table
    with a `name` that is text. The build rejects any other."""
    return isinstance(table, dict) and isinstance(table.get("name"), str)


def _clashes(entries: list) -> list:
    """Returns (key, name, mcu_name, other name) for each entry of
    `entries`, [(key, name, table)], whose valid `mcu_name` is also the
    exported name of another entry, `other name`, the first such one. An
    entry without a valid `mcu_name` is never returned, because it has no
    `mcu_name` to change."""
    exported = [(name, table[MCU_NAME_KEY] if _has_valid_mcu_name(table) else name)
                for _, name, table in entries]
    found = []
    for place, (key, name, table) in enumerate(entries):
        if not _has_valid_mcu_name(table):
            continue
        others = [other for other_place, (other, other_exported) in enumerate(exported)
                  if other_place != place and other_exported == table[MCU_NAME_KEY]]
        if others:
            found.append((key, name, table[MCU_NAME_KEY], others[0]))
    return found
