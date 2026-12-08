"""Debugging a running simulation (testing/simulation.py).

A test's run is recorded whole before the debugger moves through it
(adapter.py). A simulation never ends, so it is debugged while it runs. It
runs on a thread of its own, recorded as it goes by a Recorder that keeps
its last KEEP steps. Before each statement, the recorder's watch asks
whether the debugger stops there: at a breakpoint's line, where a step
forward from the present ends, or where the debugger asked to pause. Once
stopped, the thread waits. The debugger moves through what was recorded,
backward and forward (replay.py), and moving forward past the present lets
the thread go on.

The simulation's time follows the clock on the wall while it runs, and
stands still while it is paused or stopped. Timers run one at a time,
presses and the serial line taking their turns between them. When the app's
events take longer than its timers' periods, a late timer runs once, at
once, as a screen runs it, rather than once for each period missed: the
simulation's time then falls behind the wall's. A `delay` holds the thread for
as long as it lasts, as it holds the screen; presses and typed instructions
wait meanwhile. After each thing that happens, the thread sends the drawing
of the page shown and the log's new lines; while an event runs long, as one
drawing a chart, it sends them too, from the values in progress, as the
Editor's simulator shows a long event drawing: LIVE_DRAWING seconds after
the last drawing ended, or as long as it took if longer. When only the points of
the page's waveforms changed, such as while a waveform generator sends them,
the thread sends those points on their own, at most once every WAVES_PACE
seconds. The panel paints them over the last drawing, so that a waveform fed
fast moves smoothly without the cost of drawing the whole page.

A look reads the simulation's values, and changes nothing. Looks are done
on the simulation's thread too, so that a look never finds the simulation
half changed. While the simulation runs, a look takes its turn with the
presses. While the debugger holds the thread stopped, a look is done at
once, the same way the debugger's own views read the simulation then. A
change outside the screen, such as starting a signal generator
(change_outside), runs none of the app's code, so it takes its turn the same
way as a look. Once a generator runs, its points take turns with the timers.
A value generator's instruction can run the app's code, the way a `click`
runs an event, and that code is recorded, and stops at a breakpoint, the
same way as a timer's event.

An error in the code, such as a division by zero, stops the simulation as
on an exception, at the last step recorded; continuing goes on from there.
An app that does not build, or whose start fails, ends the session.

A simulation can also run without a debugger, for a test or for
`nxwright simulate` on the computer's clock (testing/real_time.py). It is
then made with `record` false, and records no step, because nothing would
read them. No statement is watched, so it stops only at an error in the
code. `notify` then gets "stopped" with the exception itself, and whoever
made the simulation calls `resume` to let the app go on.
"""
from collections import deque
from pathlib import Path
import threading
import time

from nxwright.debug_adapter.replay import Timeline, path_key
from nxwright.source.defines import LAUNCH_CONFIGURATION, overriding_defines
from nxwright.testing.recording import Recorder
from nxwright.testing.simulation import Simulation

# How many of its last steps a simulation's recording keeps.
KEEP = 1_000_000
# The longest the thread waits before looking at the clock again, in seconds.
_LONGEST_WAIT = 0.25
# How often, in seconds, a long event's drawing in progress is sent.
LIVE_DRAWING = 0.1
# The shortest time, in seconds, between two sendings of the waveforms' new
# points: one frame of a display that shows 60 frames a second.
WAVES_PACE = 1 / 60
# What the GPIO pins were last sent as before any were: unlike any pins, so
# that the first news sends them, None for a screen without GPIO included.
_NOT_SENT = object()
# The kind of a look in the queue of actions: it changes nothing, and is
# never replaced by another.
_LOOK = object()


class Ended(Exception):
    """Raised on the simulation's thread once the session ends, to leave
    the event running."""


class WallClock:
    """The time on the wall, and waiting for it to pass. A test may give the
    live simulation a clock of its own, moved by hand, so that tests of the
    pacing do not rest on how fast the machine runs."""

    def now(self) -> float:
        """The time on the wall, in seconds, from an arbitrary start."""
        return time.monotonic()

    def wait(self, condition: threading.Condition, seconds: float):
        """Waits `seconds` on `condition`, which the caller holds, or less
        when it is notified."""
        condition.wait(seconds)


class LiveSimulation:
    """A simulation running on its own thread, which the debugger stops.

    `notify(kind, body)` is called from the thread: "stopped", with the
    position and the reason, and the "description" of an error with its
    "exception"; "starting", with a StartProgress (simulation.py), as each
    start of the app compiles its pages; "drawing", with the simulation,
    after each thing that changed it; "leaving", with the simulation,
    before it leaves the page shown; "waves", with the simulation, when its
    waveforms' points alone changed; "log", with the log's new lines;
    "gpio", with the GPIO pins (Simulation.pins), at the start and whenever
    they change; and "failed", with the exception that kept the app from
    starting. `start` starts the
    thread. The other methods are the debugger's, called from the adapter's
    thread. `sending`, `cards`, `eeprom_file`, `pinyin_table`, and `inputs`
    are the simulation's (simulation.py). `defines` gives app.toml's defines new
    values, {name: value as text}, for all the simulation reads. `generators`
    gives the settings (signal_generators.py) of each signal generator that
    starts with the simulation; if the app refuses one, such as for a
    waveform the app lacks, the start fails. `wall` is the clock on the wall
    the simulation's time follows, a WallClock unless given.
    `defines_source` is where the values of `defines` come from
    (defines.overriding_defines). With `record` false, the simulation
    records no step (the module's docstring).

    `start_wait` is how long, in seconds, the app's first start waits for a
    call to `allow_start`. The caller makes that call once the app may
    start, such as when a program has connected to the serial line. If
    `start_wait` passes first, the app starts anyway, and `notify` is called
    with "wait_over" and the seconds waited. Work given to the thread during
    the wait stays in the thread's queue until the app has started."""

    def __init__(self, source_folder, page=None, values=None, eeprom=b"", notify=None,
                 sending=None, cards=None, log_formats=None, wall: WallClock = None,
                 eeprom_file: Path = None, pinyin_table=None, inputs: dict = None,
                 defines: dict = None, generators=(), start_wait: float = 0,
                 record: bool = True, defines_source: str = LAUNCH_CONFIGURATION):
        self.recorder = Recorder(keep=KEEP)
        self._record = record
        self._defines = defines or {}
        self._defines_source = defines_source
        self.timeline = Timeline(self.recorder)
        self.simulation = None
        self.breakpoints = set()     # {(path_key, line)}
        self._arguments = (source_folder, page, values, eeprom, sending, cards, log_formats,
                           eeprom_file, pinyin_table, inputs)
        self._generators = generators
        self._start_wait = start_wait
        # Whether allow_start was called, so that the app's first start no
        # longer waits.
        self._start_allowed = False
        self._notify = notify
        self._wall = wall if wall is not None else WallClock()
        self._condition = threading.Condition()
        self._actions = deque()      # (action, kind): what to do next on the thread, in order
        self._waiting = False        # whether the thread waits at a step
        self._paused = False         # whether the thread waits between events
        self._pause_asked = False
        self._ended = False
        self._busy = False           # whether the thread is doing something
        self._rule = None            # where a step forward stops, as position -> bool
        self._keys = {}              # {(run, file): its path_key}
        self._anchor = None          # (wall clock, simulation clock), when time last restarted
        # How far the simulation's clock was ahead of the wall's when it last
        # stopped, a `delay` not yet waited out, in milliseconds.
        self._owed = 0
        self._logged = 0
        self._drawn = None           # the simulation's `changes` when last drawn
        self._pins_sent = _NOT_SENT  # the GPIO pins as last sent
        # The simulation's `wave_changes` when its waveforms' points were last
        # sent, in a drawing or on their own, 0 before any point; and when
        # they last were sent on their own, by the clock on the wall.
        self._waves_sent = 0
        self._waves_at = 0.0
        # When the drawing was last sent, or the work running began; when it
        # was last sent; both by the clock on the wall; and how long the last
        # drawing took, in seconds.
        self._sent_at = 0.0
        self._drawn_at = 0.0
        self._drawing_time = 0.0
        self._thread = threading.Thread(target=self._main, name="simulation", daemon=True)

    # The debugger's side.

    def start(self, stop_on_entry: bool):
        """Starts the simulation, stopping at its first step when asked."""
        if stop_on_entry:
            self._rule = lambda position: True
        self._thread.start()

    def allow_start(self):
        """Lets the app start, if its first start still waits (`start_wait`)."""
        with self._condition:
            self._start_allowed = True
            self._condition.notify_all()

    @property
    def present(self) -> int:
        """The position of the last step recorded, or None before any."""
        self.timeline.catch_up()
        return len(self.timeline) - 1 if len(self.timeline) > self.timeline.first else None

    def resume(self, rule=None):
        """Lets the simulation go on, stopping at a breakpoint, or where
        `rule(position)` holds for a new step."""
        with self._condition:
            self._rule = rule
            self._waiting = self._paused = False
            self._anchor = None
            self._condition.notify_all()

    def pause(self):
        """Stops the simulation: at its next step while something runs, or
        between events, at the last step recorded."""
        with self._condition:
            if self._waiting or self._paused:
                return
            if self._busy:
                self._pause_asked = True
            else:
                self._paused = True
                self._stop(self.present, "pause")

    def act(self, action, kind: str = None):
        """Has the thread do `action(simulation)`, once what it does is done.
        An action of a `kind`, such as a move of the press, replaces one of
        the same kind still waiting last in the queue. Returns the action
        replaced, or None."""
        with self._condition:
            replaced = None
            if kind is not None and self._actions and self._actions[-1][1] == kind:
                replaced = self._actions.pop()[0]
            self._actions.append((action, kind))
            self._condition.notify_all()
        return replaced

    def look(self, read):
        """Has the thread do `read(simulation)`, which changes nothing: in
        turn with the actions while the simulation runs, and at once while
        the debugger holds it stopped. The simulation is None while the app
        is still starting. `read` must not raise."""
        with self._condition:
            self._actions.append((read, _LOOK))
            self._condition.notify_all()

    def change_outside(self, change):
        """Has the thread do `change(simulation)`, which changes something
        outside the screen, such as its signal generators, and runs none
        of the app's code. It takes its turn the same way as a look, so it is done at
        once while the debugger holds the simulation stopped. The log's new
        lines are then sent. `change` must not raise."""
        def changed(simulation):
            change(simulation)
            if simulation is not None:
                self._send_news()
        self.look(changed)

    @property
    def stopped(self) -> bool:
        """Whether the debugger holds the simulation stopped, at a step or
        paused between events."""
        with self._condition:
            return self._waiting or self._paused

    @property
    def over(self) -> bool:
        """Whether the thread has ended, the session over or the app's start
        failed: nothing it is given to do will be done."""
        with self._condition:
            if self._ended:
                return True
        return self._thread.ident is not None and not self._thread.is_alive()

    def end(self):
        """Ends the session: the thread leaves what it runs and stops."""
        with self._condition:
            self._ended = True
            self._condition.notify_all()

    # The thread's side.

    def _main(self):
        # The thread starts with no context of its own, so the simulation's
        # new values of app.toml's defines are set here for all it reads.
        with overriding_defines(self._defines, self._defines_source):
            self._run()

    def _run(self):
        (source_folder, page, values, eeprom, sending, cards, log_formats,
         eeprom_file, pinyin_table, inputs) = self._arguments
        self.recorder.watch = self._watch
        # Busy while the app starts, so that a pause meanwhile waits for a step.
        with self._condition:
            self._busy = True
        try:
            self._wait_to_start()
            self.simulation = Simulation(source_folder, page, values,
                                         self.recorder if self._record else None, eeprom,
                                         sending=sending, leaving=self._page_leaving,
                                         cards=cards, log_formats=log_formats,
                                         eeprom_file=eeprom_file, pinyin_table=pinyin_table,
                                         inputs=inputs,
                                         starting=lambda progress: self._notify("starting",
                                                                                progress))
            for settings in self._generators:
                self.simulation.start_generator(settings)
        except Ended:
            return
        except Exception as error:
            # An app that does not build, or whose start fails, ends the
            # session. The session is over before the adapter is told, so
            # a request that comes after `terminated` is refused at once.
            # Left for this thread, it would never be answered.
            self.end()
            self._notify("failed", error)
            return
        finally:
            with self._condition:
                self._busy = False
        self._send_news()
        with self._condition:
            if self._pause_asked and not self._paused:
                self._pause_asked = False
                self._paused = True
                self._stop(self.present, "pause")
        while True:
            with self._condition:
                self._hold(lambda: self._paused or self._waiting)
                if self._ended:
                    return
                if self._anchor is None:
                    # Time starts again: a delay not waited out still holds.
                    self._anchor = (self._wall.now(), self.simulation.clock - self._owed)
                    self._owed = 0
            now = self._now()
            if self.simulation.clock > now:
                # A delay holds the screen until the wall clock catches up;
                # presses and typed instructions wait in the queue.
                self._wait((self.simulation.clock - now) / 1000)
                continue
            with self._condition:
                # Taken with the look for a pause, and marked busy at once,
                # so that a pause cannot slip between the two.
                if self._paused or self._waiting or self._ended:
                    continue
                action, kind = self._actions.popleft() if self._actions else (None, None)
                time_passes = action is None and int(now) > self.simulation.clock
                self._busy = (action is not None and kind is not _LOOK) or time_passes
            if kind is _LOOK:
                action(self.simulation)
            elif action is not None:
                self._do(lambda: action(self.simulation))
            else:
                if time_passes:
                    # Up to the next timer due, at most: timers run one at a
                    # time, and presses and the serial line take their turns
                    # between them.
                    due = self.simulation.next_due()
                    until = int(now) if due is None else min(int(now), due)
                    self._do(lambda: self.simulation.advance(
                        max(until - self.simulation.clock, 0)))
                    self._skip_missed_ticks()
                due = self.simulation.next_due()
                wait = _LONGEST_WAIT if due is None else \
                    min(max(due - self._now(), 0) / 1000, _LONGEST_WAIT)
                if wait > 0 and (self.simulation.changes != self._drawn
                                 or self.simulation.wave_changes != self._waves_sent):
                    # Nothing to do now, so send any drawing held back while
                    # work waited, and any points held back by their pace.
                    self._send_news()
                    if self.simulation.wave_changes != self._waves_sent:
                        # Points still held back go once their pace allows.
                        wait = min(wait, WAVES_PACE)
                self._wait(wait, True)

    def _wait_to_start(self):
        """Waits for `allow_start`, for up to `start_wait` seconds by the
        clock on the wall. If that time passes first, calls `notify` with
        "wait_over". Raises Ended if the session ends meanwhile."""
        if self._start_wait <= 0:
            return
        deadline = self._wall.now() + self._start_wait
        with self._condition:
            while not self._start_allowed:
                if self._ended:
                    raise Ended
                left = deadline - self._wall.now()
                if left <= 0:
                    break
                # Waits in steps, because a single wait longer than
                # threading.TIMEOUT_MAX seconds raises OverflowError.
                self._wall.wait(self._condition, min(left, _LONGEST_WAIT))
            allowed = self._start_allowed
        if not allowed:
            self._notify("wait_over", self._start_wait)

    def _skip_missed_ticks(self):
        """When the wall clock has already passed a timer's next run, as when
        the app's events take longer than its timers' periods, the timer
        runs once, at once, rather than once for each period missed: the
        simulation's time falls behind the wall's."""
        due = self.simulation.next_due()
        if due is not None and self._now() > due:
            with self._condition:
                if self._anchor is not None:
                    self._anchor = (self._wall.now(), due)

    def _now(self) -> float:
        """The simulation's time now, by the wall clock since time restarted."""
        if self._anchor is None:
            return self.simulation.clock
        restarted, clock = self._anchor
        return clock + (self._wall.now() - restarted) * 1000

    def _wait(self, seconds: float, until_action: bool = False):
        """Waits `seconds`, or less when an action comes and `until_action`."""
        with self._condition:
            if not self._ended and not (until_action and self._actions):
                self._wall.wait(self._condition, seconds)

    def _do(self, work) -> bool:
        """Does `work`, the thread marked busy, then sends the drawing and
        the log. An error in the code stops the simulation as on an
        exception. Returns False once the session ended."""
        # A drawing in progress comes only once the work has run LIVE_DRAWING.
        self._sent_at = self._wall.now()
        try:
            work()
        except Ended:
            return False
        except Exception as error:
            with self._condition:
                self._paused = True
                # The error's own text for an agent, or its kind when it has none.
                self._stop(self.present, "exception", "%s: %s" % (type(error).__name__, error),
                           str(error) or type(error).__name__, error)
        finally:
            with self._condition:
                self._busy = False
        if self.simulation is not None:
            # A pause shows the present, held back or not.
            self._send_news(busy=self._more_waiting() and not self._pause_asked)
        with self._condition:
            if self._pause_asked and not self._paused:
                self._pause_asked = False
                self._paused = True
                self._stop(self.present, "pause")
        return True

    def _page_leaving(self):
        """The page about to be left is drawn as its code left it: a page
        without background is drawn over it. Before the app has started,
        nothing shows yet."""
        if self.simulation is not None:
            self._notify("leaving", self.simulation)
            self._send_news(in_progress=True)

    def _more_waiting(self) -> bool:
        """Whether more work waits to run now: a press, an instruction, or a
        timer due."""
        with self._condition:
            if self._actions:
                return True
        due = self.simulation.next_due() if self.simulation is not None else None
        return due is not None and due <= self._now()

    def _send_news(self, in_progress: bool = False, busy: bool = False):
        """Sends the drawing, when the state changed since the last, or when
        `in_progress`, an event running long, and a page shows; and the log's
        new lines. `busy`, more work waiting, holds the drawing back until
        its turn comes, as in progress. When no drawing goes, and the
        waveforms' points changed since they were last sent, sends them
        alone, WAVES_PACE apart at least. A failure to send any of them goes
        to the log rather than ending the thread."""
        try:
            changed = in_progress or self.simulation.changes != self._drawn
            # While a new page's load event runs, the screen still shows the
            # page before, which the panel keeps.
            loading = in_progress and self.simulation.loading
            # Drawing after each of many instructions arriving fast would hold
            # them up; the last, with nothing waiting, is drawn at once.
            early = busy and self._wall.now() - self._drawn_at < max(LIVE_DRAWING,
                                                                     self._drawing_time)
            shows = self.simulation.page is not None and not loading
            if changed and shows and not early:
                self._drawn = self.simulation.changes
                # A drawing has the waveforms' points as they are.
                self._waves_sent = self.simulation.wave_changes
                began = self._wall.now()
                try:
                    self._notify("drawing", self.simulation)
                finally:
                    # Timed from its end, failed or not, so that the event's
                    # own work goes on between drawings in progress, however
                    # long one takes.
                    self._sent_at = self._drawn_at = self._wall.now()
                    self._drawing_time = self._sent_at - began
            elif shows and self.simulation.wave_changes != self._waves_sent \
                    and self._wall.now() - self._waves_at >= WAVES_PACE:
                self._waves_sent = self.simulation.wave_changes
                self._waves_at = self._wall.now()
                self._notify("waves", self.simulation)
        except Exception as error:
            self.simulation.log.append((self.simulation.clock, "the panel could not be drawn: "
                                        "%s: %s" % (type(error).__name__, error)))
        lines = self.simulation.log[self._logged:]
        self._logged = len(self.simulation.log)
        if lines:
            self._notify("log", lines)
        pins = self.simulation.pins()
        if pins != self._pins_sent:
            self._pins_sent = pins
            self._notify("gpio", pins)

    def _watch(self, position: int, step):
        """Before each statement: sends a long event's drawing in progress
        when it is time, and stops there when the debugger should."""
        self.timeline.catch_up()
        # At least as long as the last drawing took passes between two, so
        # that drawing takes half of a long event's time at most.
        between = max(LIVE_DRAWING, self._drawing_time)
        if self.simulation is not None and not self.simulation.loading and \
                self._wall.now() - self._sent_at >= between:
            self._send_news(in_progress=True)
        with self._condition:
            if self._ended:
                raise Ended()
            reason = None
            if self._rule is not None and self._rule(position):
                reason = "step"
            elif self.breakpoints and self.timeline.starts_line(position) and \
                    (self._key(step), step.place.line) in self.breakpoints:
                reason = "breakpoint"
            elif self._pause_asked:
                reason = "pause"
            if reason is None:
                return
            self._rule, self._pause_asked = None, False
            self._waiting = True
            self._stop(position, reason)
            self._hold(lambda: self._waiting)
            if self._ended:
                raise Ended()

    def _hold(self, stopped):
        """Waits while `stopped()` holds, the condition held, taking each
        look that comes meanwhile: the thread stands still, so a look reads
        the simulation as it stands, an event's values in progress included.
        The looks run with the condition let go, so that the debugger's
        requests are not held up meanwhile."""
        while stopped() and not self._ended:
            looks = [read for read, kind in self._actions if kind is _LOOK]
            if not looks:
                self._condition.wait()
                continue
            self._actions = deque(entry for entry in self._actions if entry[1] is not _LOOK)
            self._condition.release()
            try:
                for read in looks:
                    read(self.simulation)
            finally:
                self._condition.acquire()

    def _key(self, step) -> str:
        file = (step.run, step.place.file)
        if file not in self._keys:
            self._keys[file] = path_key(self.timeline.path_of(step.place, step.run))
        return self._keys[file]

    def _stop(self, position, reason: str, description: str = None, error: str = None,
              exception: Exception = None):
        """Tells the debugger the simulation stopped at `position`, keeping
        what is left of a delay for when it goes on. A stop on an exception
        also has the `error` in words, for an agent's reply, and the
        `exception` itself."""
        if self.simulation is not None and self._anchor is not None:
            self._owed = max(self.simulation.clock - self._now(), 0)
        self._notify("stopped", {"position": position, "reason": reason,
                                 "description": description, "error": error,
                                 "exception": exception})
