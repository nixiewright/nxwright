"""split a TFT file into its parts, and check its checksums, sizes, and places

  nxwright tft-read <file.tft>

Prints the file's series, which editor wrote it and in which version, the
table of its section, and the parts and pages of its user code. Then prints each
checksum, size, or place that is wrong, and exits with 1 if it finds one.
"""
import argparse
from pathlib import Path
import sys

from nxwright.project.screen_models import series_of_code
from nxwright.tft.firmware_versions import version_text
from nxwright.tft.tft_file import TftFileError, read_tft


def main(arguments: list) -> int:
    parser = argparse.ArgumentParser(prog="nxwright tft-read",
                                     description="Splits a TFT file into its parts, and checks "
                                     "its checksums, sizes, and places.")
    parser.add_argument("file", type=Path)
    options = parser.parse_args(arguments)
    try:
        tft = read_tft(options.file.read_bytes(), str(options.file), check=False)
    except (OSError, TftFileError) as error:
        print("nxwright tft-read: %s" % error, file=sys.stderr)
        return 1
    print("\n".join(describe(tft)))
    return 1 if tft.problems else 0


def describe(tft) -> list:
    """Returns the lines that describe `tft`'s parts, then its problems."""
    lines = ["%s: %d bytes, series %s, written by %s %s" % (
        tft.where, len(tft.data), _series(tft), tft.brand.editor, version_text(tft.version)),
        "section at 0x%x, user code at 0x%x" % (tft.section_place, tft.user_code_place)]
    for number, row in enumerate(tft.table):
        if row.place or row.size:
            lines.append("  row %d, %s: at 0x%x, %d bytes" % (number, row.name, row.place,
                                                              row.size))
    code = tft.user_code
    if code is None:
        lines.append("user code: %d bytes, not split, as header 2 cannot be read"
                     % len(tft.user_code_bytes))
    else:
        lines.append("user code: %d bytes" % len(tft.user_code_bytes))
        for name, (start, end) in code.places().items():
            lines.append("  %s: 0x%x to 0x%x" % (name, start, end))
        parts = code.block_parts()
        for part in dict.fromkeys(parts):
            lines.append("  %s: %d blocks" % (part, parts.count(part)))
    lines.extend("problem: %s" % problem for problem in tft.problems)
    if not tft.problems:
        lines.append("every checksum, size, and place holds")
    return lines


def _series(tft) -> str:
    """Returns the series of `tft` as its letter, such as "P". If the editor
    that made `tft` gives the series another name, returns that name
    followed by the letter, such as "X2 (P)"."""
    found = series_of_code(tft.brand, tft.series_code)
    name = tft.series if found is None else found[1]
    return tft.series if name == tft.series else "%s (%s)" % (name, tft.series)
