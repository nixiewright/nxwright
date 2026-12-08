"""Checks nxwright's component types and defaults against the TJC Editor's
toolbox, on every TJC series (README.md).

    python tools/editor/tjc_toolbox.py [folder]

Run it with the tool's own Python, from nxwright's folder, with
NXWRIGHT_EDITOR set to the TJC Editor's program.

For each series, the script builds a project from the series' TJC base
folder in tools/tft/probes/, with one picture added for the types that show
a picture. The page is left unlocked, because add-component cannot add to a
locked page. The script then adds one component of each toolbox type with
`editor.py add-component`, and catalogs and compiles the project.

Each series' projects, catalog, TFT file, and result.json go in
`folder/<series>`, and `report.md` goes in `folder`. By default, `folder` is
`tools/editor/build/tjc-toolbox`, which git ignores, because the catalogs
contain the TJC Editor's hints, and those are not nxwright's to publish. If
a stopped run left a series' result.json in the folder, the script reuses
it. Delete that file to redo the series.

The script holds the dedicated Editor while it runs, as
`tjc-toolbox-<process ID>` (editor.py hold).
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

# Put the folder above tools/ first on the import path, so that the script
# can import nxwright and tools when it is run directly.
NXWRIGHT_FOLDER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(NXWRIGHT_FOLDER))

from PIL import Image  # noqa: E402

from nxwright.project.component_defaults import DEFAULTS_FILE  # noqa: E402
from tools.editor.catalog import compare, merge, report_markdown  # noqa: E402
from tools.editor.editor_brands import TJC_EDITOR, brand_driven  # noqa: E402

EDITOR = Path(__file__).resolve().parent / "editor.py"
PROBES = NXWRIGHT_FOLDER / "tools" / "tft" / "probes"
# Each series, and its TJC base folder.
BASES = {"T0": PROBES / "tjc" / "T", "K0": PROBES / "tjc" / "K", "T1": PROBES / "tjc" / "F",
         "X2": PROBES / "tjc-x2" / "P", "X3": PROBES / "tjc-x3" / "P",
         "X5": PROBES / "tjc" / "P", "X7": PROBES / "tjc-x7" / "P"}
PAGE = "page0"
HOLDER = "tjc-toolbox-%d" % os.getpid()


def main(arguments: list) -> int:
    if brand_driven() is not TJC_EDITOR:
        print("Stopped: set NXWRIGHT_EDITOR to the TJC Editor's program", file=sys.stderr)
        return 1
    folder = Path(arguments[0] if arguments else NXWRIGHT_FOLDER / "tools" / "editor" / "build"
                  / "tjc-toolbox").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    held = _editor("hold", HOLDER, "--minutes", "60")
    if held.returncode != 0:
        print(held.stderr.strip(), file=sys.stderr)
        return 1
    results = {}
    try:
        for series, base in BASES.items():
            results[series] = _series(folder / series, base)
    finally:
        _editor("quit", "--as", HOLDER)
        released = _editor("release", HOLDER)
        if released.returncode != 0:
            print("The hold %s was not released: %s" % (HOLDER, released.stderr.strip()),
                  file=sys.stderr)
    defaults = tomllib.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    (folder / "report.md").write_text(_report(results, defaults), encoding="utf-8")
    print("Wrote %s" % (folder / "report.md"))
    return 0


def _series(folder: Path, base: Path) -> dict:
    """Makes, catalogs, and compiles the project of one series in `folder`,
    and returns {"added": {toolbox name: component list item, or None when
    the toolbox did not add it}, "catalog": the catalog, or None,
    "compiled": what the compile said}."""
    catalog_file = folder / "catalog.json"
    result_file = folder / "result.json"
    if result_file.exists():
        print("Reusing %s" % result_file)
        return json.loads(result_file.read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / "source"
    if source.exists():
        shutil.rmtree(source)
    shutil.copytree(base, source)
    picture = folder / "picture.png"
    Image.new("RGB", (40, 30), (40, 120, 200)).save(picture)
    _nxwright("picture", str(source), str(picture))
    built, added_project = folder / "built.HMI", folder / "added.HMI"
    for project in (built, added_project):
        if project.exists():
            project.unlink()
    _nxwright("build", "--no-lock", str(source), str(built))
    _required("open", str(built))
    added = {}
    for name in TJC_EDITOR.toolbox:
        done = _editor("add-component", PAGE, name, "--as", HOLDER)
        if done.returncode == 0:
            added[name] = done.stdout.strip().removeprefix("Added ").rsplit(" to ", 1)[0]
        else:
            added[name] = None
            print("%s: %s" % (name, done.stderr.strip()), file=sys.stderr)
            _editor("close-message", "--as", HOLDER)
    _required("save", str(added_project))
    _required("open", str(added_project))
    # The script reads the hints on every series, because they differ
    # between series. For example, only the X series offer 3 (transparent)
    # for a gauge's sta.
    _required("catalog", str(catalog_file), "--variant", folder.name)
    compiled = folder / "tft"
    compiled.mkdir(exist_ok=True)
    done = _editor("tft", str(compiled), "--as", HOLDER)
    result = {"added": added, "catalog": json.loads(catalog_file.read_text(encoding="utf-8")),
              "compiled": (done.stdout + done.stderr).strip()}
    result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def _report(results: dict, defaults: dict) -> str:
    """The report: the type number of each toolbox entry on each series,
    then, for each series, how its catalog compares with nxwright's
    component defaults (catalog.compare), and what its compile said."""
    series = list(results)
    lines = ["# The TJC Editor's toolbox, by series", "",
             "| Toolbox entry | %s |" % " | ".join(series),
             "| --- |" + " --- |" * len(series)]
    for name in TJC_EDITOR.toolbox:
        cells = []
        for one in series:
            item = results[one]["added"].get(name)
            cells.append("not added" if item is None else
                         str(_type_of(results[one]["catalog"], item.split("(")[0])))
        lines.append("| %s | %s |" % (name, " | ".join(cells)))
    for one in series:
        catalog = results[one]["catalog"]
        lines += ["", "## %s" % one, "", "The compile: %s" % results[one]["compiled"], ""]
        lines.append(report_markdown(merge([catalog]), compare(merge([catalog]), catalog,
                                                               defaults)))
    return "\n".join(lines) + "\n"


def _type_of(catalog: dict, component: str):
    """The type number the catalog gives `component` of the page, or "?"."""
    return next((entry["type"] for entry in catalog["objects"]
                 if entry["component"] == component), "?")


def _required(*command: str):
    """Runs one command of editor.py under the hold HOLDER, and stops the run
    if it fails."""
    done = _editor(*command, "--as", HOLDER)
    if done.returncode != 0:
        sys.exit("Stopped: editor.py %s: %s" % (command[0], done.stderr.strip()))
    return done


def _editor(*command: str) -> subprocess.CompletedProcess:
    """Runs one command of editor.py, capturing what it says."""
    return subprocess.run([sys.executable, str(EDITOR)] + list(command), cwd=NXWRIGHT_FOLDER,
                          capture_output=True, text=True, encoding="utf-8")


def _nxwright(*command: str):
    """Runs one nxwright command, and stops the run if it fails."""
    done = subprocess.run([sys.executable, str(NXWRIGHT_FOLDER / "run.py")] + list(command),
                          cwd=NXWRIGHT_FOLDER, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        sys.exit("Stopped: nxwright %s: %s" % (command[0], done.stderr.strip()))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
