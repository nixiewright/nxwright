"""Compares the project files that the TJC Editor saves for the same project
on a model of its X5 series, and on models of its X2, X3, and X7 series. The
comparison shows whether nxwright can build projects for those series the
same way it builds X5 projects.

    python tools/editor/x_series.py <project.HMI> <output folder>

<project.HMI> must be a project for the TJC8048X543, a model of the X5
series, such as one that nxwright built. A dedicated TJC Editor named
x-series opens it, changes its model in the device settings (editor.py
change-model), and saves a copy for each of four models: the TJC8048X543
itself (X5), the TJC8048X243 (X2), the TJC8048X343 (X3), and the
TJC8048X743 (X7). Even the
X5 copy goes through the device settings, because they also set the
project's encoding. All four models are 4.3-inch screens of 800 by 480
pixels, so no page is resized.

The script then compares each copy with the X5 one, block by block, and
writes report.md in the output folder. The report lists each component that
is missing on a page, and each byte that differs, except the bytes that
change with the model: the stamps, and the manifest's series code and device
ID.

Run it with nxwright's own Python, from nxwright's folder. The TJC Editor
must be installed. The script reuses any project that an earlier run saved
in the output folder. Delete a project to have it saved again.
"""
import argparse
import os
from pathlib import Path
import sys

# Run as a script, so the folder above tools/ is put first on the import path.
NXWRIGHT_FOLDER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(NXWRIGHT_FOLDER))

from nxwright import NxwrightError  # noqa: E402
from nxwright.project.container import HmiContainer  # noqa: E402
from nxwright.project.page_block import parse_page  # noqa: E402
from tools.editor.editor_brands import TJC_EDITOR, model_with_device_id  # noqa: E402
from tools.editor.tjc_runs import Stopped, close_editor, run_tool, tjc_environment  # noqa: E402

EDITOR_NAME = "x-series"
HOLDER = "x-series-%d" % os.getpid()
# The model the project is built on, and the models it is moved to, by series.
X5_MODEL = "TJC8048X543"
MOVED_TO = {"X2": "TJC8048X243", "X3": "TJC8048X343", "X7": "TJC8048X743"}
# The bytes that change with the model: the manifest's stamp, series code,
# and device ID, and the stamp of each page block.
MANIFEST_BY_MODEL = frozenset(range(0, 4)) | {11} | frozenset(range(16, 20))
PAGE_BY_MODEL = frozenset(range(0, 4))
# How many bytes of each side the report shows for a run of differing bytes.
SHOWN_BYTES = 16


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args(arguments)
    try:
        saved = save_projects(options.project.resolve(), options.output.resolve())
        report = report_text({series: compare_projects(read_blocks(saved["X5"]),
                                                       read_blocks(path))
                              for series, path in saved.items() if series != "X5"})
    except Stopped as error:
        print("Stopped: %s" % error, file=sys.stderr)
        return 1
    (options.output / "report.md").write_text(report, encoding="utf-8")
    print("Wrote %s" % (options.output / "report.md"))
    return 0


def save_projects(project: Path, output: Path) -> dict:
    """Has the dedicated TJC Editor save `project` for the X5 model and for
    each model of MOVED_TO, and returns {series: the saved project's path}.
    A project already saved in `output` is kept. The device settings do not
    show the models' names, so each saved project's model is checked from
    its device ID. Closes the TJC Editor at the end."""
    environment = tjc_environment(EDITOR_NAME)
    output.mkdir(parents=True, exist_ok=True)
    saved = {}
    run_tool(environment, "hold", HOLDER, "--minutes", "30")
    try:
        for series, model in [("X5", X5_MODEL)] + list(MOVED_TO.items()):
            path = output / ("%s.HMI" % series.lower())
            if not path.exists():
                tile = TJC_EDITOR.new_project.models[series].index(model) + 1
                run_tool(environment, "open", str(project), "--as", HOLDER)
                run_tool(environment, "change-model", "--series", series, "--tile", str(tile),
                         "--as", HOLDER)
                run_tool(environment, "save", str(path), "--as", HOLDER)
            found = model_with_device_id([model], read_blocks(path)["main.HMI"][16:20])
            if found is None:
                raise Stopped("%s is not a project of %s" % (path, model))
            saved[series] = path
    finally:
        close_editor(environment, HOLDER)
    return saved


def read_blocks(path: Path) -> dict:
    """The live blocks of the project file `path`, by name."""
    try:
        return HmiContainer.from_file(path).blocks
    except (OSError, NxwrightError) as error:
        raise Stopped("failed to read %s: %s" % (path, error)) from None


def compare_projects(x5: dict, other: dict) -> list:
    """Returns, as lines of text, how the blocks of `other` differ from
    those of `x5`. Both are given as {name: bytes}. The lines give the blocks that
    only one side has, each run of differing bytes, and the components of
    each page that only one side has. Bytes that differ by model
    (MANIFEST_BY_MODEL, PAGE_BY_MODEL) are left out."""
    found = []
    for name in sorted(set(x5) - set(other)):
        found.append("block %s: only on X5" % name)
    for name in sorted(set(other) - set(x5)):
        found.append("block %s: not on X5" % name)
    for name in sorted(set(x5) & set(other)):
        skipped = MANIFEST_BY_MODEL if name == "main.HMI" \
            else PAGE_BY_MODEL if name.endswith(".pa") else frozenset()
        found += ["block %s, %s" % (name, run) for run in differing_runs(x5[name], other[name],
                                                                        skipped)]
        if name.endswith(".pa"):
            found += ["block %s: %s" % (name, line)
                      for line in missing_components(x5[name], other[name])]
    return found


def differing_runs(a: bytes, b: bytes, skipped=frozenset()) -> list:
    """Returns, as lines of text, each run of offsets at which `a` and `b`
    differ, with the bytes of each side. Offsets in `skipped` are left out.
    If `a` and `b` differ in size, the first line gives both sizes, and the
    bytes past the end of the shorter one count as one run."""
    found = []
    if len(a) != len(b):
        found.append("sizes %d on X5 and %d here" % (len(a), len(b)))
    offsets = [offset for offset in range(min(len(a), len(b)))
               if a[offset] != b[offset] and offset not in skipped]
    if len(a) != len(b):
        offsets.append(min(len(a), len(b)))
    runs = []
    for offset in offsets:
        if runs and offset == runs[-1][1] + 1:
            runs[-1][1] = offset
        else:
            runs.append([offset, offset])
    for start, end in runs:
        found.append("bytes %d to %d: %s on X5, %s here"
                     % (start, end, _shown(a[start:end + 1]), _shown(b[start:end + 1])))
    return found


def _shown(data: bytes) -> str:
    """The first SHOWN_BYTES of `data`, in hexadecimal."""
    text = data[:SHOWN_BYTES].hex(" ")
    return (text + " ...") if len(data) > SHOWN_BYTES else (text or "nothing")


def missing_components(x5_page: bytes, other_page: bytes) -> list:
    """Returns the components, by name, that only one of two page blocks has."""
    x5, other = _component_names(x5_page), _component_names(other_page)
    return (["component %s: only on X5" % name for name in x5 if name not in other]
            + ["component %s: not on X5" % name for name in other if name not in x5])


def _component_names(page: bytes) -> list:
    try:
        objects = parse_page(page).objects
    except NxwrightError as error:
        raise Stopped("failed to read a page block: %s" % error) from None
    return [(each.attribute("objname") or b"").decode("latin-1") for each in objects]


def report_text(compared: dict) -> str:
    """Returns the report in Markdown. `compared` gives the lines of
    compare_projects for each series, as {series: lines}."""
    models = ["%s for %s" % (model, series)
              for series, model in [("X5", X5_MODEL)] + list(MOVED_TO.items())]
    lines = ["# The X series' project files, compared with X5's", "",
             "The TJC Editor saved each project after changing its model in the device "
             "settings. The models are %s, and %s." % (", ".join(models[:-1]), models[-1]),
             "Bytes that differ by model are left out: the manifest's stamp, series code, and "
             "device ID, and the stamps of pages.", ""]
    for series, found in compared.items():
        lines += ["## %s" % series, ""]
        lines += ["- %s" % line for line in found] if found else ["No other difference."]
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
