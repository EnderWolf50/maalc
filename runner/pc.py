"""The PC client's window (#940, spec #922 D3-D6, D17): finding it, its client area's size for a run, and the PC window
controller, a MaaFramework custom controller that wraps a Win32 controller of the window and speaks to MaaFramework as
the emulator does (the Android package, back key 4, `dumpsys window`), so the pipeline and the bot stay as they are.

The window's state comes from a Windows object (Win32Windows, or a test's fake): the one seam the controller adds
(spec #922 "Testing Decisions"). Before each screencap and each input the controller looks at the window: gone,
minimized or a client area not 16:9 and it calls nothing of the inner controller, answers with a black frame or a
failure, and holds the problem, which the runner reads each tick and stops the run by (D10). A minimized window is
the point: MaaFramework's background screencap makes a minimized window transparent and shows it unactivated (v5.14.3
PseudoMinimizeHelper.cpp), which changes the user's window. A minimize between the look and the screencap is a known
gap.

Input (D6, #946): the run's inner controller takes the methods #943 selected live, MOUSE (PostMessageWithWindowPos)
and KEYBOARD (PostMessage, for Esc); they are not a setting. A WindowPos method moves the window under the user's cursor
for each message and MaaFramework v5.14.3 does not move it back on the release (it does on inactive), so after each
release the controller waits BACK_AFTER, sends inactive and looks at the window rect again, as lc-helper does (device.py
WINDOW_BACK_AFTER, window_back): a window not back where it was at the press holds PcInputFailed, as an input the inner
controller did not take does. The root-cause fix, MaaFramework moving the window back on the release, is upstream's
MessageInput and was not tried (the fork changes no controller code). A held problem ends the controller's use: no
screencap or input goes to the inner controller after it. Each touch is
printed as the emulator's console prints it, `x: X, y: Y, width: W, height: H` in the client area's pixels (D7), which
tools/live/evidence.py reads from the run log. The screenshot tools make the inner controller with mouse and keyboard
Null, so MaaFramework builds no input unit for it (v5.14.3 Win32ControlUnitMgr.cpp: an unknown method, Null among them,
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
the wait stays until it shows one that holds. The runner's stop ends a wait (stop_waiting), and from then on only the
release of a press or a key already out goes; a lock keeps each press, move and release in order with the release
MaaFramework's post_stop sends from the runner's thread (ControllerAgent.cpp auto_release_pressed). A failed read of
the last input waits on. The wait blocks the bot's action that tapped, so the bot's clocks run on through it: a time
limit that spans taps (a floor's 45 min, a battle's 20, an event's 180 s, a battle hold's 6 s) counts it.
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
    "PostThreadMessage": 1 << 4,  # not implemented in MaaFramework v5.14.3 (Win32ControlUnitMgr.cpp)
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
# the user's mouse and keyboard (#994): a press waits until the user has left both alone IDLE_BEFORE s (Windows'
# GetLastInputInfo); one wait over IDLE_GIVE_UP s holds PcUserActive. 5 s lets a run of the user's own clicks end; 10 min
# is well under a floor's 45 (agent/recovery.py FLOOR_LIMIT). IDLE_STEP: s at most between two looks while it waits, so
# the runner's stop ends a wait within it, well inside its STOP_LIMIT
IDLE_BEFORE, IDLE_GIVE_UP, IDLE_STEP = 5.0, 600.0, 0.5
# s: an input read this much earlier than the press, or later, came during it. Each press follows IDLE_BEFORE s with
# none, so one read up to that long before the press came after the wait; half of it covers GetLastInputInfo's ticks
# (about 15.6 ms) and the moment between the wait and the press
DURING_MARGIN = IDLE_BEFORE / 2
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
        # #994: whether a press waits for the user, the runner's stop (set from its thread), when the press under way
        # went out, and for the run's summary the waits, their seconds and the presses the user's input came during
        self.wait_idle, self.stopping, self.press_at = wait_idle, False, None
        self.waits, self.waited, self.busy_presses = 0, 0.0, 0
        # each press, move, release and key, from its last look to its inner call: MaaFramework's post_stop releases a
        # contact or a key on the runner's thread (ControllerAgent.cpp auto_release_pressed) while the action's thread
        # presses. The runner's post_stop may wait on it for one inner call (a posted message, no wait for the user) and
        # the 50 ms after a release. keys_down: the Windows keys sent down and not yet up
        self.lock, self.keys_down = threading.Lock(), set()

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
        it."""
        if not release and (self.problem is not None or (sends and self.stopping)):
            return None
        look = self.windows.look(self.hwnd)
        if (p := trouble(look, aspect=not release)) is not None:
            self.hold(p)
            return None
        return look

    def usable(self, sends: bool = False) -> bool:
        return self.ready(sends=sends) is not None

    def idle_wait(self) -> float | None:
        """Before a press (#994): the seconds it waited until the user had left the mouse and keyboard alone
        IDLE_BEFORE s, 0.0 when they already had; None when the wait ended without that: the runner's stop, or over
        IDLE_GIVE_UP s, which holds PcUserActive. Every wait, however it ends, logs how long it took and counts in the
        summary. The bot's own input does not count (the module's docstring)."""
        idle = self.windows.idle()
        if not self.wait_idle or (idle is not None and idle >= IDLE_BEFORE):
            return 0.0
        began, ever_read = self.clock(), idle is not None  # ever_read: a look at the last input that did not fail
        self.say("waiting for the user to leave the mouse and keyboard: "
                 + (f"last input {idle:.1f} s ago" if ever_read else "GetLastInputInfo failed"))
        while idle is None or idle < IDLE_BEFORE:  # a failed read waits on: no input can be ruled out
            if self.stopping:
                return self.waited_for(began, "the wait for the user ended, the run is stopping")
            if self.clock() - began >= IDLE_GIVE_UP:
                who = "the user used the mouse or keyboard" if ever_read else "GetLastInputInfo failed"
                self.hold(Problem("PcUserActive", {}, f"{who} for {IDLE_GIVE_UP / 60:g} min on end: no input went out"))
                return self.waited_for(began, "the wait for the user gave up")
            self.sleep(min(IDLE_STEP, IDLE_BEFORE - (idle or 0.0)))
            idle = self.windows.idle()
            ever_read = ever_read or idle is not None
        return self.waited_for(began, f"the user left the mouse and keyboard {IDLE_BEFORE:g} s", True)

    def waited_for(self, began: float, how: str, done: bool = False) -> float | None:
        """A wait that started at began ends: logged with how long it took, counted; its seconds when the user left the
        mouse and keyboard (done), else None."""
        waited = self.clock() - began
        self.waits, self.waited = self.waits + 1, self.waited + waited
        self.say(f"{how}: waited {waited:.1f} s")
        return waited if done else None

    @contextmanager
    def pressing(self):
        """A press (a touch down, a click, a swipe): the window can take it and the user was waited for (idle_wait),
        then, under the lock, the window looked at again, so a stop or a problem since the wait sends nothing. Yields
        that look, or None when the press must not go."""
        if self.ready(sends=True) is None or self.idle_wait() is None:
            yield None
            return
        with self.lock:
            yield self.ready(sends=True)

    def stop_waiting(self) -> None:
        """The runner stops the run (its post_stop, from its own thread): a wait for the user under way ends."""
        self.stopping = True

    def count_input_during(self) -> None:
        """After a release (#994): when the user's input came since the press went out, the press went through all the
        same (whether to send it again is #943's to say), logged and counted. Every press followed IDLE_BEFORE s with no
        input, so the user's last input lies before the press by that much unless it came during it (DURING_MARGIN). A
        failed read counts nothing."""
        at, self.press_at = self.press_at, None
        idle = self.windows.idle()
        if self.wait_idle and at is not None and idle is not None and idle < self.clock() - at + DURING_MARGIN:
            self.busy_presses += 1
            self.say("the user used the mouse or keyboard during this press: it went through as sent")

    def summary(self) -> str:
        """The run's line on the user's mouse and keyboard (#994), for the runner's end of the run."""
        return (f"the user's mouse and keyboard: {self.waits} waits, {self.waited:.1f} s in all; "
                f"{self.busy_presses} presses with the user's input during them")

    def press(self, x: int, y: int, look: Look, start: bool = False) -> None:
        """A touch at x, y printed; the start of a gesture (or a move with none seen) notes the window rect it must be
        back at after the release, and when it went out."""
        if start or self.pressed is None:
            self.pressed, self.press_at = look.rect, self.clock()
        self.say(touch_line(x, y, look))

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
        """An input the inner controller took; one it did not holds PcInputFailed."""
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
        with self.pressing() as look:
            if look is None:
                return False
            self.press(x, y, look, start=True)
            return self.released(self.inner.post_click(x, y), look)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int) -> bool:
        with self.pressing() as look:
            if look is None:
                return False
            self.press(x1, y1, look, start=True)
            self.say(touch_line(x2, y2, look))
            return self.released(self.inner.post_swipe(x1, y1, x2, y2, duration), look)

    def touch_down(self, contact: int, x: int, y: int, pressure: int) -> bool:
        with self.pressing() as look:
            if look is None:
                return False
            self.press(x, y, look, start=True)
            return self.done(self.inner.post_touch_down(x, y, contact, pressure))

    def touch_move(self, contact: int, x: int, y: int, pressure: int) -> bool:
        with self.lock:
            if (look := self.ready(sends=True)) is None:
                return False
            self.press(x, y, look)
            return self.done(self.inner.post_touch_move(x, y, contact, pressure))

    def touch_up(self, contact: int) -> bool:
        with self.lock:
            if (look := self.ready(release=self.pressed is not None, sends=True)) is None:
                return False
            return self.released(self.inner.post_touch_up(contact), look)

    def click_key(self, keycode: int) -> bool:
        with self.lock:
            return keycode in KEYS and self.usable(sends=True) and self.done(self.inner.post_click_key(KEYS[keycode]))

    def key_down(self, keycode: int) -> bool:
        with self.lock:
            if keycode not in KEYS or not self.usable(sends=True):
                return False
            self.keys_down.add(KEYS[keycode])
            return self.done(self.inner.post_key_down(KEYS[keycode]))

    def key_up(self, keycode: int) -> bool:
        """The release of a key sent down still goes after a stop or a problem (MaaFramework's post_stop sends it,
        auto_release_pressed), as a touch's does."""
        with self.lock:
            if keycode not in KEYS:
                return False
            key = KEYS[keycode]
            if self.ready(release=key in self.keys_down, sends=True) is None:
                return False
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

    def idle(self) -> float | None:
        """Seconds since the user's last keyboard or mouse input in this session (GetLastInputInfo against
        GetTickCount, read only, #994); off Windows none came. None when the read fails: the controller waits on, as
        no input can be ruled out."""
        if self.user32 is None:
            return float("inf")
        info = self.LASTINPUTINFO(self.ctypes.sizeof(self.LASTINPUTINFO), 0)
        if not self.user32.GetLastInputInfo(self.ctypes.byref(info)):
            return None
        return idle_seconds(self.kernel32.GetTickCount(), info.dwTime)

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
