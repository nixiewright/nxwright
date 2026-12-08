"""The versions of the Nextion Editor and of the TJC Editor whose firmware
the compile takes, with the SHA-256 hash of each firmware file.

The versions listed here are the ones that nxwright's probes have matched.
The probes compare nxwright's TFT files with the ones that each of these
editor versions compiles.

When a compile finds firmware of one of these versions, it checks each file
against its hash (firmware.py), so that it packages only the files that the
probes ran with. Only the hashes are kept here, because the vendor's files must
never be in the repository (AGENTS.md, The vendor's files).

These are the only lists of versions. packaging.py builds the firmware rule
of the match check (matching.py) from them.
"""
from nxwright.project.screen_models import NEXTION, Brand

# The hashes of 1.68.2 were read from its installed files, build 3035. A
# file that several series share, such as qr0.bin, is one file in the
# Nextion Editor's folder, so each name has one hash.
MATCHED_VERSIONS = {
    (1, 68, 2): {
        "3.cc": "9011d6f897da06c96261ba35e2de48c1db32b8c6eb3cb4bd3376947fa9d31a94",
        "6.cc": "a9248fb925fcb05f31e1fd4daca4f3f33d012fb837527e975f2dd3268abd3ea3",
        "asp0.dll": "17fad8f35e61f91cc16332512113b438fb7d2f0447c70120e361fb033fde2ec9",
        "asp1.dll": "17dcd1a8121ee76a5e1f08aa1f6d88de12f9966493a0727d37f644ddd374e91b",
        "asp100.dll": "3e508cf39f12bf7b244d5c016faabcb4ed5524f8790a9eba5824ae8dee85db06",
        "cd0.dll": "38b4d19cf15b626ec92e164b006ec782adf518b545a7dad953b6423f7a5cc3f8",
        "cd1.dll": "38b4d19cf15b626ec92e164b006ec782adf518b545a7dad953b6423f7a5cc3f8",
        "cd100.dll": "1a18652669af65d851f2c4e3b82fc4201beed9049dc4e524c32b3584500a71d3",
        "cdx.dll": "c25a5a12ad65229a9297257ab6f8d28957d63165d0c386fea92ca7d958f176d0",
        "h0-0.dll": "287d9b321491a29074491200174a543b340ac863aed8a707d7a82466979dbd39",
        "h0-1.dll": "287d9b321491a29074491200174a543b340ac863aed8a707d7a82466979dbd39",
        "h0-100.dll": "066fb0298ed928b13c206368b7e4c3bb38c183a6bdd747232ba48dba74a22989",
        "h1-0.dll": "f97b6206a6e3d784c2851f303fc29c5816309736b3fd4adc5f250cf8fa2196db",
        "h1-1.dll": "f97b6206a6e3d784c2851f303fc29c5816309736b3fd4adc5f250cf8fa2196db",
        "h1-100.dll": "e58945848d6889d690e7e6f9e569743314bfb8bef00e2d8332f989b926ba15dd",
        "input.bin": "34a2f19b8800c13ec13284e7db609012f46e70e68c08be00c2c20a395eb49304",
        "qr0.bin": "6750f8762fab464d45af4ab4d42ce565dd549af3f8b74a03127d6a4411e8ee27",
        "syscom.bin": "9276fdc48ad6e3676be5e4a1b68acb2b954253f18d6bc6a2dad31edbdc54590f",
    },
}


# The TJC Editor's versions the compile takes. TJC's series T0, K0, T1, and X5
# use firmware files with the same names as Nextion's T, K, F, and P. X2, X3,
# and X7 have main files of their own, 4.cc, 2.cc, and 5.cc
# (tft_file.firmware_names). The hashes were read from the installed files of
# the TJC Editor 1.68.3, build 3039. Many of these files are identical to the
# Nextion Editor 1.68.2's.
TJC_VERSIONS = {
    (1, 68, 3): {
        "2.cc": "eb538f159c3c6349ddfe2dbd8adee2c27400ecdc802307506169d885b806a9be",
        "3.cc": "4cd2394d5c387fbc41c36b94377615a60b43c32d2e4091054b91aea9eb84878c",
        "4.cc": "27d9ffc2285948c4da04578152ffece40c48f812a2800535365ef246cee8e066",
        "5.cc": "b4d404e1f2b83814ba9b740d3939be1bd2b0fa97cc7efaa81ad9bb7f52704068",
        "asp0.dll": "17fad8f35e61f91cc16332512113b438fb7d2f0447c70120e361fb033fde2ec9",
        "asp1.dll": "17dcd1a8121ee76a5e1f08aa1f6d88de12f9966493a0727d37f644ddd374e91b",
        "asp100.dll": "815b9e9c43d4e6e39992da6b693abd180be0b10d034c808fccc6df97d0b9e067",
        "cd0.dll": "38b4d19cf15b626ec92e164b006ec782adf518b545a7dad953b6423f7a5cc3f8",
        "cd1.dll": "38b4d19cf15b626ec92e164b006ec782adf518b545a7dad953b6423f7a5cc3f8",
        "cd100.dll": "1a18652669af65d851f2c4e3b82fc4201beed9049dc4e524c32b3584500a71d3",
        "cdx.dll": "c25a5a12ad65229a9297257ab6f8d28957d63165d0c386fea92ca7d958f176d0",
        "h0-0.dll": "287d9b321491a29074491200174a543b340ac863aed8a707d7a82466979dbd39",
        "h0-1.dll": "287d9b321491a29074491200174a543b340ac863aed8a707d7a82466979dbd39",
        "h0-100.dll": "066fb0298ed928b13c206368b7e4c3bb38c183a6bdd747232ba48dba74a22989",
        "h1-0.dll": "f97b6206a6e3d784c2851f303fc29c5816309736b3fd4adc5f250cf8fa2196db",
        "h1-1.dll": "f97b6206a6e3d784c2851f303fc29c5816309736b3fd4adc5f250cf8fa2196db",
        "h1-100.dll": "4ccef69478ab19390cddf4591a5948d3059a2acf077b1de74cf5b55b04c6b498",
        "input.bin": "34a2f19b8800c13ec13284e7db609012f46e70e68c08be00c2c20a395eb49304",
        "qr0.bin": "6750f8762fab464d45af4ab4d42ce565dd549af3f8b74a03127d6a4411e8ee27",
        "syscom.bin": "61e2b717e70d2955eb82a1508dabab5250b5f818979dbc73fe466a8393947022",
    },
}
# The TJC Editor's releases whose TFT files the probes compared with the
# Nextion Editor's (ResearchNotes/tjc-editor.md, Older releases). The two
# editors share their version numbers. A TJC Editor file lays out its user
# code and numbers its commands the same way as the Nextion Editor's file of
# the same version, apart from the table of sines (frame.SINE_TABLE) and the
# exceptions in _TJC_AHEAD. The decompiler therefore reads it as a file of
# that Nextion Editor version. A TJC version between two of these releases
# gets the rules of its range, the same way as a Nextion Editor version that
# no probe saw.
TJC_RELEASES_PROBED = ((1, 60, 2), (1, 61, 7), (1, 63, 1), (1, 64, 1), (1, 65, 5), (1, 66, 1),
                       (1, 66, 2), (1, 66, 3), (1, 67, 1), (1, 67, 2), (1, 67, 6), (1, 68, 1),
                       (1, 68, 2), (1, 68, 3))
# The first release probed of each of TJC's series X2, X3, and X7, which
# have series codes of their own. A file of such a series made by an older
# release cannot be read: no release probed shows whether those releases had
# the series, or how they wrote its files.
TJC_SERIES_PROBED_SINCE = {"X3": (1, 60, 2), "X2": (1, 64, 1), "X7": (1, 66, 1)}
# Where the TJC Editor got a change before the Nextion Editor did. Each
# entry is (series, first TJC version, Nextion version), and a series of None
# means every series. From that TJC version up to, but not including, that
# Nextion version, the TJC Editor's files follow the Nextion version given.
#   - From 1.67.6 on, the files of every series are laid out like the
#     Nextion Editor 1.68.1's, and those of P have cdx.dll, which the Nextion
#     Editor has from 1.68.1 on.
#   - T1, which nxwright compiles as F, has beep from 1.65.5 on and the GPIO
#     commands from 1.67.2 on. The Nextion Editor's F has them from 1.67.1
#     and 1.68.1 on.
# T1 lacks beep at 1.64.1, and no release between 1.64.1 and 1.65.5 was
# probed, so a version in between follows the Nextion Editor of its own
# number.
_TJC_AHEAD = (("F", (1, 65, 5), (1, 67, 1)), ("F", (1, 67, 2), (1, 68, 1)),
              (None, (1, 67, 6), (1, 68, 1)))


def nextion_rules_of(brand: Brand, version: tuple, series: str = None):
    """Returns the Nextion Editor version whose rules apply to the TFT files
    that `brand`'s editor writes in `version`, for `series` if given, or None
    for a TJC Editor version older than the releases probed
    (TJC_RELEASES_PROBED).

    For the Nextion Editor, that is `version` itself. For the TJC Editor, it
    is the Nextion Editor version of the same number, or the later one that
    _TJC_AHEAD gives for the series, but never one newer than the newest
    matched Nextion Editor version. The TJC Editor 1.68.3 and every later
    version therefore follow the Nextion Editor 1.68.2, and
    tft_file.layout_of reads the files of a later TJC Editor version with
    the newest layout."""
    version = tuple(version)
    if brand == NEXTION:
        return version
    if version < TJC_RELEASES_PROBED[0]:
        return None
    for ahead_series, start, nextion in _TJC_AHEAD:
        if ahead_series in (None, series) and start <= version < nextion:
            return nextion
    return min(version, max(MATCHED_VERSIONS))


def versions_of(brand: Brand) -> dict:
    """Returns {version: {firmware file's name: its hash}} of the versions of
    `brand`'s editor whose firmware the compile takes."""
    return MATCHED_VERSIONS if brand == NEXTION else TJC_VERSIONS


# The SHA-256 hash of each matched version's installer, as Nextion serves
# it. A download runs an installer only when its hash is here, as Nextion
# does not sign it (firmware_download.install_editor). 1.68.2's was read
# from nextion-setup-v1-68-2.exe, 51615016 bytes, downloaded from Nextion's
# site and never run.
INSTALLER_HASHES = {
    (1, 68, 2): "e5e121d00691ffaa0b344c61099fa511e3273b0e57c0f0f611e3ddab2b6edcaf",
}


def version_text(version: tuple) -> str:
    """Returns `version` as the Nextion Editor shows it, such as "1.68.2"."""
    return ".".join(str(part) for part in version)


def matched_versions_text(brand: Brand = NEXTION) -> str:
    """Returns, as text for messages, the versions of `brand`'s editor that the
    compile takes, oldest first: "1.68.2", or "1.68.2 or 1.70.0" if 1.70.0 were
    taken too."""
    return " or ".join(version_text(version) for version in sorted(versions_of(brand)))
