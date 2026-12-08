"""Changing a source folder's screen model, rotation, and encoding,
`app.toml`'s `screen`, `rotation`, and `encoding`, and the files that depend
on them, as the Nextion Editor's Device window changes a project's. The
Editor 1.68.2 gave each page the new screen's size, at its rotation, and
kept every component's place and size, and every picture, animation, and
video. For a new rotation, it turned each font to the orientation that a
compiled file stores fonts in. That orientation is the project's rotation,
except on the F series, where it is always 0 degrees. For a new encoding,
the Editor kept each text's bytes and each font (docs/commands.md, device).

Beyond the Editor: a video is made for one rotation. The Editor's compile
refuses one made for another, so the build does too. The video's source is
not kept, so each one is made again from its own frames
(media_files.turned_video). A source folder keeps its texts as characters,
which the build stores in the folder's encoding, so its fonts are converted
to the new encoding, each glyph keyed by its character
(zi_font.converted_font), where the Editor keeps the old bytes and fonts. A
source folder keeps every font in the folder's encoding. If nxwright cannot
convert a font, for example because it cannot read the font, it refuses the
change.

A change of rotation does not turn the fonts, because turning a large font
takes seconds. Each font can keep its orientation, because the Nextion
Editor accepts a font in any orientation. Its compile turns each font as
needed, and its design view draws a font the same in every orientation.

A screen model of another brand, such as a TJC screen in place of a Nextion
one, changes the folder like any other model. The next build writes the new
brand's marks in the project file (page_header.py). A page file that keeps
bytes 21 and 22 of its header, under header_21, because they are not the
ones every page of the old brand has, gets the new brand's letter in place
of the old one, and keeps its second byte.

After a change, change_device runs the folder's checks to find what the
build will now refuse, such as a component past a smaller screen's edge, a
type the new series lacks, or a text the new encoding cannot store.
preview_device_change runs the same checks for a new screen without writing
anything. `nxwright device --brand` uses it to list the errors before the
user confirms the switch (brand_switch.py).
"""
from dataclasses import dataclass, replace
from pathlib import Path
import re
import tomllib

from nxwright import NxwrightError
from nxwright.source.folder_index import APP_FILE, FolderIndex, text_on_disk
from nxwright.source.page_edits import attribute_edits, edited_text
from nxwright.project.device_settings import encoding_code, is_unknown_encoding
from nxwright.project.media_files import turned_video, video_frames, video_rotation
from nxwright.project.screen_copy import (FORMAT_COMPRESSED, OPAQUE, ROTATIONS,
                                          decode_screen_copy, encode_screen_copy)
from nxwright.project.editor_limits import components_past_the_screen
from nxwright.project.screen_models import model_named
from nxwright.project.zi_font import converted_font, font_facts
from nxwright.source.device_keys import settings_from_keys
from nxwright.source.folder_check import check_folder
from nxwright.source.page_source import (RAW_KEY, UNDECODED_KEY, page_toml_path,
                                         undecoded_refusal)
from nxwright.source.source_folder import (app_text_in, folder_byte_reader, folder_lister,
                                           folder_reader, kept_picture_paths, read_app,
                                           read_bytes, read_folder_source, resource_paths,
                                           screen_copy_path)
from nxwright.source.resource_adding import encodings_taken

# The line of a page file's [page] table that keeps bytes 21 and 22 of the
# page's header, as extract writes it (page_source._header_keys): its start,
# the first byte, then the rest.
_HEADER_21_LINE = re.compile(r'^(\s*header_21\s*=\s*\{\s*%s\s*=\s*")([0-9a-fA-F]{2})'
                             r'([0-9a-fA-F]{2}"\s*\}\s*)$' % re.escape(RAW_KEY), re.MULTILINE)
# A note names at most this many runs of the characters a converted font
# leaves out, and counts the rest. A one-byte font leaves out at most some
# 50 runs, all named. A gb2312 font made one-byte leaves out thousands,
# scattered over Unicode.
_MOST_RUNS_NAMED = 64


@dataclass
class DeviceChange:
    """What change_device did: the paths it wrote, `app.toml` last; its
    notes, as of a video made again or a font converted; and the refusals,
    each error the folder's checks then find, as "pages/home.page.toml line
    9: ..."."""
    written: list
    notes: list
    refusals: list


def change_device(source_folder: Path, screen: str = None, rotation: int = None,
                  encoding: str = None, told=None) -> DeviceChange:
    """Changes the source folder's screen model to the one named `screen`,
    its rotation to `rotation` degrees, and its encoding to the one named
    `encoding`, each when given, as the module's docstring says, then checks
    the folder. A setting given its present value changes nothing. Raises
    NxwrightError, writing nothing, as device_change_files does.

    `told`, when given, is called with a line saying what is being done, as
    each step starts: each page resized, each font turned or converted, each
    video made again, the writing, and the check. A video takes longest."""
    told = told or (lambda line: None)
    source_folder = Path(source_folder)
    files, notes = device_change_files(source_folder, screen, rotation, encoding, told)
    if files:
        told("Writing %d file(s)" % len(files))
    # app.toml comes last, so the folder keeps its old settings until the
    # files that depend on them are written.
    for path, data in files.items():
        (source_folder / path).write_bytes(data)
    refusals = []
    if files:
        told("Checking the project for what the build will refuse")
        check = check_folder(folder_reader(source_folder), _exists(source_folder),
                             read_bytes=folder_byte_reader(source_folder),
                             listed=folder_lister(source_folder))
        refusals = ["%s: %s" % (finding.place, finding.message) for finding in check.errors()]
    return DeviceChange(list(files), notes, refusals)


@dataclass
class DevicePreview:
    """The result of a change of screen, worked out without writing
    anything. `refusals` lists the errors the folder's checks would then
    find, in the same form as DeviceChange.refusals. `past_the_edge` lists
    the components that would reach past the new screen's edge, whatever its
    series, leaving out those already in `refusals`. Each entry is a line
    such as "pages/home.page.toml: component `t0` reaches past the screen,
    which is 480 by 272 at this rotation". `impossible` is None, or the
    error that keeps the change from being made, such as a picture the new
    screen cannot store. When it is set, the other two lists are empty."""
    refusals: list
    past_the_edge: list
    impossible: str = None


def preview_device_change(source_folder: Path, screen: str) -> DevicePreview:
    """Returns the DevicePreview of changing the source folder's screen model
    to the one named `screen`. The folder's checks read the files that
    device_change_files would write, and the other files from disk.

    Only some series make the build fail on a component past the screen's
    edge (editor_limits.SERIES_REFUSING_PLACES_PAST_THE_SCREEN). To warn
    about it on the other series too, the function compares each
    component's place and size with the new screen's size. It builds the
    pages as they are now, because a change of screen keeps each
    component's place and size. A page that does not build is skipped, and
    the checks report its error."""
    source_folder = Path(source_folder)
    try:
        files, _ = device_change_files(source_folder, screen=screen)
    except NxwrightError as error:
        return DevicePreview([], [], str(error))
    changed = {Path(path).as_posix(): data for path, data in files.items()}
    on_disk, bytes_on_disk = folder_reader(source_folder), folder_byte_reader(source_folder)

    def read(path: str) -> str:
        if path in changed:
            return changed[path].decode("utf-8-sig").replace("\r\n", "\n")
        return on_disk(path)

    def read_changed_bytes(path: str, size: int = None) -> bytes:
        if path in changed:
            return changed[path] if size is None else changed[path][:size]
        return bytes_on_disk(path, size)

    check = check_folder(read, lambda path: path in changed or (source_folder / path).is_file(),
                         read_bytes=read_changed_bytes, listed=folder_lister(source_folder))
    refusals = ["%s: %s" % (finding.place, finding.message) for finding in check.errors()]
    settings = settings_from_keys(read_app(source_folder))
    page_size = replace(settings, model=model_named(screen)).page_size
    return DevicePreview(refusals, _past_the_edge(source_folder, page_size, refusals))


def _past_the_edge(source_folder: Path, page_size: tuple, refusals: list) -> list:
    """Returns the lines of DevicePreview.past_the_edge for the folder's
    pages as they are now. `page_size` is the new screen's (width, height)
    at the folder's rotation."""
    try:
        folder = read_folder_source(folder_reader(source_folder), skip_broken_pages=True)
    except NxwrightError:
        return []
    found = []
    for page_id, page in enumerate(folder.app["pages"]):
        try:
            block = folder.build_page(page_id, [])
        except NxwrightError:
            continue
        path = page_toml_path(page)
        for _, message in components_past_the_screen(block, page_size):
            if not any(refusal.startswith(path) and refusal.endswith(message)
                       for refusal in refusals):
                found.append("%s: %s" % (path, message))
    return found


def device_change_files(source_folder: Path, screen: str = None, rotation: int = None,
                        encoding: str = None, told=None) -> tuple:
    """Returns ({path: new bytes}, notes) of the files change_device writes,
    `app.toml` last, without writing them; {} when the settings given are
    the folder's own. Raises NxwrightError for no setting given, a screen
    model, a rotation, or an encoding there is not, a folder without device
    settings, and a font nxwright cannot convert, or a file it
    cannot read, naming it. `told` is as change_device's."""
    if screen is None and rotation is None and encoding is None:
        raise NxwrightError("give a screen model, a rotation, or an encoding")
    if rotation is not None and rotation not in ROTATIONS:
        raise NxwrightError("rotation %r is not one of %s"
                            % (rotation, ", ".join(map(str, ROTATIONS))))
    if encoding is not None:
        # A name such as "encoding-37" stands for an encoding nxwright does
        # not know. It exists only so that an extracted project keeps its own
        # encoding. nxwright does not change a folder to an unknown encoding.
        if is_unknown_encoding(encoding):
            raise NxwrightError("unknown encoding `%s`" % encoding)
        encoding_code(encoding)
    source_folder = Path(source_folder)
    app = read_app(source_folder)
    old = settings_from_keys(app)
    if old is None:
        raise NxwrightError("app.toml holds no device settings to change")
    new = replace(old, model=old.model if screen is None else model_named(screen),
                  rotation=old.rotation if rotation is None else rotation,
                  encoding=old.encoding if encoding is None else encoding)
    if new == old:
        return {}, []
    told = told or (lambda line: None)
    if new.model.brand != old.model.brand:
        _refuse_undecoded(source_folder, app)
    files = _page_files(source_folder, app, new.page_size, told)
    if new.model.brand != old.model.brand:
        files.update(_pages_of_new_brand(source_folder, app, old.model.brand, new.model.brand,
                                         files))
    notes = []
    if (new.rotation, new.encoding) != (old.rotation, old.encoding):
        fonts, notes = _changed_fonts(source_folder, app, old, new, told)
        files.update(fonts)
    if new.screen_copy_layout != old.screen_copy_layout:
        screen_copies = _made_again_screen_copies(source_folder, app, old, new)
        files.update(screen_copies)
        notes += ["%s: made again for the new screen settings, from the old screen copy's "
                  "pixels" % path for path in screen_copies]
    if new.rotation != old.rotation:
        videos = _turned_videos(source_folder, app, new.rotation, told)
        files.update(videos)
        notes += ["%s: made again for %d degrees, its frames coded again, which loses a "
                  "little of each" % (path, new.rotation) for path in videos]
    files[APP_FILE] = app_text_in(source_folder, dict(app, screen=new.model.name,
                                                      rotation=new.rotation,
                                                      encoding=new.encoding)).encode("utf-8")
    return files, notes


def _refuse_undecoded(source_folder: Path, app: dict):
    """Raises NxwrightError for the first component in the folder's pages
    that the decompile kept without knowing its type
    (page_source.UNDECODED_KEY). Such a component cannot move to a screen of the other
    brand, whose editor may not have its type."""
    read = folder_reader(source_folder)
    for page in app["pages"]:
        path = page_toml_path(page)
        try:
            tables = tomllib.loads(read(path)).get("component", [])
        except tomllib.TOMLDecodeError:
            # The folder's check reports a page file that is not TOML.
            continue
        for table in tables:
            if isinstance(table, dict) and UNDECODED_KEY in table:
                error = undecoded_refusal(table.get("name"), table.get("type"))
                raise NxwrightError("%s: %s" % (path, error))


def _page_files(source_folder: Path, app: dict, page_size: tuple, told) -> dict:
    """Returns {path: new bytes} of each page file whose page's `w` and `h`
    are not `page_size`, those two values edited, as the Attributes section
    edits a value. `told` hears of each page resized, and of no other."""
    index = FolderIndex(source_folder, text_on_disk)
    read = folder_reader(source_folder)
    width, height = page_size
    files = {}
    for number, page in enumerate(app["pages"], 1):
        path = page_toml_path(page)
        # The edits count lines as the index reads them.
        edits = attribute_edits(index, read, page, page, {"w": width, "h": height})
        text = "\n".join(index.lines(path))
        edited = edited_text(text, edits)
        if edited != text:
            told("Resizing page %d of %d to %d x %d: %s"
                 % (number, len(app["pages"]), width, height, path))
            # The index reads LF line endings; a file of CRLF ones keeps them.
            if b"\r\n" in read_bytes(source_folder / path):
                edited = edited.replace("\n", "\r\n")
            files[path] = edited.encode("utf-8")
    return files


def _pages_of_new_brand(source_folder: Path, app: dict, old_brand, new_brand,
                        files: dict) -> dict:
    """Returns {path: new bytes} of each page file whose header_21 starts
    with `old_brand`'s letter, that letter replaced by `new_brand`'s. The
    file's text is taken from `files`, {path: new bytes}, when it is there,
    so that an edit already made is kept."""
    old_letter = "%02x" % old_brand.project_letter
    new_letter = "%02x" % new_brand.project_letter
    changed = {}
    for page in app["pages"]:
        path = page_toml_path(page)
        text = (files.get(path) or read_bytes(source_folder / path)).decode("utf-8")
        edited = _HEADER_21_LINE.sub(
            lambda found: found[1] + (new_letter if found[2].lower() == old_letter
                                      else found[2]) + found[3], text)
        if edited != text:
            changed[path] = edited.encode("utf-8")
    return changed


def _changed_fonts(source_folder: Path, app: dict, old, new, told) -> tuple:
    """Returns ({path: new bytes}, notes) of the folder's fonts changed for
    the settings `new`, from `old`: when the encoding changes, converted to
    the new one (zi_font.converted_font). A converted font keeps its
    orientation. A font is converted if it is in the old encoding, or in an
    encoding that a folder in the new encoding does not accept
    (resource_adding.encodings_taken). For example, a keyboard's iso-8859-1
    font in a utf-8 folder stays in iso-8859-1 when the folder changes to
    iso-8859-1. A new rotation does not turn any font, as the module's
    docstring explains. Raises NxwrightError, with the font's path, for a
    font nxwright cannot convert. `told` is called once for each font
    converted."""
    files, notes = {}, []
    taken = encodings_taken(new.encoding)
    for number, name in enumerate(app["fonts"], 1):
        for path in resource_paths("fonts", name, _exists(source_folder)):
            # Read every font, even when the encoding stays the same, so
            # that a missing font refuses the change.
            block = read_bytes(source_folder / path)
            if new.encoding == old.encoding:
                continue
            try:
                facts = font_facts(block)
            except NxwrightError as error:
                raise NxwrightError("%s: %s" % (path, error)) from None
            # A font in another encoding than the folder's, as an extracted
            # project may hold, stays in it while the folder's encoding stays.
            converted = new.encoding != old.encoding and facts.encoding != new.encoding and (
                facts.encoding == old.encoding or facts.encoding not in taken)
            if converted:
                told("Converting font %d of %d to %s: %s"
                     % (number, len(app["fonts"]), new.encoding, path))
                try:
                    files[path], left_out = converted_font(block, new.encoding, facts.rotation)
                except NxwrightError as error:
                    raise NxwrightError("%s: nxwright cannot convert it to %s, and a source "
                                        "folder keeps every font in its encoding: %s"
                                        % (path, new.encoding, error)) from None
                note = "%s: converted to %s" % (path, new.encoding)
                if left_out:
                    note += (", leaving out %s, which %s lacks, or which come before the "
                             "space. A one-byte font starts at the space, as a two-byte "
                             "font's ascii does" % (_code_points(left_out), new.encoding))
                notes.append(note)
    return files, notes


def _code_points(codes: list) -> str:
    """Code points as a note lists them, a run as a range: "U+0000 to
    U+001F, U+00F1". Past _MOST_RUNS_NAMED runs, the rest are counted:
    "U+0101, ..., U+25B2 to U+25B3, and 7125 more characters"."""
    runs = []
    for code in sorted(codes):
        if runs and code == runs[-1][1] + 1:
            runs[-1][1] = code
        else:
            runs.append([code, code])
    named = ", ".join("U+%04X" % first if first == last else "U+%04X to U+%04X" % (first, last)
                      for first, last in runs[:_MOST_RUNS_NAMED])
    rest = sum(last - first + 1 for first, last in runs[_MOST_RUNS_NAMED:])
    if rest == 0:
        return named
    return "%s, and %d more %s" % (named, rest, "character" if rest == 1 else "characters")


def _turned_videos(source_folder: Path, app: dict, rotation: int, told) -> dict:
    """Returns {path: new bytes} of each video of the folder made for another
    rotation than `rotation`, made again for it (media_files.turned_video).
    Raises NxwrightError, naming the video, for one it cannot read. `told`
    hears of each video made again, with its number of frames, as each
    frame is coded again."""
    files = {}
    for number, name in enumerate(app["videos"], 1):
        for path in resource_paths("videos", name, _exists(source_folder)):
            video = read_bytes(source_folder / path)
            try:
                if video_rotation(video) != rotation:
                    told("Rotating video %d of %d to %d degrees, %d frames: %s"
                         % (number, len(app["videos"]), rotation,
                            len(video_frames(video).pictures), path))
                turned = turned_video(video, rotation)
            except NxwrightError as error:
                raise NxwrightError("%s: %s" % (path, error)) from None
            if turned is not video:
                files[path] = turned
    return files


def _made_again_screen_copies(source_folder: Path, app: dict, old, new) -> dict:
    """Returns {path: new bytes} of the screen copies made again for the
    device settings `new`. The function remakes the screen copy of each
    picture whose file is of a type nxwright does not decode
    (source_folder.kept_picture_paths). nxwright cannot make a new screen
    copy from such a file, and the build uses the screen copy as it is.
    Instead, the function decodes the old screen copy, made for the device
    settings `old`, and stores its pixels again in the format and rotation
    of `new`.

    Raises NxwrightError, with the screen copy's path, for a screen copy that
    does not decode. It also raises for a partly transparent picture when
    the new format cannot store transparency. The Nextion Editor would blend
    that picture with white, working from the picture's file."""
    kind, rotation = new.screen_copy_layout
    files = {}
    for name in app["pictures"]:
        if not kept_picture_paths(name, _exists(source_folder), folder_lister(source_folder)):
            continue
        path = screen_copy_path(name)
        block = read_bytes(source_folder / path)
        try:
            pixels = decode_screen_copy(block, old.rotation)
            if kind != FORMAT_COMPRESSED and min(pixels.alphas, default=OPAQUE) < OPAQUE:
                raise NxwrightError("the picture is partly transparent, which this screen's "
                                    "format cannot store. The Nextion Editor blends such a "
                                    "picture with white, working from its file, but nxwright "
                                    "cannot decode that file; save the picture as a PNG, JPEG, "
                                    "BMP, or GIF file")
            made = encode_screen_copy(pixels, kind, rotation)
        except NxwrightError as error:
            raise NxwrightError("%s: %s" % (path, error)) from None
        if made != block:
            files[path] = made
    return files


def _exists(source_folder: Path):
    """Whether the folder holds a file, by its path within the folder."""
    return lambda path: (source_folder / path).is_file()
