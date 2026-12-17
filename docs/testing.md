# Testing your app

nxwright can run automated tests of your screen's code on your computer. A test compiles a page of your source folder, and runs its events starting from the values you give. Then it checks the values they leave, what they sent on the serial line, or which page they opened.

Tests are ordinary Python `unittest` tests, which run in seconds and work on any continuous integration server.

## A first test

```python
import unittest

from nxwright.testing import SourceFolderRunner

# Runs the code of the source folder "app".
SCREEN = SourceFolderRunner("app")


class SettingsPageTest(unittest.TestCase):

    def test_save_writes_the_step(self):
        # On the page "settings", run the page's load event, then release the
        # button "save". The number "step" starts at 5.
        values = SCREEN.run("settings", [("settings", "load"), ("save", "up")],
                            {"step.val": 5})
        # The text "stepText" now shows the step.
        self.assertEqual(values["stepText.txt"], "5")
        # Saving went back to the page "main".
        self.assertEqual(values["page opened"], "main")
```

`run` compiles the page `settings`, then runs the events in the order given: here, the page's Preinitialize event, then the Touch Release event of its component `save`.

Values use the same names as your code: `step.val`, `stepText.txt`, `sys0`.

## Running tests

Put your tests in a folder of their own, in files named `test*.py`. Then run them:

```
nxwright test <folder> [-k <pattern>] [--list] [--report <file>] [--update-goldens]
```

- The folder is the top of the import path, so a test can import the folder's other modules by name alone, and shared helpers can live in a module beside the tests.
- `-k` runs only the tests whose name matches the pattern. You may give it more than once.
  - Plain text matches anywhere in the name: `-k fahrenheit` runs `test_fahrenheit` and `test_choosing_fahrenheit_then_celsius`.
  - If the pattern contains `*`, it must match the whole name, `module.Class.method`, and `*` stands for any text: `-k "test_home.*"` runs every test in `test_home.py`.
- `--update-goldens` writes the golden pictures that your tests compare the screen with ([Comparing with golden pictures](#comparing-with-golden-pictures)).
- The command exits with 1 when a test fails.
- You get an error if the folder has no tests, or if no test matches `-k`.

Two options let a code editor or another tool run your tests and read the results:

- `--list` prints the ID of each test that would run, such as `test_home.TargetTest.test_raising_holds_the_target`, without running any.
- `--report <file>` also writes each test's result to the file, as JSON:
  - `id`;
  - `outcome`: `passed`, `failed`, `error`, or `skipped`;
  - for a test that did not pass: its `message`, and the `file` and `line` of the test's code where it stopped.

## The values a run starts from

A run starts from:

- the `values` you give;
- the `int` variables of `program.nx`, each at the starting value the build writes for it, or 0;
- the hidden variables that the nxlang compiler adds, at 0 or `""`;
- `dp`, the current page's number.

If the code reads a value that you did not give, the run stops with the error `ValueNotGiven`, even if your page file would normally set that value. The error gives the file and the line of the code that read the value:

```
/home/me/thermostat/app/pages/lib/room.nx:50 (minutesNow): rtc3 has no value. In a test, give it in the run's values
```

If you pass `blank_fields=True`, every `.val` and `.txt` of a component that the code uses, and that you did not give, starts at 0 or `""` instead of stopping the run. You must still give any system variable that the code reads, such as `dim` or the clock's `rtc3`.

nxwright uses the page file for two things:

- To know each component's type, so that a test can ignore what the simulator ignores, such as a file stream's position below 0.
- To work out the attributes of list components as your code changes them ([Lists](#lists)), and to run a data record's methods.

## What a test can check

`run` returns the values the events leave, with each component's value under the same name as in your code. What the code does outside the page is recorded among them too, under names that no component can have:

| Value | What it contains |
| --- | --- |
| `"page opened"` | The page that a `page` command opened. |
| `"vis <name>"` | Whether a `vis` command showed (1) or hid (0) `<name>`. `<name>` is the component's name, even where the code gave its ID. |
| `"touch <name>"` | Whether a `tsw` command turned `<name>`'s touches on (1) or off (0). `<name>` is the component's name, even where the code gave its ID, or 255 for every component. |
| `"sent"` | What `prints`, `printh`, and `rdfile` sent on the serial line, as a list. An `rdfile` is recorded as `("rdfile", bytes)`. |
| `"replies"` | What the screen sent in answer: `("get", value)`, `("sendme", page number)`, and `("rept", bytes)`. |
| `"serial buffer"` | The bytes of the buffer of protocol reparse mode, which `u[]`, `usize`, `ucopy`, and `udelete` read and change. To start with bytes in it, give them in the run's values, with `recmod` set to 1 ([Protocol reparse mode](screen-code.md#protocol-reparse-mode-u-usize-ucopy-and-udelete)). |
| `"waveform"` | The points `add` put on a waveform, and the channels `cle` cleared, in order: `("add", id, channel, value)` and `("cle", id, channel)`. |
| `"painted"` | What drawing commands painted, in order. Each entry is the command and its computed arguments, such as `("fill", 0, 0, 50, 50, 63488)`. |
| `"file contents"` | The files on the SD card and in `ram/`, as `{path: bytes}`. You may give them. Without them, the card and `ram/` start empty. |
| `"existing"` | Paths that `findfile` and `finddir` find, besides the files of `"file contents"`. You give it. |
| `"open file <name>"` | The file that the file stream `<name>` has open. |
| `"file commands"` | The commands that changed files, in order. |
| `"file errors"` | The file commands the screen ignored, in order, as `(command, path)`. For example, a read or write past the file's end, a read or write with no file open (its path is `None`), a `newfile` whose size is not a number or is below 0, and a `twfile` the screen rejected. When code sets a data record's `path` to a file it cannot open, the entry is `("open", path)` ([Data records](screen-code.md#data-records)). |
| `"data files held"` | The files data records keep open, as `{file: (page, data record)}`. The first data record to open a file keeps it ([Data records](screen-code.md#data-records)). |
| `"data records shut out"` | The data records that could not open their file, as `{(page, data record): True}`. These data records do not read any records until they open a file. |
| `"data records given a path"` | The data records whose `path` was set by code, as `{(page, data record): True}`. A data record whose `init` is 1 does not open a file until code sets its `path`. |
| `"played files held"` | The files that videos and sounds keep open, as `{video or sound: file}`. A test does not play videos or sounds, so this value is only there when the test sets it. |
| `"file browser listings"` | What each file browser lists, as `{(page, file browser): [names]}`. A folder's name ends with `/`. A file browser's `val` picks an entry from this list. |
| `"combo box choices"` | Each combo box's last `val` within its items, as `{(page, combo box): number}`. |
| `"component errors"` | Each `click`, `vis`, `tsw`, or `ref` whose ID does not match any object of the page, in order, as `(command, argument as written)`. |
| `"refusals"` | Each other line the running screen ignored, in order, as `(return code, line as written)`. For example, a number its attribute does not take ([screen-code.md](screen-code.md#numbers-an-attribute-takes)). |
| `"eeprom"` | The EEPROM's 1024 bytes. You may give them. Without them, the EEPROM starts empty. |
| `"eeprom accesses"` | Each `wepo` and `repo`, in order: `("wepo", address, bytes written)` and `("repo", address, value read)`. |
| `"gpio"` | `cfgpio`, as `("cfgpio", pin, mode, component)`, and each write and read of `pio0` to `pio7`, `pwm4` to `pwm7`, and `pwmf`, as `("write", name, value)` and `("read", name, value)`. |
| `"rand"` | The value that reading `rand` gives. You give it. |
| `"rand range"` | What `randset` set. |
| `"reset"` | 1, once `rest` ran. |
| `"text limits"` | Limits for texts whose size the page files do not give, as `{"t0.txt": bytes}`: a `txt_maxl`, or the limit of another attribute such as `path_m`. You give this value, and the test uses it along with the limits in the page files. |
| `"other commands"` | The commands that a test records without running them, and `move`, in order. Each entry is the command and its arguments. |

`print` is recorded in `"sent"` as `prints` with a length of 0, because it sends the same bytes. In nxlang, a `print` of joined texts prints each part in turn, so it is recorded as one send for each part.

See [How nxwright runs Nextion code](screen-code.md) for how each command runs and what it records.

## What a test does not do

- Nothing runs by itself. A timer's event or a touch runs only when the test lists it in `events`.
- Nothing is drawn. Drawing commands are recorded, and attributes that change the look, such as `pco` or `pic`, are values like any other.

To run the app as a whole in a test, with its timers and touches, use `AppSimulation` ([Testing the whole app](#testing-the-whole-app)). To watch it run, use the simulator ([Simulating your app](simulator.md)).

## Testing the whole app

```python
from nxwright.testing import AppSimulation

app = AppSimulation("app")
app.tap("b0")
app.wait(2)
self.assertEqual(app.page, "settings")
self.assertEqual(app.value("t0.txt"), "Hello")
```

`AppSimulation` runs your whole app inside the test, the same way the simulator runs it: `program.nx`, changes of page, the timers, and the touches. The app's time passes only when the test waits, so a wait of several minutes takes a moment, and a test goes the same way every time.

`AppSimulation("app")` starts the app of the source folder `app`. With `page="settings"`, the app starts on that page, without running `program.nx`.

| Member | What it does |
| --- | --- |
| `tap(component)` | Presses a component, then releases it. |
| `press(component)` | Presses a component at its middle, and holds it. |
| `release()` | Ends the touch that is held. |
| `press_at(x, y)` | Presses the screen at a place, and holds it. |
| `move(x, y)` | Moves the touch that is held. |
| `wait(seconds)` | Lets the app's time pass. The timers run meanwhile. |
| `send(instruction)` | Runs an instruction the way the screen runs one from its serial line, such as `page settings`. |
| `value(name)`, `values(names)` | Returns a value by the name your code uses, such as `t0.txt`, or several at once. |
| `page` | The name of the page shown. |
| `components()` | Returns the components of the page shown, each with its name, type, place, and whether it shows. |
| `screen()` | Returns what the screen shows: its `text`, its `page`, and a picture of it as `png`. |
| `compare_screen(golden)` | Compares what the screen shows with a picture of it saved earlier ([Comparing with golden pictures](#comparing-with-golden-pictures)). |
| `log()` | Returns the lines of the log, the same ones as the simulator's log ([The log](simulator.md#the-log)). |
| `set_input(pin, level)`, `set_inputs(levels)` | Sets the levels at the GPIO pins. |
| `start_generator(settings)`, `stop_generator(number)`, `generators()` | Starts, stops, and lists signal generators ([The signal generator](simulator.md#the-signal-generator)). |
| `fill_waveform(page, waveform, channel, points)` | Sends a list of points to a waveform's channel in one call, as `add` instructions from the serial line. If the page is not shown, the call fails, unless you pass `wait_for_page=True` to send the points when it opens. With `every_open=True`, they are sent again each time the page opens. |
| `start_again()` | Starts the app again, the way a reset of the screen does. |

- You give a component by the name your page's code uses, such as `b0`, or as a `ScreenObject` of `mcu.screen_objects` ([Pages and components by their IDs](mcu-emulator.md#pages-and-components-by-their-ids)). The call fails for a component that is not on the page shown, that has no place on the screen, or that is hidden.
- The screen accepts one touch at a time, so a press fails while another touch is held. Call `release` first.
- The screen's real-time clock starts at your computer's time. Check only what does not depend on the time of day, or set the clock first, with `rtc0` to `rtc5`.

A test in another language can drive your app the same way, through `nxwright simulate` ([simulate](commands.md#simulate)). For a firmware in C++, nxwright has a test library ([Testing your firmware](mcu-cpp.md#testing-your-firmware)).

### Comparing with golden pictures

```python
from nxwright.testing import AppSimulation, ComparedArea

app = AppSimulation("app")
app.send("page settings")
comparison = app.compare_screen("tests/goldens/settings.png")
self.assertTrue(comparison.passed, comparison.summary)
```

A golden picture is a PNG of the screen that a test saved earlier. `compare_screen` compares what the screen shows with it, and the test fails when the page looks different, for example after a merge put an old version of a picture back. The demo has such a test for each of its pages, in `examples/thermostat/tests/test_golden_pictures.py`.

To write the golden pictures, run your tests with `--update-goldens`:

```
nxwright test tests --update-goldens
```

With the option, each call to `compare_screen` first saves the screen as its golden picture, and leaves alone a golden picture whose pixels have not changed. Without the option, a test fails if its golden picture is missing. If you run your tests some other way, set the environment variable `NXWRIGHT_UPDATE_GOLDENS` to 1 instead. Look at the new pictures before you commit them.

The comparison looks only at the pixels, so two PNG files with the same pixels match even if their bytes differ. Two limits set how much drift it allows:

- `max_level_difference`: a pixel has changed when its red, green, or blue differs by more than this many levels, on a scale of 0 to 255. The default, 2, allows for the small changes that a new version of Pillow can make where colours are blended or shapes smoothed.
- `max_changed_pixels`: how many pixels may change. The default is 0.

To set other limits on a part of the screen, add a `ComparedArea` to `areas`, with either a `component`, by its name or its ID, or a `rectangle`, as (x, y, width, height). Every limit must be met, so an area can be stricter than the whole screen, but not looser.

```python
comparison = app.compare_screen(
    "tests/goldens/home.png", max_changed_pixels=20,
    areas=[ComparedArea(component="roomText", max_level_difference=0),
           ComparedArea(rectangle=(0, 400, 800, 80))])
```

To set two pairs of limits on the whole screen, such as at most 100 pixels that differ by more than 2 levels and at most 5 that differ by more than 40, give the second pair to a rectangle that covers the screen.

To leave out a part of the screen that your test cannot hold still, such as a clock or an icon that changes with a sensor's reading, list it in `left_out`, by a component's name or ID, or as a rectangle:

```python
comparison = app.compare_screen("tests/goldens/home.png", left_out=["clock", (700, 0, 100, 40)])
```

An area still checks every pixel in its box, including the parts left out. To check a part more loosely than the rest of the screen, leave it out and give it an area of its own. With `--update-goldens`, nxwright leaves a golden picture alone if it differs only in parts left out that no area checks.

While nxwright draws a page, it notes what it could not draw the way the screen would, such as a text whose font is missing, and a few problems in your project that the screen shows too. Each note fails the comparison, unless you pass the flag for its kind:

| Flag | The note it allows |
| --- | --- |
| `allow_missing_characters` | A font lacks some characters of a text. The screen and the picture both show the font's first character in their place, or a blank space if the font has none. |
| `allow_font_encoding_mismatch` | A font is in another encoding than the project's. The screen and the picture both show other characters than the text's. |
| `allow_stand_in_fonts` | A text's font is missing or cannot be read, or the text cannot be written in its font. The text is drawn in an ordinary font, or not drawn. |
| `allow_missing_media` | A picture, a video, or an animation is not in the project, or cannot be read. |
| `allow_undrawn_components` | A picture or a text is too large to draw, or a QR code's text cannot be made into a QR code. |

With `--update-goldens`, a page with a note still gets its golden picture, but the test fails on the note.

To see what changed, pass a folder, such as `differences="tests/differences"`. When the comparison fails, it writes two pictures into that folder: the screen, as `settings.screen.png`, and a faded copy of the screen with each changed pixel in magenta and the parts left out in grey, as `settings.changes.png`. The pictures are named after the golden picture's file name alone, so two golden pictures with the same name in different folders would write over each other's pictures. Give each folder of golden pictures its own folder of differences.

- A page that shows the time needs its clock set first, with each of `rtc0` to `rtc5`, such as `app.send("rtc3=7")` for 7 o'clock. If nothing else on the page depends on the time, you can instead leave out the component that shows it.
- A relative path starts from the folder you run the tests in. To keep the golden pictures beside your test file, build their path from `Path(__file__).parent`.
- The pictures show the screen the way the Nextion Editor's simulator draws it, which may not be exactly what a real screen shows.

### The MCU's side

```python
app.line.timeout = 1
app.line.write(b"get t0.txt\xff\xff\xff")
reply = app.line.read_until(b"\xff\xff\xff")
```

A test can play the MCU itself. `app.line` is the screen's serial line, with the same members as the line of an MCU emulator ([The program](mcu-emulator.md#the-program)).

- A read that waits, and `app.line.sleep`, let the app's time pass, the same as `app.wait`.
- A read without a `timeout` fails if the screen sends nothing in 600 seconds of the app's time, so that a test cannot wait without end.
- `app.sent` has every byte the screen sent since the app started, and `app.received` every byte it received.

If your project has an MCU emulator, a test can run it beside the app:

```python
with app.emulator(emulator.main):
    app.wait(5)
    app.tap("heat")
    app.wait(5)
    self.assertEqual(app.value("outdoor"), 1250)
```

- `emulator.main` is the function that runs your emulator, the same one that `run_with_emulator` takes ([Testing the emulator](mcu-emulator.md#testing-the-emulator)). While the block lasts, `mcu.open` returns the app's line.
- The emulator runs while the test is inside `wait`, for that much of the app's time, and stands still while the test acts or looks. Each `wait` carries on from where the emulator was, so the emulator still knows what it learned earlier in the test.
- When the block ends, the line closes, and the emulator gets `mcu.LineClosed`. If it has not ended 10 seconds later, the test fails.
- An exception that the emulator raises is raised in your test, from the `wait` during which it happened, or at the end of the block.

### An error in your app's code

When your app's code stops with an error, such as a division by zero or a loop that does not end, the call that ran the code raises `AppCodeError`:

```
pages/home.nx:14 (tick.timer): the app's code stopped with an error: ZeroDivisionError
```

The error has these members:

| Member | What it is |
| --- | --- |
| `kind` | The name of the error's type, such as `ZeroDivisionError`, or `RefusedCode` for code that nxwright itself stops. |
| `file`, `line` | Where the code stopped, as a path within the source folder and a line. |
| `event` | The event or the function that contains the line, such as `tick.timer`. |
| `time` | The app's time when it happened, in seconds. |

The app stands still where the error happened, and the rest of that event does not run. Your test's next action lets the app go on. If the error is in the event of a press, the press stays held, so call `release` before the next touch.

### On your computer's clock

```python
with AppSimulation("app", real_time=True) as app:
    app.tap("b0")
    app.wait(2)
    self.assertEqual(app.page, "settings")
```

With `real_time=True`, the app follows your computer's clock, and runs at the same time as your test. Use real time to try your app with something that cannot follow a simulated clock, such as a firmware compiled for your computer. A test on real time no longer goes the same way every time. The calls are the same, so a test that does all its waiting with `app.wait` and the line's reads runs on either clock.

The screen's serial line can go to the MCU's program over TCP, in place of `app.line` and `app.emulator`:

- With `mcu_listen=7001`, the app listens on port 7001 of your computer for the MCU's program. With `mcu_listen=0`, your system picks a free port, and `app.mcu_address` gives its address.
- With `mcu_connect="127.0.0.1:7000"`, the app connects to a program that listens at that address.

Real time also changes how a test runs:

- `app.wait(2)` returns two seconds later, and the timers run by themselves meanwhile.
- The app runs on a thread of its own until you call `app.close()`. The end of the `with` block calls it for you.
- An emulator that `app.emulator` runs goes on at the same time as your test, and its `line.sleep` waits for real.
- An error in your app's code makes the app stand still, the same as on the simulated clock. If no call was running when the error happened, your next call raises it. After that, the app goes on at your next action, such as a touch or a wait. Reading the app, with `app.value` for example, does not make it go on, so you can read the app as the error left it.

## Lists

List components are file browsers, selects, sliding texts, combo boxes, and data records. The screen works out some of their attributes by itself, so a test does too.

Before your events run, a test opens the page and sets up its list components:

- File browsers list their folders.
- Sliding texts work out how far they scroll.
- Data records read their data files from `"file contents"`, the test's SD card. If a data record's file doesn't exist and its `mode` is 1, the test creates a new data file in `"file contents"`, with no records.

The test then sets the values you give again, so they replace anything it worked out.

When your code sets an attribute of a list component, the test updates the component's other attributes. Your code can then read the new values, and `run` returns them.

- **File browser.** Setting `dir` lists that folder, sets `val` to -1 and `txt` to empty, and updates `qty` and `maxval_y`. Calling `up()` goes to the folder above and lists it. Setting `val` sets `txt` to the name of the matching entry. The folders come from `"file contents"` and `"existing"`.
- **Select.** Setting `val` sets `txt` to the matching line of `path`.
- **Sliding text.** Setting `txt` or `font` updates `maxval_y`, using the font in your source folder. `val_y` stops at the limit that code may scroll it to.
- **Combo box.** Setting `val` sets `txt` to the matching item. If `val` is past the last item, the combo box goes back to the item chosen before.
- **Data record.** `val_y` stops 32 pixels past `maxval_y`, and `val_x` stops at `maxval_x`. Setting `format`, `hig`, `gdw`, or `gdh` updates `qty`, `txt`, and both `maxval`s from the data record's file in `"file contents"`.

## SourceFolderRunner

Your tests use a `SourceFolderRunner` to run your screen's code. Make one for your source folder, as in [A first test](#a-first-test).

To share one runner between your test files, make it in a module beside them. The demo's `tests/screen.py` does this:

```python
from pathlib import Path

from nxwright.testing import SourceFolderRunner

APP = Path(__file__).resolve().parent.parent / "app"
SCREEN = SourceFolderRunner(APP)
```

Each test file then imports it with `from screen import SCREEN`.

If your code types Chinese with `pa_q` and `pa_txt`, give the runner the screen's pinyin table: `SourceFolderRunner(<source-folder>, pinyin_table=<file>)`. The file can be either:

- `input.bin`, in the Nextion Editor's installation folder.
- Any TFT file, such as one you built from your project. Every TFT file contains a copy of the table. Use one on a computer without the Nextion Editor, such as a continuous integration server.

A test never looks for an installed Nextion Editor, so its result does not depend on the computer it runs on.

### `run(page, events, values=None, text=None, blank_fields=False)`

`run` runs `events` in turn, and returns the values they leave.

- `events` is a list of (component, event) pairs.
- Events are named as in `.nx` files: `load`, `loadend`, `down`, `up`, `unload`, `timer`, `slide`.
- `values` are the values to start from ([The values a run starts from](#the-values-a-run-starts-from)).
- `text` runs the page with other code in place of its `.nx` file.
- `blank_fields=True` starts every component's `.val` and `.txt` you did not give at 0 or `""`.

### `compile(page, text=None, blank_fields=False)`

`compile` returns each event's code in strict Nextion syntax, and the values `run` starts from. The result is shared between runs, so do not change it.

### What `run` and `compile` refuse

If the build would refuse a page's code, such as code using a component the page does not have, `run` and `compile` stop with an error before any event runs. The error starts with the file and the line of that code, such as `/home/me/thermostat/app/pages/home.nx:12:`.

`run` and `compile` do not check the components used by code given as `text`, because that code may be an older version, with components the page no longer has.

If nxwright refuses code while the code runs, such as a loop that does not end, the run stops with the error `RefusedCode` ([screen-code.md](screen-code.md#code-that-stops-the-run)), and your test shows as an error rather than a failure. The message of `RefusedCode` starts with the file and the line where the run stopped, then the event or function that contains the line, such as `/home/me/thermostat/app/pages/home.nx:12 (home.load):`.

### `run_code(code, values=None, include=None)`

`run_code` runs a few lines of nxlang. See [Testing nxlang functions](#testing-nxlang-functions).

### `events_from_text(text)`

Use `events_from_text` to compare a page with an older version of its code, such as a copy kept from before the page moved to nxlang. It takes the text of a `.nx` file that does not use nxlang, and returns each event's code in strict Nextion syntax. You can run that code with `EditorMachine` ([Running code directly](#running-code-directly)).

Because the text does not belong to a page, `events_from_text` refuses a line that uses the form `'&name&'` outside a quoted text ([build-rules.md](build-rules.md#name-an-attribute-of-the-events-own-object)).

### Compiled pages are cached

nxwright keeps each compiled page in memory until your tests finish, since compiling is the slow part of a test. If a test changes one of your source files, nxwright compiles the page again.

## Testing nxlang functions

Use `run_code(code, values=None, include=None)` to test a library's functions. It runs a few lines of nxlang as the only event of a page of its own, and that page includes the file `include`, relative to the `pages` folder.

```python
values = SCREEN.run_code("r.val = clamp(40, 0, 30)", {"r.val": 0}, "lib/numbers.nx")
self.assertEqual(values["r.val"], 30)
```

The demo's `tests/test_library.py` tests its library this way.

- `run_code` only works in a folder in nxlang, because only nxlang has functions.
- Code given to `run_code` is not checked for the components it uses, since its page has no components of its own.

## Debugging a test

nxwright's VS Code extension can debug both a test's own Python and the screen code it runs.

The tests of each folder named `tests` beside a source folder appear in Test Explorer, where you can run or debug them. You can also use the "Debug test" link above each test method.

The debugger runs the test first, and records each line of its Python and each statement of screen code it runs. You then move through the recording, so you can step backward as well as forward.

### Stepping

- You can set breakpoints on lines of `.nx` files, and of the Python files in the folder of tests.
- A step goes from one source line to the next, however many lines of strict Nextion syntax that line compiled into.
- You also step through the test's own lines, including `setUp`, `tearDown`, and the helper modules beside the test, but not nxwright's own code or the standard library.
- To enter the screen code, step into a line that calls `run`.
- Because the lines given to `run_code` do not belong to a file, you can only step through the functions they call.

### The Call Stack and Variables views

VS Code's Call Stack view shows the screen code above the test's own functions.

The Variables view groups the values into Locals, Page, Program, Outside the page, and Generated. Outside the page shows the recorded values, such as `sent` ([What a test can check](#what-a-test-can-check)), and Generated shows the variables the compiler adds. A list, tuple, or dict in the test's Python opens to its first 100 entries.

At a line of the test, the groups other than Locals show what the last run left. That is what the test's assertions read.

### Failures

The debugger stops on the line of a failing assertion, or on the statement where a run stopped with an error, such as a value the test did not set. This happens even while you are stepping over that line.

### Long tests

While it is being debugged, a test stops with an error if it runs more than a million lines and statements. Recording a test's Python also slows it down.

## Running code directly

`EditorMachine` runs code in strict Nextion syntax without a source folder. Use `EditorMachine` for advanced cases, such as comparing a page with an older version of its code ([`events_from_text`](#events_from_texttext)).

```python
from nxwright.testing import EditorMachine

machine = EditorMachine({"n0.val": 2})
values = machine.run(["n0.val=n0.val*3"])
```

`machine.run(lines)` runs a list of code lines, and returns the values. A line that nxwright cannot read, such as `sys0 = = 2`, stops the run with `UnreadableLine`, a kind of `RefusedCode`.

The other arguments of `EditorMachine(values, events=None, page=None, macros=None, pinyin_table=None)` are:

- `events` maps (component, `"down"` or `"up"`) to the code a `click` runs.
- `macros` maps a macro's name to (its code lines, `None`), which a `call` runs.
- `page` lets the code refer to its own page's components as `page.component.attribute`.
- `pinyin_table` gives the screen's pinyin table, as for `SourceFolderRunner`.
