"""The probes of the TJC Editor 1.64.1 that compile components, pictures,
and fonts (release_probes.py), whose user code is kept as fixtures. They keep:
  - the same projects as the probes of the Nextion Editor 1.63.3
    (older_editor_probes.py);
  - on each of T0, K0, T1, and X5, a project of forty pictures and eight
    fonts.

Of the TJC Editor releases with probes, 1.64.1 is the oldest that lays out
its files the same way as the Nextion Editor 1.63.3.

Keep them with the TJC Editor 1.64.1, from the folder unpacked from its
zip, and an Editor name of its own, with the Editor tool's Python
(tools\\editor\\build\\venv\\Scripts\\python.exe), from nxwright's folder:

  set NXWRIGHT_EDITOR=<the folder>\\USART HMI.exe
  set NXWRIGHT_EDITOR_NAME=agent-a-tjc-1641
  <the tool's Python> -m tools.tft.probe keep tjc_editor_1_64_1_component_probes --version 1.64.1
"""
from tools.tft.probing import older_editor_probes, release_probes

VERSION = (1, 64, 1)
PROBES = (release_probes.tjc_probes_like(VERSION, older_editor_probes.PROBES, (1, 63, 3))
          + release_probes.tjc_pictures_and_fonts_probes(VERSION))
