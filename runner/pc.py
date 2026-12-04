"""The PC client's window (#940, spec #922 D3-D6, D17): finding it, its client area's size for a run, and the PC window
controller, a MaaFramework custom controller that wraps a Win32 controller of the window and speaks to MaaFramework as
the emulator does (the Android package, back key 4, `dumpsys window`), so the pipeline and the bot stay as they are.

The window's state comes from a Windows object (Win32Windows, or a test's fake): the one seam the controller adds
(spec #922 "Testing Decisions"). Before each screencap and each input the controller looks at the window: gone,
minimized or a client area not 16:9 and it calls nothing of the inner controller, answers with a black frame or a
failure, and holds the problem, which the runner reads each tick and stops the run by (D10). A minimized window is
the point: MaaFramework's background screencap makes a minimized window transparent and shows it unactivated (v5.16.1
PseudoMinimizeHelper.cpp), which changes the user's window. A minimize between the look and the screencap is a known
gap.

Input (D6, #946): the run's inner controller takes the methods #943 selected live, MOUSE (PostMessageWithWindowPos)
and KEYBOARD (PostMessage, for Esc); they are not a setting. A WindowPos method moves the window under the user's cursor
for each message and MaaFramework v5.16.1 does not move it back on a successful release (it does on inactive), so after each
release the controller waits BACK_AFTER, sends inactive and looks at the window rect again, as lc-helper does (device.py
WINDOW_BACK_AFTER, window_back): a window not back where it was at the press holds PcInputFailed, as an input the inner
controller did not take does. Restoring the window on release would require a change to upstream MessageInput,
which still restores on inactive, destruction or failure. A held problem ends the controller's use: no
screencap or input goes to the inner controller after it. Each touch is
printed as the emulator's console prints it, `x: X, y: Y, width: W, height: H` in the client area's pixels (D7), which
tools/live/evidence.py reads from the run log. The screenshot tools make the inner controller with mouse and keyboard
Null, so MaaFramework builds no input unit for it (v5.16.1 Win32ControlUnitMgr.cpp: an unknown method, Null among them,
gives none, and the connect still succeeds). The methods that move the cursor, take the foreground or need a driver are
listed in FORBIDDEN and refused by name.

The user's mouse and keyboard (#994): a WindowPos method aims at the user's real cursor, so a click sent while the user
moves the mouse may land elsewhere. Before each press (a touch down, a click, a swipe; not a move inside one, not Esc,
which is a keyboard message to the window) the controller waits until the Windows object says the user has left the
mouse and keyboard alone IDLE_BEFORE s (GetLastInputInfo), logging the wait when it starts and how long it took. A press
the user's input came during goes through as sent, logged and counted in the run's summary. One wait over IDLE_GIVE_UP
holds PcUserActive. The bot's own input never reads as the user's: PostMessageWithWindowPos only posts messages and
moves the window (SetWindowPos), with block_input and track_hardware_mouse off (Win32ControlUnitMgr.cpp), and neither
call updates GetLastInputInfo (v5.14.3 and v5.16.1 MessageInput.cpp are the same file). The root-cause fix is a method
that does not aim at the real cursor: #943's condition D retests the three methods with the user moving the mouse, and
the wait stays until it shows one that holds. Each press is decided at its send, after its last look: the runner's
stop, the wait's deadline and the user's last input read again there, under a gate the runner's stop takes too
(stop_waiting), so a stop that came before sends nothing, a deadline passed during the look gives up, and an input since
the wait starts the wait again. From the stop on only the release of a press or a key already out goes; a lock keeps
each press, move and release in order with the release MaaFramework's post_stop sends from the runner's thread
(ControllerAgent.cpp auto_release_pressed). That release covers only the touches of MaaFramework's own clicks and swipes
(auto_up): a touch down the bot sends itself (agent/actions.py drag, ControllerAgent.h TouchParam auto_up false) the
runner's end releases (release_held). A press the user's input came during is one whose last input falls between the
Windows ticks of its send (the read under the gate, before its job goes out, so an input in the gap below counts) and of
its release (the read once the release's job returned). A failed read of the last input waits on, and a give-up whose last read failed says so
(PcIdleUnknown). The wait blocks the bot's action that tapped, so the bot's clocks run on through it: a time limit that
spans taps (a floor's 45 min, a battle's 20, an event's 180 s, a battle hold's 6 s) counts it.

Known limits (#994). The gate decides a press and queues its job; the inner controller's own thread sends it later
(MessageInput.cpp touch_down: WM_MOUSEMOVE, 10 ms, then the button), so a stop or the user's input in that gap still
gets that press out. A WithWindowPos method aims at the live cursor, so some gap between the last look and the message
always stays; closing this one needs MaaFramework, and the root fix stays #943's condition D. A press that slipped out
so is released as any other. And post_stop's release runs on the runner's thread and puts the window back by a
SetWindowPos without SWP_ASYNCWINDOWPOS (v5.16.1 MessageInput.cpp restore_window_pos), so a hung game window could hold
the runner inside post_stop, short of its STOP_LIMIT (inferred from the source, not reproduced).
"""
from __future__ import annotations

import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np

CLASS, TITLE = "UnityWndClass", "LimbusCompany"  # AALC's init_handle (docs/research/aalc/02-recognition-and-input.md)
GAME = "com.ProjectMoon.LimbusCompany"  # the package the pipeline and the bot name (agent/recovery.py GAME)
# device.pc_size: the client area a run sets, by its height at 16:9
SIZES = {"720": (1280, 720), "900": (1600, 900), "1080": (1920, 1080), "1440": (2560, 1440)}
KEYS = {4: 27}  # Android keycode -> Windows virtual key: back is Esc
# MaaWin32InputMethodEnum values (maa/define.py) the PC window never takes, with why (spec #922 D6)
FORBIDDEN = {
    "Seize": 1,  # takes the foreground and the cursor
    "LegacyEvent": 1 << 3,  # moves the cursor
    "PostThreadMessage": 1 << 4,  # not implemented in MaaFramework v5.16.1 (Win32ControlUnitMgr.cpp)
    "SendMessageWithCursorPos": 1 << 5,  # moves the cursor (MessageInput.cpp prepare_mouse_position)
    "PostMessageWithCursorPos": 1 << 6,
    "Interception": 1 << 9,  # a driver
}
NULL = 0  # MaaWin32InputMethodEnum.Null: no input unit
# the run's input, selected live in #943 (6/6 clicks with the game in front, partly covered and another window focused;
# the cursor, the foreground, the style and the Z order unchanged; Esc closed the settings menu)
MOUSE = 1 << 8  # MaaWin32InputMethodEnum.PostMessageWithWindowPos
KEYBOARD = 1 << 2  # MaaWin32InputMethodEnum.PostMessage
BACK_AFTER = 0.05  # s from a release to inactive (lc-helper device.py WINDOW_BACK_AFTER)
RELEASE_LIMIT = 5.0  # s the run's end waits on the release of a touch the bot left down (Controller.release_held)
# the user's mouse and keyboard (#994): a press waits until the user has left both alone IDLE_BEFORE s (Windows'
# GetLastInputInfo); one wait over IDLE_GIVE_UP s holds PcUserActive. 1 s: #943's condition D live retest (2026-12-04)
# found WindowPos clicks do not land while the cursor moves (0 of 7: no tab selected, nothing else hit) and drags keep
# their direction, so a press only needs the mouse still at that moment, and 1 s without input says so (a moving mouse
# reports input many times a second, inferred); a click the user's motion spoils lands on nothing and the bot's
# recovery taps again. The user found 5 s too long. 10 min is well under a floor's 45 (agent/recovery.py FLOOR_LIMIT).
# IDLE_STEP: s at most between two looks while it waits, so the runner's stop ends a wait within it, well inside its STOP_LIMIT
IDLE_BEFORE, IDLE_GIVE_UP, IDLE_STEP = 1.0, 600.0, 0.5
# (GetTickCount, LASTINPUTINFO.dwTime) of a desk where no input came: the last one 2^31 - 1 ms (24.8 days) back, the
# farthest a 32-bit tick difference reads as before (idle_seconds); off Windows, and a test's fake desk
NO_INPUT = (0x7FFFFFFF, 0)
FRAME_POOL, PRINT_WINDOW = 1 << 1, 1 << 4  # MaaWin32ScreencapMethodEnum's background methods
BACKGROUND = FRAME_POOL | PRINT_WINDOW  # MaaWin32ScreencapMethodEnum.Background


class Problem(NamedTuple):
    """Why the window cannot be used: the runner's reason code (runner/session.py OWN_CODES), its params, the English
    reason."""
    code: str
    params: dict
    message: str


@dataclass(frozen=True)
class Look:
    """The window at one look: its client area's size, whether it is minimized, maximized or fullscreen, and its
    window rect (x, y, width, height) to put it back by."""
    width: int
    height: int
    minimized: bool = False
    maximized: bool = False
    fullscreen: bool = False
    rect: tuple = (0, 0, 0, 0)


def games(windows) -> list:
    """The handles of the game's windows among the top-level visible ones (D3)."""
    return [hwnd for hwnd, cls, title in windows.find() if cls == CLASS and title == TITLE]


def listed(windows) -> list[dict]:
    """The game's windows as the protocol's devices event lists them: title, client size, minimized."""
    out = []
    for hwnd in games(windows):
        if (look := windows.look(hwnd)) is not None:
            out.append({"title": TITLE, "width": look.width, "height": look.height, "minimized": look.minimized})
    return out


def trouble(look: Look | None, aspect: bool = True) -> Problem | None:
    """What keeps the window from use at this look: gone, minimized, or (with aspect) a client area not 16:9."""
    if look is None:
        return Problem("PcWindowGone", {}, "the game's window is gone")
    if look.minimized:
        return Problem("PcMinimized", {}, "the game's window is minimized")
    if aspect and (look.width <= 0 or look.width * 9 != look.height * 16):
        return Problem("PcNot16By9", {"width": look.width, "height": look.height},
                       f"the game's client area is {look.width}x{look.height}, not 16:9")
    return None


def resize(windows, hwnd, size: str, say):
    """Set the client area to device.pc_size for the run (D17): the top-left corner stays, the window is not activated
    and keeps its place in the stack. A fullscreen or maximized window and `keep` stay as they are. The function that
    puts the window back as it was, or None when nothing changed."""
    look = windows.look(hwnd)
    if size == "keep" or look is None:
        return None
    if look.fullscreen or look.maximized:
        say(f"the game's window is {'fullscreen' if look.fullscreen else 'maximized'}: its size stays "
            f"{look.width}x{look.height}")
        return None
    w, h = SIZES[size]
    if (look.width, look.height) == (w, h):
        return None
    windows.resize_client(hwnd, w, h)
    say(f"the game's client area {look.width}x{look.height} -> {w}x{h} for the run")
    rect = look.rect

    def restore():
        windows.place(hwnd, rect)
        say(f"the game's window put back at {rect[0]},{rect[1]} {rect[2]}x{rect[3]}")
    return restore


def win32_controller(hwnd, mouse: int = NULL, keyboard: int = NULL, make=None, screencap: int = BACKGROUND):
    """The inner controller of the window: MaaFramework's Win32 controller, background screencap (both methods, or the
    one named), mouse and keyboard Null unless named. A method of FORBIDDEN, or a screencap method that is not a
    background one, is refused (ValueError) before anything is made."""
    for which, method in (("mouse", mouse), ("keyboard", keyboard)):
        if (name := next((n for n, v in FORBIDDEN.items() if v == method), None)) is not None:
            raise ValueError(f"the {which} method {name} is forbidden for the PC window")
    if not screencap or screencap & ~BACKGROUND:
        from maa.define import MaaWin32ScreencapMethodEnum

        name = next((m.name for m in MaaWin32ScreencapMethodEnum if m.value == screencap), str(screencap))
        raise ValueError(f"the screencap method {name} is not a background one")
    if make is None:
        from maa.controller import Win32Controller as make
    ctl = make(hwnd, screencap, mouse, keyboard)
    ctl.set_screenshot_use_raw_size(True)  # the outer controller scales; coordinates reach the inner one 1:1
    return ctl


def input_controller(hwnd, make=None):
    """The inner controller of a run: win32_controller with #943's MOUSE and KEYBOARD."""
    return win32_controller(hwnd, mouse=MOUSE, keyboard=KEYBOARD, make=make)


def touch_line(x: int, y: int, look: Look) -> str:
    """A touch as the emulator's console prints it (tools/live/evidence.py TOUCH), in the client area's pixels."""
    return f"x: {x}, y: {y}, width: {look.width}, height: {look.height}"


def rect_text(rect) -> str:
    return f"{rect[0]},{rect[1]} {rect[2]}x{rect[3]}"


def idle_seconds(now: int, last: int) -> float:
    """Seconds from the tick count last (LASTINPUTINFO.dwTime, ms) to now (GetTickCount): both are 32-bit and wrap
    after 49.7 days, so the difference is taken modulo 2^32."""
    return ((now - last) & 0xFFFFFFFF) / 1000


def came_during(sent: int, released: int, last: int) -> bool:
    """Whether the input at tick last (LASTINPUTINFO.dwTime) came while a press was out: from the tick it went out at
    (sent) to the tick of its release (released), both GetTickCount, the same time base, each end counted. An input in
    the tick of either end cannot be put before or after it (the ticks are about 15.6 ms), and it counts: one counted
    that came just outside costs a log line, one missed hides a press that may have gone astray. Ticks wrap (modulo
    2^32), so each is taken from sent."""
    return (last - sent) & 0xFFFFFFFF <= (released - sent) & 0xFFFFFFFF


class Controller:
    """What the PC window controller does (D4), without MaaFramework: runner/pc_controller.py makes it a custom
    controller, and a test drives it as it is. It speaks through inner(hwnd), made at the connect. Each screencap and
    input looks at the window first (trouble); `problem` holds the first problem found, for the runner. After each
    release (a touch up, a click, a swipe) it puts the window back (back); `say` prints each touch (D7). Each press (a
    touch down, a click, a swipe) first waits for the user to leave the mouse and keyboard alone (idle_wait, #994), on
    the clock `clock`; the runner's stop ends a wait (stop_waiting). The #943 probe (tools/live/pc_input_probe.py) checks
    the window itself, per method, says nothing per touch and sends while the user moves the mouse (#943's condition
    D): window_back False, say a no-op, wait_idle False."""

    def __init__(self, hwnd, windows, inner=input_controller, sleep=time.sleep, say=None, window_back=True,
                 wait_idle=True, clock=time.monotonic):
        self.hwnd, self.windows, self.make_inner, self.sleep, self.clock = hwnd, windows, inner, sleep, clock
        self.say, self.window_back = say or (lambda line: print(line, flush=True)), window_back
        self.inner, self.problem, self.shape, self.pressed = None, None, (720, 1280, 3), None
        # #994: whether a press waits for the user, the runner's stop (set from its thread), the Windows tick the press
        # under way went out at, and for the run's summary the waits, their seconds and the presses the user's input
        # came during. last_idle: the last read of the user's last input; deadline: the give-up time of the press's wait
        self.wait_idle, self.stopping, self.sent_at, self.last_idle = wait_idle, False, None, None
        self.deadline = None
        self.waits, self.waited, self.busy_presses = 0, 0.0, 0
        # lock: each press, move, release and key, from its last look to its inner call: MaaFramework's post_stop
        # releases a contact or a key on the runner's thread (ControllerAgent.cpp auto_release_pressed) while the
        # action's thread presses, and waits for it (the module's known limits). gate: the
        # stop and the decision to send new input, taken together and briefly (no inner call waits under it), so the
        # runner's stop_waiting takes it too: input decided before the stop goes, none after. keys_down: the Windows
        # keys sent down and not yet up; contact: the touch a touch down put down and no touch up released yet
        self.lock, self.gate, self.keys_down, self.contact = threading.Lock(), threading.Lock(), set(), None

    def hold(self, problem: Problem) -> bool:
        if self.problem is None:
            self.problem = problem
        return False

    def ready(self, release: bool = False, sends: bool = False) -> Look | None:
        """The window at this look, when it can take a screencap or an input (sends); None, the problem held, when not.
        Once a problem is held nothing more goes to the window, the run stops on it (D10); once the runner stops the
        run no input goes (#994: MaaFramework moves and releases a contact whatever its down said, ControllerAgent.cpp
        handle_swipe, handle_click, auto_release_pressed). Either way the release of a press already sent (release)
        still goes: no button stays down, and the window is put back after it. That release goes out on any client
        area (a WindowPos move may put the window on a monitor of another DPI); only a window gone or minimized skips
        it. New input is decided again at its send (send)."""
        if not release and (self.problem is not None or (sends and self.stopping)):
            return None
        look = self.windows.look(self.hwnd)
        if (p := trouble(look, aspect=not release)) is not None:
            self.hold(p)
            return None
        return look

    def usable(self, sends: bool = False) -> bool:
        return self.ready(sends=sends) is not None

    def idle(self) -> float | None:
        """Seconds since the user's last keyboard or mouse input (the Windows object's input_ticks); None when the
        read failed. The last read's is kept (last_idle), for a give-up's reason."""
        ticks = self.windows.input_ticks()
        self.last_idle = None if ticks is None else idle_seconds(*ticks)
        return self.last_idle

    def idle_wait(self, end: float | None = None) -> float | None:
        """Before a press (#994): the seconds it waited until the user had left the mouse and keyboard alone
        IDLE_BEFORE s, 0.0 when they already had; None when the wait ended without that: the runner's stop, or
        IDLE_GIVE_UP s after it began, which holds PcUserActive (PcIdleUnknown when its last read failed). Each wake
        looks at the stop and that deadline before the read it woke to, and the last sleep ends at the deadline. Every
        wait, however it ends, logs how long it took and counts in the summary. The bot's own input does not count (the
        module's docstring). end: the deadline of a press whose wait starts again (pressing), which holds on to it; a
        wait that starts notes its deadline (deadline), for the press's send."""
        if not self.wait_idle:
            return 0.0
        if end is not None and self.clock() >= end:  # by the read at the send that sent it back here
            began = self.clock()
            self.hold(self.gave_up(self.last_idle))
            return self.waited_for(began, "the wait for the user gave up")
        idle = self.idle()
        if idle is not None and idle >= IDLE_BEFORE:
            return 0.0
        began = self.clock()
        end = self.deadline = began + IDLE_GIVE_UP if end is None else end
        self.say("waiting for the user to leave the mouse and keyboard: "
                 + (f"last input {idle:.1f} s ago" if idle is not None else "GetLastInputInfo failed"))
        while True:
            if self.stopping:
                return self.waited_for(began, "the wait for the user ended, the run is stopping")
            if (left := end - self.clock()) <= 0:
                self.hold(self.gave_up(idle))
                return self.waited_for(began, "the wait for the user gave up")
            if idle is not None and idle >= IDLE_BEFORE:  # a failed read waits on: no input can be ruled out
                return self.waited_for(began, f"the user left the mouse and keyboard {IDLE_BEFORE:g} s", True)
            self.sleep(min(IDLE_STEP, IDLE_BEFORE - (idle or 0.0), left))
            idle = self.idle()

    @staticmethod
    def gave_up(idle: float | None) -> Problem:
        """The problem of a wait that gave up, by its last read: the user on the mouse or keyboard, or a read that
        failed, which says nothing of the user."""
        minutes = f"{IDLE_GIVE_UP / 60:g} min"
        if idle is None:
            return Problem("PcIdleUnknown", {}, f"GetLastInputInfo failed at the end of a {minutes} wait for the user: "
                                                f"no input went out")
        return Problem("PcUserActive", {}, f"the user used the mouse or keyboard for {minutes} on end: no input went out")

    def waited_for(self, began: float, how: str, done: bool = False) -> float | None:
        """A wait that started at began ends: logged with how long it took, counted; its seconds when the user left the
        mouse and keyboard (done), else None."""
        waited = self.clock() - began
        self.waits, self.waited = self.waits + 1, self.waited + waited
        self.say(f"{how}: waited {waited:.1f} s")
        return waited if done else None

    AGAIN = object()  # send: the user came back since the wait, which starts again

    def send(self, post, look: Look | None = None, end: float | None = None):
        """New input decided and posted under the gate, the runner's stop read there: the inner controller's job, or
        None when the run is stopping or the press's wait reached its deadline end (which holds the give-up's problem,
        as idle_wait does). A press (look, a touch down, a click, a swipe) reads the user's last input there too, after
        its last look: one since the wait is AGAIN, and one that went out notes the window rect it must be back at
        after the release and the tick it went out at. Posting only queues the job (the inner controller's own thread
        sends it, the module's known limits), so nothing waits under the gate."""
        with self.gate:
            if self.stopping:
                return None
            if end is not None and self.clock() >= end:
                self.hold(self.gave_up(self.last_idle))
                self.say("the wait for the user gave up: its deadline passed during the press's last look")
                return None
            if look is not None:
                ticks = self.windows.input_ticks() if self.wait_idle else None
                if self.wait_idle:
                    self.last_idle = None if ticks is None else idle_seconds(*ticks)
                    if self.last_idle is None or self.last_idle < IDLE_BEFORE:
                        return self.AGAIN
                self.pressed, self.sent_at = look.rect, None if ticks is None else ticks[0]
            return post()

    @contextmanager
    def pressing(self, x: int, y: int, post):
        """A press (a touch down, a click, a swipe) at x, y: the window can take it and the user was waited for
        (idle_wait), then, under the lock, the window looked at again and the press sent (send). Yields (look, job),
        still under the lock, or None when the press must not go; the user back since the wait (or a read that failed
        at the send) waits again, IDLE_STEP s on, by the deadline IDLE_GIVE_UP s from the first time it was sent back."""
        end = self.deadline = None
        while True:
            if self.ready(sends=True) is None or self.idle_wait(end) is None:
                yield None
                return
            end = self.deadline
            with self.lock:
                look = self.ready(sends=True)
                job = None if look is None else self.send(post, look, end)
                if job is not self.AGAIN:
                    if job is not None:
                        self.say(touch_line(x, y, look))
                    yield None if job is None else (look, job)
                    return
            # one step before the wait starts again: a read that failed at the send and worked in the wait would
            # otherwise turn this loop with no sleep, and with no deadline
            end = self.deadline = self.clock() + IDLE_GIVE_UP if end is None else end
            self.sleep(max(0.0, min(IDLE_STEP, end - self.clock())))

    def stop_waiting(self) -> None:
        """The runner stops the run (its post_stop, and its end's release_held, from its own thread): a wait for the
        user under way ends, and no new input goes once this returns (send)."""
        with self.gate:
            self.stopping = True

    def count_input_during(self) -> None:
        """Right after a release (#994): when the user's input came while the press was out (came_during, from the tick
        it went out at to this read's), the press went through all the same (whether to send it again is #943's to
        say), logged and counted. A failed read counts nothing."""
        sent, self.sent_at = self.sent_at, None
        ticks = self.windows.input_ticks() if self.wait_idle and sent is not None else None
        if ticks is not None and came_during(sent, *ticks):
            self.busy_presses += 1
            self.say("the user used the mouse or keyboard during this press: it went through as sent")

    def summary(self) -> str:
        """The run's line on the user's mouse and keyboard (#994), for the runner's end of the run."""
        return (f"the user's mouse and keyboard: {self.waits} waits, {self.waited:.1f} s in all; "
                f"{self.busy_presses} presses with the user's input during them")

    def back(self, look: Look) -> bool:
        """After a release (D6): BACK_AFTER, inactive, and the window where it was at the press (at this look when no
        press was seen); a window gone holds its problem, one elsewhere PcInputFailed."""
        before, self.pressed = self.pressed or look.rect, None
        self.sleep(BACK_AFTER)
        self.inactive()
        now = self.windows.look(self.hwnd)
        if now is None:
            return self.hold(trouble(None))
        if now.rect != before:
            return self.hold(Problem("PcInputFailed", {}, f"the game's window did not come back after an input: "
                                                          f"{rect_text(before)} -> {rect_text(now.rect)}"))
        return True

    def released(self, job, look: Look) -> bool:
        """A release sent: the window put back whether or not the inner controller took it. The press ends here on
        every path, so a later touch up after a problem is no release of one."""
        taken = self.done(job)
        self.count_input_during()
        if not self.window_back:
            self.pressed = None
            return taken
        return self.back(look) and taken

    def done(self, job) -> bool:
        """An input the inner controller took; one it did not holds PcInputFailed. None (send: the run is stopping) is
        no input."""
        if job is None:
            return False
        if job.wait().succeeded:
            return True
        return self.hold(Problem("PcInputFailed", {}, "the game's window did not take an input"))

    # MaaFramework's custom controller
    def connect(self) -> bool:
        if not self.usable():
            return False
        self.inner = self.make_inner(self.hwnd)
        # .succeeded, not .connected: a custom controller's connected is a method (maa/controller.py CustomController)
        return self.inner.post_connection().wait().succeeded

    def request_uuid(self) -> str:
        return f"pc-{self.hwnd}"

    def get_custom_info(self) -> dict:
        return {"device": "pc"}

    def start_app(self, intent: str) -> bool:  # #948 starts and stops the game; until then the run stops (D4)
        return self.hold(Problem("PcRestartOff", {}, "restarting the game is off for the PC client"))

    def stop_app(self, intent: str) -> bool:
        return self.start_app(intent)

    def screencap(self):
        if not self.usable():
            return np.zeros(self.shape, dtype=np.uint8)  # a black frame; the run stops on the problem
        image = self.inner.post_screencap().wait().get()
        self.shape = image.shape
        return image

    # MaaFramework splits a click and a swipe into touch_down, touch_move and touch_up for a custom controller
    # (CustomController.get_features: UseMouseDownAndUpInsteadOfClick); click and swipe answer a direct call
    def click(self, x: int, y: int) -> bool:
        with self.pressing(x, y, lambda: self.inner.post_click(x, y)) as sent:
            return sent is not None and self.released(sent[1], sent[0])

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int) -> bool:
        with self.pressing(x1, y1, lambda: self.inner.post_swipe(x1, y1, x2, y2, duration)) as sent:
            if sent is None:
                return False
            self.say(touch_line(x2, y2, sent[0]))
            return self.released(sent[1], sent[0])

    def touch_down(self, contact: int, x: int, y: int, pressure: int) -> bool:
        def down():
            self.contact = contact
            return self.inner.post_touch_down(x, y, contact, pressure)
        with self.pressing(x, y, down) as sent:
            return sent is not None and self.done(sent[1])

    def touch_move(self, contact: int, x: int, y: int, pressure: int) -> bool:
        """A move inside a press already out (none seen: the window rect at this look is the one to come back to)."""
        with self.lock:
            if (look := self.ready(sends=True)) is None:
                return False

            def move():
                if self.pressed is None:
                    self.pressed = look.rect
                return self.inner.post_touch_move(x, y, contact, pressure)
            if (job := self.send(move)) is None:
                return False
            self.say(touch_line(x, y, look))
            return self.done(job)

    def touch_up(self, contact: int) -> bool:
        with self.lock:
            return self.lift(contact)

    def lift(self, contact: int) -> bool:
        """touch_up under the lock. The release of a press of ours (one under way, or this contact put down by a touch
        down) goes as it is, after a stop or a problem too; a touch up with none of ours down is new input, which the
        stop decides (send). The contact is ours no more once its release was posted (or posting it raised); a window
        that could not take it (gone, minimized) leaves it ours, for the run's end (release_held)."""
        paired = self.pressed is not None or self.contact == contact
        if (look := self.ready(release=paired, sends=True)) is None:
            return False

        def post():
            return self.inner.post_touch_up(contact)
        try:
            if (job := post() if paired else self.send(post)) is None:
                return False
            return self.released(job, look)
        finally:
            if self.contact == contact:
                self.contact = None

    def release_held(self, limit: float | None = None) -> bool:
        """At the run's end, however it ends (runner/session.py): a touch the bot put down and never released goes up
        (touch_up, the window put back after it), on a thread waited limit s (RELEASE_LIMIT), as the window may not
        answer; logged. MaaFramework's post_stop leaves such a touch down: an explicit touch down has auto_up off
        (ControllerAgent.h TouchParam), so auto_release_pressed skips it. Whether the release went out and the window
        came back (or none was needed); one that did not, or did not return, logged."""
        if (contact := self.contact) is None or self.inner is None:
            return True
        limit = RELEASE_LIMIT if limit is None else limit
        self.say(f"a touch is still down at the run's end: releasing contact {contact}")
        out = {}

        def release():  # MaaFramework's own release may be under way: the touch looked at again under the lock
            try:
                with self.lock:
                    out["taken"] = self.contact != contact or self.lift(contact)  # gone: released meanwhile
            except Exception as e:  # said on the caller's thread
                out["raised"] = e
        up = threading.Thread(target=release, name="release_held", daemon=True)
        up.start()
        up.join(limit)
        if up.is_alive():
            self.say(f"the release did not return in {limit:g} s: the run ends without it")
            return False
        if (raised := out.get("raised")) is not None:
            self.say(f"the release raised {type(raised).__name__}: {raised}")
            return False
        if not (taken := out.get("taken", False)):
            self.say("the release did not go out, or the window did not come back after it")
        return taken

    def click_key(self, keycode: int) -> bool:
        with self.lock:
            return (keycode in KEYS and self.usable(sends=True)
                    and self.done(self.send(lambda: self.inner.post_click_key(KEYS[keycode]))))

    def key_down(self, keycode: int) -> bool:
        with self.lock:
            if keycode not in KEYS or not self.usable(sends=True):
                return False
            key = KEYS[keycode]

            def down():
                self.keys_down.add(key)
                return self.inner.post_key_down(key)
            return self.done(self.send(down))

    def key_up(self, keycode: int) -> bool:
        """The release of a key sent down still goes after a stop or a problem (MaaFramework's post_stop sends it,
        auto_release_pressed), as a touch's does; a key up with none of ours down is new input (send)."""
        with self.lock:
            if keycode not in KEYS:
                return False
            key = KEYS[keycode]
            paired = key in self.keys_down
            if self.ready(release=paired, sends=True) is None:
                return False
            if not paired:  # no key of ours down: new input, which the stop decides
                return self.done(self.send(lambda: self.inner.post_key_up(key)))
            self.keys_down.discard(key)
            return self.done(self.inner.post_key_up(key))

    def input_text(self, text: str) -> bool:
        return False

    def shell(self, cmd: str, timeout: int):
        """`dumpsys window` as Android says it (agent/recovery.py focused_package): the game has the focus while its
        window is there, no window has it once it is gone."""
        if not cmd.startswith("dumpsys window"):
            return None
        if self.windows.look(self.hwnd) is None:
            self.hold(trouble(None))
            return "  mCurrentFocus=null"
        return f"  mCurrentFocus=Window{{0 u0 {GAME}/com.unity3d.player.UnityPlayerActivity}}"

    def inactive(self) -> bool:
        return self.inner is None or self.inner.post_inactive().wait().succeeded


class Win32Windows:
    """The windows as Windows says (user32, read through ctypes); off Windows it finds none. Sizes are read and set
    per-monitor DPI aware (aware): a DPI-unaware caller gets a scaled window's sizes scaled too."""

    PER_MONITOR_AWARE_V2 = -4  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2

    @contextmanager
    def aware(self):
        """This thread per-monitor DPI aware while it lasts (SetThreadDpiAwarenessContext, Windows 10 1607 and later;
        without it the thread stays as it is)."""
        set_context = getattr(self.user32, "SetThreadDpiAwarenessContext", None)
        if set_context is None:
            yield
            return
        set_context.restype, set_context.argtypes = self.ctypes.c_void_p, [self.ctypes.c_void_p]
        before = set_context(self.PER_MONITOR_AWARE_V2)
        try:
            yield
        finally:
            if before:
                set_context(before)

    def __init__(self):
        self.user32 = None
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            self.ctypes, self.wintypes, self.user32 = ctypes, wintypes, ctypes.windll.user32
            self.kernel32 = ctypes.windll.kernel32
            self.kernel32.GetTickCount.restype = wintypes.DWORD

            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
            self.LASTINPUTINFO = LASTINPUTINFO

    def input_ticks(self) -> tuple[int, int] | None:
        """(GetTickCount, the tick of the user's last keyboard or mouse input in this session), both ms on one time
        base (GetLastInputInfo, read only, #994); off Windows none came (NO_INPUT). None when the read fails: the
        controller waits on, as no input can be ruled out."""
        if self.user32 is None:
            return NO_INPUT
        info = self.LASTINPUTINFO(self.ctypes.sizeof(self.LASTINPUTINFO), 0)
        if not self.user32.GetLastInputInfo(self.ctypes.byref(info)):
            return None
        return self.kernel32.GetTickCount(), info.dwTime

    def find(self) -> list:
        """(hwnd, class, title) of each top-level visible window, as MaaToolkit's finder lists them (v5.14.3
        DesktopWindowWin32Finder.cpp: EnumWindows, IsWindowVisible), read here without MaaFramework: a scan lists
        them before it loads it."""
        if self.user32 is None:
            return []
        ctypes, wt, u = self.ctypes, self.wintypes, self.user32
        out = []

        def each(hwnd, _):
            if u.IsWindowVisible(hwnd):
                cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(512)
                u.GetClassNameW(hwnd, cls, 256)
                u.GetWindowTextW(hwnd, title, 512)
                out.append((int(hwnd), cls.value, title.value))
            return True

        u.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(each), 0)
        return out

    def _rect(self, get, hwnd):
        r = self.wintypes.RECT()
        return r if get(self.wintypes.HWND(hwnd), self.ctypes.byref(r)) else None

    def look(self, hwnd) -> Look | None:
        u = self.user32
        if u is None or not u.IsWindow(self.wintypes.HWND(hwnd)):
            return None
        with self.aware():
            return self._look(hwnd)

    def _look(self, hwnd) -> Look | None:
        u = self.user32
        client, window = self._rect(u.GetClientRect, hwnd), self._rect(u.GetWindowRect, hwnd)
        if client is None or window is None:
            return None
        rect = (window.left, window.top, window.right - window.left, window.bottom - window.top)
        return Look(width=client.right - client.left, height=client.bottom - client.top,
                    minimized=bool(u.IsIconic(self.wintypes.HWND(hwnd))),
                    maximized=bool(u.IsZoomed(self.wintypes.HWND(hwnd))),
                    fullscreen=self._fullscreen(hwnd, window), rect=rect)

    def _fullscreen(self, hwnd, window) -> bool:
        """The window covers its monitor whole and has no caption: Unity's fullscreen window."""
        class MONITORINFO(self.ctypes.Structure):
            _fields_ = [("cbSize", self.wintypes.DWORD), ("rcMonitor", self.wintypes.RECT),
                        ("rcWork", self.wintypes.RECT), ("dwFlags", self.wintypes.DWORD)]

        u, info = self.user32, MONITORINFO()
        info.cbSize = self.ctypes.sizeof(MONITORINFO)
        u.MonitorFromWindow.restype = self.wintypes.HMONITOR
        u.GetWindowLongW.restype = self.ctypes.c_long
        monitor = u.MonitorFromWindow(self.wintypes.HWND(hwnd), 2)  # MONITOR_DEFAULTTONEAREST
        if not monitor or not u.GetMonitorInfoW(monitor, self.ctypes.byref(info)):
            return False
        m = info.rcMonitor
        caption = u.GetWindowLongW(self.wintypes.HWND(hwnd), -16) & 0x00C00000  # GWL_STYLE, WS_CAPTION
        return not caption and (window.left, window.top, window.right, window.bottom) == (m.left, m.top, m.right, m.bottom)

    # SetWindowPos flags: SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_NOOWNERZORDER
    NOMOVE, NOZORDER, NOACTIVATE, NOOWNERZORDER = 0x2, 0x4, 0x10, 0x200

    def resize_client(self, hwnd, width: int, height: int) -> bool:
        """The client area width x height, the window's frame kept: the top-left corner stays, nothing activates."""
        look = self.look(hwnd)
        if look is None:
            return False
        w, h = width + look.rect[2] - look.width, height + look.rect[3] - look.height
        with self.aware():
            return bool(self.user32.SetWindowPos(self.wintypes.HWND(hwnd), None, 0, 0, w, h,
                                                 self.NOMOVE | self.NOZORDER | self.NOACTIVATE | self.NOOWNERZORDER))

    def place(self, hwnd, rect) -> bool:
        """The window back at rect (x, y, width, height), nothing activated, its place in the stack kept."""
        if self.look(hwnd) is None:
            return False
        x, y, w, h = rect
        with self.aware():
            return bool(self.user32.SetWindowPos(self.wintypes.HWND(hwnd), None, x, y, w, h,
                                                 self.NOZORDER | self.NOACTIVATE | self.NOOWNERZORDER))
