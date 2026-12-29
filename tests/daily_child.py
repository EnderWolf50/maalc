"""What the daily tasks' MaaFramework tests share (#364-#373): each runs the real task on the repo's resource bundle, in
MaaFramework 5.14.3 and its OCR, on a small model of the game (a screenshot per screen, the taps and keys that move
between them). The pytest process holds MaaFramework in AgentServer mode, so the task runs in a child process: the
test file run as a script (run_child), whose child() uses load, game_class and bind.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
import types
from pathlib import Path

import numpy as np
from agent_patch import rebind

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))  # run as a script: as pytest's pythonpath has it

GAME = "com.ProjectMoon.LimbusCompany"
# The four options every task reads at their defaults, as the options line at a task's start shows them (task_options.line).
GLOBAL_DEFAULTS = "webhook_url (not set), auto_accept_terms=true, auto_download=true, keep_dismissed_screens=true"


def interface():
    """assets/interface.json, read without its whole-line // comments (json.load fails on them)."""
    lines = (ROOT / "assets" / "interface.json").read_text(encoding="utf-8").splitlines()
    return json.loads("\n".join(ln for ln in lines if not ln.strip().startswith("//")))


def inside(box, x, y):
    return box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]


def screen(png):
    """tests/screens/png as MaaFramework's BGR frame."""
    from PIL import Image

    return np.ascontiguousarray(np.array(Image.open(ROOT / "tests" / "screens" / png).convert("RGB"))[:, :, ::-1])


def live_frame(image):
    """The next frame of a live main window: a patch of image brighter, clear of the rois the nodes that hit on the main
    window read (maatools.config.mts: the tab bar, the banner's caption, the resource panel). The game's banners
    keep moving (spec 06), so a model's main window that takes a tap late or never shows this every other screenshot; a
    main window that stays one picture through two taps is a frozen game to the bot (#440)."""
    image = image.copy()
    image[100:300, 100:500] = np.minimum(image[100:300, 100:500].astype(int) + 30, 255).astype(np.uint8)
    return image


def load():
    """(actions, resource): MaaFramework's Resource first, then the agent's main.py under a stand-in AgentServer that
    records what the agent registers: main imports actions and every module split off it (#676), and every custom action
    and recognition goes on the resource, as the agent serves them. ROOT is a new temporary folder in actions and its
    page modules (the settings, the stop procedure's evidence and log).

    Every node's pre_delay and post_delay is 0 (#480): a game model shows the next screen at the tap, and those waits
    were half of a child's time (test_exp_luxcavation 285 s, 136 s without them, its 21 scenarios ending the same)."""
    from maa.resource import Resource

    resource = Resource()  # MaaFramework itself, before anything loads the AgentServer library
    found = []

    def record(kind):
        return staticmethod(lambda name: lambda cls: found.append((kind, name, cls)) or cls)

    stub = types.ModuleType("maa.agent.agent_server")
    stub.AgentServer = type("AgentServer", (), {"custom_action": record("action"), "custom_recognition": record("recognition")})
    sys.modules["maa.agent"] = types.ModuleType("maa.agent")
    sys.modules["maa.agent.agent_server"] = stub
    import main  # noqa: F401  registers what the agent registers
    import actions

    for kind, name, cls in found:
        (resource.register_custom_action if kind == "action" else resource.register_custom_recognition)(name, cls())
    resource.post_bundle(ROOT / "assets" / "resource" / "base").wait()
    resource.override_pipeline({name: {"pre_delay": 0, "post_delay": 0} for name in resource.node_list})
    rebind("ROOT", Path(tempfile.mkdtemp()))
    return actions, resource


def game_class():
    """The base of a test's game model: screencap shows images[screen], `dumpsys window` reads focus in front. clicks
    and keys record what was pressed; a subclass sets images and moves screen in on_tap(x, y), on_key(keycode) and
    on_swipe(down, last), a drag of 30 px or more."""
    from maa.controller import CustomController

    class Game(CustomController):
        images = {}
        focus = GAME

        def connect(self):
            return True

        def request_uuid(self):
            return "test"

        def screencap(self):
            return self.images[self.screen]

        def on_tap(self, x, y):
            return True

        def on_key(self, keycode):
            return True

        def on_swipe(self, down, last):
            return True

        def click(self, x, y):
            self.clicks.append((x, y))
            return self.on_tap(x, y)

        def touch_down(self, contact, x, y, pressure):  # MaaFramework taps as touch down and up
            self.down = self.last = (x, y)
            return True

        def touch_move(self, contact, x, y, pressure):
            self.last = (x, y)
            return True

        def touch_up(self, contact):
            if max(abs(self.last[0] - self.down[0]), abs(self.last[1] - self.down[1])) < 30:
                return self.click(*self.down)
            return self.on_swipe(self.down, self.last)

        def key_down(self, keycode):  # a key press is down and up
            return True

        def key_up(self, keycode):
            self.keys.append(keycode)
            return self.on_key(keycode)

        def shell(self, cmd, timeout):
            return f"  mCurrentFocus=Window{{1a2b u0 {self.focus}/com.unity3d.player.UnityPlayerActivity}}"

        def __getattr__(self, name):  # start_app, scroll ...: nothing moves
            return lambda *args: True

    return Game


def bind(resource, game):
    """A Tasker on the resource and the connected game model."""
    from maa.tasker import Tasker

    game.post_connection().wait()
    tasker = Tasker()
    tasker.bind(resource, game)
    return tasker


def run_task(tasker, scenario, entry, override=None):
    """Run entry on tasker as a child's scenario: its TaskDetail, once the task is done and the tasker has stopped.

    A stop (post_stop: an account-level stop, a test's time limit) queues MaaFramework's own stop task, which runs on
    after the task ends; until it has, MaaFramework ignores a post (Tasker::check_stop: task id 0, no detail), and
    Tasker.stopping is that same condition. A post MaaFramework did not take fails here, naming the scenario."""
    job = tasker.post_task(entry, override)
    if job.wait().get() is None:
        raise AssertionError(f"{scenario}: MaaFramework did not take the post of {entry} (task id {job.job_id})")
    while not (detail := job.get()).status.done or tasker.stopping:  # #461: post_stop's queue clear ends wait() early
        time.sleep(0.01)
    return detail


def said(actions, marker):
    """The agent's log lines that hold marker (" stop: ", " options: "), each without its time."""
    return [line.split(" ", 1)[1] for line in actions.LOG if marker in line]


def result(detail, game, actions):
    """A task's outcome for the test: its status, the nodes it went through, what the model was pressed, the done reason."""
    return {"succeeded": detail.status.succeeded, "nodes": [n.name for n in detail.nodes], "clicks": game.clicks,
            "keys": game.keys, "screen": game.screen, "done": actions.TASK["done"]}


def probe_child(body, image=None, layers=()):
    """The child of a test that calls an agent function on the real OCR: body(context, actions, out) runs inside a custom
    action of a MaaFramework task on a still, black game; whatever it puts in the dict out is printed as the one JSON
    line, and an exception in it as out["error"] (MaaFramework swallows it). image: the tests/screens png the game shows
    instead of black. layers: the bundles posted after base, in order (runner/layers.py)."""
    from maa.custom_action import CustomAction

    actions, resource = load()
    for bundle in layers:
        assert resource.post_bundle(bundle).wait().succeeded, bundle
    out = {"error": None}

    class Still(game_class()):
        images = {"black": screen(image) if image else np.zeros((720, 1280, 3), np.uint8)}

    class Probe(CustomAction):
        def run(self, context, argv):
            try:
                body(context, actions, out)
            except Exception:
                out["error"] = traceback.format_exc()
            return True

    game = Still()
    game.screen, game.clicks, game.keys = "black", [], []
    resource.register_custom_action("Probe", Probe())
    bind(resource, game).post_task("Probe", {"Probe": {"action": "Custom", "custom_action": "Probe"}}).wait()
    print(json.dumps(out))


CHILD_RUNS = {}  # path -> the child's JSON line, or the exception its run raised
CHILD_TIMEOUT = 600


def run_script(args, timeout=CHILD_TIMEOUT, *, on_stderr=None, **kwargs):
    """A child's finished run, its output captured as text. One that outlasts timeout fails with its output so far, so the
    failure shows where the child was (#964); pytest-timeout would end the whole shard with that output lost. A
    TimeoutExpired's output is str on Windows, bytes elsewhere, None when nothing came. on_stderr receives the full
    stream before the caller checks the result or this helper raises on timeout."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=timeout, **kwargs)
    except subprocess.TimeoutExpired as e:
        err, out = (o.decode("utf-8", "replace") if isinstance(o, bytes) else o or "" for o in (e.stderr, e.stdout))
        if on_stderr is not None:
            on_stderr(err)
        raise AssertionError(f"the child did not end in {timeout:g} s\nstdout ends: {out[-1500:]}\n"
                             f"stderr ends: {err[-8000:]}") from None
    if on_stderr is not None:
        on_stderr(done.stderr)
    return done


def run_child(path, timeout=CHILD_TIMEOUT):
    """Run the test file at path as a script; its one JSON line, which has no error. One child run serves all the tests
    of a file, a failed one too: after a child that timed out, the file's other tests fail at once instead of each
    starting it again for another `timeout`."""
    if path not in CHILD_RUNS:
        try:
            # faulthandler: a crash inside MaaFramework leaves no Python traceback, only the threads' stacks it prints
            # the environment runner/session.py starts the agent in: a log line with a sinner's name (Ryōshū) is no
            # UnicodeEncodeError on a cp1252 pipe, which would end the action that logs it
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
            run = run_script([sys.executable, "-X", "faulthandler", str(path)], timeout, cwd=ROOT, env=env,
                             encoding="utf-8", errors="replace")
            assert run.returncode == 0, f"exit {run.returncode}\nstdout ends: {run.stdout[-1500:]}\nstderr ends: {run.stderr[-8000:]}"
            out = json.loads(run.stdout.strip().splitlines()[-1])
            assert out["error"] is None, out["error"]
            CHILD_RUNS[path] = out
        except Exception as e:
            CHILD_RUNS[path] = e
    if isinstance(CHILD_RUNS[path], Exception):
        raise CHILD_RUNS[path]
    return CHILD_RUNS[path]
