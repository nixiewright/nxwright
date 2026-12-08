"""The app of an AppSimulation on the computer's clock (app_simulation.py).

The app runs on a thread of its own, in the loop that the simulator in VS
Code runs on (debug_adapter/live.py), without a debugger. Its time follows
the computer's clock, and its timers run by themselves, at the same time as
the test. Each call of the test takes its turn on that thread, between two
of the app's events, so that a call never finds the app half changed.

An error in the app's own code makes the app stand still where it happened,
the same as on the simulated clock:
  - A call that was waiting for its turn, or a `wait`, fails with the error.
    If no call was running, the next call of any kind fails with it, once.
  - The next action then lets the app go on, such as a touch, a wait, an
    instruction, or a use of the serial line. A look does not, so that a
    test can read the app as the error left it.
  - What arrived meanwhile, such as bytes from the MCU, runs in order once
    the app goes on.

The screen's serial line goes to one of three users. A test reads and
writes it as `line`, a RealTimeLine. An emulator beside the test gets a
RealTimeLine of its own, and runs on a thread of its own, at the same time
as the test and the app. Or the line goes to a program over TCP, on an
MCU's port (debug_adapter/serial_port.py), and neither of the first two can
use it.

This module is the one place where nxwright.testing uses the debugger's
package. app_simulation.py imports this module only for an app on real
time.
"""
from contextlib import contextmanager
import threading
import time

from nxwright import NxwrightError, mcu
from nxwright.debug_adapter.emulator_port import EmulatorPort
from nxwright.debug_adapter.live import LiveSimulation
from nxwright.debug_adapter.serial_port import EMULATOR, TCP, SerialLink
from nxwright.source.defines import given_defines
from nxwright.testing import app_simulation
from nxwright.testing.app_simulation import (AppCodeError, as_the_mcu, emulator_not_ended,
                                             error_for_the_test)

# The longest single wait, in seconds. On Windows, Python acts on Ctrl+C
# only once a wait has ended, so a long wait is made of short ones.
_WAIT_STEP = 0.2


class _Call:
    """One call of the test, which waits for its turn on the app's thread.
    `work(simulation)` is what the call does there."""

    def __init__(self, work):
        self.work = work
        self.done = False
        self.result = None
        self.error = None       # an error of the call's own, which it raises
        # Set once the test stopped waiting for the call, so that its turn
        # does nothing when it comes.
        self.withdrawn = False


class RealTimeApp:
    """The app of the source folder `source_folder` on the computer's
    clock, for an AppSimulation. `page`, `pinyin_table`, `mcu_listen`, and
    `mcu_connect` are the AppSimulation's arguments of the same names.
    `show_pictures(simulation)` is called on the app's thread for a page
    about to be left.

    Raises what AppSimulation raises for an app that does not start, and
    NxwrightError if the MCU's port cannot open."""

    def __init__(self, source_folder, page, pinyin_table, show_pictures,
                 mcu_listen: int = None, mcu_connect: str = None):
        self._show_pictures = show_pictures
        # Held to read or change the attributes below, and notified when one
        # of them, or a call, changes. The app's thread takes `_state` while
        # it holds its own lock. So no code here calls into the app's thread
        # while it holds `_state`.
        self._state = threading.Condition()
        self._error = None              # the error that no call has failed with yet
        self._stands_still = False      # whether the app stands still at an error
        self._start_failure = None      # what kept the app from starting
        self._sent = bytearray()
        self._received = bytearray()
        self._emulator = None           # the _EmulatorThread of the block in progress
        self._link = None               # the MCU's port, if the line goes to one
        self.mcu_address = None
        self._line = RealTimeLine(self._test_wrote, self._go_on,
                                  most_wait=app_simulation.MOST_LINE_WAIT / 1000)
        defines, source = given_defines()
        self._live = LiveSimulation(source_folder, page, notify=self._news,
                                    sending=self._screen_sent, pinyin_table=pinyin_table,
                                    defines=defines, defines_source=source, record=False)
        # Opened before the app starts, so that the first bytes that the
        # screen sends go out.
        if mcu_listen is not None or mcu_connect is not None:
            self._open_mcu_port(mcu_listen, mcu_connect)
        self._live.start(stop_on_entry=False)
        try:
            self._wait_for_start()
        except BaseException:
            self.close()
            raise

    # What AppSimulation calls, on the test's thread.

    def act(self, action):
        """Returns action(simulation), which can run the app's code, once
        its turn has come on the app's thread."""
        self._go_on()
        call = _Call(action)
        self._live.act(self._turn_of(call, acts=True))
        return self._answer_to(call)

    def look(self, read):
        """Returns read(simulation), which runs none of the app's code,
        once its turn has come on the app's thread. An app that stands
        still at an error keeps standing still."""
        with self._state:
            error, self._error = self._error, None
        if error is not None:
            raise error
        call = _Call(read)
        self._live.look(self._turn_of(call, acts=False))
        return self._answer_to(call)

    def wait(self, seconds: float):
        """Returns `seconds` seconds later. Raises an error of the app's
        code, or what the emulator raised, as soon as it happens."""
        self._go_on()
        deadline = time.monotonic() + seconds
        while True:
            with self._state:
                left = deadline - time.monotonic()
                if self._error is None and left > 0:
                    self._state.wait(min(left, _WAIT_STEP))
                error, self._error = self._error, None
                emulator = self._emulator
            if error is not None:
                raise error
            if emulator is not None:
                emulator.raise_error()
            if time.monotonic() >= deadline:
                return
            if self._live.over:
                raise _ended()

    def close(self):
        """Ends the app, and closes the MCU's port."""
        self._live.end()
        if self._link is not None:
            self._link.disconnect(quietly=True)
        self._line.close()

    @property
    def line(self):
        self._check_line_is_free()
        return self._line

    @property
    def sent(self) -> bytes:
        with self._state:
            return bytes(self._sent)

    @property
    def received(self) -> bytes:
        with self._state:
            return bytes(self._received)

    @contextmanager
    def emulator(self, main):
        self._check_line_is_free()
        line = RealTimeLine(self._mcu_wrote)
        run = _EmulatorThread(main, line)
        with self._state:
            if self._emulator is not None:
                raise NxwrightError("an emulator is running already. Only one can have the "
                                    "line.")
            self._emulator = run
            # The emulator reads what the screen sent before it started.
            self._line.hand_over_to(line)
        with as_the_mcu(line):
            try:
                run.start()
                yield
            except BaseException:
                # The test's own error is the one to report.
                run.close(raising=False)
                raise
            else:
                run.close(raising=True)
            finally:
                with self._state:
                    self._emulator = None
                    line.hand_over_to(self._line)

    # What the class's own parts use.

    def _check_line_is_free(self):
        """Raises NxwrightError if the screen's serial line goes to the
        MCU's port."""
        if self._link is not None:
            raise NxwrightError("the screen's serial line belongs to the program on the MCU "
                                "port %s, so nothing else can use it" % self.mcu_address)

    def _open_mcu_port(self, listen, connect):
        """Opens the MCU's port: it listens on the port number `listen`, or
        connects to the address `connect`."""
        link = SerialLink(self._mcu_wrote, self._mcu_news, "MCU port",
                          open_emulator=lambda changed: EmulatorPort(changed, listen))
        if connect is not None:
            link.connect(connect, kind=TCP)
        else:
            link.connect(kind=EMULATOR)
        state = link.state()
        if not state["connected"]:
            if connect is not None:
                raise NxwrightError("failed to connect to the MCU's program at %s: %s"
                                    % (connect, state["problem"]))
            raise NxwrightError("failed to listen on port %d for the MCU's program: %s"
                                % (listen, state["problem"]))
        self._link = link
        self.mcu_address = state["name"]

    def _wait_for_start(self):
        """Waits until the app has started. Raises what kept it from
        starting."""
        started = _Call(lambda simulation: None)
        self._live.look(self._turn_of(started, acts=False))
        with self._state:
            while not started.done and self._start_failure is None:
                self._state.wait(_WAIT_STEP)
            failure = self._start_failure
        if failure is not None:
            raised = error_for_the_test(failure, 0.0)
            if raised is failure:
                raise failure
            raise raised from failure

    def _go_on(self):
        """Called before an action. Raises the error that no call has
        failed with yet. Without one, lets the app go on if it stands still
        at an error."""
        with self._state:
            error, self._error = self._error, None
            goes_on = error is None and self._stands_still
            if goes_on:
                self._stands_still = False
        if error is not None:
            raise error
        if goes_on:
            self._live.resume()

    def _turn_of(self, call: _Call, acts: bool):
        """Returns the function that does `call` on the app's thread. With
        `acts`, the call can run the app's code. An error of that code is
        then left to the app's thread, which stops there and tells `_news`.
        Any other error is the call's own."""
        def turn(simulation):
            with self._state:
                if call.withdrawn:
                    return
            try:
                call.result = call.work(simulation)
            except Exception as error:
                raised = error_for_the_test(error, simulation.clock / 1000)
                if acts and isinstance(raised, AppCodeError):
                    raise
                call.error = error
            with self._state:
                call.done = True
                self._state.notify_all()
        return turn

    def _answer_to(self, call: _Call):
        """Waits for `call` to be done, and returns its result, or raises
        its error. If the app's code meets an error meanwhile, the call
        fails with that error, and is withdrawn."""
        error = None
        while True:
            with self._state:
                if not call.done and self._error is None:
                    self._state.wait(_WAIT_STEP)
                if call.done:
                    break
                if self._error is not None:
                    error, self._error = self._error, None
                    call.withdrawn = True
                    break
            if self._live.over:
                with self._state:
                    call.withdrawn = True
                raise _ended()
        if error is not None:
            raise error
        if call.error is not None:
            raise call.error
        return call.result

    def _news(self, kind: str, body):
        """Receives what the app's thread reports (LiveSimulation's
        `notify`): an error that stopped the app, a start that failed, and
        a page about to be left."""
        if kind == "stopped" and body["exception"] is not None:
            error = error_for_the_test(body["exception"], self._live.simulation.clock / 1000)
            with self._state:
                self._error, self._stands_still = error, True
                self._state.notify_all()
        elif kind == "failed":
            with self._state:
                self._start_failure = body
                self._state.notify_all()
        elif kind == "leaving":
            self._show_pictures(body)

    def _screen_sent(self, data: bytes):
        """The simulation's `sending`, on the app's thread: the bytes that
        the screen sends go to whoever has the line. Returns a line for the
        log if the MCU's port did not send them all."""
        with self._state:
            self._sent += data
            if self._link is None:
                (self._line if self._emulator is None else self._emulator.line).screen_sent(data)
                return None
        return self._link.send(data)

    def _test_wrote(self, data: bytes):
        """Gives the screen the bytes that the test wrote on its line, and
        returns once the screen has run them."""
        with self._state:
            self._received += data
        self.act(lambda simulation: simulation.serial_received(data))

    def _mcu_wrote(self, data: bytes):
        """Gives the screen the bytes that an emulator, or the program on
        the MCU's port, wrote. The screen runs them when their turn comes."""
        with self._state:
            self._received += data
        self._live.act(lambda simulation: simulation.serial_received(data))

    def _mcu_news(self, kind: str, body):
        """Writes what became of the MCU's port into the app's log
        (SerialLink's `notify`), from any thread."""
        if kind == "log":
            def logged(simulation):
                if simulation is not None:
                    simulation.log.append((simulation.clock, body))
            self._live.look(logged)


def _ended() -> NxwrightError:
    return NxwrightError("the app has ended, so it cannot be used")


class _EmulatorThread:
    """An MCU emulator running beside a test on real time, on a thread of
    its own, with the serial line `line` (AppSimulation.emulator). `main`
    is the function that runs the emulator."""

    def __init__(self, main, line: "RealTimeLine"):
        self._main = main
        self.line = line
        self._lock = threading.Lock()
        self._error = None          # what the emulator raised, for the test
        self._thread = threading.Thread(target=self._run, name="nxwright MCU emulator",
                                        daemon=True)

    def start(self):
        self._thread.start()

    def raise_error(self):
        """Raises what the emulator raised, once."""
        with self._lock:
            error, self._error = self._error, None
        if error is not None:
            raise error

    def close(self, raising: bool):
        """Closes the line for the emulator, and waits for it to end. With
        `raising`, raises what the emulator raised, and NxwrightError if it
        has not ended in time."""
        self.line.close()
        self._thread.join(app_simulation.EMULATOR_END_WAIT)
        if not raising:
            return
        if self._thread.is_alive():
            raise emulator_not_ended()
        self.raise_error()

    def _run(self):
        try:
            self._main()
        except mcu.LineClosed:
            pass
        except BaseException as raised:
            # Whatever ends the emulator is for the test to see.
            with self._lock:
                self._error = raised


class RealTimeLine(mcu.LineBase):
    """The screen's serial line of an app on the computer's clock, with the
    members of mcu.Line. Its reads and its `sleep` wait for real. The app
    calls `screen_sent`, from its own thread, with the bytes that the screen
    sends.

      - `write(data)` gives the screen the bytes that the line's user wrote.
      - `using()`, if given, is called before each read, each `sleep`, and
        each `in_waiting`, and again every _WAIT_STEP seconds while one of
        them waits. For the test's line, `using` raises an error of the
        app's code, so that a wait fails as soon as the error happens.
        `using` is called without the line's lock, because it takes the
        app's own.
      - `most_wait`, if given, is the most that a read without a time limit
        waits, in seconds, before it raises NxwrightError."""

    def __init__(self, write, using=None, most_wait: float = None):
        super().__init__()
        self._write = write
        self._using = using if using is not None else lambda: None
        self._most_wait = most_wait
        # Held to read or change the two attributes below, and notified
        # when one changes.
        self._arrival = threading.Condition()
        self._arrived = bytearray()     # what the screen sent, and no read took yet
        self._closed = False

    def screen_sent(self, data: bytes):
        """Receives the bytes the screen sends."""
        with self._arrival:
            self._arrived += data
            self._arrival.notify_all()

    def write(self, data: bytes) -> int:
        """Sends `data` to the screen, and returns how many bytes that is.
        Raises LineClosed once the line is closed."""
        with self._arrival:
            closed = self._closed
        if closed:
            raise mcu.LineClosed("the simulation closed the line")
        self._write(bytes(data))
        return len(data)

    @property
    def in_waiting(self) -> int:
        """How many bytes a read would return without waiting."""
        self._using()
        self._more(time.monotonic())
        return len(self._waiting)

    def sleep(self, seconds: float):
        """Waits for `seconds` seconds. Raises LineClosed if the line is
        closed by then, so that an emulator that only sleeps ends too.
        Raises ValueError if `seconds` is negative, the same as
        time.sleep."""
        if seconds < 0:
            raise ValueError("sleep length must be non-negative")
        self._using()
        deadline = time.monotonic() + seconds
        while True:
            with self._arrival:
                if self._closed:
                    raise mcu.LineClosed("the simulation closed the line")
                left = deadline - time.monotonic()
                if left <= 0:
                    return
                self._arrival.wait(min(left, _WAIT_STEP))
            self._using()

    def close(self):
        """Closes the line. The app runs on."""
        with self._arrival:
            self._closed = True
            self._arrival.notify_all()

    def hand_over_to(self, other: "RealTimeLine"):
        """Moves the bytes that the screen sent and that were not read yet
        to `other`, the line of whoever reads the screen next."""
        with self._arrival:
            unread = bytes(self._waiting) + bytes(self._arrived)
            self._waiting.clear()
            self._arrived.clear()
        if unread:
            other.screen_sent(unread)

    def _deadline(self):
        """Returns the time at which a read that starts now stops waiting,
        on time.monotonic's clock, or None if the read has no time limit."""
        self._using()
        return None if self.timeout is None else time.monotonic() + self.timeout

    def _more(self, deadline) -> bool:
        """Waits until `deadline` for more bytes from the screen, and adds
        them to those waiting. Returns whether any came, which is always
        False once the line is closed."""
        started = time.monotonic()
        while True:
            with self._arrival:
                if self._arrived:
                    self._waiting += self._arrived
                    self._arrived.clear()
                    return True
                if self._closed:
                    self._over = True
                    return False
                now = time.monotonic()
                if deadline is None:
                    if self._most_wait is not None and now - started >= self._most_wait:
                        raise NxwrightError(
                            "the screen sent nothing in %d seconds, and the read has no time "
                            "limit. Please give the line a timeout." % self._most_wait)
                    left = _WAIT_STEP
                else:
                    left = deadline - now
                    if left <= 0:
                        return False
                self._arrival.wait(min(left, _WAIT_STEP))
            self._using()
