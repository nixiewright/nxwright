# Commands

Most of nxwright's commands work on a source folder: your project as files ([source-folder.md](source-folder.md)).

```
nxwright new <source-folder>
nxwright extract <project.HMI> <source-folder> [--continue-with-unknown]
nxwright extract --list-unknown <project.HMI>
nxwright diff <source-folder or project.HMI> <source-folder or project.HMI> [--no-lock]
nxwright report <project.HMI> <report.md>
nxwright build <source-folder> <output.HMI>
nxwright compile <source-folder or project.HMI> <output.tft> [--firmware <file.tft> | --editor <folder>] [--download]
nxwright upload <file.tft> --port <port>
nxwright ports
nxwright rescue <output.tft> --screen <model>
nxwright decompile <file.tft> <source-folder>
nxwright tft-read <file.tft>
nxwright tft-listing <file.tft>
nxwright tft-compare <a.tft> <b.tft>
nxwright check <source-folder>
nxwright format <source-folder> [--check]
nxwright new-page <source-folder> [name]
nxwright new-emulator <source-folder> [file]
nxwright generate <cpp|json> <source-folder> -o <file>
nxwright generate cpp-library [-o <folder> | --print-path]
nxwright simulate <source-folder> --listen <port> [--real-time]
nxwright simulate <source-folder> --real-time [--mcu-listen <port> | --mcu-connect <host:port>]
nxwright picture <source-folder> <pictures...>
nxwright font <source-folder> <typeface-file> <height>
nxwright font <source-folder> <font-file.zi>
nxwright keyboard <source-folder> <keyboard|keypad|speed-dial|chinese-input>
nxwright animation <source-folder> <pictures...>
nxwright video <source-folder> <video-file or pictures...>
nxwright sound <source-folder> <sound-file>
nxwright sd-picture <pictures...> --output <folder>
nxwright remove <source-folder> <page|picture|font|animation|video|sound> <name> [--keep-ids] [--checked]
nxwright replace <source-folder> <picture|font|animation|video|sound> <name> <files...> [--name NAME] [--checked]
nxwright rename <source-folder> <page|picture|font|animation|video|sound> <name> <new-name> [--checked]
nxwright device <source-folder> [--screen MODEL] [--rotation DEGREES] [--encoding NAME]
nxwright upgrade <source-folder>
nxwright language <source-folder> nxlang
nxwright password-hash <password>
nxwright defaults <sample.HMI> <output.toml>
nxwright lsp
nxwright mcp
```

Run `nxwright <command> --help` for a command's options, and `nxwright --version` for the version of nxwright installed.

## new

```
nxwright new app --screen NX8048P050 --name "Living room"
```

`new` starts a source folder for a new project, with one blank page the size of the screen and one font, so that you can add a first text and build.

- `--screen`, `--rotation`, `--encoding`: the device settings. The screen is a Nextion model, such as `NX8048P050`, or a TJC model, such as `TJC3224T024`. The rotation is 0 by default, and the encoding `iso-8859-1`, also for a TJC model, though the TJC Editor starts its own projects in `gb2312`.
- `--language`: the code's language, `nxlang` by default, or `nextion` for strict Nextion syntax ([language.md](language.md)).
- `--name`: the name nxwright shows for the app. By default, the folder's name. The name is stored in `app.toml`, so it does not change if you later rename the folder.
- If you leave out the device settings or the language, the command prompts for them.

Details:

- `program.nx` declares `int sys0=0,sys1=0,sys2=0`, because the Nextion Editor rejects code that uses these variables without that declaration.
- The font is Noto Sans at 24 pixels, called `NotoSans24`.
- In utf-8, the font has the characters U+0000 to U+00FF, the same characters `font` draws by default.
- Noto Sans lacks some characters of some encodings, such as koi8-r's box-drawing characters or windows-874's Thai. The font leaves them out, and the command warns you.
- In a two-byte encoding, such as gb2312 or big5, Noto Sans has none of the Chinese, Japanese, or Korean characters. They show empty until you add a font drawn from a typeface that has them ([font](#font)).

## extract

```
nxwright extract thermostat.HMI app
```

`extract` turns a project file into a new source folder, so that you can start from a project made in the Nextion Editor. The project file does not change.

- The folder must not exist yet, or be empty. For any other folder, extract fails and changes nothing.
- The app is named after the project file: `thermostat.HMI` gives `thermostat`.
- Each page file gets all of its page's components, because a project file does not record which components came from an included file ([Shared components](source-folder.md#shared-components)).
- Close the project in the Nextion Editor before you extract it, because the Nextion Editor locks a project it has open.
- Extract drops blank lines from the project's code, and warns about each event, macro, or `program.s` that had any. This does not change the app, because the Nextion Editor compiles blank lines to nothing.
- If the project contains something a source folder cannot represent, such as a control character in code, extract stops with an error before writing anything.
- A project saved by a newer Nextion Editor may contain things nxwright does not know. Before writing anything, extract puts each one in one of four groups:
  - **Kept exactly**, such as a component type nxwright does not know, or an attribute it does not know. A page file keeps such an attribute as its stored bytes ([source-folder.md](source-folder.md#page-files)). A warning gives each thing kept.
  - **Written otherwise** by the next build, in a form nxwright knows. For example, the build writes a page header of an unfamiliar form in the current form, and puts an object's records back in their usual order. A warning gives each thing, and extract goes on without prompting.
  - **May be lost** by the next build, such as a block of a kind nxwright does not handle, or a screen model it does not know. Extract lists each one, warns that the project may then lack parameters the Nextion Editor needs, and prompts you to choose whether to go on. `--continue-with-unknown` goes on without prompting. In a script, without that option, extract stops with exit code 3.
  - **Cannot be kept**, such as a component without its type, ID, or name, or a page nxwright cannot read. Extract rejects the project.

  `nxwright report` writes a report on these things that you can send to nxwright's maintainers ([report](#report)).
- `nxwright extract --list-unknown thermostat.HMI` prints each thing in the project that nxwright does not know, one JSON object per line, and writes nothing. Each object gives what the thing is, where it is, its group from the list above (as `sort`), its size, and its first 16 bytes in hexadecimal.

`nxwright dump`, then `nxwright import`, do the same as `extract` in two steps ([dumps.md](dumps.md)).

## diff

```
nxwright diff app thermostat.HMI
nxwright diff thermostat.HMI.2026-11-06-143205.bak thermostat.HMI
```

Use `diff` to see what someone changed in a project file, for instance after an edit in the Nextion Editor and before a build replaces it. Give your source folder first and the modified project file second, so that the latter's changes show as added lines. You can also compare two project files, such as a backup and the current one. `diff` does not modify either projects.

- To bring a change into your folder, copy it by hand. The diff shows code the way it would be extracted, so its spacing may differ from yours.
- If you build with `--no-lock`, pass it to `diff` too, so that the locks do not show as changes.

## report

```
nxwright report thermostat.HMI report.md
```

`report` writes a report on the things in a project file that nxwright does not know, for nxwright's maintainers to look into. Paste the report into an issue, with the issue template "A project nxwright does not understand".

- Each thing nxwright does not know comes with what it is, at most its first 16 bytes, and where it is: a block's name, an object's number, or an attribute's name. Those bytes may contain some of your own text, so read the report before you send it.
- The project's code, texts, names of pages or components, pictures, fonts, animations, videos, and sounds are left out. The password's hash is blanked, and the report gives only whether there is a password.
- The report gives the Nextion Editor versions that the project file records: the one that last saved the project, and the ones that last wrote its pages.
- nxwright also extracts the project into a temporary folder and builds it again. The report lists each block that differs in this rebuild, with its size and where its bytes differ. For these blocks it gives no bytes at all, because a difference can lie anywhere in your project.
- The rest of the report is the versions of nxwright, Python, and Windows, the project file's blocks by name and size, its manifest header, and the device settings nxwright reads from it.
- Two blanks are left for you to fill in: the Nextion Editor's version, and what you did in it before you saved the project.
- The project file does not change, and the command fails if the report's file already exists.

## build

```
nxwright build app thermostat.HMI
```

`build` writes a new project file from the source folder alone: its pages, code, pictures, fonts, animations, videos, sounds, and device settings.

- The build first checks the folder, and stops at the first problem it finds ([What the build refuses](build-rules.md)).
- The build prompts before it replaces an existing project file, and replaces it only once the new one is written in full and checked. `--overwrite` skips the prompt. A script must give it, because with no terminal to answer the prompt, the build fails. If the output exists and is not a project file, the build fails even with `--overwrite`.
- If the old project file changed since nxwright wrote it, for example in the Nextion Editor, it is kept as a backup beside the new one, such as `thermostat.HMI.2026-11-06-143205.bak`, and `nxwright diff` shows what changed ([diff](#diff)). `--no-backup` turns the backup off. nxwright never deletes a backup, so delete those you no longer need yourself. If your project is in git, you may want to ignore `*.bak`.
- A project file counts as changed if nxwright has no record of writing it, such as after you move it or use another computer. The record is in the same folder as [the picture cache](source-folder.md#the-picture-cache). With `NXWRIGHT_CACHE=off`, there is no record, so each build that changes the file keeps a backup.
- The build locks every page with no password, even if its page file has `locked = false`, to show that the project is not meant to be edited in the Nextion Editor. A page with its own password stays as it is. You can still unlock a page in the Nextion Editor, and `--no-lock` leaves each page as its page file sets it.
- Close the project in the Nextion Editor before you build over it, because the Nextion Editor locks a project it has open.
- The build prints each page's memory, such as `page0: 292 of 524288 bytes`. If nxwright could not count all the memory of any page, every page's line says `at least` ([Memory](build-rules.md#memory)).
- The screen copies of your pictures are kept in a cache, so that later builds are faster ([The picture cache](source-folder.md#the-picture-cache)).
- `--define NAME=VALUE` changes the value of one of the defines in `app.toml` for this build only, in the code, the page files, and the SVG pictures ([source-folder.md](source-folder.md#apptoml)). Repeat it for each define, as in `--define LIMIT=40 --define TITLE=Lab`. A define whose default is a number takes only a whole number, and one whose default is a text takes everything after the `=`.

To put your app on a screen, compile it with [compile](#compile) and send it with [upload](#upload). You can also open the built project in the Nextion Editor, and compile and upload it from there.

## compile

```
nxwright compile app thermostat.tft
nxwright compile thermostat.HMI thermostat.tft
```

`compile` turns a source folder, or a project file, into a TFT file, the file a Nextion or TJC screen runs.

- If the project has something nxwright cannot compile, such as a number too large for its attribute, the compile lists every problem, and does not write any file.
- A sound at 22050 samples a second must be 16-bit, mono or stereo, or the compile fails. A sound at any other rate needs ffmpeg to convert it: either the ffmpeg on your PATH, or the program you give with `--ffmpeg`. Without ffmpeg, the compile fails.
- `--project-file <file.HMI>` also saves the project file that the compile builds from a source folder, so that you have one that always matches the TFT file. The pages of that project file are locked ([build](#build)), unless you give `--no-lock`. The locks do not change the TFT file.
- If an output file already exists, the compile fails unless you give `--overwrite`. Even then, it only replaces a TFT file with a TFT file, and a project file with a project file.
- An output file that changed since nxwright wrote it is kept as a backup ([build](#build)), unless you give `--no-backup`.
- `--define NAME=VALUE` changes a define's value when you compile a source folder ([build](#build)). A project file (HMI) has its values built in, so the compile fails if you give `--define` with one.

### The firmware

Every TFT file contains the screen's firmware. Nextion makes the firmware, so nxwright does not ship it ([INDEPENDENCE.md](../INDEPENDENCE.md)). The compile takes the firmware from the first of these sources that has it:

- a TFT file you give with `--firmware`, made for the same series of screens, or a Nextion Editor folder you give with `--editor`;
- the firmware an earlier compile found, kept in your cache folder;
- the Nextion Editor installed on your computer;
- a download from Nextion's site, of about 50 MB:
  - At a terminal, the compile prompts you first, with the download's size. To find the size, it sends one small request to Nextion's site.
  - In a script, the compile downloads only if you give `--download`. Without `--download`, it does not send any request at all.
  - The download needs curl, which comes with Windows 10 version 1803 and later, macOS, and most Linux systems.
  - If the download is not available, and you are on Windows with no Nextion Editor installed, the compile offers to run the Nextion Editor's installer.

The compile takes only the firmware of the Nextion Editor 1.68.2, the version nxwright is tested with. Firmware of another version may run the compiled code differently.

A TJC screen needs the firmware of the TJC Editor 1.68.3 instead. The compile looks for it in the same places, with the TJC Editor in place of the Nextion Editor, but never downloads it. You can get the TJC Editor from http://wiki.tjc1688.com/download/usart_hmi.html.

## upload

```
nxwright upload thermostat.tft --port COM5
```

`upload` sends a TFT file, made by nxwright or the Nextion Editor, to the screen on a serial port, such as `COM5` or `/dev/ttyUSB0`.

- To find the screen, the command tries each rate a screen can use, which can take a few seconds. If you know the rate the screen uses now, you can give it with `--baud`.
- `--yes` skips the prompt before the file is sent. A script must give it, because with no terminal to answer the prompt, the command exits with 3 and does not send the file.
- The command cancels the upload, and exits with 1, in these cases:
  - the file is for a different model from the screen;
  - nxwright cannot tell the model of the file or of the screen;
  - the file's checksums do not match;
  - nxwright cannot read the file, such as one made by a Nextion Editor older than 1.60.1.
- Uploading to a TJC screen is experimental, because nxwright has not been tested with a real TJC screen yet.
- `--find` stops once the screen is found and the file is checked against it, without sending the file.
- `--upload-baud` sets the rate of the upload. The default is 115200, which sends a megabyte in a little over a minute and a half. You can give any rate the screen supports, up to 921600, but some serial adapters lose bytes at the highest rates.
- The screen skips the parts of the file it already has, such as the firmware when only your app changed. `--full` sends the whole file.

Once the whole file is sent, the screen restarts and runs it. Do not power the screen off until your app is showing, because it may still be updating its firmware. If the screen stops answering, or you stop the upload, power the screen off and on, then upload the file again.

## ports

```
nxwright ports
```

`ports` lists your computer's serial ports, so that you can choose the one to give `upload`. It does not open any port, so it cannot tell which one a screen is on.

## rescue

```
nxwright rescue rescue.tft --screen NX4832T035
```

`rescue` writes a TFT file that sets a screen's settings back to their defaults. Use it for a screen that stays black or no longer answers because of one of the settings listed below. To put the file on the screen, follow [If the screen stays black or stops responding](screens.md#if-the-screen-stays-black-or-stops-responding).

- The file is only for the screen model you give with `--screen`.
- The firmware comes from the same places as for [compile](#the-firmware), with the same options: `--firmware`, `--editor`, and `--download`.
- For a TJC screen, you can give a TJC Editor folder to `--editor`. A rescue file for a TJC screen is experimental, because nxwright has not been tested with a real TJC screen yet.
- If the output file already exists, the command fails unless you give `--overwrite`. Even then, it only replaces a TFT file. If that file changed since nxwright wrote it, it is kept as a backup ([build](#build)), unless you give `--no-backup`.

The file's app changes these settings, then shows a blank page:

- `dims=100`: the screen starts at full brightness.
- `bauds=9600`: the serial port starts at 9600 baud.
- `recmod=0`: reparse mode ends, so that the screen accepts instructions again.
- `addr=0`: the screen's address is removed, so that it accepts instructions without one.
- `sleep=0`: the screen wakes.

## decompile

```
nxwright decompile thermostat.tft app
```

`decompile` turns a TFT file back into a source folder. Use it to recover a project when you still have its TFT file but have lost the project.

- The folder to write must be new or empty.
- The command reads a file made by versions 1.60.1 to 1.68.2 of the Nextion Editor, or by versions 1.60.2 to 1.68.3 of the TJC Editor, and fails on any other. For the TJC series X2, X3, and X7, it reads only files made by the TJC Editor from 1.60.2 on for X3, from 1.64.1 on for X2, and from 1.66.1 on for X7.
- For a file made by the Nextion Editor 1.68.2 or the TJC Editor 1.68.3, the command first checks its work, by compiling the new folder with the file's own firmware and comparing the result with your file. A file made by an older version of either editor is decompiled without this check.
  - If the result differs from your file, or the folder cannot be compiled again, the command prompts you before writing anything. In a script, with no terminal to answer the prompt, the command exits with 3 and does not write anything. `--continue-unconfirmed` writes the folder without the prompt.
- A TFT file does not keep the names of pages, components, int variables, and macros, only a checksum of each. The command works out the names it can from those checksums, and replaces any other with a readable one, such as `text3` for the text component of ID 3.
- If a component is of a type nxwright does not know, such as one that a special build of the TJC Editor adds, the command warns about it, and keeps it in its page file as the TFT file stores it, marked `undecoded = true` ([source-folder.md](source-folder.md#page-files)). The component's code is decompiled with the rest. nxwright cannot build the component, so the command writes the folder without the round trip check. Before you can build the folder, you must remove the component or replace it with one nxwright knows.
  - The command can keep such a component only in files of the P and E series made by release 1.65 or later of either editor, because these files list the attributes of each component by name. On other series, and in older files, the command fails on such a component.

## tft-read, tft-listing, and tft-compare

```
nxwright tft-read thermostat.tft
nxwright tft-listing thermostat.tft
nxwright tft-compare old.tft new.tft
```

`tft-read`, `tft-listing`, and `tft-compare` show what is inside a TFT file made by nxwright, the Nextion Editor, or the TJC Editor. They read every file that [decompile](#decompile) reads, and also files made by later versions of either editor.

- `tft-read` prints which series of screens the file is for, which editor made it and in which version, its table of sections, and the parts and pages of its app. It then checks the file's checksums, sizes, and places, prints each one that is wrong, and exits with 1 if it found one.
- `tft-listing` prints what the app in the file contains: its settings, its int variables, `program.s`, its macros, each page with its components and their code, and the pictures and fonts.
- `tft-compare` compares two TFT files part by part. For each part that differs, it prints where the difference starts, with the bytes around it. It exits with 1 when the files differ.

## check

```
nxwright check app
```

`check` runs every check the build makes, and writes nothing. It prints each problem with its file and line, and exits with 1 when there is an error:

```
app/pages/home.nx:12: error: unknown name `speed`
```

- The build stops at the first error, but the check reports the first error of each page. When that error is in a file that several pages include, the check reports it once.
- If `app.toml`, `defaults.toml`, or the declarations of `program.nx` have an error, the check reports only that error, since every page depends on these files.
- The check also finds:
  - a picture file, or a picture's source file, that nxwright cannot read, reported as `pictures/logo.png: not a picture nxwright reads: no kind of picture Pillow knows`. The check does not decode the pixels, so only the build finds a picture whose pixels are damaged;
  - an SVG picture that cannot be drawn, such as `pictures/home/pressed.svg: pictures/home/normal.svg does not exist`;
  - a page that takes too much memory for the Nextion Editor or the TJC Editor to compile ([Memory](build-rules.md#memory));
  - a sound that the Nextion Editor's compile rejects ([source-folder.md](source-folder.md#animations-videos-and-sounds)).

The [VS Code extension](../editors/vscode/README.md) runs the same checks as you type. It offers a quick fix for an error that has one sure fix, such as a command written in capitals.

### Warnings

The check also warns of likely mistakes that the build accepts. Each warning gives its rule's name:

- `left-to-right`, in strict Nextion syntax: a line the Nextion Editor computes in another order than the usual one. `sys0=a+b*c` computes `(a+b)*c`, and the warning shows it.
- `unused-constant`, in nxlang: a constant of a page's own `.nx` file, or of `program.nx`, that no code uses. Constants of other included files are left alone, since a library serves many pages.
- `unused-function`, in nxlang: a function of a page's own `.nx` file that the page never calls.
- `number-past-32-bits`, in nxlang: a hexadecimal number too large for 32 bits, such as `0x0100000005`, or a decimal number outside -2147483648 to 2147483647, such as `4294967295`. The build keeps only the low 32 bits, so these become `0x00000005` and `-1`.
- `attribute-reads-0`, in nxlang: a page's code that reads the `aph`, `drag`, `effect`, `first`, `time`, or `key` of one of the page's components, or the page's own `aph`, when the screen is of the Basic, Enhanced, or Discovery series. Those series do not have these attributes, so each one reads as 0 ([screen-code.md](screen-code.md#attributes-the-screen-does-not-support)).
- `event-never-runs`: code for an event that its component's type does not have, such as a page's `postinit`. The Nextion Editor keeps the code, but the screen never runs it. The warning lists the type's events. For `preinit` and `postinit`, the warning also gives the event to use, because the Nextion Editor's event pane uses other names: a page's Preinitialize Event is `load`, and its Postinitialize Event is `loadend`.
- `event-left-out`, in nxlang: an event exists in a file, for a component that is missing on the page that includes that file. The page is built without the event. The warning points at the page and its include line. Use the keyword `partial` at the end of the include line if the missing component is intentional, or `strict` to make the build fail instead ([Includes](language.md#includes)).
- `event-unused`, in nxlang: an event exists in a file, for a component that does not exist in any of pages that include that file. Its heading probably has a typo. Use `partial` on the include line of every page that includes the file to remove this warning.
- `page-place`: a page file gives the page an `x`, `y`, `w`, or `h` that does not match the screen. The build makes the page fill the screen, whatever these values are.
- `mcu-name`: an `mcu_name` of a page file, or the `mcu_namespace` of `app.toml`, is not a valid name. The warning also shows when an `mcu_name` gives two pages, or two components of one page, the same name in MCU code ([Page files](source-folder.md#page-files)). `nxwright build` and `nxwright compile` print this warning too, and still write their files.
- `text-cut`, in nxlang: a line that puts a text into one of nxlang's hidden variables, when the text may be too long for the variable and get cut. The warning shows only when a part of the text is a component's text, or a hidden variable with room for more than 255 bytes, such as a parameter that a caller gave a long text. The warning gives how many bytes the text may need. To keep the whole text, use a variable component with a `txt_maxl` of that size.
- `sound-file-form`: a sound file without the `hmic` chunk that the Nextion Editor's Audio panel writes, or whose chunk has a check value that does not match its samples. The warning shows on the line of `app.toml` that gives the sound. The Nextion Editor accepts such a file, but a screen might check the value. `nxwright sound` writes the chunk and its check value.
- `svg-declared-value`: an SVG picture, or a file it uses, declares a value such as `--ACCENT: #00ff00` that differs from the define's default in `app.toml`. Other SVG viewers show the value in the SVG, but nxwright draws the default from the project ([SVG pictures](source-folder.md#svg-pictures)).
- `memory-not-checked`: the folder has something whose memory nxwright cannot count, so the pages are checked without it ([Memory](build-rules.md#memory)). The warning shows on the page with it.

## format

```
nxwright format app
nxwright format app --check
```

`format` lays out every `.nx` file in one style, in either language, like a code editor's Format Document. `macros.nx` is always laid out as strict Nextion syntax, and each of its macros the same way as an event.

- `--check`: writes nothing, lists the files that would change, and exits with 1 if any would.

For example, this code:

```
include "lib/units.nx"
const LIMIT=30
on save.up:
      // keep it in range
  if(n0.val>LIMIT){
  n0.val=LIMIT
  }else if (n0.val<0)
  {
      n0.val = - 1
  }
  printh 0d  0a


  t0.txt="Saved"
on n0.down:
  switch(n0.val){
  case 1:
  t0.txt="one"
  break
  }
```

is formatted as:

```
include "lib/units.nx"
const LIMIT = 30

on save.up:
  // keep it in range
  if (n0.val > LIMIT) {
    n0.val = LIMIT
  } else if (n0.val < 0) {
    n0.val = -1
  }
  printh 0d  0a

  t0.txt = "Saved"

on n0.down:
  switch (n0.val) {
    case 1:
      t0.txt = "one"
      break
  }
```

The formatter leaves some things as written: a command's arguments, where spaces can matter (in `printh 0d 0a`, each separates a byte), strings, the text of comments, and `int` declarations.

Formatting never changes what your code does. A file is formatted only if everything that uses it, including `program.nx` and the macros of `macros.nx`, builds to the same code as before, apart from spaces and tabs at the start and end of lines. If any file fails this check, or the folder does not build, the command writes nothing.

The build copies indentation into the project, so the next build of a formatted folder changes only the indentation in the project file.

## new-page

```
nxwright new-page app settings
```

`new-page` adds a blank page the size of the screen, at the folder's rotation, with an empty code file, and lists the page last in `app.toml`.

- Without a name, the page is called `page0`, `page1`, and so on: the first one the folder does not have.
- The command fails, and writes nothing, in these cases:
  - a name the folder already has, in any letter case;
  - a name longer than 14 characters;
  - a name the Nextion Editor rejects, such as `dim`;
  - a folder that already has 251 pages, the most the Nextion Editor can compile.

## new-emulator

```
nxwright new-emulator app
```

`new-emulator` gives the project an MCU emulator: a Python program that emulates the microcontroller at the other end of the screen's serial line while the app runs in the simulator ([mcu-emulator.md](mcu-emulator.md)). The command writes a first program, and records its path in the `[mcu]` table of `app.toml`.

- Without a file, the program is `mcu/main.py`, in a folder beside the source folder. To put it elsewhere, give its path from the source folder, with forward slashes, as in `nxwright new-emulator app emulator/main.py`.
- The command fails, and writes nothing, if `app.toml` already has an `[mcu]` table, or if the file already exists.

## generate

```
nxwright generate cpp app -o screen.h
nxwright generate json app -o screen.json
nxwright generate cpp-library -o include/
```

`generate` writes what MCU code needs to know about your project: the ID of each page and of each component, with its name. MCU code is the code of the program at the other end of the screen's serial line.

The screen knows a page or a component by its ID. When a component is touched, for example, the screen sends the page's ID and the component's ID ([Sending the component's ID](simulator.md#sending-the-components-id)). A page's ID is its position in the `pages` of `app.toml`, counted from 0, and a component's ID is its position among the components of its page, counted from 1. So an ID changes when you add, remove, or move a component. Run `generate` from your firmware's build, so that the firmware always has the current IDs.

- The first argument is the kind of output.
- `cpp` writes a C++ header with an entry for each page and each component, such as `nxwright::screen::home::title`, for nxwright's C++ library ([mcu-cpp.md](mcu-cpp.md)).
  - `--with names` and `--with text-sizes` add a field to every entry: its name on the screen, and the most bytes its text can have. Without an option, an entry is its two IDs.
  - A page or a component is left out of the header if C++ does not accept its name. Give it an `mcu_name` to get it into the header ([The header](mcu-cpp.md#the-header)).
- `cpp-library` is for getting nxwright's C++ library, which the header includes, into your build. It does not accept a source folder. `-o include/` copies the library's headers into the folder `include/`, and `--print-path` prints the folder of the headers that came with nxwright ([Getting the library into your build](mcu-cpp.md#getting-the-library-into-your-build)).
- `json` is for a generator of your own, and does not accept `--with`, because it always has everything:

  ```
  {
    "generated_by": "nxwright generate",
    "format": 1,
    "namespace": "screen",
    "pages": [
      {
        "id": 0,
        "name": "home",
        "components": [
          {
            "id": 1,
            "name": "b 0",
            "mcu_name": "save",
            "type": "button",
            "text_size": 10
          },
          {
            "id": 2,
            "name": "tick",
            "type": "timer"
          }
        ]
      }
    ]
  }
  ```

  - `namespace` is the `mcu_namespace` of `app.toml`, or `screen` without one ([app.toml](source-folder.md#apptoml)).
  - `mcu_name` is there only for a page or a component whose page file gives one ([Page files](source-folder.md#page-files)).
  - `type` is the component's type, written the same way as in a page file.
  - `text_size` is the most bytes the component's `txt` can have, which is its `txt_maxl`. A component without a text has no `text_size`.
  - `format` is the version of this layout. It goes up when a program written for the previous layout could no longer read the file.
  - The hidden variables and hotspots that nxlang adds to a page are not listed ([nxlang-compiled.md](nxlang-compiled.md)).
- `-o` gives the file to write. The command replaces that file without a prompt, because a firmware's build runs the command every time, but only if `nxwright generate` wrote the file. For any other file, the command fails and leaves the file as it is.
- A file that already has the new content is left untouched, so that your build tool does not compile again what depends on it.
- The command fails, and writes nothing, if a name for MCU code is not valid, or if two pages, or two components of one page, have the same name in MCU code. `nxwright check` lists each of these problems ([Warnings](#warnings), `mcu-name`).
- `--define NAME=VALUE` changes a define's value for this output ([build](#build)). A component's `txt_maxl` can take a define's value, so pass the same values that you build the app with.

## simulate

```
nxwright simulate app --listen 7000
nxwright simulate app --real-time --mcu-listen 7001
```

`simulate` runs your app without VS Code, for a test written in any language, or for an MCU's program. The test connects to the command, then touches the app's components, lets the app's time pass, and reads its values. A test in C++ does this with nxwright's test library ([Testing your firmware](mcu-cpp.md#testing-your-firmware)). For another language, see [simulation-protocol.md](simulation-protocol.md) for the messages that a test sends. A test in Python needs no command, because it can run the app itself ([Testing the whole app](testing.md#testing-the-whole-app)).

- `--listen 7000` is the port that the command listens on. Only programs on your own computer can connect to it. The command prints the port, as `Listening on 127.0.0.1:7000`.
- `--listen 0` picks a free port, so that two runs on one computer do not use the same one. Read the port from the line that the command prints.
- Each test that connects gets the app started afresh, and the app ends when the test disconnects. The command then waits for the next test, until you stop it.
- The command serves one test at a time.
- `--define NAME=VALUE` changes a define's value for the simulation ([build](#build)).

By default the app runs on a simulated clock, whose time passes only when the test waits. With `--real-time`, the app follows your computer's clock, and its timers run by themselves. The screen's serial line can then go over TCP to an MCU's program, such as a firmware compiled for your computer ([On a computer, with the simulator](mcu-cpp.md#on-a-computer-with-the-simulator)) or an MCU emulator ([From a terminal, without VS Code](mcu-emulator.md#from-a-terminal-without-vs-code)). With `--real-time`, you can also leave out `--listen` to run the app without a test, as in the second example. The app then starts at once, and runs until you stop the command.

- `--mcu-listen 7001` listens on port 7001 of your computer for the MCU's program, which can leave and connect again. With `--mcu-listen 0`, the command picks a free port, and prints it, as `MCU port listening on 127.0.0.1:53124`.
- `--mcu-connect 127.0.0.1:7000` connects to an MCU's program that listens at that address. The address can be another computer's, but the bytes are not encrypted.
- If your app's code stops with an error while no test drives the app, the command prints the error and exits with 1.
- With `--listen` and an MCU port, the MCU port opens when a test starts the app, and closes when that test disconnects. The test cannot read or write the serial line itself while the MCU port has it.

## picture

```
nxwright picture app "My Icon.jpg" logo.png
```

`picture` copies picture files into the folder's `pictures/`, and lists them after its other pictures, in the order given. It takes `.png`, `.jpg`, `.jpeg`, `.bmp`, `.gif`, and `.svg` files.

- Each picture is named after its file, keeping only letters, digits, `_`, and `-`: `My Icon.jpg` gives `MyIcon`.
- The command fails in these cases:
  - a file nxwright cannot read as a picture;
  - an SVG file that cannot be drawn, such as one with a <use ...> that points at a non-existant file;
  - a name the folder already has, in any letter case;
  - a name whose file, or source file, is already in `pictures/`, though `app.toml` does not list it;
  - two files that give the same name.

## font

`font` either draws a font from a typeface file, or adds a ready-made font file. nxwright ships Noto Sans, at `nxwright/project/fonts/NotoSans-Regular.ttf`.

### From a typeface file

```
nxwright font app NotoSans-Regular.ttf 20
```

`font` draws a font from a TrueType (`.ttf`) or OpenType (`.otf`) file, or from the first typeface of a collection (`.ttc`) ([format.md, Drawing a font](format.md#drawing-a-font)). The font is stored for the folder's rotation, or upright on the F series, and added after the folder's other fonts.

- The height: from 12 to 254 pixels.
- `--name`: the font's name. By default, the typeface's name and the height, such as `NotoSans20`.
- `--no-smoothing`: makes each pixel empty or full, without anti-aliasing.
- `--characters`, in a utf-8 folder: the characters to draw, as code points in hexadecimal, and ranges of them, such as `20-7e,400-4ff`. By default `0-ff`, the same characters as the first two blocks of the Nextion Editor's font generator.
- `--full-table`, in a utf-8 folder: a different kind of table (below).

The font is in the folder's encoding:

- In a one-byte encoding, such as iso-8859-1, the font has every character of the encoding.
- In a two-byte encoding, such as gb2312 or big5, the font has every character of the encoding.
- In utf-8, the font has the characters you chose and the space, in a table of those characters only. Noto Sans at 20 pixels, for `0-ff`, is about 10 KB.
  - The screen shows a character such a font lacks as the font's first character. With the default `0-ff`, that is U+0000, empty and a pixel wide. When your characters start above the space, it is the space ([format.md, Fonts](format.md#fonts)).
  - With `--full-table`, the table has an entry for every code point up to U+FFFF instead. It is at least 655 KB, whatever characters it contains, and the command prints its size. The screen then shows a character the font lacks as nothing, half the font's height wide ([format.md, utf-8 fonts](format.md#utf-8-fonts)).

When your typeface file lacks a character the font should have:

- In a one-byte encoding, or in utf-8, the character is left out of the font, and the command warns you, with what the screen will show instead ([format.md, Fonts](format.md#fonts)).
- In a two-byte encoding, the character is empty, as wide as the font is tall, and the command warns you ([format.md, Two-byte fonts](format.md#two-byte-fonts)).
- A typeface file that has none of the characters, control characters aside, is rejected.

The command also fails if the folder already has a font of that name.

### From a font file

```
nxwright font app NotoSans16.zi
```

`font` can also add a ready-made font file, such as one from the Nextion Editor's font generator, after the folder's other fonts.

- A font stored for another rotation is turned to the folder's rotation, or to upright on the F series. nxwright can turn a font in any encoding, two-byte ones included ([format.md, Two-byte fonts](format.md#two-byte-fonts)).
- The font gets the name stored in its file, such as `NotoSans16`, unless you give another with `--name`. The name inside the file does not change.
- The command fails if the folder already has a font of that name, or if the file is not a font.

The font's encoding must be one of these:

- the folder's own encoding;
- ascii, in an iso-8859-1 folder. The Nextion Editor adds such fonts itself, for its stock keyboards;
- iso-8859-1, in a folder whose encoding Noto Sans does not cover, such as koi8-r, or in a utf-8 folder. Older nxwright keyboards used such fonts ([keyboard](#keyboard)). The command prints a warning that text beyond ascii will show garbled.

## keyboard

```
nxwright keyboard app keypad
```

`keyboard` adds one of nxwright's keyboard pages. In VS Code, "nxwright: Add a keyboard page" does the same. So does the Attributes section, when you set a component's `key` to a keyboard the folder lacks ([the extension's README](../editors/vscode/README.md)).

A component bound to a keyboard by its `key` opens the keyboard's page when it is released: 1 opens the full keyboard, 2 the numeric keypad, 3 the speed dial, and 4 Chinese input. The Nextion Editor adds its own pages for these, `keybdA` to `keybdAP`, and extracting keeps them as they are. nxwright has pages of its own for all four, with the same names:

- **keyboard** (`keybdA`) fills the screen: the text and cancel (X) above four rows of keys. Its mode key switches the letter keys between small letters, capitals, and numbers and signs.
- **keypad** (`keybdB`) is a panel in the middle of a page without background, so that the caller's page shows around it: digits, a minus sign, a point, delete, and OK.
- **speed-dial** (`keybdC`) is a panel too. A group key, such as "abc", shows its characters on four choice keys, and a tap on one types it. Its mode key switches the groups to capitals, then to digits, which type at once.
- **chinese-input** (`keybdAP`) types Chinese from pinyin. Type a syllable, such as `mei`, and six of its characters appear above the letters. Use `<` and `>` to see more, and tap one to type it. Delete removes the syllable's last letter, or else the last character. The mode key switches between pinyin (中), small letters, capitals, and numbers and signs.

Like the Nextion Editor's own keyboards, each one works with the component that opened it:

- A keyboard reads the caller's `txt`, up to its `txt_maxl` bytes, and hides the text when `pw` is 1. It reads a number or an xfloat as its digits.
- OK writes the text back. Cancel leaves the caller as it was.
- A keyboard takes at most 100 bytes of the caller's text, so a longer text comes back cut.
- A number takes 11 bytes at most. A number typed past the screen's 32-bit range wraps when it is written back.

The pages the command adds are laid out for the folder's screen, at its rotation, in the colours of nxwright's demo. They are ordinary files in the folder, and you can change them. See [Keyboards](simulator.md#keyboards) for what the screen relies on.

### The keyboard's font

The command adds a font with each keyboard page: Noto Sans at the largest height whose labels fit the keys, named after the typeface and the height, such as `NotoSans24`. If the folder already has a font of that name, the keyboard uses that font as it is.

The font is in the folder's encoding:

- In utf-8, the font has U+0000 to U+00FF, the characters of iso-8859-1, which `font` also draws by default. Any other character in a caller's text shows as the font's first character, a gap of a pixel, and the command warns you.
- Where Noto Sans lacks some characters of a one-byte encoding, such as koi8-r's box-drawing characters, the font leaves them out, and the command warns you. A caller's text with them shows the font's first character, the space, in their place.
- In a two-byte encoding, such as gb2312 or big5, Noto Sans has none of the Chinese, Japanese, or Korean characters. A caller's text in them shows empty, and the command warns you. The font has room for every character of the encoding, so it is large, and the command prints its size.

To show those characters, add a font with the keyboard's font name, drawn from a typeface that has them, before you add the keyboard. The keyboard then uses that font.

A folder made with an older version of nxwright may have keyboard fonts in iso-8859-1, if the folder is in utf-8, koi8-r, a two-byte encoding, or another encoding that Noto Sans does not fully cover. nxwright keeps those fonts.

### The Chinese keyboard

The Chinese keyboard only works in a gb2312 folder. Its font needs Chinese characters, which Noto Sans does not have, so you choose one:

```
nxwright keyboard app chinese-input --typeface simsun.ttc
nxwright keyboard app chinese-input --font SimSun16
```

- `--typeface` draws the font from a typeface file with Chinese characters (`.ttf`, `.otf`, or `.ttc`), as large as the keys allow, up to 24 pixels. A font with every Chinese character is large: about 1.2 MB at 24 pixels. The command prints its size.
- `--font` uses a gb2312 font your folder already has.

To show a syllable's characters, tests and the simulator need the screen's pinyin table ([Chinese input](screen-code.md#chinese-input-pa_q-and-pa_txt)).

### What it rejects

- A folder that already has that keyboard: a page of any name marked as that system page, whether the Nextion Editor's or nxwright's.
- A folder with a page of the keyboard's name that is another page.
- A folder that already has 251 pages, the most the Nextion Editor can compile.

### With the Nextion Editor

- In the Nextion Editor, setting a component's `key` uses the keyboard page the project has, nxwright's included, and does not add its own.
- The Nextion Editor's "Reset system page", in the Page panel's menu, does replace nxwright's page with the Nextion Editor's stock keyboard, under the same name and locked. It also imports the two fonts the stock page uses, `24ascii` and `16ascii`.
- Extracting then brings the stock page and its two fonts into the folder, and `nxwright keyboard` fails on that keyboard, because the folder already has it.

## animation

```
nxwright animation app frame1.png frame2.png frame3.png --duration 100
```

`animation` makes an animation from pictures, one frame each, in order, and adds it after the folder's other animations ([Animations, videos, and sounds](source-folder.md#animations-videos-and-sounds)).

- `--duration`: how long each frame shows, in milliseconds. 50 by default.
- `--name`: the animation's name. By default, the first picture's.
- The pictures must all be the same size. They can be PNG, JPEG, BMP, or any other kind that Pillow, the picture library nxwright uses, can read. A GIF gives its first frame.
- The `.screen.gmov` file, which the screen plays, is made for the folder's rotation.
- You can give a `.gmov` file made with GmovMaker, the Nextion Editor's animation tool, in place of the pictures, as in `nxwright animation app blink.gmov`. The command keeps that file as it is, and makes the `.screen.gmov` file from its frames. The frames keep their own durations, so `--duration` is invalid with a `.gmov` file.

## video

```
nxwright video app intro.mp4 --size 320,240 --length 5
nxwright video app frame1.png frame2.png --rate 10
```

`video` makes a video from a video file or from still pictures, and adds it after the folder's other videos.

- `--rate`: frames a second, from 1 to 255. 12 by default.
- `--name`: the video's name. By default, the first source's.
- The video is made for the folder's rotation.

The command needs ffmpeg to cut a video file into frames, and fails without it. These options apply to a video file:

- `--start`: where to start, in seconds. By default, the video's start.
- `--length`: how long to take, in seconds. By default, to its end.
- `--size`: the frames' width and height, such as `320,240`. By default, the video's own.
- `--ffmpeg`: the ffmpeg program to use. By default, the one on the PATH.

Still pictures do not need ffmpeg. Each one gives a frame, in order, and they must all be the same size, of any kind Pillow reads ([animation](#animation)).

- A file of several frames, such as an animated GIF, counts as a video file.
- An MPO photo, which contains two views of one moment, counts as a still picture. Its first view is the frame.

## sound

```
nxwright sound app beep.wav
nxwright sound app alarm.mp3 --rate 16000 --mono
```

`sound` adds a sound after the folder's other sounds.

- `--name`: the sound's name. By default, the file's.
- A WAV file of PCM samples, 8 or 16 bits, mono or stereo, is taken as it is. An 8-bit file at 22050 samples a second goes through ffmpeg instead, because the Nextion Editor's compile rejects it.
- Any other sound file goes through ffmpeg, which makes its samples 16-bit. So does any file given `--rate` or `--mono`. Without ffmpeg, the command fails.
- `--rate`: the samples a second to convert to, from 8,000 to 48,000.
- `--mono`: converts to one channel. A sound with more than two channels at 22050 samples a second needs `--mono` or another `--rate`, because the Nextion Editor's compile rejects it.
- `--ffmpeg`: the ffmpeg program to use. By default, the one on the PATH.

## sd-picture

```
nxwright sd-picture logo.png icons/*.png --output sdcard --rotation 90
```

`sd-picture` writes an `.xi` file for each picture into the output folder, so that an external picture component can show it from the screen's SD card. The file is named after the picture and keeps its transparency ([format.md, Pictures for the SD card](format.md#pictures-for-the-sd-card)). PictureBox, the Nextion Editor's tool for SD card pictures, writes the same kind of file.

- `--output`: the folder to write in. It is made if it is missing.
- `--quality`: PictureBox's quality, one of `highest`, `very-high`, `high`, `middle`, `low`, and `very-low`. `very-high` by default.
- `--rotation`: the screen's rotation, in degrees. 0 by default.
- Pictures can be of any kind Pillow reads ([animation](#animation)).
- The command fails, and writes nothing, on a picture it cannot read, two pictures with the same name, or a file already in the output folder.

## remove

```
nxwright remove app picture icons/back
```

`remove` removes a picture, font, animation, video, or sound: its files, including a picture's source file, and its name in `app.toml`.

The command does not look for what still uses the resource, unless you give `--checked`. A removal can break your project in two ways:

- If a page file or code uses the resource by name, the folder no longer builds, and `nxwright check` reports the error.
- Every later resource of its kind gets an ID one lower. A number in your code or page files that gave one of those IDs now points to another resource, and `nxwright check` does not report it. To keep every ID, give `--keep-ids`.

Details:

- A file that cannot be deleted is listed, and stays, though `app.toml` no longer lists it.
- A folder that a picture's name made, such as `icons/`, stays, even when empty.

Options:

- `--keep-ids` puts a placeholder in the resource's place, so that no ID changes. The placeholder is an ordinary resource of the same kind, named `empty-slot-1`, or `empty-slot-2` and so on if that name is taken. It is as small as nxwright can make it: a picture of 2 by 1 pixels, a font of 12 pixels, an animation or a video of one such picture, or 10 ms of silence.
  - In a utf-8 folder, a placeholder font contains only the space. In any other encoding, it contains every character of the encoding, so it takes about 6 KB in a one-byte encoding, and about 135 KB in a two-byte one such as gb2312.
- `--checked` makes the command look for uses first. If the folder still uses the resource, the command lists each use it found, and fails without changing anything. The folder can use a resource by its name, or by a number from the resource's ID to the last ID of its kind. The command looks for these uses:
  - by name, wherever a code editor's Find All References finds it;
  - in a page file, an attribute of its kind, written there or left to the defaults, such as a text's `font` of 0;
  - in code, a number written there or given by an nxlang constant, assigned to such an attribute or compared with it (`p0.pic=2`);
  - in code, the picture of `pic`, `picq`, `xpic`, or of `xstr`'s background while its `sta` is 0 or 2, the font of `xstr`, or the sound of `play`.

  Details of `--checked`:
  - A number that code computes, or keeps in a variable, as in `p0.pic=n0.val`, is not found.
  - A path to the picture's file in another SVG picture, as in `<use href="normal.svg#home"/>`, is not found either. After the removal, `nxwright check` reports that path ([SVG pictures](source-folder.md#svg-pictures)).
  - The command also fails on a folder whose checks find an error, since the error could hide a use.
  - With `--keep-ids`, the command fails only if the folder uses the resource itself, by its name or by its own ID.
- `--report` changes nothing, and prints as JSON what removing the resource would affect: its ID, the folder's encoding, whether it is the last of its kind, the names of the later ones, and each use, by name or by number, of the resource itself or of a later one. The report is printed even when the folder uses the resource.

### A page

```
nxwright remove app page settings
```

Removing a page works just like removing a resource, with the same options. The command deletes the page's page file, its `.nx` file, and its name in `app.toml`. A file the page includes stays, since other pages may include it too.

- Code that still uses the deleted page by name, as in `page settings`, no longer builds, and `nxwright check` reports it.
- With `--checked`, the command fails if the folder still uses the page by name, or by a number that gives its ID or a later page's ID. The command finds those numbers where they are the argument of `page`, as in `page 2`, and where they are assigned to `dp` or compared with it. Uses in the page's own files don't count, since they are deleted with the page.
- The command fails for the folder's only page. With `--checked`, it also fails if the folder would not build without the page.
- `--keep-ids` leaves a blank page in the deleted page's place, named `empty_slot_1`, or `empty_slot_2` and so on if that name is taken. To use the blank page, rename it and add components.

## replace

```
nxwright replace app picture logo new-logo.png
nxwright replace app font NotoSans20 NotoSans-Bold.ttf
```

`replace` puts a new picture, font, animation, video, or sound in the place of the one you name. The new one keeps the old one's ID, and its name unless you give `--name`, so your code and page files still point to it.

`replace` takes the files and options of the command that adds that kind, such as [font](#font). Settings you leave out are taken from the current resource:

- A font drawn from a typeface keeps its height and smoothing, and in a utf-8 folder its characters. To change the smoothing, give `--smoothing` or `--no-smoothing`.
- An animation keeps its frames' duration.
- A video keeps its frame rate, and its size when you give a video file to cut.

Details:

- A font file (`.zi`) is used as it is, and takes no settings.
- A placeholder that [remove](#remove) `--keep-ids` left, such as `empty-slot-1`, has no settings to keep. To replace a placeholder font with one drawn from a typeface, give `--height`.
- `--name` gives the new resource another name, for example to specify what replaces a placeholder. The command does not change uses of the old name, so if a page file or code still uses it, the folder no longer builds. To change those uses too, [rename](#rename) the resource first.
- `--checked`, with `--name`, makes the command look for uses of the old name first. If the folder still uses it, the command fails without changing anything.
- `--settings` prints, as JSON, the settings that would be kept, and changes nothing.

## rename

```
nxwright rename app picture picture-0012 logo
nxwright rename app page settings config
```

`rename` renames a page, picture, font, animation, video, or sound, with its files and each use of its name that a code editor's Find All References finds in your page files and code. The page or resource keeps its place in `app.toml`, so its ID stays the same, and numbers in your code still point to it.

Details:

- A change of letter case alone, such as `logo` to `Logo`, is a rename too.
- A name in another folder, such as `icons/logo`, makes that folder. The old folder stays, even when empty.
- `rename` does not change paths inside SVG <use> statements. A path to a renamed picture's file stops working, and so does a relative path inside a picture that moves to another folder. `nxwright check` then reports each path you need to fix ([SVG pictures](source-folder.md#svg-pictures)).
- A page's new name must be one that [new-page](#new-page) would accept.
- `rename` does not change your Python tests or launch configurations, so update any that use the page's old name.
- The command fails and changes nothing if another page, or another resource of the same kind, has the new name in any letter case.
- The command does not check that the folder still builds, unless you give `--checked`. If the rename causes an error, such as a new name that a component already has, `nxwright check` reports the error.
- `--checked` makes the command check the folder for errors, both before the rename and with the rename's changes applied. If either check finds an error, the command fails without changing anything. An error before the rename counts because it could hide a use of the name.

## device

```
nxwright device app --screen NX4832T035 --rotation 90 --encoding utf-8
nxwright device app --brand TJC
```

`device` changes the folder's screen model, its rotation, its character encoding, or any of them. With `--brand`, it switches the folder to a screen of the other brand, Nextion or TJC ([A screen of the other brand](#a-screen-of-the-other-brand)).

### A new screen

- Each page takes the new screen's size, at its rotation: each page file's `w` and `h` change.
- Every component keeps its place and its size.
- Switching to a screen of the other brand, such as a TJC screen in place of a Nextion one, changes the folder in the same way, whether you give the screen with `--screen` or choose it with `--brand`. The build writes that brand's marks in the project file, and a page file's `header_21` gets that brand's letter ([source-folder.md](source-folder.md)).
- Pictures, animations, and sounds stay as they are. The build makes the pictures' screen copies for the series and the rotation, and the Nextion Editor makes an animation's `.screen.gmov` file again when it compiles.
- For a picture whose file is of a type nxwright does not decode, the folder keeps the project's screen copy, such as `pictures/logo.screen` ([source-folder.md](source-folder.md#layout)). The command makes that screen copy again from the pixels it contains, in the new screen's format and rotation. If the picture is partly transparent, and the new screen's format cannot store transparency, the command stops and writes nothing. The Nextion Editor blends such a picture with white, working from the picture's file, and nxwright cannot decode that file.

### A screen of the other brand

In a folder for a Nextion screen, `--brand TJC` lists the TJC screens that have the same size in pixels, and asks which one to switch to. `--brand Nextion` does the same the other way round. When some of these screens also have the same diagonal, only those are listed. Screens whose series behaves like yours come first, marked `same series`. `--brand` cannot be combined with the other options.

- If the other brand has no screen of the same size, `device` offers those of the closest bigger size. If none is as big as yours, it offers the biggest ones.
- Before writing anything, `device` lists the errors the build would report on the screen you chose, and the components that would reach past its edges. Only some series report a component past the edge as an error ([What a series refuses](build-rules.md#what-a-series-refuses)), so on the other series, the list of those components is the only warning you get.
- If `device` cannot switch to the screen you chose, for example because a picture is partly transparent and the new screen cannot store transparency, you can choose another.
- `decompile` marks a component `undecoded = true` when nxwright does not know its type, and `device` fails on a folder with such a component. Remove the component, or replace it with one nxwright knows, before you switch.

Without a terminal, such as in a script, `device --brand` writes nothing, and lists the screens to choose from. Pass one of them with `--screen`.

### A new rotation

- Each page takes the screen's size at the new rotation, as for a new screen.
- Each font stays as it is, because the Nextion Editor accepts a font stored for any rotation, and turns it when it compiles ([format.md, Rotation](format.md#rotation)).
- A picture's `.screen` file is made again, as for a new screen.
- Each video is made again from its own frames, because the build and the Nextion Editor's compile both reject a video made for another rotation, and nxwright does not keep a video's source. This is the slowest step, and coding the frames again loses a little quality.

### A new encoding

The command converts each font to the new encoding, keeping each glyph under its character ([format.md, Fonts](format.md#fonts)). It does this because a source folder keeps its texts as characters, which the build stores in the folder's encoding. The Nextion Editor differs: it changes only the encoding, so each text keeps its bytes, and each font keeps its encoding.

- A character the new encoding lacks is left out, and so is a character below the space in a one-byte font, which starts at the space. The command lists these characters.
- A font converted to a two-byte encoding, such as gb2312 or big5, has every position of its table. Each of its characters goes to its position, and the other positions are empty, as wide as the font is tall ([format.md, Two-byte fonts](format.md#two-byte-fonts)).
- A font in an extra encoding that the folder accepts, such as a keyboard's iso-8859-1 font in a utf-8 folder, stays as it is if the new encoding accepts that font too.

### After the change

The command then runs the same checks as `nxwright check`, and lists each error that will now stop the build, for you to fix, such as:

- a component past the edge of a smaller screen, because components keep their places;
- a type, choice, attribute, or line of code the new series rejects ([What a series refuses](build-rules.md#what-a-series-refuses));
- a text the new encoding cannot store.

Keyboard pages nxwright made stay laid out for the old screen, like any other page.

## upgrade

```
nxwright upgrade app
```

`upgrade` converts a source folder made by an older version of nxwright to the current format, in place. nxwright rejects a folder in an older format until it is upgraded, and a folder in a newer format needs a newer nxwright ([app.toml](source-folder.md#apptoml)).

## language

```
nxwright language app nxlang
```

`language` switches a folder in strict Nextion syntax to nxlang ([language.md](language.md)). nxlang reads `a+b*c` as `a+(b*c)`, where the Nextion Editor computes `(a+b)*c`. So the switch rewrites every line that the two would read differently, with the parentheses that keep the Nextion Editor's meaning, then changes the `language` line in `app.toml`.

- Switch only this way, never by editing `app.toml`.
- The command writes nothing if any code would not build to the same project, or would not build in nxlang ([language.md](language.md)).

## password-hash

```
nxwright password-hash "my password"
```

`password-hash` prints the `password_hash` value for a password: the hash the Nextion Editor stores in a project. Use it in `app.toml`'s `password_hash`, or a page's `lock_password_hash`, so that the password itself stays out of the folder ([app.toml](source-folder.md#apptoml)).

The password must be ASCII. The Nextion Editor hashes other characters in Windows' code page, whatever the project's encoding, and may then reject the password when the project is opened.

## defaults

```
nxwright defaults sample.HMI defaults.toml
```

`defaults` writes a defaults file from a sample project. The sample project has one page, with one newly added component of each type, left as the Nextion Editor created it ([Component defaults](source-folder.md#component-defaults)).

## lsp

```
nxwright lsp
```

`lsp` runs nxwright's language server, which answers a code editor's questions about source folders, such as where a name is defined. It uses the Language Server Protocol over its standard input and output. A code editor starts it, and [nxwright's VS Code extension](../editors/vscode/README.md) does this for you.

## mcp

```
nxwright mcp
```

`mcp` runs nxwright's MCP server, which lets an AI agent, such as Claude Code, run your app and use it: tap the screen, let time pass, and see what the screen shows. It uses the Model Context Protocol over its standard input and output. The agent starts it itself ([Letting an agent drive your app](mcp.md)).

## Other commands

- `dump`, `import`, `write`, and `page` work on dumps: a project file written out as text ([dumps.md](dumps.md)).
- `test` runs your tests ([testing.md](testing.md)).

## Output for programs

`compile`, `upload`, and `ports` take `--json`, for programs such as nxwright's VS Code extension. Each then prints one JSON object per line, and its messages for people go to standard error. `compile` and `upload` never prompt with `--json`: give `--download` to allow a download, and `--yes` to upload. The objects are:

- `compile`:
  - `{"event": "download", "done": ..., "size": ...}`, in bytes, as a download goes on;
  - `{"event": "firmware-missing", "version": "1.68.2"}`, when nothing on your computer has the firmware, and `--download` was not given;
  - `{"event": "compiled", "tft": ..., "project_file": ..., "firmware_source": ..., "warnings": [...]}`, once the files are written. `project_file` is `null` without `--project-file`.
- `upload`:
  - `{"event": "found", "file": ..., "size": ..., "file_model": ..., "port": ..., "screen": ..., "screen_rate": ..., "takes_every_rate": ..., "upload_rate": ..., "warnings": [...]}`, once the screen is found;
  - `{"event": "cancelled", "reason": ...}`, when the command cancels the upload, and then exits with 1. If the file fails its checks, this is the only object printed, because the port is never opened. Otherwise it is printed after the `found` object;
  - `{"event": "skipped", "bytes": ...}`, when the screen skips what it has;
  - `{"event": "progress", "sent": ..., "size": ...}`, after each packet;
  - `{"event": "uploaded"}`, once the whole file is sent.
- `ports`: `{"port": ..., "description": ...}` for each port, with `""` for no description.
