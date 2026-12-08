"""The screen models nxwright knows, and what a project file stores for each.

Each model has a brand, which is the maker of the screen: Nextion or TJC. A
brand has its own editor, which writes the files for its models. A TJC
screen can replace the Nextion screen of the same size and series, and TJC's
editor, the TJC Editor, is the Nextion Editor with a Chinese interface and
marks of its own in the files it writes.

A project specifies its screen model by a device ID, in bytes 16 to 19 of
its manifest, and the model's series in byte 11. The device ID is the CRC
of the model's full name, such as "NX3224T024_011", stored little-endian.
The CRC is the one the stamps use (stamp.py), calculated with each byte of
the name as one word.

The manifest's stamp also depends on the model, because part of it comes
from values the Nextion Editor keeps for each model. Those values are not
known, but their combined effect is one number per model, its
`stamp_number`, which is the same at every rotation (stamp.py).

The screen size is the one the Nextion Editor lists for the model, and sets
the size of a new project's pages. Some models are listed taller than wide,
although their names suggest the opposite (NX3224T024 is 240 by 320).

The series codes, stamp numbers, and screen sizes were read from projects
each brand's editor saved, one per model, and from its list of models, which
also gives each model's diagonal, flash, RAM, and processor frequency.
"""
from dataclasses import dataclass
from typing import Optional

from nxwright import NxwrightError
from nxwright.project.screen_copy import FORMAT_COMPRESSED, FORMAT_RAW, FORMAT_RAW_WITH_HEADER
from nxwright.project.stamp import CRC_START, word_crc

# Manifest byte 11, by series: Basic (T), Enhanced (K), Intelligent (P),
# Edge (E), and Discovery (F).
_SERIES = {"T": 0, "K": 1, "P": 3, "E": 6, "F": 100}
# The format a series stores its pictures' screen copies in (screen_copy.py).
_PICTURE_FORMATS = {"T": FORMAT_RAW, "K": FORMAT_RAW, "F": FORMAT_RAW_WITH_HEADER,
                    "P": FORMAT_COMPRESSED, "E": FORMAT_COMPRESSED}


@dataclass(frozen=True)
class Brand:
    """A brand of screens. Each brand has its own editor, which writes the
    files for the brand's models. `name` is the name nxwright uses for the
    brand, such as "Nextion", and `editor_name` the name of its editor, such
    as "Nextion Editor".

    `project_letter` is the letter the brand's editor writes at manifest
    byte 14 and page header byte 21 of a project file. `oldest_version`
    and `current_version` are the second and third numbers of the oldest
    version of the editor whose projects nxwright was checked with, and of
    the version whose form the build writes (editor_version.py).

    `tft_letter` is the letter the brand's editor writes at byte 3 of a TFT
    file's header 1. The checksum at the end of the file is computed with the
    same letter (tft/tft_file.py). `sine_table` is True when the brand's editor
    ends the user code's first block with a table of sines (tft/frame.py)."""
    name: str
    editor_name: str
    project_letter: int
    oldest_version: tuple
    current_version: tuple
    tft_letter: int
    sine_table: bool

    @property
    def editor(self) -> str:
        """The editor's name with its article, for use in a sentence, such as
        "the Nextion Editor"."""
        return "the " + self.editor_name


NEXTION = Brand("Nextion", "Nextion Editor", ord("O"), (60, 1), (68, 2), ord("N"), False)
TJC = Brand("TJC", "TJC Editor", ord("U"), (68, 3), (68, 3), ord("T"), True)
BRANDS = (NEXTION, TJC)
# What the TJC Editor calls each series it shares with Nextion, and the
# Nextion series its models behave like.
_TJC_SERIES = {"T0": "T", "K0": "K", "T1": "F", "X5": "P"}


@dataclass(frozen=True)
class ScreenModel:
    """One of the screen models. `device_id` is manifest bytes 16 to 19 as
    stored, and `stamp_number` is the model's part of the manifest stamp.
    `inches` is the screen's diagonal.

    `series` is the letter of the Nextion series the model behaves like: T,
    K, P, E, or F. For a Nextion model it can be left out, and is then the
    seventh letter of the model's name. `series_code` is the value manifest
    byte 11 stores for the series. It can be left out, and is then the value
    Nextion models of that series have. `brand_series` is the name the brand's
    editor gives the series if that name is not the letter, such as "X5",
    and None otherwise."""
    name: str
    device_id: bytes
    stamp_number: int
    width: int
    height: int
    inches: float
    flash_mb: int
    ram_bytes: int
    frequency_mhz: int
    brand: Brand = NEXTION
    series: Optional[str] = None
    series_code: Optional[int] = None
    brand_series: Optional[str] = None

    def __post_init__(self):
        # The class is frozen, so plain assignment fails even in
        # __post_init__. Python's dataclasses documentation gives
        # object.__setattr__ as the way to set a field.
        if self.series is None:
            if self.brand != NEXTION:
                raise ValueError("missing series for the %s model %s"
                                 % (self.brand.name, self.name))
            object.__setattr__(self, "series", self.name[6])
        if self.series_code is None:
            object.__setattr__(self, "series_code", _SERIES[self.series])

    @property
    def specs(self) -> str:
        """The model's specs, in the form nxwright shows beside the model's name
        in a list of models, such as "5.0 inch, 800 x 480, flash 128 MB, RAM
        512 KB, 200 MHz". If the model has a `brand_series`, the specs start
        with it, as in "X5, 5.0 inch, ..."."""
        # Python writes a float with as few digits as give it back: 2.4 as
        # "2.4", 5.0 as "5.0", and 1.28 as "1.28".
        specs = "%s inch, %d x %d, flash %d MB, RAM %g KB, %d MHz" % (
            self.inches, self.width, self.height, self.flash_mb, self.ram_bytes / 1024,
            self.frequency_mhz)
        return "%s, %s" % (self.brand_series, specs) if self.brand_series else specs

    @property
    def picture_format(self) -> int:
        """The format of the model's screen copies (screen_copy.py)."""
        return _PICTURE_FORMATS[self.series]


def device_id_of(full_name: str) -> bytes:
    """Returns the device ID of the model whose full name is `full_name`,
    such as "NX3224T024_011", as manifest bytes 16 to 19 store it."""
    return word_crc(CRC_START, full_name.encode("ascii")).to_bytes(4, "little")


# Every model's full name ends in "_011" in each editor's list of models, as
# in "NX3224T024_011". The table below leaves that ending out of each name.
_FULL_NAME_END = "_011"


def _model(name: str, stamp_number: int, width: int, height: int, inches: float, flash_mb: int,
           ram_bytes: int, frequency_mhz: int) -> ScreenModel:
    return ScreenModel(name, device_id_of(name + _FULL_NAME_END), stamp_number, width, height,
                       inches, flash_mb, ram_bytes, frequency_mhz)


def _tjc_model(tjc_series: str, name: str, stamp_number: int, width: int, height: int,
               inches: float, flash_mb: int, ram_bytes: int, frequency_mhz: int) -> ScreenModel:
    return ScreenModel(name, device_id_of(name + _FULL_NAME_END), stamp_number, width, height,
                       inches, flash_mb, ram_bytes, frequency_mhz, TJC, _TJC_SERIES[tjc_series],
                       brand_series=tjc_series)


MODELS = (
    _model("NX3224T024", 0x42ea5540, 240, 320, 2.4, 4, 3584, 48),
    _model("NX3224T028", 0x5c947e7b, 240, 320, 2.8, 4, 3584, 48),
    _model("NX4024T032", 0xcfba3f9a, 240, 400, 3.2, 4, 3584, 48),
    _model("NX4832T035", 0x60a078b9, 320, 480, 3.5, 16, 3584, 48),
    _model("NX4827T043", 0x99808f3f, 480, 272, 4.3, 16, 3584, 48),
    _model("NX8048T050", 0x2057cc05, 800, 480, 5.0, 16, 3584, 48),
    _model("NX8048T070", 0x3962c43b, 800, 480, 7.0, 16, 3584, 48),
    _model("NX3224F024", 0x097c92bd, 240, 320, 2.4, 4, 3584, 64),
    _model("NX3224F028", 0x1702b986, 240, 320, 2.8, 4, 3584, 64),
    _model("NX4832F035", 0x2b36bf44, 320, 480, 3.5, 16, 3584, 64),
    _model("NX3224K024", 0x82067632, 240, 320, 2.4, 16, 3584, 48),
    _model("NX3224K028", 0x9c785d09, 240, 320, 2.8, 16, 3584, 48),
    _model("NX4024K032", 0x0f561ce8, 240, 400, 3.2, 16, 3584, 48),
    _model("NX4832K035", 0xa04c5bcb, 320, 480, 3.5, 32, 8192, 108),
    _model("NX4827K043", 0x596cac4d, 480, 272, 4.3, 32, 8192, 108),
    _model("NX8048K050", 0xe0bbef77, 800, 480, 5.0, 32, 8192, 108),
    _model("NX8048K070", 0xf98ee749, 800, 480, 7.0, 32, 8192, 108),
    _model("NX4827P043", 0x57d45f43, 480, 272, 4.3, 128, 524288, 200),
    _model("NX8048P043", 0x7e395d71, 800, 480, 4.3, 128, 524288, 200),
    _model("NX8048P050", 0xee031c79, 800, 480, 5.0, 128, 524288, 200),
    _model("NX8048P070", 0xf7361447, 800, 480, 7.0, 128, 524288, 200),
    _model("NX1060P070", 0x56a8cda1, 1024, 600, 7.0, 128, 524288, 200),
    _model("NX1060P101", 0x1570cbcb, 1024, 600, 10.1, 128, 524288, 200),
    _model("NX4848E021", 0x528557eb, 480, 480, 2.1, 128, 524288, 200),
    _model("NX4848E028", 0xbf81fb57, 480, 480, 2.8, 128, 524288, 200),
    _model("NX4848E040", 0xd25c2cb3, 480, 480, 4.0, 128, 524288, 200),
    _model("NX4880E043", 0x7e7b6d4d, 480, 800, 4.3, 128, 524288, 200),
    _tjc_model("T0", "TJC3224T024", 0x32f2d7ac, 240, 320, 2.4, 4, 3584, 48),
    _tjc_model("K0", "TJC3224K024", 0xf21ef4de, 240, 320, 2.4, 16, 3584, 48),
    _tjc_model("T1", "TJC2424T112", 0x218f9578, 240, 240, 1.28, 4, 3584, 64),
    _tjc_model("T1", "TJC3224T124", 0x052f0572, 240, 320, 2.4, 4, 3584, 64),
    _tjc_model("X5", "TJC4848X540", 0xf5ad9bbf, 480, 480, 4.0, 128, 524288, 200),
    _tjc_model("X5", "TJC8048X543", 0xc186697a, 800, 480, 4.3, 128, 524288, 200),
)
_BY_NAME = {model.name: model for model in MODELS}
_BY_ID = {model.device_id: model for model in MODELS}


def models_of(brand: Brand) -> tuple:
    """Returns the models of `brand`, in the table's order."""
    return tuple(model for model in MODELS if model.brand == brand)


def model_named(name: str) -> ScreenModel:
    """Returns the model called `name`, such as "NX8048P050". Raises
    NxwrightError for a name the table does not hold."""
    model = _BY_NAME.get(name)
    if model is None:
        raise NxwrightError("unknown screen model %r; known: %s" % (name, ", ".join(_BY_NAME)))
    return model


def model_with_id(device_id: bytes):
    """Returns the model whose device ID is `device_id`, or None."""
    return _BY_ID.get(bytes(device_id))
