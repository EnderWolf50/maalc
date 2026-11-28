"""tools/live/pc_input_probe.py offline (#943): a fake desk of windows (test_live_pc_shots' PcDesk, with the window above
the game, the window at a screen point and the tool's own windows) and a fake MaaFramework Win32 controller that notes
every call; no real window is looked at, opened or sent anything."""
import json

import numpy as np
import pytest
from test_live_pc_shots import FakeCtl, Job, PcDesk, frame
from test_pc import HWND, game

from live import pc_input_probe as ip
from live import queue
from runner import pc

ORIGIN = (8, 31)  # the client area's top-left on the screen: the window rect (0, 0) plus its frame


class Desk(PcDesk):
    """The windows of the screen: the game (client 1920x1080 at ORIGIN), `others` covering parts of it (rect, hwnd),
    and the tool's own windows, opened above them all; `focus_ok` whether an own window gets the focus."""

    def __init__(self, *windows, focus_ok=True, others=(), **kw):
        super().__init__(*(windows or (game(),)), **kw)
        self.focus_ok, self.others, self.above = focus_ok, list(others), 0
        self.mine, self.opened, self.closed = {}, [], []

    def probe_state(self, hwnd):
        s = self.state(hwnd)
        return None if s is None else ip.State(s.foreground, s.cursor, s.rect, s.style, s.exstyle, self.above)

    def client_origin(self, hwnd):
        return ORIGIN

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

    def __init__(self, frames=None, on_click=None, on_inactive=None):
        super().__init__(frames or [frame(100), frame(200)])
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


# the cap
class Refusing(Ctl):
    """A controller whose click the game's window did not take."""

    def post_click(self, x, y):
        self.calls.append(("post_click", x, y))
        return Job(succeeded=False)


def test_the_24th_input_of_a_session_is_refused_before_anything_is_sent(tmp_path):
    # The plan's worst case: the first two methods' clicks all go out and none lands, so neither is chosen and the
    # third gets its 6; Esc twice, PostMessage's leaving the screen as it was; the chosen method's 3 drags.
    clicks = [("click", m, c) for m in ip.METHODS for c in "ABCABC"]
    plan = clicks + [("esc", "post", "A"), ("esc", "send", "A")] + [("drag", "AnchoredTouch", "A")] * 3
    assert len(plan) == ip.CAP == 23
    for action, what, condition in plan:
        kw = {"keyboard": what, "method": None} if action == "esc" else {"method": what}
        ctl = Refusing() if what in ip.WINDOW_POS else Ctl([frame(100)]) if action == "esc" else Ctl()
        code, said, *_ = run(tmp_path, ctl=ctl, action=action, condition=condition, points=POINTS[action], **kw)
        assert code != 2, said
    assert ip.Session(tmp_path).left() == 0
    code, said, evs, made, ctl = run(tmp_path, method="AnchoredTouch")
    assert code == 2 and "input 24 is refused" in said[-1]
    assert made == [] and ctl.calls == []  # nothing made, nothing sent
    assert evs[-1]["event"] == "refused" and evs[-1]["action"] == "click" and evs[-1]["left"] == 0


def test_an_input_is_counted_before_it_is_sent(tmp_path):
    seen = []
    run(tmp_path, ctl=Ctl(on_click=lambda: seen.append(ip.Session(tmp_path).left())))
    assert seen == [ip.CAP - 1]


def test_a_dry_run_sends_nothing_uses_none_of_the_cap_and_still_records(tmp_path):
    code, said, evs, made, ctl = run(tmp_path, dry_run=True)
    assert code == 0 and inputs(ctl) == []
    assert made == [(HWND, pc.BACKGROUND, pc.NULL, pc.NULL)]  # the controller has no input unit
    assert ip.Session(tmp_path).left() == ip.CAP
    event = evs[-1]
    assert event["dry_run"] and event["n"] is None and event["verdict"] == "ok"
    assert all((tmp_path / f).exists() for f in event["shots"])
    assert ("sleep", ip.BACK_AFTER) not in ctl.calls


SAME = [frame(100)]  # a screen the input left as it was
TURNED = [frame(100), frame(200)]  # a screen the input changed


@pytest.mark.parametrize("plan, refused", [
    ([("click", "AnchoredTouch", c, TURNED) for c in "ABCAB"] + [("click", "AnchoredTouch", "A", TURNED)],
     "2 clicks under condition A"),
    ([("click", "PostMessageWithWindowPos", c, TURNED) for c in "ABCABC"]
     + [("click", "AnchoredTouch", "A", TURNED)], "passed its 6 clicks"),
    ([("click", "PostMessageWithWindowPos", c, TURNED) for c in "ABCABC"]
     + [("drag", "AnchoredTouch", "A", TURNED)], "passed its 6 clicks"),
    ([("esc", "send", "A", SAME)], "only after Esc with PostMessage"),
    ([("esc", "post", "A", TURNED), ("esc", "send", "A", SAME)], "only after Esc with PostMessage"),
    ([("esc", "post", "A", SAME), ("esc", "post", "A", SAME)], "went out once already"),
    ([("drag", "AnchoredTouch", "A", TURNED)] * 4, "3 drags"),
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
    assert run(tmp_path, ctl=Ctl(SAME), action="esc", method=None, points=())[0] == 0
    assert run(tmp_path, ctl=Ctl(SAME), action="esc", method=None, points=(), keyboard="send")[0] == 0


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
    assert code == 0 and made == [(HWND, pc.BACKGROUND, pc.NULL, ip.KEYBOARDS["post"][1])]
    assert inputs(ctl) == [("post_click_key", 27)] and evs[-1]["method"] == "PostMessage"
    code, _, evs, made, ctl = run(tmp_path, action="esc", method=None, points=(), keyboard="send")
    assert code == 0 and made[0][3] == ip.KEYBOARDS["send"][1] and evs[-1]["method"] == "SendMessage"


def test_a_drag_is_short_and_scaled_to_the_client_area(tmp_path):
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
