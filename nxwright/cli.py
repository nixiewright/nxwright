"""The nxwright command, with one subcommand per tool.

Installed, it runs as `nxwright <subcommand>`; from a checkout, as
`python run.py <subcommand>`, or `python -m nxwright <subcommand>`.
`nxwright <subcommand> --help` describes each subcommand.

Exit codes: 0 when the subcommand succeeded, 1 when it failed (the message
says why), and 2 when its arguments are wrong. The subcommands on TFT files
have more, such as 3 when they could not prompt for an answer. Each one's
module docstring lists them (tft/commands/).

The language server, the debug adapter, the MCP server, and the test runner
are imported by the subcommands that run them. No other subcommand uses
them, and importing them at the top of this module would more than double
the time every subcommand takes to start.
"""
import argparse
import importlib
import json
import os
from pathlib import Path
import sys
import unittest

from nxwright import NxwrightError, installed_version, place_text
from nxwright.project.device_settings import (DEFAULT_ENCODING, ENCODINGS, DeviceSettings,
                                              password_hash)
from nxwright.project.dump_folder import is_dump_folder
from nxwright.project.dumper import ProjectDumper, replace_dump
from nxwright.project.media_files import CARD_PICTURE_QUALITIES
from nxwright.project.page_file import write_page_file
from nxwright.project.project_writer import ProjectWriter
from nxwright.project.replacing import is_page_file, is_project_file
from nxwright.project.screen_copy import ROTATIONS
from nxwright.project.screen_models import MODELS, model_named
from nxwright.project.zi_font import GRID_ENCODINGS, font_facts
from nxwright.source.defines import DEFINE_OPTION, define_arguments, overriding_defines
from nxwright.source.brand_switch import NoAnswer, chosen_model
from nxwright.source.device_change import change_device
from nxwright.source.folder_check import check_folder
from nxwright.source.formatting import format_folder
from nxwright.source.generate import CPP, CPP_LIBRARY, JSON, copy_library, generate
from nxwright.source.generate_cpp import EXTRAS as GENERATED_EXTRAS, LIBRARY_FOLDER
from nxwright.source.lint import ERROR, build_warnings
from nxwright.source.project_diff import diff_projects
from nxwright.source.project_files import build, extract, write_defaults
from nxwright.source.report import SHOWN_BYTES, write_report
from nxwright.source.unknown_content import (UnknownContentError, report_hint,
                                             unknown_in_project_file)
from nxwright.source.keyboards import KEYBOARD_PAGES
from nxwright.source.resource_removal import (KINDS, remove_keeping_ids, remove_resource,
                                             removal_report)
from nxwright.source.page_removal import (page_removal_report, remove_page,
                                          remove_page_keeping_ids)
from nxwright.source.page_renaming import rename_page
from nxwright.source.resource_renaming import rename_resource
from nxwright.source.resource_replacing import (OPTIONS as REPLACE_OPTIONS, current_settings,
                                                replace_resource)
from nxwright.source.source_folder import (LANGUAGES, NXLANG, add_page, folder_byte_reader,
                                           folder_lister, folder_reader, import_dump,
                                           kept_screen_copy_warnings, new_source_folder,
                                           read_app, switch_to_nxlang)
from nxwright.source.resource_adding import (VIDEO_RATE, add_animation, add_font, add_font_file,
                                             add_pictures, add_sound, add_video,
                                             write_card_pictures)
from nxwright.source.keyboard_adding import add_keyboard
from nxwright.source.emulator_adding import DEFAULT_EMULATOR, add_emulator
from nxwright.source.upgrade import upgrade
from nxwright.tft.commands import command_summary


def _run_build(arguments) -> str:
    # Checked before the overwrite prompt, so that a wrong --define fails before anything
    # is asked.
    overrides = define_arguments(arguments.define)
    if not arguments.overwrite:
        refuse_unless_replacing(arguments.output, _terminal_asker())
    with overriding_defines(overrides):
        memory = build(arguments.source_folder, arguments.output,
                       keep_backup=not arguments.no_backup, lock_pages=not arguments.no_lock)
        kept_copies = kept_screen_copy_warnings(arguments.source_folder)
        of_folder = build_warnings(read_app(arguments.source_folder),
                                   folder_reader(arguments.source_folder),
                                   arguments.source_folder)
    if memory.warning is not None:
        print("nxwright build: warning: %s" % memory.warning, file=sys.stderr)
    for warning in of_folder + kept_copies:
        print("nxwright build: warning: %s" % warning, file=sys.stderr)
    # Each page's memory, as the Editor's compile lists it. Counted without
    # what the table did not measure, it is a lower bound.
    at_least = "at least " if memory.unmeasured is not None else ""
    for page, total in memory.totals.items():
        print("%s: %s%d of %d bytes" % (page, at_least, total, memory.memory))
    return "Wrote %s" % arguments.output


def refuse_unless_replacing(output: Path, ask, kind: str = "project file",
                            made: str = "built"):
    """Raises NxwrightError unless a command may write `output`. It may if `output`
    is not of the kind `kind` ("project file", "page file", or "dump folder", which
    _REPLACEABLE tells apart), or if `ask(question)` answers that it may be replaced.
    If the answer is no, the error says that nothing was `made`, such as "built" or
    "written". Without `ask` (nobody at the terminal), or once its input ends, the
    error says to pass --overwrite. A file of another kind is left to the command,
    which fails for it."""
    if not _REPLACEABLE[kind](output):
        return
    question = "Replace the %s %s?" % (kind, output)
    while ask is not None:
        try:
            answer = ask(question + " [y/N]: ").strip().lower()
        except EOFError:
            break
        if answer in ("y", "yes"):
            return
        if answer in ("", "n", "no"):
            raise NxwrightError("%s was not replaced; nothing was %s" % (output, made))
        print('Invalid answer to "%s": %s. Valid answers: y, n' % (question, answer))
    raise NxwrightError("%s exists; pass --overwrite to replace it" % output)


# The kinds of file or folder a command replaces, and how each is told from others.
_REPLACEABLE = {"project file": is_project_file, "page file": is_page_file,
                "dump folder": is_dump_folder}
# The exit code when extract or import stops because of content that
# nxwright does not know and the next build may lose. This happens when
# there is no terminal to answer the prompt, and --continue-with-unknown was
# not given. A script can tell this stop apart from other refusals.
NO_ANSWER_EXIT_CODE = 3


class _NoAnswer(NxwrightError):
    """A refusal because nobody could answer the prompt. It exits with
    NO_ANSWER_EXIT_CODE."""
    exit_code = NO_ANSWER_EXIT_CODE


def go_on_past(error: UnknownContentError, ask, command: str):
    """Prints `error` as a warning of `command`. The error lists content that
    the next build may lose. Then prompts the user, through `ask(question)`,
    to choose whether to go on anyway. Returns if they choose to go on, and
    raises NxwrightError if they choose not to. Raises _NoAnswer if there is
    nobody to answer (`ask` is None), or if the input ends at the question."""
    print("nxwright %s: warning: %s" % (command, error), file=sys.stderr)
    question = "Go on anyway?"
    while ask is not None:
        try:
            answer = ask(question + " [y/N]: ").strip().lower()
        except EOFError:
            break
        if answer in ("y", "yes"):
            return
        if answer in ("", "n", "no"):
            raise NxwrightError("stopped; nothing was written")
        print('Invalid answer to "%s": %s. Valid answers: y, n' % (question, answer))
    raise _NoAnswer("there is no terminal to answer the prompt, so nothing was written. To "
                    "go on anyway, pass --continue-with-unknown.")


def _terminal_asker():
    """Returns `input`, to ask the user, or None when the command's input or
    output is not a terminal. input writes its question to the output, so
    with the output sent to a file, the question would not be seen."""
    return input if sys.stdin.isatty() and sys.stdout.isatty() else None


def _run_check(arguments) -> str:
    folder = arguments.source_folder
    if not (folder / "app.toml").is_file():
        raise NxwrightError("%s has no app.toml" % folder)
    result = check_folder(folder_reader(folder), lambda path: (folder / path).is_file(),
                          read_bytes=folder_byte_reader(folder), listed=folder_lister(folder))
    findings = result.findings()
    for finding in findings:
        # The place is under the folder as the user gave it, so that a
        # terminal or a code editor can open the file.
        place = place_text(finding.file, finding.line, folder) if finding.file else ""
        print("%s: %s" % (place, finding.severity) if place else finding.severity,
              finding.message, sep=": ")
    errors = sum(finding.severity == ERROR for finding in findings)
    summary = "%d errors, %d warnings" % (errors, len(findings) - errors)
    if errors:
        raise NxwrightError(summary)
    return summary


def _run_format(arguments) -> str:
    folder = arguments.source_folder
    if not (folder / "app.toml").is_file():
        raise NxwrightError("%s has no app.toml" % folder)
    changed = format_folder(folder_reader(folder))
    if arguments.check:
        for path in sorted(changed):
            print(path)
        if changed:
            raise NxwrightError("%d files would change" % len(changed))
        return "no file would change"
    for path, text in changed.items():
        (folder / path).write_text(text, encoding="utf-8", newline="\n")
    return "\n".join("Formatted %s" % path for path in sorted(changed)) or "no file changed"


def _run_new(arguments) -> str:
    ask = _terminal_asker()
    settings, language = new_folder_settings(arguments, ask)
    name = new_folder_name(arguments, ask, arguments.source_folder)
    warning = new_source_folder(arguments.source_folder, settings, language, name)
    if warning:
        print("nxwright new: warning: %s" % warning, file=sys.stderr)
    return "Started %s: %s at %d degrees, %s, in %s" % (
        arguments.source_folder, settings.model.name, settings.rotation, settings.encoding,
        language)


def new_folder_settings(arguments, ask) -> tuple:
    """Returns (DeviceSettings, language) for nxwright new, from the options,
    and from `ask(question)` for those left out. Without `ask` (nobody at the
    terminal), or once its input ends, the rotation, encoding, and language
    left out take their defaults, and a missing screen model is refused."""
    screen = arguments.screen or _asked(
        ask, "Screen model, such as NX8048P050: ", "screen model", None,
        [model.name for model in MODELS],
        ["%s  %s" % (model.name, model.specs) for model in MODELS])
    if screen is None:
        raise NxwrightError("no screen model: give one with --screen")
    rotation = arguments.rotation if arguments.rotation is not None else int(_asked(
        ask, "Rotation in degrees [0]: ", "rotation", "0",
        [str(degrees) for degrees in ROTATIONS]))
    encoding = arguments.encoding or _asked(
        ask, "Character encoding [%s]: " % DEFAULT_ENCODING, "character encoding",
        DEFAULT_ENCODING, list(ENCODINGS.values()))
    language = arguments.language or _asked(
        ask, "Language, nxlang, or nextion for strict Nextion syntax [nxlang]: ", "language",
        NXLANG, list(LANGUAGES))
    return DeviceSettings(model_named(screen), rotation, encoding), language


def new_folder_name(arguments, ask, source_folder: Path) -> str:
    """Returns the app's name for nxwright new: --name, or the answer to
    `ask(question)`, the folder's name by default, as without `ask`."""
    if arguments.name is not None:
        return arguments.name
    default = Path(source_folder).resolve().name
    if ask is not None:
        try:
            return ask("App name [%s]: " % default).strip() or default
        except EOFError:
            pass
    return default


def _asked(ask, question: str, what: str, default, choices: list, listed: list = None):
    """Asks `question` until the answer is one of `choices`, and returns that
    answer. An empty answer counts as `default`, if there is one. Without
    `ask`, or once its input ends, returns `default`. After an answer that is
    not one of `choices`, prints an error about `what`, such as "rotation",
    then lists the valid values: `choices` on one line, or each line of
    `listed` on a line of its own when `listed` is given."""
    while ask is not None:
        try:
            answer = ask(question).strip() or default
        except EOFError:
            break
        if answer in choices:
            return answer
        if answer:
            wrong = "Invalid %s: %s." % (what, answer)
        else:
            wrong = "Missing %s." % what
        if listed is None:
            print("%s Valid values: %s" % (wrong, ", ".join(choices)))
        else:
            print("\n".join([wrong + " Valid values:"] + ["  " + line for line in listed]))
    return default


def _run_font(arguments) -> str:
    # A font file is added as it is: it has its height and smoothing already.
    if arguments.font_file.suffix.lower() == ".zi":
        if (arguments.height is not None or arguments.no_smoothing
                or arguments.characters is not None or arguments.full_table):
            raise NxwrightError("a font file (.zi) is added as it is; give no height, no "
                                "--no-smoothing, no --characters, and no --full-table")
        name, warning = add_font_file(arguments.source_folder, arguments.font_file,
                                      arguments.name)
        if warning:
            print("nxwright font: warning: %s" % warning, file=sys.stderr)
        return "Added the font %s to %s" % (name, arguments.source_folder)
    if arguments.height is None:
        raise NxwrightError("a font drawn from a typeface file needs a height")
    name, warning = add_font(arguments.source_folder, arguments.font_file, arguments.height,
                             arguments.name, not arguments.no_smoothing, arguments.characters,
                             arguments.full_table)
    if warning:
        print("nxwright font: warning: %s" % warning, file=sys.stderr)
    added = "Added the font %s to %s" % (name, arguments.source_folder)
    if arguments.full_table:
        # Its table has an entry for every code point to U+FFFF.
        added += (". A font in utf-8 of a full table is at least 655 KB, whatever characters "
                  "it contains.")
    return added


def _run_animation(arguments) -> str:
    name = add_animation(arguments.source_folder, arguments.pictures, arguments.duration,
                         arguments.name)
    return "Added the animation %s to %s" % (name, arguments.source_folder)


def _run_video(arguments) -> str:
    name = add_video(arguments.source_folder, arguments.sources, arguments.rate, arguments.size,
                     arguments.start, arguments.length, arguments.name, arguments.ffmpeg)
    return "Added the video %s to %s" % (name, arguments.source_folder)


def _run_sd_picture(arguments) -> str:
    paths = write_card_pictures(arguments.pictures, arguments.output, arguments.quality,
                                arguments.rotation)
    return "Wrote %s" % ", ".join(str(path) for path in paths)


def _run_sound(arguments) -> str:
    name = add_sound(arguments.source_folder, arguments.sound, arguments.name, arguments.rate,
                     arguments.mono, arguments.ffmpeg)
    return "Added the sound %s to %s" % (name, arguments.source_folder)


def _run_keyboard(arguments) -> str:
    page, font, warning = add_keyboard(arguments.source_folder, arguments.kind,
                                       arguments.typeface, arguments.font)
    if warning:
        print("nxwright keyboard: warning: %s" % warning, file=sys.stderr)
    # A font in a two-byte encoding holds every character of its grid, which
    # makes it large, so its size is said.
    block = (Path(arguments.source_folder) / "fonts" / (font + ".zi")).read_bytes()
    if font_facts(block).encoding in GRID_ENCODINGS:
        font = "%s (%d KB)" % (font, round(len(block) / 1024))
    return "Added the keyboard page %s, with the font %s, to %s" % (page, font,
                                                                     arguments.source_folder)


def _run_picture(arguments) -> str:
    names = add_pictures(arguments.source_folder, arguments.pictures)
    return "Added the picture%s %s to %s" % ("s" if len(names) > 1 else "", ", ".join(names),
                                             arguments.source_folder)


def _run_remove(arguments) -> str:
    if arguments.report and arguments.keep_ids:
        raise NxwrightError("--report writes nothing, so it does not go with --keep-ids")
    page = arguments.kind == "page"
    if arguments.report:
        # On one line, because programs read nxwright's JSON output line by line.
        return json.dumps(page_removal_report(arguments.source_folder, arguments.name) if page
                          else removal_report(arguments.source_folder, arguments.kind,
                                              arguments.name))
    checked = arguments.checked
    if arguments.keep_ids:
        placeholder, removed, left = (
            remove_page_keeping_ids(arguments.source_folder, arguments.name, checked=checked)
            if page else remove_keeping_ids(arguments.source_folder, arguments.kind,
                                            arguments.name, checked=checked))
        lines = ["Replaced the %s %s in %s with the %s %s, deleting %s"
                 % (arguments.kind, arguments.name, arguments.source_folder,
                    "empty slot page" if page else "placeholder", placeholder,
                    ", ".join(removed) or "no file")]
    else:
        removed, left = (remove_page(arguments.source_folder, arguments.name, checked=checked)
                         if page else remove_resource(arguments.source_folder, arguments.kind,
                                                      arguments.name, checked=checked))
        lines = ["Removed the %s %s from %s: %s" % (arguments.kind, arguments.name,
                                                   arguments.source_folder,
                                                   ", ".join(removed) or "it had no files")]
    lines += ["warning: could not delete %s, which app.toml no longer lists: %s"
              % tuple(problem.split(": ", 1)) for problem in left]
    return "\n".join(lines)


def _run_replace(arguments) -> str:
    if arguments.settings:
        if arguments.files:
            raise NxwrightError("--settings writes nothing, so it takes no file")
        return json.dumps(current_settings(arguments.source_folder, arguments.kind,
                                           arguments.name))
    options = {option: getattr(arguments, option) for option in sorted(set(
        option for options in REPLACE_OPTIONS.values() for option in options))
        if getattr(arguments, option) is not None}
    name, warning, removed, left = replace_resource(arguments.source_folder, arguments.kind,
                                                    arguments.name, arguments.files,
                                                    arguments.new_name,
                                                    checked=arguments.checked, **options)
    if warning:
        print("nxwright replace: warning: %s" % warning, file=sys.stderr)
    lines = ["Replaced the %s %s in %s%s%s"
             % (arguments.kind, arguments.name, arguments.source_folder,
                " with " + name if name != arguments.name else "",
                ", deleting " + ", ".join(removed) if removed else "")]
    lines += ["warning: could not delete %s, which app.toml no longer lists: %s"
              % tuple(problem.split(": ", 1)) for problem in left]
    return "\n".join(lines)


def _run_rename(arguments) -> str:
    if arguments.kind == "page":
        written = rename_page(arguments.source_folder, arguments.name, arguments.new_name,
                              checked=arguments.checked)
    else:
        written = rename_resource(arguments.source_folder, arguments.kind, arguments.name,
                                  arguments.new_name, checked=arguments.checked)
    return "Renamed the %s %s to %s in %s, writing %s" % (
        arguments.kind, arguments.name, arguments.new_name, arguments.source_folder,
        ", ".join(written))


def _run_device(arguments) -> str:
    screen = arguments.screen
    if arguments.brand is not None:
        if (arguments.screen, arguments.rotation, arguments.encoding) != (None, None, None):
            raise NxwrightError("--brand cannot be combined with --screen, --rotation, or "
                                "--encoding")
        try:
            screen = chosen_model(arguments.source_folder, arguments.brand,
                                  _terminal_asker(), lambda line: print(line, flush=True))
        except NoAnswer as error:
            raise _NoAnswer(str(error)) from None
    # Each step as it starts, at once: a video can take a while.
    change = change_device(arguments.source_folder, screen, arguments.rotation,
                           arguments.encoding, told=lambda line: print(line, flush=True))
    if not change.written:
        return "%s already has these settings; nothing written" % arguments.source_folder
    lines = ["Wrote %s" % path for path in change.written] + change.notes
    if change.refusals:
        lines += ["The build now refuses:"] + ["  " + refusal for refusal in change.refusals]
    return "\n".join(lines)


def _run_new_page(arguments) -> str:
    page = add_page(arguments.source_folder, arguments.name)
    return "Added the page %s to %s" % (page, arguments.source_folder)


def _run_new_emulator(arguments) -> str:
    file = add_emulator(arguments.source_folder, arguments.file)
    return "Added the MCU emulator %s to %s" % (file, arguments.source_folder)


def _run_generate(arguments) -> str:
    kind, folder, output = arguments.kind, arguments.source_folder, arguments.output
    if kind == CPP_LIBRARY:
        # This kind is about nxwright's C++ library, and not about a project.
        for given, option in ((folder, "a source folder"), (arguments.define, "--define"),
                              (arguments.extras, "--with")):
            if given:
                raise NxwrightError("`generate %s` does not accept %s, because nxwright's C++ "
                                    "library is the same for every project" % (kind, option))
        if arguments.print_path == (output is not None):
            raise NxwrightError("pass either -o FOLDER, to copy the library's headers into "
                                "FOLDER, or --print-path, to print the folder of the installed "
                                "headers")
        if arguments.print_path:
            return str(LIBRARY_FOLDER)
        result = copy_library(output)
    else:
        if arguments.print_path:
            raise NxwrightError("--print-path is only for `generate %s`" % CPP_LIBRARY)
        if folder is None or output is None:
            raise NxwrightError("missing the source folder or the file to write. Pass both, "
                                "as in `nxwright generate %s app -o FILE`." % kind)
        if not (folder / "app.toml").is_file():
            raise NxwrightError("%s has no app.toml" % folder)
        with overriding_defines(define_arguments(arguments.define)):
            result = generate(kind, folder, output, tuple(arguments.extras))
    for warning in result.warnings:
        print("nxwright generate: warning: %s" % warning, file=sys.stderr)
    return "\n".join(("Wrote %s" if written else "%s is unchanged") % path
                     for path, written in result.files)


def _check_simulate_options(arguments):
    """Raises NxwrightError for options of `nxwright simulate` that do not
    go together, or that have a value that cannot be used."""
    if not (arguments.source_folder / "app.toml").is_file():
        raise NxwrightError("%s has no app.toml" % arguments.source_folder)
    for option, port in (("--listen", arguments.listen), ("--mcu-listen", arguments.mcu_listen)):
        if port is not None and not 0 <= port <= 65535:
            raise NxwrightError("%s must be a port between 0 and 65535" % option)
    if arguments.mcu_listen is not None and arguments.mcu_connect is not None:
        raise NxwrightError("pass --mcu-listen or --mcu-connect, not both")
    if not arguments.real_time:
        if arguments.listen is None:
            raise NxwrightError("missing port for a test. Pass --listen, or pass --real-time to "
                                "run the app without a test.")
        for option, given in (("--mcu-listen", arguments.mcu_listen),
                              ("--mcu-connect", arguments.mcu_connect)):
            if given is not None:
                raise NxwrightError("%s requires --real-time" % option)
    if arguments.mcu_connect is not None:
        from nxwright.debug_adapter.tcp_port import tcp_address
        tcp_address(arguments.mcu_connect)


def _run_simulate(arguments) -> str:
    _check_simulate_options(arguments)
    # Imported here, because the simulation loads much that no other
    # command needs.
    from nxwright.testing.app_simulation import AppSimulation
    from nxwright.testing.simulation_server import SimulationServer
    folder = arguments.source_folder
    mcu_port = {"mcu_listen": arguments.mcu_listen, "mcu_connect": arguments.mcu_connect}

    def started(app):
        # Flushed, the same as the lines below, so that a script that
        # started the command can read each port at once.
        if arguments.mcu_listen is not None:
            print("MCU port listening on %s" % app.mcu_address, flush=True)
        elif arguments.mcu_connect is not None:
            print("MCU port connected to %s" % app.mcu_address, flush=True)

    with overriding_defines(define_arguments(arguments.define)):
        if arguments.listen is None:
            # No test drives the app. It runs until the command is stopped,
            # or until its code meets an error, which a wait raises.
            with AppSimulation(folder, real_time=True, **mcu_port) as app:
                started(app)
                print("The app is running", flush=True)
                try:
                    while True:
                        app.wait(1)
                except KeyboardInterrupt:
                    return ""
        try:
            server = SimulationServer(folder, arguments.listen, real_time=arguments.real_time,
                                      started=started, **mcu_port)
        except OSError as error:
            raise NxwrightError("failed to listen on port %d: %s"
                                % (arguments.listen, error.strerror or error)) from None
        print("Listening on 127.0.0.1:%d" % server.port, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.close()
    return ""


def _run_extract(arguments) -> str:
    if arguments.list_unknown:
        # Only the size and the first bytes of each content are printed, as
        # in the report. A line then stays short, however large the content.
        for each in unknown_in_project_file(arguments.project):
            print(json.dumps({"what": each.what, "where": each.where, "sort": each.sort,
                              "size": len(each.data),
                              "first_bytes": each.data[:SHOWN_BYTES].hex()}))
        return ""
    if arguments.source_folder is None:
        raise NxwrightError("give the source folder to extract into")
    try:
        warnings = extract(arguments.project, arguments.source_folder,
                           arguments.continue_with_unknown)
    except UnknownContentError as error:
        go_on_past(error, _terminal_asker(), "extract")
        warnings = extract(arguments.project, arguments.source_folder, True)
    for warning in warnings:
        print("nxwright extract: warning: %s" % warning, file=sys.stderr)
    return "Extracted %s into %s" % (arguments.project, arguments.source_folder)


def _run_dump(arguments) -> str:
    # The dump only warns about content that nxwright does not know, and
    # never prompts. A dump is how a user looks inside a project that
    # nxwright does not fully know.
    output = arguments.output_folder
    replacing = is_dump_folder(output)
    if replacing and not arguments.overwrite:
        refuse_unless_replacing(output, _terminal_asker(), "dump folder", "written")
    found = unknown_in_project_file(arguments.project)
    for each in found:
        print("nxwright dump: warning: %s (%s)" % (each.what, each.where), file=sys.stderr)
    if found:
        print("nxwright dump: warning: %s" % report_hint(arguments.project), file=sys.stderr)
    if replacing:
        replace_dump(arguments.project, output, leave_out_unknown_blocks=True)
    else:
        ProjectDumper(arguments.project, output, leave_out_unknown_blocks=True).dump()
    return "Wrote %s" % output


def _run_diff(arguments) -> str:
    lines, warnings = diff_projects(arguments.first, arguments.second,
                                    lock_pages=not arguments.no_lock)
    for warning in warnings:
        print("nxwright diff: warning: %s" % warning, file=sys.stderr)
    for line in lines:
        print(line)
    return "" if lines else "No differences between %s and %s" % (arguments.first,
                                                                   arguments.second)


def _run_report(arguments) -> str:
    write_report(arguments.project, arguments.output)
    return "Wrote %s" % arguments.output


def _run_import(arguments) -> str:
    try:
        warnings = import_dump(arguments.dump_folder, arguments.source_folder,
                               continue_with_unknown=arguments.continue_with_unknown)
    except UnknownContentError as error:
        go_on_past(error, _terminal_asker(), "import")
        warnings = import_dump(arguments.dump_folder, arguments.source_folder,
                               continue_with_unknown=True)
    for warning in warnings:
        print("nxwright import: warning: %s" % warning, file=sys.stderr)
    return "Wrote %s" % arguments.source_folder


def _run_write(arguments) -> str:
    if not arguments.overwrite:
        refuse_unless_replacing(arguments.output, _terminal_asker(), "project file", "written")
    changed = ProjectWriter(arguments.project, arguments.dump_folder,
                            arguments.output).write(keep_backup=not arguments.no_backup)
    if not changed:
        return "Nothing in the dump differs from the project; nothing written."
    return "\n".join(changed)


def _run_page(arguments) -> str:
    if not arguments.overwrite:
        refuse_unless_replacing(arguments.output, _terminal_asker(), "page file", "written")
    write_page_file(arguments.dump_folder, arguments.page_id, arguments.output)
    return "Wrote %s" % arguments.output


def _run_password_hash(arguments) -> str:
    return password_hash(arguments.password).hex()


def _run_defaults(arguments) -> str:
    write_defaults(arguments.sample, arguments.output)
    return "Wrote %s" % arguments.output


def _run_language(arguments) -> str:
    switch_to_nxlang(arguments.source_folder)
    return "%s now uses the nxwright language" % arguments.source_folder


def _run_upgrade(arguments) -> str:
    reached = upgrade(arguments.source_folder)
    if not reached:
        return "%s is already in the current source format" % arguments.source_folder
    return "%s is now in source format %d" % (arguments.source_folder, reached[-1])


def _run_test(arguments) -> str:
    from nxwright.testing.golden_pictures import UPDATE_GOLDENS
    from nxwright.testing.reports import RecordingResult, results, test_ids
    folder = arguments.folder.resolve()
    if not folder.is_dir():
        raise NxwrightError("%s is not a folder" % arguments.folder)
    loader = unittest.TestLoader()
    if arguments.k:
        # As with unittest's own -k, a pattern without "*" matches anywhere in the name.
        loader.testNamePatterns = [pattern if "*" in pattern else "*%s*" % pattern
                                   for pattern in arguments.k]
    # The folder is the top of the import path. So its tests import its other
    # modules by name alone, such as `from screen import SCREEN`, with no package.
    suite = loader.discover(str(folder), top_level_dir=str(folder))
    if suite.countTestCases() == 0:
        # Without the patterns, the folder may have tests none of them matches.
        if arguments.k and unittest.TestLoader().discover(
                str(folder), top_level_dir=str(folder)).countTestCases():
            raise NxwrightError("no test of %s matches %s"
                                % (arguments.folder, " or ".join(arguments.k)))
        raise NxwrightError("%s has no tests" % arguments.folder)
    if arguments.list:
        return "\n".join(test_ids(suite))
    # While NXWRIGHT_UPDATE_GOLDENS is 1, each comparison with a golden
    # picture first writes that picture from the screen. The variable is put
    # back as it was, even if the run stops with an error.
    before = os.environ.get(UPDATE_GOLDENS)
    if arguments.update_goldens:
        os.environ[UPDATE_GOLDENS] = "1"
    try:
        result = unittest.TextTestRunner(resultclass=RecordingResult).run(suite)
    finally:
        if before is None:
            os.environ.pop(UPDATE_GOLDENS, None)
        else:
            os.environ[UPDATE_GOLDENS] = before
    if arguments.report:
        arguments.report.write_text(json.dumps(results(result, folder), indent=1),
                                    encoding="utf-8")
    if not result.wasSuccessful():
        raise NxwrightError("%d failed, %d stopped with an error"
                            % (len(result.failures), len(result.errors)))
    return ""


def _run_debug_adapter(arguments) -> str:
    from nxwright.debug_adapter import adapter
    adapter.serve(sys.stdin.buffer, sys.stdout.buffer)
    return ""


def _run_mcp(arguments) -> str:
    from nxwright.mcp_server import server
    server.serve(sys.stdin.buffer, sys.stdout.buffer)
    return ""


def _run_lsp(arguments) -> str:
    from nxwright.language_server.server import serve
    if serve(sys.stdin.buffer, sys.stdout.buffer) != 0:
        raise NxwrightError("the editor ended the session without a shutdown request")
    return ""


def _page_id(text: str) -> int:
    """Returns the page ID typed on the command line. Only decimal digits are
    accepted, so "-1" or "+1" is refused rather than read as a number."""
    if not (text.isascii() and text.isdigit()):
        raise argparse.ArgumentTypeError("not a page ID: %r" % text)
    return int(text)


def _size(text: str) -> tuple:
    """A width and a height, as "320,240"."""
    parts = text.split(",")
    if len(parts) != 2 or not all(part.isascii() and part.isdigit() and int(part) > 0
                                  for part in parts):
        raise argparse.ArgumentTypeError("not a width and a height, as 320,240: %r" % text)
    return int(parts[0]), int(parts[1])


# The subcommands on TFT files, each by its name and its module in
# nxwright/tft/commands/. Each module parses its own arguments, prints its own
# messages, and returns its exit code, so main hands it the arguments as they
# are. Its docstring's first line is its summary in the list of subcommands.
_TFT_SUBCOMMANDS = {"compile": "compile", "decompile": "decompile", "upload": "upload",
                    "ports": "ports", "rescue": "rescue", "tft-read": "read",
                    "tft-listing": "listing", "tft-compare": "compare"}


# --no-backup, on the subcommands that replace a project file.
_NO_BACKUP = ("--no-backup", {"action": "store_true",
                              "help": "do not keep a backup of a project file that changed "
                                      "since nxwright wrote it"})

# Each subcommand: its name, the function running it (which returns the message
# to print, or ""), a one-line summary, a fuller description, and its arguments
# as (name, options for argparse's add_argument).
_SUBCOMMANDS = [
    ("build", _run_build, "build a project file from a source folder",
     "Writes a new project file from the source folder alone: its pages, code, pictures, "
     "fonts, and device settings. An existing project file at the output is replaced, once "
     "the new one is written in full. The command asks first, unless --overwrite is given, and "
     "refuses when there is no terminal to ask at. Any other file there is refused. If the old "
     "project file changed since nxwright wrote it, it is kept as a backup beside the new one. "
     "The built project has its pages locked, with no password.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("output", {"type": Path, "help": "the project file (.HMI) to write"}),
      ("--overwrite", {"action": "store_true",
                       "help": "replace an existing project file at the output without "
                               "asking"}),
      _NO_BACKUP,
      ("--no-lock", {"action": "store_true",
                     "help": "keep each page's lock as its page file sets it"}),
      ("--define", DEFINE_OPTION)]),
    ("check", _run_check, "check a source folder as the build does, writing nothing",
     "Prints each error the build would stop at, the first of each page, and warnings about "
     "likely mistakes the build accepts, as `<file> line <n>: error: <message>`. Exits with 1 "
     "when there is an error.",
     [("source_folder", {"type": Path, "help": "the source folder"})]),
    ("format", _run_format, "lay a source folder's code out in nxwright's one style",
     "Formats every .nx file of the folder, as docs/commands.md describes. A file is "
     "formatted only if the pages using it, or the macros of macros.nx, build to the same code in "
     "strict Nextion syntax as before, apart from spaces at the start and end of lines; nothing "
     "is written unless every file passes, and nothing when the folder does not build.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("--check", {"action": "store_true",
                   "help": "write nothing; list the files that would change, and exit with 1 "
                           "when there is one"})]),
    ("new", _run_new, "start a source folder for a new project",
     "Writes a source folder with one blank page the size of the screen, and one font, Noto "
     "Sans at 24 pixels, so that a first text builds. "
     "It warns of the characters of the encoding Noto Sans lacks, which the font leaves out. "
     "It asks for the screen model, "
     "rotation, encoding, language, and app's name that "
     "the options leave out. Without a terminal to ask at, the defaults apply and --screen "
     "is required.",
     [("source_folder", {"type": Path, "help": "the folder to write; it must be new or empty"}),
      ("--screen", {"help": "the screen model, such as NX8048P050"}),
      ("--rotation", {"type": int, "choices": ROTATIONS, "help": "in degrees (default 0)"}),
      ("--encoding", {"help": "the character encoding (default iso-8859-1)"}),
      ("--language", {"choices": LANGUAGES, "help": "the code's language (default nxlang)"}),
      ("--name", {"help": "the app's name, as nxwright shows it (default: the folder's)"})]),
    ("font", _run_font,
     "add a font to a source folder, drawn from a typeface file or ready-made",
     "Draws the characters of the folder's encoding from a typeface file, and adds the font "
     "after the folder's other fonts. The font is stored for the folder's rotation, or upright "
     "on the F series. Its name is the typeface's name and the height, such as NotoSans20, "
     "unless --name gives one. In a utf-8 folder, it draws the "
     "characters --characters gives, U+0000 to U+00FF by default, and the space, in a table of "
     "them alone, as the Nextion Editor's generator writes its \"Specified character\"; "
     "--full-table writes one of every code point to U+FFFF instead, at least 655 KB, whatever it "
     "contains. Characters the file lacks are left out, and the command warns of them. In a "
     "two-byte encoding, such as gb2312 or big5, the font contains every character of the "
     "encoding, and one the file lacks is left empty. A file that has none of the characters, "
     "or a name the folder has, is refused, and nothing is written. A ready-made font file "
     "(.zi), such as the Nextion Editor's font generator writes, is added as it is. It is "
     "turned to the folder's rotation, or to upright on the F series, if it is stored "
     "otherwise. It keeps the name stored in it, unless --name gives another. It may be in "
     "the folder's encoding, "
     "in ascii in an iso-8859-1 folder, or in iso-8859-1 in a folder whose encoding Noto Sans "
     "does not cover, such as utf-8, with a warning.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("font_file", {"type": Path,
                     "help": "the typeface file (.ttf, .otf, or .ttc) to draw from, or a "
                             "font file (.zi)"}),
      ("height", {"type": int, "nargs": "?",
                  "help": "in pixels, from 12 to 254; only for a typeface file"}),
      ("--name", {"help": "the font's name (default: the typeface's and the height, "
                          "or the one a font file stores)"}),
      ("--no-smoothing", {"action": "store_true",
                          "help": "make each pixel empty or full, as the Nextion Editor's "
                                  "generator does without anti-aliasing"}),
      ("--characters", {"help": "in a utf-8 folder, the characters to draw: code points in "
                                "hexadecimal and ranges of them, such as 20-7e,400-4ff "
                                "(default 0-ff)"}),
      ("--full-table", {"action": "store_true",
                        "help": "in a utf-8 folder, a table of every code point to U+FFFF, at "
                                "least 655 KB, where the font would contain its characters "
                                "alone"})]),
    ("animation", _run_animation, "make an animation of pictures, and add it to a source folder",
     "Makes an animation of the pictures given, a frame of each, in order, as GmovMaker and the "
     "Nextion Editor's Gmov panel would: GmovMaker's file, animations/<name>.gmov, and the form "
     "the screen shows, animations/<name>.screen.gmov, made for the folder's rotation. Given one "
     "file GmovMaker made (.gmov) instead, it keeps that file as it is, and makes the screen's "
     "form from its frames, which keep their durations. It is listed after the folder's other "
     "animations, named as the first file unless --name gives a name. The pictures must all be "
     "of one size: PNG, JPEG, BMP, GIF (its first frame), or another kind Pillow reads. A name "
     "the folder has, or a file that cannot be read, is refused, and nothing is written then.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("pictures", {"type": Path, "nargs": "+",
                    "help": "the pictures, one per frame, in order, or one GmovMaker file"}),
      ("--duration", {"type": int,
                      "help": "how long each frame shows, in milliseconds (default: 50, as "
                              "GmovMaker's); not with a GmovMaker file"}),
      ("--name", {"help": "the animation's name (default: the first picture's)"})]),
    ("video", _run_video, "make a video of a video file or of pictures, and add it to a "
                          "source folder",
     "Makes a video as VideoBox would, videos/<name>.video, for the folder's rotation, as "
     "VideoBox's display direction, listed after the folder's other videos, named as its "
     "first source unless --name gives a name. Given a video file, ffmpeg, found on the PATH "
     "or named by --ffmpeg, cuts it into frames, --rate a second, from --start for --length, "
     "scaled to --size. Given still pictures instead, of any kind Pillow reads, a frame of "
     "each, in order, all of one size, nxwright reads them itself, without ffmpeg. A name the "
     "folder has, or a source that cannot be read, is refused, and nothing is written then.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("sources", {"type": Path, "nargs": "+",
                   "help": "a video file, or still pictures, one per frame, in order"}),
      ("--rate", {"type": int, "default": VIDEO_RATE,
                  "help": "frames a second, from 1 to 255 (default: 12, as VideoBox's)"}),
      ("--size", {"type": _size, "help": "for a video file: the frames' width and height, "
                                         "as 320,240 (default: the video's own)"}),
      ("--start", {"type": float, "help": "for a video file: where to start, in seconds "
                                          "(default: its start)"}),
      ("--length", {"type": float, "help": "for a video file: how long to take, in seconds "
                                           "(default: to its end)"}),
      ("--name", {"help": "the video's name (default: the first source's)"}),
      ("--ffmpeg", {"type": Path, "help": "the ffmpeg program, for a video file "
                                          "(default: the one on the PATH)"})]),
    ("sound", _run_sound,
     "add a sound to a source folder",
     "Adds a sound, sounds/<name>.wav, in the form the Nextion Editor's Audio panel writes, which "
     "keeps the samples as they are, listed after the folder's other sounds, named as the "
     "file unless --name gives a name. A WAV file of PCM samples of 8 or 16 bits, mono or "
     "stereo, is taken as it is, except an 8-bit one at 22050 samples a second, which a "
     "screen does not play. Any other sound file, and any given --rate or "
     "--mono, goes through ffmpeg, found on the PATH or named by --ffmpeg, which makes 16-bit "
     "samples. A name the folder has, or a file that cannot be read, is refused, and nothing "
     "is written then.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("sound", {"type": Path, "help": "the sound file"}),
      ("--rate", {"type": int, "help": "samples a second to convert to, from 8000 to 48000 "
                                       "(default: the file's own)"}),
      ("--mono", {"action": "store_true", "help": "convert to one channel"}),
      ("--name", {"help": "the sound's name (default: the file's)"}),
      ("--ffmpeg", {"type": Path, "help": "the ffmpeg program, for converting "
                                          "(default: the one on the PATH)"})]),
    ("sd-picture", _run_sd_picture, "write the files external pictures show from an SD card",
     "Writes, for each picture given, the file an external picture shows from the screen's SD "
     "card, as PictureBox does: <output>/<the picture's name>.xi, a JPEG picture at --quality, "
     "for a screen turned --rotation degrees, with the picture's transparency: PNG, JPEG, BMP, "
     "GIF (its first frame), or another kind Pillow reads. A picture that cannot be read, two "
     "of one name, or a file already there, is refused, and nothing is written then.",
     [("pictures", {"type": Path, "nargs": "+", "help": "the pictures"}),
      ("--output", {"type": Path, "required": True,
                    "help": "the folder to write them in, made when it is missing"}),
      ("--quality", {"choices": list(CARD_PICTURE_QUALITIES), "default": "very-high",
                     "help": "PictureBox's quality (default: very-high, as PictureBox's)"}),
      ("--rotation", {"type": int, "choices": ROTATIONS, "default": 0,
                      "help": "the screen's rotation, in degrees (default: 0)"})]),
    ("keyboard", _run_keyboard, "add one of nxwright's keyboard pages to a source folder",
     "Adds the keyboard page a component's key opens, nxwright's own: the full keyboard "
     "(key 1), the numeric keypad (2), the speed dial (3), or the Chinese keyboard (4), laid "
     "out for the folder's screen at its rotation, with its font. The first three draw their "
     "font from Noto Sans, and a warning says which characters of the folder's encoding it "
     "lacks. The Chinese keyboard only works in a gb2312 folder, and needs a font with "
     "Chinese characters: give a typeface file with --typeface, or one of the folder's fonts "
     "with --font. A font in a two-byte encoding, such as the Chinese keyboard's, is large, "
     "and the command says how large. A folder that has that keyboard already, under any "
     "name, is refused, as is one with a page of the keyboard's name (keybdA, keybdB, keybdC, "
     "or keybdAP) that is another page: nothing is written then.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("kind", {"choices": list(KEYBOARD_PAGES),
                "help": "keyboard (key 1), keypad (2), speed-dial (3), or chinese-input (4)"}),
      ("--typeface", {"type": Path,
                      "help": "for chinese-input: a typeface file with Chinese characters "
                              "(.ttf, .otf, or .ttc), to draw its font from"}),
      ("--font", {"help": "for chinese-input: a gb2312 font of the folder's, by name"})]),
    ("picture", _run_picture, "add pictures to a source folder",
     "Copies picture files (.png, .jpg, .jpeg, .bmp, .gif, or .svg) into the folder's "
     "pictures/, "
     "and lists them after its other pictures, in the order given. Each is named after its "
     "file, kept to letters, digits, _ and -: \"My Icon.jpg\" gives MyIcon. A file nxwright "
     "cannot read as a picture, a name the folder has, in any case, or two files giving one "
     "name, are refused, and nothing is written then.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("pictures", {"type": Path, "nargs": "+", "help": "the picture files"})]),
    ("remove", _run_remove, "remove a page or a resource from a source folder",
     "Removes a picture, font, animation, video, or sound: its files, and its name in "
     "app.toml. Unless --checked is given, the command does not look for what still uses "
     "the resource, so a page file or code that uses it by name no longer builds afterwards. "
     "Each later resource of its kind also gets an ID one lower, so a number that gave one of "
     "those IDs then points to another resource. --keep-ids leaves a placeholder in the "
     "resource's place, named empty-slot-1, or empty-slot-2 and so on if that name is taken, "
     "so that no ID changes. --checked makes the command look for uses first, and fail "
     "without changing anything if the folder still uses the resource, by name or by a number "
     "from its ID to the last ID of its kind. The command looks in page files, including "
     "values left to the defaults, and in code, including numbers given by nxlang constants, "
     "and lists each use it finds. A number that code computes or keeps in a variable is not "
     "found. The command also fails if the folder's checks find an error. With --keep-ids "
     "too, it fails only if the folder uses the resource itself, by name or by its own ID. "
     "--report "
     "changes nothing, and prints as JSON what removing the resource would affect: its ID, "
     "the folder's encoding, whether it is the last of its kind, the names of the later ones, "
     "and each use, by name or by number, of the resource or of a later one. A page is "
     "removed the same way, with its page file and its .nx file, but a file the page "
     "includes stays. For a page, --checked looks for numbers given to the page command, or "
     "given to dp or compared with it. With --keep-ids, a blank page named empty_slot_1 takes "
     "the page's place. The folder's only page cannot be removed.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("kind", {"choices": ["page", *KINDS], "help": "what to remove"}),
      ("name", {"help": "its name, as app.toml lists it"}),
      ("--checked", {"action": "store_true",
                     "help": "look for what uses it first, and remove nothing if the "
                             "folder still uses it"}),
      ("--keep-ids", {"action": "store_true",
                      "help": "leave a placeholder, or a blank page, in its place, so that "
                              "no ID changes"}),
      ("--report", {"action": "store_true",
                    "help": "print what removing it would affect, as JSON, and write "
                            "nothing"})]),
    ("replace", _run_replace, "put a new file in a resource's place, keeping its ID",
     "Puts a new picture, font, animation, video, or sound in the place of the one named. The "
     "new one keeps the old one's ID, and its name unless --name gives another. The files and "
     "options are those of the command that adds that kind. Settings you leave out are "
     "taken from the current resource: a font drawn from a typeface keeps its height and "
     "smoothing, and in utf-8 its characters; an animation keeps its frames' duration; and a "
     "video keeps its rate, and its size when cut from a video file. A placeholder, such as "
     "empty-slot-1, has no settings to keep. --name does not change the uses of the old "
     "name, so a page file or code that still uses it no longer builds. To change those uses "
     "too, rename the resource first. With --name and --checked, the command fails if the "
     "folder uses the resource by name. --settings takes no file, changes nothing, and prints "
     "as JSON the settings that would be kept.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("kind", {"choices": list(KINDS), "help": "the kind of resource"}),
      ("name", {"help": "its name, as app.toml lists it"}),
      ("files", {"type": Path, "nargs": "*",
                 "help": "the new files: a picture; a typeface or a font file (.zi); the "
                         "pictures of an animation, or a GmovMaker file; a video file or "
                         "pictures; or a sound"}),
      ("--name", {"dest": "new_name", "help": "a new name for it (default: its own)"}),
      ("--checked", {"action": "store_true",
                     "help": "with --name, look for what uses the old name first, and replace "
                             "nothing if the folder still uses it"}),
      ("--settings", {"action": "store_true",
                      "help": "print the settings it would keep, as JSON, and write nothing"}),
      ("--height", {"type": int, "help": "a font's height in pixels, from 12 to 254"}),
      ("--smoothing", {"dest": "smoothed", "action": "store_const", "const": True,
                       "help": "smooth a font's edges"}),
      ("--no-smoothing", {"dest": "smoothed", "action": "store_const", "const": False,
                          "help": "draw a font's characters without smoothing"}),
      ("--characters", {"help": "in a utf-8 folder, a font's characters: code points in "
                                "hexadecimal and ranges of them, such as 20-7e,400-4ff"}),
      ("--full-table", {"action": "store_const", "const": True,
                        "help": "in a utf-8 folder, a font's table of every code point to "
                                "U+FFFF"}),
      ("--duration", {"type": int, "help": "how long each frame of an animation shows, in ms"}),
      ("--rate", {"type": int, "help": "a video's frames a second, or a sound's samples a "
                                       "second to convert to"}),
      ("--size", {"type": _size, "help": "for a video file: the frames' width and height, "
                                         "such as 320x240"}),
      ("--start", {"type": float, "help": "for a video file: where to start, in seconds"}),
      ("--length", {"type": float, "help": "for a video file: how long to take, in seconds"}),
      ("--mono", {"action": "store_const", "const": True,
                  "help": "convert a sound to one channel"}),
      ("--ffmpeg", {"type": Path, "help": "the ffmpeg program, for a video file or a sound to "
                                          "convert (default: the one on the PATH)"})]),
    ("rename", _run_rename, "rename a page or a resource, and each use of its name",
     "Renames a page, picture, font, animation, video, or sound, with its files and each use "
     "of its name that a code editor's Find All References finds in the page files and the "
     "code. The page or resource keeps its place in app.toml, so its ID stays the same, and "
     "numbers in the code still point to it. Changing only the letter case is a rename too. "
     "A page's new name must be one that new-page would take. The command fails, and changes "
     "nothing, if another page, or another resource of the same kind, has the new name in "
     "any letter case. Unless --checked is given, the command does not check that the folder "
     "still builds, so a rename can cause an error, such as a new name that a component "
     "already has. With --checked, the command builds the folder before and after the "
     "rename, and fails, changing nothing, if either build finds an error.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("kind", {"choices": ["page", *KINDS], "help": "what to rename"}),
      ("name", {"help": "its name, as app.toml lists it"}),
      ("new_name", {"help": "its new name"}),
      ("--checked", {"action": "store_true",
                     "help": "build the folder before and after the rename, and rename nothing "
                             "if either build finds an error"})]),
    ("device", _run_device, "change a source folder's screen model, rotation, or encoding",
     "Changes app.toml's screen model, rotation, or character encoding, as the Nextion Editor's "
     "Device window does, along with what depends on them. Each page takes the new screen's "
     "size, at its rotation. Each video is turned to the new rotation, and its frames are "
     "coded again, which loses a little quality. Each font keeps its orientation, since the "
     "compile turns fonts as needed. Each font is converted to the new encoding, keeping "
     "each of its characters that the new encoding has, and the command lists the ones it "
     "loses. Components keep their places and sizes, so the command then lists what the build "
     "refuses, such as a component past a smaller screen's edge, or a text the new encoding "
     "cannot store. If a font cannot be converted, the command stops and writes nothing. "
     "With --brand, the command lists the other brand's screens of the same size, and asks "
     "which one to switch to. Before writing anything, it lists the errors the build would "
     "report on that screen.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("--screen", {"help": "the new screen model, such as NX8048P050"}),
      ("--rotation", {"type": int, "choices": ROTATIONS, "help": "the new rotation, in degrees"}),
      ("--encoding", {"help": "the new character encoding, such as utf-8"}),
      ("--brand", {"help": "switch to a screen of this brand, Nextion or TJC, of the same "
                           "size as the folder's screen. You choose which one in the "
                           "terminal."})]),
    ("new-page", _run_new_page, "add a blank page to a source folder",
     "Adds a blank page the size of the screen, at the folder's rotation, as `new` starts page0, "
     "with an empty code file, and lists it last in app.toml. Without a name, it takes the first "
     "of page0, page1, and so on that the folder lacks. A name the folder has, in any case, or "
     "one the Nextion Editor refuses, is refused, and nothing is written then.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("name", {"nargs": "?", "help": "the page's name (default: the first free pageN)"})]),
    ("new-emulator", _run_new_emulator, "add an MCU emulator to a source folder",
     "Writes a first Python program that emulates the MCU, the microcontroller at the other "
     "end of the screen's serial line, and records its path in app.toml's [mcu] table. The "
     "command fails, and writes nothing, if app.toml already has an [mcu] table, or if the "
     "file already exists.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("file", {"nargs": "?", "default": DEFAULT_EMULATOR,
                "help": "the program's file, as a path from the source folder, with forward "
                        "slashes (default: %(default)s)"})]),
    ("generate", _run_generate, "write a project's IDs for MCU code",
     "Writes, for MCU code, the ID of each page and of each component of a source folder, "
     "under its name. MCU code is the code of the program at the other end of the screen's "
     "serial line. The output file is replaced without a prompt, but only "
     "if this command wrote it. The command fails, and writes nothing, if a name for MCU code "
     "is not valid. `generate cpp-library` does not accept a source folder: it copies nxwright's C++ "
     "library into a folder, or prints the folder of the installed library.",
     [("kind", {"choices": [JSON, CPP, CPP_LIBRARY],
                "help": "the kind of output: json, for a generator of your own; cpp, a C++ "
                        "header; or cpp-library, nxwright's C++ library itself"}),
      ("source_folder", {"type": Path, "nargs": "?", "help": "the source folder"}),
      ("-o", {"dest": "output", "type": Path, "metavar": "FILE",
              "help": "the file to write, or the folder to copy the C++ library into"}),
      ("--with", {"dest": "extras", "action": "append", "default": [],
                  "choices": GENERATED_EXTRAS,
                  "help": "add a field to every entry of the C++ header: names, or text-sizes "
                          "(repeat for each)"}),
      ("--print-path", {"action": "store_true",
                        "help": "with cpp-library, print the folder of the installed C++ "
                                "library, and copy nothing"}),
      ("--define", dict(DEFINE_OPTION, help="give app.toml's define NAME the value VALUE "
                                            "for this output (repeat for each define)"))]),
    ("simulate", _run_simulate, "run a source folder's app for a test, or for an MCU's program",
     "Runs the app of a source folder, without VS Code. With --listen, a test written in any "
     "language connects to the command, and drives the app with JSON messages: it touches "
     "components, lets the app's time pass, and reads values (docs/simulation-protocol.md). "
     "Each test that connects gets the app started afresh. With --real-time, the app follows "
     "the computer's clock, and an MCU's program, such as a firmware compiled for a PC, can "
     "have the screen's serial line over TCP. With --real-time and without --listen, the app "
     "starts at once and no test drives it. The command runs until it is stopped.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("--listen", {"type": int, "metavar": "PORT",
                    "help": "the port of this computer to listen on for a test, or 0 for a "
                            "free port, which the command prints"}),
      ("--real-time", {"action": "store_true",
                       "help": "run the app on the computer's clock, not on a simulated one"}),
      ("--mcu-listen", {"type": int, "metavar": "PORT",
                        "help": "with --real-time: listen on this port of this computer for "
                                "the MCU's program, or on a free port with 0, which the "
                                "command prints"}),
      ("--mcu-connect", {"metavar": "HOST:PORT",
                         "help": "with --real-time: connect the screen's serial line to an "
                                 "MCU's program that listens at this address"}),
      ("--define", dict(DEFINE_OPTION, help="give app.toml's define NAME the value VALUE "
                                            "for this simulation (repeat for each define)"))]),
    ("extract", _run_extract, "bring a project file into a source folder",
     "Use it to start from a project made in the Nextion Editor. The source folder must not "
     "exist yet, or be empty. The project file is only read.",
     [("project", {"type": Path, "help": "the project file (.HMI)"}),
      ("source_folder", {"type": Path, "nargs": "?",
                         "help": "the source folder to create"}),
      ("--continue-with-unknown", {"action": "store_true",
                                   "help": "extract without prompting, even when the next "
                                   "build may lose content nxwright does not know"}),
      ("--list-unknown", {"action": "store_true",
                          "help": "print the content nxwright does not know, one JSON object "
                          "per line, and write nothing"})]),
    ("dump", _run_dump, "write a project file out as a dump folder of text and asset files",
     "The project file is only read. The output folder must not exist yet, or be empty, or "
     "contain an earlier dump. For any other folder, the command fails. It prompts before it "
     "replaces a dump, unless --overwrite is given, and fails when there is no terminal.",
     [("project", {"type": Path, "help": "the project file (.HMI)"}),
      ("output_folder", {"type": Path, "help": "the dump folder to write"}),
      ("--overwrite", {"action": "store_true",
                       "help": "replace an earlier dump at the output without asking"})]),
    ("diff", _run_diff, "show what differs between a source folder and a project file, "
     "or two project files",
     "Each side is a source folder or a project file. A source folder is built first, the "
     "same way build builds it. Both sides are then extracted the same way, and the diff "
     "shows the files that differ, in the form extract writes. Nothing is written.",
     [("first", {"type": Path, "help": "a source folder or a project file (.HMI)"}),
      ("second", {"type": Path, "help": "a source folder or a project file (.HMI)"}),
      ("--no-lock", {"action": "store_true",
                     "help": "build a source folder without locking its pages"})]),
    ("report", _run_report, "write a report on the things in a project file that nxwright "
     "does not know",
     "The report leaves out the project's code, texts, names, pictures, fonts, sounds, and "
     "password. For each thing nxwright does not know, the report gives at most its first 16 "
     "bytes, which may contain some of the project's texts, so read the report before you "
     "send it. The report also gives the Nextion Editor version that the project file "
     "records, and the blocks that differ once the project is extracted and built again. "
     "The project file is only read, and the report is written only to a new file.",
     [("project", {"type": Path, "help": "the project file (.HMI)"}),
      ("output", {"type": Path, "help": "the report to write, a Markdown file that does not "
                  "exist yet"})]),
    ("import", _run_import, "turn a dump folder into a source folder",
     "The source folder must not exist yet, or be empty.",
     [("dump_folder", {"type": Path, "help": "a dump folder written by nxwright dump"}),
      ("source_folder", {"type": Path, "help": "the source folder to create"}),
      ("--continue-with-unknown", {"action": "store_true",
                                   "help": "import without prompting, even when the next "
                                   "build may lose content nxwright does not know"})]),
    ("write", _run_write, "write a project file from a project and an edited dump of it",
     "Pages, pictures, and fonts may have been edited, added, removed, or renumbered in the "
     "dump, and program.s edited. The rest of the project is copied unchanged. An existing "
     "project file at the output is replaced, once the new one is written in full and has "
     "passed its check: the project itself too, which is read first. The command asks first, "
     "unless --overwrite is given, and refuses when there is no terminal to ask at. Any other "
     "file there is refused. If the old file changed since nxwright wrote it, it is kept as a "
     "backup beside the new one.",
     [("project", {"type": Path, "help": "the project file (.HMI) the dump was made from"}),
      ("dump_folder", {"type": Path, "help": "the edited dump folder"}),
      ("output", {"type": Path, "help": "the project file to write"}),
      ("--overwrite", {"action": "store_true",
                       "help": "replace an existing project file at the output without "
                               "asking"}),
      _NO_BACKUP]),
    ("page", _run_page, "write one page of a dump as a page file the Nextion Editor imports",
     "The page file carries the fonts the page uses. Pictures are not carried, so the target "
     "project must have the same pictures with the same IDs. An existing page file at the "
     "output is replaced, once the new one is written in full. The command asks first, unless "
     "--overwrite is given, and refuses when there is no terminal to ask at. Any other file "
     "there is refused.",
     [("dump_folder", {"type": Path, "help": "a dump folder written by nxwright dump"}),
      ("page_id", {"type": _page_id, "help": "the page's ID in the Nextion Editor"}),
      ("output", {"type": Path, "help": "the page file (.page) to write"}),
      ("--overwrite", {"action": "store_true",
                       "help": "replace an existing page file at the output without asking"})]),
    ("password-hash", _run_password_hash, "print the password_hash of a project password",
     "Prints the value app.toml's password_hash takes for the password the screen asks for, "
     "as the Nextion Editor stores it, so that the password itself need not be kept in the source "
     "folder. The password must be ASCII: the Nextion Editor may refuse any other at load.",
     [("password", {"help": "the password"})]),
    ("defaults", _run_defaults, "write the component defaults file from a sample project",
     "The sample is a project made in the Nextion Editor with one newly added component of each "
     "type, left as the Nextion Editor created it. The output lists, per type, the attributes and "
     "events such a component has, which a source folder then leaves out. The output must not "
     "exist yet.",
     [("sample", {"type": Path, "help": "the sample project file (.HMI)"}),
      ("output", {"type": Path, "help": "the defaults file (.toml) to write"})]),
    ("language", _run_language, "switch a source folder to the nxwright language",
     "The nxwright language reads a+b*c as a+(b*c), where the Nextion Editor computes (a+b)*c. So "
     "the switch rewrites every line the two would read differently, with the parentheses that "
     "keep the Nextion Editor's meaning, then sets language = \"nxlang\" in app.toml. Set the "
     "language only this way, never by editing app.toml. Nothing is written when any code would "
     "not build to the same project.",
     [("source_folder", {"type": Path, "help": "the source folder"}),
      ("language", {"choices": [NXLANG], "help": "the language to switch to"})]),
    ("upgrade", _run_upgrade, "convert a source folder to the current format",
     "A source folder's app.toml names the format of its files. When nxwright changes that "
     "format, a folder in an older one is refused until it is converted. This converts it in "
     "place, step by step, without its project file. A folder already in the current format "
     "is left as it is.",
     [("source_folder", {"type": Path, "help": "the source folder"})]),
    ("test", _run_test, "run a folder of tests written with nxwright.testing",
     "Runs the unittest tests in the folder's files named test*.py. The folder is the top of "
     "the import path, so a test imports the folder's other modules by name alone.",
     [("folder", {"type": Path, "help": "the folder of tests"}),
      ("-k", {"action": "append", "metavar": "PATTERN",
              "help": "only run tests whose name contains PATTERN, or matches it in full "
                      "when it has a * wildcard (may be given again)"}),
      ("--list", {"action": "store_true",
                  "help": "print the ids of the tests it would run, and run none"}),
      ("--report", {"type": Path, "metavar": "FILE",
                    "help": "also write each test's result to FILE, as JSON"}),
      ("--update-goldens", {"action": "store_true",
                            "help": "write the golden pictures that the tests compare the "
                                    "screen with, from what the screen shows"})]),
    ("debug-adapter", _run_debug_adapter, "serve the debugger of a test and its screen code",
     "Answers VS Code's debugger through the Debug Adapter Protocol on standard input and "
     "output: it runs a test with its Python and its screen code recorded, then steps through "
     "them, forward and backward. VS Code starts it, through nxwright's extension "
     "(editors/vscode).",
     []),
    ("mcp", _run_mcp, "serve the simulator to agents, through MCP",
     "Answers an agent, such as Claude Code, through the Model Context Protocol on standard "
     "input and output: its tools start the app of a source folder, press its screen, let "
     "its time pass, and show what the screen shows, as text and as a picture. The agent "
     "starts it itself (docs/mcp.md).",
     []),
    ("lsp", _run_lsp, "serve the language server, for code editors",
     "Answers a code editor's questions about source folders, such as where a name is "
     "defined, through the Language Server Protocol on standard input and output. Editors "
     "start it themselves, as nxwright's VS Code extension does (editors/vscode).",
     []),
]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nxwright", description="A toolchain for Nextion Editor projects (.HMI).")
    version = installed_version()
    parser.add_argument("--version", action="version",
                        version="nxwright %s" % version if version
                        else "nxwright (from source, not installed)")
    subcommands = parser.add_subparsers(dest="subcommand", metavar="<subcommand>",
                                        required=True)
    for name, run, summary, description, arguments in _SUBCOMMANDS:
        sub = subcommands.add_parser(name, help=summary, description=description)
        for argument, options in arguments:
            sub.add_argument(argument, **options)
        sub.set_defaults(run=run)
    # Listed for the help alone: main runs them before parsing.
    for name, module in _TFT_SUBCOMMANDS.items():
        subcommands.add_parser(name, help=command_summary(module), add_help=False)
    return parser


def main(arguments: list = None) -> int:
    """Runs the subcommand `arguments` names (the command line by default);
    returns the exit code. Wrong arguments, and --help, exit through argparse's
    SystemExit instead."""
    arguments = sys.argv[1:] if arguments is None else list(arguments)
    if arguments and arguments[0] in _TFT_SUBCOMMANDS:
        module = importlib.import_module("nxwright.tft.commands."
                                         + _TFT_SUBCOMMANDS[arguments[0]])
        return module.main(arguments[1:])
    parsed = _parser().parse_args(arguments)
    try:
        message = parsed.run(parsed)
    except (NxwrightError, OSError) as error:
        # An error from a file of the command's source folder shows that file
        # under the folder as the user gave it. A command that reads other
        # folders, such as `nxwright diff`, has already called in_folder with
        # the right one, and the error keeps that folder.
        folder = getattr(parsed, "source_folder", None)
        if isinstance(error, NxwrightError) and folder is not None:
            error.in_folder(folder)
        print("nxwright %s: %s" % (parsed.subcommand, error), file=sys.stderr)
        return getattr(error, "exit_code", 1)
    if message:
        print(message)
    return 0
