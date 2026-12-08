"""The probes of older releases of the Nextion Editor and the TJC Editor,
whose TFT files nxwright does not write. Each probe keeps the pieces of the
release's file as its fixtures, without comparing them with anything
(probe_runner.kept_from_the_editor). The decompiler's tests then read the
numbers that each release gives its code (decompiling/numbers.py,
ResearchNotes/tft/older-editors.md, Where each change begins).

The Nextion Editor's probes cover each release from 1.60.1 to 1.68.1 where a
change of numbers or layout begins. The TJC Editor's probes cover its
releases from 1.60.2 to 1.68.2, on T0, K0, T1, and X5, and on each of X2,
X3, and X7 that a release has (tjc_series_probes). They keep fixtures of
their own (fixtures_of). Each release has a module of its own, such as
editor_1_61_1_probes.py or tjc_editor_1_65_5_probes.py, because `probe keep`
keeps every probe of the module it is given. The TJC Editor 1.60.2 and 1.64.1
also have a module of probes that compile components, pictures, and fonts,
such as tjc_editor_1_64_1_component_probes.py (tjc_probes_like).

Each release has one probe of program.s for each series. It uses the
commands and system variables whose numbers change across the releases, and
the command just above each gap. It leaves out the ones that the release
lacks, because the release refuses them.

The Nextion Editor 1.60.1 opens nxwright's projects of P only when each page
has the attribute disup, which later releases dropped, so its probes of P
add it to the project nxwright built (with_disup).
"""
from pathlib import Path
import re

from nxwright.tft.firmware_versions import TJC_SERIES_PROBED_SINCE
from tools.tft.probing import (compile_probes, f_probes, frame_probes, k_probes, p_probes,
                                statement_probes)
from nxwright.project.screen_models import model_named
from tools.tft.probing.probe_runner import TJC_SERIES_MODELS, Probe, change_built_pages

# The lines of each series' probe of program.s, on T and K, on P and E, and
# on F.
_T_LINES = ("getv sys0", 'spstr "a,b",sys0,",",1', "draw 1,1,10,10,RED", "covx sys0,sys1,0,0",
            'print "hi"', "printh ff", "doevents", "setbaudz 0", "sys0=baud", "sys0=portbusy")
_P_LINES = ("getv sys0", 'spstr "a,b",sys0,",",1', "beep 100", "meup 0,1", "gets 0,0",
            "sets 1,2", "beepset 0,0", "xnum 0,0,0,0,0,0,0,0,0,0", "cuts 0,0,0,0,0,0,0",
            "cfguart sys0,1,2,3", "page 0", "repo sys0,0", 'pa_q "ni",sys0', "addt 1,0,100",
            "draw 1,1,10,10,RED", 'print "hi"', 'crcputs "abc",0', "crcrest 0+1,0xFFFF",
            "doevents", "setbaudz 0", "sys0=scache", "sys0=volume", "sys0=portbusy",
            "sys0=baud")
_F_LINES = ("beep 100", "cfgpio 0,0,0", "piccolor 0,0,0,sys0", "getv sys0",
            'spstr "a,b",sys0,",",1', 'pa_q "ni",sys0', "showqq", "draw 1,1,10,10,RED",
            'print "hi"', "doevents", "setbaudz 0", "xnum 0,0,0,0,0,0,0,0,0,0", "repo sys0,0",
            "wepo 5,0", "gets 0,0", "sets 1,2", "cuts 0,0,0,0,0,0,0", "sys0=pio0", "sys0=pwmf",
            "sys0=baud", "sys0=lowpower", "sys0=portbusy", "sys0=BLUE")
_LINES = {"T": _T_LINES, "K": _T_LINES, "P": _P_LINES, "E": _P_LINES, "F": _F_LINES}
# What each release refuses of those lines, on each series it has, by the
# command or system variable named.
_P_BEFORE_1_65 = {"getv", "beep", "meup", "gets", "sets", "beepset"}
_P_BEFORE_1_63 = _P_BEFORE_1_65 | {"xnum", "cuts", "cfguart", "scache"}
_REFUSED = {
    (1, 60, 1): {"T": {"getv", "spstr"}, "K": {"getv", "spstr"}, "P": _P_BEFORE_1_63 | {"spstr"}},
    (1, 61, 1): {"T": {"getv"}, "K": {"getv"}, "P": _P_BEFORE_1_63},
    (1, 63, 1): {"T": {"getv"}, "K": {"getv"}, "P": _P_BEFORE_1_65,
                 "F": {"beep", "cfgpio", "xnum", "cuts", "gets", "sets", "pio0", "pwmf"}},
    (1, 65, 0): {"T": set(), "K": set(), "P": set(), "F": {"beep", "cfgpio", "pio0", "pwmf"}},
    (1, 67, 1): {"F": {"cfgpio", "pio0", "pwmf"}},
    (1, 68, 1): {"F": set(), "E": set()},
}
# The lines that each older TJC Editor release refuses, on T0, K0, T1, and
# X5, found by compiling the lines in each release. Each series is given by
# the letter nxwright uses for it, such as F for T1.
_F_GPIO = {"cfgpio", "pio0", "pwmf"}
_F_BEFORE_1_65 = _F_GPIO | {"beep", "xnum", "cuts", "gets", "sets"}
_F_BEFORE_1_63 = _F_BEFORE_1_65 | {"getv", "repo", "wepo", "piccolor"}
_TJC_REFUSED = {
    (1, 60, 2): {"T": {"getv", "spstr"}, "K": {"getv", "spstr"}, "P": _P_BEFORE_1_63 | {"spstr"},
                 "F": _F_BEFORE_1_63 | {"spstr"}},
    (1, 61, 7): {"T": {"getv"}, "K": {"getv"}, "P": _P_BEFORE_1_63, "F": _F_BEFORE_1_63},
    (1, 63, 1): {"T": {"getv"}, "K": {"getv"}, "P": _P_BEFORE_1_65, "F": _F_BEFORE_1_65},
    (1, 64, 1): {"T": {"getv"}, "K": {"getv"}, "P": {"getv"}, "F": _F_BEFORE_1_65},
    (1, 65, 5): {"T": set(), "K": set(), "F": _F_GPIO, "P": set()},
    (1, 66, 1): {"T": set(), "K": set(), "F": _F_GPIO, "P": set()},
    (1, 66, 2): {"T": set(), "K": set(), "F": _F_GPIO, "P": set()},
    (1, 66, 3): {"T": set(), "K": set(), "F": _F_GPIO, "P": set()},
    (1, 67, 1): {"T": set(), "K": set(), "F": _F_GPIO, "P": set()},
    (1, 67, 2): {"T": set(), "K": set(), "F": set(), "P": set()},
    (1, 67, 6): {"T": set(), "K": set(), "F": set(), "P": set()},
    (1, 68, 1): {"T": set(), "K": set(), "F": set(), "P": set()},
    (1, 68, 2): {"T": set(), "K": set(), "F": set(), "P": set()},
}


def fixtures_of(version: tuple, tjc: bool = False, tjc_series: str = None) -> str:
    """Returns the folder of the fixtures of the probes of the Nextion Editor
    `version`, such as editor-1-61-1, or, with `tjc`, of the TJC Editor
    `version`, such as tjc-editor-1-67-1. With `tjc_series`, such as "X2",
    the folder is that of the probes on that series' model, such as
    tjc-editor-1-67-1-x2. The folder's name also starts each probe's name."""
    folder = ("tjc-editor-%d-%d-%d" if tjc else "editor-%d-%d-%d") % version
    return folder + "-" + tjc_series.lower() if tjc_series else folder


def program_probes(version: tuple, tjc: bool = False) -> list:
    """Returns the probes of program.s of the Nextion Editor `version`, one
    for each series it has. With `tjc`, returns those of the TJC Editor
    `version`, one for each of T0, K0, T1, and X5."""
    refused_by_series = (_TJC_REFUSED if tjc else _REFUSED)[version]
    return [_kept(version, "%s-program" % series.lower(), series,
                  statement_probes.program_lines([line for line in _LINES[series]
                                                  if _named(line) not in refused]), tjc)
            for series, refused in refused_by_series.items()]


def layout_probes(version: tuple, projects: dict) -> list:
    """Returns the probes of the Nextion Editor `version` of the projects of
    `projects`, {series: [probe of that series to take the project of]}."""
    return [_kept(version, probe.name, series, probe.change)
            for series, probes in projects.items() for probe in probes]


def tjc_probes_like(version: tuple, probes: list, nextion_version: tuple) -> list:
    """Returns probes of the TJC Editor `version` that keep the same projects
    as `probes`, which are probes of the Nextion Editor `nextion_version`.
    Each new probe has the name of its Nextion probe, without the folder
    name it starts with, such as editor-1-63-3 (fixtures_of)."""
    prefix = fixtures_of(nextion_version) + "-"
    return [_kept(version, probe.name[len(prefix):], probe.base, probe.change, tjc=True)
            for probe in probes]


def tjc_series_probes(version: tuple, components: list = (), components_on: tuple = (),
                      lacked_in_release: dict = None) -> dict:
    """Returns {series: probes} of the TJC Editor `version`, for each of X2,
    X3, and X7 that the release has (firmware_versions.TJC_SERIES_PROBED_SINCE).
    Each series gets the probe of program.s of P. A series in `components_on`
    also gets the probes of `components`, which are probes of P of the same
    release, except those of a type that the series does not have:
      - a type that the series' model lacks (ScreenModel.types_lacked),
        because nxwright's build rejects it;
      - a type that `lacked_in_release` ({series: types}) lists for the
        series, because this release's compile rejects it.
    Each probe keeps its fixtures in the series' own folder, and
    `probe keep --tjc-series` keeps them on the series' model."""
    found = {}
    for series, since in TJC_SERIES_PROBED_SINCE.items():
        if version < since:
            continue
        refused = _TJC_REFUSED[version]["P"]
        program = statement_probes.program_lines([line for line in _P_LINES
                                                  if _named(line) not in refused])
        found[series] = [_kept(version, "p-program", "P", program, True, series)]
        if series in components_on:
            prefix = fixtures_of(version, tjc=True) + "-"
            lacked = (model_named(TJC_SERIES_MODELS[series]).types_lacked
                      + tuple((lacked_in_release or {}).get(series, ())))
            found[series] += [_kept(version, probe.name[len(prefix):], "P", probe.change, True,
                                    series)
                              for probe in components if probe.base == "P"
                              and not _of_a_type_in(probe.name, lacked)]
    return found


def _of_a_type_in(name: str, types: tuple) -> bool:
    """Returns whether the probe named `name` is of one of `types`, such as
    "video". A probe's name contains the type's own word, or "sound" for
    an audio and "animation" for a gmov."""
    words = {"video": ("video",), "audio": ("audio", "sound"), "gmov": ("gmov", "animation"),
             "external-picture": ("external-picture",)}
    return any(word in name for kind in types for word in words[kind])


def tjc_pictures_and_fonts_probes(version: tuple) -> list:
    """Returns probes of the TJC Editor `version` that keep a project of
    forty pictures and eight fonts on each of T0, K0, T1, and X5."""
    return [_kept(version, probe.name, probe.base, probe.change, tjc=True)
            for module in (compile_probes, k_probes, f_probes, p_probes) for probe in module.PROBES
            if probe.name.endswith("compile-T-forty-pictures-and-eight-fonts")]


def with_disup(project: Path):
    """Gives each page of the project file `project` the attribute disup, a
    byte of 0, after its drag. The Nextion Editor 1.60.1 writes disup in
    each page of a P project, and opens such a project only when each page
    has it."""
    change_built_pages(project, _page_with_disup)


def _page_with_disup(text: str) -> str:
    """Returns the dump `text` of a page with disup after the drag of its
    object 0, the page itself, and the count of its attributes one more."""
    head, start, rest = text.partition("object 0 ")
    body, end, tail = rest.partition("\nobject ")
    count = int(re.search(r"marker att-(\d+)", body).group(1))
    if "\n  drag = 0\n" not in body:
        raise ValueError("the page's dump gives no drag of 0 to put disup after")
    body = body.replace("marker att-%d" % count, "marker att-%d" % (count + 1), 1)
    body = body.replace("\n  drag = 0\n", "\n  drag = 0\n  disup:u8 = 0\n", 1)
    return head + start + body + end + tail


def _kept(version: tuple, name: str, series: str, change, tjc: bool = False,
          tjc_series: str = None) -> Probe:
    """Returns the probe named after `name` on `series`, which makes `change`
    to its base folder, kept as the Nextion Editor `version` writes it, or
    with `tjc` the TJC Editor `version`, on `tjc_series`'s model if given."""
    built_change = with_disup if version == (1, 60, 1) and series == "P" else None
    fixtures = fixtures_of(version, tjc, tjc_series)
    return Probe("%s-%s" % (fixtures, name), series, change, None, frame_probes.editor_pieces,
                 fixtures, built_change=built_change)


def _named(line: str) -> str:
    """Returns the command a line of program.s starts with, or the system
    variable it reads, as sys0=baud reads baud."""
    if line.startswith("sys0="):
        return line[len("sys0="):]
    return line.split(" ", 1)[0]
