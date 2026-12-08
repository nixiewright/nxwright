"""A stand-in for what the search for firmware reads (tft/firmware.py), so
that a test needs neither the vendor's firmware nor the user's real cache,
nor the Nextion Editor installed on the computer running it.

The stand-in's matched version is 1.68.2, and its hashes are those of the
made-up firmware files of made_tft.py. Each file name has the same made-up
bytes in every series, as each has one file in a Nextion Editor's folder.
The stand-in TJC Editor's version is 1.68.3, with the same made-up files.
"""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
from unittest import mock

from nxwright.project.screen_models import NEXTION, TJC
from nxwright.tft import firmware, firmware_versions
from nxwright.tft.tft_file import SERIES
from tests.tft.made_tft import made_tft

STAND_IN_VERSION = (1, 68, 2)
STAND_IN_TJC_VERSION = (1, 68, 3)
# The series codes of TJC's X3, X2, and X7, each with a main firmware file
# of its own.
X_SERIES_CODES = (2, 4, 5)


def made_firmware_files() -> dict:
    """Returns the made-up firmware files of every series, by name, TJC's
    X2, X3, and X7 included."""
    files = {}
    for series in SERIES.values():
        files.update(firmware.firmware_from_tft(made_tft(series), "made.tft", series).files)
    for code in X_SERIES_CODES:
        made = made_tft("P", version=STAND_IN_TJC_VERSION, brand=TJC, series_code=code)
        files.update(firmware.firmware_from_tft(made, "made.tft", "P", code).files)
    return files


def write_editor_folder(folder: Path, tjc: bool = False) -> Path:
    """Writes the made-up firmware files of every series into `folder`, as a
    Nextion Editor folder has them, and returns `folder`. With `tjc`, the
    folder is a TJC Editor's: it also has the TJC Editor's program, "USART
    HMI.exe". The program is an empty file, because stand_in_firmware gives
    every program's version."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in made_firmware_files().items():
        (folder / name).write_bytes(data)
    if tjc:
        (folder / firmware.TJC_PROGRAM).write_bytes(b"")
    return folder


@contextmanager
def stand_in_firmware(cache: Path = None, installed: Path = None,
                      installed_version: tuple = STAND_IN_VERSION, tjc_installed: Path = None):
    """While it lasts, the only matched version is 1.68.2, and the TJC
    Editor's only version is 1.68.3, both with the hashes of made_tft's
    firmware files. NXWRIGHT_CACHE names `cache`, or turns the cache off
    when `cache` is None. The installed Nextion Editor is the folder
    `installed`, of `installed_version`, or there is none when `installed`
    is None. The installed TJC Editor is the folder `tjc_installed`, of
    1.68.3, or there is none."""
    hashes = {name: hashlib.sha256(data).hexdigest()
              for name, data in made_firmware_files().items()}
    environment = {"NXWRIGHT_CACHE": str(cache) if cache is not None else "off"}

    def version_of(program: Path) -> tuple:
        tjc = firmware.brand_of_program(program) != NEXTION
        return tuple(STAND_IN_TJC_VERSION if tjc else installed_version) + (0,)
    with mock.patch.object(firmware_versions, "MATCHED_VERSIONS", {STAND_IN_VERSION: hashes}), \
            mock.patch.object(firmware_versions, "TJC_VERSIONS", {STAND_IN_TJC_VERSION: hashes}), \
            mock.patch.dict(os.environ, environment), \
            mock.patch.object(firmware, "installed_editor_folder", lambda: installed), \
            mock.patch.object(firmware, "installed_tjc_editor_folder", lambda: tjc_installed), \
            mock.patch.object(firmware, "program_version", version_of):
        yield
