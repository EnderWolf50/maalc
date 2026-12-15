"""The PC client (#940, #946, spec #922 D3-D7, D10, D17) driven offline: the runner on its fake MaaFramework (test_runner's
World) with a fake desk of windows and a fake inner controller; no real window is looked at or sent anything. The PC
window controller on the real MaaFramework, wrapped around a game model, is tests/test_pc_controller.py."""

import threading
from types import SimpleNamespace

import maa.controller
import numpy as np
import pytest
from maa.define import MaaWin32InputMethodEnum, MaaWin32ScreencapMethodEnum
from recovery import GAME, focused_package
from test_runner import TWO, UNTIL_THE_BOT_EXITS, Run, World

from live import evidence
from runner import pc, protocol

HWND = 0x1234
FULL_HD = (0, 0, 1936, 1119)  # a window rect: the client area 1920x1080 and its frame (16 px wide, 39 px high)


class Desk:
    """The windows as Windows says (runner/pc.py Win32Windows): `windows` maps a handle to (class, title, Look). A
    resize keeps the frame and the top-left corner unless `fixed` (a window that will not change size); each resize and
    place is noted. The user's mouse and keyboard (#994, #1018), on the desk's clock `now`: `used` the times the user
    typed, clicked or turned the wheel, none by default; `moving` the spans (start, end) the user moved the mouse, the
    cursor a pixel further right each ms from CURSOR and resting between them, each moment of one an input. idle() the
    seconds since the last input (None: the read fails), which input_ticks gives as Windows' ticks (ms, the desk's
    clock), and cursor_pos() the cursor's point (None: the read fails), as runner/pc.py Win32Windows does."""

    CURSOR = (500, 400)

    def __init__(self, *windows, fixed=False):
        self.windows = {hwnd: (cls, title, look) for hwnd, cls, title, look in windows}
        self.fixed, self.resized, self.placed = fixed, [], []
        self.now, self.used, self.moving = 0.0, [], []

    def move(self, start, end=float("inf")):
        """The user moves the mouse from start to end."""
        self.moving.append((start, end))

    def idle(self):
        past = [t for t in self.used if t <= self.now] + [min(end, self.now) for start, end in self.moving
                                                          if start <= self.now]
        return self.now - max(past) if past else float("inf")

    def cursor_pos(self):
        moved = sum(max(0.0, min(end, self.now) - start) for start, end in self.moving)
        return self.CURSOR[0] + round(moved * 1000), self.CURSOR[1]

    def input_ticks(self):
        if (idle := self.idle()) is None:
            return None
        now = round(self.now * 1000)
        return now & 0xFFFFFFFF, (now - round(min(idle * 1000, 0x7FFFFFFF))) & 0xFFFFFFFF

    def find(self):
        return [(hwnd, cls, title) for hwnd, (cls, title, _) in self.windows.items()]

    def look(self, hwnd):
        return self.windows[hwnd][2] if hwnd in self.windows else None

    def set(self, hwnd, **changes):
        cls, title, look = self.windows[hwnd]
        self.windows[hwnd] = (cls, title, pc.Look(**{**look.__dict__, **changes}))

    def gone(self, hwnd):
        self.windows.pop(hwnd)

    def resize_client(self, hwnd, width, height):
        self.resized.append((hwnd, width, height))
        look = self.look(hwnd)
        if not self.fixed:
            x, y, w, h = look.rect
            self.set(hwnd, width=width, height=height, rect=(x, y, w - look.width + width, h - look.height + height))
        return True

    def place(self, hwnd, rect):
        self.placed.append((hwnd, rect))
        if hwnd in self.windows:
            x, y, w, h = rect
            frame = self.look(hwnd)
            self.set(hwnd, rect=rect, width=w - (frame.rect[2] - frame.width), height=h - (frame.rect[3] - frame.height))
        return True


def game(width=1920, height=1080, rect=FULL_HD, **state):
    return HWND, pc.CLASS, pc.TITLE, pc.Look(width=width, height=height, rect=rect, **state)


class Done:
    """A MaaFramework job that is done: succeeded or not, with its result."""

    def __init__(self, succeeded=True, result=None):
        self.succeeded, self.result = succeeded, result

    def wait(self):
        return self

    def get(self):
        return self.result


class Inner:
    """The inner controller (MaaFramework's Win32 controller of the window): each call noted; `takes` whether it takes
    an input (False: it has no input unit, as with mouse and keyboard Null)."""

    def __init__(self, takes=True, size=(1080, 1920)):
        self.calls, self.takes, self.size = [], takes, size

    def sleep(self, s):
        self.calls.append(("sleep", s))

    def post_connection(self):
        self.calls.append("connect")
        return Done()

    def post_screencap(self):
        self.calls.append("screencap")
        return Done(result=np.full((*self.size, 3), 128, np.uint8))

    def _input(self, *call):
        self.calls.append(call)
        return Done(self.takes)

    def post_click(self, x, y):
        return self._input("click", x, y)

    def post_swipe(self, x1, y1, x2, y2, duration):
        return self._input("swipe", x1, y1, x2, y2, duration)

    def post_touch_down(self, x, y, contact, pressure):
        return self._input("down", x, y)

    def post_touch_move(self, x, y, contact, pressure):
        return self._input("move", x, y)

    def post_touch_up(self, contact):
        return self._input("up")

    def post_click_key(self, key):
        return self._input("key", key)

    def post_key_down(self, key):
        return self._input("kd", key)

    def post_key_up(self, key):
        return self._input("ku", key)

    def post_inactive(self):
        return self._input("inactive")

    def inputs(self):
        return [c for c in self.calls if c not in ("connect", "screencap") and c[0] != "sleep"]


class Moving(Inner):
    """A WithWindowPos inner controller: a press moves the window under the cursor (by 300,200), and inactive puts it
    back unless `stays`."""

    def __init__(self, desk, stays=False, **kw):
        super().__init__(**kw)
        self.desk, self.stays, self.at = desk, stays, None

    def move(self):
        rect = self.desk.look(HWND).rect
        self.at = rect
        self.desk.set(HWND, rect=(rect[0] + 300, rect[1] + 200, *rect[2:]))

    def post_touch_down(self, x, y, contact, pressure):
        self.move()
        return super().post_touch_down(x, y, contact, pressure)

    def post_click(self, x, y):
        self.move()
        return super().post_click(x, y)

    def post_inactive(self):
        if self.at is not None and not self.stays:
            self.desk.set(HWND, rect=self.at)
        return super().post_inactive()


class Pc(pc.Controller):
    """The PC window controller as the runner's fake MaaFramework hands it out: its connect as a job; its sleeps go to
    the inner controller's calls when it notes them (else nowhere), and the touches it prints to `said`."""

    def __init__(self, hwnd, windows, inner=lambda h: Inner()):
        self.said = []
        super().__init__(hwnd, windows, inner=inner, sleep=lambda s: getattr(self.inner, "sleep", id)(s),
                         say=self.said.append)

    def post_connection(self):
        return Done(self.connect())


def pc_world(plan, desk, inner=None):
    """A World on desk whose PC window controller speaks through inner (a new Inner when None); world.pc the controller."""
    inner = inner or Inner()

    def make(hwnd, windows):
        world.pc = Pc(hwnd, windows, inner=lambda h: inner)
        return world.pc
    world = World(plan, desk=desk, make_pc=make)
    world.inner = inner
    return world


ONE = {"MirrorDungeon": (3, "succeeded"), "ExpLuxcavation": (2, "succeeded")}


def start(tmp_path, world, size="keep", *bot_lines, code=None):
    run = Run(tmp_path, world, *bot_lines, code=code)
    run.result = run.start(TWO, kind="pc", address=None, **({"pc_size": size} if size != "keep" else {}))
    return run


# finding the window and connecting (D3)
def test_a_pc_start_connects_to_the_one_game_window_and_runs_the_list_on_it(tmp_path):
    world = pc_world(ONE, Desk(game(), (0x99, "Notepad", "LimbusCompany", pc.Look(800, 600)),
                               (0x98, pc.CLASS, "Other", pc.Look(1920, 1080))))
    run = start(tmp_path, world)
    assert run.result == "succeeded"
    assert run.states() == [(0, "pending"), (1, "pending"), (0, "running"), (0, "succeeded"), (1, "running"),
                            (1, "succeeded")]
    assert [(e["state"], e["address"]) for e in run.of("connection")] == [("connecting", pc.TITLE), ("connected", pc.TITLE)]
    assert world.pc.hwnd == HWND and world.inner.calls[0] == "connect"
    assert "[run] connected the LimbusCompany window 1920x1080" in run.lines("runner")
    assert world.posted == ["MirrorDungeon", "ExpLuxcavation"] and world.controllers == [] and run.launched == []
    assert not run.of("error")


@pytest.mark.parametrize("desk, kind, code, params, message", [
    (Desk(), "device_missing", "PcNoWindow", {}, "no LimbusCompany window is open"),
    (Desk(game(), (0x5678, pc.CLASS, pc.TITLE, pc.Look(1920, 1080))), "connect_failed", "PcManyWindows", {"count": 2},
     "2 LimbusCompany windows are open"),
    (Desk(game(minimized=True)), "connect_failed", "PcMinimized", {}, "the game's window is minimized"),
    (Desk(game(2904, 1677)), "connect_failed", "PcNot16By9", {"width": 2904, "height": 1677},
     "the game's client area is 2904x1677, not 16:9"),
], ids=["no window", "two windows", "minimized", "not 16:9"])
def test_a_window_the_runner_cannot_use_cancels_every_task_with_its_coded_reason(tmp_path, desk, kind, code, params, message):
    world = pc_world(ONE, desk)
    run = start(tmp_path, world)
    assert run.result == "failed"
    (error,) = run.of("error")
    assert (error["kind"], error["message"]) == (kind, message)
    assert run.states()[2:] == [(0, "cancelled", message), (1, "cancelled", message)]
    assert run.codes() == [(0, "cancelled", code, params), (1, "cancelled", code, params)]
    assert world.posted == [] and not hasattr(world, "pc")  # no controller was made, nothing was posted


def test_a_connect_that_fails_on_the_window_says_why(tmp_path):
    # minimized between the runner's look and the controller's connect: the controller's problem is the reason
    desk = Desk(game())
    world = pc_world(ONE, desk)

    def make(hwnd, windows):
        desk.set(HWND, minimized=True)
        world.pc = Pc(hwnd, windows, inner=lambda h: world.inner)
        return world.pc
    world.make_pc = make
    run = start(tmp_path, world)
    assert run.result == "failed" and run.codes()[-1] == (1, "cancelled", "PcMinimized", {})
    assert world.inner.calls == []  # the inner controller was never made to connect


# the problem the controller holds stops the run (D10)
@pytest.mark.parametrize("change, code, params, message", [
    (lambda desk: desk.gone(HWND), "PcWindowGone", {}, "the game's window is gone"),
    (lambda desk: desk.set(HWND, minimized=True), "PcMinimized", {}, "the game's window is minimized"),
    (lambda desk: desk.set(HWND, width=1600, height=1000), "PcNot16By9", {"width": 1600, "height": 1000},
     "the game's client area is 1600x1000, not 16:9"),
], ids=["gone", "minimized", "not 16:9"])
def test_a_window_that_turns_unusable_mid_run_stops_it_and_cancels_the_rest_with_its_code(tmp_path, change, code, params,
                                                                                          message):
    desk = Desk(game())
    world = pc_world({"MirrorDungeon": (100, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, desk)
    world.at[1003.0] = lambda: change(desk)
    run = start(tmp_path, world)
    assert run.result == "failed"
    (error,) = run.of("error")
    assert (error["kind"], error["message"]) == ("device_lost", message)
    assert run.states()[2:] == [(0, "running"), (0, "failed", message), (1, "cancelled", message)]
    assert run.codes() == [(0, "failed", code, params), (1, "cancelled", code, params)]
    assert len(world.stops) == 1 and world.disconnected  # the runner stopped MaaFramework once, and closed the bot


def test_a_problem_after_the_first_task_leaves_that_task_as_it_ended(tmp_path):
    desk = Desk(game())
    world = pc_world({"MirrorDungeon": (2, "succeeded"), "ExpLuxcavation": (100, "succeeded")}, desk)
    world.at[1004.0] = lambda: desk.gone(HWND)
    run = start(tmp_path, world)
    assert run.states()[2:] == [(0, "running"), (0, "succeeded"), (1, "running"), (1, "failed", "the game's window is gone")]


@pytest.mark.parametrize("shot, states, codes", [
    # a task of two ticks takes two screencaps: the 2nd is the first task's last tick, the 4th the last task's
    (2, [(0, "failed", "restarting the game is off for the PC client"),
         (1, "cancelled", "restarting the game is off for the PC client")],
     [(0, "failed", "PcRestartOff", {}), (1, "cancelled", "PcRestartOff", {})]),
    (4, [(0, "succeeded"), (1, "failed", "restarting the game is off for the PC client")],
     [(1, "failed", "PcRestartOff", {})]),
], ids=["first task", "last task"])
def test_a_problem_held_in_a_tasks_last_tick_still_fails_it_with_its_code(tmp_path, shot, states, codes):
    # the pipeline's StopApp (L3) is refused in the tick the task ends in, after the runner's last look while it ran
    desk, inner, shots = Desk(game()), Inner(), []

    class Restarting(Pc):
        def screencap(self):
            shots.append(1)
            if len(shots) == shot:
                self.stop_app(GAME)
            return super().screencap()

    def make(hwnd, windows):
        world.pc = Restarting(hwnd, windows, inner=lambda h: inner)
        return world.pc
    world = World({"MirrorDungeon": (2, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, desk=desk, make_pc=make)
    run = start(tmp_path, world)
    assert run.result == "failed"
    assert [s for s in run.states() if s[1] not in ("pending", "running")] == states and run.codes() == codes
    (error,) = run.of("error")
    assert (error["kind"], error["message"]) == ("device_lost", "restarting the game is off for the PC client")


def test_a_stop_of_the_caller_ends_a_pc_run_stopped_with_no_reason(tmp_path):
    world = pc_world({"MirrorDungeon": (100, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, Desk(game()))
    run = Run(tmp_path, world)
    run.stop_at(1003.0)
    assert run.start(TWO, kind="pc") == "stopped"
    assert run.states()[2:] == [(0, "running"), (0, "stopped"), (1, "cancelled")] and run.codes() == []


# the guard (D5): no call of the inner controller on a window that cannot be used
def connected(desk, inner=None):
    ctl = Pc(HWND, desk, inner=lambda h: inner or Inner())
    assert ctl.connect() and ctl.problem is None
    return ctl


def test_a_minimized_window_gets_no_screencap_of_the_inner_controller_and_a_black_frame():
    desk, inner = Desk(game()), Inner()
    ctl = connected(desk, inner)
    assert ctl.screencap().mean() == 128 and inner.calls == ["connect", "screencap"]
    desk.set(HWND, minimized=True)
    frame = ctl.screencap()
    assert inner.calls.count("screencap") == 1  # none while minimized
    assert frame.shape == (1080, 1920, 3) and not frame.any()
    assert ctl.problem == pc.Problem("PcMinimized", {}, "the game's window is minimized")


@pytest.mark.parametrize("change", [lambda d: d.set(HWND, minimized=True), lambda d: d.gone(HWND),
                                    lambda d: d.set(HWND, width=1280, height=1024)], ids=["minimized", "gone", "5:4"])
def test_a_window_that_cannot_be_used_gets_no_input_of_the_inner_controller(change):
    desk, inner = Desk(game()), Inner()
    ctl = connected(desk, inner)
    change(desk)
    calls = [ctl.touch_down(0, 10, 10, 1), ctl.touch_move(0, 12, 12, 1), ctl.touch_up(0), ctl.click(1, 1),
             ctl.swipe(1, 1, 5, 5, 200), ctl.key_down(4), ctl.key_up(4), ctl.click_key(4)]
    assert calls == [False] * 8 and inner.inputs() == [] and ctl.problem is not None


def test_the_first_problem_is_the_one_held():
    desk = Desk(game())
    ctl = connected(desk)
    desk.set(HWND, minimized=True)
    ctl.screencap()
    desk.gone(HWND)
    ctl.screencap()
    assert ctl.problem.code == "PcMinimized"


# what MaaFramework says, and what the inner controller gets (D4)
def test_touches_go_to_the_inner_controller_at_the_same_coordinates_and_each_release_puts_the_window_back():
    inner = Inner()
    ctl = connected(Desk(game()), inner)
    assert ctl.touch_down(0, 960, 540, 1) and ctl.touch_move(0, 1000, 560, 1) and ctl.touch_up(0)
    assert ctl.click(10, 20) and ctl.swipe(1, 2, 3, 4, 300)
    back = [("sleep", 0.05), ("inactive",)]
    assert inner.calls[1:] == [("down", 960, 540), ("move", 1000, 560), ("up",), *back, ("click", 10, 20), *back,
                               ("swipe", 1, 2, 3, 4, 300), *back]
    assert ctl.problem is None


# the run's input (D6, #946): #943's methods, the window put back after each release, each touch printed (D7)
def test_a_runs_inner_controller_takes_the_methods_943_selected():
    made = []
    pc.input_controller(HWND, make=lambda *a: made.append(a) or SimpleNamespace(set_screenshot_use_raw_size=lambda on: None))
    assert made == [(HWND, MaaWin32ScreencapMethodEnum.Background, MaaWin32InputMethodEnum.PostMessageWithWindowPos,
                     MaaWin32InputMethodEnum.PostMessage)]
    assert pc.MOUSE not in pc.FORBIDDEN.values() and pc.KEYBOARD not in pc.FORBIDDEN.values()


def test_the_pc_window_controller_makes_that_inner_controller_unless_told_otherwise(monkeypatch):
    # what runner/framework.py makes: no inner given; MaaFramework's Win32Controller stood in for
    made = []
    monkeypatch.setattr(maa.controller, "Win32Controller", lambda *a: made.append(a) or SimpleNamespace(
        set_screenshot_use_raw_size=lambda on: None, post_connection=lambda: Done()))
    assert pc.Controller(HWND, Desk(game())).connect()
    assert made == [(HWND, pc.BACKGROUND, pc.MOUSE, pc.KEYBOARD)]


def test_a_window_back_where_it_was_after_the_release_lets_the_run_go_on():
    desk = Desk(game())
    inner = Moving(desk)
    ctl = connected(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1) and desk.look(HWND).rect != FULL_HD  # moved under the cursor
    assert ctl.touch_move(0, 980, 560, 1) and ctl.touch_up(0)
    assert desk.look(HWND).rect == FULL_HD and ctl.problem is None
    assert inner.calls[-3:] == [("up",), ("sleep", 0.05), ("inactive",)]  # 50 ms, then inactive


@pytest.mark.parametrize("gesture", ["touch", "click"])
def test_a_window_not_back_after_the_release_holds_the_input_problem(gesture):
    desk = Desk(game())
    ctl = connected(desk, Moving(desk, stays=True))
    if gesture == "touch":
        assert ctl.touch_down(0, 960, 540, 1)
        assert not ctl.touch_up(0)
    else:
        assert not ctl.click(960, 540)
    assert ctl.problem == pc.Problem("PcInputFailed", {}, "the game's window did not come back after an input: "
                                                         "0,0 1936x1119 -> 300,200 1936x1119")


def test_once_a_problem_is_held_nothing_more_goes_to_the_window():
    # a window not back is still 16:9 and there: the held problem alone keeps the next tap from going out
    desk = Desk(game())
    inner = Moving(desk, stays=True)
    ctl = connected(desk, inner)
    assert not ctl.click(960, 540) and ctl.problem.code == "PcInputFailed"
    sent = list(inner.calls)
    assert not ctl.touch_down(0, 10, 10, 1) and not ctl.click_key(4) and ctl.screencap().max() == 0
    assert inner.calls == sent


def test_a_window_gone_by_the_release_holds_that_problem():
    desk = Desk(game())
    inner = Inner()
    ctl = connected(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    inner.post_touch_up = lambda contact: desk.gone(HWND) or Done()
    assert not ctl.touch_up(0) and ctl.problem.code == "PcWindowGone"


def test_a_release_goes_out_and_the_window_goes_back_when_the_press_left_the_client_area_not_16_by_9():
    # a WindowPos move may put the window on a monitor of another DPI: its client area 1707x960 until it is back
    desk = Desk(game())
    inner = Moving(desk)
    ctl = connected(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    desk.set(HWND, width=1707, height=960)
    inner.post_inactive = lambda: desk.set(HWND, rect=inner.at, width=1920, height=1080) or Done()
    assert ctl.touch_up(0)
    assert inner.inputs()[-1] == ("up",) and desk.look(HWND).rect == FULL_HD and ctl.problem is None


def test_a_release_on_a_window_not_back_after_it_holds_the_input_problem_whatever_its_client_area():
    desk = Desk(game())
    ctl = connected(desk, Moving(desk, stays=True))
    assert ctl.touch_down(0, 960, 540, 1)
    desk.set(HWND, width=1707, height=960)
    assert not ctl.touch_up(0)
    assert ctl.problem == pc.Problem("PcInputFailed", {}, "the game's window did not come back after an input: "
                                                         "0,0 1936x1119 -> 300,200 1936x1119")


@pytest.mark.parametrize("change", [lambda d: d.set(HWND, minimized=True), lambda d: d.gone(HWND)],
                         ids=["minimized", "gone"])
def test_a_release_skips_only_a_window_minimized_or_gone(change):
    desk, inner = Desk(game()), Inner()
    ctl = connected(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    change(desk)
    assert not ctl.touch_up(0) and inner.inputs()[-1] == ("down", 960, 540) and ctl.problem is not None


def test_without_the_window_back_check_a_release_ends_the_press_and_a_later_one_meets_the_held_problem():
    # the #943 probe's controller (window_back False): a touch up after a problem is no release of a press still down
    desk, inner = Desk(game()), Inner()
    ctl = pc.Controller(HWND, desk, inner=lambda h: inner, sleep=lambda s: None, say=lambda line: None, window_back=False)
    assert ctl.connect() and ctl.touch_down(0, 960, 540, 1) and ctl.touch_up(0)
    ctl.start_app(GAME)  # a problem held: PcRestartOff
    assert not ctl.touch_up(0) and inner.inputs() == [("down", 960, 540), ("up",)]


def test_a_release_the_inner_controller_did_not_take_still_puts_the_window_back():
    desk = Desk(game())
    inner = Moving(desk, takes=False)
    ctl = connected(desk, inner)
    assert not ctl.touch_down(0, 960, 540, 1) and not ctl.touch_up(0)
    assert ("inactive",) in inner.calls and desk.look(HWND).rect == FULL_HD
    assert ctl.problem == pc.Problem("PcInputFailed", {}, "the game's window did not take an input")


def test_a_window_not_back_after_a_tap_stops_the_run_and_cancels_the_rest(tmp_path):
    # the bot's tap reaches the controller as a press and a release (MaaFramework's custom controller features)
    desk = Desk(game())
    inner, shots = Moving(desk, stays=True), []

    class Tapping(Pc):
        def screencap(self):
            shots.append(1)
            if len(shots) == 3:
                self.touch_down(0, 960, 540, 1)
                self.touch_up(0)
            return super().screencap()

    def make(hwnd, windows):
        world.pc = Tapping(hwnd, windows, inner=lambda h: inner)
        return world.pc
    world = World({"MirrorDungeon": (100, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, desk=desk, make_pc=make)
    run = start(tmp_path, world)
    assert run.result == "failed"
    message = "the game's window did not come back after an input: 0,0 1936x1119 -> 300,200 1936x1119"
    (error,) = run.of("error")
    assert (error["kind"], error["message"]) == ("device_lost", message)
    assert run.codes() == [(0, "failed", "PcInputFailed", {}), (1, "cancelled", "PcInputFailed", {})]


def test_each_touch_is_printed_as_the_emulators_console_prints_it_and_the_evidence_tool_reads_it():
    # D7: a tap is one line at the press, a swipe one line a point; evidence.py takes them from the run log as it does
    # the emulator's (a burst under 0.25 s apart is one swipe)
    ctl = connected(Desk(game()))
    ctl.touch_down(0, 900, 500, 1)
    ctl.touch_up(0)
    for i, y in enumerate((300, 340, 380)):
        (ctl.touch_down if i == 0 else ctl.touch_move)(0, 1200, y, 1)
    ctl.touch_up(0)
    assert ctl.said == ["x: 900, y: 500, width: 1920, height: 1080", "x: 1200, y: 300, width: 1920, height: 1080",
                        "x: 1200, y: 340, width: 1920, height: 1080", "x: 1200, y: 380, width: 1920, height: 1080"]
    stamps = ["12:00:01.000", "12:00:03.000", "12:00:03.010", "12:00:03.020"]
    log = evidence.parse_log([f"{t} {line}" for t, line in zip(stamps, ctl.said)])
    assert evidence.touches(log, 0, 86400) == {"space": [1920, 1080], "pointer": "touch", "events": [
        {"t": "12:00:01.000", "kind": "tap", "x": 900, "y": 500},
        {"t": "12:00:03.000", "kind": "swipe", "x": 1200, "y": 300, "x2": 1200, "y2": 380, "ms": 20}]}


def test_the_controller_prints_touches_to_the_console_by_default(capsys):
    # the runner reads its own console as log lines (runner/cli.py take_stdout): print is where the line goes
    ctl = pc.Controller(HWND, Desk(game()), inner=lambda h: Inner(), sleep=lambda s: None)
    assert ctl.connect() and ctl.touch_down(0, 5, 6, 1)
    assert capsys.readouterr().out == "x: 5, y: 6, width: 1920, height: 1080\n"


def test_back_is_esc_and_another_key_is_refused():
    inner = Inner()
    ctl = connected(Desk(game()), inner)
    assert ctl.key_down(4) and ctl.key_up(4) and ctl.click_key(4)
    assert not ctl.key_down(66) and not ctl.click_key(3) and not ctl.input_text("hello")
    assert inner.inputs() == [("kd", 27), ("ku", 27), ("key", 27)] and ctl.problem is None  # a key moves no window
    assert ctl.said == []


def test_dumpsys_window_says_the_game_has_the_focus_while_its_window_is_there_and_none_once_it_is_gone():
    desk = Desk(game(minimized=True))
    ctl = Pc(HWND, desk, inner=lambda h: Inner())
    assert focused_package(ctl.shell("dumpsys window", 20000)) == GAME  # minimized is still there
    desk.gone(HWND)
    assert focused_package(ctl.shell("dumpsys window", 20000)) == ""
    assert ctl.problem.code == "PcWindowGone"
    assert ctl.shell("getprop ro.build.version.sdk", 20000) is None


def test_an_input_the_inner_controller_does_not_take_holds_the_input_problem():
    # mouse and keyboard Null: MaaFramework builds no input unit, so the inner controller takes no input (D6)
    ctl = connected(Desk(game()), Inner(takes=False))
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.problem == pc.Problem("PcInputFailed", {}, "the game's window did not take an input")


def test_starting_or_stopping_the_game_is_refused_with_its_reason():
    for call in ("start_app", "stop_app"):
        inner = Inner()
        ctl = connected(Desk(game()), inner)
        assert getattr(ctl, call)(GAME) is False
        assert ctl.problem.code == "PcRestartOff" and inner.inputs() == []


def test_the_controller_says_it_is_the_pc():
    assert Pc(HWND, Desk(game())).get_custom_info() == {"device": "pc"}


# the user's mouse (#994, #1018): a press waits until the cursor has stood still STILL s
class Timed(Inner):
    """An Inner that notes the desk's time of each input, and runs `during` (the user acting) inside each one."""

    def __init__(self, desk, during=None, **kw):
        super().__init__(**kw)
        self.desk, self.during, self.at = desk, during, []

    def _input(self, *call):
        self.at.append((call[0], self.desk.now))
        if self.during is not None:
            self.during(call)
        return super()._input(*call)


def watched(desk, inner=None, **kw):
    """A connected controller on the desk's clock: each of its sleeps moves the clock on; `said` its lines."""
    said = []

    def sleep(s):
        desk.now += s
    ctl = pc.Controller(HWND, desk, inner=lambda h: inner if inner is not None else Inner(), sleep=sleep,
                        say=said.append, clock=lambda: desk.now, **kw)
    assert ctl.connect()
    ctl.said = said
    return ctl


def reading(desk, *first):
    """desk.cursor_pos that answers first's points in turn (None: the read fails), then as the desk does."""
    queue, own = list(first), desk.cursor_pos
    desk.cursor_pos = lambda: queue.pop(0) if queue else own()


def test_a_press_while_the_user_moves_the_mouse_waits_until_the_cursor_stood_still_three_tenths_of_a_second():
    # the cursor stops at 10.27 s and has stood still 0.3 s at 10.57 s: the first read after, every 50 ms from 10 s,
    # is at 10.6 s
    desk = Desk(game())
    desk.now = 10.0
    desk.move(9.0, 10.27)
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert (pc.STILL, pc.CURSOR_STEP) == (0.3, 0.05)
    assert ctl.touch_down(0, 960, 540, 1)
    assert inner.at == [("down", pytest.approx(10.6))]
    assert ctl.said[:2] == ["waiting for the user to stop the mouse: the cursor stood still 0.0 s",
                            "the cursor stood still 0.3 s: waited 0.6 s"]
    assert ctl.problem is None


def test_a_press_while_the_user_only_types_goes_out_at_once():
    # the keyboard moves no cursor: from the connect on, the cursor left where it was stands still
    desk = Desk(game())
    desk.used = [t / 20 for t in range(400)]  # a key every 50 ms for 20 s
    desk.now = 10.0
    inner = Timed(desk)
    ctl = watched(desk, inner)
    desk.now = 12.0
    assert ctl.click(10, 20) and ctl.touch_down(0, 960, 540, 1) and ctl.touch_up(0)
    assert inner.at == [("click", 12.0), ("inactive", 12.05), ("down", 12.05), ("up", 12.05),
                        ("inactive", pytest.approx(12.1))]
    assert not any(line.startswith("waiting") for line in ctl.said) and ctl.busy_presses == 0


def test_a_press_after_no_input_for_three_tenths_of_a_second_samples_nothing():
    # the cursor moved since the controller read it last and stopped 0.35 s ago: Windows saw no input since
    # (GetLastInputInfo), so it stood still from then, and the press goes with no wait
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    desk.move(1.0, 1.05)
    desk.now = 1.4
    reads, read = [], desk.cursor_pos
    desk.cursor_pos = lambda: reads.append(desk.now) or read()
    assert ctl.touch_down(0, 960, 540, 1)
    assert inner.at == [("down", 1.4)] and set(reads) == {1.4}
    assert not any(line.startswith("waiting") for line in ctl.said)


def test_a_failed_read_of_the_last_input_leaves_the_cursor_reads_alone_to_decide():
    # the same press with GetLastInputInfo failing: the cursor, at a new point, is read still from 1.4 s on
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    desk.move(1.0, 1.05)
    desk.now = 1.4
    desk.idle = lambda: None
    assert ctl.touch_down(0, 960, 540, 1)
    assert inner.at == [("down", pytest.approx(1.7))]


def test_the_cursor_counts_as_still_from_the_users_last_input():
    # the same cursor stopped 0.22 s ago: the press waits for the 0.08 s left (to the next read, 0.1 s), not 0.3 s
    # from its first read
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    desk.move(1.0, 1.18)
    desk.now = 1.4
    assert ctl.touch_down(0, 960, 540, 1)
    assert inner.at == [("down", pytest.approx(1.5))]
    assert ctl.said[:2] == ["waiting for the user to stop the mouse: the cursor stood still 0.2 s",
                             "the cursor stood still 0.3 s: waited 0.1 s"]


def test_a_press_goes_out_at_once_when_the_user_has_not_used_the_mouse_or_keyboard():
    desk = Desk(game())
    desk.now, desk.used = 100.0, [80.0]
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1) and ctl.touch_up(0) and ctl.click(10, 20) and ctl.swipe(1, 2, 3, 4, 300)
    assert [c for c, _ in inner.at] == ["down", "up", "inactive", "click", "inactive", "swipe", "inactive"]
    assert desk.now == pytest.approx(100.0 + 3 * pc.BACK_AFTER)  # only the 50 ms after each release passed
    assert not any(line.startswith("waiting") for line in ctl.said)


@pytest.mark.parametrize("gesture, sent", [
    (lambda ctl: ctl.click(10, 20), "click"),
    (lambda ctl: ctl.swipe(1, 2, 3, 4, 300), "swipe"),
], ids=["click", "swipe"])
def test_a_click_and_the_start_of_a_swipe_wait_too(gesture, sent):
    desk = Desk(game())
    desk.now = 10.0
    desk.move(9.0, 10.27)
    inner = Timed(desk)
    assert gesture(watched(desk, inner))
    assert inner.at[0] == (sent, pytest.approx(10.6))


def test_a_move_and_esc_do_not_wait():
    # a move is inside a press already let out; Esc is a keyboard message to the window (PostMessage), no cursor
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    desk.move(0.05)  # the user moves the mouse from here on
    desk.now = 0.1
    assert ctl.touch_move(0, 980, 560, 1) and ctl.touch_up(0)
    assert ctl.click_key(4) and ctl.key_down(4) and ctl.key_up(4)
    assert [c for c, _ in inner.at] == ["down", "move", "up", "inactive", "key", "kd", "ku"]
    assert [t for _, t in inner.at] == pytest.approx([0.0, 0.1, 0.1] + [0.15] * 4)  # only the 50 ms after the release


def test_a_press_the_cursor_moved_during_goes_through_is_logged_and_counted():
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    desk.move(0.1, 0.2)  # the user moves the mouse in the middle of the drag
    desk.now = 0.3
    assert ctl.touch_move(0, 1000, 560, 1) and ctl.touch_up(0)
    assert [c for c, _ in inner.at][-2:] == ["up", "inactive"] and ctl.problem is None  # released all the same
    assert ctl.said[-1] == "the user moved the mouse during this press: it went through as sent"

    def clicked(call):  # the user moves the mouse while the bot's click, 50 ms of it, goes out
        if call[0] == "click":
            desk.move(desk.now, desk.now + 0.05)
            desk.now += 0.05
    inner.during = clicked
    desk.now += 10
    assert ctl.click(10, 20)
    assert ctl.busy_presses == 2
    assert ctl.summary() == "the user's mouse: 0 waits, 0.0 s in all; 2 presses with the mouse moved during them"


def test_a_failed_read_of_the_cursor_waits_and_its_give_up_names_the_read():
    # the user types on, so Windows saw input, and a cursor that cannot be read cannot be shown still
    desk = Desk(game())
    desk.idle = lambda: 0.0
    desk.cursor_pos = lambda: None  # GetCursorPos failed
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.said[0] == "waiting for the user to stop the mouse: GetCursorPos failed"
    assert desk.now == pytest.approx(600) and inner.at == []
    assert ctl.problem == pc.Problem("PcIdleUnknown", {}, "GetCursorPos failed at the end of a 10 min wait for the "
                                                          "user: no input went out")


def test_a_failed_read_of_the_cursor_with_no_input_for_three_tenths_of_a_second_does_not_wait():
    # no input at all came (GetLastInputInfo), so no cursor moved: the press goes, and its release counts nothing
    desk = Desk(game())
    desk.cursor_pos = lambda: None
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1) and ctl.touch_up(0)
    assert [c for c, _ in inner.at] == ["down", "up", "inactive"] and ctl.busy_presses == 0
    assert not any(line.startswith("waiting") for line in ctl.said)


def test_a_give_up_after_reads_that_saw_the_cursor_move_and_failed_reads_since_says_the_read_failed():
    # reads that worked say nothing of the user ten minutes on: the stop's reason is the read, not the user
    desk = Desk(game())
    desk.idle = lambda: 0.0  # the user is on the mouse
    desk.cursor_pos = lambda: None
    reading(desk, (1, 1), (2, 2))  # the connect's read and the press's: the cursor moved; every read since fails
    ctl = watched(desk, Timed(desk))
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.said[0] == "waiting for the user to stop the mouse: the cursor stood still 0.0 s"
    assert ctl.problem.code == "PcIdleUnknown" and desk.now == pytest.approx(600)


def test_a_give_up_whose_last_read_saw_the_cursor_move_says_the_user_moved_the_mouse():
    desk = Desk(game())
    desk.move(0.0)
    moved = desk.cursor_pos
    desk.cursor_pos = lambda: None if desk.now < 599 else moved()  # reads failed, then the cursor is seen moving
    ctl = watched(desk, Timed(desk))
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.problem.code == "PcUserActive"


def test_a_wait_with_one_read_that_failed_gives_up_on_the_user():
    desk = Desk(game())
    desk.move(0.0)
    reading(desk, None)
    ctl = watched(desk, Timed(desk))
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.problem.message == "the user moved the mouse for 10 min on end: no input went out"


def test_a_failed_read_after_a_release_counts_nothing():
    desk = Desk(game())
    ctl = watched(desk, Timed(desk))
    assert ctl.touch_down(0, 960, 540, 1)
    desk.cursor_pos = lambda: None
    assert ctl.touch_up(0) and ctl.busy_presses == 0


def test_the_real_windows_object_gives_none_when_a_read_fails():
    windows = pc.Win32Windows()
    windows.user32 = SimpleNamespace(GetLastInputInfo=lambda info: 0, GetCursorPos=lambda point: 0)
    assert windows.input_ticks() is None and windows.cursor_pos() is None


def test_a_press_the_cursor_did_not_move_during_is_not_counted():
    # the user types during the drag: no cursor moved
    desk = Desk(game())
    ctl = watched(desk, Timed(desk))
    assert ctl.touch_down(0, 960, 540, 1)
    desk.used.append(1.0)
    desk.now += 2.0
    assert ctl.touch_up(0) and ctl.click(1, 1) and ctl.busy_presses == 0
    assert not any("during this press" in line for line in ctl.said)


def test_a_motion_after_the_release_is_not_one_during_the_press():
    # the user moves the mouse in the 50 ms the window takes to come back, and again before the next press
    desk = Desk(game())
    inner = Timed(desk, during=lambda call: call[0] == "inactive" and desk.move(desk.now, desk.now + 0.01))
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1) and ctl.touch_up(0)
    desk.now += 6.0
    assert ctl.click(1, 1) and ctl.busy_presses == 0


def test_a_wait_over_ten_minutes_holds_the_user_active_problem_and_sends_nothing():
    desk = Desk(game())
    desk.move(0.0)  # the user never stops the mouse
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert not ctl.touch_down(0, 960, 540, 1)
    assert desk.now == pytest.approx(pc.IDLE_GIVE_UP) and pc.IDLE_GIVE_UP == 600
    assert ctl.problem == pc.Problem("PcUserActive", {}, "the user moved the mouse for 10 min on end: no input went out")
    assert inner.at == [] and ctl.said[-1] == "the wait for the user gave up: waited 600.0 s"
    desk.moving = []
    assert not ctl.click(1, 1) and inner.at == []  # held: nothing more goes to the window


def test_a_wait_that_wakes_at_its_ten_minutes_gives_up_even_when_the_cursor_just_stood_still():
    # the deadline is looked at on each wake before the read it woke to: 600 s on, no input for 2 s does not send
    desk = Desk(game())
    desk.move(0.0, 600.0)
    desk.idle = lambda: 0.0 if desk.now < 600 else 2.0
    inner = Timed(desk)
    ctl = watched(desk, inner)
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.problem.code == "PcUserActive" and inner.at == [] and desk.now == pytest.approx(600)


def test_a_wait_that_oversleeps_its_ten_minutes_gives_up():
    desk = Desk(game())
    desk.move(0.0, 600.0)
    desk.idle = lambda: 0.0 if desk.now < 600 else 2.0
    inner = Timed(desk)
    ctl = watched(desk, inner)
    sleep = ctl.sleep

    def late(s):  # the machine wakes the last sleep 0.2 s late
        sleep(s + (0.2 if desk.now + s >= 600 else 0.0))
    ctl.sleep = late
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.problem.code == "PcUserActive" and inner.at == [] and desk.now == pytest.approx(600.2)


def test_the_last_sleep_of_a_wait_ends_at_its_ten_minutes():
    # the user moves the mouse on and on, and each read of the cursor takes 11 ms: the wait starts after the first,
    # at 0.011 s, each turn (a sleep and a read) takes 61 ms, so the 9836th ends 4 ms short of the deadline, 600.011 s
    desk = Desk(game())
    desk.move(0.0)
    inner = Timed(desk)
    ctl = watched(desk, inner)
    read, ends, sleep = desk.cursor_pos, [], ctl.sleep

    def slow_read():
        desk.now += 0.011
        return read()

    def noted(s):
        ends.append((s, desk.now + s))
        sleep(s)
    desk.cursor_pos, ctl.sleep = slow_read, noted
    assert not ctl.touch_down(0, 960, 540, 1)
    assert ctl.deadline == pytest.approx(600.011) and max(end for _, end in ends) == pytest.approx(600.011)
    assert max(s for s, _ in ends) <= pc.CURSOR_STEP and ends[-1][0] == pytest.approx(0.004)
    assert ctl.said[-1] == "the wait for the user gave up: waited 600.0 s"


def test_a_stop_ends_the_wait_with_nothing_sent_and_no_problem_held():
    desk = Desk(game())
    desk.move(0.0)
    inner = Timed(desk)
    ctl = watched(desk, inner)
    slept = []

    def sleep(s):
        desk.now += s
        slept.append(s)
        if len(slept) == 40:  # 2 s of 50 ms steps
            ctl.stop_waiting()  # the runner's post_stop, on its own thread
    ctl.sleep = sleep
    assert not ctl.touch_down(0, 960, 540, 1)
    assert desk.now == pytest.approx(2.0) and inner.at == [] and ctl.problem is None
    assert ctl.said[-1] == "the wait for the user ended, the run is stopping: waited 2.0 s"
    assert (ctl.waits, ctl.waited) == (1, pytest.approx(2.0))
    # MaaFramework moves and releases the contact whatever the down said (ControllerAgent.cpp handle_swipe,
    # handle_click), and its post_stop releases it too (auto_release_pressed): none of them goes out
    assert not ctl.touch_move(0, 980, 560, 1) and not ctl.touch_up(0) and not ctl.click_key(4)
    assert inner.at == [] and ctl.problem is None
    assert ctl.screencap().mean() == 128  # a screencap still goes through: only input stops


def test_a_stop_between_the_wait_and_the_press_sends_nothing():
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    wait = ctl.idle_wait
    ctl.idle_wait = lambda *end: (wait(*end), ctl.stop_waiting())[0]  # the stop lands right after the wait
    assert not ctl.touch_down(0, 960, 540, 1) and not ctl.touch_up(0)
    assert inner.at == [] and ctl.problem is None


def looking(desk, then, at=2):
    """desk.look that runs then() at its `at`th look and after, as the window is looked at: a press looks at it once
    before its wait and again under the lock, its last look before the send."""
    looks, look = [], desk.look

    def hooked(hwnd):
        looks.append(1)
        found = look(hwnd)
        if len(looks) >= at:
            then()
        return found
    desk.look = hooked


def test_a_stop_during_the_presss_last_look_sends_nothing():
    # the stop lands on the runner's thread while the press looks at the window under the lock, after its wait
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    looking(desk, ctl.stop_waiting)
    assert not ctl.touch_down(0, 960, 540, 1) and not ctl.touch_up(0)
    assert inner.at == [] and ctl.problem is None and not any(line.startswith("x: ") for line in ctl.said)


def test_a_cursor_moved_during_the_presss_last_look_starts_the_wait_again():
    # the user moves the mouse from 99.99 s to 100.02 s, after the wait ended: the press waits for the cursor to stand
    # still 0.3 s (100.32 s, read at 100.35 s), and the motion before it is not one during it
    desk = Desk(game())
    desk.now = 100.0
    inner = Timed(desk)
    ctl = watched(desk, inner)
    looking(desk, lambda: desk.moving or desk.move(desk.now - 0.01, desk.now + 0.02))
    assert ctl.click(10, 20)
    assert ctl.busy_presses == 0
    assert inner.at[0] == ("click", pytest.approx(100.35))
    assert ctl.said[0].startswith("waiting for the user to stop the mouse: ")


def failing_at_each_send(desk, ctl, sends=None):
    """desk's reads of the cursor and of the last input (GetCursorPos, GetLastInputInfo) failing at a press's send, its
    reads under the gate, at the first `sends` sends (None: each); elsewhere they work, no input came and the cursor
    stays where it was. The two reads of a send fail together, the cursor's first, as Controller.read_cursor reads."""
    failed, cursor, ticks = [], desk.cursor_pos, desk.input_ticks

    def failing(read):
        def at_send():
            if not ctl.gate.locked() or sends is not None and len(failed) >= sends:
                return read()
            if read is ticks:  # the send's second read: the send is counted once
                failed.append(desk.now)
            return None
        return at_send
    desk.cursor_pos, desk.input_ticks = failing(cursor), failing(ticks)


def test_a_read_that_fails_at_the_send_steps_before_the_wait_starts_again():
    # the wait's reads work and the send's fail, three times: the wait goes at once (no input came), the send sends
    # the press back, and each turn sleeps a step, so the loop cannot spin
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    failing_at_each_send(desk, ctl, sends=3)
    assert ctl.click(10, 20)
    assert desk.now == pytest.approx(3 * pc.CURSOR_STEP + pc.BACK_AFTER)
    assert [c for c, _ in inner.at] == ["click", "inactive"]


def test_the_runners_stop_waits_for_a_press_being_posted():
    # the runner's stop while the press's job is being posted, after its last check: the stop comes after it, so the
    # press is one already out, and its release still goes
    desk, inner = Desk(game()), Inner()
    entered, go = threading.Event(), threading.Event()
    down = inner.post_touch_down

    def posting(x, y, contact, pressure):
        entered.set()
        go.wait(5)
        return down(x, y, contact, pressure)
    inner.post_touch_down = posting
    ctl = watched(desk, inner)
    pressing = threading.Thread(target=ctl.touch_down, args=(0, 960, 540, 1))
    pressing.start()
    assert entered.wait(5)
    stopping = threading.Thread(target=ctl.stop_waiting)
    stopping.start()
    stopping.join(0.2)
    assert stopping.is_alive() and not ctl.stopping  # held until the press is posted
    go.set()
    pressing.join(5)
    stopping.join(5)
    assert ctl.stopping and ctl.touch_up(0)
    assert inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)]


def test_reads_that_fail_at_each_send_give_up_on_the_first_ones_deadline_with_the_read_as_the_reason():
    # the wait's reads work and the send's fail, on and on: the press's 10 min run from the first time it was sent back
    desk = Desk(game())
    inner = Timed(desk)
    ctl = watched(desk, inner)
    failing_at_each_send(desk, ctl)
    assert not ctl.click(10, 20)
    assert inner.at == [] and desk.now == pytest.approx(600) and ctl.problem.code == "PcIdleUnknown"
    assert ctl.said[-1] == "the wait for the user gave up: waited 0.0 s"


def test_a_press_whose_look_crosses_the_ten_minutes_gives_up():
    # the user stops the mouse at 598.02 s, so the wait ends at 598.35 s; the last look takes 2 s, past the deadline
    desk = Desk(game())
    desk.move(0.0, 598.02)
    inner = Timed(desk)
    ctl = watched(desk, inner)

    def slow():
        if desk.now >= 598.25:
            desk.now += 2.0
    looking(desk, slow)
    assert not ctl.touch_down(0, 960, 540, 1)
    assert inner.at == [] and ctl.problem.code == "PcUserActive" and desk.now == pytest.approx(600.35)
    assert ctl.said[-1] == "the wait for the user gave up: its deadline passed during the press's last look"


def test_a_press_that_went_out_as_the_stop_came_is_still_released():
    # the stop lands after the gate let the down go, while its job goes out (the module's known limits): it is a press
    # like any other, and MaaFramework's auto release (or the run's end) sends its release
    desk, inner = Desk(game()), Moving(Desk(game()))
    inner.desk = desk
    ctl = watched(desk, inner)
    down = inner.post_touch_down

    def stopped_meanwhile(x, y, contact, pressure):
        job = down(x, y, contact, pressure)
        return SimpleNamespace(wait=lambda: (ctl.stop_waiting(), job)[1])
    inner.post_touch_down = stopped_meanwhile
    assert ctl.touch_down(0, 960, 540, 1) and ctl.stopping
    assert not ctl.touch_move(0, 980, 560, 1)
    assert ctl.touch_up(0)
    assert inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)] and desk.look(HWND).rect == FULL_HD


def explicit_down(tmp_path, *, code=None, releases=False, stop=True, size="keep", hook=None, broken=False,
                  seen=None):
    """A run whose bot puts a touch down itself (agent/actions.py drag: auto_up off) and is stopped (stop) or exits
    (code) before it lifts it; releases: MaaFramework's post_stop releases it anyway, as it does a click's; broken: the
    runner fails while the task runs; size: the start's pc_size; hook(desk, inner) before the run; seen.pc the
    controller once made. The run (its pc and desk) and the inner controller."""
    desk, inner, shots = Desk(game()), Inner(), []

    class Dragging(Pc):
        def screencap(self):
            shots.append(1)
            if len(shots) == 3:
                self.touch_down(0, 960, 540, 1)
            if broken and len(shots) == 5:
                raise RuntimeError("the runner broke")
            return super().screencap()

    class Stopping(World):
        def tasker(self):
            t = super().tasker()
            posted = t.post_stop

            def post_stop():
                posted()
                if releases and world.pc.pressed is not None:
                    world.pc.touch_up(0)  # auto_release_pressed, for a touch with auto_up
            t.post_stop = post_stop
            return t

    def make(hwnd, windows):
        world.pc = Dragging(hwnd, windows, inner=lambda h: inner)
        if seen is not None:
            seen.pc = world.pc
        return world.pc
    ticks = UNTIL_THE_BOT_EXITS if code is not None else 1000
    world = Stopping({"MirrorDungeon": (ticks, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, desk=desk,
                     make_pc=make)
    if hook is not None:
        hook(desk, inner)
    run = Run(tmp_path, world, code=code, exits_in_task=code is not None)
    if stop:
        run.stop_at(1005.0)
    run.result = run.start(TWO, kind="pc", **({"pc_size": size} if size != "keep" else {}))
    run.pc, run.desk = world.pc, desk
    return run, inner


@pytest.mark.parametrize("how", ["stopped", "the bot exits"])
def test_a_touch_the_bot_left_down_is_released_once_at_the_runs_end(tmp_path, how):
    run, inner = explicit_down(tmp_path, code=3 if how == "the bot exits" else None, stop=how == "stopped")
    assert run.result == ("stopped" if how == "stopped" else "failed")
    assert inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)]
    assert run.pc.said[-1] == "a touch is still down at the run's end: releasing contact 0"


def test_the_touch_left_down_is_released_before_the_window_goes_back_to_its_size(tmp_path):
    placed = []

    def noted(desk, inner):
        up = inner.post_touch_up
        inner.post_touch_up = lambda contact: (placed.append(list(desk.placed)), up(contact))[1]
    run, inner = explicit_down(tmp_path, size="720", hook=noted)
    assert placed == [[]] and run.desk.placed == [(HWND, FULL_HD)]  # released, then the window put back


def test_a_touch_the_framework_released_is_not_released_again(tmp_path):
    run, inner = explicit_down(tmp_path, releases=True)
    assert run.result == "stopped" and inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)]
    assert not any("still down" in line for line in run.pc.said)


def test_a_release_at_the_runs_end_that_does_not_return_is_given_up_on():
    desk, inner, go = Desk(game()), Inner(), threading.Event()
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    inner.post_touch_up = lambda contact: SimpleNamespace(wait=lambda: (go.wait(5), Done())[1])
    assert not ctl.release_held(limit=0.2)
    assert ctl.said[-1] == "the release did not return in 0.2 s: the run ends without it"
    go.set()


def test_a_release_at_the_runs_end_waits_for_the_frameworks_own_and_does_not_release_twice():
    # MaaFramework's touch_up from another thread is under way when the run's end looks: the end's release finds the
    # touch released once it gets the lock
    desk, inner = Desk(game()), Inner()
    entered, go = threading.Event(), threading.Event()
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    up = inner.post_touch_up

    def held_up(contact):  # the release is noted, its job takes until go
        up(contact)
        return Held(entered, go)
    inner.post_touch_up = held_up
    framework = threading.Thread(target=ctl.touch_up, args=(0,))
    framework.start()
    assert entered.wait(5)
    ended = []
    end = threading.Thread(target=lambda: ended.append(ctl.release_held()))
    end.start()
    end.join(0.2)
    assert end.is_alive()
    go.set()
    framework.join(5)
    end.join(5)
    assert ended == [True] and inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)]
    assert ctl.said[-1] == "a touch is still down at the run's end: releasing contact 0"


def test_a_touch_left_down_under_a_click_is_still_released_at_the_runs_end():
    # a click's release ends the press it made, not the touch the bot put down before it
    desk, inner = Desk(game()), Inner()
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1) and ctl.click(10, 20)
    ctl.stop_waiting()
    assert ctl.release_held()
    assert inner.inputs()[-2:] == [("up",), ("inactive",)] and ctl.contact is None


def test_a_release_refused_on_a_minimized_window_is_sent_at_the_runs_end():
    # the bot's touch_up meets a minimized window and does not go out: the touch stays ours to release at the end
    desk, inner = Desk(game()), Inner()
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    desk.set(HWND, minimized=True)
    assert not ctl.touch_up(0) and ctl.contact == 0
    desk.set(HWND, minimized=False)
    ctl.stop_waiting()
    assert ctl.release_held()
    assert inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)]


def test_a_release_at_the_runs_end_that_raises_says_so():
    desk, inner = Desk(game()), Inner()
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)

    def broken(contact):
        raise RuntimeError("no release")
    inner.post_touch_up = broken
    assert not ctl.release_held()
    assert ctl.said[-1] == "the release raised RuntimeError: no release"


def test_the_runs_end_stops_new_input_before_its_release(tmp_path):
    # the runner failed (follow() raised) while the tasker still ran: no stop was posted, so the end stops new input
    # first, then releases the bot's touch
    stopping, seen = [], SimpleNamespace(pc=None)

    def noted(desk, inner):
        up = inner.post_touch_up

        def lifted(contact):
            stopping.append(seen.pc.stopping)  # at the release: new input already stopped
            return up(contact)
        inner.post_touch_up = lifted
    run, inner = explicit_down(tmp_path, stop=False, hook=noted, broken=True, seen=seen)
    assert run.result == "failed" and stopping == [True]
    assert inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)]


def test_a_release_at_the_runs_end_on_a_window_gone_says_it_did_not_go_out():
    desk, inner = Desk(game()), Inner()
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    desk.gone(HWND)
    assert not ctl.release_held()
    assert ctl.said[-1] == "the release did not go out, or the window did not come back after it"
    assert inner.inputs() == [("down", 960, 540)]


def test_a_step_back_to_the_wait_ends_at_the_presss_deadline():
    # reads fail at each send and each look takes 52 ms (the connect's, the press's two): the first send back is at
    # 0.156 s, so the deadline is 600.156 s, and each turn back (a step and two looks) takes 0.154 s: the last step
    # starts at 600.14 s, and one of 50 ms would end at 600.19 s; the steps stop at the deadline, as the wait's sleeps do
    desk = Desk(game())
    slept = []
    looking(desk, lambda: setattr(desk, "now", desk.now + 0.052), at=1)
    ctl = watched(desk, Timed(desk))
    failing_at_each_send(desk, ctl)
    sleep = ctl.sleep

    def noted(s):
        slept.append(desk.now + s)
        sleep(s)
    ctl.sleep = noted
    assert not ctl.click(10, 20) and ctl.problem.code == "PcIdleUnknown"
    assert max(slept) == pytest.approx(600.156) and ctl.deadline == pytest.approx(600.156)


@pytest.mark.parametrize("send", [
    lambda ctl: ctl.click_key(4),
    lambda ctl: ctl.key_down(4),
    lambda ctl: ctl.key_up(4),  # no key of ours down: not a release
    lambda ctl: ctl.touch_up(0),  # no touch of ours down: not a release
], ids=["click_key", "key_down", "an unpaired key_up", "an unpaired touch_up"])
def test_a_stop_during_the_last_look_sends_no_new_key_or_unpaired_release(send):
    desk, inner = Desk(game()), Inner()
    ctl = watched(desk, inner)
    looking(desk, ctl.stop_waiting, at=1)
    assert not send(ctl)
    assert inner.inputs() == [] and ctl.keys_down == set()


def test_a_move_refused_by_the_stop_leaves_no_press_to_release():
    # MaaFramework moves and releases a contact whatever its down said: a move the stop refused starts no press
    desk, inner = Desk(game()), Inner()
    ctl = watched(desk, inner)
    looking(desk, ctl.stop_waiting, at=1)
    assert not ctl.touch_move(0, 980, 560, 1) and not ctl.touch_up(0)
    assert inner.inputs() == [] and ctl.pressed is None


def test_a_press_out_before_the_stop_is_still_released_and_the_window_put_back():
    desk = Desk(game())
    inner = Moving(desk)
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1) and desk.look(HWND).rect != FULL_HD
    ctl.stop_waiting()
    assert not ctl.touch_move(0, 980, 560, 1)
    assert ctl.touch_up(0)  # MaaFramework's auto release after its post_stop
    assert inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)]
    assert desk.look(HWND).rect == FULL_HD and ctl.problem is None


class Held:
    """A job of the inner controller that takes until go is set: a post queues it at once (MaaFramework's post_*), its
    wait sets entered and waits."""

    def __init__(self, entered, go):
        self.entered, self.go = entered, go

    def wait(self):
        self.entered.set()
        self.go.wait(5)
        return Done()


def test_a_release_from_the_runners_thread_waits_for_a_move_under_way():
    # handle_swipe's move on the action's thread, post_stop's auto release on the runner's: the move cannot go out
    # after the release, which puts the window back and ends the press
    desk, inner = Desk(game()), Inner()
    entered, go = threading.Event(), threading.Event()

    def move(x, y, contact, pressure):
        inner.calls.append(("move", x, y))
        return Held(entered, go)
    inner.post_touch_move = move
    ctl = watched(desk, inner)
    assert ctl.touch_down(0, 960, 540, 1)
    moving = threading.Thread(target=ctl.touch_move, args=(0, 980, 560, 1))
    moving.start()
    assert entered.wait(5)
    ctl.stop_waiting()
    releasing = threading.Thread(target=ctl.touch_up, args=(0,))
    releasing.start()
    releasing.join(0.3)
    assert releasing.is_alive() and ("up",) not in inner.calls
    go.set()
    moving.join(5)
    releasing.join(5)
    assert inner.inputs() == [("down", 960, 540), ("move", 980, 560), ("up",), ("inactive",)] and ctl.pressed is None


def test_a_key_down_out_before_the_stop_is_still_released():
    # handle_click_key: key_down, 50 ms, key_up; post_stop's auto release sends that key_up from the runner's thread
    inner = Inner()
    ctl = watched(Desk(game()), inner)
    assert ctl.key_down(4)
    ctl.stop_waiting()
    assert not ctl.key_down(4) and not ctl.click_key(4)  # nothing new
    assert ctl.key_up(4) and not ctl.key_up(4)  # the release of the key that went down, once
    assert inner.inputs() == [("kd", 27), ("ku", 27)]


def test_a_key_down_out_before_a_problem_is_still_released():
    desk, inner = Desk(game()), Inner()
    ctl = watched(desk, inner)
    assert ctl.key_down(4)
    ctl.start_app(GAME)  # a problem held: PcRestartOff
    assert ctl.key_up(4) and inner.inputs() == [("kd", 27), ("ku", 27)]


def test_a_release_from_the_runners_thread_waits_for_a_press_under_way_and_pairs_with_it():
    # post_stop's auto release runs on the runner's thread while the action's thread sends the down
    desk, inner = Desk(game()), Inner()
    entered, go = threading.Event(), threading.Event()

    def down(x, y, contact, pressure):
        inner.calls.append(("down", x, y))
        return Held(entered, go)
    inner.post_touch_down = down
    ctl = watched(desk, inner)
    pressing = threading.Thread(target=ctl.touch_down, args=(0, 960, 540, 1))
    pressing.start()
    assert entered.wait(5)
    ctl.stop_waiting()
    releasing = threading.Thread(target=ctl.touch_up, args=(0,))
    releasing.start()
    releasing.join(0.3)
    assert releasing.is_alive() and ("up",) not in inner.calls  # held until the down is out
    go.set()
    pressing.join(5)
    releasing.join(5)
    assert inner.inputs() == [("down", 960, 540), ("up",), ("inactive",)] and ctl.problem is None


def test_a_window_minimized_during_the_wait_gets_no_press():
    desk = Desk(game())
    desk.now = 10.0
    desk.move(9.0, 10.27)
    inner = Timed(desk)
    ctl = watched(desk, inner)

    def sleep(s):
        desk.now += s
        desk.set(HWND, minimized=True)
    ctl.sleep = sleep
    assert not ctl.touch_down(0, 960, 540, 1)
    assert inner.at == [] and ctl.problem.code == "PcMinimized"


def test_the_wait_and_its_length_are_counted_for_the_summary():
    desk = Desk(game())
    desk.now = 10.0
    desk.move(9.0, 9.88)
    desk.move(20.0, 20.48)
    ctl = watched(desk, Timed(desk))
    assert ctl.click(1, 1)  # still from 9.88 s: 0.3 s at 10.18 s, read at 10.2 s
    desk.now = 20.5
    assert ctl.click(1, 1)  # still from 20.48 s: 0.3 s at 20.78 s, read at 20.8 s
    assert ctl.summary() == "the user's mouse: 2 waits, 0.5 s in all; 0 presses with the mouse moved during them"


def test_the_probes_controller_does_not_wait():
    # #943's condition D sends while the user moves the mouse (tools/live/pc_input_probe.py: wait_idle False)
    desk = Desk(game())
    desk.move(0.0)
    inner = Timed(desk)
    ctl = watched(desk, inner, wait_idle=False, window_back=False)
    assert ctl.touch_down(0, 960, 540, 1) and ctl.touch_up(0)
    assert inner.at == [("down", 0.0), ("up", 0.0)] and ctl.busy_presses == 0


def test_the_user_active_stop_fails_the_task_and_cancels_the_rest_with_its_code(tmp_path):
    desk = Desk(game())
    inner, shots = Inner(), []

    class Tapping(Pc):
        def screencap(self):
            shots.append(1)
            if len(shots) == 3:
                desk.move(desk.now - 0.01)  # the user moves the mouse from here on
                self.touch_down(0, 960, 540, 1)
            return super().screencap()

    def make(hwnd, windows):
        world.pc = Tapping(hwnd, windows, inner=lambda h: inner)
        world.pc.sleep, world.pc.clock = lambda s: setattr(desk, "now", desk.now + s), lambda: desk.now
        return world.pc
    world = World({"MirrorDungeon": (100, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, desk=desk, make_pc=make)
    run = start(tmp_path, world)
    assert run.result == "failed"
    message = "the user moved the mouse for 10 min on end: no input went out"
    (error,) = run.of("error")
    assert (error["kind"], error["message"]) == ("device_lost", message)
    assert run.codes() == [(0, "failed", "PcUserActive", {}), (1, "cancelled", "PcUserActive", {})]
    assert ("down", 960, 540) not in inner.calls
    lines = run.lines("runner")
    summary = "[run] the user's mouse: 1 waits, 600.0 s in all; 0 presses with the mouse moved during them"
    assert summary in lines and lines.index(summary) < lines.index("[run] end failed")


def test_a_stop_of_the_caller_during_a_wait_ends_the_run_stopped_with_nothing_sent(tmp_path):
    # the bot's tap waits for the user; the runner's thread takes the caller's stop meanwhile; then MaaFramework's
    # handle_click releases the contact whatever the down said (ControllerAgent.cpp)
    desk = Desk(game())
    inner, shots = Inner(), []

    class Tapping(Pc):
        def screencap(self):
            shots.append(1)
            if len(shots) == 3:
                desk.move(desk.now - 0.01)  # the user moves the mouse from here on
                self.touch_down(0, 960, 540, 1)
                self.touch_up(0)
            return super().screencap()

    def make(hwnd, windows):
        world.pc = Tapping(hwnd, windows, inner=lambda h: inner)
        slept = []

        def sleep(s):  # a step of the wait, while the runner's thread looks at its commands
            desk.now += s
            slept.append(s)
            if len(slept) == 60:  # 3 s of 50 ms steps
                run.commands.put('{"v": 1, "cmd": "stop"}')
            run.session.poll()
        world.pc.sleep, world.pc.clock = sleep, lambda: desk.now
        return world.pc
    world = World({"MirrorDungeon": (100, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, desk=desk, make_pc=make)
    run = Run(tmp_path, world)
    assert run.start(TWO, kind="pc") == "stopped"
    assert run.states()[2:] == [(0, "running"), (0, "stopped"), (1, "cancelled")] and run.codes() == []
    assert inner.inputs() == [] and world.pc.problem is None and desk.now == pytest.approx(3.0)
    assert not run.of("error")


def test_an_emulator_run_says_nothing_of_the_users_mouse(tmp_path):
    run = Run(tmp_path, World(ONE))
    assert run.start(TWO) == "succeeded"
    assert not any("the user's mouse" in line for line in run.lines())


@pytest.mark.parametrize("now, last, seconds", [(10_000, 7_500, 2.5), (1_000, 0xFFFFFC18, 2.0), (5, 5, 0.0)],
                         ids=["plain", "the tick count wrapped", "just now"])
def test_idle_seconds_count_the_tick_counts_32_bit_wrap(now, last, seconds):
    assert pc.idle_seconds(now, last) == seconds


def test_the_real_windows_object_reads_the_last_input_and_off_windows_none_came():
    windows = pc.Win32Windows()
    now, last = windows.input_ticks()
    assert 0.0 <= pc.idle_seconds(now, last) < 0x7FFFFFFF / 1000
    windows.user32 = None
    assert windows.input_ticks() == pc.NO_INPUT and pc.idle_seconds(*pc.NO_INPUT) > 24 * 86400


def test_the_real_windows_object_reads_the_cursor_and_off_windows_one_that_never_moves():
    # None where this desktop is not the one taking input (GetCursorPos)
    windows = pc.Win32Windows()
    at = windows.cursor_pos()
    assert at is None or (len(at) == 2 and all(type(v) is int for v in at))
    windows.user32 = None
    fixed = windows.cursor_pos()
    assert fixed is not None and windows.cursor_pos() == fixed


# the screenshot tools' inner controller: no input (D6)
def test_the_inner_controller_is_the_background_win32_controller_with_mouse_and_keyboard_null():
    made = []

    def make(*args):
        made.append(args)
        return SimpleNamespace(set_screenshot_use_raw_size=lambda on: made.append(("raw", on)))
    pc.win32_controller(HWND, make=make)
    assert made == [(HWND, MaaWin32ScreencapMethodEnum.Background, MaaWin32InputMethodEnum.Null,
                     MaaWin32InputMethodEnum.Null), ("raw", True)]


@pytest.mark.parametrize("method", ["FramePool", "PrintWindow"])
def test_the_inner_controller_takes_one_background_screencap_method_by_name(method):
    # #941: the screenshot tool tries each background method on its own (step 1-2)
    made = []
    pc.win32_controller(HWND, screencap=getattr(MaaWin32ScreencapMethodEnum, method),
                        make=lambda *a: made.append(a) or SimpleNamespace(set_screenshot_use_raw_size=lambda on: None))
    assert made == [(HWND, getattr(MaaWin32ScreencapMethodEnum, method), MaaWin32InputMethodEnum.Null,
                     MaaWin32InputMethodEnum.Null)]


@pytest.mark.parametrize("method", ["GDI", "DXGI_DesktopDup", "DXGI_DesktopDup_Window", "ScreenDC", "Foreground", "Null"])
def test_a_screencap_method_that_is_not_a_background_one_is_refused_before_a_controller_is_made(method):
    made = []
    with pytest.raises(ValueError, match=f"the screencap method {method} is not a background one"):
        pc.win32_controller(HWND, screencap=getattr(MaaWin32ScreencapMethodEnum, method), make=lambda *a: made.append(a))
    assert made == []


@pytest.mark.parametrize("name", list(pc.FORBIDDEN))
@pytest.mark.parametrize("which", ["mouse", "keyboard"])
def test_each_forbidden_input_method_is_refused_before_a_controller_is_made(name, which):
    made = []
    with pytest.raises(ValueError, match=f"the {which} method {name} is forbidden"):
        pc.win32_controller(HWND, **{which: getattr(MaaWin32InputMethodEnum, name)}, make=lambda *a: made.append(a))
    assert made == []


def test_the_forbidden_methods_are_the_frameworks_by_name_and_value():
    assert pc.FORBIDDEN == {n: int(getattr(MaaWin32InputMethodEnum, n)) for n in pc.FORBIDDEN}
    assert set(pc.FORBIDDEN) == {"Seize", "LegacyEvent", "PostThreadMessage", "SendMessageWithCursorPos",
                                 "PostMessageWithCursorPos", "Interception"}
    assert pc.BACKGROUND == MaaWin32ScreencapMethodEnum.Background and pc.NULL == MaaWin32InputMethodEnum.Null


# the window's size (D17)
@pytest.mark.parametrize("size, client", [("720", (1280, 720)), ("900", (1600, 900)), ("1080", (1920, 1080)),
                                          ("1440", (2560, 1440))])
def test_a_size_sets_the_client_area_for_the_run_and_the_window_goes_back_after(tmp_path, size, client):
    rect = (100, 50, 2920, 1716)  # a 2904x1677 client area, its top-left corner at 100,50
    desk = Desk(game(2904, 1677, rect=rect))
    world = pc_world(ONE, desk)
    seen = []
    world.at[1003.0] = lambda: seen.append(desk.look(HWND))
    run = start(tmp_path, world, size)
    assert run.result == "succeeded"
    assert desk.resized == [(HWND, *client)]
    assert (seen[0].width, seen[0].height) == client and seen[0].rect[:2] == rect[:2]  # the top-left corner stayed
    assert desk.placed == [(HWND, rect)] and desk.look(HWND).rect == rect
    lines = run.lines("runner")
    assert f"[run] the game's client area 2904x1677 -> {client[0]}x{client[1]} for the run" in lines
    assert lines.index("[run] the game's window put back at 100,50 2920x1716") < lines.index("[run] end succeeded")


def test_keep_leaves_the_window_as_it_is(tmp_path):
    desk = Desk(game())
    run = start(tmp_path, pc_world(ONE, desk), "keep")
    assert run.result == "succeeded" and desk.resized == [] and desk.placed == []


def test_a_window_already_at_the_size_is_not_touched(tmp_path):
    desk = Desk(game())
    run = start(tmp_path, pc_world(ONE, desk), "1080")
    assert run.result == "succeeded" and desk.resized == [] and desk.placed == []


@pytest.mark.parametrize("state", ["fullscreen", "maximized"])
def test_a_fullscreen_or_maximized_window_keeps_its_size_and_the_log_says_why(tmp_path, state):
    desk = Desk(game(2560, 1440, rect=(0, 0, 2560, 1440), **{state: True}))
    run = start(tmp_path, pc_world(ONE, desk), "1080")
    assert run.result == "succeeded" and desk.resized == [] and desk.placed == []
    assert f"[run] the game's window is {state}: its size stays 2560x1440" in run.lines("runner")


@pytest.mark.parametrize("how", ["stopped", "failed", "bot exit"])
def test_the_window_goes_back_however_the_run_ends(tmp_path, how):
    rect = (100, 50, 2920, 1716)
    desk = Desk(game(2904, 1677, rect=rect))
    world = pc_world({"MirrorDungeon": (100, "succeeded") if how != "failed" else (2, "failed"),
                      "ExpLuxcavation": (2, "succeeded")}, desk)
    run = Run(tmp_path, world, code=3 if how == "bot exit" else None)
    if how == "stopped":
        run.stop_at(1003.0)
    result = run.start(TWO, kind="pc", pc_size="1080")
    assert result == ("stopped" if how == "stopped" else "failed")
    assert desk.placed == [(HWND, rect)] and desk.look(HWND).rect == rect


def test_a_window_that_is_not_16_9_after_the_resize_stops_the_run_and_goes_back(tmp_path):
    rect = (100, 50, 2920, 1716)
    desk = Desk(game(2904, 1677, rect=rect), fixed=True)  # the window will not change size
    world = pc_world(ONE, desk)
    run = start(tmp_path, world, "1440")
    assert run.result == "failed" and desk.resized == [(HWND, 2560, 1440)]
    assert run.codes() == [(0, "cancelled", "PcNot16By9", {"width": 2904, "height": 1677}),
                           (1, "cancelled", "PcNot16By9", {"width": 2904, "height": 1677})]
    assert desk.placed == [(HWND, rect)] and world.posted == []


def test_a_window_gone_by_the_runs_end_is_not_put_back_and_the_run_ends(tmp_path):
    desk = Desk(game(2904, 1677, rect=(100, 50, 2920, 1716)))
    world = pc_world({"MirrorDungeon": (100, "succeeded"), "ExpLuxcavation": (2, "succeeded")}, desk)
    world.at[1003.0] = lambda: desk.gone(HWND)
    run = start(tmp_path, world, "1080")
    assert run.result == "failed" and run.of("end")[-1]["result"] == "failed"


# the scan
def test_a_scan_lists_the_game_windows_beside_the_emulators(tmp_path):
    desk = Desk(game(), (0x5678, pc.CLASS, pc.TITLE, pc.Look(160, 28, minimized=True)),
                (0x99, "Notepad", "notes", pc.Look(800, 600)))
    run = Run(tmp_path, World({}, desk=desk))
    assert run.session.scan() == "succeeded"
    (listed,) = run.of("devices")
    protocol.check_event(listed)
    assert listed["windows"] == [{"title": pc.TITLE, "width": 1920, "height": 1080, "minimized": False},
                                 {"title": pc.TITLE, "width": 160, "height": 28, "minimized": True}]


def test_the_real_windows_object_finds_no_window_at_a_handle_that_is_not_one():
    # Win32Windows reads user32 (IsWindow first): a handle no window has is gone, and nothing is sent to it
    windows = pc.Win32Windows()
    assert windows.look(0x7FFFFFF0) is None
    assert windows.resize_client(0x7FFFFFF0, 1280, 720) is False and windows.place(0x7FFFFFF0, (0, 0, 1, 1)) is False


def test_the_real_windows_object_reads_sizes_per_monitor_dpi_aware_and_gives_the_thread_back_as_it_was():
    windows = pc.Win32Windows()
    u = windows.user32
    u.GetThreadDpiAwarenessContext.restype = windows.ctypes.c_void_p
    u.GetAwarenessFromDpiAwarenessContext.argtypes = [windows.ctypes.c_void_p]
    awareness = lambda: u.GetAwarenessFromDpiAwarenessContext(u.GetThreadDpiAwarenessContext())  # noqa: E731
    before = awareness()
    with windows.aware():
        assert awareness() == 2  # DPI_AWARENESS_PER_MONITOR_AWARE
    assert awareness() == before


def test_16_9_is_exact():
    assert pc.trouble(pc.Look(1920, 1080)) is None and pc.trouble(pc.Look(2560, 1440)) is None
    assert pc.trouble(pc.Look(1920, 1081)).code == "PcNot16By9" and pc.trouble(pc.Look(0, 0)).code == "PcNot16By9"
