"""Catalogs every attribute the Editor shows, for every component type: the
every-component project as nxwright builds it, then its variants, each with
its choice attributes set to one choice. Merges the catalogs, compares them
with nxwright's component defaults, and writes a report (report.md). Last, it
checks that none of nxwright's own descriptions of attributes equals an
Editor's hint, and says which do.

    python tools/editor/catalog_variants.py [folder]

Run it with the tool's own Python, from nxwright's folder. It writes the
projects, the catalogs, `merged.json`, `skipped.json`, and `report.md` to
`folder`, by default `tools/editor/build/catalog`. git ignores that folder,
because the files contain the Editor's hints, which are not nxwright's to
publish. It deletes nothing. For its run, it holds the dedicated Editor as
`catalog-variants-<its process ID>` (editor.py hold), and stops at once if
someone else holds it.

The Attribute panel shows only the attributes that apply under the current
choices, such as `pic` once a text's `sta` is "image". So variant k sets every
choice attribute of every component to its choice k, where it has one. The
first catalog is read in full. Each variant's catalog is read with
`--known`, which skips the clicks for hints already read. If the Editor
refuses a variant, the run skips that variant and records the reason in
`skipped.json`. A project or catalog that a stopped run left in the folder is
used as it is. Delete one to have the script make it again.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

# Run as a script, so the folder above tools/ is put first on the import path.
NXWRIGHT_FOLDER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(NXWRIGHT_FOLDER))

from nxwright.project.attribute_descriptions import describe  # noqa: E402
from nxwright.project.component_defaults import DEFAULTS_FILE  # noqa: E402
from nxwright.project.device_settings import DeviceSettings  # noqa: E402
from nxwright.project.new_project import write_new_project  # noqa: E402
from nxwright.project.page_header import default_header_21  # noqa: E402
from nxwright.project.screen_models import TJC, model_named  # noqa: E402
from tools.editor.editor_brands import TJC_EDITOR, brand_driven  # noqa: E402
from tools.editor.catalog import (compare, copied_hints, merge, most_choices,  # noqa: E402
                                  report_markdown, variant_settings, with_values)

# The dump of a project with one newly added component of each type, and
# the settings that tests/test_every_component.py builds it with. For the
# TJC Editor, _build uses TJC_SETTINGS instead, on the TJC8048X570, the X5
# model with the same size and diagonal as the NX8048P070.
FIXTURE = NXWRIGHT_FOLDER / "tests" / "fixtures" / "every-component"
SETTINGS = DeviceSettings(model_named("NX8048P070"), 180, "iso-8859-1")
TJC_SETTINGS = DeviceSettings(model_named("TJC8048X570"), 180, "iso-8859-1")
PAGE_FILE = Path("pages") / "00-page0.txt"
EDITOR = Path(__file__).resolve().parent / "editor.py"
# The holder whose hold keeps the dedicated Editor this run's: its own, so
# that a second run at once is refused, rather than taken for this one.
HOLDER = "catalog-variants-%d" % os.getpid()


def main(arguments: list) -> int:
    folder = Path(arguments[0] if arguments else NXWRIGHT_FOLDER / "tools" / "editor" / "build"
                  / "catalog").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    project = folder / "every-component.HMI"
    _build(FIXTURE, project)
    # Its commands run as one holder's, so that no one else's lands between
    # them (editor.py hold).
    held = _editor("hold", HOLDER, "--minutes", "60")
    if held.returncode != 0:
        print(held.stderr.strip(), file=sys.stderr)
        return 1
    try:
        catalogs, skipped = _all_catalogs(folder, project)
    finally:
        released = _editor("release", HOLDER)
        if released.returncode != 0:
            # Else the Editor would stay held, to its time, by a name no agent knows.
            print("The hold %s was not released: %s" % (HOLDER, released.stderr.strip()),
                  file=sys.stderr)
    if catalogs is None:
        print("Stopped: the every-component project could not be catalogued", file=sys.stderr)
        return 1
    defaults_catalog = catalogs[0]
    merged = merge(catalogs)
    defaults = tomllib.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    comparison = compare(merged, defaults_catalog, defaults)
    # release_pass.py reads both files once merged.json exists, so
    # skipped.json is written first.
    (folder / "skipped.json").write_text(json.dumps(skipped, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    (folder / "merged.json").write_text(json.dumps(
        {name: {attribute: vars(seen) for attribute, seen in attributes.items()}
         for name, attributes in merged.items()}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    (folder / "report.md").write_text(report_markdown(merged, comparison), encoding="utf-8")
    print("Wrote %s" % (folder / "report.md"))
    # nxwright's descriptions are its own words (nxwright/project/attribute_descriptions.toml).
    copied = copied_hints(merged, describe)
    for name, attribute in copied:
        print("The description of %s's %s equals the Editor's hint" % (name, attribute),
              file=sys.stderr)
    return 1 if copied else 0


def _all_catalogs(folder: Path, project: Path) -> tuple:
    """Catalogs the every-component project, then each variant of it.
    Returns a pair: the catalogs, with the project's own catalog first, and
    the variants the Editor refused, as {variant: reason}. If the project
    itself could not be catalogued, the catalogs returned are None."""
    try:
        defaults_catalog = _catalog(project, folder / "defaults.json", "defaults", None)
    except EditorRefused:
        return None, {}
    catalogs, skipped = [defaults_catalog], {}
    for choice in range(most_choices(merge(catalogs)) + 1):
        settings = variant_settings(merge([defaults_catalog]), defaults_catalog, choice)
        if not settings:
            continue
        name = "choice %d" % choice
        dump = folder / ("dump-choice-%d" % choice)
        shutil.copytree(FIXTURE, dump, dirs_exist_ok=True)
        page = (FIXTURE / PAGE_FILE).read_text(encoding="utf-8")
        (dump / PAGE_FILE).write_text(with_values(page, settings), encoding="utf-8")
        variant = folder / ("choice-%d.HMI" % choice)
        _build(dump, variant)
        known = folder / "known.json"
        known.write_text(json.dumps(_known(catalogs)), encoding="utf-8")
        try:
            catalogs.append(_catalog(variant, folder / ("choice-%d.json" % choice), name, known))
        except EditorRefused as refused:
            skipped[name] = str(refused)
    return catalogs, skipped


def _build(dump: Path, project: Path):
    """Builds `project` from the dump `dump`, unless an earlier run built
    it, because nxwright does not write a project over another. The dump
    comes from the Nextion Editor, so its pages carry the Nextion Editor's
    mark, and the TJC Editor fails to load such a page. For the TJC Editor,
    the function therefore builds the project for TJC_SETTINGS, from a copy
    of the dump whose pages carry the TJC Editor's mark (_with_tjc_mark)."""
    if project.exists():
        return
    if brand_driven() is not TJC_EDITOR:
        write_new_project(dump, SETTINGS, project)
        return
    with tempfile.TemporaryDirectory() as name:
        copy = Path(name) / "dump"
        shutil.copytree(dump, copy)
        for page in (copy / "pages").glob("*.txt"):
            page.write_text(_with_tjc_mark(page.read_text(encoding="utf-8")), encoding="utf-8")
        write_new_project(copy, TJC_SETTINGS, project)


def _with_tjc_mark(page: str) -> str:
    """Returns `page`, the text of a page file of a dump, with the TJC
    Editor's mark (page_header.default_header_21) in bytes 21 and 22 of the
    page's header. The page file's `header_16` line gives the header from
    byte 16 on."""
    lines = page.split("\n")
    for number, line in enumerate(lines):
        if line.startswith("header_16 = "):
            header = bytearray.fromhex(line[len("header_16 = "):])
            header[5:7] = default_header_21(TJC)
            lines[number] = "header_16 = " + header.hex()
    return "\n".join(lines)


class EditorRefused(Exception):
    """Raised when the Editor refuses to open or catalog a project. Its
    message gives the reason."""


def _catalog(project: Path, file: Path, variant: str, known: Path) -> dict:
    """Opens `project` in the dedicated Editor, catalogs it into `file`, and
    returns the catalog. When the Editor refuses the project, prints why and
    raises EditorRefused. The two commands run under HOLDER's hold, which
    keeps other holders from opening another project between them. Even so,
    if the catalog gives a project other than the copy opened, the run stops."""
    if file.exists():
        # Left by an earlier run, which stopped later on.
        print("Reusing %s" % file)
        return json.loads(file.read_text(encoding="utf-8"))
    opened = None
    for command in (["open", str(project)],
                    ["catalog", str(file), "--variant", variant]
                    + (["--known", str(known)] if known else [])):
        done = _editor(*command, "--as", HOLDER)
        if done.returncode != 0:
            print("Skipped %s: %s" % (variant, done.stderr.strip()), file=sys.stderr)
            raise EditorRefused(done.stderr.strip())
        opened = opened or done.stdout.strip().removeprefix("Opened ")
    catalog = json.loads(file.read_text(encoding="utf-8"))
    if catalog["project"] != opened:
        sys.exit("Stopped: the Editor showed %s while %s was catalogued, not the copy opened"
                 % (catalog["project"], variant))
    return catalog


def _editor(*command: str) -> subprocess.CompletedProcess:
    """Runs one command of editor.py, capturing what it says."""
    return subprocess.run([sys.executable, str(EDITOR)] + list(command), cwd=NXWRIGHT_FOLDER,
                          capture_output=True, text=True, encoding="utf-8")


def _known(catalogs: list) -> dict:
    """The catalogs so far as one, for `editor.py catalog --known`."""
    return {"variant": "known", "objects": [entry for catalog in catalogs
                                            for entry in catalog["objects"]]}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
