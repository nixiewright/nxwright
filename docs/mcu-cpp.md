# The C++ MCU library

The MCU is the program at the other end of your screen's serial line. If yours is a firmware written in C++, nxwright gives it two things: a header with the IDs of your app's pages and components, which `nxwright generate` writes from your source folder, and a small library that reaches a component through those IDs. The same firmware code can also run on your computer, against nxwright's simulator ([On a computer, with the simulator](#on-a-computer-with-the-simulator)).

```cpp
#include "screen.h"  // written by `nxwright generate cpp app -o screen.h`

void setup() {
  Serial.begin(9600);
  uint8_t buffer[64];
  size_t length = nxwright::mcu::SetText(
      buffer, sizeof buffer, nxwright::screen::home::title, "txt", "Hello");
  Serial.write(buffer, length);
}
```

This sketch sets the text of the component `title` of the page `home`. The screen knows a page or a component by its ID, and sends IDs alone when a component is touched ([Sending the component's ID](simulator.md#sending-the-components-id)). The firmware gets those IDs from the header, so it does not contain a number that someone typed. If you rename `title`, remove it, or move it to another place among its page's components, the header changes with the next build, and the firmware either still reaches the same component or no longer compiles.

The Python library for MCU emulators does the same work, and gives the same bytes ([mcu-emulator.md](mcu-emulator.md#pages-and-components-by-their-ids)).

## The header

```
nxwright generate cpp app -o screen.h
```

The header has an entry for each page and each component of your app ([commands.md](commands.md#generate)):

```cpp
nxwright::screen::home::self   // the page "home" itself
nxwright::screen::home::title  // its component "title"
nxwright::screen::home::save   // its component "b 0", whose mcu_name is "save"
```

- `screen` is your app's `mcu_namespace` in `app.toml`, or `screen` without one. A firmware that drives two screens gives each app its own ([app.toml](source-folder.md#apptoml)).
- `home` is the page's `mcu_name`, or its `name` if its page file gives no `mcu_name`. The same goes for each component ([Page files](source-folder.md#page-files)).
- `self` is the page itself.
- Each entry is a constant of type `ScreenObject`, a struct that the header defines, with the page's ID and the component's ID. An entry takes two bytes, and the library's functions accept it.
- Each entry has a comment with the component's type, its name on the screen, its page, and the most bytes its text can have. A code editor shows the comment where you use the entry.
- A page or a component is left out of the header, with a warning, if C++ does not accept its name. To get it into the header, give it an `mcu_name`. When a page is left out, so are its components. C++ does not accept:
  - a name with a character other than a letter, a digit, or `_`
  - a name that starts with a digit
  - a C++ keyword, such as `class`
  - `self` and `ScreenObject`, because the header uses these two names itself
- If your app's `mcu_namespace` is not a name that C++ accepts, the command fails.

The header can give you more about each entry. Ask for it with `--with`:

```
nxwright generate cpp app -o screen.h --with names --with text-sizes
```

| Option | The field it adds to every entry |
| --- | --- |
| `--with names` | `name`, the page's or the component's name on the screen, as a text. This is the name that an instruction such as `title.txt="Hello"` uses, and not the `mcu_name`. |
| `--with text-sizes` | `text_size`, the most bytes the component's text can have, which is its `txt_maxl`. For a page, or a component without a text, it is `nxwright::mcu::kNoText`, which is -1. |

The fields are optional so that your firmware carries only the ones it uses. Code that reads a field you did not ask for does not compile.

## Getting the library into your build

The header includes the library's own header, `nxwright_mcu.h`, which comes with nxwright. Your compiler has to find it, in one of two ways:

```
nxwright generate cpp-library -o include/
nxwright generate cpp-library --print-path
```

- `-o` copies the library's two headers into a folder of your firmware: `nxwright_mcu.h`, and `nxwright_mcu_pc.h` for a program on a computer. This suits every build tool, and it is the only way for an Arduino sketch, which can only use files of its own folder. Run this command from your build, together with `nxwright generate cpp`, so that the copy always matches the nxwright that wrote the header. The command replaces only copies that it wrote.
- `--print-path` prints the folder of the headers that came with nxwright, alone on one line. Give that folder to your compiler as a folder to search for headers, if you prefer not to keep a copy.

## The functions

The library is in the namespace `nxwright::mcu`, except for `nxwright::ScreenObjectId`, its type for a page's ID with a component's ID. Every entry of your header converts to that type.

| Function | What it does |
| --- | --- |
| `SetNumber(buffer, size, object, attribute, value)` | Writes the instruction that sets an attribute to a number, such as `p[0].b[3].val=30`. |
| `SetText(buffer, size, object, attribute, text, length)` | Writes the instruction that sets an attribute to a text of `length` bytes, such as `p[0].b[3].txt="Save"`. |
| `SetText(buffer, size, object, attribute, text)` | The same, for a text that ends with a zero byte. |
| `Get(buffer, size, object, attribute)` | Writes the instruction that reads an attribute, such as `get p[0].b[3].txt`. |
| `MessageLength(data, size)` | Returns the length of the first message in the bytes that the screen sent, or 0 if that message is not complete yet. |
| `Decode(message, size, &decoded)` | Decodes one message into a `Message`. |

- The library runs on a microcontroller. It compiles as C++11, includes only C headers, and does not allocate memory or throw exceptions.
- `SetNumber`, `SetText`, and `Get` write the instruction into a buffer that you give, with its size, and return the instruction's length. The instruction already has the FF FF FF that ends it, so you send those bytes on your board's serial port as they are.
- The three functions return 0 if the buffer is too small. `SetText` also returns 0 for a text whose bytes contain FF FF FF, because the screen would end the instruction at those bytes.
- `SetText` does not convert the text, so its bytes have to be in your app's `encoding` (`app.toml`). It adds the backslashes that the screen needs before a `"` or a `\`, and writes a carriage return followed by a line feed as `\r`, the screen's escape for that pair.
- The attribute's name is not checked. If the component does not have that attribute, the screen answers with its own error.
- While the screen shows another page, an instruction reaches a component only if the component has global scope ([The arrays `p[]` and `b[]`](screen-code.md#the-arrays-p-and-b)).

## On a computer, with the simulator

```cpp
#include <stdio.h>

#include "nxwright_mcu_pc.h"
#include "screen.h"

int main() {
  nxwright::mcu::SimulatorLine line;
  if (!line.Open(7000)) {
    fprintf(stderr, "%s\n", line.error().c_str());
    return 1;
  }
  uint8_t buffer[64];
  size_t length = nxwright::mcu::SetText(
      buffer, sizeof buffer, nxwright::screen::home::title, "txt", "Hello");
  line.Write(buffer, length);
}
```

The same firmware code, with the same header, can be compiled for your computer, and run against nxwright's simulator in place of a real screen. A second header of the library, `nxwright_mcu_pc.h`, gives that program the screen's serial line over a connection to the simulator. Your firmware has to choose between its board's serial port and this line when it is compiled.

`Open` finds the simulation in the same two ways as an MCU emulator written in Python ([Running the emulator](mcu-emulator.md#running-the-emulator)):

- If the environment variable `NXWRIGHT_MCU` gives an address, such as `127.0.0.1:53124`, `Open` connects to that address. The simulator shows its address while its MCU port is Emulator.
- Otherwise, `Open(7000)` waits for the simulator to connect to port 7000 of your computer. In the simulator, connect the MCU port over TCP to `127.0.0.1:7000`. Only programs on your own computer can connect to that port.

| Member | What it does |
| --- | --- |
| `Open(listen_port = 0)` | Opens the line. Returns false if it can neither connect nor listen. |
| `Write(data, size)` | Sends bytes to the screen. Returns false once the simulation has closed the line. |
| `Read(buffer, size, timeout_milliseconds)` | Reads the bytes that the screen sent, and returns how many. Returns 0 if none came in time, and -1 once the simulation has closed the line, which happens when the simulation stops. A negative time waits without end. |
| `Close()` | Closes the line. The line also closes when the `SimulatorLine` is destroyed. |
| `is_open()` | Whether the line is open. |
| `error()` | What went wrong in the last call that failed. |

- This header uses the C++ standard library and your system's sockets, so it is not for a microcontroller.
- On Windows, link the program with `-lws2_32` if your compiler is gcc, or another one that accepts gcc's options. Microsoft's compiler needs nothing more.

## The screen's messages

```cpp
// `waiting` has the `count` bytes that the screen sent and that were not read yet.
size_t length = nxwright::mcu::MessageLength(waiting, count);
while (length > 0) {
  nxwright::mcu::Message message;
  if (nxwright::mcu::Decode(waiting, length, &message) &&
      message.kind == nxwright::mcu::MessageKind::kTouch &&
      message.object == nxwright::screen::home::save && message.pressed) {
    // The button was pressed.
  }
  memmove(waiting, waiting + length, count - length);
  count -= length;
  length = nxwright::mcu::MessageLength(waiting, count);
}
```

This loop takes one whole message at a time from the bytes that the screen sent. `MessageLength` finds where each message ends. A message does not always end at the first FF FF FF, because some messages can contain FF bytes, such as a number of -1.

A `Message` has a `kind`, and the members that its kind uses:

| `kind` | The message | Members |
| --- | --- | --- |
| `kTouch` | A component was pressed or released, and its event sends its ID. | `object`, and `pressed`: true for a press, false for a release |
| `kPageShown` | The page that the screen shows, in reply to `sendme`. | `object`, the page |
| `kNumber` | A number, such as the reply to a `get` of a number. | `number` |
| `kText` | A text, such as the reply to a `get` of a text. | `data` and `length`, the text's bytes |
| `kOther` | Any other message, such as the screen's "ready". | `code`, the message's first byte, and `data` and `length`, the bytes between that byte and the FF FF FF |

- `data` points into the bytes that you gave `Decode`, and is not a copy.
- `Decode` returns false for bytes that are not exactly one message.
