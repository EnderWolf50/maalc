import re
from pathlib import Path
from types import SimpleNamespace

import cv2
import pytest
import numpy as np
from PIL import Image

from live import device as dv


class Job:
    def __init__(self, value=None):
        self.value = value

    def wait(self):
        return self

    def get(self):
        return self.value


class FakeCtl:
    """MaaFramework's controller: records the calls, screenshots are BGR like the real one's."""

    def __init__(self, frames=None):
        self.calls = []
        self.frames = list(frames or [])  # screenshots to hand out in turn, the last one repeating

    def post_screencap(self):
        if self.frames:
            return Job(self.frames.pop(0) if len(self.frames) > 1 else self.frames[0])
        img = np.zeros((720, 1280, 3), np.uint8)
        img[..., 0] = 255  # blue in BGR
        return Job(img)

    def post_click(self, x, y):
        self.calls.append(("click", x, y))
        return Job()

    def post_swipe(self, x1, y1, x2, y2, duration):
        self.calls.append(("swipe", x1, y1, x2, y2, duration))
        return Job()

    def post_click_key(self, key):
        self.calls.append(("key", key))
        return Job()

    def post_start_app(self, package):
        self.calls.append(("start", package))
        return Job()

    def post_stop_app(self, package):
        self.calls.append(("stop", package))
        return Job()


def test_pick_takes_the_device_on_the_port():
    devs = [SimpleNamespace(address="127.0.0.1:16416"), SimpleNamespace(address="127.0.0.1:16384")]
    assert dv.pick(devs, 16384).address == "127.0.0.1:16384"


def test_shot_saves_rgb(tmp_path):
    out = tmp_path / "s.png"
    dv.shot(FakeCtl(), out)
    assert Image.open(out).getpixel((0, 0)) == (0, 0, 255)


def test_tap_then_shot(tmp_path, monkeypatch):
    ctl = FakeCtl()
    monkeypatch.setattr(dv, "connect", lambda port: ctl)
    dv.main(["tap", "640", "360", "--wait", "0", "--shot", str(tmp_path / "after.png")])
    assert ctl.calls == [("click", 640, 360)] and (tmp_path / "after.png").exists()


def test_key_and_start(monkeypatch, tmp_path):
    ctl = FakeCtl()
    monkeypatch.setattr(dv, "connect", lambda port: ctl)
    dv.main(["key", "4"])
    dv.main(["start", "--shots", str(tmp_path), "--every", "0", "--count", "2"])
    assert ctl.calls == [("key", 4), ("start", dv.GAME)] and len(list(tmp_path.glob("boot-*.png"))) == 2


def test_press_holds_the_finger_in_place(monkeypatch):
    # #468: a long press, a swipe that does not move, held for --hold seconds.
    ctl = FakeCtl()
    monkeypatch.setattr(dv, "connect", lambda port: ctl)
    dv.main(["press", "640", "360", "--hold", "1.5"])
    assert ctl.calls == [("swipe", 640, 360, 640, 360, 1500)]


def test_wait_fire_needs_the_arm_line_first():
    lines = iter(["map: path a", "floor 2: pull x", "map: path b", "later"])
    assert dv.wait_fire(lines, re.compile("map: path"), re.compile("floor 2")) == "map: path b"


def test_commands_run_until_resume(tmp_path):
    ctl, cmd = FakeCtl(), tmp_path / "cmd.txt"
    cmd.write_text("tap 10 20\npress 30 40 0.8\npress 50 60\nkey 4\nshot map\nstart com.android.vending\nresume\n")
    dv.run_commands(ctl, cmd, tmp_path, deadline=float("inf"), poll=0)
    assert ctl.calls == [("click", 10, 20), ("swipe", 30, 40, 30, 40, 800), ("swipe", 50, 60, 50, 60, 1000), ("key", 4),
                         ("start", "com.android.vending")]
    assert [p.name.endswith("-map.png") for p in tmp_path.glob("*.png")] == [True]
    assert cmd.read_text() == ""


def test_freeze_suspends_the_bot_tree_and_resumes_it(tmp_path, monkeypatch):
    log = []
    procs = [SimpleNamespace(pid=n, suspend=lambda n=n: log.append(("suspend", n)), resume=lambda n=n: log.append(("resume", n)))
             for n in (1, 2)]
    ctl = FakeCtl()
    monkeypatch.setattr(dv, "connect", lambda port: ctl)
    monkeypatch.setattr(dv, "bot_tree", lambda pid: procs)
    monkeypatch.setattr(dv, "tail", lambda path: iter(["x", "[maalc] floor 1 packs, threshold 0: A (0)"]))
    (tmp_path / "cmd.txt").write_text("tap 1 1\n")  # left from an earlier freeze: cleared, not run
    dv.main(["freeze", "--log", "run.log", "--fire", "packs", "--pid", "9", "--cmd", str(tmp_path / "cmd.txt"), "--out", str(tmp_path),
             "--max", "0.1"])
    assert log == [("suspend", 1), ("suspend", 2), ("resume", 1), ("resume", 2)] and ctl.calls == []


def proc(pid, name, under=()):
    """A process of the bot's tree: its name and the pids under it; suspend and resume go to `log`."""
    p = SimpleNamespace(pid=pid, name=lambda: name, log=[])
    p.suspend, p.resume = (lambda what=what: p.log.append(what) for what in ("suspend", "resume"))
    p.children = lambda recursive: [SimpleNamespace(pid=n) for n in under]
    return p


def freeze_tree(tmp_path, monkeypatch, capsys, *procs):
    """A freeze over `procs`; returns what each was told, by pid, and what the freeze printed."""
    monkeypatch.setattr(dv, "connect", lambda port: FakeCtl())
    monkeypatch.setattr(dv, "bot_tree", lambda pid: list(procs))
    monkeypatch.setattr(dv, "tail", lambda path: iter(["packs"]))
    dv.main(["freeze", "--log", str(tmp_path / "run.log"), "--fire", "packs", "--pid", "9", "--max", "0.1"])
    return {p.pid: p.log for p in procs}, capsys.readouterr().out


def test_freeze_keeps_the_adb_server_and_what_runs_under_it_running(tmp_path, monkeypatch, capsys):
    # #687: the bot's tree holds the adb server; suspended with it, the freeze's own shot and tap would hang on it.
    told, out = freeze_tree(tmp_path, monkeypatch, capsys, proc(1, "python.exe"), proc(2, "adb.exe", under=[4]),
                            proc(3, "ADB"), proc(4, "conhost.exe"), proc(5, "ping.exe"))
    assert told == {1: ["suspend", "resume"], 2: [], 3: [], 4: [], 5: ["suspend", "resume"]}
    assert "['1:python.exe', '5:ping.exe']" in out and "kept running" in out and "['2:adb.exe', '3:ADB', '4:conhost.exe']" in out


def test_freeze_without_an_adb_process_suspends_them_all(tmp_path, monkeypatch, capsys):
    told, out = freeze_tree(tmp_path, monkeypatch, capsys, proc(1, "python.exe"), proc(2, "adbfake.exe"), proc(3, "adbd"))
    assert set(map(tuple, told.values())) == {("suspend", "resume")}
    assert [line for line in out.splitlines() if line.startswith("kept running")][0].endswith(" []")


def test_is_adb_names_the_adb_binary_only():
    assert [dv.is_adb(proc(1, n)) for n in ("adb.exe", "ADB.exe", "adb", "adbd", "python.exe")] == [True, True, True, False, False]


def test_a_process_that_ended_is_not_adb_and_has_no_name():
    def gone():
        raise ProcessLookupError("ended")

    p = SimpleNamespace(pid=1, name=gone)
    assert not dv.is_adb(p) and dv.proc_name(p) == "?"


def test_freeze_resumes_the_rest_when_one_process_ended(tmp_path, monkeypatch):
    log = []

    def gone():
        raise ProcessLookupError("ended")

    procs = [SimpleNamespace(pid=1, suspend=lambda: log.append("suspend 1"), resume=lambda: log.append("resume 1")),
             SimpleNamespace(pid=2, suspend=gone, resume=gone)]
    monkeypatch.setattr(dv, "connect", lambda port: FakeCtl())
    monkeypatch.setattr(dv, "bot_tree", lambda pid: procs)
    monkeypatch.setattr(dv, "tail", lambda path: iter(["packs"]))
    dv.main(["freeze", "--log", str(tmp_path / "run.log"), "--fire", "packs", "--pid", "9", "--max", "0.1"])
    assert log == ["suspend 1", "resume 1"]


def test_restart_stops_the_game_and_starts_it_as_the_pipelines_l3_does(monkeypatch, tmp_path):
    # The daily task restarts the game before the bot (2026-11-07). RecoverL3 stops the app, waits its post_delay, and
    # RecoverStartApp starts it; the screenshot comes --wait seconds after the start.
    from test_pipeline import load_nodes

    ctl, slept = FakeCtl(), []
    monkeypatch.setattr(dv, "connect", lambda port: ctl)
    monkeypatch.setattr(dv.time, "sleep", slept.append)
    dv.main(["restart", "--wait", "20", "--shot", str(tmp_path / "boot.png")])
    assert ctl.calls == [("stop", dv.GAME), ("start", dv.GAME)]
    assert slept == [load_nodes()["RecoverL3"]["post_delay"] / 1000, 20] and (tmp_path / "boot.png").exists()


def test_restart_takes_another_package_and_no_shot_without_one(monkeypatch):
    ctl, slept = FakeCtl(), []
    monkeypatch.setattr(dv, "connect", lambda port: ctl)
    monkeypatch.setattr(dv.time, "sleep", slept.append)
    dv.main(["restart", "com.android.vending"])
    assert ctl.calls == [("stop", "com.android.vending"), ("start", "com.android.vending")] and len(slept) == 1


SCREENS = Path(__file__).resolve().parent / "screens"


def screen(name):
    return cv2.imread(str(SCREENS / name))  # BGR, as MaaFramework hands it out


def plan_run(tmp_path, monkeypatch, frames, line="plan 5", deadline=float("inf")):
    """run_commands on one `plan` line; the pause between shots is 0, so the frames follow at once."""
    ctl, cmd = FakeCtl(frames), tmp_path / "cmd.txt"
    cmd.write_text(f"{line}\nresume\n")
    monkeypatch.setattr(dv, "PLAN_EVERY", 0)
    dv.run_commands(ctl, cmd, tmp_path, deadline=deadline, poll=0)
    return ctl, sorted(p.name for p in tmp_path.glob("*.png"))


def test_plan_stops_at_the_planning_phase(tmp_path, monkeypatch, capsys):
    # The game plays on while the bot is frozen: two shots of something else, then the Win Rate label is up.
    frames = [screen("EnterDialog.png"), screen("EnterDialog.png"), screen("BattleTurn.png")]
    ctl, shots = plan_run(tmp_path, monkeypatch, frames)
    out = capsys.readouterr().out
    assert [n.split("-", 1)[1] for n in shots] == ["plan-00.png", "plan-01.png", "plan-02.png"]
    assert f"PLANNING {tmp_path / shots[-1]}" in out and "timeout" not in out


def test_plan_stops_at_an_ego_card(tmp_path, monkeypatch, capsys):
    ctl, shots = plan_run(tmp_path, monkeypatch, [screen("BattleEgoCard.png")])
    assert len(shots) == 1 and f"CARD {tmp_path / shots[0]}" in capsys.readouterr().out


def test_plan_times_out_on_a_screen_that_is_neither(tmp_path, monkeypatch, capsys):
    clock = iter(range(1000))
    monkeypatch.setattr(dv.time, "time", lambda: next(clock))
    ctl, shots = plan_run(tmp_path, monkeypatch, [screen("EnterDialog.png")], line="plan 5")
    out = capsys.readouterr().out
    assert shots and "PLAN timeout after 5 s" in out and "PLANNING" not in out and "CARD" not in out


def test_plan_without_a_time_waits_120_s(tmp_path, monkeypatch, capsys):
    clock = iter(range(0, 10000, 30))  # each look at the clock is 30 s later
    monkeypatch.setattr(dv.time, "time", lambda: next(clock))
    plan_run(tmp_path, monkeypatch, [screen("EnterDialog.png")], line="plan")
    assert "PLAN timeout after 120 s" in capsys.readouterr().out


def test_plan_ends_with_the_freeze_when_max_runs_out_first(tmp_path, monkeypatch, capsys):
    # plan 100 in a freeze with 3 s left: the freeze resumes the bot then, so plan stops there and says which limit hit.
    clock = iter(range(1000))
    monkeypatch.setattr(dv.time, "time", lambda: next(clock))
    plan_run(tmp_path, monkeypatch, [screen("EnterDialog.png")], line="plan 100", deadline=3)
    out = capsys.readouterr().out
    assert "PLAN cut by the freeze's --max" in out and "timeout" not in out


def test_lines_after_a_cut_plan_do_not_run(tmp_path, monkeypatch):
    # The freeze is over when plan is cut by --max: a tap written after it would hit a bot that has resumed.
    clock = iter(range(1000))
    monkeypatch.setattr(dv.time, "time", lambda: next(clock))
    ctl, cmd = FakeCtl([screen("EnterDialog.png")]), tmp_path / "cmd.txt"
    cmd.write_text("plan 100\ntap 10 20\n")
    monkeypatch.setattr(dv, "PLAN_EVERY", 0)
    dv.run_commands(ctl, cmd, tmp_path, deadline=3, poll=0)
    assert ctl.calls == []


def test_plan_does_not_sleep_past_its_end(tmp_path, monkeypatch):
    slept = []
    clock = iter(range(1000))
    monkeypatch.setattr(dv.time, "time", lambda: next(clock))
    monkeypatch.setattr(dv.time, "sleep", slept.append)
    monkeypatch.setattr(dv, "PLAN_EVERY", 3)
    dv.plan(FakeCtl([screen("EnterDialog.png")]), tmp_path, 4, float("inf"))
    assert slept and all(s <= 3 for s in slept) and slept[-1] < 3


def test_commands_after_plan_run_once_it_ends(tmp_path, monkeypatch):
    ctl, cmd = FakeCtl([screen("BattleTurn.png")]), tmp_path / "cmd.txt"
    cmd.write_text("plan 5\ntap 10 20\nresume\n")
    monkeypatch.setattr(dv, "PLAN_EVERY", 0)
    dv.run_commands(ctl, cmd, tmp_path, deadline=float("inf"), poll=0)
    assert ctl.calls == [("click", 10, 20)]


# the PC window (#949): a fake desk (test_pc's) and the PC window controller on a fake inner controller; no real window
# is looked at or sent anything
class PcCtl:
    """MaaFramework's custom controller over runner/pc.py's Controller, as runner/pc_controller.py makes it: post_*
    answer through its callbacks, a click and a swipe as touches and a key as down and up, as MaaFramework splits them
    for a custom controller (tests/test_pc_controller.py sees it do so). The inner controller is made with a run's
    methods (runner/pc.py input_controller); `said` the touch lines."""

    def __init__(self, hwnd, windows):
        from test_live_pc_shots import FakeCtl as Inner

        from runner import pc

        self.inner_ctl, self.said = Inner(), []
        self.pc = pc.Controller(hwnd, windows, inner=lambda h: pc.input_controller(h, make=lambda *a: self.inner_ctl),
                                sleep=lambda s: None, say=self.said.append)

    @property
    def problem(self):
        return self.pc.problem

    @staticmethod
    def job(ok):
        return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=ok))

    def post_connection(self):
        return self.job(self.pc.connect())

    def post_screencap(self):
        return Job(self.pc.screencap())

    def post_click(self, x, y):
        return self.job(self.pc.touch_down(0, x, y, 1) and self.pc.touch_up(0))

    def post_swipe(self, x1, y1, x2, y2, ms):
        return self.job(self.pc.touch_down(0, x1, y1, 1) and self.pc.touch_move(0, x2, y2, 1) and self.pc.touch_up(0))

    def post_click_key(self, key):
        return self.job(self.pc.key_down(key) and self.pc.key_up(key))


def pc_desk(**state):
    from test_live_pc_shots import PcDesk
    from test_pc import game

    return PcDesk(game(**state))


def test_a_pc_command_without_the_emulator_lane_touches_no_window(tmp_path, monkeypatch, capsys):
    # spec #922 D14: the PC window is the emulator lane's, as tools/live/pc_shots.py checks it
    from live import queue

    monkeypatch.delenv(queue.TICKET_ENV, raising=False)
    monkeypatch.setattr(dv, "connect_pc", lambda: pytest.fail("a window was looked at"))
    with pytest.raises(SystemExit):
        dv.main(["--device", "pc", "shot", str(tmp_path / "s.png")])
    assert "emulator lane" in capsys.readouterr().out


@pytest.mark.parametrize("argv, why", [
    (["start"], "#948"), (["restart"], "#948"), (["update"], "Steam updates the PC client"),
    (["freeze", "--log", "run.log", "--fire", "x", "--pid", "9"], "would wait until the bot ended"),
])
def test_a_command_the_pc_window_cannot_take_yet_is_refused_with_why(tmp_path, monkeypatch, capsys, argv, why):
    # starting the game is #948's, and a freeze would wait behind the bot's ticket, which holds the lane
    from test_live_pc_shots import hold_lane

    hold_lane(tmp_path, monkeypatch)
    monkeypatch.setattr(dv, "connect_pc", lambda: pytest.fail("a window was looked at"))
    with pytest.raises(SystemExit):
        dv.main(["--device", "pc", *argv])
    assert re.search(f"refused: .*{why}", capsys.readouterr().out)


def test_a_pc_shot_goes_through_the_pc_window_controller(tmp_path, monkeypatch):
    from test_live_pc_shots import hold_lane

    hold_lane(tmp_path, monkeypatch)
    made = []
    monkeypatch.setattr(dv, "connect_pc", lambda takes_input=False: takes_input is False and (
        made.append(dv.connect_pc_on(pc_desk(), PcCtl)) or made[0]))
    dv.main(["--device", "pc", "shot", str(tmp_path / "s.png")])  # a shot only reads the window: no input unit
    assert Image.open(tmp_path / "s.png").size == (1920, 1080)  # the fake inner's frame; MaaFramework scales a real one
    assert [c[0] for c in made[0].inner_ctl.calls] == ["raw", "connection", "screencap"]


def pc_input(tmp_path, monkeypatch, argv, desk=None):
    """device.py's command argv on the PC window, under the lane: the PC window controller made of it."""
    from test_live_pc_shots import hold_lane

    hold_lane(tmp_path, monkeypatch)
    made = []
    monkeypatch.setattr(dv, "connect_pc", lambda takes_input=False: made.append(
        (takes_input, dv.connect_pc_on(desk or pc_desk(), PcCtl))) or made[0][1])
    dv.main(["--device", "pc", *argv])
    assert made[0][0] is True  # the command sends input: the controller has #943's methods
    return made[0][1]


def test_a_pc_tap_goes_through_the_pc_window_controller_and_the_window_goes_back(tmp_path, monkeypatch):
    # #946: a press, a release, then inactive, at the window's own pixels; the touch printed for the evidence (D7)
    ctl = pc_input(tmp_path, monkeypatch, ["tap", "960", "540"])
    assert ctl.inner_ctl.calls[0] == ("raw", True)
    assert ctl.inner_ctl.calls[2:] == [("post_touch_down", 960, 540, 0, 1), ("post_touch_up", 0), ("inactive",)]
    assert ctl.said == ["x: 960, y: 540, width: 1920, height: 1080"] and ctl.problem is None


def test_a_pc_press_holds_the_point_and_the_window_goes_back_after_it(tmp_path, monkeypatch):
    press = pc_input(tmp_path, monkeypatch, ["press", "100", "200", "--hold", "0"])
    assert [c[0] for c in press.inner_ctl.calls[2:]] == ["post_touch_down", "post_touch_move", "post_touch_up", "inactive"]


def test_the_back_key_on_the_pc_window_is_esc(tmp_path, monkeypatch):
    key = pc_input(tmp_path, monkeypatch, ["key", "4"])
    assert key.inner_ctl.calls[2:] == [("post_key_down", 27), ("post_key_up", 27)]


def test_a_key_the_pc_window_has_no_key_for_is_refused_before_any_window_is_looked_at(tmp_path, monkeypatch, capsys):
    # the PC window controller sends only back (4, as Esc); another code would go out as nothing and exit 0
    from test_live_pc_shots import hold_lane

    hold_lane(tmp_path, monkeypatch)
    monkeypatch.setattr(dv, "connect_pc", lambda takes_input=False: pytest.fail("a window was looked at"))
    with pytest.raises(SystemExit) as stop:
        dv.main(["--device", "pc", "key", "66"])
    assert stop.value.code not in (0, None)
    assert "refused" in (out := capsys.readouterr().out) and "66" in out and "Esc" in out


def test_a_pc_tap_whose_window_did_not_come_back_is_a_stop_with_why(tmp_path, monkeypatch):
    from test_live_pc_shots import Job as Done

    desk = pc_desk()

    def moved(*args):
        desk.set(0x1234, rect=(300, 200, 1936, 1119))
        return Done()
    real = PcCtl.__init__

    def init(self, hwnd, windows):
        real(self, hwnd, windows)
        self.inner_ctl.post_touch_down = moved
    monkeypatch.setattr(PcCtl, "__init__", init)
    with pytest.raises(SystemExit, match="stop: the game's window did not come back after an input"):
        pc_input(tmp_path, monkeypatch, ["tap", "960", "540"], desk)


def test_a_minimized_pc_window_is_not_connected_to(monkeypatch):
    with pytest.raises(SystemExit, match="minimized"):
        dv.connect_pc_on(pc_desk(minimized=True), PcCtl)


def test_a_pc_window_minimized_after_the_connect_gets_no_screencap_and_no_shot_is_saved(tmp_path):
    desk = pc_desk()
    ctl = dv.connect_pc_on(desk, PcCtl)
    desk.set(0x1234, minimized=True)
    with pytest.raises(SystemExit, match="minimized"):
        dv.shot(ctl, tmp_path / "s.png")
    assert not (tmp_path / "s.png").exists() and ("screencap",) not in ctl.inner_ctl.calls


@pytest.mark.parametrize("frame", [None, np.zeros((720, 1280, 3), np.uint8)])
def test_a_pc_screencap_with_no_image_or_a_black_one_saves_no_shot(tmp_path, frame):
    ctl = SimpleNamespace(problem=None, post_screencap=lambda: Job(frame))
    with pytest.raises(SystemExit, match="no image or a black one"):
        dv.shot(ctl, tmp_path / "s.png")
    assert not (tmp_path / "s.png").exists()


# `update`: the Play Store page and the package manager behind `adb shell`, as the live update of 2026-12-14 showed them
OLD, NEW = ("1.120.1", "2026-12-03 12:24:34"), ("1.121.0", "2026-12-14 11:03:43")
UPDATE, UNINSTALL = ("更新", "[404,588][452,623]"), ("解除安裝", "[786,588][882,623]")
PLAY = ("開始玩", "[404,588][452,623]")
LOADING = (("43%", "[300,600][340,620]"), ("取消", "[786,588][882,623]"))
CANT_INSTALL = (("無法安裝「Limbus Company」", "[641,430][1035,474]"), ("暫時不要", "[780,850][892,900]"),
                ("我知道了", "[1165,640][1275,690]"))


def page(*nodes):
    return "<hierarchy>" + "".join(f'<node text="{t}" content-desc="" bounds="{b}"/>' for t, b in nodes) + "</hierarchy>"


class PlayStore:
    """`adb shell` on the emulator: each `dumpsys package` is the next look, (version, page) of `looks`; the first is
    the look before the Play Store opens. A page of None is a dump that fails."""

    def __init__(self, *looks):
        self.looks, self.i, self.cmds = looks, -1, []

    def __call__(self, cmd):
        self.cmds.append(cmd)
        if cmd.startswith("dumpsys package"):
            self.i = min(self.i + 1, len(self.looks) - 1)
            (version, when), _ = self.looks[self.i]
            return f"Packages:\n    versionName={version}\n    lastUpdateTime={when}\n" if when else "Unable to find package"
        shown = self.looks[self.i][1]
        if cmd.startswith("uiautomator dump"):
            return "ERROR: could not get idle state." if shown is None else f"UI hierchary dumped to: {dv.UI_DUMP}"
        if cmd.startswith("cat "):
            return shown
        return ""

    def taps(self):
        return [c for c in self.cmds if c.startswith("input tap")]


def run_update(store, timeout=1200):
    said, now = [], [0.0]
    rc = dv.update(store, dv.GAME, timeout, say=said.append, sleep=lambda s: now.__setitem__(0, now[0] + s),
                   clock=lambda: now[0])
    return rc, said


def test_update_taps_update_and_waits_for_the_new_version():
    store = PlayStore((OLD, None), (OLD, page(UPDATE, UNINSTALL)), (OLD, page(*LOADING)), (NEW, page(PLAY, UNINSTALL)))
    rc, said = run_update(store)
    assert rc == 0 and said[-1] == "updated 1.120.1 -> 1.121.0"
    assert store.cmds[1] == f"am start -a android.intent.action.VIEW -d market://details?id={dv.GAME} com.android.vending"
    assert store.taps() == ["input tap 428 605"]  # Update, never Uninstall
    assert store.cmds[-1] == "input keyevent 3"


def test_a_cant_install_dialog_is_dismissed_and_update_tapped_again():
    # live 2026-12-14: the first tap got Can't install over the Play Pass offer; Got it, No thanks, then Update worked
    store = PlayStore((OLD, None), (OLD, page(UPDATE, UNINSTALL)), (OLD, page(UPDATE, UNINSTALL, *CANT_INSTALL)),
                      (OLD, page(UPDATE, UNINSTALL, CANT_INSTALL[1])), (OLD, page(UPDATE, UNINSTALL)),
                      (OLD, page(*LOADING)), (NEW, page(PLAY, UNINSTALL)))
    rc, said = run_update(store)
    assert rc == 0 and said[-1] == "updated 1.120.1 -> 1.121.0"
    assert store.taps() == ["input tap 428 605", "input tap 1220 665", "input tap 836 875", "input tap 428 605"]


def test_update_stops_after_the_play_store_failed_every_try():
    store = PlayStore((OLD, None), *[(OLD, p) for _ in range(dv.UPDATE_TRIES)
                                     for p in (page(UPDATE, UNINSTALL), page(UPDATE, UNINSTALL, *CANT_INSTALL))])
    rc, said = run_update(store)
    assert rc == 1 and said[-1] == f"stop: the Play Store failed to install {dv.GAME} {dv.UPDATE_TRIES} times"
    assert store.taps().count("input tap 428 605") == dv.UPDATE_TRIES
    assert store.cmds[-1] == "input keyevent 3"  # the Play Store left


def test_retaps_of_an_update_that_did_nothing_do_not_use_up_the_cant_install_tries():
    store = PlayStore((OLD, None), *[(OLD, page(UPDATE, UNINSTALL))] * 14, (OLD, page(UPDATE, UNINSTALL, *CANT_INSTALL)),
                      (OLD, page(UPDATE, UNINSTALL)), (NEW, page(PLAY, UNINSTALL)))
    rc, said = run_update(store)
    assert rc == 0 and said[-1] == "updated 1.120.1 -> 1.121.0"


def test_a_state_it_cannot_read_is_no_update():
    # a failed shell job hands back "" (shell_of), which reads as no lastUpdateTime
    store = PlayStore((OLD, None), ((None, None), page(*LOADING)), (OLD, page(*LOADING)))
    rc, said = run_update(store, timeout=30)
    assert rc == 1 and not any(line.startswith("updated") for line in said)


def test_an_ok_button_is_never_tapped():
    store = PlayStore((OLD, None), (OLD, page(("OK", "[100,100][200,200]"), UPDATE, UNINSTALL)), (NEW, page(PLAY)))
    rc, _ = run_update(store)
    assert rc == 0 and store.taps() == ["input tap 428 605"]


def test_a_failed_shell_job_hands_back_nothing():
    class Done:
        def __init__(self, ok, out):
            self.succeeded, self.out = ok, out

        def wait(self):
            return self

        def get(self):
            return self.out

    ctl = SimpleNamespace(post_shell=lambda cmd: Done(cmd == "good", "<xml/>"))
    shell = dv.shell_of(ctl)
    assert shell("good") == "<xml/>" and shell("bad") == ""


def test_an_up_to_date_game_is_left_alone():
    store = PlayStore((OLD, None), (OLD, None), (OLD, page(PLAY, UNINSTALL)))
    rc, said = run_update(store)
    assert rc == 0 and said == ["up to date: 1.120.1"] and store.taps() == []


def test_update_tapped_again_when_the_button_stays_with_nothing_loading():
    store = PlayStore((OLD, None), *[(OLD, page(UPDATE, UNINSTALL))] * 8, (NEW, page(PLAY, UNINSTALL)))
    rc, _ = run_update(store)
    assert rc == 0 and store.taps() == ["input tap 428 605"] * 2  # at 5 s, and at 35 s (UPDATE_RETAP)


def test_no_new_version_in_time_is_a_stop():
    store = PlayStore((OLD, None), (OLD, page(UPDATE, UNINSTALL)), (OLD, page(*LOADING)))
    rc, said = run_update(store, timeout=60)
    assert rc == 1 and said[-1] == f"stop: no new version of {dv.GAME} in 60 s"
    assert store.cmds[-1] == "input keyevent 3"


def test_a_game_not_installed_is_a_stop_before_the_play_store_opens():
    store = PlayStore(((None, None), None))
    rc, said = run_update(store)
    assert rc == 1 and said == [f"stop: {dv.GAME} is not installed"] and len(store.cmds) == 1
