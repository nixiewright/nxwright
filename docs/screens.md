# Putting your app on a screen

Screens run a TFT file, which nxwright can compile from your source folder and upload to the screen over a serial port without requiring the Nextion Editor. You can also keep compiling and uploading from the Nextion Editor if you prefer, using the project file (HMI) nxwright builds.

## Two ways to work

- **With nxwright alone.** You don't need a project file. You edit the source folder, compile it into a TFT file, and upload that file to the screen:

  ```
  nxwright compile app thermostat.tft
  nxwright upload thermostat.tft --port COM5
  ```

  In VS Code, the **Compile TFT** and **Upload TFT** buttons in the Project section of nxwright's side bar do the same ([the extension's README](../editors/vscode/README.md#your-project-at-a-glance)).

- **With the Nextion Editor.** You build the project file (HMI), open it in the Nextion Editor, and compile and upload the TFT file there:

  ```
  nxwright build app thermostat.HMI
  ```

You can mix the two. `nxwright compile --project-file` also writes the project file, so that you can open the same app in the Nextion Editor. In VS Code, the link button beside the project file makes Compile TFT write it too.

## Compiling

`nxwright compile` works for every series of TJC screens, and for every series of Nextion screens: Basic, Enhanced, Intelligent, Discovery, and Edge. See [compile](commands.md#compile) for its options, and for what it rejects.

To move your app from a Nextion screen to a TJC screen, or back, run `nxwright device app --brand TJC` or `--brand Nextion`. It lets you choose among the other brand's screens of the same size ([device](commands.md#a-screen-of-the-other-brand)).

### The firmware

Every TFT file contains the screen's firmware, the program that runs your app on the screen. Nextion makes the firmware, so nxwright does not ship it. The compile takes it from an installed Nextion Editor, or can download the Nextion Editor's zip, about 50 MB, from Nextion's site. See [The firmware](commands.md#the-firmware) for every source, and for how to choose one.

nxwright uses only the firmware of the Nextion Editor 1.68.2, the version it is tested with, because another version's firmware may run your app's code differently.

A TJC screen runs the firmware of the TJC Editor 1.68.3 instead. The compile takes it from the TJC Editor installed on your computer, or from a TJC Editor folder or a TFT file you give, and never downloads it.

## Uploading

Connect the screen to your computer through a USB serial adapter, and give `nxwright upload` the port. `nxwright ports` lists your computer's ports. In VS Code, the first upload prompts for the port and the upload rate, and later uploads reuse them.

nxwright will not upload a file compiled for a different model of screen. See [upload](commands.md#upload) for the other cases, and for its options.

### The rate of the upload

The upload runs at 115200 baud unless you choose another rate with `--upload-baud`. At 115200, a megabyte takes a little over a minute and a half. Rates up to 921600 are much quicker, if your screen and your adapter support them. If an upload fails at a high rate, try a lower one, because some adapters lose bytes at the highest rates.

You don't need to know the rate the screen uses now, because the upload tries each rate until it finds the screen.

### What is sent

An upload can be quicker than the size of the file suggests, because the screen skips the parts of the file it already has. On the screens tried, if you changed only your code, the upload sent just your app's part of the file, without the firmware. It sent the whole file if you changed a picture, or if the screen was running another version's firmware. To always send the whole file, use `--full`.

### When the upload ends

After the upload, the screen may take a while to update its own firmware before it starts your app. Do not power the screen off until your app is showing.

### When an upload breaks off

If an upload ends early, because you cancelled it or because the screen stopped responding, the screen keeps waiting for the rest of the file. Power the screen off and on, then upload the file again.

### If the screen stays black or stops responding

An app can leave a screen black or unresponsive through a setting it saved, such as the screen's brightness, rate, or address. If the screen has a microSD slot, Nextion's rescue SD card fixes this. The card contains the TFT file of an empty app that resets those settings. The screen reads the card when it starts, and may do so even when it no longer accepts uploads over its serial port.

You can make the card yourself with nxwright. For a TJC screen, the rescue file is experimental, because no rescue file of nxwright's has been tested on a real TJC screen yet.

1. Write the rescue file for your screen model:

   ```
   nxwright rescue rescue.tft --screen NX4832T035
   ```

2. Copy `rescue.tft` to a FAT32 microSD card of at most 32 GB. It must be the only TFT file on the card, and the card must not have hidden files.
3. Put the card in the screen, and power the screen off and on.
4. When the screen has finished, power it off, remove the card, and power it on again. You can then upload your app.

See [rescue](commands.md#rescue) for the settings the file resets. Nextion describes the card in [Developing HMI projects](https://nextion.tech/2022/07/18/developing-hmi-projects-a-way-around-these-oops-moments/).

### If the screen restarts when a sound plays

A screen can restart as soon as a sound starts, or a moment later. The likely cause is a power supply that cannot deliver the extra current the speaker draws. An NX8048P070 powered through a USB serial adapter restarted with a tone at full volume, but not with the same tone at `volume=50`, or with a quieter tone at full volume.

To avoid the restarts, power the screen from a supply that can deliver more current. You can also make the sound quieter, by setting `volume` below 100 or by lowering the level of the sound itself.

## Recovering a project from its TFT file

If you still have your app's TFT file, but no longer have its project, `nxwright decompile` turns the file back into a source folder:

```
nxwright decompile thermostat.tft app
```

In VS Code, the command "Decompile a TFT file into a new source folder" does the same.

The decompile reads files made by versions 1.60.1 to 1.68.2 of the Nextion Editor, and 1.60.2 to 1.68.3 of the TJC Editor. For a file made by the Nextion Editor 1.68.2 or the TJC Editor 1.68.3, it checks its work by compiling the folder again and comparing the result with your file. It cannot check a file made by an older version of either editor, because nxwright compiles only with the firmware of those two versions. See [decompile](commands.md#decompile) for what happens if the check fails, or if the file has a component of a type nxwright does not know.

The folder contains everything the screen needs, but a TFT file keeps less than a project:

- **Names.** The file keeps only a checksum of each page, component, variable, and macro name. The decompile works out the names it can, and gives the others a readable name, such as `text3`.
- **Code.** All code comes back in strict Nextion syntax, without comments, even if you wrote it in nxlang.
- **Pictures.** The picture files you added do not come back, only a PNG file of what the screen shows for each one.
