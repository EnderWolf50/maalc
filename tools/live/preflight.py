"""Cheap checks before a costly step of a live test, and two that run during the run (the maalc-live-test skill).

    uv run --group probe python tools/live/preflight.py screen [--install DIR] [--port 16384 | --device pc [--pc-language zh_cn]] [--shot OUT.png]
    uv run python tools/live/preflight.py recording --out DIR [--seconds 15]
    uv run python tools/live/preflight.py plan --log run.log [--within 60] [--resumed]

**screen** screenshots the emulator and names the screen with the pipeline's own nodes (the install's resource/base):
`ok` the main screen (exit 0); `accept` an update, download or User Agreement dialog, which the user allowed the bot
to accept on 2026-10-21 (exit 0, the line says which; the bot's nodes do it when `run.auto_download` /
`run.auto_accept_terms` are on); `stop` a resumable Mirror Dungeon run, an outdated client or any other screen (exit 1
with the reason). Run it before any pytest or install rebuild: a game update found after 21 minutes of prep cost a run.
Before it looks, it stops (exit 1) while the settings window runs the bot on the main install
(`<main checkout>/install`, whatever `--install` names, #1024): that run is outside the emulator queue, and a restart
after an `ok` would end it. A run log of `logs/runner/` without its `[run] end` line counts only while the runner that
wrote it lives: the process whose command line runs that install's `runner/__main__.py`, started before the log, with
the pid of the log's `[run] start` line once it has one (an unexpected shutdown leaves a log with no end; Windows reuses
pids). `--device pc` reads the PC client's window (#949) through the PC window controller, with the PC resource layer over
resource/base as a PC run loads it (runner/layers.py), under the ticket that holds the emulator lane only
(tools/live/device.py). There Steam updates the client: an update notice is a `stop` (the PC layer stops the run at it,
#944), and an outdated client is updated in Steam. `--pc-language zh_cn` (a client with the LLC localization, #1012)
loads the Chinese layer too, which is what reads its main screen (#1015).

**recording** says whether the recording in progress in `--out` (the `.mkv` its live `rec_<profile>.state.json` names)
grew over `--seconds`. A file that did not grow, or that ffmpeg has not written yet because no frame came, is a `note:`
for the report, exit 0: a game frozen on one screen draws nothing, like a sleeping display, so a still file does not mean
a broken recording, and the recording stays on. Exit 1 only when `--out` has no recording in progress: no state file
without `ended` whose `ffmpeg_pid` still runs (the state format is `save()` of the screen-record skill's `screenrec.py`).

**plan** waits up to `--within` seconds for the bot's `new run:` line (a run it planned itself) in `--log`. A
`no run plan in memory` line, or none in time, means the bot continues a leftover run with no plan (weekly bonuses,
Modules and the team are then not its own choice): exit 1, stop it. For a task that plans no Mirror run pass
`--pattern`. `--resumed` is for a bot started to pick a run up again (give_way.py): the `no run plan in memory` line with the
team read from the team queue is then the one wanted, and a `new run:` line, or a team only assumed, is exit 1.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from functools import partial
import re
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
for path in (TOOLS, TOOLS.parent):  # tools/ for live and local_dir, the repo for runner/'s layers
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from live import device, screen_probe  # noqa: E402
from local_dir import main_checkout  # noqa: E402
from runner import layers, protocol  # noqa: E402

# Pipeline node -> (verdict, what it means), in the order the probe tries them: the first that hits names the screen.
SCREENS = {
    "UpdateDialog": ("accept", "a game update dialog"),
    "DownloadDialog": ("accept", "a data download dialog"),
    "UserAgreement": ("accept", "the User Agreement"),
    "ClientOutdated": ("stop", "the game client is out of date: `tools/live/device.py update` updates it from the Play "
                               "Store (the daily task may since the user's OK of 2026-12-14; elsewhere the user's call)"),
    "ResumeDialog": ("stop", "the Resume dialog of a paused Mirror Dungeon run; forfeiting or continuing it is the user's call"),
    "MirrorEntryPaused": ("stop", "the entry page of a resumable Mirror Dungeon run; forfeiting or continuing it is the user's call"),
    "HomeReached": ("ok", "the main screen"),
}
# what differs on the PC client: Steam updates it, not the bot (#922 D11, the PC layer's UpdateDialog)
PC_SCREENS = {
    "UpdateDialog": ("stop", "a game update: update the game in Steam (the PC layer stops a run at this notice)"),
    "ClientOutdated": ("stop", "the game client is out of date: update it in Steam (the user's call)"),
}
PROBE = "PreflightProbe"
PROBE_TIMEOUT_MS = 4000


def classify(hit: str | None, kind: str = "emulator") -> tuple[str, str]:
    """(verdict, reason) for the node that hit on the device kind; None when no node of SCREENS did."""
    return ((PC_SCREENS.get(hit) if kind == "pc" else None) or SCREENS.get(hit)
            or ("stop", "not the main screen and none of the known dialogs: look at a screenshot"))


def probe_override() -> dict:
    """The pipeline override of one probe task: the known nodes tried in order, each with its action switched off."""
    return screen_probe.override(PROBE, SCREENS, PROBE_TIMEOUT_MS)


def first_hit(node_names: list[str]) -> str | None:
    return screen_probe.first_hit(node_names, SCREENS)


def look(root: Path, port: int, shot: Path | None, kind: str = "emulator", pc_language: str = "en") -> str | None:
    """The name of the first known node that reads the device's screen now (None: none of them): the emulator at port,
    or the PC window with the PC layer loaded over base (and the Chinese layer over it when the client shows zh_cn)."""
    os.environ["MAAFW_BINARY_PATH"] = str(root / "maafw")
    from maa.resource import Resource
    from maa.tasker import Tasker
    from maa.toolkit import Toolkit

    from live.device import connect, connect_pc
    from live.device import shot as save

    Toolkit.init_option(str(root / "debug"))
    ctl = connect_pc() if kind == "pc" else connect(port)
    if shot:
        save(ctl, shot)
    res = Resource()
    for bundle in layers.bundles(root, kind, pc_language):
        res.post_bundle(str(bundle)).wait()
    t = Tasker()
    t.bind(res, ctl)
    return screen_probe.look(t, PROBE, probe_override(), SCREENS)


def screen(root: Path, port: int, shot: Path | None, say=print, see=look, kind: str = "emulator") -> int:
    if shot:
        shot.parent.mkdir(parents=True, exist_ok=True)  # the archive folder of a new topic is made at step 5, after this
    verdict, reason = classify(see(root, port, shot), kind)
    say(f"{verdict}: {reason}")
    return 1 if verdict == "stop" else 0


RUN_END = re.compile(r"^\S+ \[run\] end ", re.M)  # runner/session.py start(): the last line of a run that ended
RUN_PID = re.compile(r"^\S+ \[run\] start .* pid (\d+) agent ", re.M)  # its os.getpid(), once the bot has connected
SLACK = 2  # seconds between a log's creation time and a process's start time that still read as before it
LOG_WAIT = 15  # seconds a new runner gets to open its run log before it reads as a device scan


def runner_processes():
    """(pid, start time, command line) of every process psutil may read. The window starts the install's Python (the
    venv's launcher, whose child interpreter is the runner that logs its pid) with runner/__main__.py."""
    import psutil

    for p in psutil.process_iter(["pid", "create_time", "cmdline"]):
        if p.info["cmdline"] and p.info["create_time"]:
            yield p.info["pid"], p.info["create_time"], p.info["cmdline"]


def created(f: Path) -> float:
    st = f.stat()
    return getattr(st, "st_birthtime", st.st_ctime)


def run_start(log: Path) -> str:
    """When the run began, from the log's name (runner/runlog.py: run-YYYYmmdd-HHMMSS[-n].log)."""
    try:
        return f"{datetime.datetime.strptime(log.stem[4:19], '%Y%m%d-%H%M%S'):%Y-%m-%d %H:%M:%S}"
    except ValueError:
        return log.name


def run_logs(install: Path) -> list[tuple[Path, float, str]]:
    """(log, its creation time, its text) of install's run logs, newest first; one the runner prunes meanwhile is left out."""
    found = []
    for log in (install / "logs" / "runner").glob("run-*.log"):
        try:
            found.append((log, created(log), log.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    return sorted(found, key=lambda f: f[1], reverse=True)


def user_run(install: Path, processes=None, sleep=time.sleep) -> str | None:
    """Why a run of install's runner is live (the settings window's, or a `bot.py run` on that install), or None.

    A runner with no log of its own is checked again after LOG_WAIT: a start opens its log as soon as its command
    comes (runner/session.py start()); a device scan writes none and is no run."""
    script = os.path.normcase(os.path.abspath(install / "runner" / "__main__.py"))
    for attempt in range(2):
        procs = [(pid, started) for pid, started, cmdline in (processes or runner_processes)()
                 if any(os.path.normcase(os.path.abspath(arg)) == script for arg in cmdline[1:3])]  # python [-u] <script>
        if not procs:
            return None
        logs = run_logs(install)
        for log, log_born, text in logs:
            if RUN_END.search(text):
                continue
            logged = int(m.group(1)) if (m := RUN_PID.search(text)) else None
            if live := next((pid for pid, t in procs if t <= log_born + SLACK and logged in (None, pid)), None):
                return (f"the settings window is running the bot on the main install since {run_start(log)} (runner "
                        f"pid {live}, {log.name}); the game is the user's until that log ends with `[run] end`")
        newest = logs[0][1] if logs else 0
        if attempt == 0 and any(t > newest + SLACK for _, t in procs):
            sleep(LOG_WAIT)
            continue
        return None
    return None


def ffmpeg_running(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FI", "IMAGENAME eq ffmpeg.exe", "/FO", "CSV", "/NH"],
                       capture_output=True, text=True)
    return f'"{pid}"' in r.stdout


def read_state(sp: Path) -> dict:
    for _ in range(5):  # screenrec swaps the file in with os.replace; Windows can refuse a read during the swap
        try:
            return json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.2)
    return {}


def live_recording(out: Path, running=None) -> Path | None:
    """The .mkv of the newest recording still running in `out`: its rec_<profile>.state.json names it, has no `ended`,
    and its ffmpeg runs. screenrec writes the .mkv once the first frame is encoded and remuxes it to .mp4 at stop."""
    running, live = running or ffmpeg_running, []
    for sp in out.glob("rec_*.state.json"):
        st = read_state(sp)
        if st.get("mkv") and not st.get("ended") and running(st.get("ffmpeg_pid")):
            live.append((sp.stat().st_mtime, Path(st["mkv"])))
    return max(live)[1] if live else None


def size_of(f: Path) -> int | None:
    try:
        return f.stat().st_size
    except FileNotFoundError:
        return None  # no frame encoded yet, or `stop` already removed it


def recording_check(out: Path, seconds: float, say=print, sleep=time.sleep, clock=time.strftime, running=None) -> int:
    rec = live_recording(out, running)
    if rec is None:
        say(f"no recording in progress in {out} (no rec_*.state.json with a running ffmpeg): start one with screenrec.py start")
        return 1
    size = size_of(rec) or 0
    sleep(seconds)
    now = size_of(rec)
    if now and now > size:
        say(f"{rec.name} grew {size} -> {now} bytes in {seconds:.0f} s")
        return 0
    what = "did not grow" if now is not None else "has no frame yet"
    say(f"note: {rec.name} {what} in the {seconds:.0f} s before {clock('%H:%M:%S')}: no new frames "
        "(a frozen game or a sleeping display). Keep recording; put this line in the report")
    return 0


NEW_RUN = r"\[maalc\] new run: \S+, team "  # the plan line (agent/run_start_actions.py); the other `new run:` lines are Module reads
NO_PLAN = re.compile(r"no run plan in memory")
RESUMED = re.compile(r"no run plan in memory: team .* from the team queue, ")  # agent/actions.py current_run, the team known
BOT_START = "[run] child pid"  # tools/live/bot.py writes it when it starts the agent; the log is appended to across runs


def plan_line(log: Path, within: float, pattern: str = NEW_RUN, say=print, clock=time.monotonic, sleep=time.sleep,
              resumed: bool = False) -> int:
    """resumed: the bot is to pick a run up again, so RESUMED is the line wanted and a planned new run is the wrong one."""
    want, deadline = RESUMED if resumed else re.compile(pattern), clock() + within
    while True:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []
        starts = [i for i, l in enumerate(lines) if BOT_START in l]
        lines = lines[starts[-1]:] if starts else lines  # only the bot run that just started
        if resumed and (bad := next((l for l in lines if re.search(NEW_RUN, l) or NO_PLAN.search(l) and not RESUMED.search(l)), None)):
            say(f"stop: the bot did not pick the run up ({bad.strip()[:140]}). Stop the run tree and look at the screen")
            return 1
        if not resumed and (bad := next((l for l in lines if NO_PLAN.search(l)), None)):
            say(f"stop: the bot has no run plan ({bad.strip()[:140]}); it continues a leftover run. Stop the run tree and look at the screen")
            return 1
        if hit := next((l for l in lines if want.search(l)), None):
            say(f"ok: {hit.strip()[:160]}")
            return 0
        if clock() >= deadline:
            say(f"stop: no line matching /{want.pattern}/ in {within:.0f} s: the bot may be continuing a leftover run. Look at the screen before letting it go on")
            return 1
        sleep(2)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("screen")
    s.add_argument("--install", type=Path, default=main_checkout() / "install")
    s.add_argument("--port", type=int, default=16384)
    device.add_device(s)
    s.add_argument("--pc-language", choices=protocol.PC_LANGUAGES, default="en",
                   help="the language the PC client shows (zh_cn: the LLC localization module, #1012): its layer is loaded too")
    s.add_argument("--shot", type=Path)
    r = sub.add_parser("recording")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--seconds", type=float, default=15)
    p = sub.add_parser("plan")
    p.add_argument("--log", type=Path, required=True)
    p.add_argument("--within", type=float, default=60)
    which = p.add_mutually_exclusive_group()
    which.add_argument("--pattern", default=NEW_RUN)
    which.add_argument("--resumed", action="store_true", help="the bot is to pick up a run in progress")
    a = ap.parse_args(argv)
    if a.command == "screen":
        if a.pc_language != "en" and a.device != "pc":
            ap.error("--pc-language is the PC client's: give --device pc")
        if reason := user_run(main_checkout() / "install"):
            print(f"stop: {reason}")
            return 1
        if a.device == "pc" and device.pc_refused():
            return 1
        seen = partial(look, kind=a.device, **({"pc_language": a.pc_language} if a.pc_language != "en" else {}))
        return screen(a.install.resolve(), a.port, a.shot, see=seen, kind=a.device)
    if a.command == "recording":
        return recording_check(a.out, a.seconds)
    return plan_line(a.log, a.within, a.pattern, resumed=a.resumed)


if __name__ == "__main__":
    sys.exit(main())
