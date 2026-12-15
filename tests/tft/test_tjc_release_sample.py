"""Tests that nxwright's compile of each probe in tjc_release_sample still
gives the pieces kept in the probe's fixtures. Any change to what nxwright
writes for TJC screens then fails here, even a change made for the Nextion
Editor. See tools/tft/probing/tjc_release_sample.py for how the fixtures
were made."""
from pathlib import Path
import shutil
import struct
import tempfile
import unittest

from nxwright.project.screen_models import TJC
from nxwright.tft.packaging import Firmware
from nxwright.tft.project import Project
from nxwright.tft.tft_file import TABLE_ROWS, firmware_names
from tools.tft.probing import tjc_release_sample
from tools.tft.probing.compile_probes import fixture_pieces
from tools.tft.probing.probe_runner import (FIXTURES, TJC_TARGET, ProbeTarget, _built,
                                           tjc_series_target)


def _zeros_of_the_table(table: bytes, project: Project) -> Firmware:
    """Returns a stand-in, made of zeros, for the TJC Editor's firmware for
    the model of `project`. Each firmware file gets the size given by its
    row in the section's table `table`."""
    model = project.settings.model
    sizes = [struct.unpack_from("<III", table, 12 * row)[1] for row in range(TABLE_ROWS)]
    names = firmware_names(model.series, model.series_code)
    return Firmware(tjc_release_sample.VERSION,
                    {name: bytes(size) for name, size in zip(names, sizes)}, TJC)


def differing_pieces(probe, target: ProbeTarget, fixtures: Path = FIXTURES) -> list:
    """Builds `probe` on the base folder of `target`, compiles it whole, and
    returns the names of the pieces that differ from the probe's fixtures
    under `fixtures`. A piece that is missing on one side counts as
    differing."""
    folder = fixtures / probe.fixtures / probe.name
    kept = {file.stem: file.read_bytes() for file in folder.glob("*.bin")}
    if "table" not in kept:
        return ["table"]
    with tempfile.TemporaryDirectory() as work:
        project = Project.from_file(_built(probe, Path(work), target))
        ours = fixture_pieces(project, _zeros_of_the_table(kept["table"], project))
    return sorted(name for name in set(ours) | set(kept) if ours.get(name) != kept.get(name))


def _every_probe() -> list:
    """Returns (probe, target) for each probe of the sample."""
    return ([(probe, TJC_TARGET) for probe in tjc_release_sample.PROBES]
            + [(probe, tjc_series_target(series))
               for series, probes in tjc_release_sample.X_SERIES_PROBES.items()
               for probe in probes])


class TjcReleaseSampleTest(unittest.TestCase):

    def test_each_probe_gives_its_fixtures(self):
        for probe, target in _every_probe():
            with self.subTest(probe=probe.name):
                self.assertEqual(differing_pieces(probe, target), [])

    def test_a_changed_fixture_fails(self):
        # On a copy of one probe's fixtures, with one byte of its user code
        # changed, the comparison finds that piece. The real fixtures stay as
        # they are.
        probe = tjc_release_sample.PROBES[0]
        with tempfile.TemporaryDirectory() as name:
            copy = Path(name)
            shutil.copytree(FIXTURES / probe.fixtures / probe.name,
                            copy / probe.fixtures / probe.name)
            piece = copy / probe.fixtures / probe.name / "user-code.bin"
            data = bytearray(piece.read_bytes())
            data[-1] ^= 0xFF
            piece.write_bytes(bytes(data))
            self.assertEqual(differing_pieces(probe, TJC_TARGET, copy), ["user-code"])

    def test_every_series_has_its_probes(self):
        # 32 probes on T0, K0, T1, and X5. Each X series has the P probes,
        # except those of a type the series lacks: X2 lacks audio, and every X
        # series lacks video.
        self.assertEqual(len(tjc_release_sample.PROBES), 32)
        self.assertEqual({series: len(probes)
                          for series, probes in tjc_release_sample.X_SERIES_PROBES.items()},
                         {"X2": 9, "X3": 10, "X7": 10})


if __name__ == "__main__":
    unittest.main()
