"""Writing a Nextion Editor project (.HMI) out as a dump folder of text and asset files.

The project file is only read. The output folder must not exist yet, or be
empty, unless it contains an earlier dump to replace (replace_dump). The folder
layout and the page text format are described in docs/dumps.md.
"""
import hashlib
import os
from pathlib import Path, PurePath
import tempfile

from nxwright import NxwrightError
from nxwright.project.container import HmiContainer, numbered_block
from nxwright.project.dump_folder import (MACROS_BLOCK, MACROS_FILE, copied_file_name,
                                          dump_format_line)
from nxwright.project.page_block import encode_page, parse_page
from nxwright.project.page_file_names import page_file_stem
from nxwright.project.page_text import page_from_text, page_to_text
from nxwright.project.pictures import picture_problem
from nxwright.project.resources import (FONTS, MEDIA, SOURCE_EXTENSION, SOURCE_SUFFIX,
                                        CopiedKind, check_manifest_matches_blocks,
                                        parse_image_source, parse_manifest, partner_name)
from nxwright.project.zi_font import parse_font_header

# The block kinds this tool handles: the manifest and the program, which
# every project has, the macros, which a project may have, and numbered
# pages (pa), pictures' files (is), screen copies (i), the sources of
# resized pictures (ib), fonts (zi), animations (gmovs and gmov), videos
# (v), and sounds (wav). The dump writes only the sources that
# kept_picture_sources returns.
_KNOWN_SINGLE_BLOCKS = ("main.HMI", "Program.s")
_KNOWN_EXTENSIONS = ("pa", "is", "i", SOURCE_EXTENSION, "zi", "gmovs", "gmov", "v", "wav")


def handles_block(name: str) -> bool:
    """Returns whether the dumper handles the block named `name`, judging by
    the name alone. The dumper handles the two blocks that every project
    has, the macros, and each block named by a number and one of
    _KNOWN_EXTENSIONS. The finder of unknown content
    (source/unknown_content.py) calls this function too, so that the two
    agree. Whether the dump keeps a picture's source also depends on the
    manifest (kept_picture_sources)."""
    return name in _KNOWN_SINGLE_BLOCKS or name == MACROS_BLOCK or any(
        numbered_block(name, extension) is not None for extension in _KNOWN_EXTENSIONS)


def kept_picture_sources(blocks: dict, manifest) -> dict:
    """Returns the pictures' sources that the dump keeps, as {picture ID:
    (the block's name, its ImageSource)}. The dump keeps an N.ib block of the
    live `blocks` if the parsed `manifest` lists its picture N.i, and if
    nxwright can read the block's file as a picture's file. The Nextion
    Editor writes an N.ib block when a picture is resized in its picture
    viewer. The block keeps the file that the picture had before. The finder
    of unknown content (source/unknown_content.py) reports the other N.ib
    blocks, so that the two agree."""
    kept = {}
    for picture_id, name in enumerate(manifest.block_names("i")):
        source_name = partner_name(name, SOURCE_EXTENSION)
        if source_name not in blocks:
            continue
        try:
            source = parse_image_source(blocks[source_name])
        except NxwrightError:
            continue
        if picture_problem(source.data) is None:
            kept[picture_id] = (source_name, source)
    return kept


# What a dump is made of: these files at its top, and the files directly inside
# these folders.
_DUMP_FILES = ("project.txt", "program.s", MACROS_FILE)
_DUMP_FOLDERS = ("pages", "images", FONTS.folder) + tuple(kind.folder for kind in MEDIA)


def replace_dump(project_path: Path, output: Path, **options):
    """Replaces the dump in the folder `output` with a dump of `project_path`.
    `options` are those of ProjectDumper. The new dump is written beside the old
    one first, so a dump that fails leaves the old one as it was."""
    output = Path(output)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix="nxwright-dump-") as work:
        new = Path(work) / "dump"
        ProjectDumper(project_path, new, output_is_temporary=True, **options).dump()
        replace_dump_files(new, output)


def refuse_folder_to_delete_from(folder: PurePath):
    """Raises NxwrightError unless `folder` is a path that can safely have files
    deleted from it. A mistake in a path must never delete files from a folder nobody
    meant. A path is rejected if:
      - it has no parts, such as ".";
      - any of its parts is "..";
      - it is a drive or share root;
      - it is relative to a drive's current folder, or to the current drive."""
    if (not folder.parts or ".." in folder.parts or folder.parts == (folder.anchor,)
            or (folder.anchor and not folder.is_absolute())):
        raise NxwrightError("failed to replace the dump in %r: the path is a drive's root, or "
                            "has \"..\". Give the folder's own path" % str(folder))


def replace_dump_files(new: Path, folder: Path):
    """Moves each file of the finished dump `new` into `folder`, an earlier dump,
    then deletes the earlier dump's files that the new one does not have. Only the
    files of a dump are deleted, one by one, and never a folder. Before changing
    anything, raises NxwrightError if `folder` is not safe to delete from, or if one
    of its folders is a link to a folder elsewhere. If a step fails later, `folder`
    contains parts of both dumps, and the error says to run the command again."""
    refuse_folder_to_delete_from(folder)
    for name in _DUMP_FOLDERS:
        if (folder / name).is_symlink():
            raise NxwrightError("failed to replace the dump in %s: %s is a link to another "
                                "folder" % (folder, name))
    try:
        files = [path.relative_to(new) for path in new.rglob("*") if path.is_file()]
        for relative in files:
            (folder / relative).parent.mkdir(parents=True, exist_ok=True)
            os.replace(new / relative, folder / relative)
        by_lower_case = {str(relative).lower(): relative for relative in files}
        for path in _files_of_a_dump(folder):
            relative = path.relative_to(folder)
            twin = by_lower_case.get(str(relative).lower())
            # File names may ignore case. Then a file whose name differs only in
            # case is the new one, and must stay.
            if twin is None or (twin != relative and not os.path.samefile(path, folder / twin)):
                path.unlink()
    except OSError as error:
        raise NxwrightError("failed to replace the dump in %s fully (%s): it may contain parts "
                            "of two dumps. Run the command again" % (folder, error)) from None


def _files_of_a_dump(folder: Path) -> list:
    """Returns the paths of the files in `folder` that a dump is made of."""
    found = [folder / name for name in _DUMP_FILES if (folder / name).is_file()]
    for name in _DUMP_FOLDERS:
        if (folder / name).is_dir():
            found += [path for path in (folder / name).iterdir() if path.is_file()]
    return found


class ProjectDumper:
    """Writes one project's dump folder."""

    def __init__(self, project_path: Path, output: Path, leave_out_unknown_blocks: bool = False,
                 write_differing_pages: bool = False, output_is_temporary: bool = False):
        """If `leave_out_unknown_blocks` is true, the dump leaves out each
        block of a kind this tool does not handle, and does not refuse it. A
        caller sets it when the user chose to go on anyway
        (source/unknown_content.py). If `write_differing_pages` is true, a
        page whose text form does not give back its bytes is written from its
        text form, and is not refused (page_text_difference). A caller sets
        it, too, when the user chose to go on anyway. If `output_is_temporary`
        is true, an error does not point at a partly written dump, which will
        be gone."""
        self._leave_out_unknown_blocks = leave_out_unknown_blocks
        self._write_differing_pages = write_differing_pages
        self._output_is_temporary = output_is_temporary
        self._project_path = Path(project_path)
        self._output = Path(output)
        self._container = None
        self._manifest = None
        self._sources = {}

    def dump(self):
        """Writes the whole dump.

        Raises NxwrightError when the project holds something not understood,
        when a page's text form does not encode back to its block, or when the
        output folder is not empty.
        """
        if self._output.exists() and any(self._output.iterdir()):
            raise NxwrightError("%s is not empty. Choose a new or empty folder." % self._output)
        self._container = HmiContainer.from_file(self._project_path)
        self._check_block_kinds()
        self._manifest = parse_manifest(self._container.blocks["main.HMI"])
        check_manifest_matches_blocks(self._manifest, self._container.blocks)
        self._sources = kept_picture_sources(self._container.blocks, self._manifest)
        self._check_picture_sources()
        self._output.mkdir(parents=True, exist_ok=True)
        try:
            self._write_project_summary()
            (self._output / "program.s").write_bytes(self._container.blocks["Program.s"])
            if MACROS_BLOCK in self._container.blocks:
                (self._output / MACROS_FILE).write_bytes(self._container.blocks[MACROS_BLOCK])
            self._write_pages()
            self._write_images()
            self._write_fonts()
            for kind in MEDIA:
                self._write_copied(kind)
        except NxwrightError as error:
            if self._output_is_temporary:
                raise
            raise NxwrightError("%s (the partly written dump is in %s)"
                                % (error, self._output)) from None

    def _check_block_kinds(self):
        """Stops on a block kind this tool would otherwise silently leave out."""
        for name in _KNOWN_SINGLE_BLOCKS:
            if name not in self._container.blocks:
                raise NxwrightError("project has no %s block" % name)
        for name in self._container.blocks:
            if not handles_block(name) and not self._leave_out_unknown_blocks:
                raise NxwrightError("block %s is of a kind this tool does not handle" % name)

    def _check_picture_sources(self):
        """Stops on a picture's source that the dump would leave out, unless
        the dump leaves out unknown blocks. The dump leaves out a source whose
        picture the manifest does not list, and a source that nxwright cannot
        read (kept_picture_sources)."""
        if self._leave_out_unknown_blocks:
            return
        kept = {name for name, _ in self._sources.values()}
        for name in self._container.blocks:
            if numbered_block(name, SOURCE_EXTENSION) is not None and name not in kept:
                raise NxwrightError("block %s is a picture's source this tool cannot keep"
                                    % name)

    def _write_project_summary(self):
        """Writes project.txt: the dump format line, block counts, and the manifest."""
        container = self._container
        manifest = self._manifest
        page_names = [parse_page(container.blocks[name]).name
                      for name in manifest.block_names("pa")]
        lines = [
            dump_format_line(page_names),
            "file               %s" % self._project_path.name,
            "size               %d bytes" % container.file_size,
            "directory entries  %d" % container.entry_count,
            "live blocks        %d" % len(container.blocks),
            "stale entries      %d" % container.stale_count,
            "pages              %d" % len(container.blocks_with_extension("pa")),
            "images             %d" % len(container.blocks_with_extension("is")),
            "fonts              %d" % len(container.blocks_with_extension("zi")),
            "animations         %d" % len(container.blocks_with_extension("gmov")),
            "videos             %d" % len(container.blocks_with_extension("v")),
            "sounds             %d" % len(container.blocks_with_extension("wav")),
            "",
            "manifest",
            "  header_size      %d" % manifest.header_size,
            "  table_offset     %d" % manifest.table_offset,
            "  unknown_header   %s" % manifest.unknown_header.hex(),
            "  resources        %d" % len(manifest.resources),
        ]
        lines.extend("    %-4s %s" % resource for resource in manifest.resources)
        _write_text(self._output / "project.txt", lines)

    def _write_pages(self):
        folder = self._output / "pages"
        folder.mkdir()
        for page_id, block_name in enumerate(self._manifest.block_names("pa")):
            block = self._container.blocks[block_name]
            page = parse_page(block)
            text = page_to_text(page)
            first = page_text_difference(block)
            if first is not None and not self._write_differing_pages:
                raise NxwrightError("page %s changes when written as text; the first "
                                    "difference is at byte %d" % (block_name, first))
            # The file's name contains the page's name. Each character that
            # Windows refuses in a file name is encoded.
            (folder / ("%02d-%s.txt" % (page_id, page_file_stem(page.name)))).write_text(
                text, encoding="utf-8", newline="\n")

    def _write_images(self):
        folder = self._output / "images"
        folder.mkdir()
        index = ["image  block  size       screen copy sha256"]
        for picture_id, block_name in enumerate(self._manifest.block_names("i")):
            screen_copy = self._container.blocks[block_name]
            # The file the Editor shows lives in the ".is" block of the same
            # number, which names its suffix.
            source = parse_image_source(self._container.blocks[block_name + "s"])
            (folder / ("%04d%s" % (picture_id, source.suffix))).write_bytes(source.data)
            (folder / ("%04d.i" % picture_id)).write_bytes(screen_copy)
            if picture_id in self._sources:
                resized = self._sources[picture_id][1]
                (folder / ("%04d%s%s" % (picture_id, SOURCE_SUFFIX, resized.suffix))).write_bytes(
                    resized.data)
            index.append("%04d   %-6s %-9s  %s" % (
                picture_id, block_name[:-2], "%dx%d" % (source.width, source.height),
                hashlib.sha256(screen_copy).hexdigest()))
        _write_text(folder / "index.txt", index)

    def _write_fonts(self):
        folder = self._output / "fonts"
        folder.mkdir()
        index = ["font  block  bytes   height  characters"]
        for font_id, block_name in enumerate(self._manifest.block_names("zi")):
            block = self._container.blocks[block_name]
            (folder / copied_file_name(font_id, FONTS.suffixes[0])).write_bytes(block)
            header = parse_font_header(block)
            index.append("%02d    %-6s %-6d  %-6d  0x%02x-0x%02x (%d)" % (
                font_id, block_name[:-3], len(block), header.height, header.first_character,
                header.last_character, header.character_count))
        _write_text(folder / "index.txt", index)

    def _write_copied(self, kind: CopiedKind):
        """Writes each animation, video, or sound (`kind`) as a file per
        block, bytes unchanged, with an index of their blocks."""
        folder = self._output / kind.folder
        folder.mkdir()
        index = ["%-9s  block      bytes" % kind.noun]
        for resource_id, listed in enumerate(self._manifest.block_names(kind.listed)):
            for extension, suffix in kind.blocks:
                block_name = partner_name(listed, extension)
                block = self._container.blocks[block_name]
                (folder / copied_file_name(resource_id, suffix)).write_bytes(block)
                index.append("%-9s  %-9s  %d" % ("%02d" % resource_id, block_name, len(block)))
        _write_text(folder / "index.txt", index)


def page_text_difference(block: bytes):
    """Returns the offset of the first byte at which the page block `block`
    differs from the block that its text form gives back, once parsed and
    encoded again. Returns None when the two are the same. The stamp (bytes
    0 to 3) is not compared, because the text form does not contain it. The
    finder of unknown content (source/unknown_content.py) calls this
    function before anything is written, and the dump calls it again."""
    rebuilt = encode_page(page_from_text(page_to_text(parse_page(block))))
    if rebuilt[4:] == block[4:]:
        return None
    return next((i for i in range(4, min(len(rebuilt), len(block))) if rebuilt[i] != block[i]),
                min(len(rebuilt), len(block)))


def _write_text(path: Path, lines: list):
    # Fixed encoding: manifest names can hold non-ASCII bytes, and the locale
    # default would differ between machines or fail to encode them.
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

