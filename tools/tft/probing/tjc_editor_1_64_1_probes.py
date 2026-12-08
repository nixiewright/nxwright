"""The probes of the TJC Editor 1.64.1, on T0, K0, T1, and X5 (release_probes.py),
whose user code is kept as fixtures. Keep them with the TJC Editor 1.64.1, from
the folder unpacked from its archive, and an Editor name of its own, with the
Editor tool's Python (tools\\editor\\build\\venv\\Scripts\\python.exe), from
nxwright's folder:

  set NXWRIGHT_EDITOR=<the folder>\\USART HMI.exe
  set NXWRIGHT_EDITOR_NAME=agent-a-tjc-1641
  <the tool's Python> -m tools.tft.probe keep tjc_editor_1_64_1_probes --version 1.64.1
"""
from tools.tft.probing import tjc_editor_1_64_1_component_probes
from tools.tft.probing import release_probes

VERSION = (1, 64, 1)
PROBES = release_probes.program_probes(VERSION, tjc=True)
# The probes on TJC's X2, X3, and X7, which `probe keep --tjc-series` keeps.
# The TJC Editor 1.64.1 rejects an external picture and a gmov on X2, with
# an error saying the series does not support their type
# ("发现当前硬件系列不支持的控件"). 1.68.3 accepts them.
X_SERIES_PROBES = release_probes.tjc_series_probes(
    VERSION, tjc_editor_1_64_1_component_probes.PROBES, ("X2", "X3"),
    lacked_in_release={"X2": ("external-picture", "gmov")})
