# Writing an MCU emulator

On real hardware, a microcontroller (MCU) sits at the other end of your screen's serial line. An MCU emulator is a Python program that takes its place while your app runs in the simulator, so you can try the app without the hardware. The thermostat demo has one ([examples/thermostat](https://github.com/nixiewright/nxwright/tree/main/examples/thermostat)).

## Adding an emulator to a project

```
nxwright new-emulator app
```

`new-emulator` writes a first program to `mcu/main.py`, in a folder beside the source folder, and records the program's path in `app.toml` ([commands.md](commands.md#new-emulator)).

## The program

```python
from nxwright import mcu

END = b"\xff\xff\xff"
READY = b"\x88" + END

with mcu.open(listen=7000) as line:
    while True:
        message = line.read_until(END)
        if message == READY:
            line.write(b't0.txt="Hello"' + END)
```

This emulator sets the text of `t0` when your app starts. To know when, it waits for the screen to send "ready" ([Start-up and ready](simulator.md#start-up-and-ready)). The program that `new-emulator` writes has the same loop, with comments where your own code goes, and takes its port number from the command line.

`mcu.open(listen=7000)` waits for the simulator to connect to port 7000 of your computer, then returns the screen's serial line. The line carries bytes exactly as they are, so you add the FF FF FF that ends each instruction, and each message from the screen arrives with its own FF FF FF ([The serial line](simulator.md#the-serial-line)).

The line has the members of pyserial's `Serial` that an emulator needs, so code written for a serial port works on it unchanged:

| Member | What it does |
| --- | --- |
| `read(size=1)` | Returns the next `size` bytes the screen sent. |
| `read_until(expected=b"\n", size=None)` | Returns the bytes up to and including `expected`, and no more than `size` bytes if you give it. |
| `write(data)` | Sends `data` to the screen, and returns how many bytes it sent. |
| `in_waiting` | How many bytes a read would return without waiting. |
| `timeout` | How long a read waits, in seconds. `None`, the default, waits until the bytes have come, and `0` does not wait. |
| `sleep(seconds)` | Waits for `seconds` seconds. pyserial's `Serial` does not have this member. |
| `close()` | Closes the line. A `with` block closes it for you. |

- If `timeout` passes before a read has all its bytes, the read returns the bytes that have come, which may be none.
- When the simulation ends, a read or a write raises `mcu.LineClosed`. Catch it to end your program. If `nxwright simulate` runs your app without a test, an error in your app's code also ends the simulation ([From a terminal, without VS Code](#from-a-terminal-without-vs-code)).
- To wait, use `line.sleep` or a read's `timeout`, and do not use `time.sleep`. When a test runs your app and the emulator on a simulated clock, `time.sleep` still waits for real, and the simulated clock stands still meanwhile ([Testing the emulator](#testing-the-emulator)).
- Some of the screen's messages can contain FF bytes, so `read_until` may stop inside them. For example, the reply to a `get` of a number is 8 bytes long and can contain FF bytes, so read it with `line.read(8)`, or cut the bytes with `mcu.split_messages` ([Pages and components by their IDs](#pages-and-components-by-their-ids)).

## Pages and components by their IDs

```python
from nxwright import mcu

screen = mcu.screen_objects("app")
save = screen.component("home", "save")

with mcu.open(listen=7000) as line:
    line.write(mcu.set_attribute(save, "txt", "Save"))
    waiting = b""
    while True:
        waiting += line.read(line.in_waiting or 1)
        messages, waiting = mcu.split_messages(waiting)
        for message in messages:
            decoded = mcu.decode(message)
            if decoded == mcu.Touch(save, pressed=True):
                line.write(mcu.set_attribute(save, "txt", "Saved"))
```

This emulator changes the text of a button when the button is pressed.

The screen knows a page or a component by its ID, and a touch arrives as the page's ID and the component's ID ([Sending the component's ID](simulator.md#sending-the-components-id)). An ID typed into the emulator's code can become wrong when you add, remove, or move a component. `mcu.screen_objects` reads the IDs from your source folder, and gives you each page and each component as a `mcu.ScreenObject`, which has its page's ID and its own ID. `nxwright generate` writes the same IDs for a firmware ([commands.md](commands.md#generate)), and the C++ library has the same functions ([mcu-cpp.md](mcu-cpp.md)), so you can write an emulator and a firmware the same way.

| Name | What it does |
| --- | --- |
| `screen_objects(source_folder)` | Reads the source folder, and returns its pages and components. |
| `screen.page(name)` | Returns a page. |
| `screen.component(page, name)` | Returns a component of a page. |
| `set_attribute(object, attribute, value)` | Returns the instruction that sets an attribute to a whole number or to a text, such as `p[0].b[3].txt="Save"`, with its FF FF FF. |
| `get_attribute(object, attribute)` | Returns the instruction that reads an attribute, such as `get p[0].b[3].txt`, with its FF FF FF. |
| `split_messages(data)` | Cuts the bytes that the screen sent into whole messages. Returns the messages, and the bytes that come after them. |
| `decode(message)` | Decodes a message into a `Touch`, a `PageShown`, a `Number`, a `Text`, or an `Other`. |
| `END` | The FF FF FF that ends each instruction and each message. |

- A page or a component is found by its `mcu_name`, or by its `name` if its page file gives no `mcu_name` ([Page files](source-folder.md#page-files)). The names are plain text here, so a name such as `b 0` works too.
- A `ScreenObject` has `page` and `id`, the two IDs. One that `screen_objects` returned also has `name`, the name on the screen, and `text_size`, the most bytes its text can have, or `None` for an object without a text. Two `ScreenObject`s with the same IDs are equal.
- `screen_objects` raises `NxwrightError`, which is a `ValueError`, for a folder that makes `nxwright generate` fail, such as one where two components of a page have the same name for MCU code.
- `set_attribute` writes a text in the project's encoding. It adds the backslashes that the screen needs before a `"` or a `\`, and writes a carriage return followed by a line feed as `\r`, the screen's escape for that pair.
- A text whose bytes contain FF FF FF raises `ValueError`, because the screen would end the instruction at those bytes.
- The attribute's name is not checked. If the component does not have that attribute, the screen answers with its own error.
- While the screen shows another page, an instruction reaches a component only if the component has global scope ([The arrays `p[]` and `b[]`](screen-code.md#the-arrays-p-and-b)).
- `decode` raises `ValueError` for bytes that are not one whole message.
- An emulator that calls `screen_objects` also needs the packages that nxwright depends on ([Running the emulator](#running-the-emulator)).

`decode` returns one of these:

| Type | The message | Members |
| --- | --- | --- |
| `Touch` | A component was pressed or released, and its event sends its ID. | `object`, and `pressed`: `True` for a press, `False` for a release |
| `PageShown` | The page that the screen shows, in reply to `sendme`. | `page` |
| `Number` | A number, such as the reply to a `get` of a number. | `value` |
| `Text` | A text, such as the reply to a `get` of a text. | `data`, the text's bytes in the project's encoding |
| `Other` | Any other message, such as the screen's "ready", whose code is 0x88. | `code`, the message's first byte, and `data`, the bytes between that byte and the FF FF FF |

## Running the emulator

The emulator needs nxwright installed in the Python environment that runs it. It needs the packages that nxwright depends on only if it calls `mcu.screen_objects`, because the rest of `nxwright.mcu` loads only Python's standard library.

### Started with the simulation

In VS Code, a simulation whose MCU port is Emulator starts the project's emulator. A project that has an emulator starts its simulations with that port, unless you chose another port for the project earlier, or set one in the Simulator settings ([The port a simulation starts with](simulator.md#the-port-a-simulation-starts-with)).

- VS Code needs the Python Debugger extension to start the emulator, and runs it with the Python interpreter selected in VS Code.
- When you debug the simulation, the emulator is debugged too, so breakpoints work in its code.
- Your app waits up to 10 seconds for the emulator to connect before the app starts, so that the emulator receives the start-up code and "ready". You can change that time with `wait` in the `[mcu]` table of `app.toml` ([app.toml](source-folder.md#apptoml)), or with a launch configuration's `emulatorWait`.
- "Start the emulator again", in the Simulator section, restarts the emulator while your app keeps running. "Start again" restarts your app alone, and the emulator then receives the start-up code and "ready" again.
- If you stop the emulator, the simulation keeps running.
- To give the emulator its own interpreter, arguments, or environment variables, edit the Python Debugger launch configuration whose `program` is the emulator's file, because VS Code starts the emulator with that configuration. The command Add a launch configuration can write it for you.

### The simulator listens

Without the Python Debugger extension, VS Code does not start the emulator, and your app starts without waiting for one. The simulator still listens for an emulator that you start yourself.

1. Start the simulation with the Emulator port. The Simulator section of nxwright's side bar shows the address the simulator listens at, such as `127.0.0.1:53124`.
2. Start the emulator with that address in the environment variable `NXWRIGHT_MCU`. `mcu.open` then connects to the simulator, whatever `listen` is.

   ```
   # PowerShell
   $env:NXWRIGHT_MCU = "127.0.0.1:53124"; python mcu/main.py

   # Linux and macOS
   NXWRIGHT_MCU=127.0.0.1:53124 python mcu/main.py
   ```

- The simulator keeps listening at the same address until the simulation ends, or until you choose another MCU port, so you can stop the emulator and start it again while your app keeps running. The next simulation listens at a new address.
- One emulator is connected at a time. What your app sends while none is connected is lost. If your app started before the emulator connected, the emulator has missed the start-up code and "ready". Use "Start again" in the Simulator section to make your app send them again.

### The emulator listens

The emulator can also listen at an address of its own, which stays the same from one simulation to the next.

1. Start the emulator with a port number, as in `python mcu/main.py 7000`. It then waits for the simulator to connect.
2. Start the simulation.
3. In the Simulator section, choose TCP in the MCU port list, enter `127.0.0.1:7000`, and connect ([A program over TCP](simulator.md#a-program-over-tcp)).

The simulator remembers the port, so the project's next simulations connect when they start. Start the emulator before each one, because it serves one simulation and ends when that simulation ends.

### From a terminal, without VS Code

```
nxwright simulate app --real-time --mcu-listen 7001
```

`nxwright simulate` can run your app on your computer's clock from a terminal, and give the screen's serial line to the emulator ([simulate](commands.md#simulate)). The emulator finds the app in the same two ways as in VS Code:

- With `--mcu-listen 7001`, the command listens for the emulator. Start the emulator with `127.0.0.1:7001` in `NXWRIGHT_MCU`.
- With `--mcu-connect 127.0.0.1:7000`, the command connects to an emulator that already listens on port 7000.

If your app's code stops with an error, the command prints the error and ends, and the emulator's next read or write raises `mcu.LineClosed`.

## Testing the emulator

A test can run your app and its emulator together, without the simulator. `run_with_emulator` runs both for a number of seconds of simulated time, which takes only a moment, then returns what happened.

```python
from nxwright.testing import run_with_emulator

run = run_with_emulator("app", emulator.main, 12)
self.assertEqual(run.value("t0.txt"), "Hello")
self.assertIn(b't0.txt="Hello"\xff\xff\xff', run.received)
```

`run_with_emulator` runs your emulator by calling a function with no arguments, so the emulator's code must be in a function, such as the `main` of the program that `new-emulator` writes. See the demo's `tests/test_mcu.py` for how a test loads `mcu/main.py` to get that function.

The result has these members:

| Member | What it is |
| --- | --- |
| `value(name)` | A value at the end of the run, by the name your code uses, such as `t0.txt`. |
| `page` | The name of the page shown at the end. |
| `received` | The bytes the screen received from the emulator. |
| `sent` | The bytes the screen sent. |

- While the emulator runs, `mcu.open` returns a line joined to your app, whatever port it is given. The emulator has no command-line arguments, so if yours reads its port number from the command line, it does not find one. Your emulator must call `mcu.open` by that name, because `open` imported with `from nxwright.mcu import open` still opens a real connection.
- When the emulator waits in a read or in `line.sleep`, the simulated time passes at once. An emulator that keeps using the line and never waits, such as a loop that polls `in_waiting`, is stopped with an error, because your app cannot run meanwhile.
- After the seconds you gave, the line closes and the emulator gets `mcu.LineClosed`, the same as when a simulation ends.
- The test cannot act during the run. To press a component or look at a value while the emulator runs, use `AppSimulation` and its `emulator` ([The MCU's side](testing.md#the-mcus-side)).
- The screen's real-time clock starts at your computer's time, so check only what does not depend on the time of day.
