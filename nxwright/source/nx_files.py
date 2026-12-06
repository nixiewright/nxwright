"""A page's .nx files: its own, and in nxlang, the files it includes; and
the folder's macros.nx, read alike (macros_source.py).

A .nx file holds blocks under headings: an event, `on <object>.<event>:`, or
in nxlang a function, `function <name>(...)`; in macros.nx, a macro,
`macro <name>:`. Their code lines are indented
by two spaces. In nxlang, the lines before the first heading are the file's
preamble: `include "<path>"` lines and constants.

Comment lines starting at the start of the line, right above a heading,
are that event's comment. The Editor keeps comments only inside code. So the
build puts them first in the event, each marked with EVENT_COMMENT_MARKER,
and extracting moves them back. A function's comment stays in the source.

A comment that a blank line parts from what follows, where a heading,
another such comment, or the file's end follows, is above no heading: one
sorting a file into sections, say. It has no event to go into, so it stays
in the source. The block after it holds it (EventBlock.detached), and the
file's end what no block follows, so that a file written again from its
blocks keeps it. A comment at the start of a line followed by more of a
block's code is refused: it may have been meant as code.

An include's path is relative to the file holding it, ends in `.nx`, and
stays inside the source folder. A page reads its own file and every file it
includes, directly or not, each once. Every event and function is defined
in exactly one of them.

An event of an included file is that event on each page that includes the
file. A page without the event's object leaves the event out
(PageFiles.without_events). The word `partial` after an include's path says
that the page does this on purpose, so that it gets no warning for it
(lint.py). The word `strict` instead makes a missing object an error. A
page whose object does not have the event is refused, as when the page's
own file has such an event (page_source.compile_page_files).

Code added at the end of a .nx file comes after one blank line
(with_code_added).
"""
from dataclasses import dataclass, field, replace
import posixpath
import re

from nxwright import NxwrightError
from nxwright.language.code_lines import split_line

CODE_INDENT = "  "
# How the build writes an event comment's `//` inside the event, so that
# extracting can tell the comment from the code's own comments.
EVENT_COMMENT_MARKER = "// ###"
# An object's name that a heading writes without quotes. A heading puts any
# other name in double quotes, such as `"b 0"`. The Nextion Editor allows
# names like `b 0` too. A quoted name has no escapes, because it cannot
# contain a double quote or a control character. The Editor refuses a
# double quote in a name. A heading is one line of text, so it cannot
# contain a control character. page_source.py refuses both characters.
_PLAIN_OBJECT_NAME = re.compile(r"[A-Za-z0-9_]+")
# An event's label, such as `on save.up` or `on "b 0".up`. The groups are
# the plain name, the quoted name, and the event.
_EVENT_LABEL = re.compile(r'on (?:([A-Za-z0-9_]+)|"([^"\x00-\x1f]*)")\.([a-z]+)')
# The heading of a function in nxlang; nxlang.py reads the rest of the line.
FUNCTION_HEADING = re.compile(r"function\s+([A-Za-z_][A-Za-z0-9_]*)\b.*")
# The heading of a macro, in macros.nx; macros_source.py checks the name.
MACRO_HEADING = re.compile(r"macro (.+):")
# The code of an include line, which gives the path as written, then
# `partial` or `strict` when the line says it.
INCLUDE = re.compile(r'include\s+"([^"]*)"(?:\s+(partial|strict))?')


@dataclass(frozen=True)
class EventLabel:
    """An event's heading or label, as read from a line: the object's name
    without quotes, the event, and the columns where the name starts and
    ends in the line, not counting the quotes."""
    name: str
    event: str
    name_start: int
    name_end: int


def event_label(name: str, event: str) -> str:
    """Returns the label of the event `event` of the object `name`, as
    messages and the outline show it: `on save.up`, or `on "b 0".up` for a
    name with characters other than letters, digits, and underscores."""
    return "on %s.%s" % (name if _PLAIN_OBJECT_NAME.fullmatch(name) else '"%s"' % name, event)


def event_heading(name: str, event: str) -> str:
    """Returns the heading of the event `event` of the object `name` in a
    .nx file: the event's label followed by a colon, such as `on save.up:`."""
    return event_label(name, event) + ":"


def read_event_heading(line: str):
    """Returns the EventLabel of a heading line, such as `on save.up:` or
    `on "b 0".up:`, or None for any other line. A plain name in quotes reads
    the same as without them: `on "save".up:` is `on save.up:`."""
    return read_event_label(line[:-1]) if line.endswith(":") else None


def read_event_label(text: str):
    """Returns the EventLabel of an event's label, such as `on save.up` or
    `on "b 0".up`, or None for any other text."""
    found = _EVENT_LABEL.fullmatch(text)
    if found is None:
        return None
    group = 1 if found[1] is not None else 2
    return EventLabel(found[group], found[3], found.start(group), found.end(group))


@dataclass
class EventBlock:
    """One event's part of a .nx file, or a function's: the lines after its
    heading, up to the next heading, and the comment above it. `detached`
    holds the comment above no heading before that, with the blank lines
    among and after it, as written."""
    lines: list = field(default_factory=list)   # (line number, text), blank lines included
    heading: str = ""
    number: int = 0                             # the heading's line number
    comment: list = field(default_factory=list) # (line number, text) of the comment above it
    detached: list = field(default_factory=list)

    def marked_comment(self) -> list:
        """Returns the comment's lines as the build puts them in the event:
        `// Save` becomes `// ### Save`, without the spaces and tabs ending it,
        as the build drops them from every code line."""
        return [(EVENT_COMMENT_MARKER + text[2:]).rstrip(" \t") for _, text in self.comment]

    def code_lines(self) -> list:
        """Returns (line number, code without the indentation) for each non-blank line."""
        return [(number, text[len(CODE_INDENT):]) for number, text in self.lines if text.strip()]

    def text(self, heading: str = None) -> str:
        """Returns the block as written, under `heading` (else its own),
        without trailing blank lines."""
        lines = [text for _, text in self.lines]
        while lines and not lines[-1].strip():
            lines.pop()
        above = [text for _, text in self.detached + self.comment]
        return "\n".join(above + [heading or self.heading] + lines) + "\n"


def event_blocks(text: str, file_name: str, preamble: list = None, end: list = None) -> dict:
    """Returns {(object name, event): EventBlock} for a .nx file, in file
    order. With a `preamble` list, the file is in nxlang: the lines before the
    first heading are added to the list instead of being refused, and its
    functions are blocks keyed (None, name). The comment at the file's end,
    above no heading, is added to `end`, if given: what writes the file
    again from its blocks needs it."""
    def heading_of(line: str):
        event = read_event_heading(line)
        if event:
            # Errors give the event as `save.up`: its label without "on ".
            return (event.name, event.event), "event", event_label(event.name, event.event)[3:]
        function = FUNCTION_HEADING.fullmatch(line) if preamble is not None else None
        if function:
            return (None, function[1]), "function", function[1]
        return None
    return _blocks(text, file_name, heading_of, "an `on <name>.<event>:` heading", preamble,
                   end)


def macro_blocks(text: str, file_name: str, end: list = None) -> dict:
    """Returns {macro name: EventBlock} for macros.nx, in file order; `end`,
    as event_blocks says."""
    def heading_of(line: str):
        macro = MACRO_HEADING.fullmatch(line)
        return (macro[1], "macro", macro[1]) if macro else None
    return _blocks(text, file_name, heading_of, "a `macro <name>:` heading", None, end)


def _blocks(text: str, file_name: str, heading_of, heading: str, preamble: list,
            end: list) -> dict:
    """Returns {key: EventBlock} for a file of blocks under headings, in file
    order. `heading_of(line)` returns (the block's key, its kind, its name
    in errors) for a heading line, else None. The kind is "event",
    "function", or "macro". `heading` names the file's headings, in
    errors. `preamble` and `end`, as event_blocks says."""
    blocks, current, what = {}, None, None
    # The comment lines since the last other line, and before them, the
    # comment above no heading that waits for what follows.
    comment, detached = [], []
    for number, line in enumerate(text.split("\n"), start=1):
        found = heading_of(line)
        if found:
            key, kind, name = found
            if key in blocks:
                raise NxwrightError("%s `%s` is already defined" % (kind, name), file=file_name,
                                    line=number)
            # The block, as the error about a misplaced comment gives it.
            what = "%s `%s`" % (kind, name)
            current = blocks[key] = EventBlock(heading=line, number=number, comment=list(comment),
                                               detached=list(detached))
            comment.clear()
            detached.clear()
        elif line.startswith("//"):
            comment.append((number, line))
        elif current is None and preamble is not None:
            # Before the first heading of a file in nxlang, every line is the
            # preamble's, the comments among them.
            preamble.extend(comment + [(number, line)])
            comment.clear()
        elif not line.strip():
            if comment or detached:
                detached.extend(comment + [(number, line)])
                comment.clear()
            elif current is not None:
                current.lines.append((number, line))
        elif current is not None and line.startswith(CODE_INDENT):
            if comment or detached:
                raise NxwrightError("this comment is not indented, but it is inside the code of "
                                    "%s. Indent it, or move it right above a heading."
                                    % what, file=file_name, line=(detached or comment)[0][0])
            current.lines.append((number, line))
        else:
            raise NxwrightError("expected %s, or code indented by two spaces" % heading,
                                file=file_name, line=number)
    if preamble is not None and current is None:
        preamble.extend(comment)
    elif end is not None:
        end.extend(detached + comment)
    return blocks


def with_end(blocks_text: str, end: list) -> str:
    """Returns the text of a .nx file's blocks, `blocks_text`, followed by
    the comment at its end (event_blocks), after one blank line."""
    lines = [text for _, text in end]
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return blocks_text
    return (blocks_text + "\n" if blocks_text else "") + "\n".join(lines) + "\n"


@dataclass
class NxFile:
    """One .nx file in nxlang."""
    path: str           # relative to the source folder, with "/"
    preamble: list      # (line number, text) before the first heading, include lines left out
    blocks: dict        # {key: EventBlock}, in file order
    includes: list      # [(line number, path)] of the files it includes, as source folder paths
    # The paths among `includes` whose line says `partial`, and `strict`.
    partial: frozenset = frozenset()
    strict: frozenset = frozenset()


@dataclass
class PageFiles:
    """A page's .nx files: its own, and those it includes."""
    files: list         # [NxFile], each file after the files it includes
    homes: dict         # {key: the NxFile defining that event or function}

    def preambles(self) -> list:
        """Returns [(path, preamble)] of each file, in the order of `files`."""
        return [(nx_file.path, nx_file.preamble) for nx_file in self.files]

    def without_events(self, object_names: frozenset) -> "PageFiles":
        """Returns these files without the events of the included files whose
        objects are not among `object_names`, the names of the page's objects.
        The page's own file, the last of `files`, keeps all of its events, so
        that the build reports one for an object the page does not have."""
        own = self.files[-1]
        files = [nx_file if nx_file is own else replace(nx_file, blocks={
            key: block for key, block in nx_file.blocks.items()
            if key[0] is None or key[0] in object_names}) for nx_file in self.files]
        homes = {key: home for key, home in self.homes.items()
                 if home is own or key[0] is None or key[0] in object_names}
        return PageFiles(files, homes)


@dataclass(frozen=True)
class IncludeLine:
    """An `include` line of a .nx file."""
    path: str           # as written
    word: str           # `partial` or `strict` when the line says it, else None


def read_include_line(text: str):
    """Returns the IncludeLine of an `include` line, or None for another line."""
    match = INCLUDE.fullmatch(split_line(text, 0)[1])
    return IncludeLine(match[1], match[2]) if match else None


def read_nx_file(path: str, text: str) -> NxFile:
    """Returns a .nx file in nxlang, read into its blocks, its includes, and
    its preamble without them.

    Raises NxwrightError for a line starting with `include` that is not
    `include "<path>"`, `include "<path>" partial`, or `include "<path>"
    strict`, and for what event_blocks and resolve refuse.
    """
    preamble = []
    blocks = event_blocks(text, path, preamble)
    kept, includes, words = [], [], {"partial": set(), "strict": set()}
    for number, line in preamble:
        code = split_line(line, number)[1]
        match = INCLUDE.fullmatch(code)
        if match:
            included = resolve(path, match[1], number)
            includes.append((number, included))
            if match[2]:
                words[match[2]].add(included)
        elif code.startswith("include"):
            raise NxwrightError('invalid include. Use `include "<path>.nx"`, `include '
                                '"<path>.nx" partial`, or `include "<path>.nx" strict`.',
                                file=path, line=number)
        else:
            kept.append((number, line))
    return NxFile(path, kept, blocks, includes, frozenset(words["partial"]),
                  frozenset(words["strict"]))


def resolve(including: str, written: str, number: int, suffix: str = ".nx") -> str:
    """Returns the source folder path of an include written in file `including`.

    Raises NxwrightError unless it is a relative path with "/", ending in
    `suffix`, that stays inside the source folder.
    """
    if not written.endswith(suffix):
        raise NxwrightError("included files must use the `%s` extension" % suffix,
                            file=including, line=number)
    if "\\" in written:
        raise NxwrightError("`%s` must use `/`, not `\\`" % written, file=including, line=number)
    if written.startswith("/") or ":" in written:
        raise NxwrightError("`%s` must be a relative path" % written, file=including,
                            line=number)
    path = posixpath.normpath(posixpath.join(posixpath.dirname(including), written))
    if path == ".." or path.startswith("../"):
        raise NxwrightError("`%s` is outside the source folder" % written, file=including,
                            line=number)
    return path


def read_page_files(page_path: str, page_text: str, read) -> PageFiles:
    """Reads a page's own .nx file and every file it includes. `read(path)`
    returns a file's text, raising NxwrightError when it is missing.

    Raises NxwrightError when two of the files define one event or function.
    """
    files, homes, seen = [], {}, set()

    def visit(nx_file: NxFile):
        seen.add(nx_file.path)
        for number, path in nx_file.includes:
            if path not in seen:
                try:
                    text = read(path)
                except NxwrightError as error:
                    raise NxwrightError(str(error), file=nx_file.path, line=number) from None
                visit(read_nx_file(path, text))
        files.append(nx_file)
        for key in nx_file.blocks:
            if key in homes:
                what = ("function `%s`" % key[1] if key[0] is None
                        else "event `%s`" % event_label(*key)[3:])
                raise NxwrightError("%s is already defined in %s" % (what, homes[key].path),
                                    file=nx_file.path, line=nx_file.blocks[key].number)
            homes[key] = nx_file
    visit(read_nx_file(page_path, page_text))
    return PageFiles(files, homes)


def blank_lines_dropped(where: str, count: int) -> str:
    """Returns the warning that extracting dropped `count` blank lines, of
    only spaces and tabs or of nothing, from the code that `where` names. The
    Nextion Editor 1.68.2 compiled such lines to nothing."""
    if count == 1:
        return "%s: 1 blank line was dropped, since it has no effect" % where
    return "%s: %d blank lines were dropped, since they have no effect" % (where, count)


def with_code_added(text: str, code: str) -> str:
    """Returns the text of a .nx file, `text`, with `code` added at its end,
    after one blank line, whatever blank lines the file ends with. A file
    with no code, empty or of blank lines only, becomes `code` alone."""
    return text.rstrip("\n") + "\n\n" + code if text.strip() else code
