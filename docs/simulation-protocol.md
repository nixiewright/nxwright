# The simulation protocol

`nxwright simulate` runs your app for a test written in any language ([commands.md](commands.md#simulate)). The test connects to the command, and drives the app with the messages below. This page is for writing a test library for a language that has none yet.

- A test in Python does not need the protocol, because `AppSimulation` runs the app inside the test ([Testing the whole app](testing.md#testing-the-whole-app)).
- A test in C++ can use nxwright's library, which sends these messages for you ([Testing your firmware](mcu-cpp.md#testing-your-firmware)).

```
> {"protocol": 1, "role": "test"}
< {"protocol": 1}
> {"id": 1, "call": "tap", "arguments": {"component": "navSettings"}}
< {"id": 1, "result": null}
> {"id": 2, "call": "page"}
< {"id": 2, "result": "settings"}
```

This is a whole test of the demo's app. The lines after `>` are the test's messages, and the lines after `<` are the simulation's answers.

## The connection

- The test connects over TCP to `127.0.0.1`, at the port that `nxwright simulate` printed.
- A message is one JSON object on one line, in UTF-8, and ends with a line feed. This is true in both directions.
- The simulation only answers. It sends one message for each message of the test, in the same order.
- The app starts when the test's first message arrives, and ends when the test disconnects. The next test that connects gets the app started afresh.
- The simulation serves one test at a time. A test that connects meanwhile gets its first answer once the other test has disconnected.

## The app's clock

The app runs on a simulated clock. Its time passes only during a `wait` call, and during a `read` call that waits for bytes. A test that makes the same calls therefore gets the same answers every time. The one exception is the screen's real-time clock, which starts at your computer's time.

If the command was started with `--real-time`, the app follows your computer's clock instead. The messages are the same, with three differences:

- A `wait`, and a `read` that waits, take that long for real, and the app's timers run between the calls too.
- If the app's code meets an error while no call is running, the next call fails with that error ([An error in the app's code](#an-error-in-the-apps-code)).
- If the command gave the screen's serial line to an MCU's program, `write` and `read` fail.

## The first message

```
> {"protocol": 1, "role": "test"}
< {"protocol": 1}
```

- `protocol` is the version of the protocol that the test uses, which is 1. The version goes up when a test library written for the version before would no longer work. A later nxwright can add a call, or a member to a result, without a new version, so ignore the members that your library does not know.
- `role` is what the program is. The only role is `"test"`.
- The answer has the simulation's own version. The app has then started, and its first page shows.

If the simulation cannot serve the test, its answer also has an `error`, and the simulation closes the connection:

```
< {"protocol": 1, "error": {"message": "this simulation uses version 1 of the protocol, not version 2"}}
```

This happens for a version or a role that the simulation does not know, for a first message that is not a JSON object, and for an app that does not start. If the app does not start because of an error in its code, the message gives the file and the line.

## Calls

```
> {"id": 7, "call": "value", "arguments": {"name": "title.txt"}}
< {"id": 7, "result": "Living room"}
```

Every message after the first is a call.

- `id` is a number that the test chooses. The answer has the same `id`.
- `call` is the call's name.
- `arguments` is an object with the call's arguments. You can leave it out for a call that has none.
- The answer has either `result`, which is `null` for a call that returns nothing, or `error` ([Errors](#errors)).

### Touches

| Call | Arguments | What it does |
| --- | --- | --- |
| `tap` | a component | Presses the component, then releases it. |
| `press` | a component | Presses the component at its middle, and holds it. |
| `release` | | Ends the touch that is held. Without a touch, it does nothing. |
| `press_at` | `x`, `y` | Presses the screen at a pixel of the page, and holds it. The press reaches the topmost component that shows at that place, or the page. |
| `move` | `x`, `y` | Moves the touch that is held to a pixel of the page. |

A component is given in one of two ways:

```
{"component": "navSettings"}
{"page": 0, "id": 6}
```

- `component` is the name that the code of the page shown uses.
- `page` and `id` are the page's ID and the component's ID. MCU code refers to a component by these two IDs, and `nxwright generate json` lists them ([generate](commands.md#generate)).
- The component has to be on the page shown. The call fails, and the app does not change, for a component of another page, for one that has no place on the screen, and for one that is hidden.
- The screen accepts one touch at a time, so `press` and `press_at` fail while a touch is held.

### Time, and the world outside the screen

| Call | Arguments | What it does |
| --- | --- | --- |
| `wait` | `seconds` | Lets that much of the app's time pass. The timers run meanwhile. |
| `send` | `instruction` | Runs an instruction the way the screen runs one from its serial line, such as `page settings`. The text does not include the FF FF FF that ends an instruction. |
| `set_input` | `pin`, `level` | Sets the level, 0 or 1, at a GPIO pin, from 0 to 7. |
| `set_inputs` | `levels` | Sets the levels at several GPIO pins at the same moment. `levels` is an object of levels by their pin, such as `{"0": 1, "3": 0}`. |
| `start_generator` | `settings` | Starts a signal generator, and returns its number. `settings` is an object in the form of a settings file ([The signal generator](simulator.md#the-signal-generator)). |
| `stop_generator` | `number` | Stops a signal generator. |
| `start_again` | | Starts the app again, the way a reset of the screen does. |

### Reading the app

| Call | Arguments | What it returns |
| --- | --- | --- |
| `page` | | The name of the page shown, or `null` before any page shows. |
| `value` | `name` | A value, by the name that the code of the page shown uses, such as `title.txt`. The result is a number or a text. |
| `values` | `names`, optional | An object of values by their name. `names` is a list of names, and a component's name alone, such as `title`, gives each of its attributes. Without `names`, the result has every value. |
| `components` | | The components of the page shown, the page first. Each one is an object with `name`, `type`, `x`, `y`, `w`, `h`, and `shown`. |
| `screen` | `picture`, optional | What the screen shows, as an object with three members: `text` is a description of the page as text, `page` is the name of the page shown, and `png` is a PNG picture in base64. With `"picture": false`, the result has no `png`. |
| `generators` | | The running signal generators. Each one is an object with `number` and `settings`. |
| `log` | `after`, optional | The lines of the log, the same ones as the simulator's log ([The log](simulator.md#the-log)). Each one is an object with three members: `number` is the line's number, counted from 1, `time` is the app's time in milliseconds, and `line` is the line's text. With `after`, the result has only the lines after that number. |

### The serial line

```
> {"id": 3, "call": "write", "arguments": {"data": "67 65 74 20 74 69 74 6c 65 2e 74 78 74 ff ff ff"}}
< {"id": 3, "result": null}
> {"id": 4, "call": "read", "arguments": {"wait": 1}}
< {"id": 4, "result": {"data": "70 4c 69 76 69 6e 67 20 72 6f 6f 6d ff ff ff"}}
```

A test can also play the MCU on the screen's serial line. Here the test sends `get title.txt`, and reads the screen's reply. The line's bytes travel through the same connection as the test's other calls, so the simulation handles every byte in order with those calls.

| Call | Arguments | What it does |
| --- | --- | --- |
| `write` | `data` | Sends bytes to the screen. |
| `read` | `wait` | Returns the bytes that the screen sent and that no `read` returned yet, as `data`. |

- `data` is bytes in hexadecimal, two digits each. A `write` accepts them with or without spaces between them. A `read` returns them in lower case, with one space between two bytes.
- `wait` is a number of seconds. If the screen sent no byte yet, the app's time passes until it does, for `wait` seconds at most. The result is then an empty `data` if no byte came. With a `wait` of 0, the call returns at once.
- A `read` returns every byte that is there, which can be several messages of the screen, or a part of one.

## Errors

```
< {"id": 5, "error": {"message": "the page shown, `home`, has no component `nothere`"}}
```

The answer to a call that fails has an `error` in place of a `result`. The error's `message` is a sentence for the person who reads the test's output. The connection stays open after an error, and the test can make its next call.

- A message that is not a JSON object on one line gets an answer whose `id` is `null`.
- A call that the simulation does not know, and an argument that is missing or of the wrong kind, each get an error.

### An error in the app's code

```
< {"id": 6, "error": {"message": "pages/home.nx:14 (tick.timer): the app's code stopped with an error: ZeroDivisionError", "app_code": {"kind": "ZeroDivisionError", "file": "pages/home.nx", "line": 14, "event": "tick.timer", "time": 2.0}}}
```

When the app's code stops with an error, such as a division by zero or a loop that does not end, the call that ran the code fails, and its `error` also has `app_code`. For the event of a timer, that call is the `wait` or the `read` during which the timer ran.

| Member | What it is |
| --- | --- |
| `kind` | The name of the error's type, such as `ZeroDivisionError`, or `RefusedCode` for code that nxwright itself stops. |
| `file`, `line` | Where the code stopped, as a path within the source folder and a line counted from 1. Both are `null` for a line that has no place in the folder. |
| `event` | The event or the function that contains the line, such as `tick.timer`. |
| `time` | The app's time when it happened, in seconds. |

The app stands still where the error happened, and the rest of that event does not run. The test's next call lets the app go on, unless that call only reads the app ([Reading the app](#reading-the-app)). If the error is in the event of a press, the press stays held, so call `release` before the next touch.
