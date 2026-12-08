"""turn a TFT file back into a source folder

  nxwright decompile <file.tft> <folder> [--continue-unconfirmed]

Writes the source folder of the TFT file into <folder>, which must be new
or empty.

For a file made by the Nextion Editor 1.68.2 or the TJC Editor 1.68.3, the
command checks the folder before it writes anything into <folder>. This
round trip check compiles the folder back into a TFT file, with the
original file's own firmware, and compares the two files: their pages,
components, int variables, macros, and code, the pixels of their pictures,
the characters of their fonts, and every other byte outside the names. If
the two files match, the check confirms the folder, and the command writes
it.

The check does not confirm the folder if the two files differ, or if the
folder cannot be compiled, for example because it has a line of code that
nxwright has no rule for. The folder still contains what the command read
from the file, so the command does not fail. It prints a warning, with
each difference or the reason the folder could not be compiled, then
prompts "Go on anyway? [y/N]" before it writes anything:

  - y writes the folder, and exits with 0;
  - n, or an empty answer, writes nothing, and exits with 1;
  - if there is no terminal to prompt at, for example in a script, or if
    the input ends at the prompt, the command writes nothing, and exits
    with 3.

--continue-unconfirmed writes an unconfirmed folder without prompting.

Pictures are compared by their pixels, and fonts by their characters,
because nxwright may compress a picture, or encode a font's glyphs, into
different bytes than the original file has. A folder that the check
confirms therefore compiles into a file that the screen shows the same
way, although the bytes of its pictures and fonts may differ.

The file does not keep the names of its pages, components, int variables,
and macros, only a checksum of each. The command recovers a name when it
finds a candidate with the same checksum: a default name that the Nextion
Editor or nxwright gives, or text in the file's code, such as the page's
name in `page settings`. Everything else gets a readable name, such as
text3 for the text component of ID 3, and the command lists these names
with what each one belongs to. A readable name does not have the
original's checksum, so the check compares names by their text, and does
not compare the file's checksum, which covers the names.

nxwright also knows how older versions lay out their files, from 1.60.1 on
for the Nextion Editor and from 1.60.2 on for the TJC Editor, so it
decompiles their files too. nxwright compiles only with the firmware of the
Nextion Editor 1.68.2 and the TJC Editor 1.68.3, so the command cannot check
the folder of such a file, and writes it with a warning that the round trip
check is disabled.

If the file has a component of a type nxwright does not know, the command
keeps it in its page file as the TFT file stores it, marked
`undecoded = true`, and warns about it. It can do this only in files of the
P and E series made by release 1.65 or later of either editor, and fails on
such a component in any other file. nxwright cannot build the component, so
the command writes the folder without the round trip check, and you must
remove or replace the component before you build the folder.

The command fails on a file made by a Nextion Editor older than 1.60.1 or
later than 1.68.2, or by a TJC Editor older than 1.60.2 or later than
1.68.3. It also fails on a file for the TJC series X2 made by a TJC Editor
older than 1.64.1, or for X7 made by one older than 1.66.1. A version later
than those it reads may number its commands differently, and the round trip
check would not catch that, because code read with the wrong numbers
compiles back into the same bytes.

The command exits with:

  - 1 when the file cannot be read or decompiled, the folder cannot be
    written, or the answer at the prompt is no.
  - 2 when <folder> is a file, or contains files.
  - 3 when the check did not confirm the folder, and the command could not
    prompt: there was no terminal, or the input ended at the prompt.
"""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile

from nxwright import NxwrightError

from nxwright.tft.commands.compile import at_terminal
from nxwright.tft.decompiling.round_trip import round_trip

# The exit codes: a file that cannot be decompiled, a folder that cannot be
# written, or a folder the round trip did not confirm that the user chose
# not to write; a folder that is not empty; and a folder the round trip did
# not confirm, not written as there was nobody to prompt. A script can then
# tell the last from a refusal, as extract's code 3 in nxwright does.
_FAILED, _FOLDER_NOT_EMPTY, _NO_ANSWER = 1, 2, 3
# How many characters of a value a difference shows, as a piece of the file
# may be long.
_MOST_SHOWN = 80


def main(arguments: list) -> int:
    parser = argparse.ArgumentParser(prog="nxwright decompile",
                                     description="Turns a TFT file back into a source folder, "
                                     "checked by compiling it again.")
    parser.add_argument("file", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--continue-unconfirmed", action="store_true",
                        help="write a folder the round trip did not confirm without prompting")
    options = parser.parse_args(arguments)
    if options.folder.exists() and (not options.folder.is_dir()
                                    or any(options.folder.iterdir())):
        print("nxwright decompile: %s is not an empty folder; nothing was written" % options.folder,
              file=sys.stderr)
        return _FOLDER_NOT_EMPTY
    with tempfile.TemporaryDirectory(prefix="nxwright-decompile-") as scratch:
        written = Path(scratch) / "folder"
        try:
            result = round_trip(options.file.read_bytes(), str(options.file), written)
        except (OSError, NxwrightError) as error:
            print("nxwright decompile: %s" % error, file=sys.stderr)
            return _FAILED
        if result.warning:
            print("nxwright decompile: warning: %s" % result.warning, file=sys.stderr)
        for page, name, type_number in result.undecoded:
            print("nxwright decompile: warning: component `%s.%s` is of type %d, which nxwright "
                  "does not know. Remove it, or replace it with a component nxwright knows, "
                  "before you build the folder." % (page, name, type_number), file=sys.stderr)
        if result.undecoded:
            print("nxwright decompile: warning: the round trip check is disabled, because the "
                  "folder has components of a type nxwright does not know", file=sys.stderr)
        _print_names(result.names)
        confirmed = result.unchecked_reason is None and not result.mismatches
        if not confirmed:
            _warn_unconfirmed(result, options.file)
            if not options.continue_unconfirmed:
                stopped = _stop_unless_user_goes_on()
                if stopped is not None:
                    return stopped
        try:
            shutil.copytree(written, options.folder, dirs_exist_ok=True)
        except OSError as error:
            print("nxwright decompile: %s" % error, file=sys.stderr)
            return _FAILED
    if confirmed and result.again is not None:
        print("nxwright decompile: wrote %s, which compiles into a file of the same content as %s"
              % (options.folder, options.file))
    else:
        print("nxwright decompile: wrote %s" % options.folder)
    return 0


def _warn_unconfirmed(result, file: Path):
    """Prints why the round trip `result` did not confirm the folder: the
    refusal that kept it from being compiled again, or each difference
    between `file` and the file compiled again."""
    if result.unchecked_reason is not None:
        print("nxwright decompile: warning: the round trip could not check the folder: %s"
              % result.unchecked_reason, file=sys.stderr)
        return
    print("nxwright decompile: warning: the folder compiles into a file that differs from %s:"
          % file, file=sys.stderr)
    for mismatch in result.mismatches:
        print("  %s: %s in %s, %s compiled again" % (
            mismatch.where, _shown(mismatch.original), file, _shown(mismatch.again)),
            file=sys.stderr)


def _stop_unless_user_goes_on():
    """Prompts the user whether to write a folder the round trip did not
    confirm, as nxwright's extract does (cli.py, go_on_past).
    Returns None when they choose to go on, or else the exit code, having
    said why nothing was written."""
    why = "there was no terminal to prompt at"
    question = "Go on anyway?"
    while at_terminal():
        try:
            answer = input(question + " [y/N]: ").strip().lower()
        except EOFError:
            why = "the input ended at the prompt"
            break
        if answer in ("y", "yes"):
            return None
        if answer in ("", "n", "no"):
            print("nxwright decompile: stopped; nothing was written", file=sys.stderr)
            return _FAILED
        print('Invalid answer to "%s": %s. Valid answers: y, n' % (question, answer))
    print("nxwright decompile: %s, so nothing was written. Pass --continue-unconfirmed to write "
          "this folder." % why, file=sys.stderr)
    return _NO_ANSWER


def _print_names(names: list):
    """Prints each name no guess matched, which the folder gives a readable
    name, and what it names, or nothing when every name matched. `names`
    is RoundTrip's: [(key, Name)], a key ("page", page ID), ("object", page
    ID, object ID), ("int", name), or ("macro", name)."""
    if not names:
        return
    print("%d names matched no guess, and have readable names in the folder:" % len(names))
    for key, name in names:
        print("  %s: %s" % (name.text, _owner(key)))


def _owner(key: tuple) -> str:
    """Returns what the name of `key` names, in words."""
    kind = key[0]
    if kind == "page":
        return "page %d" % key[1]
    if kind == "object":
        return "object %d of page %d" % (key[2], key[1])
    return "an int variable of program.s" if kind == "int" else "a macro"


def _shown(value) -> str:
    """Returns `value` as a difference shows it: its repr, cut to
    _MOST_SHOWN characters."""
    text = repr(value)
    return text if len(text) <= _MOST_SHOWN else text[:_MOST_SHOWN] + "..."
