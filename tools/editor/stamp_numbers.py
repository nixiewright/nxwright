"""Reads the stamp number of every screen model of the TJC Editor, by having
a dedicated TJC Editor make one new project per model (editor.py new).

    python tools/editor/stamp_numbers.py <output folder>

A model's stamp number is the part of a manifest's stamp that comes from
the screen model (nxwright/project/stamp.py). It cannot be worked out from
the model's name, so the script reads it from projects that the TJC Editor
saved. The device settings show each series' models as tiles, without their
names. A dedicated TJC Editor named stamp-numbers makes a project at
0 degrees from each tile, and the script finds each model's name from its
project's device ID (editor_brands.model_with_device_id). The script also
makes one model's project at 90, 180, and 270 degrees, to show that the
rotation does not change the number.

In the output folder, the script writes table.json and table.md, which give
each model's TJC series, name, series code, device ID, stamp number,
diagonal, size, flash, RAM, and frequency. It also keeps each project there,
with the text of its tile, so that a run that stopped can pick up where it
left off.

Run it with nxwright's own Python, from nxwright's folder. The TJC Editor
must be installed.
"""
import argparse
import json
import os
from pathlib import Path
import sys

# Run as a script, so the folder above tools/ is put first on the import path.
NXWRIGHT_FOLDER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(NXWRIGHT_FOLDER))

from nxwright import NxwrightError  # noqa: E402
from nxwright.project.container import HmiContainer  # noqa: E402
from nxwright.project.stamp import stamp_number  # noqa: E402
from tools.editor.editor_brands import TJC_EDITOR, model_with_device_id  # noqa: E402
from tools.editor.model_list import listed_model  # noqa: E402
from tools.editor.tjc_runs import Stopped, close_editor, run_tool, tjc_environment  # noqa: E402

EDITOR_NAME = "stamp-numbers"
HOLDER = "stamp-numbers-%d" % os.getpid()
# The model whose project is made at every rotation, given by its series and
# tile, and the rotations it is made at besides 0 degrees.
TURNED = ("T0", 2)
ROTATIONS = (90, 180, 270)
# What `new` prints before the tile's text.
_TILE_TEXT = ", from the tile "


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    options = parser.parse_args(arguments)
    output = options.output.resolve()
    try:
        made = make_projects(output)
        rows = [table_row(series, tile_text, path) for series, tile_text, path in made[0]]
        turned = {rotation: _project_stamp(path) for rotation, path in made[1].items()}
    except Stopped as error:
        print("Stopped: %s" % error, file=sys.stderr)
        return 1
    (output / "table.json").write_text(json.dumps({"models": rows, "turned": turned}, indent=2),
                                       encoding="utf-8")
    (output / "table.md").write_text(table_text(rows, turned), encoding="utf-8")
    print("Wrote %s and %s" % (output / "table.json", output / "table.md"))
    return 0


def make_projects(output: Path) -> tuple:
    """Has the dedicated TJC Editor make, in `output`, a project at 0 degrees
    for each tile of each series, and a project of TURNED at each of
    ROTATIONS. Returns a list of (series, the tile's text, the project's
    path), and {rotation: the project's path} for TURNED, 0 degrees
    included. A project that an earlier run made is kept, with the text of
    its tile. Closes the TJC Editor at the end."""
    environment = tjc_environment(EDITOR_NAME)
    output.mkdir(parents=True, exist_ok=True)
    made, turned = [], {}
    run_tool(environment, "hold", HOLDER, "--minutes", "60")
    try:
        for series in TJC_EDITOR.series:
            for tile in range(1, len(TJC_EDITOR.new_project.models[series]) + 1):
                path = output / ("%s-%02d.HMI" % (series, tile))
                made.append((series, _made(environment, path, series, tile, 0), path))
                if (series, tile) == TURNED:
                    turned[0] = path
        for rotation in ROTATIONS:
            path = output / ("%s-%02d-at-%d.HMI" % (*TURNED, rotation))
            _made(environment, path, *TURNED, rotation)
            turned[rotation] = path
    finally:
        close_editor(environment, HOLDER)
    return made, turned


def _made(environment: dict, path: Path, series: str, tile: int, rotation: int) -> str:
    """Makes the project `path`, unless an earlier run made it, and returns
    the text of its tile, which is kept in a file beside the project."""
    kept = path.with_suffix(".tile.txt")
    if path.exists() and not kept.exists():
        raise Stopped("%s has no %s beside it. Delete the project to have it made again."
                      % (path, kept.name))
    if not path.exists():
        printed = run_tool(environment, "new", str(path), "--series", series, "--tile",
                           str(tile), "--rotation", str(rotation), "--as", HOLDER)
        if _TILE_TEXT not in printed:
            raise Stopped("editor.py new did not print the tile's text: %s" % printed)
        kept.write_text(printed.rsplit(_TILE_TEXT, 1)[1].strip(), encoding="utf-8")
        print("Made %s" % path.name, flush=True)
    return kept.read_text(encoding="utf-8")


def _manifest(path: Path) -> bytes:
    try:
        return HmiContainer.from_file(path).blocks["main.HMI"]
    except (OSError, KeyError, NxwrightError) as error:
        raise Stopped("failed to read the manifest of %s: %s" % (path, error)) from None


def _project_stamp(path: Path) -> str:
    return "0x%08X" % stamp_number(_manifest(path))


def table_row(series: str, tile_text: str, path: Path) -> dict:
    """The row of the table for the project `path`, made from a tile of
    `series` whose text is `tile_text`."""
    manifest = _manifest(path)
    name = model_with_device_id(TJC_EDITOR.new_project.models[series], manifest[16:20])
    if name is None:
        raise Stopped("%s has the device ID %s, which does not match any model of the %s series"
                      % (path, manifest[16:20].hex(" "), series))
    try:
        specs = listed_model(series, tile_text)
    except ValueError as error:
        raise Stopped(str(error)) from None
    return {"series": series, "name": name, "series_code": manifest[11],
            "device_id": manifest[16:20].hex(" "), "stamp_number": _project_stamp(path),
            "inch": specs["inch"], "width": specs["width"], "height": specs["height"],
            "flash": specs["flash"], "ram": specs["ram"], "frequency": specs["frequency"]}


def table_text(rows: list, turned: dict) -> str:
    """The table of `rows` in Markdown, and the stamp numbers of the turned
    model, `turned`, by rotation."""
    lines = ["# The TJC Editor's screen models", "",
             "| Series | Model | Series code | Device ID | Stamp number | Inches | Size | Flash "
             "| RAM | Frequency |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += ["| %(series)s | %(name)s | %(series_code)d | %(device_id)s | %(stamp_number)s "
              "| %(inch)s | %(width)dx%(height)d | %(flash)s | %(ram)s | %(frequency)s |" % row
              for row in rows]
    lines += ["", "Stamp numbers of tile %d of %s at each rotation: %s." % (
        TURNED[1], TURNED[0], ", ".join("%s at %d degrees" % (stamp, rotation)
                                        for rotation, stamp in sorted(turned.items()))), ""]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
