"""The probes of the TJC Editor 1.60.2 that compile components, pictures,
and fonts (release_probes.py), whose user code is kept as fixtures. They keep:
  - the same projects as the probes of the Nextion Editor 1.60.1
    (editor_1_60_1_probes.py, editor_1_60_1_p_probes.py), except the probe
    of program.s, which tjc_editor_1_60_2_probes keeps;
  - on each of T0, K0, T1, and X5, a project of forty pictures and eight
    fonts.

Keep them with the TJC Editor 1.60.2, from the folder unpacked from its
installer, and an Editor name of its own, with the Editor tool's Python
(tools\\editor\\build\\venv\\Scripts\\python.exe), from nxwright's folder:

  set NXWRIGHT_EDITOR=<the folder>\\USART HMI.exe
  set NXWRIGHT_EDITOR_NAME=agent-a-tjc-1602
  <the tool's Python> -m tools.tft.probe keep tjc_editor_1_60_2_component_probes --version 1.60.2
"""
from tools.tft.probing import editor_1_60_1_p_probes, editor_1_60_1_probes, release_probes

VERSION = (1, 60, 2)
_NEXTION = [probe for probe in editor_1_60_1_probes.PROBES + editor_1_60_1_p_probes.PROBES
            if not probe.name.endswith("-program")]
PROBES = (release_probes.tjc_probes_like(VERSION, _NEXTION, editor_1_60_1_probes.VERSION)
          + release_probes.tjc_pictures_and_fonts_probes(VERSION))
