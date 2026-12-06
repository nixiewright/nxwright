"""Writes the two lists of bugs in nxwright's NEXTION_BUGS.md from the two
modules that the probes read, so that the document and the probes stay in
step:

- the Nextion Editor's bugs, from tools/tft/probing/matched_editor_bugs.py
- the bugs in the screen's firmware, from
  tools/screen/matched_firmware_bugs.py

Only the two blocks between the document's markers are written. The rest of
the file is edited by hand.

Run the script from nxwright's folder after changing either module:

    python -m tools.nextion_bugs

tests/test_nextion_bugs.py fails while a block is out of date.
"""
from pathlib import Path

from tools.screen import matched_firmware_bugs
from tools.tft.probing import matched_editor_bugs

DOCUMENT = Path(__file__).resolve().parent.parent / "NEXTION_BUGS.md"
_START = ("<!-- %s: start (written by `python -m tools.nextion_bugs`; edit %s "
          "instead) -->")
_END = "<!-- %s: end -->"


def editor_block() -> str:
    """Returns the block of the Nextion Editor's bugs, markers included:
    each bug's title as a heading, what the Nextion Editor does, then what
    nxlang does."""
    parts = []
    for bug in matched_editor_bugs.BUGS:
        parts += ["### %s" % bug.title, "", bug.what, "", "**In nxlang:** %s" % bug.in_nxlang, ""]
    return _block("editor-bugs", "tools/tft/probing/matched_editor_bugs.py", parts)


def firmware_block() -> str:
    """Returns the block of the bugs in the screen's firmware, markers
    included: each bug's title as a heading, then what the screen does."""
    parts = []
    for bug in matched_firmware_bugs.BUGS:
        parts += ["### %s" % bug.title, "", bug.what, ""]
    return _block("firmware-bugs", "tools/screen/matched_firmware_bugs.py", parts)


def with_bugs(text: str) -> str:
    """Returns `text`, the document, with its two blocks rewritten and the
    rest unchanged. Raises ValueError unless `text` has both markers of each
    block, the start marker before the end marker."""
    for block in (editor_block(), firmware_block()):
        start_marker, end_marker = block.splitlines()[0], block.splitlines()[-1]
        start = text.find(start_marker)
        end = text.find(end_marker)
        if start < 0 or end < start:
            raise ValueError("NEXTION_BUGS.md must contain the line\n%s\nand, below that "
                             "line, the line\n%s" % (start_marker, end_marker))
        text = text[:start] + block + text[end + len(end_marker):]
    return text


def _block(name: str, source: str, parts: list) -> str:
    """Returns a block: the lines `parts` between the two markers named
    `name`. `source` is the file that the first marker says to edit."""
    return "\n".join([_START % (name, source), "", *parts, _END % name])


def main():
    text = DOCUMENT.read_text(encoding="utf-8")
    written = with_bugs(text)
    if written == text:
        print("The lists in NEXTION_BUGS.md are up to date")
        return
    DOCUMENT.write_text(written, encoding="utf-8", newline="\n")
    print("Wrote the lists in NEXTION_BUGS.md")


if __name__ == "__main__":
    main()
