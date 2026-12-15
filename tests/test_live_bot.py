import json
import os
import shutil
import signal
import sys
import threading
from pathlib import Path

import pytest
from test_live_pc_shots import hold_lane

from live import bot, evidence, queue
from runner import protocol


def test_run_stamps_every_line_of_the_child_and_its_exit(tmp_path):
    log = tmp_path / "run.log"
    code = bot.stamped([sys.executable, "-c", "print('[maalc] hello'); print('x: 1, y: 2'); raise SystemExit(3)"], log,
                       clock=lambda: "12:00:00.000")
    lines = log.read_text(encoding="utf-8").splitlines()
    assert code == 3
    assert lines[0].startswith("12:00:00.000 [run] child pid ")
    assert lines[1:] == ["12:00:00.000 [maalc] hello", "12:00:00.000 x: 1, y: 2", "12:00:00.000 [run] exit 3"]


def test_run_ends_when_the_child_exits_though_a_process_it_started_holds_its_output(tmp_path, monkeypatch):
    # #663: MaaFramework's `adb kill-server` then `adb connect` start an adb server that inherits the tasker's stdout
    # and outlives it, so the output never reaches end of file; the run ends with the child, not with the output
    monkeypatch.setattr(bot, "DRAIN", 0.5, raising=False)
    log = tmp_path / "run.log"
    server = "import time; time.sleep(60)"
    child = ("import subprocess, sys; s = subprocess.Popen([sys.executable, '-c', %r], close_fds=False); "
             "print('server', s.pid, flush=True)" % server)
    child += "; sys.stdout.write('a\\rb\\r\\nlast, no newline')"
    result = {}
    run = threading.Thread(target=lambda: result.update(code=bot.stamped([sys.executable, "-c", child], log,
                                                                          clock=lambda: "12:00:00.000")), daemon=True)
    run.start()
    run.join(20)
    lines = log.read_text(encoding="utf-8").splitlines()
    held = [int(line.split()[-1]) for line in lines if " server " in line]
    try:
        assert not run.is_alive(), "stamped still waits on the output the left-over process holds"
        assert result["code"] == 0
        assert lines[2:] == ["12:00:00.000 a", "12:00:00.000 b", "12:00:00.000 last, no newline",
                             "12:00:00.000 [run] output still open 0.5 s after the child exited: a process it started holds it",
                             "12:00:00.000 [run] exit 0"]
    finally:
        for pid in held:
            os.kill(pid, signal.SIGTERM)
        run.join(20)


def test_prep_copies_config_and_state_and_sets_keys(tmp_path):
    src, dst = tmp_path / "main", tmp_path / "test"
    (src / "config").mkdir(parents=True)
    (src / "state").mkdir()
    (src / "config/settings.json").write_text(json.dumps({"run": {"runs": 5, "difficulty": "hard"}}))
    (src / "state/progress.json").write_text("{}")
    bot.main(["prep", "--install", str(dst), "--source", str(src), "--set", "run.runs=1", "--set", "run.difficulty=normal",
              "--set", "run.weekly_bonus_use=none"])
    s = json.loads((dst / "config/settings.json").read_text())
    assert s["run"] == {"runs": 1, "difficulty": "normal", "weekly_bonus_use": "none"}
    assert (dst / "state/progress.json").exists()
    assert json.loads((src / "config/settings.json").read_text())["run"]["runs"] == 5  # the source stays


@pytest.mark.parametrize("key, value", [
    # #813: the task options are the settings file's again, every section of them; #954: the queue this test plays
    ("run.runs", None), ("team_queue", ["t3", "t3", "t1"]), ("run.auto_download", False), ("luxcavation.exp.team", "t3"),
    ("luxcavation.thread.mode", "count"), ("charge_enkephalin.count", 3),
])
def test_prep_sets_the_task_options(tmp_path, key, value):
    src, dst = prep_source(tmp_path), tmp_path / "test"
    bot.main(["prep", "--install", str(dst), "--source", str(src), "--set", f"{key}={json.dumps(value)}"])
    node = json.loads((dst / "config/settings.json").read_text())
    for part in key.split("."):
        node = node[part]
    assert node == value


def prep_source(tmp_path):
    src = tmp_path / "main"
    (src / "config").mkdir(parents=True)
    teams = [{"id": "t1", "heal": "none"}, {"id": "t3", "heal": "none", "min_alive": 3}]
    (src / "config/settings.json").write_text(json.dumps({"teams": teams}))
    return src


def test_prep_copies_no_client_file(tmp_path):
    # config/maa_option.json was MXU's (v1.0.0); the runner sets save_on_error itself, and tools/install.py writes none
    src, dst = prep_source(tmp_path), tmp_path / "test"
    bot.main(["prep", "--install", str(dst), "--source", str(src)])
    assert sorted(p.name for p in (dst / "config").iterdir()) == ["settings.json"]


def test_prep_goes_on_when_the_source_has_no_state(tmp_path):
    # #763: the bot's first start turns the old rotation cursor into the team queue's head (#501) and removes state/
    src, dst = prep_source(tmp_path), tmp_path / "test"
    bot.main(["prep", "--install", str(dst), "--source", str(src), "--set", "teams.t3.heal=revive"])
    assert json.loads((dst / "config/settings.json").read_text())["teams"][1]["heal"] == "revive"
    assert not (dst / "state").exists()


def test_prep_sets_a_list_item_by_its_id(tmp_path):
    src, dst = prep_source(tmp_path), tmp_path / "test"
    bot.main(["prep", "--install", str(dst), "--source", str(src), "--set", "teams.t3.heal=revive", "--set", "teams.t3.min_alive=4"])
    s = json.loads((dst / "config/settings.json").read_text())
    assert s["teams"] == [{"id": "t1", "heal": "none"}, {"id": "t3", "heal": "revive", "min_alive": 4}]


@pytest.mark.parametrize("key, says", [("teams.t9.heal", "no item with id 't9'"), ("teams.t3", "names a list item")])
def test_prep_stops_on_a_key_it_cannot_set_before_the_install_is_touched(tmp_path, key, says):
    src, dst = prep_source(tmp_path), tmp_path / "test"
    with pytest.raises(SystemExit, match=says):
        bot.main(["prep", "--install", str(dst), "--source", str(src), "--set", "teams.t1.heal=revive", "--set", f"{key}=1"])
    assert not dst.exists()


def test_awake_holds_the_display_for_the_minutes():
    calls = []
    bot.awake(2, set_state=calls.append, sleep=calls.append)
    # SetThreadExecutionState: ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED, then ES_CONTINUOUS alone
    assert calls == [0x80000003, 120, 0x80000000]


REPO = Path(__file__).resolve().parent.parent

INTERFACE = """{
    "interface_version": 2,
    // a whole-line comment, as assets/interface.json has
    "task": [{"name": "Mirror", "entry": "MirrorEntry"}]
}"""


def test_plan_names_each_tasks_entry_node(tmp_path):
    # #813: a task's options are the settings file's, so nothing else goes with the post
    (tmp_path / "interface.json").write_text(INTERFACE, encoding="utf-8")
    assert bot.plan(tmp_path, ["Mirror", "Mirror"]) == [("Mirror", "MirrorEntry")] * 2


def test_plan_takes_every_task_of_the_repos_interface():
    tasks = json.loads((REPO / "agent/settings.schema.json").read_text(encoding="utf-8"))["$defs"]["task"]["enum"]
    assert bot.plan(REPO / "assets", tasks) == [(name, name) for name in tasks]


def test_run_stops_before_posting_any_task_on_a_task_the_interface_lacks(tmp_path):
    (tmp_path / "interface.json").write_text(INTERFACE, encoding="utf-8")
    log = tmp_path / "run.log"
    code = bot.main(["run", "--install", str(tmp_path), "--log", str(log), "--task", "Mirror,Nope"])
    lines = log.read_text(encoding="utf-8").splitlines()
    assert code != 0
    says = "[run] interface.json has no task Nope (tasks: Mirror): stopped before posting any task"
    assert any(line.endswith(says) for line in lines), lines
    assert not any("[run] start" in line for line in lines)  # no device, no task


def test_run_takes_no_option(tmp_path):
    # #813: the options are prep's, in the settings file
    with pytest.raises(SystemExit):
        bot.main(["run", "--install", str(tmp_path), "--log", str(tmp_path / "run.log"), "--option", "MirrorRuns=2"])


FAKE_RUNNER = """
import json, os, sys
from pathlib import Path
start = sys.stdin.readline()
Path(__file__).with_name("start.json").write_text(start, encoding="utf-8")
for e in [{"event": "ready", "pid": os.getpid()}, {"event": "task", "index": 0, "entry": "MirrorEntry", "state": "running"},
          {"event": "log", "t": "10:00:00.001", "source": "agent", "line": "[maalc] 開始"},
          {"event": "log", "t": "10:00:00.002", "source": "console", "line": "x: 960, y: 540, width: 1920, height: 1080"},
          {"event": "end", "result": "succeeded"}]:
    print(json.dumps({"v": 1, **e}), flush=True)
raise SystemExit({code})
"""


def fake_install(tmp_path, code=0):
    (tmp_path / "interface.json").write_text(INTERFACE, encoding="utf-8")
    (tmp_path / "runner").mkdir()
    (tmp_path / "runner/__main__.py").write_text(FAKE_RUNNER.replace("{code}", str(code)), encoding="utf-8")
    return tmp_path


def test_run_goes_through_the_installs_runner_with_each_tasks_entry_and_logs_its_lines(tmp_path):
    # #813: the options are the settings file's, so a task is its entry alone. run.log gets the runner's log lines
    # at their own time, and nothing for its other events
    root, log = fake_install(tmp_path), tmp_path / "run.log"
    code = bot.main(["run", "--install", str(root), "--log", str(log), "--task", "Mirror,Mirror", "--port", "16416"])
    assert code == 0
    start = json.loads((root / "runner/start.json").read_text(encoding="utf-8"))
    assert start == {"v": protocol.VERSION, "cmd": "start", "root": str(root.resolve()),
                     "device": {"address": "127.0.0.1:16416"}, "tasks": [{"entry": "MirrorEntry"}] * 2}
    assert protocol.command(json.dumps(start))["tasks"] == [{"entry": "MirrorEntry"}] * 2  # a start the runner takes
    lines = log.read_text(encoding="utf-8").splitlines()
    assert " [run] child pid " in lines[0]  # tools/live/preflight.py's BOT_START
    assert lines[1:3] == ["10:00:00.001 [maalc] 開始", "10:00:00.002 x: 960, y: 540, width: 1920, height: 1080"]
    assert lines[3].endswith(" [run] exit 0") and len(lines) == 4


@pytest.mark.parametrize("code", [1, 2])
def test_run_exits_with_the_runners_code_when_a_task_did_not_succeed(tmp_path, code):
    root, log = fake_install(tmp_path, code), tmp_path / "run.log"
    assert bot.main(["run", "--install", str(root), "--log", str(log), "--task", "Mirror"]) == code


def test_run_stops_before_any_child_when_the_install_has_no_runner(tmp_path):
    (tmp_path / "interface.json").write_text(INTERFACE, encoding="utf-8")
    log = tmp_path / "run.log"
    assert bot.main(["run", "--install", str(tmp_path), "--log", str(log), "--task", "Mirror"]) == 1
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[-1].endswith("has no runner/: assemble the install with tools/install.py")
    assert not any("child pid" in line for line in lines)


def test_run_reaches_the_real_runners_device_check_while_it_keeps_the_runners_stdin_open(tmp_path):
    # #829: stamped keeps the runner's stdin open until it exits (a stop may follow), and the real runner's `import maa`
    # waited for a line on it (runner/cli.py take_stdin). No device listens on port 1: the start ends at the device check
    (tmp_path / "interface.json").write_text(INTERFACE, encoding="utf-8")
    shutil.copytree(REPO / "runner", tmp_path / "runner", ignore=shutil.ignore_patterns("__pycache__"))
    log, result = tmp_path / "run.log", {}
    run = threading.Thread(target=lambda: result.update(code=bot.main(
        ["run", "--install", str(tmp_path), "--log", str(log), "--task", "Mirror", "--port", "1"])), daemon=True)
    run.start()
    run.join(60)
    lines = log.read_text(encoding="utf-8").splitlines()
    if run.is_alive():
        pid = int(lines[0].rsplit(" ", 1)[1])  # [run] child pid <pid>
        bot.kill_tree(pid)
        run.join(10)
        pytest.fail(f"the runner did not end in 60 s with its stdin open: {lines}")
    assert result == {"code": 1}, lines  # the start failed: no device
    assert any(" [run] error device_missing: no device at 127.0.0.1:1" in line for line in lines), lines
    assert lines[-1].endswith(" [run] exit 1")


# the PC window (#949): the real runner and MaaFramework on a fake desk of one game window and a fake inner controller
# of it (no real window is looked at or sent anything), a stand-in bot, and a bundle whose task taps once
PC_RUNNER = """
import importlib.util, json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("runner", here / "__init__.py", submodule_search_locations=[str(here)])
sys.modules["runner"] = package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
import numpy as np
from runner import cli, framework, pc

NOTES = here.parent / "pc.jsonl"

def note(**what):
    with NOTES.open("a", encoding="utf-8") as f:
        f.write(json.dumps(what) + "\\n")

class Desk:
    look_ = pc.Look(1280, 720, rect=(10, 10, 1296, 759))
    def find(self):
        return [(77, pc.CLASS, pc.TITLE)]
    def look(self, hwnd):
        return self.look_ if hwnd == 77 else None
    def resize_client(self, hwnd, w, h):
        note(resize=[hwnd, w, h])
        self.look_ = pc.Look(w, h, rect=(10, 10, w + 16, h + 39))
    def place(self, hwnd, rect):
        note(place=[hwnd, *rect])
    def input_ticks(self):  # the user has not touched the mouse or keyboard (#994)
        return pc.NO_INPUT
    def cursor_pos(self):  # nor moved the cursor (#1018)
        return 0, 0

class Job:
    def __init__(self, ok=True, value=None):
        self.succeeded, self.value = ok, value
    def wait(self):
        return self
    def get(self):
        return self.value

class Inner:
    # MaaFramework's Win32 controller with #943's methods: a screencap, and each input taken
    def set_screenshot_use_raw_size(self, on):
        pass
    def post_connection(self):
        return Job()
    def post_screencap(self):
        return Job(value=np.full((1080, 1920, 3), 90, np.uint8))
    def __getattr__(self, name):
        if not name.startswith("post_"):
            raise AttributeError(name)
        return lambda *args: note(input=name) or Job()

def make(hwnd, screencap, mouse, keyboard):
    note(made=[hwnd, mouse, keyboard])
    return Inner()

class Fake(framework.Framework):
    def pc_controller(self, hwnd, windows):
        from runner.pc_controller import PcController
        return PcController(hwnd, windows, inner=lambda h: pc.input_controller(h, make=make))

pc.Win32Windows = Desk
sys.exit(cli.main(framework=Fake))
"""
STAND_IN_BOT = """
import os, sys
from maa.agent.agent_server import AgentServer
print("[maalc] stand-in bot, layers " + os.environ.get("MAALC_RESOURCE_LAYERS", "none"), flush=True)
AgentServer.start_up(sys.argv[-1])
AgentServer.join()
AgentServer.shut_down()
"""


def pc_install(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "interface.json").write_text(
        '{"interface_version": 2, "task": [{"name": "Tap", "entry": "PcDryRun"}]}', encoding="utf-8")
    shutil.copytree(REPO / "runner", tmp_path / "runner", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "runner/__main__.py").write_text(PC_RUNNER, encoding="utf-8")
    (tmp_path / "agent").mkdir()
    (tmp_path / "agent/main.py").write_text(STAND_IN_BOT, encoding="utf-8")
    for layer, nodes in (("base", {"PcDryRun": {"action": "Click", "target": [600, 300, 80, 80]}}), ("pc", {})):
        (tmp_path / "resource" / layer / "pipeline").mkdir(parents=True)
        (tmp_path / "resource" / layer / "pipeline/dry.json").write_text(json.dumps(nodes), encoding="utf-8")
    return tmp_path


def test_a_pc_run_goes_through_the_runners_start_on_the_game_window_and_taps_it(tmp_path, monkeypatch):
    # acceptance 3 of #949, with #946's input: the offline dry run of `bot.py run --device pc`. The start names the PC
    # window and the run's client area; the runner finds the window, sets its size, connects the PC window controller
    # (#943's methods), loads base and the PC layer, starts the bot with both named, and the task's tap reaches the
    # window as a press, a release and inactive; its touch line lands in run.log, where evidence.py reads it (D7)
    hold_lane(tmp_path, monkeypatch, "pc-dry-run")
    root, log = pc_install(tmp_path / "install"), tmp_path / "run.log"
    code = bot.main(["run", "--device", "pc", "--pc-size", "1080", "--install", str(root), "--log", str(log),
                     "--task", "Tap"])
    lines = log.read_text(encoding="utf-8").splitlines()
    assert code == 0, lines
    text = "\n".join(lines)
    assert "[run] the game's client area 1280x720 -> 1920x1080 for the run" in text
    assert "[run] connected the LimbusCompany window 1920x1080" in text
    assert "[maalc] stand-in bot, layers base,pc" in text
    assert "[run] start PcDryRun" in text and "[run] end succeeded" in text
    notes = [json.loads(n) for n in (root / "pc.jsonl").read_text(encoding="utf-8").splitlines()]
    assert notes[0] == {"resize": [77, 1920, 1080]}
    # MaaWin32InputMethodEnum.PostMessageWithWindowPos (mouse) and PostMessage (keyboard)
    assert {"made": [77, 1 << 8, 1 << 2]} in notes
    inputs = [n["input"] for n in notes if "input" in n]
    assert inputs[:3] == ["post_touch_down", "post_touch_up", "post_inactive"], inputs
    assert notes[-1] == {"place": [77, 10, 10, 1296, 759]}  # the window put back as it was
    (tap,) = evidence.touches(evidence.read_log(log), 0, 86400)["events"]
    # the node's box is 600,300 80x80 in 1280x720: 900-1020, 450-570 in the window's 1920x1080
    assert tap["kind"] == "tap" and 900 <= tap["x"] <= 1020 and 450 <= tap["y"] <= 570, tap


def test_a_pc_run_without_the_emulator_lane_starts_no_runner(tmp_path, monkeypatch, capsys):
    # spec #922 D14: the PC window is the emulator lane's, as tools/live/pc_shots.py checks it
    monkeypatch.delenv(queue.TICKET_ENV, raising=False)
    root, log = pc_install(tmp_path / "install"), tmp_path / "run.log"
    assert bot.main(["run", "--device", "pc", "--install", str(root), "--log", str(log), "--task", "Tap"]) == 1
    assert "emulator lane" in capsys.readouterr().out
    assert not log.exists() and not (root / "pc.jsonl").exists()


def test_the_pc_size_needs_the_pc_window(tmp_path):
    with pytest.raises(SystemExit):
        bot.main(["run", "--pc-size", "1080", "--install", str(tmp_path), "--log", str(tmp_path / "run.log")])
    assert not (tmp_path / "run.log").exists()


def test_the_start_names_the_pc_game_language_only_when_it_is_not_english(tmp_path):
    # #1012: the start's device is the protocol's: pc_language left out is English, and the emulator's client is English
    assert bot.start_device("pc", 16384, "keep", "zh_cn") == {"kind": "pc", "pc_language": "zh_cn"}
    assert bot.start_device("pc", 16384, "1080", "en") == {"kind": "pc", "pc_size": "1080"}
    assert bot.start_device("emulator", 16416, "keep", "zh_cn") == {"address": "127.0.0.1:16416"}
    with pytest.raises(SystemExit):
        bot.main(["run", "--pc-language", "zh_cn", "--install", str(tmp_path), "--log", str(tmp_path / "run.log")])
    assert not (tmp_path / "run.log").exists()


def test_a_runner_that_cannot_stop_has_its_process_tree_ended():
    # the bot exited mid-run and MaaFramework does not stop (#812): the runner says so, its caller ends its tree
    killed = []
    events = bot.RunnerEvents(clock=lambda: "12:00:00.000", kill=killed.append)
    assert events('{"v": 1, "event": "ready", "pid": 4242}') is None
    assert events('{"v": 1, "event": "error", "kind": "agent_exit", "message": "the bot exited with code 3"}') is None
    assert events('{"v": 1, "event": "error", "kind": "stop_timeout", "message": "MaaFramework did not stop"}') == (
        "12:00:00.000", "[run] the runner cannot stop MaaFramework: its process tree 4242 ended")
    assert killed == [4242]
    assert events("Fatal Python error: not the protocol") == ("12:00:00.000", "Fatal Python error: not the protocol")
