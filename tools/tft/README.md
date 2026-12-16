# TFT compile probes

nxwright's compile matches one release of the Nextion Editor at a time, the one listed in `MATCHED_VERSIONS` (`nxwright/tft/firmware_versions.py`). The probes check that nxwright writes the same TFT files as that release. Each probe is a small project that the probe tool compiles with both the Nextion Editor and nxwright, then compares the two files.

Some probes also keep fixtures, so that nxwright's tests can make the same check without the Nextion Editor. These probes cut the Nextion Editor's file into pieces, such as one page's code, and save them in `tests/tft/fixtures/`. The tests then compare the compile's output with these pieces.

The probe tool is for contributors who have the Nextion Editor. It drives the Nextion Editor through the [Editor tool](../editor/README.md), so it needs Windows and the Editor tool's Python. To use it, set `NXWRIGHT_EDITOR_NAME` to a name for the [dedicated Editor](../editor/README.md) it will drive, then run every command from nxwright's folder with that Python. This command runs one module of probes:

```
tools\editor\build\venv\Scripts\python.exe -m tools.tft.probe run first_probes
```

Later commands on this page shorten that path to `python`.

Run `python -m tools.tft.probe --help` for the list of commands, and see the docstring of `tools/tft/probe.py` for what each one does. The tool writes what it builds, and the files it keeps, into `tools/tft/build/`.

## Moving to a new release of the Nextion Editor

The weekly release check (`tools/editor/latest_release.py`) reports each new release of the Nextion Editor, with its release notes. Run the probes against the new release to find where its TFT files differ from nxwright's. Once nxwright is fixed and every probe you ran matches, move nxwright to that release.

### Before you start

1. Download the new release's zip. Nextion serves it at a predictable address, such as `https://nextion.tech/download/nextion-setup-v1-68-2.zip`.
2. Unpack the zip into a new folder, and do not install the new release.
3. Set `NXWRIGHT_EDITOR` to the unpacked `Nextion Editor.exe`, and `NXWRIGHT_EDITOR_NAME` to a new name for its [dedicated Editor](../editor/README.md), such as `release-1691`. The probes will then drive the new release, and nxwright's compile will read its firmware from the new release's folder.
4. Copy the new release's `VideoBox/ffmpegmaker.exe` into a folder of its own as `ffmpeg.exe`, and put that folder first on the PATH. nxwright resamples the sounds of `resampled_sound_probes` with this ffmpeg, and a newer ffmpeg gives slightly different samples, so some of those probes would not match.

### Three ways to run the probes

- **The release sample.** On each series, the sample covers every command, system variable, colour, and component type, plus the layouts, the timers, and the resources (`tools/tft/probing/release_sample.py`). Against the Nextion Editor 1.68.2, its 43 probes took about 10 minutes.

  ```
  python -m tools.tft.probe run release_sample --again
  ```

- **The probes that keep fixtures**, about 700. Run them when the sample or the release notes point at many [areas](#areas).

  ```
  python -m tools.tft.probe run --fixtures
  ```

- **Every probe that compares with nxwright's compile**, about 4,000 from all the modules. Run them when a change could affect any part of a TFT file.

  ```
  python -m tools.tft.probe run --all
  ```

To run a single module, give its name in place of `release_sample`. `--again` also runs the probes that already matched.

Each run lists, by module, the probes that did not match and the probes that could not run.

- For a probe that did not match, the run keeps the new release's file as `tools/tft/build/kept/<probe>.tft`, if the release wrote one.
- A probe that compares files cannot run when the Nextion Editor rejects its project, or when the new release's folder lacks a firmware file that the probe's series needs.
- When a probe that keeps fixtures matches the new release, it writes its fixtures again, so that nxwright's tests compare with the new release's bytes.

### The Nextion Editor's bugs that nxwright matches

In strict Nextion syntax, nxwright tries to do what the Nextion Editor does, even where that is a bug. `tools/tft/probing/matched_editor_bugs.py` lists each of the known bugs nxwright replicates, with the probes that show it and the code that matches it. Run its probes against every new release:

```
python -m tools.tft.probe run matched_editor_bugs --again
```

If one of these probes no longer matches, the new release may have fixed its bug, and nxwright should stop matching it. The bug's entry in the list gives the code to change.

Some of these bugs make the Nextion Editor reject code that ought to compile, and nxwright's build rejects the same code. The probe of such a bug is a rejection probe (`tools/tft/probing/copied_rejections.py`), which matches while the Nextion Editor still rejects the code with the error that the probe expects.

When you make nxwright match a bug in the Nextion Editor, add the bug to `matched_editor_bugs.py`. If the bug makes the Nextion Editor reject code, add its probe to `copied_rejections.py`. Then run `python -m tools.nextion_bugs`, which writes the list into [NEXTION_BUGS.md](../../NEXTION_BUGS.md).

nxwright's simulator also matches some bugs in a screen's firmware, which have a list of their own, with checks that run on a real screen ([tools/screen/README.md](../screen/README.md#the-firmwares-bugs)).

### The steps

1. Read the release notes that the check printed. Find each area they mention, such as the timers or a component type, in the [list of areas](#areas).
2. Run the release sample and the probes of the [bugs that nxwright matches](#the-nextion-editors-bugs-that-nxwright-matches), then the probe modules of each area the notes mention. Pass `--again` to each run. When the release has no notes, or the notes mention no area, run only the sample and the bugs' probes.
3. If a probe does not match, run every probe module of its area too. File a bug for each probe that does not match or could not run, and fix the bugs.
4. Once the sample and every module you ran match the new release, put the new release in place of the old one in `nxwright/tft/firmware_versions.py`:
   - In `MATCHED_VERSIONS`, give the SHA-256 hash of each firmware file, read from the new release's zip.
   - In `INSTALLER_HASHES`, give the hash of the new release's installer. nxwright's firmware download runs only an installer whose hash is listed here. To get this hash, download the installer from the zip's address with `.exe` in place of `.zip`. Never run the installer yourself.
5. Move the rest of nxwright to the new release in the same change. See [tools/editor/RELEASES.md](../editor/RELEASES.md) for how.

After the move, the compile takes only the new release's firmware, and nxwright offers to download it to any user who does not have it.

## The TJC Editor

The probes can also run against the TJC Editor, to check nxwright's compile for TJC screens. Set `NXWRIGHT_EDITOR` to the TJC Editor's `USART HMI.exe`, and `NXWRIGHT_EDITOR_NAME` to a new name for its [dedicated Editor](../editor/README.md), then run the probes as above:

```
python -m tools.tft.probe run release_sample --again
```

A run against the TJC Editor starts from the base folders in `tools/tft/probes/tjc/`, which are for TJC models the same size as the Nextion base models: TJC4832T035 for the T series, TJC4832K035 for K, TJC4832T135 for F, and TJC8048X550 for P. TJC has no series like E, so the run leaves out the E-series probes. It leaves out the rejection probes too, because they look for the wording of the Nextion Editor's errors, which the TJC Editor writes in Chinese.

A run against the TJC Editor keeps its results apart from the Nextion Editor's. It writes fixtures only into the TJC Editor's folders, such as `tests/tft/fixtures/tjc-editor-1-68-3/`, which a run against the Nextion Editor never writes into. It also keeps its own list of matched probes, and puts the file of each probe that does not match in `tools/tft/build/kept-tjc/`.

To check TJC's series X2, X3, or X7, add `--tjc-series` with the series:

```
python -m tools.tft.probe run release_sample --again --tjc-series X2
```

The P probes then run on TJC8048X250 for X2, TJC8048X350 for X3, or TJC8048X750 for X7, all the same size as TJC8048X550, and the run leaves out the other probes. Each of these models has its own base folder, such as `tools/tft/probes/tjc-x2/`, and its own list of matched probes and kept files. A module of probes can also list its own probes for each series in `X_SERIES_PROBES`, and the run then uses those instead.

The module `tjc_release_sample` runs the release sample on the TJC Editor 1.68.3, the release nxwright is tested with, on every TJC series. Once nxwright's file for one of its probes matches the TJC Editor's, the run saves the pieces of nxwright's whole compile as the probe's fixtures, with zeros in place of the firmware. `tests/tft/test_tjc_release_sample.py` compiles each probe again and compares the result with those fixtures, so that a change to what nxwright writes for TJC screens fails a test. When nxwright moves to another release of the TJC Editor, move the sample to that release too. See step 5 of [tools/editor/RELEASES.md](../editor/RELEASES.md#5-run-the-tft-compile-probes) for how.

To keep fixtures from an older release of the TJC Editor, run `keep` on the release's module of probes, such as `tjc_editor_1_65_5_probes`. `keep` has the release compile each probe, and saves the pieces of its file as fixtures, without comparing them, in a folder for that release, such as `tests/tft/fixtures/tjc-editor-1-65-5/`:

```
python -m tools.tft.probe keep tjc_editor_1_65_5_probes --version 1.65.5
```

The module also lists probes for each of X2, X3, and X7 that the release has. Add `--tjc-series` to keep those on the series' model, in a folder of their own such as `tests/tft/fixtures/tjc-editor-1-65-5-x2/`.

The older releases come only as setup programs. To unpack one without installing it:

1. Run the setup program with `/extract:<folder>`. This writes an MSI file next to the setup program.
2. Run `msiexec /a <the MSI file> /qn TARGETDIR=<folder>`.

## Areas

An area is a subject that the probes cover. All the modules below are in `tools/tft/probing/`.

| Area | Probe modules |
| --- | --- |
| The whole compile, the layouts, and the headers | `compile_probes`, `first_probes`, `frame_probes`, `packaging_probes`, `page_probes`, `page_place_probes`, `entry_limit_probes`, `room_probes`, `text_room_probes` |
| Device settings, screen models, rotations, and encodings | `device_setting_probes`, `model_probes`, `rotation_probes`, `encoding_probes`, `text_character_probes` |
| Animations, videos, and sounds | `media_probes`, `resampled_sound_probes` |
| Statements, operands, and attributes in code | `statement_probes`, `command_operand_probes`, `hex_number_probes`, `indirect_probes`, `code_form_probes`, `text_assignment_probes`, `attribute_probes`, `other_attribute_probes`, `other_page_probes`, `key_probes` |
| Control statements and macros | `if_probes`, `while_probes`, `for_probes`, `goto_probes`, `condition_probes`, `text_condition_probes`, `macro_probes` |
| Commands | `release_command_probes`, `crc_command_probes`, `device_and_buffer_command_probes`, `drawing_probes`, `eeprom_and_gpio_probes`, `page_command_probes`, `pinyin_probes`, `screen_command_probes`, `serial_command_probes`, `text_command_probes`, `undocumented_command_probes`, `waveform_command_probes` |
| Timers | `timer_probes` |
| A component type | its own module, such as `text_probes` or `gmov_probes`. The text, the number, and the button also have others, such as `text_border_and_picture_probes`. |
| Attributes that every component has, and components that overlap | `shared_attribute_probes`, `overlap_probes` |
| One series alone | `k_probes`, `p_probes`, `e_probes`, or `f_probes` |

The area modules probe the T series, because nxwright's compile was built for it first. The series come in two families: T with K and F, and P with E. nxwright writes a project's code for K and F almost the same way as for T, and for E almost the same way as for P. The K, F, and P modules each run T's probes on their own series and add probes of their own, and the E module runs P's probes on E. Run a series' module when a change concerns that series.
