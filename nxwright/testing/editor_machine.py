"""Running Editor code on a PC, as the screen would, for testing a screen's code.

EditorMachine interprets this part of the Editor's language: assignments, if,
while, for, return, goto and labels, click, call, page, vis, prints and
printh, the SD card's commands, file streams, a data record's methods, a
waveform's add and cle, the CRC commands crcrest, crcputs, crcputh, and
crcputu (modbus_crc.py), and the text commands covx (and its older form cov),
substr, spstr, strlen, and btlen. Values live in a dictionary, keyed by name
as the code writes them ("t0.txt", "n0.val", "sys0"). Commands that reach
outside the page, such as page and prints, are recorded in it under names of
their own, listed in EditorMachine's documentation.

It runs an event as the screen does, as lines with jumps (_flattened): an if,
a while, or a for tests and jumps, and a goto jumps to a label anywhere in
its event, into a block too, as the Editor's simulator showed. A return ends
its event, and only its own: a clicked event's ends that event alone, and a
macro's, which `call` runs, the macro alone. An event, a clicked event, and a
called macro each nest one level within what runs them, and the tenth level
stops the run, as it stopped the Editor's simulator (MOST_LEVELS).

It refuses what the Editor refuses, so code that runs here is code the Editor
accepts: parentheses in arithmetic, arithmetic in a condition, a condition
mixing && and ||, joining a number to text, and a goto whose label its event
lacks, or a label twice in one event. Refused code, and code nxwright does
not model, stop the run with RefusedCode. A line it cannot read stops it
with UnreadableLine.
"""
from collections import ChainMap
import functools
import itertools
import re

from nxwright import NxwrightError
from nxwright.drawing.text_pictures import path_lines
from nxwright.language.code_checks import (COMMAND_PARAMETERS, DATA_RECORD_ARGUMENTS,
                                           FILE_BROWSER_ARGUMENTS, FILE_STREAM_ARGUMENTS,
                                           INVALID_COMMAND, INVALID_VARIABLES, LACKED_INSTRUCTION,
                                           LACKED_VARIABLE, PICTURE_ARGUMENTS, SCREEN_ARRAY,
                                           SCREEN_ESCAPES, XSTR_FONT_ARGUMENT, first_word_refusal,
                                           series_lacks)
from nxwright.language.code_lines import (ASSIGNMENT, LABEL, NUMBER, OPERAND, chain_parts,
                                          command_arguments, first_word, goto_label,
                                          holds_own_attribute, split_line)
from nxwright.language.resource_names import ANIMATION, FONT, NOUNS, PICTURE, SOUND, VIDEO
from nxwright.project.attribute_descriptions import code_cannot_change, describe, type_has
from nxwright.project.device_settings import DEFAULT_ENCODING, TextCodec
from nxwright.project.editor_language import (EDITOR_COLOURS, GPIO_VARIABLES,
                                              NO_COMMAND_WHEN_ALONE)
from nxwright.project.editor_limits import code_cannot_change_on_series, screen_holds
from nxwright.project.object_types import TYPE_NAMES, TYPES_BY_NAME
from nxwright.project.screen_arithmetic import divide_toward_zero, int32
from nxwright.project.zi_font import counted_characters
from nxwright.source.page_source import reference_kind
from nxwright.testing.card_files import (DATA_FILES_HELD, DATA_RECORDS_GIVEN_A_PATH,
                                         DATA_RECORDS_SHUT_OUT, PLAYED_FILES_HELD,
                                         component_attributes, data_file_at,
                                         data_record_values, file_holder, file_player,
                                         given_a_path, hold_file, is_shut_out, let_go_of_files, let_in,
                                         open_data_record, opening_refusal, opens_no_file,
                                         read_card_file, shut_out, why_not_made,
                                         write_card_file)
from nxwright.testing.file_packets import check_of
from nxwright.testing.gpio_pins import PIN_NAMES
from nxwright.testing.list_working import (COMBO_BOX_CHOICES, FILE_BROWSER_LISTINGS, UNSETTLED,
                                           ListWorking)
from nxwright.testing.modbus_crc import CRC_OFF, crc_after, crc_start
from nxwright.testing.pinyin_table import pinyin_table_of
from nxwright.testing.recording import Place, TrackedValues
from nxwright.testing import ram_files
from nxwright.testing.sd_cards import CARDS, INVALID_FILE_OPERATION, CardRefusal, card_of
from nxwright.testing.serial_buffer import (BUFFER_BYTE, buffer_read, copied_into_number,
                                            copied_into_text, deleted)
from nxwright.testing.serial_line import ADDRESSES
from nxwright.testing.simulation_log import value_bytes

# The EEPROM's size in bytes, on the models that have one.
EEPROM_SIZE = 1024
# The return code the screen gives `newfile` of a size that is no number,
# and `covx` to hex of an odd length: an invalid variable operation, as the
# Editor's simulator answered.
_INVALID_VARIABLE_OPERATION = 0x1B
# The other return codes of a refused line, as the Editor's simulator
# answered them (the vendor's instruction set, section 7).
_INVALID_PICTURE, _INVALID_FONT, _INVALID_WAVEFORM = 0x04, 0x05, 0x12
_FAILED_ASSIGNMENT, _FAILED_EEPROM_ACCESS = 0x1C, 0x1D
# An invalid variable: a name, or an attribute of a component, the screen
# does not have.
_INVALID_VARIABLE = 0x1A
_INVALID_PARAMETER_COUNT, _INVALID_ESCAPE = 0x1E, 0x20
# The kinds of value a `txt` and a `val` take, of any component: the Editor's
# compile refused another kind, and its simulator answered a typed one 0x1C.
# It answered event code giving a text a number 0x1C too, changing nothing:
# the 0 read from an attribute the screen does not hold (_unheld). A `val`
# given a text in event code is taken to be refused alike. Other attributes'
# kinds are not checked.
_ATTRIBUTE_KINDS = {"txt": str, "val": int}
# The resources whose number a store must name in the project, else the
# screen refuses it (_check_resource).
_CHECKED_RESOURCES = (PICTURE, FONT, ANIMATION, VIDEO, SOUND)
# `cle`'s channel standing for every channel.
_EVERY_CHANNEL = 255
# The most bytes `addt` takes at once, as the Nextion Editor's simulator took.
_MOST_ADDT_BYTES = 1024
# The system variables that save a power-on default, each with the current
# value it sets too, as the vendor's instruction set says: dims=32 sets the
# backlight to 32% at once, as dim=32 does, and bauds sets baud. The
# Editor's simulator set dim so, and kept dims into its next start. It keeps
# baud at 9600 whatever code sets, so it cannot show what bauds does: that
# rests on the vendor's instruction set alone. The machine keeps no power-on
# default from one run to the next.
_CURRENT_OF_SAVED = {"dims": "dim", "bauds": "baud"}

# The screen's two pinyin commands, which the machine runs from a pinyin
# table (_pinyin), and only records without one.
PINYIN_COMMANDS = ("pa_q", "pa_txt")
# The commands of the instruction set the machine only records, under
# "other commands": they act on hardware or data the machine does not model.
RECORDED_ONLY = {"touch_j", "com_stop", "com_star", "code_c", "play", "beep", "setlayer",
                 # Undocumented.
                 "lcd_dev", "getpassw", "lcd_refx", "lhmi_cle", "showqq", "getv", "init",
                 "setbaudz", "pa_q", "whmi_cle", "fstr", "nstr", "rfpt", "strsize", "wfpt",
                 "pa_txt", "timerset", "zstr", "comok", "draw3d", "qrcode", "draw_h", "setbrush",
                 "sets", "i", "cfguart", "cuts", "gets", "meup", "xnum", "beepset", "piccolor"}
# What a typed instruction using a command or a system variable the screen's
# series lacks answers, by the kind of word (series_lacks), as the Editor's
# simulator answered: an invalid instruction, or an invalid variable.
_LACKED_ANSWERS = {LACKED_INSTRUCTION: 0x00, LACKED_VARIABLE: 0x1A}
# What a typed instruction whose first word is no command answers, by the
# words the Editor's compile refuses it with (first_word_refusal), as the
# Editor's simulator answered `zork 1`, and `CLS 1` and `movelayer 1`.
_NO_COMMAND_ANSWERS = {INVALID_COMMAND: 0x00, INVALID_VARIABLES: 0x1A}

# The file commands the screen ignores on a path that is neither on an SD
# card nor in ram/, such as `x.bin`. The Nextion Editor's simulator
# answered each with 0x06.
_IGNORED_ON_NO_CARD = ("newfile", "delfile", "refile", "newdir", "deldir")
# Why the screen ignored a file command on a path of that kind, worded for
# the log of nxwright's simulator.
NOT_ON_A_CARD = "the path does not start with sd0/, sd1/, or ram/"
# The file commands the screen ignores on a file that a data record, a
# sound, or a video keeps (_kept_reason). The Nextion Editor's simulator
# answered each with 0x06. `rdfile` is not in the list, because _rdfile
# makes the same check itself.
_IGNORED_ON_A_KEPT_FILE = ("newfile", "delfile", "refile")
# Why the screen ignored a file command on a file that a data record
# keeps, worded for the log of nxwright's simulator.
KEPT_BY_A_DATA_RECORD = "a data record keeps the file open"

# The start of the values holding each file stream's open file, such as
# "open file fs0". An app may have several streams, named as it likes.
OPEN_FILE = "open file "
# The names under which the machine records what reaches outside the page
# (EditorMachine), and the starts of those it keeps per component or file
# stream: "vis <name>", "touch <name>", and OPEN_FILE.
RECORDS = frozenset({"page opened", "sent", "replies", "eeprom", "eeprom accesses", "gpio",
                     "rand range", "reset", "other commands", "painted", "waveform",
                     "existing", "file contents", "file errors", "file commands",
                     "serial buffer", "component errors", "refusals", DATA_FILES_HELD,
                     DATA_RECORDS_SHUT_OUT, DATA_RECORDS_GIVEN_A_PATH, PLAYED_FILES_HELD,
                     FILE_BROWSER_LISTINGS,
                     COMBO_BOX_CHOICES, UNSETTLED})
# A data record's attributes whose setting by code works out its table's values.
_TABLE_ATTRIBUTES = ("format", "hig", "gdw", "gdh")
RECORD_STARTS = ("vis ", "touch ", OPEN_FILE)

_COMPARISON = re.compile(r"^(%s)(==|!=|<=|>=|<|>)(%s)$" % (OPERAND, OPERAND))
# A name alone, not dotted nor indexed: a component's or a variable's.
_PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# A text subtraction written out, t0.txt=t0.txt-3: the text, then the count.
_TEXT_SUBTRACTION = re.compile(r"^(%s)-(.+)$" % OPERAND)
# A method call, alone on its line or among a value's operands: its
# component, the name called, and the arguments between its parentheses.
_METHOD_CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\((.*)\)")
# A line that is only a component's attribute, such as `fs0.close`.
_ATTRIBUTE_ALONE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)")
# The start of a `for`, up to the parentheses of its first method call.
# When a start contains a method call, the Nextion Editor compiles the
# start only up to those parentheses: `sys0=fs0.close` for
# `sys0=fs0.close()`, and `sys0=fs0.open` for `sys0=fs0.open(t0.txt)+1`. So
# the screen reads the method as an attribute, and does not call it. In the
# Nextion Editor's simulator, `for(sys0=fs0.close();sys0<0;sys0++)` left the
# file open, and gave `sys0` 101, the value that `close` has as an attribute.
_FOR_S_START_UP_TO_A_CALL = re.compile(
    r'((?:"(?:\\.|[^"\\])*"|[^("])*?(?:[A-Za-z_][A-Za-z0-9_]*\.)+[A-Za-z_][A-Za-z0-9_]*)\(')
# How many arguments each method takes, for each type of component that has
# methods.
_METHOD_ARGUMENTS = {
    "file-stream": FILE_STREAM_ARGUMENTS, "file-browser": FILE_BROWSER_ARGUMENTS,
    "data-record": {method: len(kinds) for method, kinds in DATA_RECORD_ARGUMENTS.items()}}
# A loop still running after this many turns, or a goto that jumped back as
# many times in one run of its event, is taken to never end.
_MOST_TURNS = 10000
# How deep events, clicked events, and called macros nest, counted together.
# One more stopped the Editor's simulator: "Endless loop was detected, please
# check your code!" (probed with the Editor 1.68.2). An instruction from the
# serial line is no level of its own.
MOST_LEVELS = 9


class UnknownComponentId(Exception):
    """Raised for an instruction from the serial line naming a component by
    an ID that no object of the page has, which the screen answers with
    0x02, an invalid component ID."""


class ScreenRefusal(Exception):
    """Raised for a line the running screen refuses, which it answers with
    `code`: a picture, a font, a waveform, or an EEPROM address the line
    meets as it runs. The line changes nothing, and what runs it goes on
    (EditorMachine._run_simple)."""

    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code = code


class RefusedCode(NxwrightError):
    """Raised for code that stops a run. It is code the Nextion Editor
    refuses, such as a goto whose label its event lacks, or code nxwright
    does not model, such as a covx form other than 0, 1, and 2. It is no
    AssertionError, so a test that meets it stops with an error, not as a
    failed check, and `python -O` keeps the check."""


class UnreadableLine(RefusedCode):
    """Raised for a line the runner cannot read (_unreadable_line). After a
    build, that is a line the build took, so a gap in nxwright. In code
    given to the runner directly, it may be a typo, such as `sys0 = = 2`."""


class ValueNotGiven(NxwrightError, KeyError):
    """Raised as code reads a name that has no value: in a test, one the run
    was not given. Its message starts with the line that read it, as a
    refusal's does (_located).

    It is a KeyError too, so that callers that catch one still do. A line
    typed on the serial line that reads a name without a value answers
    0x1A, an invalid variable (simulation.py)."""

    def __init__(self, name: str):
        super().__init__("%s has no value. In a test, give it in the run's values" % name)
        self.name = name


def _located(error: NxwrightError, place):
    """Gives `error` the place of the line it stopped at, `place`. Its file
    and line become the place's. Its message then starts with them and the
    line's event or function, while its `reason` stays the message without
    them, as for any NxwrightError. An error that has a place already keeps
    it: one raised in a clicked event has that event's line. The error is
    changed, not copied, so that it keeps its kind and what that holds, as
    a CompileRefusal's code."""
    if error.file is None:
        error.at_place(place.file, place.line, place.owner)


def code_place(error: Exception):
    """Returns the place of the line of code that `error` stopped at, as a
    recording.Place with its file, its line, and its event or function, or
    None when the error has no such place. An NxwrightError has the place
    that _located gave it. An error of another kind, such as a
    ZeroDivisionError, has the place that the machine gave it when the error
    passed through the event that was running."""
    if isinstance(error, NxwrightError):
        if error.file is None or error.line is None:
            return None
        return Place(error.file, error.line, error.owner)
    return getattr(error, "code_place", None)


def _placed(error: NxwrightError, place) -> NxwrightError:
    """Returns `error`, given `place` by _located when there is one."""
    if place is not None:
        _located(error, place)
    return error


def _unreadable_line(reason: str) -> UnreadableLine:
    """Returns the UnreadableLine whose message says the line cannot run,
    then `reason`, which shows the line or the part that does not read."""
    return UnreadableLine("nxwright cannot run this line: " + reason)


class CompileRefusal(RefusedCode):
    """Raised for a line the Editor's compile refuses, with the code the
    screen answers when the serial line brings it, `code`. In event code it
    stops the run, as the other code the Editor would not compile does."""

    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code = code


def c_operation(operator: str, left, right):
    """Returns `left operator right` as the screen computes it: on 32-bit numbers,
    with / and % rounding toward zero as in C. On text, only `+` of two texts is
    accepted; anything else is refused, as the Editor refuses it ("Invalid
    variable operation")."""
    if isinstance(left, str) or isinstance(right, str):
        if operator != "+" or not (isinstance(left, str) and isinstance(right, str)):
            raise CompileRefusal(_INVALID_VARIABLE_OPERATION, "the Nextion Editor refuses %r %s %r"
                                 % (left, operator, right))
        return left + right
    if operator in "/%" and right == 0:
        raise ZeroDivisionError
    if operator == "/":
        return int32(divide_toward_zero(left, right))
    if operator == "%":
        return int32(left - c_operation("/", left, right) * right)
    return int32({"+": lambda: left + right, "-": lambda: left - right,
                  "*": lambda: left * right, "&": lambda: left & right,
                  "|": lambda: left | right, "^": lambda: left ^ right,
                  "<<": lambda: left << right, ">>": lambda: left >> right}[operator]())


def own_page_prefix(page: str):
    """The pattern of `page`'s name and a dot before the name of one of its
    components, as `page0.` in `page0.t0.txt`: on its own page, code may name
    a component so, and page.component.attribute is component.attribute. The
    page's own attribute, `page0.x`, is no component's, and keeps its name."""
    return re.compile(r"^%s\.(?=[A-Za-z_][A-Za-z0-9_]*\.)" % page)


class EditorMachine:
    """Runs Editor code as the screen does (checked against the Editor's
    simulator). `values` holds every value the code reads, by name; running
    changes them in place and adds the ones the code sets.

    `events` maps (component, "down" or "up") to the Editor code of that
    component's Touch Press or Touch Release event, which a `click` runs.
    `macros` maps the name of each of the project's macros to (its Editor
    code lines, a place or None per line), which a `call` runs. A `call` of
    one it lacks does nothing, as the Editor's simulator ignored one typed on
    the serial line. `page`, the name of the page the code belongs to, lets
    the code name its own components as `page.component.attribute`.
    `components`, the names of the page's objects in ID order, the page's
    first, let `click`, `vis`, `tsw`, and `ref` name one by its ID, a number
    written or held in a variable or a value, as a macro must (_component).
    `encoding`, the project's character encoding, gives a text's bytes,
    which btlen counts. `resources`, the project's ResourceNames, lets the
    machine refuse a picture or a font the project lacks, as the screen
    does; without it, any ID is taken.

    A line the running screen refuses changes nothing, and the run goes on:
    a picture or font attribute given an ID the project lacks; a drawing
    command naming such a picture, or xstr such a font, though xstr paints
    its background first; `add` or `cle` naming no waveform of the page, or
    a channel past its count; an EEPROM address past its end; a `txt` given
    a number, or a `val` a text, in event code. Each is recorded under
    "refusals", and the screen answers its code (_refused). Of the lines
    the Editor's compile refuses, a typed instruction alone meets some
    (CompileRefusal, run_instruction): a `txt` given a number or a `val` a
    text, a command given another number of parameters than it takes
    (COMMAND_PARAMETERS), and, given `series`, the letter of the screen's
    series, a command or a system variable that series lacks
    (code_checks.series_lacks). Event code runs the last two as it
    always did.

    What reaches outside the page is recorded in `values`, under names no
    component can have:
      - "page opened": the page a `page` command opened.
      - "vis <name>": whether a `vis` command showed (1) or hid (0) <name>,
        the component's name even where the code gave its ID.
      - "touch <name>": whether a `tsw` command turned <name>'s touch on (1)
        or off (0); <name> is the component's, even given by its ID, 255
        standing for every component.
      - "sent" also holds what `print` sent, as `prints` with a length of 0
        would record it, (value, 0).
      - "replies": what the screen sent in answer: `get`, as ("get",
        value); `sendme`, as ("sendme", page number); and `rept`, as
        ("rept", the EEPROM's bytes).
      - "eeprom": the EEPROM's EEPROM_SIZE bytes, given by the caller or
        all zero; "eeprom accesses": each `wepo` and `repo`, in order, as
        ("wepo", address, bytes written) and ("repo", address, value read).
      - "gpio": `cfgpio`, as ("cfgpio", pin, mode, component), and each
        write and read of the GPIO variables (GPIO_VARIABLES), as ("write",
        name, value) and ("read", name, value).
      - "rand range": what `randset` set. Reading `rand` gives "rand" as
        the caller set it; in a simulation, a random number in that range.
      - "reset": 1 once `rest` ran.
      - "other commands": the commands of RECORDED_ONLY, and `move`, as
        they ran; `pa_q` and `pa_txt` among them only without a pinyin table,
        and `addt`, `wept`, and `twfile` only without a screen
        (_transparent_data, _twfile).
      - "painted": what the drawing commands painted, in order, each as its
        command and its computed arguments: ("fill", x, y, w, h, colour),
        ("xstr", x, y, w, h, font, pco, bco, xcen, ycen, sta, text), and so
        for cls, pic, picq, xpic, line, draw, cir, and cirs; ("ref", name) and
        ("ref_stop",) and ("ref_star",) as written.
      - "sent": what `prints`, `printh`, and `rdfile` sent, as a list.
      - "waveform": the points `add` put on a waveform and the channels `cle`
        cleared, in order, as ("add", id, channel, value) and ("cle", id, channel).
      - "existing": given by the caller, the paths `findfile` and `finddir` find
        besides the files of "file contents".
      - "text limits": given by the caller, {name: the most bytes it keeps} of
        the bounded texts, a `txt` by its `txt_maxl`, a `path` by its
        `path_m`, and so on (editor_limits.bounded_attributes): a text stored
        in one keeps at most that many bytes, as on the screen.
        It is taken out of `values` when the machine starts, since the code
        neither reads nor changes it.
      - "file contents": the machine's files, as {path: bytes}, given by
        the caller or empty. They are the files that file streams read
        and write, that `newfile` and `delfile` change, and where data
        records keep their records (data_files.py). `newfile` makes a
        file of the size it is given, all zero bytes. Files in ram/, the
        screen's memory, are in the same dict, and use the space the
        project sets aside for them (ram_files.py).
      - "serial buffer": the bytes of the buffer of protocol reparse mode,
        which `u[]`, `usize`, `ucopy`, and `udelete` read and change
        (serial_buffer.py); given by the caller, with `recmod` 1, or empty.
      - "file errors": the file commands the screen ignored, in order, as
        (command, path):
          - a read or write that would go past the end of the file, or on
            a file stream with no file open, whose entry has None for its
            path. The Nextion Editor's simulator sent no answer to these,
            and changed nothing.
          - a `newfile` whose size is not a number, or is below 0. The
            screen does not create a file, and answers 0x1B for the first
            and 0x06 for the second.
          - a `twfile` the screen rejected before its transfer (_twfile),
            or whose file a simulation could not write after the transfer
            (Simulation._write_transferred_file).
          - a `newfile`, `refile`, or `newdir` on a ram/ path that the
            screen cannot carry out. The screen answers 0x06
            (_ram_command).
          - a `newfile`, `delfile`, `refile`, `newdir`, or `deldir` on a
            path that is neither on an SD card nor in ram/, such as
            `x.bin`. The screen answers 0x06 (_path_command).
          - an `rdfile`, `delfile`, `refile`, or `newfile` on a file that a
            data record, a sound, or a video keeps, and a file stream's
            `open` of that file. The screen answers 0x06 for the commands,
            and for the `open` of a sound's or a video's file. It does not
            send an answer to the `open` of a data record's file
            (_kept_reason, _open_file).
          - a data record's method that could not be carried out
            (_data_record).
          - a data record's `path` set to a file that another data record
            keeps open, or to a missing file in ram/ that does not fit
            there, recorded as ("open", path). The screen answers 0x06
            (_open_named_file).
      - "file commands": the commands that changed files, a data record's
        methods among them, and a file browser's `up()`, in order.
      - "data files held": the files the data records keep
        (card_files.DATA_FILES_HELD), made when a data record first opens
        a file.
      - "data records shut out": the data records that could not open
        their file (card_files.DATA_RECORDS_SHUT_OUT).
      - "data records given a path": the data records whose `path` code
        set (card_files.DATA_RECORDS_GIVEN_A_PATH).
      - "played files held": the files the page's sounds and videos keep
        (card_files.PLAYED_FILES_HELD). The machine does not play sounds
        or videos, so the simulation records these files, or a test gives
        them.
      - "file browser listings" and "combo box choices": what each file
        browser lists, and each combo box's last `val` within its items
        (list_working.py), made as they are first worked.
      - "open file <name>": the path the file stream `<name>` has open.
      - "component errors": each `click`, `vis`, `tsw`, or `ref` in an
        event naming a component by an ID no object of the page has, as
        (command, its first argument as written). The Editor's simulator
        answered 0x02 and went on with the event.
      - "refusals": each other line the running screen refused, in order,
        as (its return code, the line as written).

    For the debugger, `recorder`, a Recorder (recording.py), is told of each
    statement before it runs, with its place, and of each event the machine
    enters and leaves. The places of the lines of `events` are in `places`,
    {(component, event): a place or None per line}, and those of the lines
    `run` gets, in its `places`. With or without a recorder, code that stops
    the run raises its error with its line's place (_located).

    For the simulator, `screen` (testing/simulation.py) is told of what a
    test has no use for: `screen.page_changed(name, machine)` at a `page`
    command, once it is recorded; `screen.stored(name, value, machine,
    before)` after each value the code stores, such as `delay` or `sleep`,
    `before` being what the name held, or None; and
    `screen.recorded(record, entry, machine, reason)` after each entry
    added to a record of what reached outside the screen, such as "sent",
    or to "waveform", `reason` being why the screen ignored a file command,
    or None; `screen.released(component, machine)` after a `click`'s
    Touch Release event; `screen.drawing_stopped(stopped, machine)` at a
    `ref_stop` (True) and a `ref_star` (False); `screen.drawn_again(name)`
    at a `ref` of the component or page `name`, and with the page's name
    after a file command that draws the page again (_page_drawn_again);
    `screen.answer_typed_now()` before the event a typed `click` runs,
    which the screen answers first;
    `screen.refused(code, typed)` for a line it refuses (_refused); and
    `screen.by_index(name, machine)`, for a name of the screen's arrays, `p[1].b[5].txt`,
    `p[1].t0.txt`, or `b[5].txt`, which returns the name it stands for, or
    None to keep it as it is. A page change in the middle of an event gives
    the machine the new page's values and code, for the new page's events
    it runs. `cards`, a
    FolderCards (sd_cards.py), holds the SD cards a simulation gave
    folders: the file commands on their paths act on the folders' files,
    and what they refuse is recorded with the file errors.

    `pinyin_table`, a PinyinTable or the path of one (pinyin_table.py),
    is the screen's pinyin table, which `pa_q` and `pa_txt` read (_pinyin).
    Without it they are recorded with the other commands, changing nothing.

    Given `folder_resources`, the source folder's fonts and pictures
    (folder_resources.py), the machine works the page's list components as
    code sets their attributes, after `screen.stored` (list_working.py), and
    a data record's table (_work). Without them, what code sets stays as
    set. `page_values`, the page's components' values as its page file
    gives them, lie beneath `values` for a test, which gives only some: the
    machine reads them for a component's type (_type_of), for the working,
    and for a data record's methods and file, but code reading a field
    `values` lacks still stops the run.

    `memory_file_storage_size` is the number of bytes the project sets
    aside for the files in ram/, the screen's memory (ram_files.py). If it
    is 0, the screen does not create any file in ram/.
    """

    def __init__(self, values: dict, events: dict = None, page: str = None,
                 encoding: str = DEFAULT_ENCODING, recorder=None, places: dict = None,
                 screen=None, cards=None, macros: dict = None, components: list = None,
                 resources=None, series: str = None, pinyin_table=None,
                 folder_resources=None, page_values: dict = None,
                 memory_file_storage_size: int = 0):
        # Recorded, the values note what changes, for the recorder to compare.
        self.values = TrackedValues(values) if recorder is not None else dict(values)
        self.resources = resources
        self.text_limits = self.values.pop("text limits", {})
        self._codec = TextCodec(encoding)
        self.events = events or {}
        self.macros = macros or {}
        self.clicks = 0
        self._levels = 0    # how deep events and macros nest now (MOST_LEVELS)
        self.recorder, self.places = recorder, places or {}
        self.screen = screen
        self.cards = cards
        self.series = series
        self.memory_file_storage_size = memory_file_storage_size
        self.pinyin_table = pinyin_table_of(pinyin_table)
        self.page_values = page_values or {}
        self.list_working = None if folder_resources is None \
            else ListWorking(folder_resources, cards, encoding)
        self.set_page(page, components)

    def _type_of(self, component: str):
        """The type number of `component`, from the values, else from the
        page file's beneath them (page_values); None for no component."""
        found = self.values.get(component + ".type")
        return found if found is not None else self.page_values.get(component + ".type")

    def _layered(self):
        """The values, over the page file's for a test (page_values), as the
        working and a data record's methods read them; the values alone when
        there are none beneath."""
        return ChainMap(self.values, self.page_values) if self.page_values else self.values

    def set_page(self, page: str, components: list = None):
        """Makes `page` the page whose components the code names on their
        own, and by their IDs, `components` naming its objects in ID order."""
        self.page = page
        self.own_page = own_page_prefix(page) if page else None
        self.components = components

    def _component(self, command: str, argument: str):
        """Returns the name of the object that a command's first argument
        refers to on the page, or "255" when the argument stands for every
        component.

        If `components` is None, every argument is returned as written.
        Otherwise, the name of one of the page's objects is returned as
        written. So is a plain name that has no value, such as one of nxlang's
        generated hotspots, because it is a component even when `components`
        does not list it. `b[i]` gives the object of ID i, and `p[n].b[i]`
        gives no object, whatever n and i are. Any other argument is read as
        an ID: a number written in the code, or the number in a variable or
        another value.

        If the argument gives no object of the page, the command fails the
        same way it does on the screen. For an instruction typed on the
        serial line, the method raises UnknownComponentId. For a line of an
        event, it records the error under "component errors" and returns
        None, and the event carries on."""
        if (self.components is None or argument in self.components
                or (_PLAIN_NAME.fullmatch(argument) and argument not in self.values)):
            return argument
        by_id = SCREEN_ARRAY.fullmatch(argument)
        if by_id and argument.startswith("p"):
            # Typed into the Nextion Editor's simulator while page 0 was
            # showing, `vis p[0].b[1],0` answered 0x02 (invalid component ID)
            # and did not change anything. The Nextion Editor also rejects the
            # line in an event when it compiles.
            return self._no_component(command, argument,
                                      "a command cannot be given a component through p[]")
        number = self._chain(by_id[1] if by_id else argument)
        if number == 255:
            return "255"
        if isinstance(number, int) and 0 <= number < len(self.components):
            return self.components[number]
        return self._no_component(command, argument,
                                  "the page has no component of ID %s" % number)

    def _no_component(self, command: str, argument: str, reason: str):
        """Fails a command whose `argument` gives no component of the page.
        For an instruction typed on the serial line, raises
        UnknownComponentId, with `reason` in its message. For a line of an
        event, records the error under "component errors" and returns None."""
        if self._levels == 0:
            raise UnknownComponentId("%s %s: %s" % (command, argument, reason))
        self._record("component errors", (command, argument))
        return None

    def move_arguments(self, arguments: tuple):
        """Returns the arguments of a `move` as it records them, read as the
        screen reads them: (its component's name, x1, y1, x2, y2, priority,
        time), the component given by name or ID as `click` gives it
        (_component), the others numbers, written or held. None for an ID no
        object of the page has, which _component records."""
        if len(arguments) != 7:
            raise RefusedCode("move takes 7 arguments: %r" % (arguments,))
        component = self._component("move", arguments[0])
        if component is None:
            return None
        numbers = [self._chain(argument) for argument in arguments[1:]]
        if not all(isinstance(number, int) for number in numbers):
            raise RefusedCode("move takes numbers after its component: %r" % (arguments,))
        return (component,) + tuple(int32(number) for number in numbers)

    def _move(self, arguments: list):
        """Runs `move`, recorded under "other commands". A move of no time
        puts its component at (x2, y2) at once. It stores them as code
        stores them, so the code after it reads the end. A move over time
        is the screen's, which moves it on its clock (simulation.py). A test
        has no clock, so it moves nothing over time. The screen is told of
        each move. Its arguments are read once, here, so that an ID no object
        has fails only once."""
        self._record("other commands", tuple(["move"] + arguments))
        given = self.move_arguments(tuple(arguments))
        if given is None:
            return
        component, _, _, x2, y2, _, time = given
        # A component whose place the machine does not know, as before any
        # page shows, is not moved.
        if time <= 0 and component + ".x" in self._layered():
            # A move places its component past what code may store, as
            # the Nextion Editor's simulator placed one at x 7000.
            self._store(component + ".x", x2, ranged=False)
            self._store(component + ".y", y2, ranged=False)
        if self.screen is not None:
            self.screen.move_given(given)

    def _on_card(self, path) -> bool:
        """Whether a path is on an SD card the simulation gave a folder."""
        return self.cards is not None and self.cards.owns(path)

    # A file stream, as the Nextion Editor's simulator ran one.
    # Its open file is "open file <name>"; its `val` is the position where
    # the next read or write takes place, `qty` the open file's size, and
    # `en` whether one is open.

    def _open_file(self, stream: str, path) -> bool:
        """Opens the file `path` on the file stream `stream`, with its
        position at 0, and returns whether it opened. The file is found the
        way a file command finds one (_file_bytes). If the file is not
        found, or a data record, a sound, or a video keeps it
        (_kept_reason), the stream closes the file it has open, and the
        `open` is recorded with the file errors.

        What a failed `open` answers depends on why it failed:
          - For a missing file, the `open` does not send an error code. An
            NX8048P070 sent nothing, and the Nextion Editor's simulator
            sent 0x06.
          - For a file that a sound or a video keeps, the `open` answers
            0x06, because a real screen left the stream's `en` at 0 and
            answered 0x06. The Nextion Editor's simulator did not send an
            answer.
          - For a file that a data record keeps, the `open` does not send
            an answer, because that case has only been tried in the Nextion
            Editor's simulator, which left `en` at 0 and did not send one."""
        kept = self._kept_reason(path)
        if kept:
            self._record("file errors", ("open", path), kept)
            self._close_file(stream)
            if not self._kept_by_a_data_record(path):
                self._refused(INVALID_FILE_OPERATION)
            return False
        data = self._file_bytes("open", path)
        if data is None:
            self._close_file(stream)
            return False
        self.values[OPEN_FILE + stream] = path
        self._set_stream(stream, 0, len(data), 1)
        return True

    def _kept_reason(self, path) -> str:
        """Returns what keeps the file `path`, worded for the simulator's
        log, such as "wav0 keeps the file open", or "" when nothing keeps
        the file. The screen ignores rdfile, delfile, refile, and newfile
        on a kept file, and a file stream does not open it (_open_file).

        A data record keeps the file it opened until code changes the
        record's `path` (card_files.file_holder). A sound or a video whose
        `from` is 1 keeps the file it plays until its `path` changes or its
        page closes (card_files.file_player)."""
        if not (isinstance(path, str) and path):
            return ""
        if self._kept_by_a_data_record(path):
            return KEPT_BY_A_DATA_RECORD
        player = file_player(self.cards, path, self.values)
        return "" if player is None else "%s keeps the file open" % player

    def _kept_by_a_data_record(self, path) -> bool:
        """Returns whether a data record keeps the file `path`
        (card_files.file_holder)."""
        return isinstance(path, str) and bool(path) and \
            file_holder(self.cards, path, self.values) is not None

    def _close_file(self, stream: str):
        """Closes the file stream's open file, if any."""
        self.values[OPEN_FILE + stream] = None
        self._set_stream(stream, 0, 0, 0)

    def _set_stream(self, stream: str, position: int, size: int, opened: int):
        """Sets the file stream's `val`, `qty`, and `en`."""
        for attribute, value in (("val", position), ("qty", size), ("en", opened)):
            self.values["%s.%s" % (stream, attribute)] = value

    def _file_bytes(self, command: str, path, missing: int = None):
        """Returns the bytes of the SD card's file `path`, found as `findfile`
        finds one: on a card given a folder, in that folder; else among the
        files in memory, "file contents", or the paths "existing", each a
        file of 0 bytes. None when there is none, or the card's folder
        refuses it; either is recorded with the file errors, once, as
        `(command, path)`. A file not found answers `missing`, if given; the
        card's folder answers its own refusals (_on_folder)."""
        if self._on_card(path):
            data = self._on_folder(
                command, path,
                lambda: self.cards.read(path) if self.cards.find_file(path) else None, False)
            if data is False:
                return None     # refused, and recorded (_on_folder)
        elif isinstance(path, str):
            existing = b"" if path in self.values.get("existing", ()) else None
            data = self.values.setdefault("file contents", {}).get(path, existing)
        else:
            data = None
        if data is None:
            self._record("file errors", (command, path))
            if missing is not None:
                self._refused(missing)
        return data

    def _rdfile(self, arguments: list):
        """Runs `rdfile <path>,<offset>,<count>,<crc>`, which sends `count`
        bytes of the SD card's file `path`, starting at byte `offset`. For a
        count of 0, `rdfile` sends the file's size in place of the bytes, in
        4 bytes, low byte first. `rdfile` then sends the CRC that `crc`
        selects (file_packets.check_of). What `rdfile` sends is recorded in
        "sent", so that the success code follows it.

        `rdfile` does not send anything, and answers 0x06, if the file is
        missing, if a data record, a sound, or a video keeps the file
        (_kept_reason), or if the range is not inside the file. For a count
        of 0, the offset must be below the size. The file is never changed."""
        path = self._operand(arguments[0])
        offset, count, crc = (self._chain(argument) for argument in arguments[1:])
        if offset < 0 or count < 0:
            raise RefusedCode("a negative offset or count is not modelled")
        kept = self._kept_reason(path)
        if kept:
            self._record("file errors", ("rdfile", path), kept)
            self._refused(INVALID_FILE_OPERATION)
            return
        data = self._file_bytes("rdfile", path, INVALID_FILE_OPERATION)
        if data is None:
            return
        if not (offset < len(data) if count == 0 else offset + count <= len(data)):
            self._record("file errors", ("rdfile", path))
            self._refused(INVALID_FILE_OPERATION)
            return
        sent = len(data).to_bytes(4, "little") if count == 0 else data[offset:offset + count]
        self._record("sent", ("rdfile", sent + check_of(crc, sent)))

    def _read_or_write(self, stream: str, method: str, text: str, start: str,
                       count: str) -> bool:
        """Runs the file stream's `read` or `write`, and returns whether it
        read or wrote.

        Both work at the stream's position, `val`, and move it on by
        `count`. `start` is a place within the text, not the file, and
        `start` and `count` are counted in bytes of the project's encoding.
          - A read keeps the text's first `start` bytes, and puts `count`
            bytes of the file after them. The text ends at the first zero
            byte.
          - A write takes `count` bytes of the text from `start`, and writes
            them over the file's bytes.

        The call has no effect, and is recorded with the file errors, if no
        file is open, if the file can no longer be read, or if the call
        would go past the end of the file. A read past the end still cuts
        its text after the first `start` + `count` bytes: the Nextion
        Editor's simulator cut "IJ" to "I"."""
        path = self.values.get(OPEN_FILE + stream)
        if path is None:
            self._record("file errors", (method, None))
            return False
        start, count = self._chain(start), self._chain(count)
        if start < 0 or count < 0:
            raise RefusedCode("a negative start or count is not modelled")
        data = self._file_bytes(method, path)
        if data is None:
            return False    # recorded (_file_bytes)
        position = self.values.get(stream + ".val", 0)
        own = self._codec.encode_keeping_bytes(self._operand(text), self._name(text))
        if position + count > len(data):
            self._record("file errors", (method, path))
            if method == "read" and len(own) > start + count:
                self._store(self._name(text), self._codec.decode_keeping_bytes(own[:start + count]))
            return False
        if method == "read":
            if start > len(own):
                raise RefusedCode("a read past the end of its text is not modelled")
            read = data[position:position + count].split(b"\0", 1)[0]
            self._store(self._name(text), self._codec.decode_keeping_bytes(own[:start] + read))
        else:
            written = own[start:start + count]
            if len(written) != count:
                raise RefusedCode("a write past the end of its text is not modelled")
            changed = data[:position] + written + data[position + count:]
            if self._on_card(path):
                if self._on_folder("write", path, lambda: self.cards.write(path, changed),
                                   False) is False:
                    return False    # not written, and recorded: the position stays
            else:
                self.values["file contents"][path] = changed
        self.values[stream + ".val"] = position + count
        return True

    def _on_folder(self, command: str, path: str, work, refused=None):
        """Returns `work()` on a card's folder, or on the card in memory,
        which refuses nothing. What the cards refuse, so as to harm nothing,
        is recorded with the file errors, and gives `refused`. So is what the
        disk refuses, such as a name Windows forbids or a file another
        program holds: the command fails, as on the screen, and the event
        goes on."""
        try:
            return work()
        except (CardRefusal, OSError) as error:
            self._record("file errors", (command, path))
            if isinstance(error, CardRefusal) and error.code is not None:
                self._refused(error.code)
            return refused

    def _refused(self, code: int):
        """Tells the simulation's screen, if any, the return code the screen
        gives a command it refuses, and whether the command is the
        instruction typed itself, outside any event, as `_component` tells
        them apart."""
        if self.screen is not None:
            self.screen.refused(code, self._levels == 0)

    def value_of(self, value: str):
        """Returns the value of `value` as the code writes it: an operand, or
        operands joined by operators, computed from left to right (_chain),
        such as the page `page appid&0x000000FF` opens. Raises ValueNotGiven
        for a name with no value, and RefusedCode for a `value` that does not
        read as operands joined by operators."""
        return self._chain(value)

    @property
    def in_event(self) -> bool:
        """Whether the line running is an event's or a macro's, rather than
        one typed on the serial line."""
        return self._levels > 0

    def run(self, lines: list, places: list = None):
        """Runs `lines` of Editor code and returns `values`, as the code left them.
        Comments and blank lines are skipped. Braces must balance. `places`
        gives the place of each line, for the recorder, and for the error of
        code that stops the run."""
        self.run_event(lines, places)
        return self.values

    def run_event(self, lines: list, places: list = None) -> bool:
        """Runs `lines`, an event's Editor code, as run does, and returns
        whether a `return` ended it. A page change leaves a page's `loadend`
        event out after a `load` event that one ended. It nests one level
        within what runs it, and stops the run past MOST_LEVELS."""
        self._levels += 1
        try:
            if self._levels > MOST_LEVELS:
                raise RefusedCode(
                    "Endless loop was detected: events, clicks, and macros nest more than %d "
                    "deep, which stops the screen" % MOST_LEVELS)
            return self._run_lines(lines, places)
        finally:
            self._levels -= 1
            # The outermost event ended, though a page change ended it early.
            if self._levels == 0:
                self._settle_lists()

    def run_instruction(self, text: str):
        """Runs `text`, an instruction typed on the serial line. A `return` or
        a `goto` there is no instruction, and stops it as one the machine
        does not know; a label line, a name it does not know, as the
        Editor's simulator answered them (0x00 and 0x1A). So is the form
        '&name&' outside a quoted text: nothing replaces it in a typed line,
        and the Editor's simulator answered `'&val&'=7` 0x1A. A first word that
        is no command answers as the Editor's compile refuses it
        (first_word_refusal, _NO_COMMAND_ANSWERS). The instruction is no
        level of its own: what it clicks or calls is the first."""
        code = split_line(text, 0)[1]
        if code == "return" or goto_label(code) is not None:
            raise RefusedCode("not an instruction: %r" % text)
        if LABEL.fullmatch(code):
            raise KeyError(code[:-1])
        if holds_own_attribute(code):
            raise KeyError(code)
        lacked = series_lacks(code, self.series) if self.series is not None else None
        if lacked is not None:
            raise CompileRefusal(_LACKED_ANSWERS[lacked[0]],
                                 "the screen's series lacks %s" % lacked[1])
        if self._is_a_method_alone(code):
            return
        refusal = first_word_refusal(code)
        if refusal is not None:
            raise CompileRefusal(_NO_COMMAND_ANSWERS[refusal],
                                 "the Nextion Editor has no command %s" % first_word(code))
        # No level of its own, so no frame of the recorder's either.
        try:
            self._execute(_parsed((text,), None))
        finally:
            self._settle_lists()

    def _settle_lists(self):
        """Settles the scroll values of the page's lists that code changed,
        as the screen settles them once an event or a typed instruction
        ends, and at a `doevents` (list_working.py, settle). Until then,
        code reads back what it set."""
        if self.list_working is not None:
            self.list_working.settle(self.page,
                                     lambda name: TYPE_NAMES.get(self._type_of(name)),
                                     self._layered(), self.values)

    def _run_lines(self, lines: list, places: list) -> bool:
        """Runs `lines` of Editor code, telling the recorder, if any, as they
        are entered and left, and returns whether a `return` ended them."""
        ops = _parsed(tuple(lines), tuple(places) if places else None)
        if self.recorder is not None:
            self.recorder.enter()
        try:
            return self._execute(ops)
        finally:
            if self.recorder is not None:
                self.recorder.leave()

    def _execute(self, ops: tuple) -> bool:
        """Runs an event's ops (_flattened), and returns whether a `return`
        ended it. Each loop counts its turns from 0 as it is entered by its
        line, and each goto its jumps back, both stopped at _MOST_TURNS; a
        goto into a loop's block counts on from where its count stood. Code
        that stops the run is raised with the place of the op it stopped at
        (_located)."""
        turns, jumps_back = {}, {}
        index, place = 0, None
        try:
            while index < len(ops):
                op, index = ops[index], index + 1
                # Each op but a jump holds its place last, which the recorder
                # is told of. A loop's first test has none, as entering the
                # loop recorded its step: what stops there keeps the loop's
                # place, for its error.
                own = None if op[0] == "jump" else op[-1]
                if op[0] != "jump" and not (op[0] == "test" and own is None):
                    place = own
                if op[0] == "line":
                    self._step(own)
                    self._run_simple(op[1])
                elif op[0] == "test":
                    _, condition, otherwise, _ = op
                    self._step(own)
                    if not self._condition(condition):
                        index = otherwise
                elif op[0] == "jump":
                    index = op[1]
                elif op[0] == "enter":
                    _, loop, start, _ = op
                    self._step(own)
                    turns[loop] = 0
                    if start:
                        self._run_simple(start)
                elif op[0] == "turn":
                    _, loop, step, test, _ = op
                    if step:
                        self._run_simple(step)
                    turns[loop] = turns.get(loop, 0) + 1
                    if turns[loop] >= _MOST_TURNS:
                        raise RefusedCode("the loop does not end")
                    self._step(own)
                    index = test
                elif op[0] == "goto":
                    _, label, _ = op
                    self._step(own)
                    if label < index:
                        jumps_back[index] = jumps_back.get(index, 0) + 1
                        if jumps_back[index] >= _MOST_TURNS:
                            raise RefusedCode("the loop does not end")
                    index = label
                else:
                    self._step(own)
                    return True
        except (RefusedCode, ValueNotGiven) as error:
            _placed(error, place)
            raise
        except NxwrightError:
            raise
        except Exception as error:
            # An error that Python raised while the line ran, such as a
            # division by zero. It keeps its type, which callers catch, and
            # is given the place of the line the first time it passes here
            # (code_place). An error raised in a clicked event then has that
            # event's line.
            if place is not None and code_place(error) is None:
                error.code_place = place
            raise
        return False

    def _step(self, place):
        """Tells the recorder, if any, of a statement about to run at `place`.
        A line with no place, which the compiler added, is no step."""
        if self.recorder is not None and place is not None:
            self.recorder.step(place, self.values)

    def _run_simple(self, line: str):
        """Runs one line that is not an if, while, or for. One the running
        screen refuses changes nothing: it is recorded under "refusals", the
        screen answers its code, and what runs it goes on."""
        try:
            self._simple(line)
        except ScreenRefusal as refusal:
            self._record("refusals", (refusal.code, line))
            self._refused(refusal.code)

    def _check_parameters(self, line: str):
        """Raises CompileRefusal for a command given another number of
        parameters than it takes (COMMAND_PARAMETERS), or written alone where
        it takes some, as the Editor's simulator answered such a typed line:
        0x1E, but 0x00 for add alone, as its compile refuses that as no
        command (NO_COMMAND_WHEN_ALONE). In an event, it stops the run."""
        word, _, rest = line.partition(" ")
        wanted = COMMAND_PARAMETERS.get(word)
        if wanted is not None and len(command_arguments(rest)) != wanted:
            code = _NO_COMMAND_ANSWERS[INVALID_COMMAND] if not rest \
                and word in NO_COMMAND_WHEN_ALONE else _INVALID_PARAMETER_COUNT
            raise CompileRefusal(code, "%s takes %d parameters: %r" % (word, wanted, line))

    def _check_resource(self, kind: str, resource_id, code: int):
        """Raises ScreenRefusal, answering `code`, for a picture, a font, an
        animation, a video, or a sound (`kind`) the project lacks, 65535
        among them: the Editor's simulator refused it too, though a page file
        gives it for no picture. Any ID is taken without the project's
        `resources`."""
        if self.resources is not None and (not isinstance(resource_id, int)
                                           or self.resources.name_of(kind, resource_id) is None):
            raise ScreenRefusal(code, "the project has no %s %r" % (NOUNS[kind], resource_id))

    def _check_waveform(self, command: str, component_id, channel):
        """Raises ScreenRefusal, answering 0x12, for `add` or `cle` naming by
        its ID no waveform of the page, or a channel past its count, 255
        standing for every channel in `cle`. The Editor's simulator answered
        `add` so; `cle` is taken to answer alike. Any is taken without the
        page's objects; the component's type and channels are checked where
        the values give them, as a simulation's do."""
        if self.components is None:
            return
        name = (self.components[component_id] if isinstance(component_id, int)
                and 0 <= component_id < len(self.components) else None)
        kind = self._type_of(name) if name is not None else None
        if name is None or kind not in (None, TYPES_BY_NAME["waveform"]):
            raise ScreenRefusal(_INVALID_WAVEFORM, "%s: the page has no waveform of ID %r"
                                % (command, component_id))
        channels = self.values.get(name + ".ch")
        every = command == "cle" and channel == _EVERY_CHANNEL
        if channels is not None and not every and not (isinstance(channel, int)
                                                       and 0 <= channel < channels):
            raise ScreenRefusal(_INVALID_WAVEFORM, "%s: the waveform %s has no channel %r"
                                % (command, name, channel))

    def _transparent_data(self, word: str, arguments: list):
        """Runs `addt` or `wept`, whose data comes next on the serial line,
        as bytes, not as instructions. As the Nextion Editor's simulator
        did, the screen ignores `addt` for a waveform or a channel the page
        lacks, or a count past _MOST_ADDT_BYTES, answering 0x12, and `wept`
        at a negative address, answering 0x1D (ScreenRefusal). A negative
        count is ignored alike. The screen then takes the bytes
        (Simulation.take_transparent_data).
        Without a screen, as in a test, the command is recorded with the
        other commands."""
        numbers = [self._chain(argument) for argument in arguments]
        if word == "addt":
            component_id, channel, count = numbers
            self._check_waveform(word, component_id, channel)
            if not 0 <= count <= _MOST_ADDT_BYTES:
                raise ScreenRefusal(_INVALID_WAVEFORM, "addt takes 0 to %d bytes, not %d"
                                    % (_MOST_ADDT_BYTES, count))
        else:
            address, count = numbers
            if address < 0 or count < 0:
                raise ScreenRefusal(_FAILED_EEPROM_ACCESS, "wept takes a place and a count "
                                    "from 0, not %d,%d" % (address, count))
        if self.screen is None:
            self._record("other commands", tuple([word] + arguments))
        else:
            self.screen.take_transparent_data(word, numbers)

    def _twfile(self, arguments: list):
        """Runs `twfile <path>,<size>`. The file's bytes come next on the
        serial line, in packets (file_packets.py).

        In the cases below, the screen ignores the command and does not
        start a transfer, and the machine records the command in "file
        errors". The cases follow the Nextion Editor's simulator. The
        screen answers:
          - 0x1A if the size is not a number;
          - 0x06 if the size is 0 or below;
          - 0x06 if the path is neither on a card (sd0/ or sd1/, in lower
            case) nor in ram/;
          - 0x06 if the path is in ram/, and has a folder in it or the
            file does not fit in the space the project sets aside
            (ram_files.py);
          - 0x06 if the card is a folder of the computer and the path's
            folder does not exist in it;
          - the code _on_folder gives if the card's folder rejects the
            path to keep the user's files safe, such as a path that
            leaves the folder.

        When the size is a number above 0, and the screen ignores the
        command because of a path in ram/, or a path that is neither on a
        card nor in ram/, the simulator's log gives the reason.

        If the screen accepts the command, the simulation takes the
        packets, and writes the file once its bytes have all arrived
        (Simulation.take_file_packets). Without a simulation, as in a
        test, the machine records the command in "other commands", and no
        file is written."""
        path, size = self._operand(arguments[0]), self._chain(arguments[1])
        code = reason = None
        if not isinstance(size, int):
            code = _INVALID_VARIABLE
        elif size <= 0:
            code = INVALID_FILE_OPERATION
        elif ram_files.is_ram_path(path):
            reason = ram_files.why_no_new_file(self.values.get("file contents", {}), path, size,
                                               self.memory_file_storage_size)
            if reason is not None:
                code = INVALID_FILE_OPERATION
        elif not (isinstance(path, str) and path.startswith(CARDS)):
            code, reason = INVALID_FILE_OPERATION, NOT_ON_A_CARD
        elif self._on_card(path):
            has_folder = self._on_folder("twfile", path,
                                         lambda: self.cards.local(path).parent.is_dir())
            if has_folder is None:
                return      # refused, and recorded (_on_folder)
            if not has_folder:
                code = INVALID_FILE_OPERATION
        if code is not None:
            self._record("file errors", ("twfile", path), reason)
            self._refused(code)
        elif self.screen is None:
            self._record("other commands", tuple(["twfile"] + arguments))
        else:
            self.screen.take_file_packets(path, size)

    def _ucopy(self, arguments: list):
        """Runs `ucopy <attribute>,<from>,<count>,<to>`, which copies bytes
        of the buffer of protocol reparse mode into a number's bytes or a
        text's characters (serial_buffer.py). Outside the mode it copies
        nothing, as the Editor's simulator copied nothing while `recmod`
        was 0."""
        if not self.values.get("recmod", 0):
            return
        target = arguments[0]
        start, count, to = (self._chain(argument) for argument in arguments[1:])
        buffer = self.values.get("serial buffer", b"")
        name = self._name(target)
        value = self._operand(target)
        if isinstance(value, str):
            text = self._codec.encode_keeping_bytes(value, target)
            value = self._codec.decode_keeping_bytes(
                copied_into_text(text, buffer, start, count, to))
        else:
            value = copied_into_number(value, buffer, start, count, to)
        self._store(name, value)

    def _udelete(self, count: str):
        """Runs `udelete <count>`, which removes the first bytes of the buffer
        of protocol reparse mode (serial_buffer.py). Outside the mode it
        removes nothing, as `ucopy` copies nothing then. No probe can see
        it: the end of the mode empties the buffer, and every read of it is
        blocked until the mode starts again."""
        if self.values.get("recmod", 0):
            buffer = self.values.get("serial buffer", b"")
            self.values["serial buffer"] = deleted(buffer, self._chain(count))

    def _buffer_read(self, name: str) -> int:
        """Reads `usize` or `u[index]` (serial_buffer.py). While `recmod` is
        0, the screen ignores the read, answering 0x1A, and it gives 0, as
        the Nextion Editor's simulator answered at each read."""
        if not self.values.get("recmod", 0):
            self._record("refusals", (_INVALID_VARIABLE, name))
            self._refused(_INVALID_VARIABLE)
            return 0
        return buffer_read(self.values.get("serial buffer", b""), name)

    def _check_eeprom_address(self, address: int, count: int = 1):
        """Raises ScreenRefusal, answering 0x1D, for an access of `count`
        bytes at `address` that does not fit in the EEPROM. The Editor's
        simulator refused a `repo` starting past its last byte, and a `wepo`
        or a `repo` running past it, changing nothing. An address before the
        first byte is taken to answer alike, and so is `rept`, whose count is
        not checked."""
        if not 0 <= address < EEPROM_SIZE or address + count > EEPROM_SIZE:
            missing = address if not 0 <= address < EEPROM_SIZE else EEPROM_SIZE
            raise ScreenRefusal(_FAILED_EEPROM_ACCESS, "the EEPROM has no byte %d" % missing)

    def _simple(self, line: str):
        """Runs one line that is not an if, while, or for."""
        if line.startswith("//") or self._is_a_method_alone(line):
            return
        if line == "doevents":
            # The screen draws what code changed, settling its lists.
            self._settle_lists()
            return
        # Built code always holds the number a command takes, as the build
        # refuses another. A typed line, and code given to the runner
        # directly, may not.
        self._check_parameters(line)
        if line.startswith("tsw "):
            name, touch = _arguments(line[4:])
            name = self._component("tsw", name)
            if name is not None:
                self._store("touch " + name, self._chain(touch))
            return
        if line.startswith("page "):
            self.values["page opened"] = line[5:]
            if self.screen is not None:
                self.screen.page_changed(line[5:], self)
            return
        if self._card_command(line) or self._crc_command(line):
            return
        # What prints and printh send over the serial line is recorded in "sent".
        command = re.match(r"prints (.*)$", line)
        if command:
            text, length = _arguments(command[1])
            self._record("sent", (self._operand(text), self._chain(length)))
            return
        command = re.match(r"printh (.*)$", line)
        if command:
            self._record("sent", ("printh", command[1]))
            return
        # A waveform's points and clearings are recorded in "waveform", as
        # ("add", id, channel, value) and ("cle", id, channel). Each number
        # may be arithmetic, as `99-n.val`: the Editor's simulator ran it in
        # `add`, and `cle` is taken to read its numbers alike.
        command = re.match(r"(add|cle) (.*)$", line)
        if command:
            numbers = tuple(self._chain(argument) for argument in _arguments(command[2]))
            if len(numbers) >= 2:
                self._check_waveform(command[1], numbers[0], numbers[1])
            self._record("waveform", (command[1],) + numbers)
            return
        if self._drawing_command(line):
            return
        command = re.match(r"(%s) (.*)$" % "|".join(PINYIN_COMMANDS), line)
        if command and self.pinyin_table is not None:
            self._pinyin(command[1], _arguments(command[2]))
            return
        if self._outside(line):
            return
        if line.startswith("vis "):
            name, shown = line[4:].split(",")
            name = self._component("vis", name)
            if name is not None:
                self._store("vis " + name, self._chain(shown))
            return
        if line.startswith("click "):
            name, which = line[6:].split(",")
            name = self._component("click", name)
            # Typed while the screen sleeps, it runs nothing.
            if name is None or (self.screen is not None and self.screen.asleep):
                return
            self.clicks += 1
            if self._levels == 0 and self.screen is not None:
                # A typed click is answered before its event runs, as the
                # Editor's simulator answered it.
                self.screen.answer_typed_now()
            # `click b0,1` runs the Touch Press event, `click b0,0` the Touch Release
            # event. A button's `val` is set first, as a press and a release set it.
            if self._type_of(name) == TYPES_BY_NAME["button"]:
                self._store(name + ".val", 1 if which == "1" else 0)
            key = (name, "down" if which == "1" else "up")
            self.run(self.events.get(key, []), self.places.get(key))
            if which == "0" and self.screen is not None:
                self.screen.released(name, self)
            return
        if line.startswith("call "):
            # Its labels are its own, and a return ends it alone, as a clicked
            # event's do.
            macro = self.macros.get(line[len("call "):])
            if macro is not None:
                self.run_event(*macro)
            return
        command = re.match(r"(covx|substr|spstr|strlen|btlen) (.*)$", line)
        if command:
            self._command(command[1], _arguments(command[2]))
            return
        # cov is covx's older form, without the format argument.
        command = re.match(r"cov (.*)$", line)
        if command:
            self._command("covx", _arguments(command[1]) + ["0"])
            return
        match = re.match(r"^(%s)(\+\+|--)$" % OPERAND, line)
        if match:
            name = self._name(match[1])
            self._check_assignable(name)
            self._store(name, int32(self._value(name) + (1 if match[2] == "++" else -1)))
            return
        match = ASSIGNMENT.match(line)
        if not match:
            raise _unreadable_line("not code in strict Nextion syntax: %r" % line)
        name, operator, chain = self._name(match[1]), match[2], match[3]
        self._check_assignable(name)
        is_text = isinstance(self.values.get(name), str)
        subtracted = _TEXT_SUBTRACTION.match(chain) if is_text and operator == "=" else None
        if subtracted:
            # The vendor's instruction set (operator 2.4): the text itself first.
            if self._name(subtracted[1]) != name:
                raise RefusedCode("a text subtraction starts with the text itself: %r" % line)
            self._store(name, self._without_last(name, subtracted[2]))
        elif is_text and operator in ("=", "+="):
            self._store(name, self._text_join(name, operator, chain))
        elif operator == "=":
            self._store(name, self._chain(chain))
        elif is_text and operator == "-=":
            self._store(name, self._without_last(name, chain))
        else:
            # The Editor computes x-=a+b as x-a+b, from left to right.
            self._store(name, self._chain(match[1] + operator[:-1] + chain))

    def _crc_command(self, line: str) -> bool:
        """Runs `line` when it is `crcrest`, `crcputs`, `crcputh`, or
        `crcputu`, and returns whether it was one. They update the running
        CRC, which `crcval` contains (modbus_crc.py). `crcrest 1,start` starts
        it. A start above 65535 is ignored, answering 0x1A, and a type other
        than 1 turns the CRC off. `crcputs` adds the bytes `prints` sends for a
        value, or the first of them for a length, but none for a length past
        them. `crcputh` adds bytes written in hexadecimal, and refuses a text
        that is not. `crcputu start,count` adds `count` bytes of the buffer of
        protocol reparse mode, from its byte `start`. It adds none outside the
        mode, for a count below 1, or for bytes past the buffer's end. While
        the CRC is off, or in a test that does not give `crcval`, they add
        nothing."""
        word, _, rest = line.partition(" ")
        # Their number of arguments, two, was checked with every command's
        # (_check_parameters).
        if word in ("crcrest", "crcputs", "crcputu"):
            arguments = _arguments(rest)
        if word == "crcrest":
            kind, start = (self._chain(argument) for argument in arguments)
            if kind != 1:
                self.values["crcval"] = CRC_OFF
            elif start > 0xFFFF:
                raise ScreenRefusal(_INVALID_VARIABLE, "a CRC starts from at most 65535")
            else:
                self.values["crcval"] = crc_start(start)
            return True
        if word == "crcputs":
            operand, length = arguments
            data = value_bytes(self._operand(operand), 0, self._codec.name)
            length = self._chain(length)
            # The Nextion Editor's simulator added nothing for a length past
            # the value's bytes, where `prints` sends what there is.
            added = data if length == 0 else data[:length] if 0 < length <= len(data) else b""
        elif word == "crcputh":
            try:
                added = bytes.fromhex(rest)
            except ValueError:
                raise RefusedCode("crcputh %s: not hexadecimal" % rest) from None
        elif word == "crcputu":
            start, count = (self._chain(argument) for argument in arguments)
            buffer = self.values.get("serial buffer", b"")
            # The vendor gives it in protocol reparse mode only. The Nextion
            # Editor's simulator added nothing for bytes past the buffer's end,
            # where ucopy reads them.
            inside = (self.values.get("recmod", 0) and 0 <= start
                      and 0 < count <= len(buffer) - start)
            added = buffer[start:start + count] if inside else b""
        else:
            return False
        crc = self.values.get("crcval", CRC_OFF)
        if crc != CRC_OFF:
            self.values["crcval"] = crc_after(crc, added)
        return True

    def _card_command(self, line: str) -> bool:
        """Runs `line` when it is a command of the SD card's files, and
        returns whether it was one. findfile and finddir find the paths in
        "existing" and the files in "file contents", {path: bytes}
        (_find_on_card). File streams read and write those files, and data
        records their data files. newfile adds one and delfile removes one
        (_path_command). The commands that change files are recorded in
        "file commands"."""
        contents = self.values.setdefault("file contents", {})
        command = re.match(r"(findfile|finddir) (.*)$", line)
        if command:
            path, target = _arguments(command[2])
            self._find_on_card(command[1], path, target, contents)
            return True
        call = _METHOD_CALL.fullmatch(line)
        if call and self._method_call(call[1], call[2], call[3]) is not None:
            return True
        command = re.match(r"(newdir|deldir|delfile|refile|redir|newfile) (.*)$", line)
        if command:
            self._path_command(command[1], _arguments(command[2]), contents)
            return True
        if line.startswith("rdfile "):
            self._rdfile(_arguments(line[len("rdfile "):]))
            return True
        return False

    def _method_call(self, component: str, method: str, written: str):
        """Runs the call of `method` on `component`, with the arguments
        `written` between its parentheses, and returns whether it succeeded.
        Returns None, without running anything, if `method` is not a method
        of `component`'s type, as in `fs0.insert("a")` on a file stream.

        Where the call is an operand of a value, it gives 1 for True and 0
        for False (_operand):
          - `open` gives 1 when it opens the file, and 0 when it does not;
          - `read` and `write` give 1 when they read or write, and 0 when no
            file is open, or when they would go past the end of the file;
          - `close` gives 1, with or without an open file;
          - `find` gives 0, whatever the file. It has no visible effect, and
            what it is for is not known;
          - a data record's method gives 1 when it changes its file, and 0
            when it does not: for a record that is not there, for a data
            record whose `init` is 1, and for one whose file another data
            record keeps;
          - a file browser's `up()` gives 1 when it goes up a folder, and 0
            when it is already in its card's own folder.

        An NX8048P070 and the Nextion Editor's simulator both gave these
        values for a file stream. Those of a data record and of a file
        browser were seen in the Nextion Editor's simulator only.

        Raises CompileRefusal, without running anything, for a call with
        the wrong number of arguments. The Nextion Editor's simulator
        answered 0x1E to `fs0.close(1)` and to `sys0=fs0.open()`."""
        kind = self._type_with_method(component, method)
        if kind is None:
            return None
        arguments = _arguments(written) if written else []
        wanted = _METHOD_ARGUMENTS[kind][method]
        if len(arguments) != wanted:
            raise CompileRefusal(_INVALID_PARAMETER_COUNT, "%s.%s takes %d arguments: %r"
                                 % (component, method, wanted, written))
        if kind == "data-record":
            return self._data_record(component, method, arguments)
        if kind == "file-browser":
            folder = self._layered().get(component + ".dir")
            self._record("file commands", ("up", component))
            if self.list_working is not None:
                self.list_working.up(self.page, component, self._layered(), self.values)
            return self._layered().get(component + ".dir") != folder
        if method == "open":
            return self._open_file(component, self._operand(arguments[0]))
        if method == "close":
            self._close_file(component)
            return True
        if method in ("read", "write"):
            return self._read_or_write(component, method, *arguments)
        return False    # find

    def _type_with_method(self, component: str, method: str):
        """Returns the type of `component` if `method` is one of that type's
        methods, and None otherwise. The type is the name that page files
        use for it, such as "file-stream".

        The values do not always give the component's type, for example in
        a test of the machine alone. The type is then a file stream if
        `method` is one of a file stream's methods, else a data record if
        the component has an `insert`, else a file browser."""
        kind = TYPE_NAMES.get(self._type_of(component))
        if kind is None:
            if method in FILE_STREAM_ARGUMENTS:
                kind = "file-stream"
            elif _is_data_record(component, self._layered()):
                kind = "data-record"
            else:
                kind = "file-browser"
        return kind if method in _METHOD_ARGUMENTS.get(kind, {}) else None

    def _is_a_method_alone(self, code: str) -> bool:
        """Whether `code` is only a method of a component, without its
        parentheses, such as `fs0.close`. Such a line does nothing: on an
        NX8048P070, `fs0.close` typed alone left the file open, and sent
        nothing."""
        alone = _ATTRIBUTE_ALONE.fullmatch(code)
        type_name = TYPE_NAMES.get(self._type_of(alone[1])) if alone else None
        described = describe(type_name, alone[2]) if type_name is not None else None
        return described is not None and described.method

    def _find_on_card(self, word: str, path: str, target: str, contents: dict):
        """Runs findfile or finddir, `word`: sets `target` to 1 when the card
        has `path`, else 0. On a card given a folder, the folder answers; on
        the card in memory, the paths in "existing" and the files in
        `contents`, "file contents", do."""
        path = self._operand(path)
        if self._on_card(path):
            find = self.cards.find_file if word == "findfile" else self.cards.find_folder
            found = self._on_folder(word, path, lambda: find(path), False)
        else:
            found = path in self.values.get("existing", ()) or path in contents
        self.values[self._name(target)] = int(found)

    def _path_command(self, word: str, arguments: list, contents: dict):
        """Runs `word`, one of newfile, newdir, delfile, deldir, refile, and
        redir, on its `arguments`, and records it in "file commands". What
        the command does depends on where its first path is:
          - On a card that was given a folder, the command acts on that
            folder's files.
          - In ram/, a newfile, refile, or newdir follows the rules of the
            screen's memory (_ram_command).
          - On a path that is neither on an SD card nor in ram/, such as
            `x.bin` (_on_no_card), the screen ignores newfile, delfile,
            refile, newdir, and deldir. The command does not change
            anything, the machine records it in "file errors" instead, and
            the screen answers 0x06.
          - In every other case, the files are in `contents`, which is
            "file contents". newfile adds a file of its size, all zero
            bytes, delfile removes one, refile renames one
            (_renamed_in_memory), and a redir on a card renames a folder
            (_folder_renamed_in_memory).

        Wherever the path is, the machine also records these commands in
        "file errors" instead of "file commands":
          - A newfile whose size is not a number, or is below 0. It does not
            create a file.
          - A newfile, delfile, or refile of a file that a data record, a
            sound, or a video keeps (_kept_reason). The screen ignores the
            command, and answers 0x06."""
        # newfile's size may be arithmetic, as the Editor's simulator ran it.
        paths = [self._chain(argument) if word == "newfile" and place == 1
                 else self._operand(argument)
                 for place, argument in enumerate(arguments)]
        if word == "newfile" and not isinstance(paths[1], int):
            self._record("file errors", ("newfile", paths[0]))
            self._refused(_INVALID_VARIABLE_OPERATION)
            return
        if word == "newfile" and paths[1] < 0:
            # A size below 0 makes no file, as the Nextion Editor's
            # simulator answered -1 and -100.
            self._record("file errors", ("newfile", paths[0]))
            self._refused(INVALID_FILE_OPERATION)
            return
        kept = self._kept_reason(paths[0]) if word in _IGNORED_ON_A_KEPT_FILE else ""
        if kept:
            self._record("file errors", (word, paths[0]), kept)
            self._refused(INVALID_FILE_OPERATION)
            return
        if word in ("newfile", "refile", "newdir") and ram_files.is_ram_path(paths[0]):
            self._ram_command(word, paths, contents)
            return
        if word in _IGNORED_ON_NO_CARD and _on_no_card(paths[0]):
            self._record("file errors", (word, paths[0]), NOT_ON_A_CARD)
            self._refused(INVALID_FILE_OPERATION)
            return
        self._record("file commands", (word, *paths))
        if self._on_card(paths[0]):
            act = {"newfile": lambda: self.cards.new_file(paths[0], paths[1]),
                   "newdir": lambda: self.cards.new_folder(paths[0]),
                   "delfile": lambda: self.cards.delete_file(paths[0]),
                   "deldir": lambda: self.cards.delete_folder(paths[0]),
                   "refile": lambda: self.cards.rename(paths[0], paths[1]),
                   "redir": lambda: self.cards.rename_folder(paths[0], paths[1])}[word]

            def carried_out() -> bool:
                act()
                return True
            if self._on_folder(word, paths[0], carried_out, refused=False) or word == "delfile":
                self._page_drawn_again(word)
            return
        if word == "newfile":
            contents.setdefault(paths[0], bytes(paths[1]))
        if word == "delfile":
            contents.pop(paths[0], None)
        if word == "refile" and not self._renamed_in_memory(contents, paths[0], paths[1]):
            return
        if word == "redir" and isinstance(paths[0], str) and card_of(paths[0]) is not None:
            self._folder_renamed_in_memory(contents, paths[0], paths[1])
            return
        self._page_drawn_again(word)

    def _renamed_in_memory(self, contents: dict, path: str, new_path) -> bool:
        """Renames the file `path` to `new_path` for a `refile` on a card
        given no folder, whose files are kept in memory in `contents`.
        Returns whether the file was renamed.

        The rename is refused, and recorded in "file errors" with its reason
        for the simulator's log, when:
          - `path` does not exist. The screen answers 0x06.
          - `new_path` is on another card, or in ram/. The screen does not
            answer with an error code.
          - `new_path` exists already. The screen answers 0x06.
        These are the cases that sd_cards.FolderCards.rename refuses, except
        a missing folder, because files kept in memory have no folders."""
        if path not in contents:
            reason, code = "%s does not exist" % path, INVALID_FILE_OPERATION
        elif not isinstance(new_path, str) or card_of(new_path) != card_of(path):
            reason, code = "%s is not on %s's card" % (new_path, path), None
        elif new_path in contents:
            reason, code = "%s exists already" % new_path, INVALID_FILE_OPERATION
        else:
            contents[new_path] = contents.pop(path)
            return True
        self._record("file errors", ("refile", path), reason)
        if code is not None:
            self._refused(code)
        return False

    def _folder_renamed_in_memory(self, contents: dict, path: str, new_path):
        """Renames the folder `path` to `new_path` for a `redir` on a card
        given no folder. The machine keeps the files of that card in memory,
        in `contents`, where a folder exists only as the start of its files'
        paths. Renaming the folder therefore moves every file whose path
        starts with `path`.

        The screen ignores the redir, and answers 0x06, when:
          - the two paths do not both end with "/".
          - `path` is the card itself, or no file is under it.
          - `new_path` is on another card, or in ram/.
          - `new_path` is inside `path`.
          - a file is under `new_path` already, or `new_path` without its
            last "/" is a file.
        The machine records an ignored redir in "file errors", with the
        reason for the simulator's log.

        `contents` has no entries for folders, so two redirs end differently
        than on a card given a folder (sd_cards.FolderCards.rename_folder):
          - An empty folder cannot exist in memory, so a redir of one is
            ignored, the same way as a redir of a missing folder.
          - The parent folder of `new_path` cannot be checked, so a redir
            into a missing parent folder is carried out."""
        moved = [name for name in contents if name.startswith(path)]
        if not (isinstance(new_path, str) and path.endswith("/") and new_path.endswith("/")):
            reason = "%s and %s do not both end with /" % (path, new_path)
        elif path == card_of(path):
            reason = "%s is the card itself" % path
        elif not moved:
            reason = "%s holds no file" % path
        elif card_of(new_path) != card_of(path):
            reason = "%s is not on %s's card" % (new_path, path)
        elif new_path.startswith(path):
            reason = "%s is inside %s" % (new_path, path)
        elif new_path[:-1] in contents or any(name.startswith(new_path) for name in contents):
            reason = "%s exists already" % new_path
        else:
            for name in moved:
                contents[new_path + name[len(path):]] = contents.pop(name)
            return
        self._record("file errors", ("redir", path), reason)
        self._refused(INVALID_FILE_OPERATION)

    def _page_drawn_again(self, word: str):
        """Tells the simulation's screen, if any, to draw the page again when
        `word`, the file command just carried out, is a `refile` or a
        `delfile`. A real NX8048P070 drew its page again after both, even
        after a `delfile` of a missing file, but not after a `newfile`. The
        simulation draws the page after a `twfile` itself, once its transfer
        ends (Simulation._write_transferred_file). Other file commands were
        not tried."""
        if word in ("delfile", "refile") and self.screen is not None and self.page is not None:
            self.screen.drawn_again(self.page)

    def _ram_command(self, word: str, paths: list, contents: dict):
        """Runs `word`, a newfile, refile, or newdir whose first path is in
        ram/. `paths` are the command's arguments, and `contents` is "file
        contents", which the command changes. The screen's memory has no
        folders, and only accepts files that fit in the space the project
        sets aside (ram_files.py). A command the screen accepts is recorded
        in "file commands". If the screen ignores the command, it is
        recorded in "file errors", the reason goes to the simulator's log,
        and the screen answers 0x06."""
        if word == "newfile":
            reason = ram_files.new_file(contents, paths[0], paths[1],
                                        self.memory_file_storage_size)
        elif word == "refile":
            reason = ram_files.rename_file(contents, paths[0], paths[1])
        else:
            reason = ram_files.NO_FOLDERS       # newdir
        if reason is None:
            self._record("file commands", (word, *paths))
            self._page_drawn_again(word)
        else:
            self._record("file errors", (word, paths[0]), reason)
            self._refused(INVALID_FILE_OPERATION)

    def _drawing_command(self, line: str) -> bool:
        """Runs `line` when it is a drawing command, and returns whether it
        was one. Drawing commands paint on the screen, not on a component:
        what each painted is recorded in "painted", in order, its arguments
        computed. ref_stop and ref_star are recorded there too, and tell the
        screen, if any."""
        command = re.match(r"(cls|picq|pic|xpic|xstr|fill|line|draw|cirs|cir|ref) (.*)$", line)
        if command:
            arguments = _arguments(command[2])
            if command[1] == "ref":
                computed = [self._component("ref", arguments[0])]
                if computed[0] is None:
                    return True
            elif command[1] == "xstr":
                computed = [self._chain(argument) for argument in arguments[:-1]]
                computed.append(self._operand(arguments[-1]))
            else:
                computed = [self._chain(argument) for argument in arguments]
            if command[1] in PICTURE_ARGUMENTS:
                self._check_resource(PICTURE, computed[PICTURE_ARGUMENTS[command[1]]],
                                     _INVALID_PICTURE)
            self.values.setdefault("painted", []).append((command[1], *computed))
            if command[1] == "ref" and self.screen is not None:
                self.screen.drawn_again(computed[0])
            if command[1] == "xstr":
                # Its background was painted when its font was found missing.
                self._check_resource(FONT, computed[XSTR_FONT_ARGUMENT], _INVALID_FONT)
            return True
        if line in ("ref_stop", "ref_star"):
            self.values.setdefault("painted", []).append((line,))
            if self.screen is not None:
                self.screen.drawing_stopped(line == "ref_stop", self)
            return True
        return False

    def _check_assignable(self, name: str):
        """Raises CompileRefusal, a failed assignment, for a typed
        instruction assigning `name`, an attribute that code cannot change on
        its component's type (attribute_descriptions.code_cannot_change), as
        the Nextion Editor's compile refuses it in code. Its simulator
        answered every such attribute so, changing nothing, on each type and
        the page, but those the screen does not hold: they answer as one
        (_store), as `objname` did. So too, given the screen's series, one
        code cannot change on that series
        (editor_limits.code_cannot_change_on_series), as a Basic screen
        answered a typed `x`. Event code, which the build checks, assigns it
        as it runs."""
        if self._levels != 0 or self._unheld(name):
            return
        component, _, attribute = name.rpartition(".")
        type_name = TYPE_NAMES.get(self._type_of(component))
        if type_name is not None and code_cannot_change(type_name, attribute):
            raise CompileRefusal(_FAILED_ASSIGNMENT, "code cannot change %s" % name)
        if (type_name is not None and self.series is not None and type_has(type_name, attribute)
                and code_cannot_change_on_series(type_name, attribute, self.series)):
            raise CompileRefusal(_FAILED_ASSIGNMENT, "code cannot change %s on the screen's "
                                 "series" % name)

    def _outside(self, line: str) -> bool:
        """Runs `line` when it is a command reaching outside the screen: the
        serial line, the EEPROM, GPIO, or one of the rest of the instruction
        set the machine only records. Returns whether it was one."""
        word, _, rest = line.partition(" ")
        arguments = _arguments(rest) if rest else []
        if word == "print":
            # What print sends is what prints sends with a length of 0.
            self._record("sent", (self._operand(arguments[0]), 0))
        elif word == "get":
            self._record("replies", ("get", self._operand(arguments[0])))
        elif line == "sendme":
            self._record("replies", ("sendme", self.values.get("dp", 0)))
        elif word in ("wepo", "repo"):
            self._eeprom(word, arguments[0], self._chain(arguments[1]))
        elif word == "rept":
            address, count = self._chain(arguments[0]), self._chain(arguments[1])
            self._check_eeprom_address(address)
            self._record("replies", ("rept", self._eeprom_bytes()[address:address + count]))
        elif word == "cfgpio":
            self._record("gpio", ("cfgpio", self._chain(arguments[0]),
                                     self._chain(arguments[1]), arguments[2]))
        elif word == "randset":
            self.values["rand range"] = (self._chain(arguments[0]), self._chain(arguments[1]))
        elif word == "rest":
            self.values["reset"] = 1
            if self.screen is not None:
                self.screen.reset_asked()
        elif word == "move":
            self._move(arguments)
        elif word in ("addt", "wept"):
            self._transparent_data(word, arguments)
        elif word == "twfile":
            self._twfile(arguments)
        elif word == "ucopy":
            self._ucopy(arguments)
        elif word == "udelete":
            self._udelete(arguments[0])
        elif word in RECORDED_ONLY or line in RECORDED_ONLY:
            self._record("other commands", tuple([word] + arguments))
        else:
            return False
        return True

    def _record(self, record: str, entry, reason: str = None):
        """Adds `entry` to the list `record` of what reached outside the
        screen, and tells the simulation's screen, if any. `record` is one of
        RECORDS, which the debugger and the simulation read to tell records
        from the app's own values. `reason`, why the screen ignored a file
        command, goes to the simulation's screen too, for the simulator's
        log, and is not kept with the entry."""
        assert record in RECORDS, "%r is not among RECORDS" % record
        self.values.setdefault(record, []).append(entry)
        if self.screen is not None:
            self.screen.recorded(record, entry, self, reason)

    def _data_record(self, record: str, method: str, arguments: list) -> bool:
        """Runs a method of the data record `record` on its data file,
        `path` (data_files.py), and returns whether the method changed the
        file. The methods are insert(text), delete(number, count),
        up(text, number), and clear(). Records are numbered from the oldest.

        The file is in a card's folder, or in "file contents". If the file
        is missing and `mode` is 1, the method creates it first. Afterwards,
        `qty` is the number of records, and `txt` is the text of the record
        that `val` selects, or empty if `val` selects none.

        Raises RefusedCode for a call that the Nextion Editor rejects when
        it compiles: one with too few or too many arguments, a text where a
        number goes, or texts joined.

        A call that cannot be done returns False without changing anything,
        and is recorded with the file errors:
          - a number where a text goes, which the Nextion Editor compiles
            and the screen ignores;
          - a missing file when `mode` is 0, or a missing file in ram/ that
            does not fit there;
          - a damaged file, or one that cannot be read from or written to
            the card's folder;
          - a record longer than `lenth` bytes, or a number past the last
            record.

        A data record whose `init` is 1 opens no file (_opens_no_file). Its
        methods do not change anything and return False, and are not
        recorded with the file errors. The same is true of a data record
        whose file another data record keeps (_opening_refused)."""
        values = [self._chain(argument) for argument in arguments]
        kinds = DATA_RECORD_ARGUMENTS[method]
        places = list(zip(arguments, values, kinds))
        refused = len(values) != len(kinds) or any(
            (kind is int and isinstance(value, str))
            or (kind is str and not re.fullmatch(OPERAND, argument))
            for argument, value, kind in places)
        if refused:
            raise RefusedCode("the Nextion Editor refuses %s.%s(%s)"
                              % (record, method, ",".join(arguments)))
        path = self._layered().get(record + ".path", "")
        misplaced = any(kind is str and not isinstance(value, str) for _, value, kind in places)
        if not misplaced and self._opens_no_file(record):
            # The data record's `init` is 1, so it has no open file. The
            # method does not change anything, and is not recorded as an
            # error.
            return False
        if not misplaced and self._opening_refused(record):
            # Another data record keeps the file, or 8 others keep theirs.
            # This is not recorded as an error either.
            shut_out(self.values, self._holder(record))
            return False
        data_file = None if misplaced else self._data_file(record)
        if data_file is None:
            self._record("file errors", (method, path))
            return False
        hold_file(self.cards, path, self.values, self._holder(record))
        let_in(self.values, self._holder(record))
        where = "%s.%s" % (record, method)
        texts = [self._codec.encode_keeping_bytes(value, where) for value in values
                 if isinstance(value, str)]
        numbers = [value for value in values if not isinstance(value, str)]
        if method == "insert":
            done = data_file.insert(texts[0])
        elif method == "delete":
            done = data_file.delete(numbers[0], numbers[1])
        elif method == "up":
            done = data_file.update(texts[0], numbers[0])
        else:
            data_file.clear()
            done = True
        if not done:
            self._record("file errors", (method, path))
            return False
        content = data_file.to_bytes()
        # If the file cannot be written to the card's folder, it is left as
        # it was.
        if self._on_folder(method, path,
                           lambda: write_card_file(self.cards, path, content, self.values),
                           refused=True):
            return False
        self._record("file commands", (method, path))
        self._show_record(record, data_file)
        return True

    def _data_file(self, record: str):
        """Returns the data file of the data record `record`, read from a
        card's folder or from "file contents". If the file is missing and
        `mode` is 1, the result is a new data file. Returns None if the
        file is missing and `mode` is not 1, if the file is damaged or
        cannot be read from the card's folder, or if it is missing from
        ram/ and does not fit there (card_files.why_not_made)."""
        return self._found_data_file(record)[0]

    def _found_data_file(self, record: str) -> tuple:
        """Returns (data file, is new) for the data record `record`. See
        _data_file for what the data file is. The data file is new if the
        record's file was missing, and the caller still has to write a new
        data file."""
        attributes = component_attributes(record, self._layered())
        path = attributes.get("path", "")
        found = self._on_folder("read", path,
                                lambda: read_card_file(self.cards, path, self.values),
                                refused=False)
        # Unread is not missing: a file made anew would be written over it.
        if found is False:
            return None, False
        data_file = data_file_at(path, attributes, found, self.values,
                                 self.memory_file_storage_size)
        return data_file, found is None and data_file is not None

    def _choose_record(self, record: str, number) -> bool:
        """Code sets the data record `record`'s `val` to `number`: its `txt`
        becomes that record's text, or nothing for -1, none. Returns False,
        `val` and `txt` left as they were, for a number past the last record."""
        data_file = self._readable_data_file(record)
        records = data_file.records() if data_file is not None else []
        if number == -1:
            self._store(record + ".txt", "")
            return True
        if not isinstance(number, int) or not 0 <= number < len(records):
            return False
        self._store(record + ".txt", self._codec.decode_keeping_bytes(records[number]))
        return True

    def _holder(self, record: str) -> tuple:
        """Returns the data record `record` as the holdings name it: (its
        page, its own name). Code names a record of another page with that
        page's name first, as page1's code names page0's global d0
        "page0.d0"."""
        page, dot, own = record.rpartition(".")
        return (page, own) if dot else (self.page, record)

    def _opening_refused(self, record: str) -> bool:
        """Whether the data record `record` may not open the file its `path`
        names: another record holds it, or other records hold the most
        files there may be (card_files.opening_refusal)."""
        path = self._layered().get(record + ".path", "")
        return bool(opening_refusal(self.cards, path, self.values, self._holder(record)))

    def _opens_no_file(self, record: str) -> bool:
        """Whether the data record `record` opens no file, its `init` being 1
        (card_files.opens_no_file)."""
        return opens_no_file(component_attributes(record, self._layered()), self.values,
                             self._holder(record))

    def _readable_data_file(self, record: str):
        """The data file the data record `record` reads its records from, as
        _data_file gives it, or None while it opens none (_opens_no_file),
        or is shut out of it: it may not open it now, or could not when it
        last tried, `record` having opened none since (is_shut_out)."""
        holder = self._holder(record)
        if self._opens_no_file(record):
            return None
        if self._opening_refused(record):
            shut_out(self.values, holder)
            return None
        if is_shut_out(self.cards, self._layered().get(record + ".path", ""), self.values,
                       holder):
            return None
        return self._data_file(record)

    def _open_named_file(self, record: str):
        """Runs after code sets the `path` of the data record `record`. The
        record lets go of the file it held, opens the file at its new path,
        and holds that file. If the record may not open the file
        (_opening_refused), it opens nothing, it is shut out of the file,
        and the screen answers 0x06.

        If the file is missing and `mode` is 1, the record writes it at
        once. In the Nextion Editor's simulator, `findfile` found the file
        before any method ran. The record does not create a missing file in
        ram/ that does not fit there (card_files.why_not_made). In that case
        the record opens nothing, the screen answers 0x06, and
        ("open", path) is recorded in "file errors" with the reason for the
        simulator's log."""
        holder = self._holder(record)
        given_a_path(self.values, holder)
        let_go_of_files(self.values, holder)
        path = self.values[record + ".path"]
        if self._opening_refused(record):
            shut_out(self.values, holder)
            self._record("file errors", ("open", path))
            self._refused(INVALID_FILE_OPERATION)
            self._show_record(record, None)
            return
        let_in(self.values, holder)
        data_file, new = self._found_data_file(record)
        if new:
            content = data_file.to_bytes()
            # A file the folder will not take is not opened.
            if self._on_folder("open", path,
                               lambda: write_card_file(self.cards, path, content, self.values),
                               refused=True):
                data_file = None
        elif data_file is None:
            reason = why_not_made(path, component_attributes(record, self._layered()),
                                  self.values, self.memory_file_storage_size)
            if reason is not None:
                self._record("file errors", ("open", path), reason)
                self._refused(INVALID_FILE_OPERATION)
        if data_file is not None:
            hold_file(self.cards, path, self.values, holder)
        self._show_record(record, data_file)

    def _show_record(self, record: str, data_file):
        """Sets what follows from the data record `record`'s data file
        `data_file` (data_record_values)."""
        for attribute, value in data_record_values(record, self._layered(), data_file,
                                                   self._codec).items():
            self._store("%s.%s" % (record, attribute), value)

    def _eeprom_bytes(self) -> bytes:
        """The EEPROM, as "eeprom" holds it, or empty: EEPROM_SIZE zero bytes."""
        return self.values.setdefault("eeprom", bytes(EEPROM_SIZE))

    def _eeprom(self, word: str, target: str, address: int):
        """Writes (wepo) or reads (repo) `target` at `address` of the EEPROM.
        A number takes 4 bytes, low byte first; a text field its txt_maxl
        bytes and one more, an attribute X its X_m bytes and one more ("text
        limits"; as the Editor's simulator wrote an animation's path), and a
        text constant its bytes and one more, the text ended by a zero byte,
        as the vendor's instruction set says. A text field's read takes its
        limit's bytes, without the one more. An access running past the
        EEPROM's last byte is refused (_check_eeprom_address)."""
        data = self._eeprom_bytes()
        is_text = target.startswith('"') or isinstance(self._operand(target), str)
        name = None if target.startswith('"') or re.fullmatch(NUMBER, target) \
            else self._name(target)
        if word == "wepo":
            value = self._operand(target)
            if is_text:
                encoded = self._codec.encode_keeping_bytes(value, target)
                size = self.text_limits.get(name, len(encoded)) + 1
                written = encoded[:size - 1].ljust(size, b"\0")
            else:
                written = (value % 2 ** 32).to_bytes(4, "little")
            self._check_eeprom_address(address, len(written))
            self.values["eeprom"] = data[:address] + written + data[address + len(written):]
            self._record("eeprom accesses", ("wepo", address, written))
        else:
            if is_text:
                # A text whose limit is not known is read up to the EEPROM's end.
                size = self.text_limits.get(name)
                self._check_eeprom_address(address, 1 if size is None else size)
                end = EEPROM_SIZE if size is None else address + size
                read = self._codec.decode_keeping_bytes(data[address:end].split(b"\0", 1)[0])
            else:
                self._check_eeprom_address(address, 4)
                read = int32(int.from_bytes(data[address:address + 4], "little"))
            self._store(name, read)
            self._record("eeprom accesses", ("repo", address, read))

    def _pinyin(self, word: str, arguments: list):
        """Runs `pa_q` or `pa_txt` from the pinyin table, as the Nextion
        Editor's simulator ran them. `pa_q pinyin,number` sets the number to
        how many candidates the syllable `pinyin` gives has, matched
        exactly, 0 for one the table lacks. `pa_txt pinyin,text,start,count`
        sets the text to `count` candidates, two bytes each, from candidate
        `start`, counted from 0. The text is emptied when they run past the
        last candidate, for a count of 0, and for a syllable the table lacks.
        A start below 0 reads the table's bytes before the syllable's
        candidates, and a count below 0 copies on to the text's limit, or to
        the table's end, as the screen did. The screen also emptied the text
        when `start` and `count` summed to less than 0, and when the read
        would start before the table's first byte. The text holds gb2312
        bytes, whatever the folder's encoding, cut to its limit as any text
        is (_store)."""
        pinyin = self._operand(arguments[0])
        syllable = self._codec.encode_keeping_bytes(str(pinyin), arguments[0])
        place = self.pinyin_table.place(syllable)
        candidates = 0 if place is None else (place[1] - place[0]) // 2
        if word == "pa_q":
            self._store(self._name(arguments[1]), candidates)
            return
        start, count = self._chain(arguments[2]), self._chain(arguments[3])
        data = b""
        first = None if place is None else place[0] + 2 * start
        if first is not None and first >= 0 and count != 0 and 0 <= start + count <= candidates:
            end = first + 2 * count if count > 0 else len(self.pinyin_table.data)
            data = self.pinyin_table.data[first:end]
        self._store(self._name(arguments[1]), self._codec.decode_keeping_bytes(data))

    def _command(self, word: str, arguments: list):
        """Runs the text command `word` (covx, substr, spstr, strlen, or btlen)."""
        if word == "covx":
            source, target, length, form = arguments
            # Its length and form may be arithmetic, as the Editor's simulator
            # ran them; its source may not (the build refuses it).
            form = self._chain(form)
            if form not in _COVX_FORMS:
                raise RefusedCode("only covx's forms 0, 1, and 2 are modelled")
            value = self._operand(source)
            if isinstance(value, str):
                # Text to number: an optional minus, then the leading digits.
                match = re.match(r"-?[0-9]*", value)
                digits = match[0]
                value = int(digits) if digits not in ("", "-") else 0
            else:
                value = _covx_text(value, self._chain(length), form)
                if value is None:
                    self._refused(_INVALID_VARIABLE_OPERATION)
                    return
            self._store(self._name(target), value)
        elif word == "substr":
            source, target, start, count = arguments
            # Number arguments may be arithmetic, as in substr t.txt,s.txt,n.val+1,2.
            start, count = self._chain(start), self._chain(count)
            characters = self._characters(self._operand(source), source)
            self._store(self._name(target), self._text_of(characters[start:start + count]))
        elif word == "spstr":
            # The separator is found byte by byte, inside a two-byte
            # character too, as the Nextion Editor's simulator found it.
            source, target, separator, index = arguments
            parts = self._codec.encode_keeping_bytes(self._operand(source), source).split(
                self._codec.encode_keeping_bytes(self._operand(separator), separator))
            index = self._chain(index)
            self._store(self._name(target), self._text_of([parts[index]])
                        if index < len(parts) else "")
        else:
            # btlen counts the text's bytes in the project's encoding; strlen, like
            # substr, its characters (_characters). The two agree in an encoding
            # of one byte per character.
            source, target = arguments
            text = self._operand(source)
            self.values[self._name(target)] = (len(self._codec.encode_keeping_bytes(text, source))
                                               if word == "btlen"
                                               else len(self._characters(text, source)))

    def _characters(self, text: str, where: str) -> list:
        """Returns the characters of `text` as the screen's text commands
        count them, each as its bytes (zi_font.counted_characters). In a
        two-byte encoding, they may differ from the code page's characters.
        `where` names the text in a refusal of a character the encoding
        cannot store."""
        return counted_characters(self._codec.encode_keeping_bytes(text, where), self._codec.name)

    def _text_of(self, characters: list) -> str:
        """Returns the text of `characters`, each as its bytes."""
        return self._codec.decode_keeping_bytes(b"".join(characters))

    def _text_join(self, name: str, operator: str, chain: str) -> str:
        """Returns the text that `name operator chain` gives `name`, as the screen
        computes it (worked out in the Editor). It differs from a plain join when
        the right side names the target: `t0.txt="a"+t0.txt` gives the old text
        followed by "a".

        With the target first, or with `+=`, the screen keeps the old text.
        It then appends each further piece in turn. A later mention of the
        target appends the text as it is by then.

        With the target later, the screen keeps the old text and appends the
        other pieces. It drops the mention."""
        pieces = self._join_pieces(chain)
        named = [self._name(piece) == name if not piece.startswith('"') else False
                 for piece in pieces]
        if operator == "+=" or (named and named[0]):
            text = self._value(name)
            for piece, is_target in zip(pieces if operator == "+=" else pieces[1:],
                                        named if operator == "+=" else named[1:]):
                text += text if is_target else self._operand(piece)
            return text
        if any(named):
            return self._value(name) + "".join(self._operand(piece)
                                               for piece, is_target in zip(pieces, named)
                                               if not is_target)
        return self._chain(chain)

    def _without_last(self, name: str, count: str) -> str:
        """Returns the text `name` without its last `count` characters, as
        t0.txt-=2 and t0.txt=t0.txt-2 leave it, counted as strlen counts
        them (_characters)."""
        characters = self._characters(self._value(name), name)
        return self._text_of(characters[:-self._chain(count) or None])

    def _join_pieces(self, chain: str) -> list:
        """Returns the operands of a text join such as `a+b+c`, as written."""
        parts = chain_parts(chain)
        if parts is None:
            raise _unreadable_line("not a chain: %r" % chain)
        if any(operator != "+" for operator in parts[1::2]):
            raise _unreadable_line("not a text join: %r" % chain)
        return parts[::2]

    def _chain(self, text: str):
        """Returns the value of `text`, operands joined by operators such as
        `n0.val*2+1`, computed from left to right as the Editor does. A "-"
        right after an operator starts a negative number: the Editor's
        simulator gave -32 for 2*-16, and 21 for 5--16 (code_lines.chain_parts,
        which the build checks a value with too)."""
        parts = chain_parts(text)
        if parts is None:
            raise _unreadable_line("not a chain: %r" % text)
        value = self._operand(parts[0])
        for operator, operand in zip(parts[1::2], parts[2::2]):
            value = c_operation(operator, value, self._operand(operand))
        return value

    def _condition(self, text: str) -> bool:
        """Returns whether a condition such as `n0.val>3&&t0.txt!="a"` holds.
        Each comparison joins two operands, with no arithmetic. The
        comparisons are read from left to right, and reading stops once the
        result is known: at a false one for &&, and a true one for ||. A
        comparison whose operand the running screen refuses to read, such as
        an attribute a component lacks read through b[], counts as true. The
        Nextion Editor's simulator ran it so: it answered the refusal's
        code, which is recorded as a refused line's is (_run_simple)."""
        if "&&" in text and "||" in text:
            raise RefusedCode("the Nextion Editor refuses mixed && and ||: %r" % text)
        every = "&&" in text
        for part in text.split("&&" if every else "||"):
            match = _COMPARISON.match(part)
            if not match:
                raise RefusedCode("the Nextion Editor refuses this condition part: %r" % part)
            try:
                left, right = self._operand(match[1]), self._operand(match[3])
                result = {"==": left == right, "!=": left != right, "<": left < right,
                          ">": left > right, "<=": left <= right, ">=": left >= right}[match[2]]
            except ScreenRefusal as refusal:
                self._record("refusals", (refusal.code, text))
                self._refused(refusal.code)
                result = True
            # A false part decides an &&, and a true one an ||.
            if result != every:
                return result
        return every

    def _store(self, name: str, value, ranged: bool = True):
        """Stores `value` in `name`. A text is cut to its limit ("text
        limits"), a `txt`'s `txt_maxl`, a `path`'s `path_m`, as the screen
        keeps them. A component's number is kept as its description says
        (_kept): cut to its bytes, or, where `ranged`, refused outside its
        range; a `move` of no time does not refuse its end. A data record's
        `val` chooses a record (_choose_record). A select's `val` past its
        last line, or below 0, changes nothing. For a name the screen has,
        refuses, changing nothing, a resource the project lacks
        (_check_resource), and a value of the other kind for a `txt` or a
        `val` (_ATTRIBUTE_KINDS), in a typed instruction as the compile
        does. A name it lacks is an unknown name, which the screen answers
        otherwise. `dims` and `bauds` set `dim` and `baud` too
        (_CURRENT_OF_SAVED). An attribute the screen does not hold (_unheld)
        it refuses, changing nothing: in a typed instruction as an unknown
        name, and in event code as a failed assignment. `crcval` is left as
        it is, and so is an input pin, given a screen that says so."""
        component, _, attribute = name.rpartition(".")
        if name == "crcval":
            # The CRC commands set it (_crc_command). The Nextion Editor's
            # simulator answered code setting it with success, and kept the CRC.
            return
        if name in PIN_NAMES and self.screen is not None and not self.screen.takes_pin_write(name):
            # An input pin: its level comes from outside the screen (gpio_pins.py).
            return
        if self._unheld(name):
            # The screen does not hold it: a typed line meets an invalid
            # variable, and event code a failed assignment, changing nothing.
            if self._levels == 0:
                raise KeyError(name)
            raise ScreenRefusal(_FAILED_ASSIGNMENT, "the screen does not hold %s" % name)
        if name == "addr" and value != 0 and value not in ADDRESSES:
            # As the Nextion Editor's simulator answered addr=100 and addr=3000.
            raise ScreenRefusal(_FAILED_ASSIGNMENT, "addr takes 0, or %d to %d, not %r"
                                % (ADDRESSES[0], ADDRESSES[-1], value))
        # A name the screen has: the values', or the page file's beneath a test's.
        if name in self._layered():
            wanted = _ATTRIBUTE_KINDS.get(attribute)
            if wanted is not None and not isinstance(value, wanted):
                refusal = CompileRefusal if self._levels == 0 else ScreenRefusal
                raise refusal(_FAILED_ASSIGNMENT, "%s takes a %s, not %r"
                              % (name, "text" if wanted is str else "number", value))
            if (attribute == "val" and isinstance(value, int) and value < 0
                    and self._type_of(component) == TYPES_BY_NAME["file-stream"]):
                # A file stream's position: the Nextion Editor's simulator
                # refused one below 0, and kept its own.
                raise ScreenRefusal(_FAILED_ASSIGNMENT, "%s is a position, from 0" % name)
            object_type = self._type_of(component)
            described = _kept_by(object_type, attribute)
            if described is not None and isinstance(value, int):
                value = self._kept(name, described, value, ranged)
            kind = reference_kind(object_type, attribute)
            # A number the screen cuts to its bytes names nothing it checks.
            if kind in _CHECKED_RESOURCES and (described is None or described.code_wraps is None):
                self._check_resource(kind, value, _FAILED_ASSIGNMENT)
        limit = self.text_limits.get(name)
        if isinstance(value, str) and limit is not None:
            # The screen keeps a text as its bytes, at most its limit, as a
            # simulation gives every `txt`. Read back from them, a text with
            # a limit, joined from pieces that split a character, compares
            # equal to one of the same bytes.
            data = self._codec.encode_keeping_bytes(value, name)
            value = self._codec.decode_keeping_bytes(data[:limit])
        if name.endswith(".val") and _is_data_record(name[:-len(".val")], self._layered()):
            if not self._choose_record(name[:-len(".val")], value):
                return
        if (attribute == "val" and self._type_of(component) == TYPES_BY_NAME["select"]
                and not (isinstance(value, int) and
                         0 <= value < len(path_lines(self._layered().get(component + ".path",
                                                                         ""))))):
            # Past the select's last line, or below 0: the Nextion Editor's
            # simulator kept its `val` and `txt`, and answered nothing.
            return
        # What the name held, the page file's beneath a test's own, which the
        # screen needs to draw where a component was.
        before = self._layered().get(name)
        self.values[name] = value
        if attribute == "path" and _is_data_record(component, self._layered()):
            self._open_named_file(component)
        if name in GPIO_VARIABLES:
            self._record("gpio", ("write", name, value))
        current = _CURRENT_OF_SAVED.get(name)
        if current is not None:
            self._store(current, value)
        if name == "recmod" and not value:
            # The end of protocol reparse mode empties its buffer.
            self.values["serial buffer"] = b""
        if self.screen is not None:
            self.screen.stored(name, value, self, before)
        self._work(component, attribute)

    @staticmethod
    def _kept(name: str, described, value: int, ranged: bool) -> int:
        """What the screen keeps of `value` stored in `name`, as `described`
        says (AttributeDescription.kept): cut to its bytes, or, where
        `ranged`, refused outside its range, answering 0x1C and changing
        nothing."""
        kept = described.kept(value)
        if kept is None and ranged:
            raise ScreenRefusal(_FAILED_ASSIGNMENT, "%s takes %d to %d"
                                % ((name,) + described.code_range))
        return value if kept is None else kept

    def _work(self, component: str, attribute: str):
        """Works the page's list component `component` after code set its
        `attribute`, as the simulator does, when the machine has the
        folder's resources (list_working.py): last, after `screen.stored`,
        as the simulation worked it there before. A data record's new
        `format`, `hig`, `gdw`, or `gdh` works out its `qty`, `txt`, and
        both `maxval`s again, from its file, unless it is shut out of it.
        What follows is written to the values directly, not stored, so that
        it is not worked again. Another page's component, named with its
        page, is not worked, as the simulation worked none."""
        if self.list_working is None or not component or "." in component:
            return
        kind = TYPE_NAMES.get(self._type_of(component))
        if kind == "data-record" and attribute in _TABLE_ATTRIBUTES:
            self.values.update({"%s.%s" % (component, key): value for key, value in
                                data_record_values(component, self._layered(),
                                                   self._readable_data_file(component),
                                                   self._codec).items()})
        elif self.list_working.works(kind, attribute):
            self.list_working.stored(self.page, component, kind, attribute, self._layered(),
                                     self.values)

    def open_page(self):
        """Works the page's list components as the page opens, as the
        simulator works them, when the machine has the folder's resources:
        a browser lists its folder, a sliding text works out how far it
        scrolls, a combo box keeps its `val` as its last within its items
        (list_working.py), and a data record opens its file
        (open_data_record). Each in ID order, as `components` names them.
        A test runs it before its events."""
        if self.list_working is None or not self.components:
            return
        layered = self._layered()
        for name in self.components[1:]:
            kind = TYPE_NAMES.get(self._type_of(name))
            if kind == "data-record":
                open_data_record(name, layered, self.values, self.cards, self._holder(name),
                                 self._codec, self.memory_file_storage_size)
            self.list_working.opened(self.page, name, kind, layered, self.values)

    def _operand(self, text: str):
        """Returns the value of a number, a quoted text, a name, or a method
        call. A method call runs, and gives 1 when it succeeds and 0 when
        it fails (_method_call). An attribute the screen does not hold
        (_unheld) reads 0 in event code, and is an unknown name in a typed
        instruction."""
        call = _METHOD_CALL.fullmatch(text)
        done = self._method_call(call[1], call[2], call[3]) if call else None
        if done is not None:
            return int(done)
        if re.fullmatch(NUMBER, text):
            if "x" not in text.lower():
                return int(text)
            # The Editor wants hex digits in pairs, a byte each (the vendor's
            # rule 1.8). Compiled and run in the Editor: a constant is its 32
            # bits, so 0xFFFFFFFF is -1; one past 32 bits, or with a sign, is
            # refused. A "-" that subtracts is an operator, not part of this.
            # Its simulator read 0X10 as 0x10.
            digits = text.lower().split("x", 1)[1]
            if len(digits) % 2:
                raise RefusedCode(
                    "%s: the Nextion Editor wants hex digits in pairs, a byte each" % text)
            if text.startswith("-"):
                raise RefusedCode("%s: the Nextion Editor refuses a sign on a hex constant"
                                  % text)
            value = int(digits, 16)
            if value > 0xFFFFFFFF:
                raise RefusedCode(
                    "%s: the Nextion Editor refuses a hex constant past 32 bits" % text)
            return int32(value)
        if text.startswith('"'):
            return re.sub(r"\\(.)", _escaped, text[1:-1])
        name = self._name(text)
        if self._unheld(name):
            # The screen does not hold it: a typed line meets an invalid
            # variable, and event code reads 0, whatever the page file says.
            if self._levels == 0:
                raise KeyError(name)
            return 0
        if name in EDITOR_COLOURS and name not in self.values:
            return EDITOR_COLOURS[name]
        if name == "rand" and self.screen is not None:
            return self.screen.random(*self.values.get("rand range", (0, 2 ** 31 - 1)))
        if name == "usize" or BUFFER_BYTE.fullmatch(name):
            return self._buffer_read(name)
        value = self._value(name)
        if name in GPIO_VARIABLES:
            self._record("gpio", ("read", name, value))
        return value

    def _value(self, name: str):
        """Returns the value of `name`, as code reads it. Raises
        ValueNotGiven when it has none."""
        try:
            return self.values[name]
        except KeyError:
            raise ValueNotGiven(name) from None

    def _unheld(self, name: str) -> bool:
        """Returns whether `name` is an attribute the screen does not hold,
        though code may name it (editor_limits.screen_holds), by the
        screen's series and its component's `type`; never without a series,
        as in a test run."""
        if self.series is None:
            return False
        component, _, attribute = name.rpartition(".")
        type_name = TYPE_NAMES.get(self._type_of(component))
        return type_name is not None and not screen_holds(type_name, attribute, self.series)

    def _name(self, text: str) -> str:
        """Returns the key in `values` of a name as the code writes it. On page
        main, `main.t0.txt` gives "t0.txt". Each index is computed: `va[n0.val]`
        gives "va[2]" when n0.val is 2. Raises ScreenRefusal for an attribute
        a component of the page lacks, reached through the screen's arrays."""
        if self.own_page:
            text = self.own_page.sub("", text)
        name = re.sub(r"\[([^\]]*)\]", lambda match: "[%d]" % self._chain(match[1]), text)
        if self.screen is not None and "]." in name:
            # The screen's arrays: a page by its index, a component by its ID.
            resolved = self.screen.by_index(name, self)
            reached = resolved or name
            component, _, attribute = reached.rpartition(".")
            # An attribute a component the page has lacks, or that the
            # screen does not hold, which the build cannot check here: the
            # screen answers an invalid variable, and the event goes on.
            if component + ".type" in self.values and (reached not in self.values
                                                       or self._unheld(reached)):
                raise ScreenRefusal(_INVALID_VARIABLE, "%s has no %s" % (component, attribute))
            # Of another page, only the components of global scope are held.
            # For one that is not, and for the page itself, the Editor's
            # simulator answered an invalid variable too.
            if (resolved is not None and "." in component
                    and component + ".type" not in self.values):
                raise ScreenRefusal(_INVALID_VARIABLE, "%s is on another page and not of "
                                                       "global scope" % component)
            return reached
        return name


def _escaped(match) -> str:
    """Returns what the escape `match` (a backslash, then its character)
    stands for in a quoted text, as the screen stores it (SCREEN_ESCAPES)."""
    if match[1] not in SCREEN_ESCAPES:
        # The Editor's compile refused `\q` ("Improper use of escape
        # characters"), and its simulator answered `\q`, `\n`, and `\t` typed
        # 0x20; the others it lacks are taken to be refused alike.
        raise CompileRefusal(_INVALID_ESCAPE, "the escape \\%s is not one the screen reads"
                             % match[1])
    return SCREEN_ESCAPES[match[1]]


@functools.lru_cache(maxsize=2048)
def _parsed(lines: tuple, places: tuple) -> tuple:
    """Returns the ops of `lines` of Editor code (_flattened), `places` giving
    the place of each line (or None). Comments and blank lines are skipped.
    Braces must balance.

    Tests run the same events many times, so the parsed form of each is kept,
    for the lines run most recently. It is built of tuples, so running it
    cannot change it."""
    kept = [(split_line(line, 0)[1], place)
            for line, place in zip(lines, places or [None] * len(lines))]
    kept = [(code, place) for code, place in kept if code]
    code = [line for line, _ in kept] + ["}"]
    statements, end = _block(code, [place for _, place in kept] + [None], 0)
    if end != len(code) - 1:
        raise _unreadable_line("unbalanced braces")
    return _flattened(statements)


def _flattened(statements: tuple) -> tuple:
    """Returns an event's statements (_block) as lines with jumps, as the
    screen runs them: a tuple of ops, which _execute runs from the first.
    An op is a tuple, its first item what it does:
      - ("line", code, place): runs a line of code.
      - ("test", condition, otherwise, place): goes on to the next op when
        `condition` holds, else to the op `otherwise`, as an if's branch or a
        loop's condition does.
      - ("jump", to): goes on at the op `to`, as an if's branch does past
        the branches after it.
      - ("enter", loop, start, place): a while or for loop entered by its
        line: its count of turns from 0, then its start.
      - ("turn", loop, step, test, place): the end of a loop's block: its
        step, a turn counted, then its test again.
      - ("goto", label, place): goes on at the op after the label.
      - ("return", place): ends the event.
    A label is no op. A loop's places record a step as its line ran before:
    as it is entered, and before each turn's test but the first. Raises
    RefusedCode for a goto whose label the event lacks, and for a label
    twice in one event, whatever block it is in, as the Editor refused them
    as it compiled ("nofind mark", "repeated mark")."""
    ops, labels, gotos = [], {}, []
    loops = itertools.count()

    def add(statements: tuple):
        for statement in statements:
            if statement[0] == "simple":
                _, code, place = statement
                label = LABEL.fullmatch(code)
                if label:
                    if label[1] in labels:
                        raise _placed(RefusedCode("the label %s twice" % label[1]), place)
                    labels[label[1]] = len(ops)
                elif goto_label(code) is not None:
                    gotos.append(len(ops))
                    ops.append(("goto", goto_label(code), place))
                elif code == "return":
                    ops.append(("return", place))
                else:
                    ops.append(("line", code, place))
            elif statement[0] == "if":
                past = []
                for condition, body, place in statement[1]:
                    test = len(ops)
                    ops.append(None)
                    add(body)
                    past.append(len(ops))
                    ops.append(None)
                    ops[test] = ("test", condition, len(ops), place)
                add(statement[2])
                for jump in past:
                    ops[jump] = ("jump", len(ops))
            else:
                _, start, condition, step, body, place = statement
                loop = next(loops)
                ops.append(("enter", loop, start, place))
                test = len(ops)
                ops.append(None)
                add(body)
                ops.append(("turn", loop, step, test, place))
                # The first turn's test records no step: entering the loop did.
                ops[test] = ("test", condition, len(ops), None)

    add(statements)
    for index in gotos:
        _, name, place = ops[index]
        if name not in labels:
            raise _placed(RefusedCode("no label %s in this event" % name), place)
        ops[index] = ("goto", labels[name], place)
    return tuple(ops)


def _block(lines: list, places: list, position: int) -> tuple:
    """Returns the statements of `lines` from `position` up to the `}` that
    closes them, and that `}`'s position. A statement is ("simple", line,
    place), ("if", ((condition, body, place), ...), else body), or ("for",
    start, condition, step, body, place). A while loop is a for loop with no
    start or step. A place is the line's, from `places`, for the recorder."""
    statements = []
    while not lines[position].startswith("}"):
        line, place = lines[position], places[position]
        if line.startswith("if("):
            branches, else_body = [], ()
            # The line heading the branch read: the if, then each else if.
            condition, head = line[3:-1], line
            while True:
                if lines[position + 1] != "{":
                    raise _placed(_unreadable_line(head), place)
                body, end = _block(lines, places, position + 2)
                branches.append((condition, body, place))
                position = end
                close, place = lines[position], places[position]
                if close.startswith("}else if("):
                    condition, head = close[9:-1], close
                    continue
                if close == "}else":
                    if lines[position + 1] != "{":
                        raise _placed(_unreadable_line(close), place)
                    else_body, position = _block(lines, places, position + 2)
                    if lines[position] != "}":
                        raise _placed(_unreadable_line(close), place)
                elif close != "}":
                    raise _placed(_unreadable_line(close), place)
                break
            statements.append(("if", tuple(branches), else_body))
        elif line.startswith("while(") or line.startswith("for("):
            if lines[position + 1] != "{":
                raise _placed(_unreadable_line(line), place)
            body, position = _block(lines, places, position + 2)
            if lines[position] != "}":
                raise _placed(_unreadable_line(line), place)
            if line.startswith("while("):
                statements.append(("for", "", line[6:-1], "", body, place))
            else:
                start, condition, step = line[4:-1].split(";")
                up_to_a_call = _FOR_S_START_UP_TO_A_CALL.match(start)
                if up_to_a_call is not None:
                    start = up_to_a_call.group(1)
                statements.append(("for", start, condition, step, body, place))
        else:
            statements.append(("simple", line, place))
        position += 1
    return tuple(statements), position


@functools.cache
def _kept_by(object_type, attribute: str):
    """The description saying what a component of `object_type`, a type
    number, keeps of a number stored in `attribute`; None for the page, whose
    own attributes keep any number, and for a type not known. Read once for
    each, as every store asks."""
    type_name = TYPE_NAMES.get(object_type)
    if type_name is None or type_name == "page":
        return None
    return describe(type_name, attribute)


def _on_no_card(path) -> bool:
    """Whether `path`, the path a file command was given, is neither on an
    SD card nor in ram/, the screen's memory. Only the start of the path
    decides, so a path on `sd0/` is on a card whether or not the simulation
    gave that card a folder."""
    return not (isinstance(path, str)
                and (ram_files.is_ram_path(path) or card_of(path) is not None))


def _is_data_record(component: str, values: dict) -> bool:
    """Whether `component` is a data record: the one type with an `insert`,
    its method's place."""
    return component + ".insert" in values


# covx's forms of a number as text: 0 decimal, 1 with commas between
# thousands, 2 hexadecimal.
_COVX_FORMS = (0, 1, 2)
# The most characters covx writes, a minus sign aside, in decimal and with
# commas, and in hexadecimal, whatever length code asks for, as the Nextion
# Editor's simulator stopped them.
_COVX_MOST_DIGITS, _COVX_MOST_HEX_DIGITS = 15, 8


def _covx_text(value: int, length: int, form: int):
    """Returns the text covx makes of the number `value` in its form `form`;
    None where the screen leaves the text as it was. A length other than 0
    keeps that many characters from the left, or pads with zeros on the
    left up to it.
      - Decimal and with commas: a minus sign goes in front, beyond the
        length. With commas, the length counts the commas, and padding adds
        zeros, not commas: 1234567 at 4 is "1,23", and 5 at 4 "0005". A
        length past 15 counts as 15 (_COVX_MOST_DIGITS).
      - Hexadecimal: the number's 32 bits, in capitals, in whole bytes at
        least: 5 is "05", and -1 "FFFFFFFF". An odd length, not a whole
        number of bytes, fails: the screen answers 0x1B. An even length
        past 8 counts as 8, the 32 bits' digits."""
    if form == 2:
        if length % 2:
            return None
        length = min(length, _COVX_MOST_HEX_DIGITS)
        digits = "%X" % (value & 0xFFFFFFFF)
        digits = digits.rjust(len(digits) + len(digits) % 2, "0")
        return digits[:length].rjust(length, "0") if length else digits
    digits = "{:,}".format(abs(value)) if form == 1 else str(abs(value))
    if length:
        length = min(length, _COVX_MOST_DIGITS)
        digits = digits[:length].rjust(length, "0")
    return ("-" if value < 0 else "") + digits


def _arguments(text: str) -> list:
    """Returns a command's arguments, split at commas outside strings."""
    return [part for part in re.findall(r'"(?:\\.|[^"\\])*"|[^,]+', text)]
