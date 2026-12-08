"""The probes of the TJC Editor 1.63.1, on T0, K0, T1, and X5 (release_probes.py),
whose user code is kept as fixtures. Keep them with the TJC Editor 1.63.1, from
the folder unpacked from its installer, and an Editor name of its own, with the
Editor tool's Python (tools\\editor\\build\\venv\\Scripts\\python.exe), from
nxwright's folder:

  set NXWRIGHT_EDITOR=<the folder>\\USART HMI.exe
  set NXWRIGHT_EDITOR_NAME=agent-a-tjc-1631
  <the tool's Python> -m tools.tft.probe keep tjc_editor_1_63_1_probes --version 1.63.1
"""
from tools.tft.probing import older_editor_probes, release_probes

VERSION = (1, 63, 1)
PROBES = release_probes.program_probes(VERSION, tjc=True)
# The probes on TJC's X2, X3, and X7, which `probe keep --tjc-series` keeps.
# On X3, it also keeps the P projects of the Nextion Editor 1.63.3's
# component probes (older_editor_probes.py), because the TJC Editor 1.63.1 is
# the first release probed whose X3 has the GPIO pins' system variables.
X_SERIES_PROBES = release_probes.tjc_series_probes(
    VERSION, release_probes.tjc_probes_like(VERSION, older_editor_probes.PROBES, (1, 63, 3)),
    ("X3",))
