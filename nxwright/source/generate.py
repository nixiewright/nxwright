"""`nxwright generate`: writes what MCU code needs to know about a project,
its pages and components with their IDs (mcu_description.py), as a file
for a firmware's build to read.

The kinds of output:
  - "json", for people who write a generator of their own (json_text);
  - "cpp", a C++ header with an entry for each page and each component,
    which nxwright's C++ MCU library reads (generate_cpp.py);
  - "cpp-library", which is about that library and not about a project: a
    copy of the library's headers, for a firmware's own folder
    (copy_library), or the folder of the installed headers
    (generate_cpp.LIBRARY_FOLDER).

A firmware's build runs the command each time, so the command replaces its
output without asking. To keep that safe, it replaces only a file that it
wrote itself. Every output has a mark that `nxwright generate` wrote it: a
key in the JSON (GENERATED_BY), and the first line of a C++ file
(generate_cpp.MARK). If the file to replace does not have that mark, the
command stops. The mark guards against a mistyped output path. It does not
protect a generated file that someone edited by hand, whose edits are
replaced.

A file that already has the new content is left as it is, so that a build
tool does not compile again what depends on it.
"""
from dataclasses import dataclass
import json
from pathlib import Path

from nxwright import NxwrightError
from nxwright.project.replacing import written_beside
from nxwright.source.generate_cpp import EXTRAS, cpp_text, is_generated_cpp, library_files
from nxwright.source.mcu_description import ProjectDescription, describe_project
from nxwright.source.source_folder import folder_reader

# What every output says about itself, which is how the command knows a
# file that it may replace.
GENERATED_BY = "nxwright generate"
# The version of the JSON output's layout. It goes up when a reader written
# for the previous layout would no longer read the output.
JSON_FORMAT = 1


def json_text(description: ProjectDescription) -> str:
    """Returns the JSON output for `description`: the mark, the layout's
    version, the namespace, and the pages with their components, in ID
    order. A key is left out where it has no value: `mcu_name` for a page or
    a component without one, and `text_size` for a component without a
    text."""
    def without_none(values: dict) -> dict:
        return {key: value for key, value in values.items() if value is not None}

    pages = [without_none({
        "id": page.id, "name": page.name, "mcu_name": page.mcu_name,
        "components": [without_none({
            "id": component.id, "name": component.name, "mcu_name": component.mcu_name,
            "type": component.type, "text_size": component.text_size})
            for component in page.components]})
        for page in description.pages]
    return json.dumps({"generated_by": GENERATED_BY, "format": JSON_FORMAT,
                       "namespace": description.namespace, "pages": pages},
                      indent=2, ensure_ascii=False) + "\n"


def _is_generated_json(text: str) -> bool:
    """Whether `text` is a JSON output of this command, by its mark."""
    try:
        data = json.loads(text)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("generated_by") == GENERATED_BY


# The kinds of output that describe a project. "cpp-library" does not.
JSON, CPP = "json", "cpp"
CPP_LIBRARY = "cpp-library"


@dataclass(frozen=True)
class Generated:
    """What a run of the command did: each file of its output, as (path,
    whether the file was written), and its warnings. A file that already
    had the new content was not written."""
    files: tuple
    warnings: tuple = ()


def generate(kind: str, source_folder: Path, output: Path, extras: tuple = ()) -> Generated:
    """Writes the output of the kind `kind`, JSON or CPP, for the source
    folder `source_folder`, as the file `output`. `extras` is what the
    command's `--with` adds to the C++ header (generate_cpp.EXTRAS).

    Raises NxwrightError, before writing anything:
      - for a folder that describe_project rejects, which includes any
        problem with a name for MCU code;
      - for `extras` given with JSON;
      - for a namespace that C++ does not accept;
      - for a file at `output` that this command did not write.
    Raises ValueError for any other `kind`."""
    if kind not in (JSON, CPP):
        raise ValueError("generate writes the kind %s or %s, not %r" % (JSON, CPP, kind))
    if kind == JSON and extras:
        raise NxwrightError("`generate json` does not accept --with, because the JSON output "
                            "always has every field")
    unknown = [extra for extra in extras if extra not in EXTRAS]
    if unknown:
        raise NxwrightError("invalid --with: %s. Valid values: %s." % (unknown[0], ", ".join(EXTRAS)))
    description = describe_project(folder_reader(Path(source_folder)))
    if kind == JSON:
        text, warnings, is_generated = json_text(description), [], _is_generated_json
    else:
        text, warnings = cpp_text(description, tuple(extras))
        is_generated = is_generated_cpp
    written = write_generated(Path(output), text, is_generated)
    return Generated(((Path(output), written),), tuple(warnings))


def copy_library(folder: Path) -> Generated:
    """Writes a copy of the C++ MCU library's headers into the folder
    `folder`, for a firmware that keeps the library in its own folder. Each
    copy says that this command wrote it, and is replaced the same way as
    any other output.

    Raises NxwrightError, before writing anything, if `folder` is not a
    folder, or if one of the files there is not one that this command
    wrote."""
    folder = Path(folder)
    if not folder.is_dir():
        raise NxwrightError("the folder %s does not exist" % folder)
    files = library_files()
    for name in files:
        refuse_unless_replaceable(folder / name, is_generated_cpp)
    return Generated(tuple((folder / name, write_generated(folder / name, text, is_generated_cpp))
                           for name, text in files.items()))


def write_generated(output: Path, text: str, is_generated) -> bool:
    """Writes `text` as the file `output`, in UTF-8. Returns False if the
    file already had exactly that content, and was left as it is. The new
    file is written beside the old one, and replaces it only once it is
    written in full.

    Raises NxwrightError, and changes nothing, if `output` exists and is
    not a file that this command wrote, or if its folder does not exist.
    `is_generated(text)` returns whether a file's text has the command's
    mark."""
    new = text.encode("utf-8")
    refuse_unless_replaceable(output, is_generated)
    if output.exists() and output.read_bytes() == new:
        return False
    with written_beside(output) as written:
        written.write_bytes(new)
    return True


def refuse_unless_replaceable(output: Path, is_generated):
    """Raises NxwrightError unless the command may write the file `output`.
    It may when the folder of `output` exists, and `output` is either
    absent or a file that this command wrote. `is_generated(text)` returns
    whether a file's text has the command's mark."""
    if output.is_dir():
        raise NxwrightError("%s is a folder. Give the file to write." % output)
    if not output.parent.is_dir():
        raise NxwrightError("the folder %s does not exist" % output.parent)
    if output.exists() and not is_generated(output.read_bytes().decode("utf-8",
                                                                      errors="replace")):
        raise NxwrightError("%s exists, and `nxwright generate` did not write it, so it was "
                            "not replaced. Give another file, or remove this one." % output)
