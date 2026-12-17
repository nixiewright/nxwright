# Changelog

The toolchain and the VS Code extension have [separate version numbers](CONTRIBUTING.md#versions), so each has its own list here. To see which version of the toolchain you have, run `nxwright --version`.

## Toolchain

### [0.6.33] - 2026-12-17

- A test can now use `AppSimulation.fill_waveform` to fill a waveform's channel with a list of points in one call.

### [0.6.32] - 2026-12-16

- On Basic, Enhanced, Discovery, and TJC's T0, K0, and T1 screens, the simulator no longer erases what was painted around a component drawn again.
- The simulator now brings the page's background back where `vis` hides a component.

### [0.6.31] - 2026-12-15

- `nxwright upload` no longer warns that uploading to a TJC screen is experimental, because it has now been tested on a real TJC3224T022.
- `nxwright rescue` still warns that a rescue file for a TJC screen is experimental, and now says why: no rescue file has been tested on a real TJC screen yet.

### [0.6.30] - 2026-12-15

- A new source folder for a Nextion Basic, Enhanced, or Discovery screen now gives a gauge a `sta` of 1, the Nextion Editor's default on those screens. A gauge that left `sta` out used to fail the check and the build. An existing folder keeps its old `defaults.toml`, so a gauge written there by hand still needs `sta = 1` in its page file.

### [0.6.29] - 2026-12-15

- With the new argument `left_out`, `AppSimulation.compare_screen` can now leave out parts of the screen, such as a clock.

### [0.6.28] - 2026-12-15

- A test can now call `AppSimulation.compare_screen` to compare the screen with a golden picture, a PNG of the screen saved earlier.
- `nxwright test --update-goldens` writes the golden pictures that the tests compare the screen with.

### [0.6.27] - 2026-12-15

- The build now stops with an error on `p[n].b[i]` as a command's component in a page's code, as in `vis p[0].b[1],0`. Such a line used to build, and the Nextion Editor then could not compile it.
- The simulator now answers 0x02 (invalid component ID) when a command such as `vis p[0].b[1],0` is sent over the serial line, and leaves the page unchanged. It used to answer 0x1A (invalid variable).

### [0.6.26] - 2026-12-15

- The simulator and the test runner can now run `vis`, `tsw`, `click`, `ref`, and `move` on a component given as `b[i]`, as in `vis b[sys0],0`. They used to stop with an error saying that `b[i]` had no value.

### [0.6.25] - 2026-12-08

- `nxwright decompile` now gives the right names to the system variables in X3 files made by the TJC Editor 1.63. It used to misname the system variables of the GPIO pins and PWM outputs, such as `pio0` and `pwmf`, and every system variable numbered after them, such as `baud`.
- `nxwright decompile` no longer writes a file stream's `init` line into its page's load event in files of TJC's X series made by the TJC Editor 1.65.5 to 1.66.0. The TJC Editor and nxwright both add that line themselves when they compile the project.

### [0.6.24] - 2026-12-08

- `nxwright write` can now add a picture to an X3 project saved by the TJC Editor 1.60.2, which stores the project's pictures as JPEG pictures. It used to stop with an error saying that a picture block did not match its picture in any screen rotation. The new picture is stored in the format of the project's screen model.

### [0.6.23] - 2026-12-07

- `nxwright tft-read`, `tft-listing`, `tft-compare`, and `decompile` now read files of the TJC series X2, X3, and X7 made by older releases of the TJC Editor: from 1.60.2 on for X3, from 1.64.1 on for X2, and from 1.66.1 on for X7. They used to read only the files of 1.68.3. `nxwright decompile` also decodes their pictures and animation frames.

### [0.6.22] - 2026-12-07

- If a source folder has a component marked `undecoded = true`, the simulator and the folder's tests now fail with the same error as the build. If code called one of the component's methods, they used to fail on that code instead, with an error that said the method could not be called.

### [0.6.21] - 2026-12-07

- For a TJC screen, `nxwright new`, `extract`, and `decompile` now write the TJC Editor's component defaults into the new source folder wherever they differ from the Nextion Editor's. A QR code's text defaults to `http://tjc1688.com`, and a gauge's `sta` defaults to 1 on T0, K0, and T1, so a gauge that leaves out `sta` no longer fails the check on those series. An existing folder keeps its `defaults.toml`, even when `nxwright device` moves it to another screen.

### [0.6.20] - 2026-12-07

- `nxwright decompile` now decompiles a file of the P or E series that has components of a type nxwright does not know, where it used to fail on the whole file. It keeps each such component in its page file, marked `undecoded = true`, and warns about it. The build, `nxwright check`, and `nxwright device --brand` fail on the folder until you remove or replace those components.

### [0.6.19] - 2026-12-07

- Projects saved by the TJC Editor 1.60.2 to 1.68.2 now have the same basic support as those of older releases of the Nextion Editor. `nxwright extract` no longer warns that their version bytes may be lost, or about the page headers that the TJC Editor 1.68.1 and 1.68.2 write.
- `nxwright tft-read`, `tft-listing`, and `tft-compare` now read TFT files made by a TJC Editor later than 1.68.3. `nxwright decompile` still fails on these files, because a later version may number its commands differently.

### [0.6.18] - 2026-12-07

- `nxwright tft-read`, `tft-listing`, `tft-compare`, and `decompile` now read the TFT files of the TJC Editor from 1.60.2 to 1.68.3, where they used to read only those of 1.68.3. For the TJC series X2, X3, and X7, they still read only the files of 1.68.3.

### [0.6.17] - 2026-12-07

- After an invalid answer at a prompt, nxwright now says which question the answer was for, as in `Invalid answer to "Upload?": maybe. Valid answers: y, n`. `nxwright new` says which setting instead, as in `Invalid rotation: 45. Valid values: 0, 90, 180, 270`. The message used to be only `Not one of the choices:`, followed by the valid answers.

### [0.6.16] - 2026-12-07

- The language server has two new requests. `nxwright/brandSwitch` lists the other brand's screens that a project can switch to, and `nxwright/devicePreview` lists the errors a change of screen would cause, without changing anything. The VS Code extension's new command Switch to a screen of the other brand uses them.

### [0.6.15] - 2026-12-07

- `nxwright device --brand TJC` moves your project to a TJC screen of the same size, and `--brand Nextion` moves it back. If several screens fit, it asks which one to use.

### [0.6.14] - 2026-12-07

- The build and `nxwright check` now count each page's memory on TJC screens too, and fail a page that takes more memory than its TJC model lists. They used to warn that the memory of a TJC screen was not checked.

### [0.6.13] - 2026-12-07

- `nxwright rescue` now writes rescue files for TJC screens. It warns that these files are experimental, because nxwright has not been tested with a real TJC screen yet.

### [0.6.12] - 2026-12-07

- `nxwright compile` no longer warns that compiling for the TJC series X2, X3, and X7 is experimental. In tests of every command, system variable, and colour, and of each component type on its own, nxwright's TFT files for these series were the same as those of the TJC Editor 1.68.3. That does not cover the video and audio components that the TJC Editor will not compile for these series.

### [0.6.11] - 2026-12-07

- A video component now fails the build, `nxwright check`, and the checks of `nxwright device` on the TJC series X2, X3, and X7, and so does an audio component on X2. The TJC Editor will not compile them for those series. `nxwright compile` also fails on them in a project file.

### [0.6.10] - 2026-12-07

- `nxwright compile` now compiles for the TJC series X2, X3, and X7, and warns that this is experimental.
- `nxwright tft-read`, `tft-listing`, `tft-compare`, and `decompile` now read the TFT files of the TJC series X2, X3, and X7.
- `nxwright tft-read` now says which editor made a TFT file, and gives the TJC name of its series, such as `X2 (P)`. It used to say that the Nextion Editor made every file.

### [0.6.9] - 2026-12-07

- `nxwright compile` no longer warns that compiling for TJC screens is experimental. nxwright's TFT files were the same as those of the TJC Editor 1.68.3 in tests of every command, system variable, colour, and component type of the series T0, K0, T1, and X5.

### [0.6.8] - 2026-12-07

- `nxwright decompile` and `tft-listing` now read the TFT files of the TJC Editor 1.68.3, for the series T0, K0, T1, and X5.

### [0.6.7] - 2026-12-07

- nxwright now extracts and builds projects for all 80 TJC screens that the TJC Editor 1.68.3 lists. It still compiles only for the series T0, K0, T1, and X5.

### [0.6.6] - 2026-12-07

- `nxwright compile` now compiles for TJC screens of the series T0, K0, T1, and X5, as an experiment, with the TJC Editor's firmware.
- `nxwright tft-read` and `tft-compare` now read the TFT files of the TJC Editor 1.68.3.
- `nxwright upload` now warns that uploading to a TJC screen is experimental.

### [0.6.5] - 2026-12-07

- nxwright now extracts and builds projects for six TJC screens, such as the TJC3224T024.
- `nxwright device` now moves a source folder between a Nextion screen and a TJC screen.
- `nxwright compile` refuses TJC screens for now, before it looks for firmware.

### [0.6.4] - 2026-12-07

- A test can now run the whole app with `AppSimulation`: touch it, let its time pass, and run the MCU emulator beside it.
- An error in the app's code now gives its file, line, and event, in a test and in the simulator that agents drive.
- The new command `nxwright simulate` runs your app for a test written in any language. The test drives the app with JSON messages.
- A new C++ test library, `nxwright_testing.h`, lets a firmware's tests drive the whole app, with the firmware's code on the screen's serial line.
- `nxwright simulate --real-time` and `AppSimulation(real_time=True)` run the app on your computer's clock without VS Code. An MCU emulator, or a firmware compiled for a PC, can then connect to the screen's serial line over TCP.
- When a simulation closes the serial line, the error of the Python and C++ MCU libraries now mentions that `nxwright simulate` may have printed an error of the app's code in its terminal.
- The new command `nxwright generate` writes the ID of each page and component, as a C++ header or as JSON, for your MCU's code.
- A new C++ library, and `nxwright.mcu` in Python, can set and read a component's attributes through its IDs, and decode the screen's messages.
- A firmware compiled for a PC can now connect to the simulator, with the C++ library's `SimulatorLine`.
- A page or a component can now have an `mcu_name`, a name for MCU code, and `app.toml` can have an `mcu_namespace`, a name for the whole app.
- `nxwright check`, `build`, and `compile` now warn about a name for MCU code that is not valid, or that is used twice.

### [0.6.3] - 2026-12-06

- Errors in a source folder now start with their file and line, as `app/pages/home.nx:12:`.
- More error messages have been reworded as part of the codebase wide audit.

### [0.6.2] - 2026-12-06

- A page file can now include components from a `.components.toml` file, so that pages can share them.
- Errors now give a component's name, not its ID, since a shared component's ID differs between pages.

### [0.6.1] - 2026-12-06

- Consistent with a real screen, the simulator now sends the success code of a typed instruction that changes page, when `bkcmd` is 1 or 3.

### [0.6.0] - 2026-11-25

- nxlang now reports an error for a name after `b[]` that no component type has, as in `b[1].foo`.
- nxlang now reports an error for `b[1].hig` when the component of ID 1 has no `hig` attribute.
- nxlang now reports an error when a command cannot store its result, as in `strlen t0.txt,5`.
- `nxwright compile` now compiles code that reads a component's `drag`, `effect`, `first`, or `time`.
- `nxwright check` now warns about nxlang code that reads an attribute the screen does not have.
- nxlang now reports an error for `b[1].id=5`, a write through `b[]` that the screen rejects.
- The build now fails on a `for` whose first or last part sets an attribute that code cannot change.
- nxlang now reports an error for an ID or a page number that does not exist, as in `b[200].val=5`.
- nxlang now reports an error for `b[1].aph` and for `b[1].key` when the screen's series has no such attribute.
- `nxwright compile` now compiles code that reads a component's `key`, or a page's `aph` or `drag`.

### [0.5.6] - 2026-11-23

- `nxwright compile` now compiles a `for` with a method call in its first part.
- The simulator now drops what follows a method call in the first part of a `for`, matching physical screens.

### [0.5.5] - 2026-11-23

- nxlang now accepts a method call as a value, as in `n0.val = fs0.open(t0.txt)`.
- In nxlang, a `for` can have a method call in its first or last part, and the call runs (unlike strict nextion syntax, which silently drops the call)

### [0.5.4] - 2026-11-23

- The simulator and the tests now run a method call used as a value, as in `sys0=fs0.open(t0.txt)`.
- A method without parentheses, such as `fs0.close`, now does nothing in the simulator and tests.

### [0.5.3] - 2026-11-23

- `nxwright compile` now compiles code that reads or sets a hotspot's `aph`.

### [0.5.2] - 2026-11-23

- The build and `nxwright compile` now report an error for invalid method calls, such as `n0.val()`.
- The build now reports an error for a line that is only an attribute, such as `n0.val`.

### [0.5.1] - 2026-11-23

- A method call can now be used as a value, as in `sys0=fs0.open(t0.txt)`.
- `nxwright compile` now compiles code that uses `aph`, and a method alone on a line, such as `fs0.close`.

### [0.5.0] - 2026-11-15

- A number of error messages have been reworded as part of a codebase wide audit.

### [0.4.9] - 2026-11-15

- A data record whose file is missing now creates or finds it when next drawn, matching physical screens.

### [0.4.8] - 2026-11-14

- `redir` now renames a folder on an SD card that is simulated in memory.

### [0.4.7] - 2026-11-14

- `refile` now renames a file on an SD card that is simulated in memory.

### [0.4.6] - 2026-11-14

- The simulator now draws nothing for a file of 32 bytes or fewer that is not a picture, matching physical screens.

### [0.4.5] - 2026-11-14

- The simulator now sends 0x06 each time it draws an external picture whose file is missing.

### [0.4.4] - 2026-11-14

- `nxwright compile` now compiles a gmov saved by Nextion Editor 1.60.1.

### [0.4.3] - 2026-11-14

- `nxwright compile` no longer fails on a component that lacks an attribute, and uses its default.

### [0.4.2] - 2026-11-13

- `nxwright extract` no longer warns about a project saved by Nextion Editor 1.60.1 to 1.68.1.
- `nxwright report` now gives the Nextion Editor version that the project file records.
- `nxwright report` now lists the blocks that differ once the project is extracted and built again.

### [0.4.1] - 2026-11-12

- In the simulator, an external picture no longer shows a PNG, or a JPEG on the Edge series.
- An external picture now draws the screen's error marker, or nothing, for a file it does not show.

### [0.4.0] - 2026-11-12

- The simulator now takes a `twfile`'s file in packets, like a real screen, and drops raw bytes.

### [0.3.21] - 2026-11-12

- File commands and a file stream's `open` are now ignored on a file that a video or a sound plays.

### [0.3.20] - 2026-11-12

- nxlang now accepts `? :` in the arguments a command only reads, as in `vis b0,x ? 1 : 0`.

### [0.3.19] - 2026-11-12

- The simulator now shows a video's frames when its file is in `ram/` or on an SD card with no folder.

### [0.3.18] - 2026-11-12

- An external picture now shows a picture file in `ram/`, or on an SD card that has no folder.
- An external picture whose file is missing now answers 0x06.
- The simulator's log now shows when an external picture's file is missing, or is not a picture.

### [0.3.17] - 2026-11-11

- A data record whose file is missing on an SD card now shows "File Lost:" and the file's path.
- `rdfile`, `delfile`, `refile`, and `newfile` are now ignored on a file a data record keeps open.
- A file stream no longer opens a file that a data record keeps open.

### [0.3.16] - 2026-11-11

- `sd0/` and `sd1/` must now be in lower case, matching the behavior of screens.
- A data record now creates its data file in `ram/` only if the file fits there.
- A data record with no file in `ram/` now shows "File Lost:" and the file's path.
- Setting a data record's `path` now creates a missing data file at once, if `mode` is 1.

### [0.3.15] - 2026-11-11

- `newfile`, `delfile`, `refile`, `newdir`, and `deldir` now need a path on an SD card or in `ram/`.
- The simulator's log now gives the reason when a file command is ignored in `ram/`.

### [0.3.14] - 2026-11-11

- Added `nxwright.testing.run_with_emulator`, for a test to run an app with its MCU emulator.

### [0.3.13] - 2026-11-11

- Files in `ram/` now need `memory_file_storage_size` in `app.toml`, in the simulator and in tests.
- `twfile` can now write a file in `ram/`.

### [0.3.12] - 2026-11-10

- With the Emulator port, the app now waits for the MCU emulator to connect before it starts.
- Added `wait` to the `[mcu]` table of `app.toml`, to set how long the app waits.

### [0.3.11] - 2026-11-10

- A misspelled component or page name now gets a "Did you mean" hint and a quick fix.

### [0.3.10] - 2026-11-10

- File paths in simulator startup errors are now clickable.

### [0.3.9] - 2026-11-10

- Faster language server updates.

### [0.3.8] - 2026-11-10

- Added an MCU emulator for the thermostat demo.

### [0.3.7] - 2026-11-10

- The simulator can now listen for a connection from a project's MCU emulator.

### [0.3.6] - 2026-11-10

- Faster language server updates.

### [0.3.5] - 2026-11-10

- Added MCU emulators: Python programs that emulate the microcontroller for the screen.
- Added `nxwright new-emulator`, which writes a first MCU emulator for a project.
- Added the `nxwright.mcu` library, for an MCU emulator to read and write the screen's serial line.
- `app.toml` can now have an `[mcu]` table, with the path of the project's MCU emulator.

### [0.3.4] - 2026-11-10

- The simulator's serial line can now connect to a program that listens on a TCP port.

### [0.3.3] - 2026-11-10

- Added conditions to the simulator's value generators, which send instructions when the value crosses a level.

### [0.3.2] - 2026-11-10

- Fixed setting the initial value of an `int` from a constant.
- The build now reports an error for an `int` whose initial value is not a number.
- The build now reports an error for a malformed `int` line, such as `int a b`.

### [0.3.1] - 2026-11-10

- Added value generators to the simulator's signal generator, which send instructions that carry a value.
- Fixed the simulator never ending a step when a timer's event runs `rest`.

### [0.3.0] - 2026-11-10

- `nxwright remove` no longer looks for uses first unless `--checked` is specified.
- `nxwright rename` no longer checks that the folder builds unless `--checked` is specified.
- `nxwright replace --name` no longer looks for uses first unless `--checked` is specified.
- The language server no longer checks renames, added components, or pastes unless a setting turns those checks on.
- The build now reports an error when the name given to `page` is not a page or a variable.
- The `nxwright` command now starts about twice as fast.
- `nxwright remove` and `nxwright replace --name` now look for uses faster in nxlang projects.

### [0.2.16] - 2026-11-10

- Renamed waveform generator to signal generator, added ability to runs multiple generators at once.

### [0.2.15] - 2026-11-10

- Fixed waveforms of global scope losing their points when the page changes.

### [0.2.14] - 2026-11-10

- Added a waveform generator to the simulator.

### [0.2.13] - 2026-11-09

- Added support in the simulator for bridging an MCU and a real screen, logging their communications.

### [0.2.12] - 2026-11-09

- Added support in the simulator for connecting a real screen on a serial port of its own.

### [0.2.11] - 2026-11-09

- Improved performance of page preview and simulator drawing.

### [0.2.10] - 2026-11-09

- Limit values in `defaults.toml` to their valid ranges.

### [0.2.9] - 2026-11-09

- Added support for SVG as a first class citizen of nxwright projects (with defines as var(--ACCENT)).
- A simulation's launch configuration can now override defines.
- The thermostat demo's pictures now use both SVG and PNG files.

### [0.2.8] - 2026-11-09

- `nxwright report` now works on a project with a page nxwright cannot read.
- Extract and dump now say which page block they cannot read, and suggest `nxwright report`.

### [0.2.7] - 2026-11-09

- Better message for unexpected compilation errors due to unsupported code.

### [0.2.6] - 2026-11-09

- Added caching for resource name hints.

### [0.2.5] - 2026-11-08

- The build now rejects another page's own attributes, and its components of local scope.

### [0.2.4] - 2026-11-08

- Pages can now include a `.nx` file with events for components they don't have. 
- Adds the include options `partial` and `strict` to control this
- The page preview can now delete a component whose code is in a shared file.

### [0.2.3] - 2026-11-08

- `nxwright rename` and `nxwright remove` now work on pages too.

### [0.2.2] - 2026-11-08

- Adds `nxwright replace`, which replaces a resource's file and keeps its ID.
- Adds `nxwright rename`, which renames a resource and each use of its name.
- Adds `nxwright remove --keep-ids`, which keeps the IDs of the resource by using a tiny placeholder replacement.
- Shows a resource's name beside a number in your code that stands for it.

### [0.2.1] - 2026-11-08

- Adds defines, values in `app.toml` that you can change for one build with `--define`.
- Adds completion of event headings in `.nx` files.
- Compresses the pictures of F-series projects, which makes their TFT files about 30 percent smaller.
- Fixes overlapping components redrawing each other in a different order from the Nextion Editor.

### [0.2.0] - 2026-11-07

nxwright now takes your app all the way to the screen, on Windows, Linux, and macOS.

- `nxwright compile` turns a source folder or a project file into the TFT file a screen runs. It needs the screen's firmware, which it can get from an existing TFT file, the Nextion Editor, or Nextion's site.
- `nxwright upload` sends a TFT file to a screen over a serial port, and `nxwright ports` lists your computer's serial ports.
- `nxwright rescue` writes a TFT file for an SD card, to recover a screen that a bad setting has left black or unresponsive.
- `nxwright decompile` turns a TFT file back into a source folder, in case you no longer have the project.
- `nxwright tft-read`, `tft-listing`, and `tft-compare` show what is inside TFT files.
- `nxwright diff` shows what differs between a source folder and a project file, or between two project files.
- `compile`, `upload`, and `ports` can print JSON with `--json`, so that programs such as the VS Code extension can read their results.
- `extract` and `import` now write only to a new or empty folder, because updating an existing source folder could lose data.
- Project files that nxwright builds now have their pages locked (no password) to show that they are not meant to be edited: edit the nxwright project folder and rebuild the HMI instead (or simply compile and upload directly from nxwright).
- `dump` can now replace an earlier dump.
- Extracted code now refers to pictures and fonts by name instead of by number, wherever the number can only mean that picture or font.
- nxwright now keeps a backup when it replaces a project file or TFT file that was changed outside nxwright.

### [0.1.0] - 2026-10-23

First public release.

## VS Code extension

### [0.3.23] - 2026-12-16

- The extension now comes with version 7.8.6 of the semver library, which fixes a regular expression denial of service (ReDoS).

### [0.3.22] - 2026-12-07

- You can now move a project between Nextion and TJC screens, from the Project section or with the command Switch to a screen of the other brand. The extension now needs nxwright 0.6.16 or later.

### [0.3.21] - 2026-12-06

- For a TJC screen, Compile TFT now prompts for a TJC Editor folder or a TFT file when it finds no firmware, and does not offer a download.

### [0.3.20] - 2026-12-06

- The page preview and the Attributes section now change a shared component in its own file.

### [0.3.19] - 2026-11-11

- The command Add a launch configuration now also adds one for the project's MCU emulator.

### [0.3.18] - 2026-11-10

Needs nxwright 0.3.12 or later.

- With the Python Debugger extension, the MCU emulator now starts with the simulation.
- Added the button Start the emulator again to the Simulator section.
- Added `emulatorWait` to launch configurations, to set how long the app waits for the MCU emulator.

### [0.3.17] - 2026-11-10

Needs nxwright 0.3.7 or later.

- Added Emulator to the Simulator section's MCU port list, for a project that has an MCU emulator.
- Simulations of a project that has an MCU emulator now start with the Emulator port by default.
- Added the command Add an MCU emulator.

### [0.3.16] - 2026-11-10

Needs nxwright 0.3.4 or later.

- Added TCP and None to the Simulator section's MCU port list.
- The MCU port chosen in the Simulator section is now remembered for each project.

### [0.3.15] - 2026-11-10

- Fixed the Components list emptying while a file that pages include has focus.

### [0.3.14] - 2026-11-10

Needs nxwright 0.3.3 or later.

- The Signal generator panel can add conditions to a value generator, which send instructions when the value crosses a level.

### [0.3.13] - 2026-11-10

Needs nxwright 0.3.1 or later.

- The Signal generator panel can add value generators, which send instructions that carry a value.

### [0.3.12] - 2026-11-10

Needs nxwright 0.3.0 or later.

- Delete now confirms immediately, and by default deletes a page or resource that is still used.
- New setting `nxwright.checks.delete` adds an opt-in check for page or resource uses before deleting.
- By default, Rename, Replace, adding a component, and pasting no longer check the project first.
- New settings `nxwright.checks.rename`, `.replace`, `.addComponent`, and `.paste` turn those checks back on.
- Fixed Rename in the Components list and preview menu failing when a TOML extension is installed.
- Decompile now writes the folder even if the round trip check fails, and warns instead of asking.

### [0.3.11] - 2026-11-10

Needs nxwright 0.2.16 or later.

- The Waveform generator panel is now the Signal generator panel, and runs several generators at once.

### [0.3.10] - 2026-11-10

Needs nxwright 0.2.14 or later.

- Added the Waveform generator panel, opened from the Simulator section.

### [0.3.9] - 2026-11-09

Needs nxwright 0.2.13 or later.

- The Simulator section can join the MCU port to a real screen, in place of the simulator.

### [0.3.8] - 2026-11-09

Needs nxwright 0.2.12 or later.

- The Simulator section can connect a real screen, and send typed instructions to it.

### [0.3.7] - 2026-11-09

- An SVG picture now shrinks to fit a small editor.

### [0.3.6] - 2026-11-09

Needs nxwright 0.2.9 or later.

- The Media section can now add SVG pictures.
- Launch configurations can now take the `defines` parameter.
- SVG pictures can now be opened to show how nxwright draws them (with default define values).

### [0.3.5] - 2026-11-08

- Better delete confirmation, and naming skip notification.
- Colors `partial` and `strict` in include lines.

### [0.3.4] - 2026-11-08

Needs nxwright 0.2.3 or later.

- Adds Rename and Delete to the right-click menu of a page, and Rename to a component's.
- Replace Numbers with Names now also covers page numbers.
- Asks first when changing components would change their IDs.
- Fixes a cancelled Cut changing the clipboard.

### [0.3.3] - 2026-11-08

- Shows progress during Build HMI, changing the screen settings, and adding, deleting, replacing, or renaming a resource.

### [0.3.2] - 2026-11-08

Needs nxwright 0.2.2 or later.

- Adds Replace, Rename, and Delete to the right-click menu of the Media section's resources.

### [0.3.1] - 2026-11-08

Needs nxwright 0.2.1 or later.

- Adds Lock page, Lock page with password, and Unlock page.
- Replaces Go to Event... with a submenu that marks the events that have code.
- Adds spacing commands and an arranging toolbar to the page preview.
- Fixes events being added to a locked component or page.

### [0.3.0] - 2026-11-07

Adds support for Compile TFT, Upload TFT, and Decompile. Needs nxwright 0.2.0 or later.

### [0.2.0] - 2026-10-23

First public release. Needs nxwright 0.1.0 or later.
