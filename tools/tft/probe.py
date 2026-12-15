"""check probes against the Nextion Editor's TFT files, and keep their fixtures

  python -m tools.tft.probe run <module> [--again [<probe> ...] | --only <probe> ...]
  python -m tools.tft.probe run --fixtures
  python -m tools.tft.probe run --all
  python -m tools.tft.probe keep <module> --version <x.y.z>
  python -m tools.tft.probe cut <module> ...
  python -m tools.tft.probe research <series> <lines-file>
  python -m tools.tft.probe drop <probe>
  python -m tools.tft.probe bases [<series> ...]

run checks the probes the module tools.tft.probing.<module> lists in its PROBES,
such as `first_probes`, in the agent's own Nextion Editor
(tools/tft/probing/probe_runner.py). It needs NXWRIGHT_EDITOR_NAME, and the
Editor tool's Python, from nxwright's folder:

  tools\\editor\\build\\venv\\Scripts\\python.exe -m tools.tft.probe run first_probes

It holds the Editor for its run, so a hold of your own on it must be
released first (editor.py release). It skips the probes already matched,
but for those --again lists, or all of them when --again lists none. With
--only, it checks the probes listed alone, even if already matched.

With --fixtures, run checks every probe that keeps fixtures, of every
module, and with --all every probe that compares with nxwright's compile,
each even if already matched. Each ends with the probes that did not
match, and those that could not run, by module. The modules of the older
Nextion Editors are left out, as their probes compare nothing: keep keeps
their files instead.

A probe that cannot run is listed apart, with why, and the run goes on. A
probe cannot run when the Nextion Editor rejects its project, or when the
Nextion Editor's folder lacks a firmware file the probe needs. run exits
with 1 when a probe does not match or could not run, and with 2 when the run
cannot go on.

A rejection probe is the exception. It matches when the Nextion Editor
rejects its project with the error that the probe expects
(probing/copied_rejections.py). A module, such as matched_editor_bugs, can
list rejection probes with its other probes.

The probes package nxwright's file with the firmware of the Nextion Editor
they drive (probing/packaging_probes.py, probe_firmware). To check another
release, such as a new one unpacked from its zip, NXWRIGHT_EDITOR names its
program, and NXWRIGHT_EDITOR_NAME a dedicated Editor of its own. tools/tft/README.md
gives the steps for a new release.

To check the probes against the TJC Editor, set NXWRIGHT_EDITOR to its
program, USART HMI.exe, and give it an NXWRIGHT_EDITOR_NAME of its own. The
probes then start from the TJC base folders in probes/tjc/, which bases can
write too. Such a run only compares files: it writes no fixtures, and keeps
a record of its own. It leaves out the E-series probes, because TJC has no E
series. It leaves out the rejection probes too, because they look for the
Nextion Editor's errors in English, and the TJC Editor writes its errors in
Chinese.

With --tjc-series X2, X3, or X7, run checks only the P probes, on
TJC8048X250, TJC8048X350, or TJC8048X750 in place of TJC8048X550. Each
series has its own base folder, such as probes/tjc-x2/, its own record, and
its own kept files. bases, drop, and keep accept the option too: bases
then writes the series' base folder, drop deletes one of its kept files,
and keep keeps the probes that the module lists for the series in its
X_SERIES_PROBES, on the series' model.

research compiles the lines of code in a file with the program that
NXWRIGHT_EDITOR gives, the Nextion Editor or the TJC Editor
(tools/tft/probing/research.py). The lines go in page0's Touch Release
event, in the base folder of <series>, where the page also has the text t0,
the numbers n0 and n1, the timer tm0, and the waveform s0. With
--tjc-series, research compiles them on that series' model. It prints each
block that the program writes for the lines, with its place, and does not
record or keep anything. It needs what run needs. If nxwright's build or
the program rejects the lines, it prints why, and exits with 2.

cut writes each probe's pieces.json, where each piece of its fixtures lies,
such as one object's memory, and where each of its components lies, for
the probes the modules list that keep
fixtures, without the Nextion Editor (probe_runner.cut_probes), as when a
kind of piece is added. It first checks that nxwright's output for each is
still its fixtures, and that its pieces put back together give each of its
fixtures, and writes nothing for a probe whose checks fail. It exits with 1
when one fails.

keep has an older release of the Nextion Editor or the TJC Editor write the
TFT file of each probe that the module lists. It keeps the file's pieces as
the probe's fixtures without comparing them with anything, because nxwright
does not write files of that version (probe_runner.kept_from_the_editor).
The probes of a TJC Editor release, such as tjc_editor_1_65_5_probes, keep
their fixtures in a folder of their own (release_probes.fixtures_of).
NXWRIGHT_EDITOR gives that release's program, and NXWRIGHT_EDITOR_NAME a
dedicated Editor of its own, apart from the agent's usual one. keep fails if
a file is not of the version that --version gives, if a probe keeps no
fixtures, or if the probes are for the other editor. It exits with 2 when it
cannot go on.

drop deletes the Nextion Editor's file kept for a probe that did not match.

bases writes the base folders in probes/, by series letter, all of them by
default. A folder already there is refused: they are made again only when
nxwright changes what `nxwright new` writes.
"""
import argparse
import importlib
import io
from pathlib import Path
import pkgutil
import sys

from tools.tft import probing
from tools.tft.probing.probe_runner import (BASE_MODELS, TJC_SERIES_MODELS,
                                        EditorTool, ProbeError, ProbeMismatch, cut_probes,
                                        drop, kept_from_the_editor, make_base_folders,
                                        probes_for, run_probes, target_driven)
from tools.tft.probing.research import event_blocks
from nxwright import NxwrightError


def main(arguments: list) -> int:
    """Runs `tools.tft.probe` on `arguments`, and returns its exit code."""
    parser = argparse.ArgumentParser(prog="python -m tools.tft.probe",
                                     description=__doc__.split("\n", 1)[0])
    actions = parser.add_subparsers(dest="action", required=True)
    running = actions.add_parser("run", help="check the probes a module lists, or those of "
                                 "every module")
    running.add_argument("module", nargs="?", help="the module of tools.tft.probing whose PROBES "
                         "to check, such as first_probes")
    choosing = running.add_mutually_exclusive_group()
    choosing.add_argument("--fixtures", action="store_true",
                          help="check every probe that keeps fixtures, of every module")
    choosing.add_argument("--all", action="store_true",
                          help="check every probe that compares with nxwright's compile, of every "
                          "module")
    choosing.add_argument("--again", nargs="*", metavar="PROBE",
                          help="check these probes, or all of them when none is given, "
                          "even if already matched")
    choosing.add_argument("--only", nargs="+", metavar="PROBE",
                          help="check these probes alone, even if already matched")
    keeping = actions.add_parser("keep", help="keep an older Nextion Editor's files of the "
                                 "probes a module lists as their fixtures")
    keeping.add_argument("module", help="the module of tools.tft.probing whose PROBES to keep")
    keeping.add_argument("--version", required=True, type=_version,
                         help="the older Nextion Editor's version, such as 1.63.3")
    cutting = actions.add_parser("cut", help="write where each piece of the probes' "
                                 "fixtures lies")
    cutting.add_argument("modules", nargs="+", metavar="module",
                         help="the modules of tools.tft.probing whose PROBES to cut")
    studying = actions.add_parser("research", help="print the blocks the Nextion Editor "
                                  "writes for lines of code in an event")
    studying.add_argument("series", choices=sorted(BASE_MODELS),
                          help="the series' letter, whose base folder the lines go on")
    studying.add_argument("lines", type=Path, help="a file of the lines, one a line")
    dropping = actions.add_parser("drop", help="delete the file kept for a probe that "
                                  "did not match")
    dropping.add_argument("probe")
    making = actions.add_parser("bases", help="write the base folders in probes/")
    making.add_argument("series", nargs="*", choices=sorted(BASE_MODELS),
                        help="the series' letters (default: all)")
    for action in (running, dropping, making, keeping, studying):
        action.add_argument("--tjc-series", choices=sorted(TJC_SERIES_MODELS),
                            help="use this TJC series' model for the P probes, in place of "
                            "TJC8048X550")
    options = parser.parse_args(arguments)
    # The Nextion Editor's errors quote the probe's code, which may be in any
    # language, and a Windows console may be unable to encode it. A stream
    # that is not a console or a file, such as a test's, has no encoding to
    # set.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    if options.action == "run" and (options.module is None) != (options.all or options.fixtures):
        running.error("give a module, or else --fixtures or --all, which take every module")
    try:
        if options.action == "drop":
            print("Deleted the file kept for %s" % options.probe
                  if drop(options.probe, target_driven(options.tjc_series))
                  else "No file is kept for %s" % options.probe)
            return 0
        if options.action == "bases":
            target = target_driven(options.tjc_series)
            series = options.series or list(target.base_models)
            missing = [letter for letter in series if letter not in target.base_models]
            if missing:
                raise ProbeError("%s has no series %s" % (target.name, ", ".join(missing)))
            for warning in make_base_folders(series, target):
                print("probe: warning: %s" % warning, file=sys.stderr)
            print("Wrote the base folders of %s for %s" % (", ".join(series), target.name))
            return 0
        if options.action == "research":
            _research(options.series, options.lines, options.tjc_series)
            return 0
        if options.action == "cut":
            return _cut(options.modules)
        if options.action == "keep":
            probes = _probes_of(options.module, options.tjc_series)
            with EditorTool(options.tjc_series) as tool:
                kept_from_the_editor(probes, tool, options.version)
            print("%d kept" % len(probes))
            return 0
        if options.all or options.fixtures:
            return _run_every_module(options.fixtures, options.tjc_series)
        probes = _run_probes_of(options.module, options.tjc_series)
        again = set()
        if options.only is not None:
            again = set(options.only)
            unknown = sorted(again - {probe.name for probe in probes})
            if unknown:
                raise ProbeError("%s lists no probe named %s"
                                 % (options.module, ", ".join(unknown)))
            probes = [probe for probe in probes if probe.name in again]
        elif options.again is not None:
            again = set(options.again) or {probe.name for probe in probes}
        with EditorTool(options.tjc_series) as tool:
            probes = _taken(probes, tool.target)
            result = run_probes(probes, tool, again & {probe.name for probe in probes},
                                target=tool.target)
    # nxwright's own refusals, as of a probe's change or a base folder, are
    # the run's to report too.
    except (ProbeError, ProbeMismatch, NxwrightError) as error:
        print("probe: %s" % error, file=sys.stderr)
        return 2
    print("%s%s" % (_counts([result]), "".join(
        "; %s: %s" % (what, ", ".join(names)) for what, names in (
            ("not matching", result.failed), ("could not run", result.could_not_run)) if names)))
    return 1 if result.failed or result.could_not_run else 0


def _run_every_module(with_fixtures_only: bool, tjc_series: str = None) -> int:
    """Checks every probe of compared_modules(), including those already
    matched. Then prints how many matched, and lists by module the probes
    that did not match and those that could not run. With `tjc_series`,
    only the P probes run, on that TJC series' model (target_driven).
    Returns the exit code, which is 1 when a probe did not match or could
    not run."""
    modules = compared_modules(with_fixtures_only)
    results = {}
    with EditorTool(tjc_series) as tool:
        for module, probes in modules:
            probes = _taken(probes, tool.target)
            results[module] = run_probes(probes, tool, {probe.name for probe in probes},
                                         target=tool.target)
    lines = [_counts(results.values())]
    failed = {module: result.failed for module, result in results.items() if result.failed}
    if failed:
        lines += ["", "Not matching, by module:"]
        lines += ["  %s: %s" % (module, ", ".join(names)) for module, names in failed.items()]
    # A reason may run over several lines, such as the messages closed after
    # the Editor refused a project, which stay under their probe's line.
    unrunnable = [(module, name, why.replace("\n", "\n    ")) for module, result in results.items()
                  for name, why in result.could_not_run.items()]
    if unrunnable:
        lines += ["", "Could not run, by module:"]
        lines += ["  %s: %s, %s" % each for each in unrunnable]
    print("\n".join(lines))
    return 1 if failed or unrunnable else 0


def _counts(results) -> str:
    """Returns how many probes the RunResults `results` matched, skipped,
    did not match, and could not run."""
    results = list(results)
    counts = [sum(len(getattr(result, part)) for result in results)
              for part in ("matched", "skipped", "failed", "could_not_run")]
    return ("%d matched, %d skipped as already matched, %d not matching, %d could not run"
            % tuple(counts))


def compared_modules(with_fixtures_only: bool = False) -> list:
    """Returns (module's name, its probes) for each module of tools.tft.probing
    whose name ends in "_probes" and whose probes compare with nxwright's
    compile, in the order of their names. The older Nextion Editors' modules
    are left out: their probes compare nothing. With `with_fixtures_only`,
    only the probes that keep fixtures are given, and a module without any
    is left out."""
    found = []
    for module in sorted(info.name for info in pkgutil.iter_modules(probing.__path__)
                         if info.name.endswith("_probes")):
        # component_probes and release_probes help other modules make their
        # probes, and list none of their own.
        probes = getattr(importlib.import_module("tools.tft.probing." + module), "PROBES", ())
        taken = [probe for probe in probes if probe.ours is not None
                 and (probe.fixtures is not None or not with_fixtures_only)]
        if taken:
            found.append((module, taken))
    return found


def _version(text: str) -> tuple:
    """Returns the Nextion Editor's version `text`, such as "1.63.3", as
    (1, 63, 3). Raises argparse.ArgumentTypeError for another form."""
    parts = text.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise argparse.ArgumentTypeError("a version is three numbers, such as 1.63.3: %s" % text)
    return tuple(int(part) for part in parts)


def _research(series: str, file: Path, tjc_series: str = None):
    """Prints each block the driven editor writes for the lines of `file`,
    with its place (research.event_blocks). The lines are compiled on the
    editor's base folder of `series`, or, with `tjc_series`, on that series'
    model. Raises ProbeError when the file cannot be read or has no lines,
    before the editor is started, and when the editor does not have
    `series`."""
    try:
        # utf-8-sig, as Windows' tools may start a file with a byte-order mark.
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise ProbeError("the file of lines %s cannot be read: %s" % (file, error)) from None
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ProbeError("the file of lines %s holds no line" % file)
    with EditorTool(tjc_series) as tool:
        if series not in tool.target.base_models:
            raise ProbeError("%s has no series %s" % (tool.target.name, series))
        for place, block in event_blocks(series, lines, tool):
            print("%5d %s" % (place, block.hex(" ")))


def _taken(probes: list, target) -> list:
    """Returns the probes of `probes` that can run against `target`
    (probe_runner.probes_for), and says on standard error how many it
    leaves out, and why."""
    taken, left = probes_for(probes, target)
    if left:
        rejections = sum(1 for probe in left if probe.rejected_with is not None)
        print("probe: left out %d %s that cannot run against %s: %d for a series it does not "
              "have, and %d rejection probes" % (len(left), "probe" if len(left) == 1 else "probes",
                                                 target.name, len(left) - rejections, rejections),
              file=sys.stderr)
    return taken


def _cut(modules: list) -> int:
    """Cuts the probes of each module of `modules` (cut_probes), and returns
    the exit code: 1 when a probe's checks failed."""
    probes = [probe for module in modules for probe in _probes_of(module)]
    result = cut_probes(probes)
    print("%d cut, %d not cut%s" % (len(result.cut), len(result.failed),
                                    ": " + ", ".join(result.failed) if result.failed else ""))
    return 1 if result.failed else 0


def _run_probes_of(module: str, tjc_series: str = None) -> list:
    """Returns the probes that `run` checks in the module
    tools.tft.probing.`module`. These are the module's PROBES, unless
    `tjc_series` is given and the module's X_SERIES_PROBES has probes for
    that series. In that case they are those probes."""
    probes = _probes_of(module)
    if tjc_series is not None:
        found = importlib.import_module("tools.tft.probing." + module)
        probes = getattr(found, "X_SERIES_PROBES", {}).get(tjc_series, probes)
    return probes


def _probes_of(module: str, tjc_series: str = None) -> list:
    """Returns the PROBES of the module tools.tft.probing.`module`, or with
    `tjc_series` its probes on that TJC series, from its X_SERIES_PROBES.
    Raises ProbeError when there is no such module, or it has none."""
    name = "tools.tft.probing." + module
    try:
        found = importlib.import_module(name)
    except ModuleNotFoundError as error:
        # Only the module asked for, or a package it would be in: one it
        # imports that is missing is a fault of its own, which its traceback
        # shows.
        if error.name != name and not name.startswith("%s." % error.name):
            raise
        raise ProbeError("there is no module %s" % name) from None
    if tjc_series is not None:
        probes = getattr(found, "X_SERIES_PROBES", {}).get(tjc_series)
        if not probes:
            raise ProbeError("%s lists no probes on %s in X_SERIES_PROBES" % (name, tjc_series))
        return probes
    if not hasattr(found, "PROBES"):
        raise ProbeError("%s lists no PROBES" % name)
    return found.PROBES


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
