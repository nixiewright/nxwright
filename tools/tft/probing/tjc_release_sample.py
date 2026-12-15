"""The release sample (release_sample.py), run on the TJC Editor 1.68.3, the
release of the TJC Editor that nxwright is tested with. Its probes are:
  - the sample's probes of T, K, F, and P, on T0, K0, T1, and X5. TJC has
    no series like E, so the probes of E are left out.
  - the sample's P probes on the model of each of X2, X3, and X7, without
    the probes of a type that the series lacks (ScreenModel.types_lacked).

Each probe keeps the pieces of nxwright's whole compile as its fixtures,
with zeros in place of the firmware (compile_probes.whole_compile_kept).
The pieces are the section's table, the user code, the file's checksum, and
the headers, the parts in which the files of the two brands differ. A run
against the TJC Editor writes these fixtures once nxwright's file matches
the TJC Editor's byte for byte. tests/tft/test_tjc_release_sample.py
compiles each probe again and compares the pieces with the fixtures. Any
change to what nxwright writes for TJC screens then fails a test, even one
made for a new release of the Nextion Editor.

Run the module from nxwright's folder with the Python in
tools\\editor\\build\\venv\\Scripts\\python.exe, once without --tjc-series and
once with each of X2, X3, and X7. NXWRIGHT_EDITOR must point to the
installed TJC Editor, and NXWRIGHT_EDITOR_NAME must be a name of its own:

  set NXWRIGHT_EDITOR=C:\\Program Files (x86)\\TJC Editor\\USART HMI.exe
  set NXWRIGHT_EDITOR_NAME=agent-a-tjc-1683
  <that Python> -m tools.tft.probe run tjc_release_sample --again
  <that Python> -m tools.tft.probe run tjc_release_sample --again --tjc-series X2

The module's name does not end in "_probes", because the code that reads
every probe module would then run these probes a second time. It does not
start with "tjc_editor_" either, because that prefix marks the modules of
older releases (tests/tft/test_tjc_older_releases.py).
"""
from dataclasses import replace

from nxwright.project.screen_models import model_named
from tools.tft.probing import p_probes, release_sample
from tools.tft.probing.compile_probes import whole_compile_kept
from tools.tft.probing.probe_runner import TJC_SERIES_MODELS, Probe
from tools.tft.probing.release_probes import fixtures_of, of_a_type_in

VERSION = (1, 68, 3)
# The two P probes of the sample that cannot run unchanged on the X series.
# The probe of every type with a place gets only the types that the series
# has. The probe of each kind of media is left out, because each of its
# media types is missing from at least one X series.
_EVERY_PLACED_TYPE = "p-place-every-type-at-the-entries-highest"
_EACH_MEDIA = "p-media-of-each"


def _on_tjc(probe: Probe, fixtures: str, change=None) -> Probe:
    """Returns a copy of `probe`, one of the sample's probes, for the TJC
    Editor VERSION. The copy keeps the pieces of the whole compile in the
    folder `fixtures`, and its name is the folder's name followed by the
    probe's. If `change` is given, it replaces the probe's change."""
    return replace(probe, name="%s-%s" % (fixtures, probe.name), fixtures=fixtures,
                   kept=whole_compile_kept, change=probe.change if change is None else change)


def _on_series(series: str) -> list:
    """Returns the sample's P probes on `series`, a key of TJC_SERIES_MODELS
    such as "X2", without those of a type the series lacks."""
    lacked = model_named(TJC_SERIES_MODELS[series]).types_lacked
    fixtures = fixtures_of(VERSION, tjc=True, tjc_series=series)
    found = []
    for probe in release_sample.PROBES:
        if probe.base != "P" or probe.name == _EACH_MEDIA:
            continue
        if probe.name == _EVERY_PLACED_TYPE:
            found.append(_on_tjc(probe, fixtures,
                                 p_probes.every_type_at_the_entries_highest(lacked)))
        elif not of_a_type_in(probe.name, lacked):
            found.append(_on_tjc(probe, fixtures))
    return found


PROBES = [_on_tjc(probe, fixtures_of(VERSION, tjc=True)) for probe in release_sample.PROBES
          if probe.base != "E"]
# The probes on TJC's X2, X3, and X7, which `probe run --tjc-series` checks.
X_SERIES_PROBES = {series: _on_series(series) for series in TJC_SERIES_MODELS}
