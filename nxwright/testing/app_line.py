"""The screen's serial line, joined to a Simulation in the same process
(simulation.py), for the Python code that plays the MCU in a test.

An AppLine has the members of mcu.Line, the line that an MCU emulator gets
from mcu.open (nxwright/mcu/). It does not wait for real. A read that
waits, and a `sleep`, let the simulation's time pass instead, in whole
milliseconds, so that minutes of the app's time take a moment, and a run
goes the same way every time.

The line's user cannot always let as much time pass as it waits for. An
emulator that run_with_emulator runs has a set number of seconds, after
which its line closes (emulator_run.py). A test has no limit, and an
emulator beside a test has only the time that the test gives it
(app_simulation.py). The line's `time` argument is the object that sets
this limit, with two members:
  - `pass_time(milliseconds)` lets up to that much of the simulation's time
    pass, and returns how much did. It returns less than it was asked only
    when the user's time ran out.
  - `over` is whether the user's time is over. The line is then closed, the
    same as mcu.Line once the simulation has closed its end.
FixedTime, in this module, is the object for run_with_emulator.
"""
from nxwright import NxwrightError, mcu

# How many times in a row the line may be used without letting the
# simulation's time pass, before the line stops the test.
MOST_CALLS_WITHOUT_WAITING = 100_000
# How much of the simulation's time a read lets pass at once while it waits
# without a time limit, in milliseconds.
_STEP_WITHOUT_LIMIT = 1000


class FixedTime:
    """`seconds` seconds of a simulation's time, after which the line is
    closed. `advance(milliseconds)` lets that much of the simulation's time
    pass. `left` is how much is left, in milliseconds."""

    def __init__(self, advance, seconds: float):
        self._advance = advance
        self.left = max(round(seconds * 1000), 0)

    @property
    def over(self) -> bool:
        return self.left == 0

    def pass_time(self, milliseconds: int) -> int:
        step = min(milliseconds, self.left)
        if step > 0:
            self._advance(step)
        self.left -= step
        return step


class AppLine(mcu.LineBase):
    """The screen's serial line, joined to a Simulation.

    `time` says how much time the line's user may let pass (the module's
    docstring). `receive(data)` gives the screen the bytes that the user
    wrote. The simulation's `sending` has to be this line's `screen_sent`,
    or a function that calls it. `simulation` is set once the Simulation
    exists, because a Simulation sends its first bytes while it is created.

    `most_wait`, if given, is the most a read without a time limit lets
    pass, in milliseconds. Such a read then raises NxwrightError rather
    than wait without end for bytes that never come. `user` is who uses
    the line, as a message says it: "the emulator", or "the test".

    `received` is what the screen received from the line's user, and `sent`
    what the screen sent, each as a bytearray."""

    def __init__(self, time, receive, most_wait: int = None, user: str = "the emulator"):
        super().__init__()
        self._user = user
        self.simulation = None
        self.received = bytearray()
        self.sent = bytearray()
        self._time = time
        self._receive = receive
        self._most_wait = most_wait
        self._over = time.over
        # How much of the simulation's time this line has let pass, in
        # milliseconds. The line counts it itself, because the simulation's
        # own clock starts again from 0 when the app starts again.
        self._passed = 0
        # How many times in a row the line was used without letting time
        # pass (_used).
        self._calls_without_waiting = 0

    def screen_sent(self, data: bytes):
        """Receives the bytes the screen sends."""
        self.sent += data
        self._waiting += data

    def write(self, data: bytes) -> int:
        """Sends `data` to the screen, and returns how many bytes that is.
        The screen runs the instructions in `data` at once. Raises LineClosed
        once the line is closed."""
        self._used()
        if self._over:
            raise mcu.LineClosed("the simulation closed the line")
        self.received += data
        self._receive(bytes(data))
        return len(data)

    @property
    def in_waiting(self) -> int:
        """How many bytes a read would return without waiting."""
        self._used()
        return len(self._waiting)

    def sleep(self, seconds: float):
        """Lets `seconds` seconds of the simulation's time pass. Raises
        LineClosed if the user's time is over by then, so that an emulator
        that only sleeps ends too. Raises ValueError if `seconds` is
        negative, the same as time.sleep."""
        if seconds < 0:
            raise ValueError("sleep length must be non-negative")
        self._used()
        self.pass_time(round(seconds * 1000))
        if self._over:
            raise mcu.LineClosed("the simulation closed the line")

    def close(self):
        """Closes the line. The app runs on."""
        self._over = True

    def hand_over_to(self, other: "AppLine"):
        """Moves the bytes that the screen sent and that were not read yet
        to `other`, the line of whoever reads the screen next."""
        other._waiting += self._waiting
        self._waiting.clear()

    def pass_time(self, milliseconds: int):
        """Lets `milliseconds` of the simulation's time pass, or what is
        left of the user's time if that is less. Closes the line once the
        user's time is over."""
        left = milliseconds
        while left > 0 and not self._over:
            passed = self._time.pass_time(left)
            if passed > 0:
                self._calls_without_waiting = 0
            self._passed += passed
            left -= passed
            if self._time.over:
                self._over = True

    def _deadline(self):
        """Returns when a read that starts now stops waiting, in milliseconds
        of the simulation's time since the line was made, or None if the
        read has no time limit. Each read calls `_deadline` once, so
        `_deadline` also counts the read as a use of the line."""
        self._used()
        return None if self.timeout is None else self._passed + round(self.timeout * 1000)

    def _more(self, deadline) -> bool:
        """Lets the simulation's time pass until the screen sends bytes, or
        until `deadline`, or until the user's time is over. Returns whether
        bytes came."""
        count, started = len(self._waiting), self._passed
        while len(self._waiting) == count and not self._over:
            if deadline is None:
                wait = _STEP_WITHOUT_LIMIT
                if self._most_wait is not None and self._passed - started >= self._most_wait:
                    raise NxwrightError(
                        "the screen sent nothing in %d seconds of the app's time, and the "
                        "read has no time limit. Please give the line a timeout."
                        % (self._most_wait // 1000))
            else:
                wait = deadline - self._passed
            if wait <= 0:
                return False
            # Wait only until the next thing the screen does by itself,
            # such as a timer's event, because only that can send bytes.
            due = self.simulation.next_due()
            if due is not None:
                wait = min(wait, max(due - self.simulation.clock, 1))
            self.pass_time(wait)
        return len(self._waiting) > count

    def _used(self):
        """Counts one use of the line. Raises NxwrightError once the line
        was used MOST_CALLS_WITHOUT_WAITING times in a row without letting
        time pass, because the app cannot do anything meanwhile, and such a
        loop would never end."""
        self._calls_without_waiting += 1
        if self._calls_without_waiting > MOST_CALLS_WITHOUT_WAITING:
            raise NxwrightError(
                "%s used the line %d times in a row without waiting, so the "
                "simulation's time cannot pass. Please make %s wait with "
                "line.sleep, or in a read" % (self._user, MOST_CALLS_WITHOUT_WAITING, self._user))
