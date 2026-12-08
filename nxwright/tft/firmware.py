"""Finds the firmware that a compile puts in a TFT file. The firmware is the
vendor's, so nxwright never keeps it in the repository, and gets it when a
compile runs.

A screen runs the firmware of its brand's editor: the Nextion Editor's for a
Nextion model, and the TJC Editor's for a TJC model. A compile finds the
firmware with find_firmware, which tries these sources in turn:
  1. a TFT file or an editor's folder that the user gives. When one is given,
     it is the only source: if it cannot be read, or is of another brand,
     the compile stops;
  2. the cache: firmware an earlier compile found, kept in the user's cache
     folder (nxwright's picture_cache.cache_folder), one folder for each
     version, such as .../nxwright/firmware/1.68.2/asp0.dll for the Nextion
     Editor's, and .../nxwright/firmware/TJC-1.68.3/asp0.dll for the TJC
     Editor's;
  3. the installed editor of the brand;
  4. for a Nextion model only, a download from Nextion's site, with the
     user's consent (firmware_download.py). The Nextion Editor's zip is
     tried first, and the files of every series in it are written to the
     cache. If the zip is not available, on Windows with no Nextion Editor
     installed, the installer is tried. If neither works, the user is
     offered Nextion's download page.
In steps 2 to 4, a source that does not have usable firmware is skipped, and
the reason is kept (FoundFirmware.skipped). A download stops the compile
when the user declines it, when it breaks off, or when its zip is refused.

A matched version is an editor version whose TFT files nxwright's probes
compare with nxwright's own, and find the same. firmware_versions.py lists
the matched versions, and the compile takes firmware from them only. Firmware of a matched version is checked file
by file against its hashes, and written to the cache once found.
Firmware of any other version, older or later, is skipped in steps 2 and 3,
and stops the compile in step 1.

An installed editor is found through the registry, where its installer
records its folder. If the registry lists several installs, the first one is
used. The editor's version is the file version of its program, "Nextion
Editor.exe" or "USART HMI.exe". A TFT file's header 1 records the first three
numbers of that version, such as 1.68.2 for the Nextion Editor 1.68.2. The
version is read with Windows' own functions on Windows, and with pefile on
other systems. The program's file name decides which brand the firmware in
its folder belongs to (brand_of_program).
"""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import hashlib
from pathlib import Path
import sys
from typing import Optional

from nxwright import NxwrightError
from nxwright.project.picture_cache import cache_folder
from nxwright.project.screen_models import NEXTION, TJC, Brand, series_of_code

from nxwright.tft import firmware_versions
from nxwright.tft.firmware_download import DownloadAsker, download_zip, install_editor, offer_of
from nxwright.tft.firmware_versions import matched_versions_text, version_text, versions_of
from nxwright.tft.packaging import Firmware
from nxwright.tft.tft_file import ALL_FIRMWARE_NAMES, firmware_names, read_tft

_PROGRAM = "Nextion Editor.exe"
# The TJC Editor's program, the name its installer records in the registry,
# and the page where TJC offers it.
TJC_PROGRAM = "USART HMI.exe"
_TJC_INSTALL_NAME = "USART HMI"
TJC_DOWNLOAD_PAGE = "http://wiki.tjc1688.com/download/usart_hmi.html"
# The uninstall entries of the registry, where the installer records its folder.
_UNINSTALL_KEYS = (r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
                   r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")


def brand_of_program(program: Path) -> Brand:
    """Returns the brand of the editor whose program is `program`, going by the
    program's file name: TJC for "USART HMI.exe", and Nextion for any other
    name, such as "Nextion Editor.exe", or "NextionEditor.exe" in the Nextion
    Editor's older zips."""
    return TJC if program.name.lower() == TJC_PROGRAM.lower() else NEXTION


def installed_firmware(series: str, series_code: int = None):
    """Returns the firmware of `series` from the installed Nextion Editor, or
    None if no Nextion Editor is installed, which is always the case outside
    Windows. `series_code` is as in firmware_of_editor_program. Raises
    NxwrightError when a firmware file is missing from its folder. Neither
    the version nor the hashes are checked."""
    folder = installed_editor_folder()
    if folder is None:
        return None
    return firmware_from_editor_folder(folder, series, "the installed Nextion Editor",
                                       series_code=series_code)


def firmware_from_editor_folder(folder: Path, series: str, where: str,
                                series_code: int = None) -> Firmware:
    """Returns the firmware of `series` from the editor folder `folder`. The
    firmware is the TJC Editor's when the folder has the TJC Editor's program,
    "USART HMI.exe", and the Nextion Editor's otherwise. Its version is that of
    the folder's program (program_version). `series_code` is as in
    firmware_of_editor_program. Messages call the folder `where`.
    Raises NxwrightError when a firmware file or the program's version cannot
    be read. The hashes are not checked."""
    program = folder / TJC_PROGRAM
    if not program.is_file():
        program = folder / _PROGRAM
    return firmware_of_editor_program(program, series, where, series_code=series_code)


def firmware_of_editor_program(program: Path, series: str, where: str,
                               series_code: int = None) -> Firmware:
    """Returns the firmware of `series` from the folder that contains the
    editor's program `program`. The firmware has the program's version, and the
    brand that the program's file name gives (brand_of_program). A caller gives
    the program itself when it may not have its usual name: in the zips of the
    Nextion Editor's releases before 1.68, it is called NextionEditor.exe,
    without a space. `series_code` is the code a TFT file stores for the
    series, or None for the code of the Nextion series `series`
    (tft_file.firmware_names). Messages call the editor `where`. Raises
    NxwrightError when a firmware file or the program's version cannot be
    read."""
    files = {}
    for name in firmware_names(series, series_code):
        try:
            files[name] = (program.parent / name).read_bytes()
        except OSError as error:
            raise NxwrightError("%s's %s could not be read: %s"
                                % (where, name, error.strerror or error)) from None
    return Firmware(program_version(program)[:3], files, brand_of_program(program))


def firmware_from_tft(data: bytes, where: str, series: str,
                      series_code: int = None) -> Firmware:
    """Returns the firmware in `data`, the bytes of a TFT file of `series`,
    with the brand of the editor that wrote the file. `series_code` is as in
    firmware_of_editor_program, and messages call the file `where`. Raises
    NxwrightError when the file is of another series or series code, and
    TftFileError when it cannot be read."""
    tft = read_tft(data, where)
    names = firmware_names(series, series_code)
    if tft.series != series or firmware_names(tft.series, tft.series_code) != names:
        found = _series_name(tft.brand, tft.series_code, tft.series)
        wanted = _series_name(tft.brand, series_code, series)
        raise NxwrightError("%s is a TFT file of the %s series, whose firmware is not the %s "
                            "series'" % (where, found, wanted))
    rows = {row.name: row for row in tft.table}
    return Firmware(tft.version, {name: tft.table_part(rows[name]) for name in names}, tft.brand)


def _series_name(brand: Brand, series_code, series: str) -> str:
    """Returns the name `brand`'s editor gives the series of `series_code`,
    such as "X2" for TJC's 4. When `series_code` is None, or no model of
    `brand` has it, returns `series`, the Nextion series' letter."""
    found = None if series_code is None else series_of_code(brand, series_code)
    return series if found is None else found[1]


@dataclass(frozen=True)
class FoundFirmware:
    """What find_firmware found. `firmware` is the firmware, or None when no
    source had it. `source` says where it came from, such as "the cache,
    C:\\...", or is "" when none had it. `skipped` lists why each source tried
    did not have usable firmware."""
    firmware: Optional[Firmware]
    source: str
    skipped: tuple


def find_firmware(series: str, named_tft: Path = None, named_folder: Path = None,
                  asker: DownloadAsker = None, brand: Brand = NEXTION,
                  series_code: int = None) -> FoundFirmware:
    """Returns the firmware of `series` of `brand`'s editor, from the first
    source that has it. `series_code` is as in firmware_of_editor_program.
    The module's docstring gives the sources and their order.
    `named_tft` is a TFT file that the user gave, and `named_folder` an
    editor's folder. When either is given, it is the only source tried. A
    download is tried only for Nextion, and only with `asker`, which lets the
    user allow it. When no source has the firmware, the result's `firmware` is
    None.

    Raises NxwrightError when:
      - both `named_tft` and `named_folder` are given;
      - a named source cannot be read, is of another brand, or comes from a
        version that is not matched;
      - a file of a matched version fails its hash;
      - a download is declined, breaks off, or is refused
        (firmware_download.download_zip, install_editor).
    Raises OSError when the file `named_tft` cannot be opened or read."""
    if named_tft is not None and named_folder is not None:
        raise NxwrightError("pass --firmware or --editor, not both")
    if named_tft is not None:
        firmware = firmware_from_tft(named_tft.read_bytes(), str(named_tft), series, series_code)
        _refuse_another_brand(firmware, brand, "%s was made by" % named_tft)
        _refuse_another_version(firmware, "%s was made by %s" % (named_tft, brand.editor))
        _refuse_a_failed_hash(firmware, str(named_tft))
        _write_cache(firmware.version, firmware.files, brand)
        return FoundFirmware(firmware, "the TFT file %s" % named_tft, ())
    if named_folder is not None:
        firmware = firmware_from_editor_folder(named_folder, series, str(named_folder),
                                               series_code=series_code)
        _refuse_another_brand(firmware, brand, "%s is a folder of" % named_folder)
        _refuse_another_version(firmware, "%s in %s is" % (brand.editor, named_folder))
        _refuse_a_failed_hash(firmware, str(named_folder))
        _cache_editor_folder(named_folder, firmware.version, brand)
        return FoundFirmware(firmware, "the %s folder %s" % (brand.editor_name, named_folder), ())
    skipped = []
    found = (_cached_firmware(series, skipped, brand, series_code)
             or _usable_installed_firmware(series, skipped, brand, series_code))
    if found is None and asker is not None and brand == NEXTION:
        found = _downloaded_firmware(series, asker, skipped)
    if found is None:
        return FoundFirmware(None, "", tuple(skipped))
    return FoundFirmware(found[0], found[1], tuple(skipped))


def _downloaded_firmware(series: str, asker: DownloadAsker, skipped: list):
    """Returns the firmware of `series` from Nextion's site, and its source,
    or None, adding to `skipped` why. It tries, in turn:
      - the zip. Every series' files are written to the cache, so the next
        compile on another series needs no download;
      - when the zip does not answer, on Windows with no Nextion Editor
        installed, the installer. Once it has run, the installed Nextion
        Editor is tried again. The installer is never offered beside an
        installed Nextion Editor, which it could replace;
      - when neither works, Nextion's download page, offered to open.
    Raises NxwrightError when a download is declined, breaks off, or is
    refused (firmware_download), and when the installer ran but no usable
    Nextion Editor is installed afterwards."""
    if not asker.can_ask():
        skipped.append("a download from Nextion needs your consent: run the compile at a "
                       "terminal, or give --download")
        return None
    offer = offer_of(max(firmware_versions.MATCHED_VERSIONS))
    files = download_zip(offer, asker, skipped)
    if files is not None:
        _write_cache(offer.version, files)
        return (Firmware(offer.version, {name: files[name] for name in firmware_names(series)}),
                "Nextion's site, %s" % offer.zip_address)
    if installed_editor_folder() is not None:
        skipped.append("the installer is not offered, as it could replace the installed Nextion "
                       "Editor")
    elif sys.platform == "win32" and install_editor(offer, asker, skipped):
        found = _usable_installed_firmware(series, skipped)
        if found is None:
            raise NxwrightError("the install of the Nextion Editor %s did not complete. Run the "
                                "compile again once it has." % version_text(offer.version))
        return found
    asker.offer_page(offer.page_address)
    return None


def hash_problem(files: dict, version: tuple, brand: Brand = NEXTION):
    """Returns why `files`, firmware files by name, are not those of the
    matched `version` of `brand`'s editor. Returns None when each file has
    its hash, and when `version` is not a matched one, as nxwright knows no
    hashes for it."""
    hashes = versions_of(brand).get(version)
    if hashes is None:
        return None
    for name, data in files.items():
        if hashlib.sha256(data).hexdigest() != hashes.get(name):
            return "its %s is not %s %s's" % (name, brand.editor, version_text(version))
    return None


def _matched_firmware_only(brand: Brand = NEXTION) -> str:
    """Returns the end of each message that refuses or skips firmware of a
    version of `brand`'s editor that is not matched. The text lists the
    versions nxwright takes, and where to get the editor. For the TJC Editor,
    that is TJC's download page. For the Nextion Editor, it is the address of
    the newest matched version's installer, because Nextion's download page
    links only to the newest Nextion Editor, which may not be a version that
    nxwright takes."""
    if brand != NEXTION:
        return ("nxwright takes only the firmware of %s %s. TJC offers it at %s"
                % (brand.editor, matched_versions_text(brand), TJC_DOWNLOAD_PAGE))
    newest = max(firmware_versions.MATCHED_VERSIONS)
    return ("nxwright takes only the firmware of the Nextion Editor %s. You can install the "
            "Nextion Editor %s from %s" % (matched_versions_text(), version_text(newest),
                                           offer_of(newest).installer_address))


def _refuse_another_brand(firmware: Firmware, brand: Brand, lead: str):
    """Raises NxwrightError when `firmware`, from a named source, is not of
    `brand`, the brand of the project's model. `lead` starts the message and
    identifies the source, as in "app.tft was made by". The message then gives
    the firmware's editor, and the brand whose screens it cannot be used
    for."""
    if firmware.brand != brand:
        raise NxwrightError("%s %s, so its firmware cannot be used for %s screens"
                            % (lead, firmware.brand.editor, brand.name))


def _refuse_another_version(firmware: Firmware, lead: str):
    """Raises NxwrightError when `firmware`, from a named source, comes from
    a version of its editor that is not matched. The message is `lead`, then
    the version, then the versions nxwright takes. `lead` identifies the
    source, such as "app.tft was made by the Nextion Editor"."""
    if firmware.version not in versions_of(firmware.brand):
        raise NxwrightError("%s %s, but %s" % (lead, version_text(firmware.version),
                                               _matched_firmware_only(firmware.brand)))


def _refuse_a_failed_hash(firmware: Firmware, where: str):
    """Raises NxwrightError when `firmware`, from the named source `where`,
    is of a matched version and a file fails its hash."""
    problem = hash_problem(firmware.files, firmware.version, firmware.brand)
    if problem is not None:
        raise NxwrightError("%s: %s" % (where, problem))


def _usable_installed_firmware(series: str, skipped: list, brand: Brand = NEXTION,
                               series_code: int = None):
    """Returns the firmware of `series` from the installed editor of `brand`,
    with its source, or None. `series_code` is as in
    firmware_of_editor_program. When it returns None, it adds the reason to
    `skipped`: no such editor is installed, a file cannot be read, the
    version is not a matched one, or a file fails its hash. Firmware it
    returns is written to the cache, with every other series' files."""
    where = "the installed %s" % brand.editor_name
    folder = installed_editor_folder() if brand == NEXTION else installed_tjc_editor_folder()
    if folder is None:
        skipped.append("no %s is installed" % brand.editor_name)
        return None
    try:
        firmware = firmware_from_editor_folder(folder, series, where, series_code=series_code)
    except NxwrightError as error:
        skipped.append(str(error))
        return None
    if firmware.version not in versions_of(brand):
        skipped.append("%s is %s, but %s" % (where, version_text(firmware.version),
                                             _matched_firmware_only(brand)))
        return None
    problem = hash_problem(firmware.files, firmware.version, brand)
    if problem is not None:
        skipped.append("%s: %s" % (where, problem))
        return None
    _cache_editor_folder(folder, firmware.version, brand)
    return firmware, "%s, %s" % (where, folder)


def _cached_firmware(series: str, skipped: list, brand: Brand = NEXTION,
                     series_code: int = None):
    """Returns the firmware of `brand`'s editor for `series` from the cache,
    with its source, or None. It tries the matched versions from the newest,
    and uses the first one whose files for the series are all there and pass
    their hashes. `series_code` is as in firmware_of_editor_program. When it
    returns None, it adds the reasons to `skipped`."""
    for version in sorted(versions_of(brand), reverse=True):
        folder = _cache_folder_of(version, brand)
        if folder is None:
            skipped.append("the cache is turned off (NXWRIGHT_CACHE)")
            return None
        try:
            files = {name: (folder / name).read_bytes()
                     for name in firmware_names(series, series_code)}
        except OSError:
            skipped.append("the cache has no firmware of %s %s for this series"
                           % (brand.editor, version_text(version)))
            continue
        problem = hash_problem(files, version, brand)
        if problem is not None:
            skipped.append("the cache's firmware of %s %s: %s"
                           % (brand.editor, version_text(version), problem))
            continue
        return Firmware(version, files, brand), "the cache, %s" % folder
    return None


def _cache_editor_folder(folder: Path, version: tuple, brand: Brand = NEXTION):
    """Writes to the cache each firmware file, of every series, that the
    folder `folder` of `brand`'s editor has and that passes its hash for
    `version`. An editor's folder has every series' files, so the next
    compile on another series finds them too."""
    files = {}
    for name in ALL_FIRMWARE_NAMES:
        try:
            files[name] = (folder / name).read_bytes()
        except OSError:
            continue
    _write_cache(version, {name: data for name, data in files.items()
                           if hash_problem({name: data}, version, brand) is None}, brand)


def _write_cache(version: tuple, files: dict, brand: Brand = NEXTION):
    """Writes `files`, firmware files by name, to the cache's folder of
    `version` of `brand`'s editor. Writes nothing when the cache is off, when
    `version` is not a matched one, or when a file fails its hash."""
    folder = _cache_folder_of(version, brand)
    if (folder is None or version not in versions_of(brand)
            or hash_problem(files, version, brand) is not None):
        return
    # The cache only spares a later compile the search. If it cannot be
    # written, this compile goes on without it. A file left half written
    # fails its hash when it is read, so it is skipped then.
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (folder / name).write_bytes(data)
    except OSError:
        pass


def _cache_folder_of(version: tuple, brand: Brand = NEXTION):
    """Returns the cache folder for the firmware of `brand`'s editor at
    `version`, or None when NXWRIGHT_CACHE turns the cache off. The folder's name
    is the version alone for the Nextion Editor, such as "1.68.2". For any
    other brand, the brand's name comes first, such as "TJC-1.68.3", because
    two brands may one day have a version with the same number."""
    base = cache_folder()
    if base is None:
        return None
    name = version_text(version) if brand == NEXTION else "%s-%s" % (brand.name,
                                                                     version_text(version))
    return base / "firmware" / name


def zero_firmware(firmware: Firmware) -> Firmware:
    """Returns firmware of the same version and sizes as `firmware`, all
    zeros, as tests package with in place of the vendor's."""
    return Firmware(firmware.version, {name: bytes(len(data))
                                       for name, data in firmware.files.items()})


def installed_editor_folder():
    """Returns the folder the Nextion Editor's installer recorded in the
    registry, the first one listed, or None, as on another system than
    Windows."""
    return _installed_folder("Nextion Editor")


def installed_tjc_editor_folder():
    """Returns the folder the TJC Editor's installer recorded in the
    registry, the first one listed, or None, as on another system than
    Windows."""
    return _installed_folder(_TJC_INSTALL_NAME)


def _installed_folder(display_name: str):
    """Returns the install folder that the registry records for the program
    whose display name is `display_name`. When the registry lists several, it
    returns the first. Returns None when there is none, and always on a system
    other than Windows."""
    if sys.platform != "win32":
        return None
    import winreg
    for key_path in _UNINSTALL_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    # An entry that cannot be read is another program's.
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, index)) as entry:
                            if winreg.QueryValueEx(entry, "DisplayName")[0] != display_name:
                                continue
                            folder = winreg.QueryValueEx(entry, "InstallLocation")[0]
                    except OSError:
                        continue
                    # An empty folder would be the current one.
                    if folder:
                        return Path(folder)
        except OSError:
            continue
    return None


class _FixedFileInfo(ctypes.Structure):
    """Windows' VS_FIXEDFILEINFO: a program's version, as numbers."""
    _fields_ = [(name, wintypes.DWORD) for name in (
        "dwSignature", "dwStrucVersion", "dwFileVersionMS", "dwFileVersionLS",
        "dwProductVersionMS", "dwProductVersionLS", "dwFileFlagsMask", "dwFileFlags",
        "dwFileOS", "dwFileType", "dwFileSubtype", "dwFileDateMS", "dwFileDateLS")]


def program_version(program: Path) -> tuple:
    """Returns the four numbers of `program`'s file version, from the
    program's version resource: as Windows reads it, on Windows, and with
    pefile elsewhere (_version_from_resource). Raises NxwrightError when it
    has none, or cannot be read."""
    if sys.platform != "win32":
        return _version_from_resource(program)
    version = ctypes.WinDLL("version", use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                            ctypes.c_void_p]
    version.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                       ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wintypes.UINT)]
    size = version.GetFileVersionInfoSizeW(str(program), None)
    buffer = ctypes.create_string_buffer(size)
    if not size or not version.GetFileVersionInfoW(str(program), 0, size, buffer):
        raise NxwrightError("%s has no version that could be read" % program)
    info, length = ctypes.c_void_p(), wintypes.UINT()
    if not version.VerQueryValueW(buffer, "\\", ctypes.byref(info), ctypes.byref(length)):
        raise NxwrightError("%s has no version that could be read" % program)
    fixed = ctypes.cast(info, ctypes.POINTER(_FixedFileInfo)).contents
    return (fixed.dwFileVersionMS >> 16, fixed.dwFileVersionMS & 0xFFFF,
            fixed.dwFileVersionLS >> 16, fixed.dwFileVersionLS & 0xFFFF)


def _version_from_resource(program: Path) -> tuple:
    """Returns the four numbers of `program`'s file version, read from its
    version resource with pefile, which works on any system. Raises
    NxwrightError when it has none, or cannot be read."""
    # Imported only here: the Editor tool's environment, which runs nxwright's
    # probes on Windows, reads versions through Windows and lacks pefile.
    try:
        import pefile
    except ImportError:
        raise NxwrightError("reading a Nextion Editor's version off Windows needs pefile, "
                            "which installing nxwright installs: python -m pip install "
                            "pefile") from None
    try:
        image = pefile.PE(str(program), fast_load=True)
    except (OSError, pefile.PEFormatError):
        raise NxwrightError("%s has no version that could be read" % program) from None
    try:
        image.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        fixed = image.VS_FIXEDFILEINFO[0]
    except (AttributeError, IndexError, pefile.PEFormatError):
        raise NxwrightError("%s has no version that could be read" % program) from None
    finally:
        image.close()
    return (fixed.FileVersionMS >> 16, fixed.FileVersionMS & 0xFFFF,
            fixed.FileVersionLS >> 16, fixed.FileVersionLS & 0xFFFF)
