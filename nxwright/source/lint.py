"""Warnings about a source folder's code and files that the build accepts,
but that are likely mistakes. Each has a rule's name:
  - left-to-right, in a folder in the Editor's own language: a line the
    Editor computes otherwise than the usual order of operations, as
    `sys0=a+b*c`, which the Editor computes as `(a+b)*c`. The warning shows
    the Editor's meaning with parentheses, as `nxwright language` would
    write the line.
  - unused-constant, in nxlang: a constant of a page's own .nx file, or of
    program.nx, that no code of the folder uses. Constants of other included
    files are left alone, since a library serves many pages.
  - unused-function, in nxlang: a function of a page's own .nx file that the
    page's code never calls. The build checks such a function, then leaves it
    out of the project.
  - number-past-32-bits, in nxlang: a hex number too large for 32 bits,
    such as 0x0100000005, or a decimal one outside -2147483648 to
    2147483647, such as 4294967295. The build keeps its low 32 bits,
    0x00000005 or -1, as C does, and as a C compiler, warns. printh's,
    crcputh's, and lcd_dev's arguments are bytes, not numbers.
  - sound-file-form: a sound's file without the `hmic` chunk the Editor's
    Audio panel writes, or whose check value there does not match its
    samples (media_files.sound_file_problem), on app.toml's line naming
    the sound. The Editor itself takes such a file, but the screen's chip
    may check the value, which no screen has been seen to do yet.
    `nxwright sound` writes the chunk and its check value.
  - event-never-runs, in either language: an event of a page's .nx files
    that its component's type does not have, such as a page's `postinit`,
    on its heading line, in nxlang in an included file too. The Editor
    keeps its code, but the screen never runs it: the Editor's simulator
    never ran a page's `postinit`. A type's events are those of nxwright's
    own component defaults, not the folder's copy, which can be edited. An
    event an included file has for an object a page does not have is left
    out of that page, so it gets the next two rules instead.
  - event-left-out, in nxlang: an event of an included file whose object a
    page including it does not have, on its heading line, when another page
    including it has the object. The build leaves it out of that page
    (page_source.compile_page_files). `partial` on one of the page's lines
    including the file says that this is on purpose, and removes the
    warning. `strict` there makes the build refuse the page instead. The
    build and the compile print it too (build_warnings).
  - event-unused, in nxlang: an event of an included file whose object
    no page including it has, which is probably a typo in its heading. As
    with event-left-out, `partial` removes it, but only when every page
    including the file says it. The build and the compile print it too.
  - attribute-reads-0, in nxlang: a page's code that reads the aph, drag,
    effect, first, time, or key of one of the page's components, or the
    page's own aph, when the folder's screen is of the Basic, Enhanced, or
    Discovery series (editor_limits.reads_as_0). Those series do not have
    these attributes, so the read gives 0. A line that sets one of them
    gets no warning, because the build rejects that line.
  - page-place, in either language: a page file's x, y, w, or h of its
    page that is not the screen's place and size, on its line. The build
    gives the page the screen's instead, as the Nextion Editor compiles it.
  - mcu-name, in either language: an `mcu_name` of a page file, or
    app.toml's `mcu_namespace`, that is not valid, and an `mcu_name` that
    gives two pages, or two components of one page, the same name for MCU
    code (mcu_names.py). The warning is on the
    line that gives the key. For a component of an included file, that
    line is in the included file. The build and the compile print it too
    (build_warnings).
A file the build would refuse gets no warnings: its errors come first.

`warnings` gives the warnings of the whole folder. A code editor, which
checks one page at a time, finds them in two parts instead:
  - page_warnings, the warnings that can be found by reading one page alone:
    left-to-right, unused-function, number-past-32-bits, event-never-runs,
    attribute-reads-0, page-place, and mcu-name, for that page's code and
    its page file;
  - shared_warnings, the others. Three rules need the code of several
    pages: unused-constant, event-left-out, and event-unused. The code of
    program.nx and of the files it includes belongs to no page, so its
    left-to-right and number-past-32-bits warnings are found here too. So
    are the mcu-name warnings about app.toml, and about two pages with the
    same name.

Three rules find an error the build refuses too, which the checks show
without building, each on the line of app.toml that lists the file's
resource:
  - video-rotation, a video made for another rotation than the folder's
    screen, which the Nextion Editor refuses to compile
    (source_folder.video_rotation_problem);
  - sound-form, a sound of 22050 samples a second that a screen does not
    play, which the Nextion Editor does not convert
    (media_files.sound_form_problem);
  - picture-unreadable, a picture nxwright cannot read, found by opening
    its file without decoding its pixels (pictures.picture_problem).
"""
from dataclasses import dataclass, field
from pathlib import Path
import re
import tomllib

from nxwright import NxwrightError, listed_in_words, place_text
from nxwright.language.code_lines import STRING, command_word, minus_is_sign, split_line
from nxwright.language.editor_code import hex_written_0x, keep_editor_meaning
from nxwright.language.nxlang import BYTE_COMMANDS, editor_number, is_constant_line, token_spans
from nxwright.project.attribute_descriptions import type_has
from nxwright.project.component_defaults import nxwright_defaults
from nxwright.project.editor_limits import ATTRIBUTES_READ_AS_0, reads_as_0
from nxwright.project.media_files import VIDEO_HEAD_SIZE, sound_file_problem, sound_form_problem
from nxwright.project.object_types import TYPE_NAMES, TYPES_BY_NAME
from nxwright.project.pictures import picture_problem
from nxwright.project.screen_arithmetic import int32
from nxwright.project.toml_lines import key_line, table_key_line
from nxwright.source.nx_files import (FUNCTION_HEADING, PageFiles, event_blocks,
                                      read_event_heading, read_nx_file, read_page_files)
from nxwright.source.device_keys import screen_model, settings_from_keys
from nxwright.source.mcu_names import (MCU_NAME_KEY, MCU_NAMESPACE_KEY, mcu_namespace_problem,
                                       page_clashes, page_name_problems)
from nxwright.source.page_includes import table_key_place
from nxwright.source.page_source import (page_data, page_nx_path, page_toml_path,
                                         read_page_data, read_page_file)
from nxwright.source.source_folder import (check_picture_file, check_picture_source, code_files,
                                           is_svg_picture, line_naming, page_code_files,
                                           picture_file, picture_source_file, reads_picture,
                                           stored_picture, types_in_page_data,
                                           video_rotation_problem)
from nxwright.source.svg_pictures import prepared_svg_picture

ERROR, WARNING = "error", "warning"

# The Editor's event pane names a page's load and loadend so; their own
# names are easy to take for the events' names.
_EVENT_PANE_NAMES = {"preinit": ("Preinitialize Event", "load"),
                     "postinit": ("Postinitialize Event", "loadend")}
# A component's attribute in code, as in `t0.aph`, or with its page's name
# first, as in `page0.t0.aph`. An attribute after `b[]`, as in `b[1].aph`,
# does not match.
_ATTRIBUTE_IN_CODE = re.compile(
    r"(?<![\w.\]])([A-Za-z_]\w*)\.([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*))?")
# An operator that sets the attribute written before it, as in
# `t0.aph = 5` or `t0.aph++`.
_SETS = re.compile(r"\s*(?:\+\+|--|(?:<<|>>|[-+*/%&|^])?=(?!=))")


@dataclass(frozen=True)
class Finding:
    """A problem found in a source folder: an error the build refuses, or a
    warning. `line` counts from 1, and is 0 when the problem has no line."""
    file: str           # the file's path within the folder
    line: int
    severity: str       # ERROR or WARNING
    message: str
    rule: str = ""      # a warning's rule, such as "unused-constant"
    # An error's one sure fix, as its NxwrightError gives it, which a code
    # editor offers; not part of what the finding is.
    fix: dict = field(default=None, compare=False)

    @property
    def place(self) -> str:
        """Where the problem is, in the form that messages use (place_text):
        "pages/home.nx:3", or the file alone when the problem has no line."""
        return place_text(self.file, self.line)


def warnings(app: dict, read) -> list:
    """Returns the warning Findings of the folder whose settings are `app`
    and whose files `read(path)` returns."""
    if app["language"] == "nxlang":
        files = code_files(app, read)
        return (_unused_constants(files, read) + _unused_functions(files, read)
                + _numbers_past_32_bits(files, read) + _events_never_run(app, read)
                + _attributes_reading_0(app, read)
                + _left_out_events(app, read) + _page_places(app, read)
                + mcu_name_findings(app, read))
    return (_left_to_right(app, read) + _events_never_run(app, read) + _page_places(app, read)
            + mcu_name_findings(app, read))


def page_warnings(app: dict, read, page: str) -> list:
    """Returns the warning Findings that can be found by reading the page
    `page` alone, in the folder whose settings are `app` and whose files
    `read(path)` returns: those of its code, and of its page file. A warning
    in a file that several pages include is among the warnings of each of
    those pages.

    A code editor calls page_warnings when it checks one page. Together, and
    with such repeats removed, the warnings of every page of the folder and
    those of shared_warnings are the warnings that `warnings` returns, in
    another order."""
    if app["language"] == "nxlang":
        try:
            paths = page_code_files(page, read)
        except NxwrightError:
            paths = []      # the build reports a page whose code cannot be read
        found = _unused_functions_of_page(page, paths, read) if paths else []
        for path in paths:
            found += _numbers_past_32_bits_in_file(path, read)
        found += _attributes_reading_0_on_page(app, read, page)
    else:
        found = _left_to_right_in_file(page_nx_path(page), read)
    return (found + _events_never_run_on_page(app, read, page, nxwright_defaults())
            + _page_place_warnings(app, read, page, _screen_size(app))
            + _mcu_names_on_page(read, page))


def shared_warnings(app: dict, read) -> list:
    """Returns the warning Findings that page_warnings leaves out, in the
    folder whose settings are `app` and whose files `read(path)` returns:
    those that need the code of several pages, and those of program.nx and
    the files it includes, which belong to no page."""
    if app["language"] == "nxlang":
        files = code_files(app, read)
        found = _unused_constants(files, read)
        for path in files[None]:
            found += _numbers_past_32_bits_in_file(path, read)
        return found + _left_out_events(app, read) + _mcu_names_of_folder(app, read)
    return _left_to_right_in_file("program.nx", read) + _mcu_names_of_folder(app, read)


def _screen_size(app: dict):
    """Returns the (width, height) of the folder's pages on its screen.
    Returns None if the folder has no screen settings, or if the check
    rejects them."""
    try:
        settings = settings_from_keys(app)
    except NxwrightError:
        return None
    return settings.page_size if settings is not None else None


def _page_places(app: dict, read) -> list:
    """Returns the page-place warning Findings: each line of a page file's
    [page] table whose x, y, w, or h is not the screen's place and size.
    The build gives the page those instead, as the Nextion Editor compiles
    it (page_source.page_table_at_screen). Without the screen's settings,
    nothing is warned about, as the build then keeps the file's values."""
    size = _screen_size(app)
    return [finding for page in app["pages"]
            for finding in _page_place_warnings(app, read, page, size)]


def _page_place_warnings(app: dict, read, page: str, size) -> list:
    """Returns the page-place warning Findings of the page `page`. `size` is
    the screen's (width, height), or None (_screen_size)."""
    if size is None:
        return []
    width, height = size
    path = page_toml_path(page)
    try:
        text = read(path)
        table = page_data(text, page, app["defines"], ()).get("page")
    except (OSError, NxwrightError, tomllib.TOMLDecodeError):
        return []   # the check reports the file
    if not isinstance(table, dict):
        return []
    found = []
    for key, built in (("x", 0), ("y", 0), ("w", width), ("h", height)):
        # Any value but the screen's, even one that is no number, as the
        # build uses the screen's in its place.
        if key in table and table[key] != built:
            found.append(Finding(
                path, key_line(text, key, "page"), WARNING,
                "%s's %s is %s, but the Nextion Editor makes every page fill its screen, "
                "%d by %d at 0, 0, so the build uses %d"
                % (page, key, table[key], width, height, built), "page-place"))
    return found


def mcu_name_findings(app: dict, read) -> list:
    """Returns the mcu-name warning Findings of the folder whose settings
    are `app` and whose files `read(path)` returns. A problem in a file
    that several pages include gets one warning."""
    found = _mcu_names_of_folder(app, read)
    for page in app["pages"]:
        for finding in _mcu_names_on_page(read, page):
            if finding not in found:
                found.append(finding)
    return found


def _mcu_names_on_page(read, page: str) -> list:
    """Returns the mcu-name warning Findings that can be found by reading
    the page `page` alone (mcu_names.page_name_problems). Each is on the
    line that gives the `mcu_name`, in the page file or in the file it
    includes that has the table."""
    path = page_toml_path(page)
    try:
        text, included = read_page_file(read, page)
        data = page_data(text, page, None, included)
    except (OSError, NxwrightError, tomllib.TOMLDecodeError):
        return []   # the check reports the file
    components = data.get("component", [])
    tables = [data.get("page")] + (components if isinstance(components, list) else [])
    found = []
    for number, message in page_name_problems(tables):
        file, line = table_key_place(path, text, included, number, MCU_NAME_KEY)
        found.append(Finding(file, line or 0, WARNING, message, "mcu-name"))
    return found


def _mcu_names_of_folder(app: dict, read) -> list:
    """Returns the mcu-name warning Findings that are not about one page
    alone: app.toml's `mcu_namespace` when it is not valid, on its line, and
    each page that has the same name for MCU code as another page, on the
    line of its page file that gives its `mcu_name`."""
    found = []
    problem = (mcu_namespace_problem(app[MCU_NAMESPACE_KEY]) if MCU_NAMESPACE_KEY in app
               else None)
    if problem is not None:
        found.append(Finding("app.toml", key_line(read("app.toml"), MCU_NAMESPACE_KEY), WARNING,
                             problem, "mcu-name"))
    texts, tables = {}, {}
    for page in app["pages"]:
        try:
            texts[page] = read(page_toml_path(page))
            tables[page] = page_data(texts[page], page, None, ()).get("page")
        except (OSError, NxwrightError, tomllib.TOMLDecodeError):
            tables[page] = None     # the check reports the file
    for page, message in page_clashes(tables):
        found.append(Finding(page_toml_path(page), table_key_line(texts[page], 0, MCU_NAME_KEY),
                             WARNING, message, "mcu-name"))
    return found


def sound_warnings(app: dict, read, read_bytes) -> list:
    """Returns the sound-file-form warning Findings of the folder whose
    settings are `app`, whose files' text `read(path)` returns, and their
    bytes `read_bytes(path)`."""
    found = []
    for name in app["sounds"]:
        path = "sounds/%s.wav" % name
        try:
            problem = sound_file_problem(read_bytes(path))
        except (OSError, NxwrightError):
            continue    # the check reports a missing file
        if problem:
            found.append(Finding("app.toml", line_naming(read("app.toml"), name), WARNING,
                                 "%s: %s; the Nextion Editor's Audio panel writes the chunk with "
                                 "the samples' check value, and `nxwright sound` makes the file "
                                 "as it does" % (path, problem), "sound-file-form"))
    return found


def video_rotation_errors(app: dict, read, read_bytes) -> list:
    """Returns the video-rotation error Findings of the folder whose
    settings are `app`, whose files' text `read(path)` returns, and their
    first bytes `read_bytes(path, size)`: a video made for another rotation
    than the folder's screen (source_folder.video_rotation_problem). Only a
    video's first bytes are read, as videos can be large."""
    found = []
    for name in app["videos"]:
        path = "videos/%s.video" % name
        try:
            problem = video_rotation_problem(app, read_bytes(path, VIDEO_HEAD_SIZE))
        except OSError:
            continue    # the check reports a missing file
        if problem:
            found.append(Finding("app.toml", line_naming(read("app.toml"), name), ERROR,
                                 "%s %s" % (path, problem), "video-rotation"))
    return found


def sound_errors(app: dict, read, read_bytes) -> list:
    """Returns the sound-form error Findings of the folder whose settings
    are `app`, whose files' text `read(path)` returns, and their bytes
    `read_bytes(path)`: a sound a screen does not play, which the Nextion
    Editor does not convert (media_files.sound_form_problem)."""
    found = []
    for name in app["sounds"]:
        path = "sounds/%s.wav" % name
        try:
            problem = sound_form_problem(read_bytes(path))
        except OSError:
            continue    # the check reports a missing file
        if problem:
            found.append(Finding("app.toml", line_naming(read("app.toml"), name), ERROR,
                                 "%s %s" % (path, problem), "sound-form"))
    return found


def picture_errors(app: dict, read, read_bytes, exists, listed=None) -> list:
    """Returns the error Findings of the pictures nxwright cannot read, of
    the folder whose settings are `app`, whose files' text `read(path)`
    returns, and their bytes `read_bytes(path)`: each opened without its
    pixels decoded, to find the ones the build would refuse
    (pictures.picture_problem). An SVG picture is drawn, so that one that
    cannot be drawn is an error too (svg_pictures.py). A resized picture's source
    file is checked the same way. The function skips a picture's file if
    the picture has no file or more than one, and its source file if it has
    more than one, because the checks already report those
    (source_folder.resource_problems).
    It also skips a picture's file of a type nxwright does not decode, which
    it finds with `listed` (source_folder.kept_picture_paths). The build
    uses the screen copy of that picture as it is."""
    found = []
    for name in app["pictures"]:
        paths = []
        try:
            check_picture_file(name, exists, listed)
            path = picture_file(name, exists, listed)
            if reads_picture(Path(path).suffix):
                paths.append(path)
        except NxwrightError:
            pass    # the checks report the problem
        try:
            check_picture_source(name, exists)
            path = picture_source_file(name, exists)
            if path is not None:
                paths.append(path)
        except NxwrightError:
            pass    # the checks report the problem
        for path in paths:
            try:
                problem = picture_problem(stored_picture(path, read, read_bytes,
                                                         app["defines"])[0])
                message = "%s: %s" % (path, problem) if problem else None
            except OSError:
                continue    # the check reports a missing file
            except NxwrightError as error:
                message = str(error)    # an SVG picture's, which names its files
            if message:
                found.append(Finding("app.toml", line_naming(read("app.toml"), name), ERROR,
                                     message, "picture-unreadable"))
    return found


def svg_picture_warnings(app: dict, read, read_bytes, exists, listed=None) -> list:
    """Returns a warning Finding for each value that an SVG picture of the
    folder, or a file it shares, declares for other viewers, as in
    `--ACCENT: #ff0000`, that differs from that define's default in app.toml:
    other SVG viewers would show the picture differently from how nxwright draws
    it (svg_pictures.py). `app` is the folder's settings, read with the
    defaults, and `read(path)`, `read_bytes(path)`, `exists(path)`, and
    `listed` read the folder. A picture that cannot be drawn is left to
    picture_errors."""
    found = []
    for name in app["pictures"]:
        path = picture_file(name, exists, listed)
        if not is_svg_picture(path) or not exists(path):
            continue
        try:
            drawing = prepared_svg_picture(path, read, read_bytes, app["defines"])
        except NxwrightError:
            continue    # picture_errors reports it
        for file, define, value in dict.fromkeys(drawing.declared):
            default = app["defines"].get(define)
            # A text may be quoted in CSS, and a value of another variable
            # cannot be compared.
            shown = value.strip("\"'").lower()
            if default is not None and "var(" not in shown and shown != str(default).lower():
                found.append(Finding(
                    "app.toml", line_naming(read("app.toml"), name), WARNING,
                    "%s: %s declares --%s: %s for other SVG viewers, but the define's default "
                    "is %s, which nxwright draws" % (path, file, define, value, default),
                    "svg-declared-value"))
    return found


def _left_to_right(app: dict, read) -> list:
    found = []
    for path in [page_nx_path(page) for page in app["pages"]] + ["program.nx"]:
        found += _left_to_right_in_file(path, read)
    return found


def _left_to_right_in_file(path: str, read) -> list:
    """Returns the left-to-right warning Findings of a page's .nx file, or of
    program.nx, in a folder in strict Nextion syntax."""
    found = []
    try:
        text = read(path)
        if path == "program.nx":
            groups = [list(enumerate(text.split("\n"), start=1))]
        else:
            groups = [block.code_lines() for block in event_blocks(text, path).values()]
        for lines in groups:
            # A hex number written 0X computes the same once written 0x.
            lines = hex_written_0x(lines)
            for (number, written), (_, rewritten) in zip(lines, keep_editor_meaning(lines)):
                if rewritten != written:
                    # The code alone, without the line's comment.
                    code = split_line(rewritten, number)[1]
                    found.append(Finding(path, number, WARNING,
                                         "the Nextion Editor computes this from left to "
                                         "right, as %s" % code, "left-to-right"))
    except NxwrightError:
        pass    # the build reports what it cannot read
    return found


def _events_never_run(app: dict, read) -> list:
    """Returns the event-never-runs warning Findings: each event of a page's
    .nx files that its component's type does not have. In nxlang, they are
    the page's own file and those it includes, but for the events of
    included files whose component the page does not have, which are left
    out of it; an event in a file two pages include is warned of once."""
    found = []
    defaults = nxwright_defaults()
    for page in app["pages"]:
        for finding in _events_never_run_on_page(app, read, page, defaults):
            if finding not in found:
                found.append(finding)
    return found


def _events_never_run_on_page(app: dict, read, page: str, defaults: dict) -> list:
    """Returns the event-never-runs warning Findings of the page `page`
    (_events_never_run). `defaults` are nxwright's own component defaults."""
    path = page_nx_path(page)
    try:
        types = types_in_page_data(read_page_data(read, page, None))
        if app["language"] == "nxlang":
            homes = read_page_files(path, read(path), read).homes
            blocks = [(key, home.path, home.blocks[key]) for key, home in homes.items()
                      if home.path == path or key[0] in types]
        else:
            blocks = [(key, path, block)
                      for key, block in event_blocks(read(path), path).items()]
    except (NxwrightError, tomllib.TOMLDecodeError):
        return []   # the build reports what it cannot read
    found = []
    for (name, event), file, block in blocks:
        if name is None:
            continue    # an nxlang function, not an event
        object_type = types.get(name)
        if isinstance(object_type, str):
            object_type = TYPES_BY_NAME.get(object_type)
        # A type that is not a plain number or name is the build's to report.
        if not isinstance(object_type, int) or object_type not in defaults or \
                event in defaults[object_type].events:
            continue
        events = defaults[object_type].events
        message = "%s, of type %s, has no %s event, so the screen never runs this code; %s" % (
            name, TYPE_NAMES[object_type], event,
            "its events are %s" % listed_in_words(events) if events else "it has no events")
        pane_name, meant = _EVENT_PANE_NAMES.get(event, (None, None))
        if meant in events:
            message += ". The Nextion Editor's %s is %s" % (pane_name, meant)
        found.append(Finding(file, block.number, WARNING, message, "event-never-runs"))
    return found


def _attributes_reading_0(app: dict, read) -> list:
    """Returns the attribute-reads-0 warning Findings of the folder. A read
    in a file that several pages include gets one warning."""
    found = []
    for page in app["pages"]:
        for finding in _attributes_reading_0_on_page(app, read, page):
            if finding not in found:
                found.append(finding)
    return found


def _attributes_reading_0_on_page(app: dict, read, page: str) -> list:
    """Returns the attribute-reads-0 warning Findings of the page `page`.
    There is one for each read of an attribute that gives 0 on the folder's
    screen (editor_limits.reads_as_0), in the page's own .nx file and in
    the files that it includes. Only the page and its components are
    checked, each given by its name, as in `t0.aph` or `page0.aph`, or with
    the page's name first, as in `page0.t0.aph`. A name inside a quoted
    text is not a read. An attribute that the code sets gets no warning,
    because the build rejects the line that sets it."""
    try:
        screen = screen_model(app)
        if screen is None or screen.series not in ATTRIBUTES_READ_AS_0:
            return []
        types = types_in_page_data(read_page_data(read, page, None))
        texts = {path: read(path) for path in page_code_files(page, read)}
    except (NxwrightError, tomllib.TOMLDecodeError):
        return []   # the build reports what it cannot read
    found = []
    for path, text in texts.items():
        for number, line in enumerate(text.split("\n"), start=1):
            try:
                code = split_line(line, number)[1]
            except NxwrightError:
                continue    # the build reports a line it cannot read
            for place, part in enumerate(STRING.split(code)[::2]):
                for match in _ATTRIBUTE_IN_CODE.finditer(part):
                    first, second, third = match.groups()
                    if third is not None and first != page:
                        continue    # a component of another page
                    name, attribute = (first, second) if third is None else (second, third)
                    if place == 0 and match.start() == 0 and _SETS.match(part, match.end()):
                        continue
                    type_name = types.get(name)
                    if isinstance(type_name, int):
                        type_name = TYPE_NAMES.get(type_name)
                    if (not isinstance(type_name, str)
                            or not reads_as_0(type_name, attribute, screen.series)
                            or not type_has(type_name, attribute)):
                        continue
                    found.append(Finding(
                        path, number, WARNING, "`%s.%s` reads as 0: the %s does not have "
                        "attribute `%s`" % (name, attribute, screen.name, attribute),
                        "attribute-reads-0"))
    return found


def build_warnings(app: dict, read, folder=None) -> list:
    """Returns the warnings to print when a command builds a project from
    the folder whose settings are `app` and whose files `read(path)`
    returns. The event-left-out and event-unused warnings are printed
    because a left-out event changes what the project contains. The
    mcu-name warnings are printed because the build does not use the names
    for MCU code, so a mistake in one would otherwise go unnoticed. Each
    warning is text that gives its place and its message, such as
    "demo\\pages\\lib\\shared.nx:4: ...", and each place starts with `folder`,
    the source folder as the user gave it (place_text)."""
    findings = _left_out_events(app, read) if app["language"] == "nxlang" else []
    return ["%s: %s" % (place_text(finding.file, finding.line, folder), finding.message)
            for finding in findings + mcu_name_findings(app, read)]


@dataclass
class _IncludingPage:
    """A page that includes a file, as _left_out_events sees it."""
    name: str
    objects: frozenset      # the names of its objects
    files: PageFiles


def _left_out_events(app: dict, read) -> list:
    """Returns the event-left-out and event-unused warning Findings, on
    the heading of each event of an included file whose object a page
    including it does not have. Such an event is left out of that page
    (compile_page_files). A page whose include lines say `partial` gets no
    warning, and neither does one whose lines say `strict`, which the build
    refuses. If no page including the file has the object, which is
    probably a typo, the warning is event-unused, unless every page without
    the object says one of the words. Otherwise each page without the object
    and without the words gets event-left-out. Returns none while a page's
    files cannot be read, because that page may be the one that has the
    object."""
    try:
        pages = []
        for page in app["pages"]:
            data = read_page_data(read, page, app["defines"])
            tables = [data.get("page")] + data.get("component", [])
            pages.append(_IncludingPage(
                page, frozenset(table.get("name") for table in tables
                                if isinstance(table, dict) and isinstance(table.get("name"), str)),
                read_page_files(page_nx_path(page), read(page_nx_path(page)), read)))
    except (OSError, NxwrightError, tomllib.TOMLDecodeError):
        return []   # the check reports the file
    found, seen = [], set()
    for including in pages:
        for nx_file in including.files.files[:-1]:
            for key, block in nx_file.blocks.items():
                if key[0] is None or key[0] in including.objects or (nx_file.path, key) in seen:
                    continue
                seen.add((nx_file.path, key))
                found += _left_out_event_findings(nx_file.path, key, block.number, pages)
    return found


def _left_out_event_findings(path: str, key: tuple, line: int, pages: list) -> list:
    """Returns the Findings of the event `key` of the included file `path`,
    on its heading's `line`, whose object a page among `pages` does not
    have."""
    name, event = key
    # Every page whose files include `path`, or whose own file it is: such a
    # page keeps the events of its own file, whatever it has.
    holding = [page for page in pages if any(nx_file.path == path for nx_file in page.files.files)]
    # The pages without the object, each with its first line including
    # `path`, that no line saying `partial` or `strict` covers. The build
    # refuses a page whose line says `strict`.
    lacking = []
    for page in holding:
        if page.files.files[-1].path == path or name in page.objects:
            continue
        lines = [(nx_file.path, number, path in nx_file.partial | nx_file.strict)
                 for nx_file in [page.files.files[-1]] + page.files.files[:-1]
                 for number, included in nx_file.includes if included == path]
        if not any(marked for _, _, marked in lines):
            lacking.append((page, lines[0]))
    if not lacking:
        return []
    if not any(name in page.objects or page.files.files[-1].path == path for page in holding):
        return [Finding(path, line, WARNING,
                        "none of the pages that include this file has %s, so the event %s.%s "
                        "is left out of all of them. Check its heading for a typo"
                        % (name, name, event), "event-unused")]
    return [Finding(path, line, WARNING,
                    "%s has no %s, so this event is left out of that page. If that is on "
                    "purpose, add partial after the path on line %d of %s"
                    % (page.name, name, number, including), "event-left-out")
            for page, (including, number, _) in lacking]


def _names_used(path: str, text: str) -> list:
    """Returns (line, name, followed by "(") for each name the code of a .nx
    file uses, leaving out the names a heading or a `const` line defines."""
    used = []
    for number, line in enumerate(text.split("\n"), start=1):
        if read_event_heading(line) or FUNCTION_HEADING.fullmatch(line):
            continue
        try:
            code = split_line(line, number)[1]
        except NxwrightError:
            continue
        tokens = token_spans(code)
        start = 2 if is_constant_line(code) else 0     # `const NAME` defines NAME
        for position in range(start, len(tokens)):
            kind, name = tokens[position][:2]
            after_dot = position > 0 and tokens[position - 1][1] == "."
            if kind == "name" and not after_dot:
                calls = position + 1 < len(tokens) and tokens[position + 1][1] == "("
                used.append((number, name, calls))
    return used


def _own_definitions(path: str, text: str, constants: bool) -> list:
    """Returns (line, name) of each constant, or each function, that the .nx
    file `path` defines."""
    if constants and path == "program.nx":
        lines = list(enumerate(text.split("\n"), start=1))     # constants go anywhere there
    else:
        nx_file = read_nx_file(path, text)
        if not constants:
            return [(block.number, key[1]) for key, block in nx_file.blocks.items()
                    if key[0] is None]
        lines = nx_file.preamble
    found = []
    for number, line in lines:
        code = split_line(line, number)[1]
        tokens = token_spans(code)
        if is_constant_line(code) and len(tokens) > 1:
            found.append((number, tokens[1][1]))
    return found


def _unused_constants(files: dict, read) -> list:
    """Returns the unused-constant warning Findings of the folder whose code
    files are `files` (source_folder.code_files)."""
    every_file = list(dict.fromkeys(path for paths in files.values() for path in paths))
    used = set()
    for path in every_file:
        used.update(name for _, name, _ in _names_used(path, read(path)))
    found = []
    for path in [page_nx_path(page) for page in files if page] + ["program.nx"]:
        try:
            defined = _own_definitions(path, read(path), constants=True)
        except NxwrightError:
            continue
        found += [Finding(path, number, WARNING, "constant %s is not used" % name,
                          "unused-constant")
                  for number, name in defined if name not in used]
    return found


def _numbers_past_32_bits(files: dict, read) -> list:
    """Returns the number-past-32-bits warning Findings of the folder whose
    code files are `files` (source_folder.code_files), each file read once."""
    found = []
    for path in dict.fromkeys(path for paths in files.values() for path in paths):
        found += _numbers_past_32_bits_in_file(path, read)
    return found


def _numbers_past_32_bits_in_file(path: str, read) -> list:
    """Returns the number-past-32-bits warning Findings of the .nx file `path`."""
    try:
        lines = read(path).split("\n")
    except NxwrightError:
        return []
    found = []
    for number, line in enumerate(lines, start=1):
        try:
            code = split_line(line, number)[1]
        except NxwrightError:
            continue    # the build reports a line it cannot read
        if command_word(code) in BYTE_COMMANDS:
            continue    # its digits are bytes, not numbers
        spans = token_spans(code)
        found += [Finding(path, number, WARNING,
                          "%s does not fit in 32 bits: its low 32 bits are kept, %s"
                          % (written, editor_number(written)), "number-past-32-bits")
                  for written in (_number_past_32_bits(spans, place, code)
                                  for place in range(len(spans)))
                  if written is not None]
    return found


def _number_past_32_bits(spans: list, place: int, code: str):
    """Returns the number constant that token `place` of `spans`, a line of
    `code`'s tokens, starts, as written, when it is past 32 bits; else None.
    A hex number is past 32 bits above 0xFFFFFFFF. A decimal one is past
    them outside -2147483648 to 2147483647, its minus sign included. The
    build changes the value of a decimal number past 32 bits."""
    kind, written, _, _ = spans[place]
    if kind != "number":
        return None
    if written.startswith("0x"):
        return written if int(written, 16) > 0xFFFFFFFF else None
    # A minus right before the number is its sign, unless it follows an operand.
    if place and spans[place - 1][1] == "-" and minus_is_sign(code[:spans[place - 1][2]]):
        written = "-" + written
    return written if int(written) != int32(int(written)) else None


def _unused_functions(files: dict, read) -> list:
    """Returns the unused-function warning Findings of the folder whose code
    files are `files` (source_folder.code_files)."""
    found = []
    for page, paths in files.items():
        if page is not None:
            found += _unused_functions_of_page(page, paths, read)
    return found


def _unused_functions_of_page(page: str, paths: list, read) -> list:
    """Returns the unused-function warning Findings of the page `page`, whose
    .nx files are `paths` (source_folder.page_code_files)."""
    called = {name for path in paths for _, name, calls in _names_used(path, read(path))
              if calls}
    path = page_nx_path(page)
    try:
        defined = _own_definitions(path, read(path), constants=False)
    except NxwrightError:
        return []
    return [Finding(path, number, WARNING,
                    "function %s is never called on page %s" % (name, page),
                    "unused-function")
            for number, name in defined if name not in called]
