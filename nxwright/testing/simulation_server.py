"""The app of a source folder, running for a program that connects to it:
`nxwright simulate` (docs/simulation-protocol.md).

A test written in another language than Python cannot use the Python class
AppSimulation (app_simulation.py). It connects to this server, and drives
the same app with messages. Each message is one JSON object on one line, in
UTF-8, in both directions:

  - The program's first message gives the version of the protocol that it
    uses, and what the program is: {"protocol": 1, "role": "test"}. The
    server starts the app, and answers {"protocol": 1}. For a version or a
    role that it does not know, and for an app that does not start, its
    answer also has an "error", and it ends the connection.
  - Every later message is a call: {"id": 7, "call": "tap", "arguments":
    {"component": "save"}}. The server answers each call once, with the
    same id: {"id": 7, "result": null}, or {"id": 7, "error": {...}}.

The calls are the actions and the looks of AppSimulation, under the same
names (CALLS), and two for the screen's serial line, "write" and "read".
The serial line travels through this connection alone, so every call is
handled in order, and a test goes the same way every time.

The server listens on this computer's own address, 127.0.0.1, and serves
one program at a time. Each connection gets the app started afresh, and the
app ends when the program disconnects.

The app can also follow the computer's clock (real_time.py). The calls are
the same. The screen's serial line can then go to an MCU's program over
TCP, on a port that opens and closes with the app. While it does, the two
calls for the serial line fail.
"""
import base64
import json
import math
import select
import socket

from nxwright import NxwrightError, mcu
from nxwright.testing.app_simulation import AppCodeError, AppSimulation

# The version of the protocol. It goes up when a program written for the
# version before would no longer work.
PROTOCOL = 1
# What a program can be. A later version can let a second program join a
# simulation as the MCU.
ROLE_TEST = "test"
_HOST = "127.0.0.1"
# The longest that the server waits, in seconds, before it looks again for a
# connection or for a message. On Windows, Python hears Ctrl+C only once a
# wait for a socket has ended, so a wait without end could not be stopped.
_LONGEST_WAIT = 0.5


class _BadCall(NxwrightError):
    """A call that the server cannot run as it was given: a name it does
    not know, or an argument that is missing or of the wrong kind."""


def _text(arguments: dict, name: str) -> str:
    value = arguments.get(name)
    if not isinstance(value, str):
        raise _BadCall("`%s` must be text" % name)
    return value


def _whole(arguments: dict, name: str) -> int:
    value = arguments.get(name)
    if not isinstance(value, int) or isinstance(value, bool):
        raise _BadCall("`%s` must be a whole number" % name)
    return value


def _seconds(arguments: dict, name: str) -> float:
    value = arguments.get(name)
    # Python's JSON reader accepts Infinity and NaN, which no wait can be.
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0):
        raise _BadCall("`%s` must be a number of seconds, 0 or more" % name)
    return value


def _component(arguments: dict):
    """Returns the component that a touch is given: its name, as
    {"component": "save"}, or its page's ID and its own, as {"page": 0,
    "id": 3}."""
    if "component" in arguments:
        return _text(arguments, "component")
    return mcu.ScreenObject(_whole(arguments, "page"), _whole(arguments, "id"))


def _bytes(arguments: dict, name: str) -> bytes:
    try:
        return bytes.fromhex(_text(arguments, name))
    except ValueError:
        raise _BadCall("`%s` must be bytes in hexadecimal, such as \"70 61 ff\"" % name) from None


def _screen(app: AppSimulation, arguments: dict) -> dict:
    shown = app.screen(arguments.get("picture", True) is not False)
    if "png" in shown:
        shown["png"] = base64.b64encode(shown["png"]).decode("ascii")
    return shown


def _levels(arguments: dict) -> dict:
    levels = arguments.get("levels")
    if not isinstance(levels, dict) or not all(key.isascii() and key.isdigit()
                                               for key in levels):
        raise _BadCall("`levels` must be an object of levels by their pin, such as {\"2\": 0}")
    # JSON has text keys only, and a pin is a number.
    return {int(pin): level for pin, level in levels.items()}


def _names(arguments: dict):
    """Returns the names that the call "values" is given, or None for every
    name."""
    names = arguments.get("names")
    if names is not None and not (isinstance(names, list)
                                  and all(isinstance(name, str) for name in names)):
        raise _BadCall("`names` must be a list of names, or be left out for every name")
    return names


def _read(app: AppSimulation, arguments: dict) -> dict:
    """Takes the bytes that the screen sent and that were not taken yet. If
    there are none, the app's time passes until one comes, for `wait`
    seconds at most."""
    app.line.timeout = _seconds(arguments, "wait")
    data = app.line.read(1)
    return {"data": (data + app.line.read(app.line.in_waiting)).hex(" ")}


def _nothing(action):
    """Returns a call that runs `action(app, arguments)`, and whose result
    is null."""
    def call(app: AppSimulation, arguments: dict):
        action(app, arguments)
    return call


# Each call, by its name: a function that takes the app and the call's
# arguments, and returns the call's result, which JSON can write.
CALLS = {
    "tap": _nothing(lambda app, given: app.tap(_component(given))),
    "press": _nothing(lambda app, given: app.press(_component(given))),
    "release": _nothing(lambda app, given: app.release()),
    "press_at": _nothing(lambda app, given: app.press_at(_whole(given, "x"), _whole(given, "y"))),
    "move": _nothing(lambda app, given: app.move(_whole(given, "x"), _whole(given, "y"))),
    "wait": _nothing(lambda app, given: app.wait(_seconds(given, "seconds"))),
    "send": _nothing(lambda app, given: app.send(_text(given, "instruction"))),
    "set_input": _nothing(lambda app, given: app.set_input(_whole(given, "pin"),
                                                          _whole(given, "level"))),
    "set_inputs": _nothing(lambda app, given: app.set_inputs(_levels(given))),
    "start_generator": lambda app, given: app.start_generator(given.get("settings")),
    "stop_generator": _nothing(lambda app, given: app.stop_generator(_whole(given, "number"))),
    "start_again": _nothing(lambda app, given: app.start_again()),
    "page": lambda app, given: app.page,
    "value": lambda app, given: app.value(_text(given, "name")),
    "values": lambda app, given: app.values(_names(given)),
    "components": lambda app, given: app.components(),
    "screen": _screen,
    "generators": lambda app, given: app.generators(),
    "log": lambda app, given: app.log(given.get("after", 0)),
    "write": _nothing(lambda app, given: app.line.write(_bytes(given, "data"))),
    "read": _read,
}


def error_of(error: Exception) -> dict:
    """Returns the "error" of an answer, for `error`: its message, and for
    an error of the app's own code, `app_code` with the error's kind, file,
    line, event, and time (AppCodeError)."""
    found = {"message": str(error)}
    if isinstance(error, AppCodeError):
        found["app_code"] = {"kind": error.kind, "file": error.file, "line": error.line,
                             "event": error.event, "time": error.time}
    return found


class SimulationServer:
    """A server that runs the app of the source folder `source_folder` for
    one program at a time. It listens on `port` of 127.0.0.1. With a port of
    0, the system picks a free port, which `port` then gives.

    `real_time`, `mcu_listen`, and `mcu_connect` are AppSimulation's
    arguments of the same names. `started(app)`, if given, is called with
    each app once it has started.

    Raises OSError if the server cannot listen on the port."""

    def __init__(self, source_folder, port: int = 0, *, real_time: bool = False,
                 mcu_listen: int = None, mcu_connect: str = None, started=None):
        self.source_folder = source_folder
        self._app_options = {"real_time": real_time, "mcu_listen": mcu_listen,
                             "mcu_connect": mcu_connect}
        self._app_started = started
        self._listening = socket.create_server((_HOST, port))
        self.port = self._listening.getsockname()[1]

    def serve_forever(self):
        """Serves one program after another, until `close` is called."""
        while True:
            try:
                if not select.select([self._listening], [], [], _LONGEST_WAIT)[0]:
                    continue
                connection, _ = self._listening.accept()
            except (OSError, ValueError):
                return      # closed
            with connection:
                self._serve(connection)

    def close(self):
        """Stops listening. A program that is connected is served to its
        end."""
        self._listening.close()

    def _serve(self, connection: socket.socket):
        """Serves the program at the other end of `connection`, until it
        disconnects."""
        lines = _lines(connection)

        def answer(message: dict):
            # Written in ASCII, with JSON's escapes for every other
            # character. A text can contain half of a pair of UTF-16 units,
            # which JSON can carry as an escape and UTF-8 cannot.
            connection.sendall(json.dumps(message).encode("ascii") + b"\n")

        try:
            app = self._started(next(lines, b""), answer)
            if app is None:
                return
            # The app ends with its program, whichever way the program
            # leaves. On real time, that stops the app's thread and closes
            # the MCU's port.
            with app:
                for line in lines:
                    answer(_answer_to(app, line))
        except OSError:
            pass    # the program is gone

    def _started(self, first: bytes, answer):
        """Answers the program's first message, `first`, and returns the
        app started for it, or None after an error."""
        try:
            hello = json.loads(first)
            if not isinstance(hello, dict):
                raise ValueError
        except ValueError:
            answer({"protocol": PROTOCOL,
                    "error": {"message": "the first message must be a JSON object that gives "
                                         "the protocol's version, such as {\"protocol\": %d, "
                                         "\"role\": \"%s\"}" % (PROTOCOL, ROLE_TEST)}})
            return None
        # In Python, true and 1.0 are equal to 1, and neither is a version.
        if type(hello.get("protocol")) is not int or hello["protocol"] != PROTOCOL:
            answer({"protocol": PROTOCOL,
                    "error": {"message": "this simulation uses version %d of the protocol, not "
                                         "version %s" % (PROTOCOL,
                                                         json.dumps(hello.get("protocol")))}})
            return None
        if hello.get("role") != ROLE_TEST:
            answer({"protocol": PROTOCOL,
                    "error": {"message": "the role of a program must be \"%s\", not %s"
                                         % (ROLE_TEST, json.dumps(hello.get("role")))}})
            return None
        try:
            app = AppSimulation(self.source_folder, **self._app_options)
        except NxwrightError as error:
            answer({"protocol": PROTOCOL, "error": error_of(error.in_folder(self.source_folder))})
            return None
        try:
            if self._app_started is not None:
                self._app_started(app)
            answer({"protocol": PROTOCOL})
        except BaseException:
            # The program may be gone already. Its app must not be left
            # running, which on real time would keep its MCU port open.
            app.close()
            raise
        return app


def _lines(connection: socket.socket):
    """Yields each line that the program at the other end of `connection`
    sends, without the line feed that ends it, until the program
    disconnects. A last line that has no line feed is left out."""
    waiting = b""
    while True:
        while b"\n" not in waiting:
            if not select.select([connection], [], [], _LONGEST_WAIT)[0]:
                continue
            piece = connection.recv(65536)
            if not piece:
                return
            waiting += piece
        line, _, waiting = waiting.partition(b"\n")
        yield line


def _answer_to(app: AppSimulation, line: bytes) -> dict:
    """Returns the answer to `line`, one message of the program, which
    should be a call."""
    try:
        message = json.loads(line)
        if not isinstance(message, dict):
            raise ValueError
    except ValueError:
        return {"id": None, "error": {"message": "a message must be one JSON object on one line"}}
    number = message.get("id")
    arguments = message.get("arguments", {})
    try:
        # A name of another kind than text, such as a list, cannot be looked
        # up among the calls.
        if not isinstance(message.get("call"), str) or message["call"] not in CALLS:
            raise _BadCall("unknown call %s" % json.dumps(message.get("call")))
        if not isinstance(arguments, dict):
            raise _BadCall("`arguments` must be a JSON object")
        return {"id": number, "result": CALLS[message["call"]](app, arguments)}
    except (NxwrightError, ValueError) as error:
        return {"id": number, "error": error_of(error)}
