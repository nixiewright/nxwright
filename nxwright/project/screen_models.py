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
TJC = Brand("TJC", "TJC Editor", ord("U"), (60, 2), (68, 3), ord("T"), True)
BRANDS = (NEXTION, TJC)
# Maps each TJC series, by the name the TJC Editor gives it, to the Nextion
# series that its models behave like. X5 has the same series code as P, but
# X2, X3, and X7 have series codes of their own, listed in _TJC_SERIES_CODES.
# Apart from that code, a project file for one of them is like one for X5.
_TJC_SERIES = {"T0": "T", "K0": "K", "T1": "F", "X2": "P", "X3": "P", "X5": "P", "X7": "P"}
_TJC_SERIES_CODES = {"X2": 4, "X3": 2, "X7": 5}
# Maps each TJC series, by the name the TJC Editor gives it, to the component
# types it lacks. The Nextion series that it behaves like has these types, but
# the TJC Editor 1.68.3 refuses to compile them for the TJC series
# ("发现当前硬件系列不支持的控件", "found a component that the current
# hardware series does not support"). This was found by compiling each type
# of the P series alone on a page, for one model of each TJC series.
_TYPES_LACKED = {"X2": ("video", "audio"), "X3": ("video",), "X7": ("video",)}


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
    def types_lacked(self) -> tuple:
        """The component types the model lacks, although its series has them,
        such as ("video",) on TJC's X3 (_TYPES_LACKED). Empty for most
        models."""
        return _TYPES_LACKED.get(self.brand_series, ())

    @property
    def picture_format(self) -> int:
        """The format of the model's screen copies (screen_copy.py)."""
        return _PICTURE_FORMATS[self.series]


def series_of_code(brand: Brand, series_code: int):
    """Returns (series, name) for the series that `brand`'s files store as
    `series_code`. `series` is the letter of the Nextion series it behaves
    like, and `name` is what `brand`'s editor calls it. For example, TJC's
    code 4 gives ("P", "X2"), and Nextion's code 3 gives ("P", "P"). Returns
    None when no model of `brand` has that code."""
    for model in MODELS:
        if model.brand == brand and model.series_code == series_code:
            return model.series, model.brand_series or model.series
    return None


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
                       _TJC_SERIES_CODES.get(tjc_series), tjc_series)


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
    _tjc_model("T0", "TJC3224T022", 0xa56ebecf, 240, 320, 2.2, 4, 3584, 48),
    _tjc_model("T0", "TJC3224T024", 0x32f2d7ac, 240, 320, 2.4, 4, 3584, 48),
    _tjc_model("T0", "TJC3224T028", 0x2c8cfc97, 240, 320, 2.8, 4, 3584, 48),
    _tjc_model("T0", "TJC4024T032", 0xbfa2bd76, 240, 400, 3.2, 4, 3584, 48),
    _tjc_model("T0", "TJC4832T035", 0x10b8fa55, 320, 480, 3.5, 16, 3584, 48),
    _tjc_model("T0", "TJC4827T043", 0xe9980dd3, 480, 272, 4.3, 16, 3584, 48),
    _tjc_model("T0", "TJC8048T050", 0x504f4ee9, 800, 480, 5.0, 16, 3584, 48),
    _tjc_model("T0", "TJC8048T070", 0x497a46d7, 800, 480, 7.0, 16, 3584, 48),
    _tjc_model("T1", "TJC2424T112", 0x218f9578, 240, 240, 1.28, 4, 3584, 64),
    _tjc_model("T1", "TJC1612T118", 0x4368b1a0, 128, 160, 1.8, 4, 3584, 64),
    _tjc_model("T1", "TJC3224T120", 0xa99eabbe, 240, 320, 2.0, 4, 3584, 64),
    _tjc_model("T1", "TJC3224T122", 0x92b36c11, 240, 320, 2.2, 4, 3584, 64),
    _tjc_model("T1", "TJC3224T124", 0x052f0572, 240, 320, 2.4, 4, 3584, 64),
    _tjc_model("T1", "TJC3224T128", 0x1b512e49, 240, 320, 2.8, 4, 3584, 64),
    _tjc_model("T1", "TJC3224T132", 0x666fc3fd, 240, 320, 3.2, 4, 3584, 64),
    _tjc_model("T1", "TJC4832T135", 0x2765288b, 320, 480, 3.5, 8, 3584, 64),
    _tjc_model("T1", "TJC3232T139", 0x34f0d62c, 320, 320, 3.92, 8, 3584, 64),
    _tjc_model("T1", "TJC4827T143", 0xde45df0d, 480, 272, 4.3, 8, 3584, 64),
    _tjc_model("T1", "TJC4827T150", 0x4e7f9e05, 480, 272, 5.0, 8, 3584, 64),
    _tjc_model("K0", "TJC3224K022", 0x65829dbd, 240, 320, 2.2, 16, 3584, 48),
    _tjc_model("K0", "TJC3224K024", 0xf21ef4de, 240, 320, 2.4, 16, 3584, 48),
    _tjc_model("K0", "TJC3224K028", 0xec60dfe5, 240, 320, 2.8, 16, 3584, 48),
    _tjc_model("K0", "TJC4024K032", 0x7f4e9e04, 240, 400, 3.2, 16, 3584, 48),
    _tjc_model("K0", "TJC4832K035", 0xd054d927, 320, 480, 3.5, 32, 8192, 108),
    _tjc_model("K0", "TJC4827K043", 0x29742ea1, 480, 272, 4.3, 32, 8192, 108),
    _tjc_model("K0", "TJC8048K050", 0x90a36d9b, 800, 480, 5.0, 32, 8192, 108),
    _tjc_model("K0", "TJC8048K070", 0x899665a5, 800, 480, 7.0, 32, 8192, 108),
    _tjc_model("X2", "TJC4848X221", 0x97ea6f61, 480, 480, 2.1, 16, 524288, 200),
    _tjc_model("X2", "TJC4848X228", 0x7aeec3dd, 480, 480, 2.8, 16, 524288, 200),
    _tjc_model("X2", "TJC4864X228", 0x07b5fc86, 480, 640, 2.8, 16, 524288, 200),
    _tjc_model("X2", "TJC4880X235", 0x0746c15b, 480, 800, 3.5, 16, 524288, 200),
    _tjc_model("X2", "TJC4096X239", 0x7e75ed6b, 400, 960, 3.99, 16, 524288, 200),
    _tjc_model("X2", "TJC4848X240", 0x17331439, 480, 480, 4.0, 16, 524288, 200),
    _tjc_model("X2", "TJC4880X240", 0xdff2bb23, 480, 800, 4.0, 16, 524288, 200),
    _tjc_model("X2", "TJC4827X243", 0x0af5e4ce, 480, 272, 4.3, 8, 524288, 200),
    _tjc_model("X2", "TJC8048X243", 0x2318e6fc, 800, 480, 4.3, 16, 524288, 200),
    _tjc_model("X2", "TJC4880X243", 0xbb1455c7, 480, 800, 4.3, 16, 524288, 200),
    _tjc_model("X2", "TJC4827X250", 0x9acfa5c6, 480, 272, 5.0, 8, 524288, 200),
    _tjc_model("X2", "TJC8048X250", 0xb322a7f4, 800, 480, 5.0, 16, 524288, 200),
    _tjc_model("X2", "TJC8548X250", 0x6ae26bdd, 480, 854, 5.0, 16, 524288, 200),
    _tjc_model("X2", "TJC3696X262", 0x2a62b95d, 360, 960, 6.2, 16, 524288, 200),
    _tjc_model("X2", "TJC4812X262", 0x8923e13f, 480, 1280, 6.2, 16, 524288, 200),
    _tjc_model("X2", "TJC8048X270", 0xaa17afca, 800, 480, 7.0, 16, 524288, 200),
    _tjc_model("X2", "TJC1060X270", 0x0b89762c, 1024, 600, 7.0, 16, 524288, 200),
    _tjc_model("X2", "TJC8060X280", 0x559cfff0, 800, 600, 8.0, 16, 524288, 200),
    _tjc_model("X2", "TJC8048X290", 0x276075a6, 800, 480, 9.0, 16, 524288, 200),
    _tjc_model("X2", "TJC1060X2A1", 0x7c1eebd8, 1024, 600, 10.1, 16, 524288, 200),
    _tjc_model("X3", "TJC4848X340", 0x20eec6e7, 480, 480, 4.0, 8, 524288, 200),
    _tjc_model("X3", "TJC4827X343", 0x3d283610, 480, 272, 4.3, 8, 524288, 200),
    _tjc_model("X3", "TJC8048X343", 0x14c53422, 800, 480, 4.3, 8, 524288, 200),
    _tjc_model("X3", "TJC8048X350", 0x84ff752a, 800, 480, 5.0, 16, 524288, 200),
    _tjc_model("X3", "TJC8548X350", 0x5d3fb903, 480, 854, 5.0, 16, 524288, 200),
    _tjc_model("X3", "TJC8048X370", 0x9dca7d14, 800, 480, 7.0, 16, 524288, 200),
    _tjc_model("X3", "TJC1060X370", 0x3c54a4f2, 1024, 600, 7.0, 16, 524288, 200),
    _tjc_model("X3", "TJC8060X380", 0x62412d2e, 800, 600, 8.0, 16, 524288, 200),
    _tjc_model("X3", "TJC1060X3A1", 0x4bc33906, 1024, 600, 10.1, 16, 524288, 200),
    _tjc_model("X5", "TJC4848X540", 0xf5ad9bbf, 480, 480, 4.0, 128, 524288, 200),
    _tjc_model("X5", "TJC4827X543", 0xe86b6b48, 480, 272, 4.3, 128, 524288, 200),
    _tjc_model("X5", "TJC8048X543", 0xc186697a, 800, 480, 4.3, 128, 524288, 200),
    _tjc_model("X5", "TJC8048X550", 0x51bc2872, 800, 480, 5.0, 128, 524288, 200),
    _tjc_model("X5", "TJC8048X570", 0x4889204c, 800, 480, 7.0, 128, 524288, 200),
    _tjc_model("X5", "TJC1060X570", 0xe917f9aa, 1024, 600, 7.0, 128, 524288, 200),
    _tjc_model("X5", "TJC8060X580", 0xb7027076, 800, 600, 8.0, 128, 524288, 200),
    _tjc_model("X5", "TJC1060X5A1", 0x9e80645e, 1024, 600, 10.1, 128, 524288, 200),
    _tjc_model("X7", "TJC4848X740", 0xdf670521, 480, 480, 4.0, 8, 524288, 800),
    _tjc_model("X7", "TJC4827X743", 0xc2a1f5d6, 480, 272, 4.3, 8, 524288, 800),
    _tjc_model("X7", "TJC8048X743", 0xeb4cf7e4, 800, 480, 4.3, 8, 524288, 800),
    _tjc_model("X7", "TJC8048X750", 0x7b76b6ec, 800, 480, 5.0, 16, 524288, 800),
    _tjc_model("X7", "TJC8548X750", 0xa2b67ac5, 480, 854, 5.0, 16, 524288, 800),
    _tjc_model("X7", "TJC8048X770", 0x6243bed2, 800, 480, 7.0, 16, 524288, 800),
    _tjc_model("X7", "TJC1060X770", 0xc3dd6734, 1024, 600, 7.0, 16, 524288, 800),
    _tjc_model("X7", "TJC8060X780", 0x9dc8eee8, 800, 600, 8.0, 16, 524288, 800),
    _tjc_model("X7", "TJC8048X790", 0xef3464be, 800, 480, 9.0, 16, 524288, 800),
    _tjc_model("X7", "TJC1060X7A1", 0xb44afac0, 1024, 600, 10.1, 16, 524288, 800),
    _tjc_model("X7", "TJC8012X7A1", 0xa9dc19b1, 800, 1280, 12.1, 32, 524288, 800),
    _tjc_model("X7", "TJC8060X7A4", 0x608e811b, 800, 600, 10.4, 16, 524288, 800),
    _tjc_model("X7", "TJC1076X7C1", 0x29c98c3c, 1024, 768, 12.1, 32, 524288, 800),
    _tjc_model("X7", "TJC1280X7C1", 0x76ef2a69, 1280, 800, 12.1, 32, 524288, 800),
    _tjc_model("X7", "TJC1076X7F0", 0x44f950b6, 1024, 768, 15.0, 32, 524288, 800),
    _tjc_model("X7", "TJC1910X7F6", 0x5b80dc4e, 1920, 1080, 15.6, 32, 524288, 800),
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


# How the models of another brand match a model's pixel size (models_like).
SAME_SIZE = "same size"
BIGGER_SIZE = "closest bigger size"
NONE_AS_BIG = "none as big"


@dataclass(frozen=True)
class SizeMatch:
    """The models of another brand that a project can switch to from a
    given model, and how their pixel size matches that model's. `kind` is
    SAME_SIZE, BIGGER_SIZE, or NONE_AS_BIG. `models` lists the models of the
    given model's series first, then the others, each group in the order of
    MODELS."""
    kind: str
    models: tuple


def models_like(model: ScreenModel, brand: Brand) -> SizeMatch:
    """Returns the models of `brand` that match the pixel size of `model`,
    a model of another brand.

    The candidates are the models of the same width and height. When there
    are none, they are those of the closest bigger size: at least as wide
    and as tall, with the fewest pixels. When no model is as wide and as
    tall, they are those with the most pixels. Among the candidates, if
    some have the diagonal of `model`, only those are kept."""
    others = models_of(brand)
    size = (model.width, model.height)
    same = [other for other in others if (other.width, other.height) == size]
    bigger = [other for other in others
              if other.width >= model.width and other.height >= model.height]
    if same:
        kind, found = SAME_SIZE, same
    elif bigger:
        least = min(_pixels(other) for other in bigger)
        kind, found = BIGGER_SIZE, [other for other in bigger if _pixels(other) == least]
    else:
        most = max(_pixels(other) for other in others)
        kind, found = NONE_AS_BIG, [other for other in others if _pixels(other) == most]
    found = [other for other in found if other.inches == model.inches] or found
    return SizeMatch(kind, tuple(sorted(found, key=lambda other: other.series != model.series)))


def _pixels(model: ScreenModel) -> int:
    return model.width * model.height
