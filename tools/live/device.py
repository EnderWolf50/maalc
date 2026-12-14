"""The emulator through MaaFramework's adb controller, or the PC client's window (--device pc): screenshots, taps, keys,
starting or restarting an app, freezing the bot.

    uv run --group probe python tools/live/device.py [--port 16384 | --device pc] <command> ...

  shot OUT.png                          one screenshot, 1280x720
  tap X Y [--wait S] [--shot OUT.png]   a tap in game pixels (1280x720), then a screenshot after S seconds
  press X Y [--hold S] [--wait S] [--shot OUT.png]   a long press: the finger held still for --hold s (default 1)
  key CODE [--wait S] [--shot OUT.png]  an Android key code: 4 back, 3 home
  start [PACKAGE] [--shots DIR --every S --count N]   start an app (default the game), screenshots while it boots
  restart [PACKAGE] [--wait S] [--shot OUT.png]   stop the app (default the game) and start it again, as the
                                        pipeline's L3 does; with --shot, a screenshot S seconds (30) after the start
  update [PACKAGE] [--timeout S]        update the app (default the game) from the Play Store, at most S s (1200)
  freeze --log run.log --fire RE --pid PID [--arm RE] [--cmd FILE] [--out DIR] [--max S]
                                        commands in the file: shot NAME, tap X Y, press X Y [S], key CODE, start PKG,
                                        plan [S] (shots until a planning phase or an E.G.O card, at most S s), resume

`--port` picks the MuMu instance: 16384 is instance 0, 16416 instance 1. A live test owns the emulator
first (the maalc-live-test skill); these commands act on the user's game account.

`--device pc` acts on the PC client's window instead (#949), through the PC window controller (runner/pc.py), whose
screenshots MaaFramework scales to 1280x720 as the emulator's. The window is the emulator lane's (the same account,
spec #922 D14): the command runs as `queue.py run --resource emulator --name <task> -- ...` and refuses otherwise, as
tools/live/pc_shots.py does. `shot` works; a shot of a window gone or minimized, or a black one, is not saved. `tap`,
`press` and `key` go through the controller's background input (#946: PostMessageWithWindowPos, the window back in
place after each release, back as Esc; another key is refused); a tap or key the window did not take, or a window not
back in place, is a `stop` with why. The controller does not start the game (#948's): `start` and `restart` are refused. So is `freeze`,
for now: it runs beside the bot, whose own ticket holds the lane, so its ticket would wait until the bot ended.

**update** opens the app's Play Store page and taps its Update button, found by name in a `uiautomator dump` of the page,
then waits until the package's `lastUpdateTime` (`dumpsys package`) changes: `updated <old> -> <new>`, exit 0. A page that
shows the Play button and no Update is `up to date: <version>`, exit 0. It dismisses the Play Pass offer and a `Can't
install` dialog, which the first tap of 2026-12-14 got and the second did not (it then taps Update again; the
UPDATE_TRIES-th such dialog is a stop), taps Update again when the button is still there UPDATE_RETAP s after a tap,
and taps nothing else (never Uninstall). A package state it cannot read is no update. Anything else, or no new version
in --timeout s, is a `stop` with why, exit 1, the Play Store left with the home key. The user allowed the daily task to
update the game this way on 2026-12-14. The PC client is Steam's: refused there.

**freeze** waits for a line of the bot's run.log matching `--fire` (after one matching `--arm`, when given),
suspends every process under `--pid` (the `bot.py run` pid the detach printed) except an adb server (below), then runs the commands written
to `--cmd` (default `cmd.txt` beside the log), one a line: `shot NAME`, `tap X Y`, `press X Y [S]`, `key CODE`,
`start PACKAGE`, `plan [S]`, `resume`. The bot resumes on `resume` or after `--max` seconds (150): MaaFramework's waits
run on, so a long freeze can time a node out. Screenshots go to `--out` (default the log's folder) as `HHMMSS.fff-NAME.png`.
The freeze's own `shot` and `tap` go through the adb server. When MaaFramework started that server from the bot's process
tree (#663; ※ not seen in a live tree yet), suspending the tree suspends the server and hangs them (#687). So a process named
`adb` and everything under it keep running. The `frozen` line lists `pid:name` of each process suspended and the `kept running`
line the ones left, which shows on the next live freeze whether the server was in the tree.

`plan [S]` lets the game play on, a shot every 3 s (`HHMMSS.fff-plan-NN.png`), until one shows a planning phase (the Win
Rate label up, BattleTurn) or an E.G.O card (EgoCard), read with tools/live/ego_card.py. It prints `PLANNING <file>` or
`CARD <file>`, and the commands after it in the file run then. It ends at the first of: that screen, S seconds (default
120, printed `PLAN timeout after S s`), or the freeze's own `--max` (printed `PLAN cut by the freeze's --max`, and the
bot resumes at that moment, the lines after `plan` unrun). So S above what is left of `--max` is cut to it: raise `--max` for a longer wait. A
`resume` written while `plan` runs waits until it ends.
"""
from __future__ import annotations

import argparse
import datetime
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:  # run as a script, `live` is not importable until tools/ is on the path
    sys.path.insert(0, str(TOOLS))

GAME = "com.ProjectMoon.LimbusCompany"
DEVICES = ("emulator", "pc")  # --device: the MuMu instance at --port, or the PC client's window (#949)
NO_START = "starting and stopping the game is off for the PC client until #948"
NO_FREEZE = ("a freeze runs beside the bot, and on the PC window the bot's own ticket holds the emulator lane, so the "
             "freeze's would wait until the bot ended: not supported on the PC window yet")
NO_UPDATE = "Steam updates the PC client, not the Play Store"
# why a command cannot act on the PC window, by its name
PC_REFUSED = {"start": NO_START, "restart": NO_START, "freeze": NO_FREEZE, "update": NO_UPDATE}


def add_device(ap) -> None:
    ap.add_argument("--device", choices=DEVICES, default="emulator",
                    help="emulator: the MuMu instance at --port; pc: the PC client's window, only under the ticket "
                         "that holds the emulator lane (--port unused)")


def pc_refused(cannot: str | None = None, say=print) -> bool:
    """True, with `refused: <why>` said, when a command may not act on the PC window: `cannot` says what it needs that
    the PC client lacks; else its process does not hold the emulator lane (pc_shots.lane_trouble)."""
    from live.pc_shots import lane_trouble

    if (why := cannot or lane_trouble()) is None:
        return False
    say(f"refused: {why}")
    return True


def pc_key_refusal(code: int) -> str | None:
    """Why the PC window cannot take the Android key `code`, or None: the controller has a Windows key only for back
    (runner/pc.py KEYS), and sends nothing for another."""
    from live import pc_shots  # noqa: F401  puts the repo, runner/'s, on the path
    from runner import pc

    if code in pc.KEYS:
        return None
    return f"key {code} has no Windows key on the PC window: it takes only {' and '.join(map(str, pc.KEYS))} (back, sent as Esc)"


def connect_pc_on(windows, controller):
    """controller(hwnd, windows), the PC window controller of the one game window, connected; SystemExit with why when
    there is no such window, more than one, or it is minimized."""
    from live import pc_shots

    try:
        hwnd = pc_shots.one_window(windows)
    except pc_shots.Stop as e:
        sys.exit(f"stop: {e}")
    ctl = controller(hwnd, windows)
    # .succeeded, not .connected: a custom controller's connected is a method (maa/controller.py CustomController)
    if not ctl.post_connection().wait().succeeded:
        sys.exit("stop: " + (pc_shots.explain(ctl.problem) if ctl.problem else "the connect to the game's window failed"))
    return ctl


def connect_pc(takes_input: bool = False):
    """The PC window controller (runner/pc_controller.py) of the game's window: background screencap, and with
    takes_input a run's input (#943's methods, runner/pc.py input_controller); without it mouse and keyboard Null, so a
    command that only reads the window has no input unit (spec #922 D6)."""
    from live import pc_shots  # puts the repo, runner/'s, on the path
    from runner import pc
    from runner.pc_controller import PcController

    inner = pc.input_controller if takes_input else pc.win32_controller
    return connect_pc_on(pc_shots.Win32Desk(), lambda hwnd, windows: PcController(hwnd, windows, inner=inner))


def connect_device(a):
    """The controller of a tool's --device that sends input: the PC window's (takes_input) or the emulator's at --port."""
    return connect_pc(takes_input=True) if a.device == "pc" else connect(a.port)


def pick(devices, port: int):
    found = [d for d in devices if d.address.endswith(f":{port}")]
    if not found:
        sys.exit(f"no adb device on port {port}: {[d.address for d in devices]}")
    return found[0]


def connect(port: int):
    from maa.controller import AdbController
    from maa.toolkit import Toolkit

    d = pick(Toolkit.find_adb_devices(), port)
    ctl = AdbController(d.adb_path, d.address, d.screencap_methods, d.input_methods, d.config)
    ctl.post_connection().wait()
    return ctl


def input_problem(ctl) -> str | None:
    """Why the PC window controller holds a problem after an input (the window did not take it, is not back in place,
    is gone or minimized), or None; always None on the emulator's controller."""
    if getattr(ctl, "problem", None) is None:
        return None
    from live import pc_shots

    return pc_shots.explain(ctl.problem)


class Unusable(Exception):
    """The PC window cannot be used: its controller holds a problem, or its screencap gave no image or a black one. The
    message says why; a tool with its own failure paths (give_way.py) catches it, the rest stop on it."""


def check_window(ctl) -> None:
    """Unusable, with why, when the PC window controller holds a problem; nothing on the emulator's controller."""
    if (why := input_problem(ctl)) is not None:
        raise Unusable(why)


def or_exit(call, *args):
    """call(*args); a PC window that cannot be used (Unusable) a SystemExit `stop: <why>`."""
    try:
        return call(*args)
    except Unusable as e:
        sys.exit(f"stop: {e}")


def exit_on_problem(ctl) -> None:
    """After an input or a look: SystemExit `stop: <why>` when the PC window controller holds a problem."""
    or_exit(check_window, ctl)


def check_frame(ctl, img) -> np.ndarray:
    """A screencap of the PC window controller, or Unusable when its guard held a problem and answered black or the
    frame is black anyway (a minimize between its look and the screencap); any frame of the emulator's controller."""
    if hasattr(ctl, "problem"):  # the PC window controller
        check_window(ctl)
        from live import pc_shots

        if not isinstance(img, np.ndarray) or img.ndim != 3 or img.max() <= pc_shots.BLACK:
            raise Unusable("the screencap of the game's window gave no image or a black one")
    return img


def save_shot(ctl, out) -> np.ndarray:
    """Save a screenshot; returns it as MaaFramework hands it out (BGR). Unusable, nothing saved, on a PC window that
    cannot be used (check_frame)."""
    try:
        img = check_frame(ctl, ctl.post_screencap().wait().get())
    except Unusable as e:
        raise Unusable(f"{e}; no screenshot saved") from None
    Image.fromarray(img[..., ::-1]).save(out)
    print("saved", out, flush=True)
    return img


def shot(ctl, out) -> np.ndarray:
    """save_shot, a PC window that cannot be used a SystemExit `stop: <why>`."""
    return or_exit(save_shot, ctl, out)


PLAN_LIMIT = 120.0  # s `plan` waits when no time is given
PLAN_EVERY = 3.0  # s between two of its shots


def plan(ctl, out: Path, limit: float, deadline: float) -> bool:
    """Shots every PLAN_EVERY s until a planning phase or an E.G.O card shows, `limit` s pass, or `deadline` (the
    freeze's own end) comes: the first of the three ends it, and the line it prints says which. True when the
    deadline ended it."""
    from live import ego_card

    end = time.time() + limit
    cut = deadline < end
    end = min(end, deadline)
    i = 0
    while time.time() < end:
        path = out / f"{stamp()}-plan-{i:02}.png"
        img = shot(ctl, path)
        i += 1
        x, card = ego_card.win_rate_x(img), ego_card.card_up(img)
        print(stamp(), "win rate x", x, "card", card, flush=True)
        if x is not None or card:
            print("PLANNING" if x is not None else "CARD", path, flush=True)
            return False
        time.sleep(min(PLAN_EVERY, max(0.0, end - time.time())))
    if cut:
        print(f"PLAN cut by the freeze's --max after {i} shots; the bot resumes now", flush=True)
    else:
        print(f"PLAN timeout after {limit:g} s ({i} shots)", flush=True)
    return cut


PRESS_HOLD = 1.0  # s a press holds when no time is given


def press(ctl, x: int, y: int, hold: float) -> None:
    """A long press: a swipe that stays on (x, y) for hold seconds."""
    ctl.post_swipe(x, y, x, y, round(hold * 1000)).wait()


def stamp() -> str:
    return f"{datetime.datetime.now():%H%M%S.%f}"[:-3]


def tail(path):
    """New lines of a growing file, from its end on."""
    with open(path, encoding="utf-8", errors="replace") as f:
        f.seek(0, 2)
        while True:
            if line := f.readline():
                yield line
            else:
                time.sleep(0.02)


def wait_fire(lines, fire: re.Pattern, arm: re.Pattern | None = None) -> str | None:
    armed = arm is None
    for line in lines:
        if not armed:
            armed = bool(arm.search(line))
        elif fire.search(line):
            return line


def proc_name(p) -> str:
    """The process name, or "?" for one that ended meanwhile or refuses to tell."""
    try:
        return p.name()
    except Exception:  # psutil.NoSuchProcess, AccessDenied
        return "?"


def is_adb(p) -> bool:
    """True for a process of the adb binary (`adb`, `adb.exe`, any case)."""
    return proc_name(p).lower().removesuffix(".exe") == "adb"


def below_adb(tree) -> list:
    """The processes of `tree` that are adb or run under one: they stay running."""
    kept = []
    for p in tree:
        if is_adb(p):
            try:
                kept += [p, *p.children(recursive=True)]
            except Exception:  # an adb that ended meanwhile
                kept.append(p)
    return [p for p in tree if any(p.pid == k.pid for k in kept)]


def labels(procs) -> list[str]:
    return [f"{p.pid}:{proc_name(p)}" for p in procs]


def bot_tree(pid: int):
    import psutil

    return psutil.Process(pid).children(recursive=True)


def run_commands(ctl, cmd: Path, out: Path, deadline: float, poll: float = 0.2) -> None:
    """Run the lines written to cmd until `resume` or the deadline; each read empties the file."""
    while time.time() < deadline:
        lines = cmd.read_text().splitlines() if cmd.exists() else []
        if lines:
            cmd.write_text("")
        for line in lines:
            a = line.split()
            if not a:
                continue
            if a[0] == "resume":
                return
            if a[0] == "tap":
                ctl.post_click(int(a[1]), int(a[2])).wait()
            elif a[0] == "press":
                press(ctl, int(a[1]), int(a[2]), float(a[3]) if len(a) > 3 else PRESS_HOLD)
            elif a[0] == "key":
                ctl.post_click_key(int(a[1])).wait()
            elif a[0] == "start":
                ctl.post_start_app(a[1]).wait()
            elif a[0] == "shot":
                shot(ctl, out / f"{stamp()}-{a[1]}.png")
                continue
            elif a[0] == "plan":
                if plan(ctl, out, float(a[1]) if len(a) > 1 else PLAN_LIMIT, deadline):
                    return  # the freeze is over: the lines after it do not run on a bot that resumes
                continue
            else:
                print("unknown command", line, flush=True)
                continue
            print(stamp(), *a, flush=True)
        time.sleep(poll)


def freeze(a, ctl) -> None:
    line = wait_fire(tail(a.log), re.compile(a.fire), a.arm and re.compile(a.arm))
    print("fire", stamp(), line.strip()[:150], flush=True)
    cmd = Path(a.cmd or Path(a.log).with_name("cmd.txt"))
    cmd.write_text("")  # a command left from an earlier freeze would run at once
    procs = []
    try:
        tree = bot_tree(a.pid)
        kept = below_adb(tree)  # the freeze's own shot and tap need the adb server (#687)
        for p in tree:
            if p not in kept and each(p.suspend):
                procs.append(p)
        print("frozen", stamp(), labels(procs), flush=True)
        print("kept running", stamp(), labels(kept), flush=True)
        run_commands(ctl, cmd, Path(a.out or Path(a.log).parent), time.time() + a.max)
    finally:
        for p in procs:
            each(p.resume)
        print("resumed", stamp(), flush=True)


def each(call) -> bool:
    """call() for one process of the tree: one that ended meanwhile is skipped, and the rest are not left frozen."""
    try:
        call()
        return True
    except Exception as e:  # psutil.NoSuchProcess, AccessDenied
        print("skipped", e, flush=True)
        return False


RESTART_PAUSE = 3.0  # s between the stop and the start: RecoverL3's post_delay (recovery.json)


def restart(ctl, package: str) -> None:
    """Stop the app, then start it: the pipeline's L3 (RecoverL3, RecoverStartApp)."""
    ctl.post_stop_app(package).wait()
    print(stamp(), "stopped", package, flush=True)
    time.sleep(RESTART_PAUSE)
    ctl.post_start_app(package).wait()
    print(stamp(), "started", package, flush=True)


STORE = "com.android.vending"
# the Play Store page's buttons by name, in the two languages its Play Store has shown (zh-TW on 2026-12-14)
UPDATE_LABELS = ("更新", "Update")
PLAY_LABELS = ("開始玩", "開啟", "Play", "Open")  # an app that is up to date
ERROR_BUTTONS = ("我知道了", "Got it")  # the Can't install dialog's, tapped only while that dialog shows
OFFER_BUTTONS = ("暫時不要", "No thanks", "Not now")  # the Play Pass offer's
FAILED_PREFIXES = ("無法安裝", "Can't install", "Can\u2019t install")
UPDATE_TRIES = 3  # Can't install dialogs before the update stops
UPDATE_POLL = 5.0  # s between two looks at the page and the package
UPDATE_RETAP = 30.0  # s after a tap of Update before an Update button still shown counts as a tap that did nothing
UI_DUMP = "/sdcard/maalc-ui.xml"


def package_state(shell, package: str) -> tuple[str | None, str | None]:
    """(versionName, lastUpdateTime) of the installed package, None for each it does not show."""
    out = shell(f"dumpsys package {package}") or ""

    def field(name):
        m = re.search(rf"^\s*{name}=(.+?)\s*$", out, re.M)
        return m.group(1) if m else None

    return field("versionName"), field("lastUpdateTime")


def ui_nodes(shell) -> list[tuple[str, tuple[int, int]]]:
    """(label, centre) of each node of the screen's `uiautomator dump` with a text or description, in device pixels
    (`input tap`'s); empty when the dump fails, as it does while the screen animates."""
    if "dumped" not in (shell(f"uiautomator dump {UI_DUMP}") or ""):
        return []
    try:
        root = ET.fromstring((shell(f"cat {UI_DUMP}") or "").strip())
    except ET.ParseError:
        return []
    nodes = []
    for n in root.iter("node"):
        label = (n.get("text") or n.get("content-desc") or "").strip()
        m = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds") or "")
        if label and m:
            x1, y1, x2, y2 = map(int, m.groups())
            nodes.append((label, ((x1 + x2) // 2, (y1 + y2) // 2)))
    return nodes


def find_label(nodes, wanted, prefix: bool = False):
    """The centre of a node named one of wanted (prefix: whose name starts with one), the earlier name first; None
    when no node is."""
    for want in wanted:
        for label, centre in nodes:
            if label == want or (prefix and label.startswith(want)):
                return centre
    return None


def shell_of(ctl):
    """`adb shell` through the controller: the command's output, "" when the job failed, whose output may be the
    last command's (agent/actions.py run_shell)."""
    def shell(cmd: str) -> str:
        job = ctl.post_shell(cmd).wait()
        return (job.get() or "") if job.succeeded else ""
    return shell


def update(shell, package: str, timeout: float, say=print, sleep=time.sleep, clock=time.monotonic) -> int:
    """Update the package from its Play Store page (the module's doc, **update**): 0 updated or up to date, 1 stop."""
    old_version, old_time = package_state(shell, package)
    if old_time is None:
        say(f"stop: {package} is not installed")
        return 1
    shell(f"am start -a android.intent.action.VIEW -d market://details?id={package} {STORE}")

    def tap(centre):
        shell(f"input tap {centre[0]} {centre[1]}")

    def leave(code: int, line: str) -> int:
        say(line)
        shell("input keyevent 3")
        return code

    end, tapped_at, failures = clock() + timeout, None, 0
    while clock() < end:
        sleep(UPDATE_POLL)
        version, updated_at = package_state(shell, package)
        if updated_at is not None and updated_at != old_time:
            return leave(0, f"updated {old_version} -> {version}")
        nodes = ui_nodes(shell)
        if find_label(nodes, FAILED_PREFIXES, prefix=True):
            failures += 1
            if failures >= UPDATE_TRIES:
                return leave(1, f"stop: the Play Store failed to install {package} {failures} times")
            say(f"the Play Store could not install it ({failures} of {UPDATE_TRIES}), dismissed")
            tapped_at = None
            if (centre := find_label(nodes, ERROR_BUTTONS)) is not None:
                tap(centre)
            continue
        if (centre := find_label(nodes, OFFER_BUTTONS)) is not None:
            tap(centre)
            continue
        if (centre := find_label(nodes, UPDATE_LABELS)) is not None:
            if tapped_at is None or clock() - tapped_at >= UPDATE_RETAP:
                tap(centre)
                tapped_at = clock()
                say(f"tapped Update, version {old_version}")
            continue
        if tapped_at is None and find_label(nodes, PLAY_LABELS) is not None:
            return leave(0, f"up to date: {old_version}")
    return leave(1, f"stop: no new version of {package} in {timeout:.0f} s")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=16384)
    add_device(ap)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("shot").add_argument("out")
    for name, args in (("tap", ("x", "y")), ("press", ("x", "y")), ("key", ("code",))):
        p = sub.add_parser(name)
        for arg in args:
            p.add_argument(arg, type=int)
        p.add_argument("--wait", type=float, default=1.0)
        p.add_argument("--shot")
        if name == "press":
            p.add_argument("--hold", type=float, default=PRESS_HOLD)
    p = sub.add_parser("start")
    p.add_argument("package", nargs="?", default=GAME)
    p.add_argument("--shots")
    p.add_argument("--every", type=float, default=15)
    p.add_argument("--count", type=int, default=10)
    p = sub.add_parser("restart")
    p.add_argument("package", nargs="?", default=GAME)
    p.add_argument("--wait", type=float, default=30)
    p.add_argument("--shot")
    p = sub.add_parser("update")
    p.add_argument("package", nargs="?", default=GAME)
    p.add_argument("--timeout", type=float, default=1200)
    p = sub.add_parser("freeze")
    p.add_argument("--log", required=True)
    p.add_argument("--fire", required=True)
    p.add_argument("--arm")
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--cmd")
    p.add_argument("--out")
    p.add_argument("--max", type=float, default=150)
    a = ap.parse_args(argv)
    command = a.command
    if a.device == "pc":
        if pc_refused(PC_REFUSED.get(command) or (pc_key_refusal(a.code) if command == "key" else None)):
            sys.exit(1)
        ctl = connect_pc(takes_input=command in ("tap", "press", "key"))
    else:
        ctl = connect(a.port)
    if command == "shot":
        shot(ctl, a.out)
    elif command in ("tap", "press", "key"):
        if command == "tap":
            ctl.post_click(a.x, a.y).wait()
        elif command == "press":
            press(ctl, a.x, a.y, a.hold)
        else:
            ctl.post_click_key(a.code).wait()
        exit_on_problem(ctl)
        if a.shot:
            time.sleep(a.wait)
            shot(ctl, a.shot)
    elif command == "start":
        ctl.post_start_app(a.package).wait()
        for i in range(a.count if a.shots else 0):
            time.sleep(a.every)
            shot(ctl, Path(a.shots) / f"boot-{i:02}.png")
    elif command == "restart":
        restart(ctl, a.package)
        if a.shot:
            time.sleep(a.wait)
            shot(ctl, a.shot)
    elif command == "update":
        sys.exit(update(shell_of(ctl), a.package, a.timeout, say=lambda line: print(stamp(), line, flush=True)))
    elif command == "freeze":
        freeze(a, ctl)


if __name__ == "__main__":
    main()
