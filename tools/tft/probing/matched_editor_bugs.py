"""The Nextion Editor's bugs that nxwright matches on purpose, each with the
probes that show it.

In strict Nextion syntax, nxwright does what the Nextion Editor does, even
where that is a bug, so that both compile a project into the same file.
Run the module's probes against each new release of the Nextion Editor, to
see whether the release fixed one of the bugs. When a probe no longer
matches, the release may have fixed its bug, and nxwright should stop
matching it. See tools/tft/README.md, Moving to a new release of the
Nextion Editor, for how to run the probes.

Most of the probes compare the TFT file that the Nextion Editor writes with
nxwright's. Some bugs give no file to compare, because the Nextion Editor
rejects code that ought to compile, and nxwright's build rejects it too. The
probe of such a bug is a rejection probe, which matches while the Nextion
Editor still rejects the code with the error that the probe expects
(copied_rejections.py).

NEXTION_BUGS.md, in nxwright's folder, lists these bugs for the people who
use nxwright. tools/nextion_bugs.py writes that list from this module.

The module takes its probes from other modules. Its name does not end in
"_probes", so that anything reading every probe module, such as
`tools.tft.probe run --all`, skips it and finds each probe only once.
"""
from dataclasses import dataclass

from tools.tft.probing import (copied_rejections, device_and_buffer_command_probes, e_probes,
                               f_probes, indirect_probes, k_probes, other_attribute_probes,
                               overlap_probes, p_probes, statement_probes, text_command_probes,
                               text_room_probes)


@dataclass(frozen=True)
class EditorBug:
    """A bug in the Nextion Editor that nxwright matches.

    - title: the bug in a few words. In NEXTION_BUGS.md, it is the bug's
      heading.
    - what: what the Nextion Editor does, with an example.
    - in_nxlang: what nxwright does with the same code in nxlang. In
      NEXTION_BUGS.md, it follows the words "In nxlang:".
    - matched_in: the code that matches the bug, which is the code to
      change once the Nextion Editor fixes the bug. Each item is a pair of
      a file's path, relative to nxwright's folder, and the name of a
      function or a constant in that file.
    - probes: the names of the probes that show the bug.
    """
    title: str
    what: str
    in_nxlang: str
    matched_in: tuple
    probes: tuple


BUGS = [
    EditorBug(
        title="A `for` loses the method call in its first part",
        what="The Nextion Editor compiles the first part of a `for` only up to the parentheses "
             "of its first method call. It writes `for(sys0=fs0.close();sys0<1;sys0++)` with "
             "`sys0=fs0.close` as its first part, so the screen reads the method as an "
             "attribute and does not call it. Whatever follows the call is lost too: "
             "`sys0=fs0.open(t0.txt)+1` becomes `sys0=fs0.open`.",
        in_nxlang="The call runs. When the first part of an nxlang `for` has a method call, "
                  "nxwright compiles the `for` into that first part, followed by a `while` "
                  "loop.",
        matched_in=(("nxwright/tft/instructions/for_statement.py", "_start_as_written"),
                    ("nxwright/testing/editor_machine.py", "_FOR_S_START_UP_TO_A_CALL")),
        probes=("p-file-stream-calls-in-a-for-s-start", "e-file-stream-calls-in-a-for-s-start")),
    EditorBug(
        title="The memory kept for a text is not cleared",
        what="The Nextion Editor does not clear the bytes kept for a text in a page's "
             "memory. The bytes that it does not write keep the values that an earlier page, "
             "or the int variables, put in the same place. For example, "
             "on the Intelligent series, if page0 has the text \"ABCDEFGHIJ\" and page1 has the "
             "text \"Hi\" in the same place, the Nextion Editor writes page1's text as \"Hi\", a "
             "zero byte, then \"DEFGHIJ\".",
        in_nxlang="The language makes no difference, because the bug is in a page's memory.",
        matched_in=(("nxwright/tft/frame.py", "_through_the_scratch_image"),),
        probes=("room-text-over-a-full-page", "room-qr-code-over-the-int-area",
                "p-text-rooms-across-pages")),
    EditorBug(
        title="An attribute reached through `b[]` is not checked",
        what="The Nextion Editor does not check the name or the kind of an attribute reached "
             "through `b[]`, whether code can change it, or whether the component exists. "
             "`b[1].foo=5` compiles although no component has a `foo` attribute, "
             "`b[2].val=\"a\"` compiles although it puts text in a number, `b[1].id=5` compiles "
             "although code cannot change an `id`, and `b[1000].txt=\"a\"` compiles on a page of "
             "four objects.",
        in_nxlang="When the index is a number, as in `b[1].hig=5`, the build fails if the "
                  "component of that ID has no `hig` attribute. If the index is anything else, "
                  "as in `b[sys0].foo=5`, the build cannot tell which component the line will "
                  "reach, so it fails only if no component type has the attribute. The build "
                  "also fails if the line puts text in a number, as in "
                  "`b[2].val=\"a\"`, sets an attribute that code cannot change, as in "
                  "`b[1].id=5`, or gives an ID that does not exist on the page, as in "
                  "`b[1000].txt=\"a\"`.",
        matched_in=(("nxwright/tft/statements.py", "indirect_covered"),),
        probes=("indirect-assignments", "indirect-indexes",
                "indirect-writes-to-attributes-code-cannot-change",
                "k-indirect-writes-to-attributes-code-cannot-change",
                "f-indirect-writes-to-attributes-code-cannot-change")),
    EditorBug(
        title="A number past 32 bits is cut without an error",
        what="The Nextion Editor writes only the low 32 bits of a number that does not fit "
             "in 32 bits, and does not report an error. `sys0=4294967296` sets `sys0` to 0, and "
             "`page 2147483648` is written as page -2147483648.",
        in_nxlang="The number is cut to its low 32 bits too, as in C, and `nxwright check` "
                  "warns about it.",
        matched_in=(("nxwright/tft/statements.py", "_operand"),),
        probes=("statements-numbers-past-32-bits",)),
    EditorBug(
        title="A command can write to an attribute that an assignment cannot set",
        what="The Nextion Editor lets a command write to an attribute that an assignment "
             "cannot set. It rejects `s0.id=5` (\"Assignment operation failed\"), but compiles "
             "`strlen t0.txt,s0.id`, which writes to `s0.id`. It also compiles "
             "`ucopy tc0.val,0,2,0`, which writes to a touch capture's `val`.",
        in_nxlang="The build fails on `strlen t0.txt,s0.id` and on `ucopy tc0.val,0,2,0`.",
        matched_in=(("nxwright/tft/instructions/text_commands.py", "_covered"),
                    ("nxwright/tft/instructions/device_and_buffer_commands.py", "_covered")),
        probes=("text-commands-other-attributes-as-destinations",
                "device-and-buffer-commands-touch-capture-val")),
    EditorBug(
        title="A command can store its result in a plain number",
        what="The Nextion Editor accepts a plain number, such as `5`, as the argument "
             "in which a command stores its result, although the command then has nowhere to "
             "store that result. `strlen t1.txt,5` compiles, and so does "
             "`findfile \"sd0/a.txt\",5` on the Intelligent series.",
        in_nxlang="The build fails on `strlen t1.txt,5`, and on any other command whose "
                  "result would go in a number or a quoted text.",
        matched_in=(("nxwright/tft/instructions/text_commands.py", "_covered"),
                    ("nxwright/tft/instructions/file_commands.py", "_covered")),
        probes=("text-commands-operands", "p-commands-p-has-files-of-any-kind")),
    EditorBug(
        title="Code can read attributes that the screen's series does not have",
        what="The Nextion Editor compiles code that reads a component's `aph`, `drag`, "
             "`effect`, `first`, `time`, or `key`, or a page's own `aph` or `drag`, for the "
             "Basic, Enhanced, and Discovery series, although those series have none of these "
             "attributes. On a Discovery screen, each of these reads gave 0 when the line used "
             "the name of the component or the page, as in `sys0=t0.aph`, whatever value the "
             "project had set. Only the read of a page's own `drag` was not tried.",
        in_nxlang="A line that reads one of these attributes with the name of its component "
                  "or page, as in `sys0=t0.aph`, builds too, and `nxwright check` warns that "
                  "the read gives 0. A read of a page's own `drag` gets no warning. The build "
                  "fails when the read goes through `b[]`, as in `sys0=b[1].aph`, because the "
                  "screen sends an error code for that read and does not store a value.",
        matched_in=(("nxwright/tft/component_types/__init__.py", "code_entry"),),
        probes=("other-attributes-read", "k-other-attributes-read", "f-other-attributes-read",
                "other-attributes-read-of-drag-and-effect",
                "k-other-attributes-read-of-drag-and-effect",
                "f-other-attributes-read-of-drag-and-effect",
                "other-attributes-read-with-an-effect",
                "k-other-attributes-read-with-an-effect",
                "f-other-attributes-read-with-an-effect",
                "other-attributes-read-of-key-and-the-page-s-aph",
                "k-other-attributes-read-of-key-and-the-page-s-aph",
                "f-other-attributes-read-of-key-and-the-page-s-aph")),
    EditorBug(
        title="The screen redraws components that do not overlap",
        what="The Nextion Editor can make the screen redraw a component together with "
             "components that it does not overlap, and redraw the same component twice. If "
             "texts 1 to 4 form a chain in which each text overlaps only its neighbours, the "
             "screen redraws texts 3, 2, 1, 2, and 3 whenever it redraws text 4.",
        in_nxlang="The language makes no difference, because the bug depends on where a "
                  "page's components are.",
        matched_in=(("nxwright/tft/overlaps.py", "refreshed"),),
        probes=("overlap-chain-1-2-3-4",)),
    EditorBug(
        title="In shift-jis, a half-width katakana before a closing quote is rejected",
        what="In shift-jis, the Nextion Editor reads a quoted text two bytes at a time, "
             "although a half-width katakana, such as ｱ, is a single byte. It rejects "
             "`t0.txt=\"aｱ\"` (\"Invalid Variables\"), because it reads ｱ and the closing quote "
             "as one pair.",
        in_nxlang="The line is rejected too. In either language, the text compiles with "
                  "another character after the katakana, as in `t0.txt=\"ｱa\"`.",
        matched_in=(("nxwright/language/code_checks.py", "_check_texts_in_pairs"),),
        probes=("rejection-half-width-katakana-before-the-closing-quote",)),
    EditorBug(
        title="In a condition, a text whose last byte is 0x5C is rejected",
        what="In a condition, the Nextion Editor reads a text once more, one byte at a time, "
             "and takes each 0x5C byte for a backslash, even when that byte is the second byte of "
             "a character. It rejects `if(t0.txt==\"表\")` in shift-jis (\"Invalid number of "
             "arguments\"), because 表 ends in 0x5C, which then escapes the closing quote. The "
             "same happens to a text before a comma in the arguments of `prints`, `spstr`, "
             "`strlen`, `btlen`, and `crcputs`.",
        in_nxlang="In an event, the line compiles, because nxwright puts such a text into a "
                  "temporary variable first. In `program.nx`, the line is rejected too.",
        matched_in=(("nxwright/language/code_checks.py", "_check_texts_byte_by_byte"),),
        probes=("rejection-text-ending-in-0x5c-in-a-condition",)),
    EditorBug(
        title="In a condition, a text that ends in an escaped backslash is rejected",
        what="In a condition, the Nextion Editor rejects a text that ends in an escaped "
             "backslash, as in `if(t0.txt==\"a\\\\\")` (\"SYNTAX ERROR\"). It compiles "
             "such a text outside a condition, as in `t0.txt=\"\\\\\"`.",
        in_nxlang="In an event, the line compiles, because nxwright puts such a text into a "
                  "temporary variable first. In `program.nx`, the line is rejected too.",
        matched_in=(("nxwright/language/code_checks.py", "_check_condition_texts"),),
        probes=("rejection-escaped-backslash-ending-a-text-in-a-condition",)),
]

# The modules that the bugs' probes are in.
_MODULES = (text_room_probes, indirect_probes, statement_probes, text_command_probes,
            device_and_buffer_command_probes, other_attribute_probes, overlap_probes,
            k_probes, f_probes, p_probes, e_probes, copied_rejections)


def _probes() -> list:
    """Returns the probes that the bugs list, in the bugs' order."""
    named = {probe.name: probe for module in _MODULES for probe in module.PROBES}
    return [named[name] for bug in BUGS for name in bug.probes]


PROBES = _probes()
