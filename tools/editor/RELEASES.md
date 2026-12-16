# Moving nxwright to a new release of the Nextion Editor or the TJC Editor

Follow these steps to check nxwright against a new release of the Nextion Editor or the TJC Editor, and then to make it the release nxwright is tested with. Move nxwright to each editor's new release on its own, when that release comes out. See [the Editor tool's README](README.md#new-editor-releases) for what each script does.

## 1. The check finds a new release

Every Monday, a GitHub workflow runs `tools/editor/latest_release.py` to look for a new release of the Nextion Editor or the TJC Editor. It fails when Nextion or TJC offers a version other than the one in `tools/editor/tested_editor.toml`, and the run's log then shows the version offered and its release notes.

Read the release notes to see what changed, and look for those changes first in the reports of step 3.

## 2. Download the two releases

You need the new release and the release nxwright is tested with, each unpacked into a folder of its own without being installed, so that the copy you have installed does not change.

- **The Nextion Editor:** Nextion serves the zip of each release at the address of the release's installer, with `.zip` in place of `.exe`. For 1.68.2, that is `https://nextion.tech/download/nextion-setup-v1-68-2.zip`. The program in the unpacked folder is `Nextion Editor.exe` in the zips of 1.68.1 and 1.68.2, and `NextionEditor.exe` in older ones.
- **The TJC Editor:** TJC serves each release as a setup program. The one for 1.68.3 was at `http://filedown.tjc1688.com/USARTHMI/USARTHMIsetup_1.68.3.exe`. Unpack each setup program without installing it, with the two commands at the end of [The TJC Editor](../tft/README.md#the-tjc-editor) in the TFT compile probes' README. The program in the unpacked folder is `USART HMI.exe`.

Step 3 needs the path of the program in each folder.

## 3. Run the comparisons

Four comparisons show what the new release changes. Run them with nxwright's own Python, from nxwright's folder, with `--old` for the release nxwright is tested with and `--new` for the new release:

```
python tools/editor/release_pass.py round-trip --old <old program> --new <new program> <output folder>
python tools/editor/release_pass.py catalog --old <old program> --new <new program> <output folder>
python tools/editor/release_pass.py models --old <old program> --new <new program> <output folder>
python tools/editor/release_pass.py files --old <old folder> --new <new folder> <report.md>
```

The round trip, catalog, and models comparisons start their own copies of the Nextion Editor or the TJC Editor, and leave yours alone. Each copy comes to the front while it runs, so do not use the computer until the comparison ends. Do not minimize those copies either, because the Editor tool cannot drive a minimized one. The catalog comparison takes about two hours for each release, so plan ahead for it.

Each comparison writes a `report.md`, which lists these findings about the new release:

- **The round trip:** what only the new release changes when it opens, compiles, and saves the projects nxwright builds.
- **The catalogs:** component types and attributes added or removed, and hints, lists of choices, and name colours that changed.
- **The screen models:** models that nxwright's table of screen models lacks, models the new release lacks, and models the new release lists at another size.
- **The files:** the files that changed in the new release. A change to `model0.sa` or `model1.sa` suggests that the screen models changed.

If the catalogs report lists skipped variants, run the catalog comparison again, into a new output folder.

If the screen models report gives an error instead, the comparison could not read the device settings of one of the releases. Open that release's device settings by hand, with the Device button on its toolbar, and compare each series' models with nxwright's table.

## 4. Deal with each finding

Each fix from here on must leave what nxwright writes for the other editor unchanged. When the new release writes something differently from the release before it, make nxwright's change depend on the version:

- If the Nextion Editor and the TJC Editor both make the change, make it depend on the version of the Nextion Editor whose rules the TFT file follows. `firmware_versions.nextion_rules_of` gives that version for a file from either editor.
- If only one of them makes the change, make it depend on the brand and its version. `numbers.model_lacked_operands` does this for TJC's X3.

Run the whole test suite before you change anything, and again once the move is done. `tests/tft/test_tjc_release_sample.py` fails when nxwright's compile for TJC screens changes, and the tests that use the Nextion Editor's fixtures fail when nxwright's compile for Nextion screens changes.

Then deal with each finding:

- **A new attribute or component type:** open an issue so that nxwright can support it later. Until then, a project that uses it still comes back unchanged after extract and build, because extract keeps an unknown attribute as its stored bytes and a component of an unknown type exactly as it is.
- **A new screen model:** save a project for that model in the new release, and add the project's manifest to `tests/fixtures/manifests/`. Then add the model to the table in `nxwright/project/screen_models.py`. Take its device ID and stamp number from the saved project, and its diagonal, flash, RAM, and frequency from the model's tile in the device settings. For a TJC model, also give the entry its TJC series, such as X5. If nxwright does not know that series yet, add the series to `_TJC_SERIES`, and also to `_TJC_SERIES_CODES` if the saved project gives the series a code of its own.
- **Any other finding:** fix nxwright, with a test that fails before the fix.

## 5. Run the TFT compile probes

Whatever the comparisons found, run the TFT compile probes against the new release, and fix the compile wherever nxwright's TFT files differ from the new release's:

- **The Nextion Editor:** follow [the steps](../tft/README.md#the-steps) of the TFT compile probes' README.
- **The TJC Editor:**
  1. Change `VERSION` in `tools/tft/probing/tjc_release_sample.py` to the new release, so that the sample saves its fixtures in the new release's folders.
  2. Remove the sample's fixtures of the old release. They are the folders in `tests/tft/fixtures/tjc-editor-<old version>*/`, apart from those whose names end in `-program`. The `-program` folders contain the old release's own probes, which the next paragraph keeps.
  3. Run `tjc_release_sample` against the new release, once without `--tjc-series` and once with each of X2, X3, and X7. See [The TJC Editor](../tft/README.md#the-tjc-editor) for how.

Keep the probes of the release nxwright is tested with, so that nxwright's decompile of that release's TFT files stays tested once nxwright has moved. Add a module of that release's probes to `tools/tft/probing/`, such as `editor_1_68_1_probes.py` for the Nextion Editor or `tjc_editor_1_68_2_probes.py` for the TJC Editor. Then run `keep` on the module with that release. For the TJC Editor, run `keep` once without `--tjc-series` and once with each of X2, X3, and X7. A test checks that every release in `TJC_RELEASES_PROBED`, apart from the newest, has such a module.

## 6. Check the firmware's bugs on a screen

nxwright's simulator matches some bugs in the screen's firmware, and the new release's firmware may have fixed one of them. If you have a screen of the Intelligent series, have the new release compile the screen probes' project, upload its TFT file, and run the probe of the firmware's bugs. See [the screen probes' README](../screen/README.md#with-a-new-release-of-the-nextion-editor) for how. If the screen no longer shows a bug, make nxwright's simulator stop matching it.

For the TJC Editor, skip this step, and say so in the change that moves nxwright. The probe's checks expect what a Nextion screen answered, and have never been run on a TJC screen.

## 7. Move to the new release

To move nxwright to the new release:

- Change the version nxwright is tested with in `tools/editor/tested_editor.toml`, in `version` for the Nextion Editor or `tjc_version` for the TJC Editor. Then change it in nxwright's README, the Editor tool's README, `docs/screens.md`, and `docs/commands.md`. In these documents, the TJC Editor's version comes right after the words "TJC Editor". A test checks that they all agree.
- In `nxwright/project/screen_models.py`, change `current_version` of `NEXTION` or of `TJC` to the second and third numbers of the new version.
- In `tests/test_unknown_content.py`, add the new release, and any earlier release that is missing, to `RELEASE_FORMS` for the Nextion Editor or `TJC_RELEASE_FORMS` for the TJC Editor.
- Put the new release's firmware in `nxwright/tft/firmware_versions.py`:
  - **The Nextion Editor:** the firmware and installer hashes. See step 4 of [the TFT compile probes' steps](../tft/README.md#the-steps) for how.
  - **The TJC Editor:** the firmware hashes in `TJC_VERSIONS`, read from the new release's files. nxwright never downloads TJC's firmware, so there is no installer hash. Add the new release to `TJC_RELEASES_PROBED` too. If the probes show that the new release already writes some files the way a later release of the Nextion Editor does, add an entry to `_TJC_AHEAD` with the release of the Nextion Editor that those files follow.
- Have the change reviewed, then publish it.

You can install the new release whenever you like. Until you do, the Editor tool keeps driving the copy you have installed, unless `NXWRIGHT_EDITOR` is set to the path of another program.
