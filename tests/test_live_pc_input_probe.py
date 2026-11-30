"""tools/live/pc_input_probe.py offline (#943): a fake desk of windows (test_live_pc_shots' PcDesk, with the window above
the game, the window at a screen point and the tool's own windows) and a fake MaaFramework Win32 controller that notes
every call; no real window is looked at, opened or sent anything."""
import json
import sys
import threading
import time
from contextlib import contextmanager
from itertools import count
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image
from test_live_pc_shots import FakeCtl, Job, PcDesk, frame
from test_pc import HWND, game

from live import pc_input_probe as ip
from live import queue
from runner import pc

ORIGIN = (8, 31)  # the client area's top-left on the screen: the window rect (0, 0) plus its frame


class Desk(PcDesk):
    """The windows of the screen: the game (client 1920x1080 at `origin`), `others` covering parts of it (rect, hwnd),
    the game's own popups and owned windows (`popups`), and the tool's own windows, opened above them all; `focus_ok`
    whether an own window gets the focus."""

    def __init__(self, *windows, focus_ok=True, others=(), popups=(), **kw):
        super().__init__(*(windows or (game(),)), **kw)
        self.focus_ok, self.others, self.above, self.origin = focus_ok, list(others), 0, ORIGIN
        self.mine, self.opened, self.closed, self.game_popups = {}, [], [], list(popups)

    def probe_state(self, hwnd):
        s = self.state(hwnd)
        return None if s is None else ip.State(s.foreground, s.cursor, s.rect, s.style, s.exstyle, self.above)

    def client_origin(self, hwnd):
        return self.origin

    def popups(self, hwnd):
        return list(self.game_popups)

    def top_at(self, x, y):
        inside = lambda r: r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]
        for h, (rect, _) in reversed(self.mine.items()):
            if inside(rect):
                return h
        for rect, h in self.others:
            if inside(rect):
                return h
        look = self.look(HWND)
        return HWND if inside((*ORIGIN, look.width, look.height)) else 0

    def monitors(self):
        return [(0, 0, 2560, 1400)]

    def open_window(self, rect, topmost, focus):
        h = 0x5000 + len(self.opened)
        self.mine[h] = (tuple(rect), topmost)
        self.opened.append((h, tuple(rect), topmost, focus))
        return h

    def take_focus(self, hwnd):
        if self.focus_ok:
            self.foreground = hwnd
            return "SetForegroundWindow"
        return "failed"

    def close_window(self, hwnd):
        self.mine.pop(hwnd)
        self.closed.append(hwnd)


class Ctl(FakeCtl):
    """FakeCtl whose click can do something to the desk (`on_click`) and whose inactive can put it back
    (`on_inactive`); `calls` also gets the probe's sleeps, to show the order."""

    def __init__(self, frames=None, on_click=None, on_inactive=None, during=None):
        super().__init__(frames or [frame(100), frame(200)], during=during)
        self.on_click, self.on_inactive = on_click, on_inactive

    def post_click(self, x, y):
        self.calls.append(("post_click", x, y))
        if self.on_click:
            self.on_click()
        return Job()

    def post_inactive(self):
        self.calls.append(("inactive",))
        if self.on_inactive:
            self.on_inactive()
        return Job()


POINTS = {"click": ((640, 360),), "drag": ((640, 300), (640, 500)), "esc": ()}


def run(tmp_path, desk=None, ctl=None, action="click", condition="A", method="PostMessageWithWindowPos",
        points=((640, 360),), **kw):
    """One probe run in tmp_path, as a separate invocation would (its own Session from the state file): (exit code,
    what it said, the events so far, what the inner controller was made with, the controller)."""
    desk = desk or Desk()
    ctl = ctl or Ctl()
    made, said = [], []

    def make(*args):
        made.append(args)
        return ctl
    probe = ip.Probe(desk, tmp_path, make=make, sleep=lambda s: ctl.calls.append(("sleep", s)), say=said.append)
    code = probe.run(action, condition, method, points=points, **kw)
    return code, said, events(tmp_path), made, ctl


def events(out):
    path = out / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def inputs(ctl):
    return [c for c in ctl.calls if c[0] in ("post_click", "post_swipe", "post_click_key", "post_touch_down")]


SAME = [frame(100)]  # a screen the input left as it was
TURNED = [frame(100), frame(200)]  # a screen the input changed


def pick(tmp_path, method="AnchoredTouch"):
    """The method's 6 clicks, each turning the screen: the session's selected method from then on."""
    for condition in "ABCABC":
        assert run(tmp_path, ctl=Ctl(list(TURNED)), condition=condition, method=method)[0] == 0
    assert ip.Session(tmp_path).selected() == method


# the cap
def test_condition_d_refuses_a_still_cursor_without_opening_a_window_or_counting(tmp_path):
    desk = Desk()
    desk.cursor_pos = lambda: desk.cursor

    code, said, evs, _, ctl = run(tmp_path, desk=desk, condition="D")

    assert code == 2 and "condition D is unavailable: the cursor is still" in said[-1]
    assert inputs(ctl) == [] and ("inactive",) not in ctl.calls and desk.opened == []
    assert ip.Session(tmp_path).summary()["used"] == 0
    assert not (tmp_path / ip.STATE_FILE).exists() and list(tmp_path.glob("*.png")) == []
    assert ("screencap",) not in ctl.calls
    assert evs[-1]["event"] == "refused"
    assert len(evs[-1]["cursor_samples"]) > 1
    assert all(s["xy"] == [500, 400] for s in evs[-1]["cursor_samples"])


def moving_desk(**kwargs):
    desk = Desk(**kwargs)
    positions = count(500)
    sampled = threading.Condition()
    reads = 0

    def cursor_pos():
        nonlocal reads
        with sampled:
            reads += 1
            sampled.notify_all()
        return next(positions), 400

    def wait_for_cursor_samples():
        with sampled:
            target = reads + 3  # two finished observations plus the next one waking the sender
            assert sampled.wait_for(lambda: reads >= target, timeout=2)

    desk.cursor_pos = cursor_pos
    desk.wait_for_cursor_samples = wait_for_cursor_samples
    return desk


def test_condition_d_uses_all_three_methods_and_refuses_input_19(tmp_path):
    small = [frame(100, (180, 320)), frame(200, (180, 320))]
    plan = [(m, action) for m in ip.METHODS for action in ["drag", "click", "click", "drag", "click", "click"]]
    for n, (method, action) in enumerate(plan, 1):
        code, said, evs, _, ctl = run(tmp_path, desk=moving_desk(), ctl=Ctl(small), condition="D",
                                     method=method, action=action, points=POINTS[action])
        assert code != 2 and len(inputs(ctl)) == 1, said
        assert evs[-1]["n"] == n
    assert ip.Session(tmp_path).summary()["left"] == 0
    code, said, _, made, ctl = run(tmp_path, desk=moving_desk(), condition="D")
    assert code == 2 and "input 19 is refused" in said[-1] and made == [] and inputs(ctl) == []


@pytest.mark.parametrize("action, limit", [("click", 4), ("drag", 2)])
def test_condition_d_caps_each_methods_clicks_and_drags(tmp_path, action, limit):
    small = [frame(100, (180, 320))]
    for _ in range(limit):
        assert run(tmp_path, desk=moving_desk(), ctl=Ctl(small), action=action, points=POINTS[action],
                   condition="D")[0] != 2
    code, said, _, _, ctl = run(tmp_path, desk=moving_desk(), action=action, points=POINTS[action], condition="D")
    assert code == 2 and f"{limit} {action}s" in said[-1] and inputs(ctl) == []


@pytest.mark.parametrize("first, second", [("A", "D"), ("D", "A")])
def test_condition_d_cannot_share_an_abc_session_folder(tmp_path, first, second):
    assert run(tmp_path, desk=moving_desk(), condition=first, dry_run=True)[0] == 0
    code, said, _, made, ctl = run(tmp_path, desk=moving_desk(), condition=second)
    assert code == 2 and "separate session folder" in said[-1] and made == [] and inputs(ctl) == []


def test_condition_d_samples_inside_the_input_and_ignores_only_the_cursor(tmp_path):
    desk = moving_desk()
    during = threading.Event()
    observed = threading.Event()
    read = desk.cursor_pos

    def cursor_pos():
        point = read()
        if during.is_set() and threading.current_thread() is not threading.main_thread():
            observed.set()
        return point

    def click():
        during.set()
        assert observed.wait(2), "no cursor sample while the controller was sending"
        desk.wait_for_cursor_samples()
        desk.cursor = (720, 400)

    desk.cursor_pos = cursor_pos
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=Ctl(on_click=click), condition="D")
    event = evs[-1]
    assert code != 1 and event["differs"] == []
    assert event["before"]["cursor"] != event["after"]["cursor"]
    assert event["cursor_moved_during"]
    samples = event["cursor_samples"]
    assert {s["phase"] for s in samples} == {"before", "during"}
    assert [s["ms"] for s in samples] == sorted(s["ms"] for s in samples)


@pytest.mark.parametrize("field, value", [("foreground", 0x5000), ("style", 0), ("exstyle", 0), ("above", 1)])
def test_condition_d_keeps_the_other_window_state_checks(tmp_path, field, value):
    desk = moving_desk()
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=Ctl(on_click=lambda: setattr(desk, field, value)),
                             condition="D")
    assert code == 1 and evs[-1]["verdict"] == "違反條件" and evs[-1]["differs"] == [field]


def settings_frame(tab):
    path = Path(__file__).parent / "screens" / "pc-input-probe" / f"pc-input-settings-{tab.lower()}.png"
    with Image.open(path) as image:
        return np.ascontiguousarray(np.asarray(image)[..., ::-1])


@pytest.mark.parametrize("point, verdict, code", [
    ((290, 306), "ok", 0),
    ((290, 361), "未落在目標", 4),
    ((620, 306), "需人工確認", 5),
])
def test_condition_d_click_distinguishes_the_target_tab_from_a_neighbour(tmp_path, point, verdict, code):
    frames = [settings_frame("General"), settings_frame("Graphics")]
    desk = moving_desk()
    ctl = Ctl(frames, on_click=desk.wait_for_cursor_samples)
    actual, _, evs, _, ctl = run(tmp_path, desk=desk, ctl=ctl, condition="D", points=(point,))
    assert actual == code and evs[-1]["verdict"] == verdict
    assert len(inputs(ctl)) == 1
    assert evs[-1]["landing"]["after_tab"] == 1  # Graphics
    if verdict == "未落在目標":
        next_code, said, _, made, _ = run(tmp_path, desk=moving_desk(), condition="D")
        assert next_code == 2 and "the session is halted" in said[-1] and made == []


def test_condition_d_can_verify_motion_during_a_14_ms_click(tmp_path):
    frames = [settings_frame("General"), settings_frame("Graphics")]
    desk = moving_desk()
    ctl = Ctl(frames, on_click=lambda: time.sleep(0.014))
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=ctl, condition="D", points=((290, 306),))
    assert code == 0 and evs[-1]["cursor_moved_during"] and evs[-1]["verdict"] == "ok"


def test_condition_d_checks_for_a_halt_after_starting_the_sampler(tmp_path, monkeypatch):
    class HaltingThread(threading.Thread):
        def start(self):
            (tmp_path / ip.HALT_FILE).write_text("operator stopped", encoding="utf-8")
            super().start()

    monkeypatch.setattr(ip, "threading", SimpleNamespace(Event=threading.Event, Thread=HaltingThread))
    code, said, _, _, ctl = run(tmp_path, desk=moving_desk(), condition="D")
    assert code == 2 and "operator stopped" in said[-1] and inputs(ctl) == []
    assert ip.Session(tmp_path).pending is None and ip.Session(tmp_path).inputs == []


def test_condition_d_interrupt_during_sampler_startup_sends_and_counts_nothing(tmp_path, monkeypatch):
    class InterruptibleEvent(threading.Event):
        def wait(self, timeout=None):
            if timeout is None:
                raise KeyboardInterrupt
            return super().wait(timeout)

    threads = []
    stopped = threading.Event()
    flags = iter((InterruptibleEvent(), stopped))

    def worker(**kwargs):
        thread = threading.Thread(**kwargs)
        threads.append(thread)
        return thread

    monkeypatch.setattr(ip, "threading", SimpleNamespace(Event=lambda: next(flags), Thread=worker))
    ctl = Ctl()
    try:
        with pytest.raises(KeyboardInterrupt):
            run(tmp_path, desk=moving_desk(), ctl=ctl, condition="D")
        assert inputs(ctl) == [] and all(not thread.is_alive() for thread in threads)
        assert ip.Session(tmp_path).pending is None and ip.Session(tmp_path).inputs == []
    finally:
        stopped.set()
        for thread in threads:
            thread.join(timeout=1)


def test_condition_d_cannot_pass_using_motion_only_in_controller_preflight(tmp_path, monkeypatch):
    desk = Desk()
    preflight = threading.Event()
    positions = count(500)
    pressing = pc.Controller.pressing

    @contextmanager
    def slow_preflight(controller, *args):
        preflight.set()
        # Deliberately longer than input dispatch; this is still before the controller posts the click.
        time.sleep(0.080)
        preflight.clear()
        with pressing(controller, *args) as result:
            yield result

    def cursor_pos():
        x = next(positions)
        return (x if x < 511 or preflight.is_set() else 511, 400)

    monkeypatch.setattr(pc.Controller, "pressing", slow_preflight)
    desk.cursor_pos = cursor_pos
    ctl = Ctl([settings_frame("General"), settings_frame("Graphics")], on_click=lambda: time.sleep(0.014))
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=ctl, condition="D", points=((290, 306),))
    assert code == 5 and not evs[-1]["cursor_moved_during"]


@pytest.mark.parametrize("method", ["PostMessageWithWindowPos", "AnchoredTouch"])
def test_condition_d_input_the_controller_refuses_before_its_post_is_taken_back(tmp_path, monkeypatch, method):
    @contextmanager
    def window_gone(controller, *args):
        controller.hold(pc.Problem("PcMinimized", {}, "the game's window is minimized"))
        yield None

    monkeypatch.setattr(pc.Controller, "pressing", window_gone)
    code, said, evs, _, ctl = run(tmp_path, desk=moving_desk(), condition="D", method=method, points=((290, 306),))
    assert code == 1 and "minimized" in said[-1] and inputs(ctl) == []
    assert ("inactive",) not in ctl.calls and evs[-1]["event"] == "stop"
    session = ip.Session(tmp_path)
    assert session.pending is None and session.inputs == [] and session.violated == {}


@pytest.mark.parametrize("after_tab, point", [("General", (290, 250)), (None, (290, 306))])
def test_condition_d_click_with_inconclusive_shots_needs_review(tmp_path, after_tab, point):
    after = settings_frame(after_tab) if after_tab else frame(100)
    code, _, evs, _, _ = run(tmp_path, desk=moving_desk(), ctl=Ctl([settings_frame("General"), after]),
                             condition="D", points=(point,))
    assert code == 5 and evs[-1]["verdict"] == "需人工確認"


def test_condition_d_click_on_an_unselected_tab_that_stays_unselected_has_no_effect(tmp_path):
    before = settings_frame("General")
    code, _, evs, _, _ = run(tmp_path, desk=moving_desk(), ctl=Ctl([before]), condition="D", points=((290, 306),))
    assert code == 3 and evs[-1]["verdict"] == "沒有效果"
    assert evs[-1]["landing"]["result"] == "unchanged"


def test_condition_d_click_with_a_changed_panel_but_the_same_tab_needs_review(tmp_path):
    before = settings_frame("General")
    after = before.copy()
    after[225:489, 390:1020] = 160
    code, _, evs, _, _ = run(tmp_path, desk=moving_desk(), ctl=Ctl([before, after]), condition="D", points=((290, 306),))
    assert code == 5 and evs[-1]["verdict"] == "需人工確認"


def test_condition_d_cannot_pass_when_cursor_motion_ends_before_the_input(tmp_path):
    desk = moving_desk()
    ctl = Ctl([settings_frame("General"), settings_frame("Graphics")])

    # Motion is observable during the pre-window, but still by the time a controller receives the click.
    positions = iter([(x, 400) for x in range(500, 511)])
    desk.cursor_pos = lambda: next(positions, (510, 400))
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=ctl, condition="D", points=((290, 306),))
    assert code == 5 and evs[-1]["verdict"] == "需人工確認" and not evs[-1]["cursor_moved_during"]


def test_condition_d_cannot_pass_using_motion_seen_only_after_the_send(tmp_path):
    desk = Desk()
    before_send = iter([(x, 400) for x in range(500, 511)])
    returned = threading.Event()

    def cursor_pos():
        # Motion observed on the main thread after the controller completes is outside the gesture.
        return next(before_send, (900 if returned.is_set() and threading.current_thread() is
                                  threading.main_thread() else 510, 400))

    desk.cursor_pos = cursor_pos
    ctl = Ctl([settings_frame("General"), settings_frame("Graphics")], on_click=returned.set)
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=ctl, condition="D", points=((290, 306),))
    assert code == 5 and evs[-1]["verdict"] == "需人工確認" and not evs[-1]["cursor_moved_during"]


def account_frame():
    general, graphics = settings_frame("General"), settings_frame("Graphics")
    general[228:273, 220:360] = graphics[228:273, 220:360]
    general[395:440, 220:360] = graphics[284:329, 220:360]
    return general


@pytest.mark.parametrize("point, tab", [((290, 306), "Account"), ((290, 417), "General")])
def test_condition_d_refuses_to_probe_account(tmp_path, point, tab):
    before = account_frame() if tab == "Account" else settings_frame(tab)
    code, said, _, _, ctl = run(tmp_path, desk=moving_desk(), ctl=Ctl([before]), condition="D", points=(point,))
    assert code == 2 and "Settings > Account" in said[-1] and inputs(ctl) == []
    assert list(tmp_path.glob("*.png")) == []


def test_condition_d_halts_without_saving_an_unexpected_account_shot(tmp_path):
    ctl = Ctl([settings_frame("General"), account_frame()])
    code, _, evs, _, _ = run(tmp_path, desk=moving_desk(), ctl=ctl, condition="D", points=((290, 306),))
    assert code == 4 and evs[-1]["verdict"] == "未落在目標"
    assert ip.Session(tmp_path).summary()["halted"]
    assert evs[-1]["shots"] == ["001-before.png"]
    assert [p.name for p in tmp_path.glob("*.png")] == ["001-before.png"]


def test_condition_d_account_halt_survives_the_final_state_read_failing(tmp_path):
    desk = moving_desk()
    captures = count(1)

    def during_capture():
        if next(captures) == 2:
            desk.probe_state = lambda hwnd: None

    ctl = Ctl([settings_frame("General"), account_frame()], during=during_capture)
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=ctl, condition="D", points=((290, 306),))
    assert code == 1 and evs[-1]["event"] == "stop"
    assert [p.name for p in tmp_path.glob("*.png")] == ["001-before.png"]
    assert ip.main(["resolve", "--out", str(tmp_path), "--note", "read stopped after the capture"]) == 0
    assert "Account" in ip.Session(tmp_path).summary()["halted"]


def test_condition_d_drag_selecting_a_different_tab_halts_the_session(tmp_path):
    ctl = Ctl([settings_frame("General"), settings_frame("Graphics")])
    code, _, evs, _, _ = run(tmp_path, desk=moving_desk(), ctl=ctl, condition="D", action="drag",
                             points=((530, 394), (530, 334)), method="AnchoredTouch")
    assert code == 4 and evs[-1]["verdict"] == "未落在目標"
    assert ip.Session(tmp_path).summary()["halted"]


@pytest.mark.parametrize("color_only", [False, True])
def test_condition_d_drag_without_scrolling_but_with_changed_controls_needs_review(tmp_path, color_only):
    before = settings_frame("General")
    after = before.copy()
    control = np.s_[251:257, 630:646]  # language control above the two scroll anchors
    if color_only:
        before[control] = (75, 75, 75)
        after[control] = (92, 64, 90)
        assert np.array_equal(cv2.cvtColor(before, cv2.COLOR_BGR2GRAY), cv2.cvtColor(after, cv2.COLOR_BGR2GRAY))
    else:
        after[control] = 225
    code, _, evs, _, _ = run(tmp_path, desk=moving_desk(), ctl=Ctl([before, after]), condition="D", action="drag",
                             points=((530, 394), (530, 334)), method="AnchoredTouch")
    assert evs[-1]["landing"]["observed_dy"] == 0
    assert code == 5 and evs[-1]["verdict"] == "需人工確認"


def test_condition_d_never_sends_esc(tmp_path):
    code, said, _, made, ctl = run(tmp_path, action="esc", condition="D", points=())
    assert code == 2 and "clicks and drags only" in said[-1]
    assert made == [] and inputs(ctl) == [] and not (tmp_path / ip.STATE_FILE).exists()


def test_condition_d_pending_input_cannot_be_resolved_as_a_pass(tmp_path, capsys):
    def interrupt_click():
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, desk=moving_desk(), ctl=Ctl(on_click=interrupt_click), condition="D")
    args = ["resolve", "--out", str(tmp_path), "--note", "observed the target"]
    assert ip.main([*args, "--verdict", "ok"]) == 2
    assert "no complete cursor and landing evidence" in capsys.readouterr().out
    assert ip.Session(tmp_path).pending is not None
    assert ip.main(args) == 0
    assert ip.Session(tmp_path).inputs[0]["verdict"] == "中斷"


@pytest.mark.parametrize("shift, verdict, code", [
    (-60, "ok", 0), (60, "未落在目標", 4), (-30, "未落在目標", 4), (None, "需人工確認", 5),
])
def test_condition_d_drag_checks_the_distance_and_direction(tmp_path, shift, verdict, code):
    before = settings_frame("General")
    after = before.copy()
    # An offline scroll of the settings list, with unrelated content standing in for newly revealed rows.
    after[225:489, 390:1020] = 160
    if shift is not None:
        top, bottom = max(225, 225 + shift), min(489, 489 + shift)
        after[top:bottom, 390:1020] = before[top - shift:bottom - shift, 390:1020]
    desk = moving_desk()

    class DragCtl(Ctl):
        def post_swipe(self, *args):
            self.calls.append(("post_swipe", *args))
            desk.wait_for_cursor_samples()
            return Job()

    actual, _, evs, _, ctl = run(tmp_path, desk=desk, ctl=DragCtl([before, after]), condition="D", action="drag",
                                points=((530, 394), (530, 334)), method="AnchoredTouch")
    assert actual == code and evs[-1]["verdict"] == verdict
    assert len(inputs(ctl)) == 1
    assert evs[-1]["landing"]["observed_dy"] == shift


@pytest.mark.parametrize("method", ip.WINDOW_POS)
def test_condition_d_still_stops_when_a_windowpos_window_is_not_restored(tmp_path, method):
    desk = moving_desk()
    rect = desk.look(HWND).rect
    ctl = Ctl(on_click=lambda: desk.set(HWND, rect=(300, 200, *rect[2:])))
    code, _, evs, _, _ = run(tmp_path, desk=desk, ctl=ctl, condition="D", method=method)
    assert code == 1 and evs[-1]["verdict"] == "違反條件" and not evs[-1]["back_in_place"]
    assert method in ip.Session(tmp_path).summary()["violated"]


@pytest.mark.parametrize("method", sorted(pc.FORBIDDEN))
def test_condition_d_forbidden_method_is_refused_at_the_cli(tmp_path, capsys, method):
    args = ["click", "--condition", "D", "--method", method, "--at", "290,306", "--out", str(tmp_path)]
    assert ip.main(args) == 2
    assert f"{method} is forbidden" in capsys.readouterr().out


class Refusing(Ctl):
    """A controller whose click the game's window did not take."""

    def post_click(self, x, y):
        self.calls.append(("post_click", x, y))
        return Job(succeeded=False)


def test_the_24th_input_of_a_session_is_refused_before_anything_is_sent(tmp_path):
    # The plan's worst case: the first method's clicks all go out and the game takes none, the second's all go out and
    # change nothing on the screen, so neither is chosen and the third gets its 6; Esc twice, PostMessage's leaving the
    # screen as it was; the chosen method's 3 drags.
    clicks = [("click", m, c) for m in ip.METHODS for c in "ABCABC"]
    plan = clicks + [("esc", "post", "A"), ("esc", "send", "A")] + [("drag", "AnchoredTouch", "A")] * 3
    assert len(plan) == ip.CAP == 23
    for action, what, condition in plan:
        kw = {"keyboard": what, "method": None} if action == "esc" else {"method": what}
        ctl = (Refusing() if what == "PostMessageWithWindowPos" else Ctl(list(SAME)) if what in ip.WINDOW_POS
               or action == "esc" else Ctl(list(TURNED)))
        code, said, *_ = run(tmp_path, ctl=ctl, action=action, condition=condition, points=POINTS[action], **kw)
        assert code != 2, said
    assert ip.Session(tmp_path).left() == 0
    code, said, evs, made, ctl = run(tmp_path, method="AnchoredTouch")
    assert code == 2 and "input 24 is refused" in said[-1]
    assert made == [] and ctl.calls == []  # nothing made, nothing sent
    assert evs[-1]["event"] == "refused" and evs[-1]["action"] == "click" and evs[-1]["left"] == 0


def test_the_probe_sends_while_the_user_uses_the_mouse(tmp_path, monkeypatch):
    # #943's condition D moves the mouse during the input: the run's wait for the user (#994) is not the probe's. A
    # probe that waited would give up after 1 s here (its clock is the real one), sending nothing
    monkeypatch.setattr(pc, "IDLE_GIVE_UP", 1.0)
    desk = Desk()
    desk.idle = lambda: 0.0
    code, _, _, _, ctl = run(tmp_path, desk=desk, ctl=Ctl(list(TURNED)))
    assert code == 0 and len(inputs(ctl)) == 1


def test_an_input_is_counted_before_it_is_sent(tmp_path):
    seen = []
    run(tmp_path, ctl=Ctl(on_click=lambda: seen.append(ip.Session(tmp_path).left())))
    assert seen == [ip.CAP - 1]


def test_a_dry_run_sends_nothing_uses_none_of_the_cap_and_still_records(tmp_path):
    code, said, evs, made, ctl = run(tmp_path, dry_run=True)
    assert code == 0 and inputs(ctl) == []
    assert made == [(HWND, pc.BACKGROUND, pc.NULL, pc.NULL)]  # the controller has no input unit
    assert ip.Session(tmp_path).left() == ip.CAP and ip.Session(tmp_path).pending is None
    event = evs[-1]
    assert event["dry_run"] and event["n"] is None and event["verdict"] == "dry run"
    assert all((tmp_path / f).exists() for f in event["shots"])
    assert ("sleep", ip.BACK_AFTER) not in ctl.calls


@pytest.mark.parametrize("plan, refused", [
    ([("click", "AnchoredTouch", c, TURNED) for c in "ABCAB"] + [("click", "AnchoredTouch", "A", TURNED)],
     "2 clicks under condition A"),
    ([("click", "PostMessageWithWindowPos", c, TURNED) for c in "ABCABC"]
     + [("click", "AnchoredTouch", "A", TURNED)], "passed its 6 clicks"),
    ([("click", "PostMessageWithWindowPos", c, TURNED) for c in "ABCABC"]
     + [("drag", "AnchoredTouch", "A", TURNED)], "passed its 6 clicks"),
    ([("esc", "send", "A", SAME)], "only after Esc with PostMessage"),
    ([("esc", "post", "A", TURNED), ("esc", "send", "A", SAME)], "only after Esc with PostMessage"),
    ([("esc", "post", "A", TURNED), ("esc", "post", "A", SAME)], "went out once already"),
    ([("click", "AnchoredTouch", c, TURNED) for c in "ABCABC"] + [("drag", "AnchoredTouch", "A", TURNED)] * 4,
     "3 drags"),
])
def test_each_kind_of_input_has_its_own_cap(tmp_path, plan, refused):
    codes, said = [], []
    for action, what, condition, frames in plan:
        kw = {"keyboard": what, "method": None} if action == "esc" else {"method": what}
        code, s, *_ = run(tmp_path, ctl=Ctl(list(frames)), action=action, condition=condition, points=POINTS[action],
                          **kw)
        codes.append(code)
        said += s
    assert codes == [0] * (len(plan) - 1) + [2] and refused in said[-1]


def test_esc_with_send_message_goes_after_a_post_message_esc_that_changed_nothing(tmp_path):
    assert run(tmp_path, ctl=Ctl(SAME), action="esc", method=None, points=())[0] == ip.NO_EFFECT
    assert run(tmp_path, ctl=Ctl(TURNED), action="esc", method=None, points=(), keyboard="send")[0] == 0


# success is the expected effect (#943 "比對畫面有沒有變成預期的分頁")
def test_a_click_that_left_the_screen_as_it_was_had_no_effect_counts_and_is_no_violation(tmp_path):
    code, said, evs, _, ctl = run(tmp_path, ctl=Ctl(SAME))
    assert code == ip.NO_EFFECT and inputs(ctl) == [("post_click", 960, 540)]
    assert evs[-1]["verdict"] == "沒有效果" and evs[-1]["reason"] is None and "沒有效果" in said[-1]
    session = ip.Session(tmp_path)
    assert session.left() == ip.CAP - 1 and session.violated == {} and session.inputs[0]["verdict"] == "沒有效果"


def test_a_method_the_game_ignores_is_never_selected(tmp_path):
    # Six clicks that go out without an error, leave every state as it was and change nothing on the screen: the game
    # ignored them, so the method has not passed and the next method still gets its clicks.
    for condition in "ABCABC":
        assert run(tmp_path, ctl=Ctl(list(SAME)), condition=condition)[0] == ip.NO_EFFECT
    assert ip.Session(tmp_path).selected() is None
    code, said, *_ = run(tmp_path, ctl=Ctl(list(TURNED)), method="SendMessageWithWindowPos")
    assert code == 0, said


def test_a_drag_before_a_method_is_selected_is_refused_unsent(tmp_path):
    code, said, _, made, ctl = run(tmp_path, action="drag", method="AnchoredTouch", points=POINTS["drag"])
    assert code == 2 and "selected" in said[-1] and made == [] and inputs(ctl) == []
    assert ip.Session(tmp_path).left() == ip.CAP


def test_a_halted_session_takes_no_input(tmp_path, capsys):
    assert ip.main(["halt", "--out", str(tmp_path), "--reason", "the click landed on another page"]) == 0
    code, said, _, made, _ = run(tmp_path)
    assert code == 2 and "halted" in said[-1] and made == []
    assert ip.main(["status", "--out", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out.split("\n", 1)[1])["halted"] == "the click landed on another page"


# each input's record
def test_each_input_saves_both_shots_the_states_and_one_event(tmp_path):
    code, said, evs, made, ctl = run(tmp_path, ctl=Ctl([frame(100), frame(200)]), points=((640, 360),))
    assert code == 0 and made == [(HWND, pc.BACKGROUND, ip.METHODS["PostMessageWithWindowPos"], pc.NULL)]
    assert inputs(ctl) == [("post_click", 960, 540)]  # 1280x720 scaled to the 1920x1080 client area
    e = evs[-1]
    assert e["event"] == "input" and e["action"] == "click" and e["method"] == "PostMessageWithWindowPos" and e["condition"] == "A"
    assert e["game"] == [[640, 360]] and e["client"] == [[960, 540]] and e["n"] == 1 and "time" in e
    for state in (e["before"], e["after"]):
        assert set(state) == {"foreground", "cursor", "rect", "style", "exstyle", "above"}
    assert e["differs"] == [] and e["verdict"] == "ok" and e["screen_changed"] is True
    assert [p.name for p in sorted(tmp_path.glob("*.png"))] == ["001-after.png", "001-before.png"]


def test_a_screen_that_stayed_the_same_is_recorded_as_unchanged(tmp_path):
    *_, evs, _, _ = run(tmp_path, ctl=Ctl([frame(100), frame(101)]))
    assert evs[-1]["screen_changed"] is False


# the WindowPos methods: 50 ms, inactive, the rect compared
@pytest.mark.parametrize("method", ip.WINDOW_POS)
def test_a_window_pos_method_waits_50_ms_then_sends_inactive_and_checks_the_window_came_back(tmp_path, method):
    desk = Desk()
    rect = desk.look(HWND).rect
    ctl = Ctl(on_click=lambda: desk.set(HWND, rect=(300, 200, *rect[2:])), on_inactive=lambda: desk.set(HWND, rect=rect))
    code, _, evs, _, ctl = run(tmp_path, desk=desk, ctl=ctl, method=method)
    i = ctl.calls.index(("post_click", 960, 540))
    assert ctl.calls[i + 1:i + 4] == [("sleep", 0.05), ("inactive",), ("sleep", 1.0)]
    assert code == 0 and evs[-1]["back_in_place"] is True


def test_a_window_that_did_not_come_back_stops_the_method_and_says_so(tmp_path):
    desk = Desk()
    rect = desk.look(HWND).rect
    code, said, evs, _, _ = run(tmp_path, desk=desk, ctl=Ctl(on_click=lambda: desk.set(HWND, rect=(300, 200, *rect[2:]))))
    assert code == 1 and evs[-1]["back_in_place"] is False and evs[-1]["verdict"] == "違反條件"
    assert "did not come back" in said[-1]
    assert "PostMessageWithWindowPos" in ip.Session(tmp_path).violated
    code, said, _, made, _ = run(tmp_path, desk=Desk())  # the same method again: refused unsent
    assert code == 2 and "takes no more input" in said[-1] and made == []
    assert run(tmp_path, desk=Desk(), method="SendMessageWithWindowPos")[0] == 0  # the next method goes on


def test_anchored_touch_does_not_move_the_window_back(tmp_path):
    _, _, evs, _, ctl = run(tmp_path, method="AnchoredTouch")
    assert ("sleep", 0.05) not in ctl.calls and evs[-1]["back_in_place"] is None


@pytest.mark.parametrize("change, field", [
    (lambda d: setattr(d, "cursor", (900, 700)), "cursor"),
    (lambda d: setattr(d, "foreground", 0x999), "foreground"),
    (lambda d: setattr(d, "style", 0x14CB0000), "style"),
    (lambda d: setattr(d, "above", 0x777), "above"),
])
def test_any_state_change_after_the_input_marks_the_method_and_stops_it(tmp_path, change, field):
    desk = Desk()
    code, said, evs, _, _ = run(tmp_path, desk=desk, ctl=Ctl(on_click=lambda: change(desk)), method="AnchoredTouch")
    assert code == 1 and evs[-1]["differs"] == [field] and evs[-1]["verdict"] == "違反條件"
    assert ip.Session(tmp_path).violated["AnchoredTouch"]["first"] is True
    assert run(tmp_path, desk=Desk(), method="AnchoredTouch")[0] == 2


def test_two_methods_breaking_the_conditions_on_their_first_click_stop_the_session(tmp_path):
    for method in ip.WINDOW_POS:
        desk = Desk()
        run(tmp_path, desk=desk, ctl=Ctl(on_click=lambda d=desk: setattr(d, "cursor", (1, 1))), method=method)
    code, said, _, made, _ = run(tmp_path, method="AnchoredTouch")
    assert code == 2 and "first click" in said[-1] and made == []


# the methods
@pytest.mark.parametrize("name", list(pc.FORBIDDEN))
def test_every_forbidden_method_is_refused_by_name_before_any_window(tmp_path, monkeypatch, capsys, name):
    monkeypatch.setattr(ip, "ProbeDesk", lambda: pytest.fail("a window was looked at"))
    assert ip.main(["click", "--method", name, "--condition", "A", "--at", "640,360", "--out", str(tmp_path)]) == 2
    assert f"{name} is forbidden" in capsys.readouterr().out


def test_a_method_that_is_not_a_candidate_is_refused(tmp_path):
    code, said, _, made, _ = run(tmp_path, method="PostMessage")
    assert code == 2 and "not a candidate" in said[-1] and made == []


def test_the_candidates_values_are_maaframeworks():
    from maa.define import MaaWin32InputMethodEnum as M

    assert ip.METHODS == {name: M[name].value for name in ip.METHODS}
    assert {k: (n, v) for k, (n, v) in ip.KEYBOARDS.items()} == {k: (n, M[n].value) for k, (n, _) in ip.KEYBOARDS.items()}


def test_without_the_emulator_lane_nothing_is_looked_at(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(queue.TICKET_ENV, raising=False)
    monkeypatch.setattr(ip, "ProbeDesk", lambda: pytest.fail("a window was looked at"))
    argv = ["click", "--method", "AnchoredTouch", "--condition", "A", "--at", "640,360", "--out", str(tmp_path)]
    assert ip.main(argv) == 2 and "emulator lane" in capsys.readouterr().out


def test_esc_goes_through_the_keyboard_method_only(tmp_path):
    code, _, evs, made, ctl = run(tmp_path, ctl=Ctl(SAME), action="esc", method=None, points=())
    assert code == ip.NO_EFFECT and made == [(HWND, pc.BACKGROUND, pc.NULL, ip.KEYBOARDS["post"][1])]
    assert inputs(ctl) == [("post_click_key", 27)] and evs[-1]["method"] == "PostMessage"
    code, _, evs, made, ctl = run(tmp_path, action="esc", method=None, points=(), keyboard="send")
    assert code == 0 and made[0][3] == ip.KEYBOARDS["send"][1] and evs[-1]["method"] == "SendMessage"


def test_a_drag_is_short_and_scaled_to_the_client_area(tmp_path):
    pick(tmp_path)
    code, _, _, _, ctl = run(tmp_path, action="drag", method="AnchoredTouch", points=((640, 300), (640, 500)), ms=300)
    assert code == 0 and inputs(ctl) == [("post_swipe", 960, 450, 960, 750, 300)]
    code, said, *_ = run(tmp_path, action="drag", method="AnchoredTouch", points=((100, 100), (1100, 600)))
    assert code == 2 and "at most 300" in said[-1]


# the conditions
def test_condition_a_without_the_game_in_front_is_unavailable_and_nothing_is_forced(tmp_path):
    desk = Desk(foreground=0x999)
    code, said, evs, made, ctl = run(tmp_path, desk=desk)
    assert code == 2 and "condition A is unavailable" in said[-1]
    assert inputs(ctl) == [] and desk.foreground == 0x999 and desk.opened == []
    assert ip.Session(tmp_path).left() == ip.CAP


def test_condition_b_covers_a_corner_away_from_the_click_with_a_window_of_its_own_and_closes_it(tmp_path):
    desk = Desk()
    code, _, evs, _, ctl = run(tmp_path, desk=desk, condition="B", points=((100, 100),))
    assert code == 0 and inputs(ctl) == [("post_click", 150, 150)]
    (h, rect, topmost, focus), = desk.opened
    assert topmost and not focus and rect == (8 + 1920 - 480, 31 + 1080 - 270, 480, 270)  # the far corner
    assert desk.closed == [h] and desk.resized == [] and desk.placed == []  # the game is not moved or resized
    assert evs[-1]["setup"]["window"] == h and "covered_by" not in evs[-1]["setup"]


def test_condition_b_whose_window_is_not_on_top_is_unavailable(tmp_path):
    desk = Desk()
    desk.top_at = lambda x, y: HWND  # the tool's window does not show over the game
    code, said, _, _, ctl = run(tmp_path, desk=desk, condition="B")
    assert code == 2 and "condition B is unavailable" in said[-1] and inputs(ctl) == []
    assert desk.closed == [desk.opened[0][0]]


def test_condition_c_takes_the_focus_with_a_window_clear_of_the_game_and_closes_it(tmp_path):
    desk = Desk()
    code, _, evs, _, _ = run(tmp_path, desk=desk, condition="C")
    (h, rect, topmost, focus), = desk.opened
    assert code == 0 and focus and not topmost and not ip.overlaps(rect, desk.look(HWND).rect)
    assert evs[-1]["before"]["foreground"] == h and evs[-1]["setup"]["focus"] == "SetForegroundWindow"
    assert desk.closed == [h] and desk.resized == [] and desk.placed == []


def test_condition_c_without_the_focus_is_unavailable(tmp_path):
    desk = Desk(focus_ok=False)
    code, said, _, _, ctl = run(tmp_path, desk=desk, condition="C")
    assert code == 2 and "condition C is unavailable" in said[-1] and inputs(ctl) == []
    assert desk.closed == [desk.opened[0][0]]


def test_anchored_touch_never_touches_a_point_another_window_covers(tmp_path):
    cover = ((900, 500, 200, 200), 0x888)  # over the game's centre
    code, said, _, _, ctl = run(tmp_path, desk=Desk(others=[cover]), method="AnchoredTouch")
    assert code == 2 and "covers" in said[-1] and inputs(ctl) == []
    assert ip.Session(tmp_path).left() == ip.CAP
    code, _, evs, _, ctl = run(tmp_path, desk=Desk(others=[cover]))  # a WindowPos click goes, and the cover is noted
    assert code == 0 and evs[-1]["setup"]["covered_by"] == 0x888


def test_a_drag_with_anchored_touch_checks_its_whole_path(tmp_path):
    cover = ((900, 580, 200, 40), 0x888)  # over the middle of the path only
    pick(tmp_path)
    code, said, *_ = run(tmp_path, desk=Desk(others=[cover]), action="drag", method="AnchoredTouch",
                         points=((640, 300), (640, 500)))
    assert code == 2 and "covers" in said[-1]


def test_cover_box_is_none_when_every_corner_is_near_a_point():
    corners = [(8 + x, 31 + y) for x in (100, 1820) for y in (100, 980)]
    assert ip.cover_box((8, 31, 1920, 1080), corners) is None


def test_free_spot_finds_room_beside_the_game_or_says_there_is_none():
    assert ip.free_spot([(0, 0, 2560, 1400)], (0, 0, 1936, 1119)) == (2560 - 360 - 16, 16, 360, 200)
    assert ip.free_spot([(0, 0, 1920, 1080)], (0, 0, 1920, 1080)) is None


def test_a_minimized_window_is_a_stop_and_nothing_is_sent(tmp_path):
    code, said, _, made, _ = run(tmp_path, desk=Desk(game(minimized=True)))
    assert code == 1 and "minimized" in said[-1] and made == []


def test_the_shots_are_the_controllers_frames(tmp_path):
    from PIL import Image

    run(tmp_path, ctl=Ctl([frame(100), frame(200)]))
    assert np.asarray(Image.open(tmp_path / "001-after.png")).max() == 200


def test_an_input_the_window_did_not_take_still_gets_its_shot_state_and_window_check(tmp_path):
    code, said, evs, _, ctl = run(tmp_path, ctl=Refusing())
    e = evs[-1]
    assert code == 1 and e["event"] == "input" and e["verdict"] == "沒收到輸入" and "did not take" in e["problem"]
    assert e["back_in_place"] is True and e["after"] and (tmp_path / e["shots"][1]).exists()
    assert ip.Session(tmp_path).left() == ip.CAP - 1  # it counts


def test_a_window_gone_after_the_input_is_a_stop(tmp_path):
    desk = Desk()
    code, said, evs, _, _ = run(tmp_path, desk=desk, ctl=Ctl(on_click=lambda: desk.gone(HWND)), method="AnchoredTouch")
    assert code == 1 and evs[-1]["event"] == "stop" and "gone" in said[-1]


# a WindowPos window that is not back blocks the method at once
def test_a_window_not_back_blocks_the_method_before_the_shot_after_it_can_fail(tmp_path):
    desk = Desk()
    rect = desk.look(HWND).rect
    ctl = Ctl([frame(100), frame(0)], on_click=lambda: desk.set(HWND, rect=(300, 200, *rect[2:])))
    code, said, evs, _, _ = run(tmp_path, desk=desk, ctl=ctl)  # the shot after the input is black: a stop
    assert code == 1 and evs[-1]["event"] == "stop" and "black" in said[-1]
    session = ip.Session(tmp_path)
    assert "did not come back" in session.violated["PostMessageWithWindowPos"]["reason"]
    assert session.inputs[0]["verdict"] == "違反條件"


# an interrupted input blocks the session
def interrupt():
    raise KeyboardInterrupt  # Ctrl+C, or the ticket's timeout, while the input goes out


def test_an_input_cut_short_after_it_went_out_blocks_the_session_until_resolved(tmp_path, capsys):
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, ctl=Ctl(on_click=interrupt))
    pending = ip.Session(tmp_path).pending
    assert pending["n"] == 1 and pending["action"] == "click" and pending["method"] == "PostMessageWithWindowPos"
    for kw in ({}, {"method": "AnchoredTouch"}, {"dry_run": True}):
        code, said, _, made, _ = run(tmp_path, **kw)
        assert code == 2 and "pending" in said[-1] and made == []
    assert ip.main(["status", "--out", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["pending"]["n"] == 1
    note = "the settings page shows its Window tab, no dialog"
    assert ip.main(["resolve", "--out", str(tmp_path), "--note", note]) == 0
    assert events(tmp_path)[-1]["event"] == "resolve" and events(tmp_path)[-1]["note"] == note
    session = ip.Session(tmp_path)
    assert session.pending is None and session.inputs[0]["verdict"] == "中斷" and session.left() == ip.CAP - 1
    assert ip.main(["resolve", "--out", str(tmp_path), "--note", note]) == 2  # nothing pending any more
    assert run(tmp_path)[0] == 0


@pytest.mark.parametrize("verdict, changed", [("ok", True), ("沒有效果", False), ("違反條件", None)])
def test_resolve_records_what_the_screen_showed(tmp_path, verdict, changed):
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, ctl=Ctl(on_click=interrupt))
    assert ip.Session(tmp_path).pending["rect"] == list(Desk().look(HWND).rect)  # where the window must be
    assert ip.main(["resolve", "--out", str(tmp_path), "--note", "seen", "--verdict", verdict]) == 0
    session = ip.Session(tmp_path)
    assert session.inputs[0]["verdict"] == verdict and session.inputs[0].get("screen_changed") is changed
    assert ("PostMessageWithWindowPos" in session.violated) is (verdict == "違反條件")


def test_resolve_does_not_undo_a_window_that_did_not_come_back(tmp_path):
    desk = Desk()
    rect = desk.look(HWND).rect

    shots = []

    def cut_short_at_the_shot_after():
        shots.append(1)
        if len(shots) == 2:
            interrupt()
    ctl = Ctl(on_click=lambda: desk.set(HWND, rect=(300, 200, *rect[2:])), during=cut_short_at_the_shot_after)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, desk=desk, ctl=ctl)
    assert ip.main(["resolve", "--out", str(tmp_path), "--note", "seen", "--verdict", "ok"]) == 0
    assert ip.Session(tmp_path).inputs[0]["verdict"] == "違反條件"  # the window not back stays, whatever the word


# one writer at a time
def halt_from_elsewhere(out, reason="the user said stop"):
    """A halt another invocation wrote while this one ran, as `halt` does before it asks for the lock."""
    (out / ip.HALT_FILE).write_text(reason, encoding="utf-8")


def test_a_halt_written_while_an_input_gets_ready_is_honoured_and_kept(tmp_path):
    code, said, _, _, ctl = run(tmp_path, ctl=Ctl(during=lambda: halt_from_elsewhere(tmp_path)))
    assert code == 2 and "halted" in said[-1] and inputs(ctl) == []
    assert ip.Session(tmp_path).halted == "the user said stop" and ip.Session(tmp_path).left() == ip.CAP


def test_a_halt_written_after_the_input_went_out_is_never_cleared(tmp_path):
    run(tmp_path, ctl=Ctl(on_click=lambda: halt_from_elsewhere(tmp_path)))
    assert ip.Session(tmp_path).halted == "the user said stop"
    assert run(tmp_path)[0] == 2


def test_a_halt_written_after_the_last_read_of_the_state_still_stops_the_send(tmp_path, monkeypatch):
    take = ip.Session.take
    monkeypatch.setattr(ip.Session, "take", lambda self, *a: (take(self, *a), halt_from_elsewhere(tmp_path))[0])
    code, said, _, _, ctl = run(tmp_path)
    assert code == 2 and "halted" in said[-1] and inputs(ctl) == []
    assert ip.Session(tmp_path).left() == ip.CAP and ip.Session(tmp_path).pending is None


def lock_held(out) -> bool:
    try:
        with ip.SessionLock(out):
            return False
    except ip.Refused:
        return True


def test_an_input_while_another_invocation_holds_the_session_is_refused(tmp_path):
    with ip.SessionLock(tmp_path):
        code, said, _, made, _ = run(tmp_path)
    assert code == 2 and "another invocation" in said[-1] and made == []
    assert not lock_held(tmp_path) and run(tmp_path)[0] == 0


def test_halt_writes_under_the_lock(tmp_path, monkeypatch):
    held, save = [], ip.Session.save
    monkeypatch.setattr(ip.Session, "save", lambda self: held.append(lock_held(tmp_path)) or save(self))
    assert ip.main(["halt", "--out", str(tmp_path), "--reason", "a dialog"]) == 0
    assert held == [True] and not lock_held(tmp_path)


def test_halt_still_halts_when_the_lock_stays_held(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ip, "HALT_WAIT", 0.2)
    with ip.SessionLock(tmp_path):
        assert ip.main(["halt", "--out", str(tmp_path), "--reason", "a dialog"]) == 0
    assert ip.Session(tmp_path).halted == "a dialog" and "without the lock" in events(tmp_path)[-1]["lock"]


# the message's target is the game window itself
def test_a_window_of_the_game_s_own_would_take_the_message_so_nothing_is_sent(tmp_path):
    desk = Desk()
    ctl = Ctl(during=lambda: desk.game_popups.append(0x4242))  # a dialog of the game's, opened as the input gets ready
    code, said, _, _, ctl = run(tmp_path, desk=desk, ctl=ctl)
    assert code == 1 and said[-1].startswith("stop:") and "0x4242" in said[-1] and inputs(ctl) == []
    assert ip.Session(tmp_path).left() == ip.CAP and ip.Session(tmp_path).pending is None


# re-checked right before sending
@pytest.mark.parametrize("method, change, why", [
    ("AnchoredTouch", lambda d: d.others.append(((900, 500, 200, 200), 0x888)), "covers"),
    ("AnchoredTouch", lambda d: setattr(d, "origin", (40, 60)), "client area"),
    ("PostMessageWithWindowPos", lambda d: setattr(d, "origin", (40, 60)), "client area"),
    ("PostMessageWithWindowPos", lambda d: d.set(HWND, width=1600, height=900), "client area"),
])
def test_the_point_and_the_client_area_are_checked_again_right_before_sending(tmp_path, method, change, why):
    desk = Desk()
    code, said, _, _, ctl = run(tmp_path, desk=desk, ctl=Ctl(during=lambda: change(desk)), method=method)
    assert code == 1 and said[-1].startswith("stop:") and why in said[-1] and inputs(ctl) == []
    assert ip.Session(tmp_path).left() == ip.CAP and ip.Session(tmp_path).pending is None


def test_a_drag_checks_every_point_of_its_path_again_right_before_sending(tmp_path):
    pick(tmp_path)
    desk = Desk()
    ctl = Ctl(during=lambda: desk.others.append(((900, 580, 200, 40), 0x888)))  # over the path's middle only
    code, said, _, _, ctl = run(tmp_path, desk=desk, ctl=ctl, action="drag", method="AnchoredTouch",
                                points=POINTS["drag"])
    assert code == 1 and "covers" in said[-1] and inputs(ctl) == []


# the tool's own windows
def test_an_own_window_is_registered_before_it_is_made_and_closed_when_making_it_is_cut_short(monkeypatch):
    made, seen = [], []

    class Own:
        def __init__(self, rect, topmost, title):
            self.hwnd, self.closed = 0, False
            made.append(self)

        def start(self):
            seen.append(list(desk.own))
            interrupt()

        def close(self):
            self.closed = True

    monkeypatch.setattr(ip, "OwnWindow", Own)
    desk = ip.ProbeDesk()
    with pytest.raises(KeyboardInterrupt):
        desk.open_window((0, 0, 10, 10), topmost=True, focus=False)
    (own,) = made
    assert seen == [[own]] and own.closed and desk.own == []


@pytest.mark.skipif(sys.platform != "win32", reason="user32")
def test_an_own_window_closed_while_windows_makes_it_is_destroyed_once_it_exists():
    own = ip.OwnWindow((0, 0, 10, 10), True, "maalc test")  # not started: no window yet
    own.close()
    assert own.adopt(0x4242) is False and own.hwnd == 0


def test_a_save_outlasts_a_moment_another_process_holds_the_state_file(tmp_path, monkeypatch):
    real, fails = Path.replace, [PermissionError(13, "Access is denied")] * 2  # a virus scan of the file just written

    def replace(self, target):
        if fails:
            raise fails.pop()
        return real(self, target)
    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(ip.time, "sleep", lambda s: None)
    session = ip.Session(tmp_path)
    session.attempts = 5
    session.save()
    assert fails == [] and ip.Session(tmp_path).attempts == 5
