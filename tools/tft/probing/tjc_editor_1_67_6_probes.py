"""The probes of the TJC Editor 1.67.6, on T0, K0, T1, and X5 (release_probes.py),
whose user code is kept as fixtures. Keep them with the TJC Editor 1.67.6, from
the folder unpacked from its archive, and an Editor name of its own, with the
Editor tool's Python (tools\\editor\\build\\venv\\Scripts\\python.exe), from
nxwright's folder:

  set NXWRIGHT_EDITOR=<the folder>\\USART HMI.exe
  set NXWRIGHT_EDITOR_NAME=agent-a-tjc-1676
  <the tool's Python> -m tools.tft.probe keep tjc_editor_1_67_6_probes --version 1.67.6
"""
from tools.tft.probing import older_editor_probes
from tools.tft.probing import release_probes

VERSION = (1, 67, 6)
PROBES = release_probes.program_probes(VERSION, tjc=True)
# The probes on TJC's X2, X3, and X7, which `probe keep --tjc-series` keeps.
X_SERIES_PROBES = release_probes.tjc_series_probes(
    VERSION, release_probes.tjc_probes_like(VERSION, older_editor_probes.PROBES, (1, 63, 3)),
    ("X2", "X3", "X7"))
