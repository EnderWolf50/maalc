"""Background input on the PC client's window, stage 3 of the PC client (#943, spec #922 D6): one input at a time with
one candidate method, under conditions A through D, each recorded.

    uv run python tools/live/queue.py run --resource emulator --name <task> -- uv run python tools/live/pc_input_probe.py <command>

  click --method M --condition A|B|C|D --at X,Y --out DIR [--dry-run]
  drag  --method M --condition A|B|C|D --from X,Y --to X,Y [--ms 400] --out DIR [--dry-run]
  esc   [--keyboard post|send] --condition A|B|C --out DIR [--dry-run]
  status --out DIR                 the session's inputs used and left, the methods stopped, a halt, a pending input
  halt --out DIR --reason TEXT     no input of the session goes out after this (an unexpected page, the user said stop)
  resolve --out DIR --note TEXT [--verdict 中斷|ok|沒有效果|違反條件]
                                   clear a pending input once you looked at the screen: TEXT says what it shows,
                                   --verdict what the input did (a WindowPos one: is the window at the pending rect?)

X,Y are game coordinates in the base pipeline's 1280x720 space; the tool scales them to the window's client area.
DIR is the live session's folder: its probe-state.json holds the session's input count, so separate invocations share
the cap, and its events.jsonl and shots gather every input of the session. One invocation at a time writes it: each
holds DIR/probe.lock (msvcrt.locking, freed by Windows when the process ends) from start to end, and an input whose
lock another invocation holds is refused; `halt` and `resolve` wait for it up to HALT_WAIT. A halt is DIR/probe.halt,
written before the lock is asked for and removed by nothing, so a halt never waits and no write clears it. The state
is read again under the lock right before the input is counted, and probe.halt once more right before it is sent.

An input is written to the state as `pending` before it goes out and cleared once its record is complete. An
invocation cut short in between (Ctrl+C, the ticket's timeout, a stop after the send) leaves it there, and every input
after it is refused until `status` shows it and `resolve` clears it: the game may have taken the input, and nobody
looked at what it did.

Methods (M, the mouse's MaaWin32InputMethodEnum name): PostMessageWithWindowPos, SendMessageWithWindowPos and
AnchoredTouch, the candidates of D6 in their order. Every other method is refused by name, the forbidden ones of
runner/pc.py FORBIDDEN (Seize, LegacyEvent, PostThreadMessage, Send/PostMessageWithCursorPos, Interception) with why.
Esc goes through the keyboard's PostMessage, or SendMessage with `--keyboard send`, once each and SendMessage only after
PostMessage (#943 "鍵盤"). The tool builds its own MaaFramework Win32 controller of the window with that one method,
inside runner/pc.py's PC window controller (the window looked at before each input, D5); the run's PC window
controller stays Null-input (D6).

What MaaFramework says of the methods (maa/define.py MaaWin32InputMethodEnum, maafw 5.14.3):
- "WithWindowPos" methods briefly move the window so the target aligns with the current cursor position, send the
  message, then restore the window position; the cursor is not moved. The window is not always put back by itself
  (spec #922 D6), so after each release the tool waits 50 ms and sends inactive, as lc-helper does (device.py
  WINDOW_BACK_AFTER and window_back), then compares the window rect with the one before: not back is a stop.
- AnchoredTouch injects synthetic touch points (WM_POINTER) and never moves the cursor; the target window is briefly
  raised to topmost while the target point is occluded, and it is mouse only. So the tool never touches a point that
  another window covers (lc-helper device.py covering, uncovered): such an input is refused unsent.
- The message methods send to the game's last active popup when it shows one (v5.14.3 MessageInput.cpp, around line
  121), not to the game. So an input stops unsent while the game has a last active popup other than itself or a
  visible window it owns.

Right before an input is sent, once it is counted, the tool looks again: the client area's size and its origin on
the screen the coordinates were worked out from, the game's popups, and for AnchoredTouch whether another window
covers any of the input's points (a drag's every sampled point, its ends among them). Anything different is a stop:
nothing is sent and the input is taken back off the count.

The conditions (#943 "方法順序"):
- A, the game in front: the game must be the foreground window already. If it is not, A is unavailable and the tool
  says so; it never brings the game forward.
- B, the game partly covered: the tool opens a small topmost window of its own that does not activate
  (WS_EX_TOPMOST | WS_EX_NOACTIVATE), over the corner of the game's client area farthest from the input's points, and
  checks it is on top there (WindowFromPoint); the input's points stay clear of it.
- C, another program has the focus: the tool opens a window of its own on a monitor's work area clear of the game's
  window rect and gives it the focus (SetForegroundWindow, else the same through AttachThreadInput to the foreground
  window's thread). If the window does not get the focus, C is unavailable.
- D, the user moves the mouse without clicking: the tool opens no window. It reads GetCursorPos every 20 ms for
  200 ms before the first shot, and refuses unsent and uncounted when it cannot see movement. A worker reads the
  cursor at about 2 ms intervals across the send. Both phases use high-resolution monotonic timestamps and screen
  coordinates. Only D excludes the cursor from the before/after state comparison. A pass needs two distinct cursor
  positions measured within the send, including for short clicks. Sparse samples mean 需人工確認.
The tool closes its windows after the input, a stop or a refusal.

Each input (#943 "每一次點擊做什麼"): a shot before (runner/pc.py controller, background screencap) and the state before
(the foreground window, the cursor, the game window's rect, GWL_STYLE and GWL_EXSTYLE, the window above it in Z order;
read only: GetForegroundWindow, GetCursorPos, GetWindowRect, GetWindowLongPtrW, GetWindow GW_HWNDPREV); the input;
for the WindowPos methods 50 ms, inactive and the rect compared; 1 s; the shot and the state after; one JSON line in
DIR/events.jsonl with the time, the action, the coordinates, the method, the condition, the states, what differs and
whether the screen changed (agent/recovery.py same_screen on thumb). The verdict:
- 違反條件 (broke the conditions): a state differs after the input, or a WindowPos window did not come back. It marks
  the method in probe-state.json, a window not back at once, before the shot after it: that method takes no more
  input in the session.
- 沒收到輸入: the game's window did not take the input (the controller said so).
- 沒有效果: the input went out, every state stayed as it was and the screen did not change: the game ignored it.
- ok in A/B/C: every state stayed as it was and the screen changed. Only an ok input passes.
- D uses the Settings shots for landing: a click must select the previously unselected tab at its aim point.
  Skip Settings > Account. An unexpected Account capture is withheld and halts the session.
  A drag must translate identifiable list content between the start and end in the requested direction and by
  roughly the requested distance. Use near-vertical drags inside the visible list, clear of its edges, with room
  to scroll. The event records the tab indices (zero based) or the signed list displacement in game pixels.
  未落在目標 means a different tab was selected or the measured displacement was wrong; a wrong tab halts the
  session. 需人工確認 means the images or the cursor trace could not establish a pass. Stop and inspect the evidence
  if the page is unexpected or an input is inconclusive. An interrupted D input cannot be resolved as ok.

The A/B/C cap (#943 "總輸入上限"): 23 inputs a session; 6 clicks a method, 2 of them under each condition; Esc once with
each keyboard method, SendMessage only when PostMessage's left the screen as it was; 3 drags. The first method whose 6
clicks all came out ok is the session's (#943 "第一個 6/6 通過"): the other methods take no more clicks or drags, and
drags go only with it (#943 "拖曳：選定的方法做 3 次"), so none goes before a method is selected.
D uses a separate DIR with a cap of 18: four clicks and two drags per candidate, no selected-method requirement.
The input that would pass one is refused before anything is sent; an input is counted before it is sent, so one that
fails or has no effect still counts. Two methods that both broke the conditions on their first click stop the session,
and so does `halt`. `--dry-run` does everything but send: the lane, the cap, the window, the condition and its windows,
the shots, the states and the event, with the controller's mouse and keyboard Null; it uses none of the cap.

Exit 0 for ok or a successful dry run, 1 at a stop, 違反條件 or 沒收到輸入, 2 when refused unsent,
3 (NO_EFFECT) at 沒有效果, 4 at 未落在目標, 5 at 需人工確認.
Shots stay in the evidence archive until `pc_shots.py mask` blacks out the player numbers and Steam ID.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
REPO = TOOLS.parent
for path in (TOOLS, REPO, REPO / "agent"):  # live is tools/'s; runner/ is the repo's; recovery is agent/'s
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import recovery  # noqa: E402
from live import pc_input_landing, pc_shots  # noqa: E402
from runner import pc  # noqa: E402

# MaaWin32InputMethodEnum values (maa/define.py, maafw 5.14.3) of the candidates, in D6's order
METHODS = {"PostMessageWithWindowPos": 1 << 8, "SendMessageWithWindowPos": 1 << 7, "AnchoredTouch": 1 << 10}
WINDOW_POS = ("PostMessageWithWindowPos", "SendMessageWithWindowPos")
KEYBOARDS = {"post": ("PostMessage", 1 << 2), "send": ("SendMessage", 1 << 1)}  # Esc's keyboard method
ESC = 4  # the Android back key; the PC window controller sends it as Esc (runner/pc.py KEYS)
CONDITIONS = {"A": "the game in front", "B": "the game partly covered by the tool's window",
              "C": "the tool's window has the focus, the game shows", "D": "the user moves the cursor"}
CURSOR_PRE_INTERVAL, CURSOR_PRE_SAMPLES = 0.020, 11  # 200 ms of cursor observations before the first shot
CURSOR_GESTURE_INTERVAL = 0.002  # request a shorter sleep so a quick click can have several observations
CAP = 23  # #943: 18 clicks + 2 Esc + 3 drags
CLICKS_PER_METHOD, CLICKS_PER_CONDITION, DRAGS = 6, 2, 3
D_CAP, D_CLICKS, D_DRAGS = 18, 4, 2
BACK_AFTER = 0.05  # s from the release to inactive (lc-helper device.py WINDOW_BACK_AFTER)
SETTLE = 1.0  # s from the input to the shot after it (#943 "等 1 秒")
GAME_W, GAME_H = 1280, 720  # the base pipeline's coordinates
DRAG_MAX = 300  # a drag's length at most, in game pixels: a short scroll of the settings list
COVER_SHARE, COVER_MARGIN = 4, 40  # B's window: a quarter of the client area each way, 40 game px clear of each point
FOCUS_SIZE, FOCUS_MARGIN = (360, 200), 16  # C's window, in screen pixels
STATE_FILE, LOCK_FILE, HALT_FILE = "probe-state.json", "probe.lock", "probe.halt"
HALT_WAIT = 30.0  # s `halt` and `resolve` wait for the lock: an input invocation holds it a few seconds
NO_EFFECT = 3  # the exit code of an input that went out and changed nothing (沒有效果)
REPLACE_TRIES = 40  # probe-state.json's rename, 50 ms apart: 2 s for another process to let go of the file


class Verdict:
    """An input's verdicts (the module docstring): an interrupted one that `resolve` left as it was is CUT."""
    OK, VIOLATED, NOT_TAKEN, NO_EFFECT, DRY_RUN, CUT = "ok", "違反條件", "沒收到輸入", "沒有效果", "dry run", "中斷"
    MISSED, REVIEW = "未落在目標", "需人工確認"


EXIT = {Verdict.OK: 0, Verdict.DRY_RUN: 0, Verdict.VIOLATED: 1, Verdict.NOT_TAKEN: 1, Verdict.NO_EFFECT: NO_EFFECT,
        Verdict.MISSED: 4, Verdict.REVIEW: 5}
D_LANDING_VERDICT = {"landed": Verdict.OK, "missed": Verdict.MISSED, "unchanged": Verdict.NO_EFFECT,
                     "uncertain": Verdict.REVIEW}


class Refused(Exception):
    """Nothing was sent and nothing counted: why."""


class SessionLock:
    """DIR/probe.lock, locked (msvcrt.locking, fcntl.flock off Windows) while one invocation writes the session:
    Windows frees it when the process ends, so a dead holder leaves no stale lock. Entering waits up to `wait` seconds
    for another holder, then raises Refused."""

    def __init__(self, out: Path, wait: float = 0.0):
        self.path, self.wait, self.fd = out / LOCK_FILE, wait, None

    @staticmethod
    def _locking(fd, lock: bool) -> None:
        if sys.platform == "win32":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK if lock else msvcrt.LK_UNLCK, 1)
        elif lock:  # off Windows the close frees the flock
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, until = os.open(self.path, os.O_CREAT | os.O_RDWR), time.monotonic() + self.wait
        while True:
            try:
                self._locking(fd, True)
                break
            except OSError:
                if time.monotonic() >= until:
                    os.close(fd)
                    raise Refused(f"another invocation holds the session ({self.path.name}): one writer at a time; "
                                  f"wait for it to end") from None
                time.sleep(0.1)
        self.fd = fd
        return self

    def __exit__(self, *exc):
        fd, self.fd = self.fd, None
        self._locking(fd, False)
        os.close(fd)


class Violated(Exception):
    """The input went out and the state did not stay as it was (違反條件), or the window did not come back."""


def method_value(name: str) -> int:
    """The MaaWin32InputMethodEnum value of a candidate; any other name is refused, a forbidden one with why."""
    if name in pc.FORBIDDEN:
        why = {"Seize": "it takes the foreground and the cursor", "LegacyEvent": "it moves the cursor",
               "PostThreadMessage": "MaaFramework 5.14.3 does not implement it",
               "SendMessageWithCursorPos": "it moves the cursor", "PostMessageWithCursorPos": "it moves the cursor",
               "Interception": "it needs a driver"}[name]
        raise Refused(f"the method {name} is forbidden for the PC window: {why} (spec #922 D6)")
    if name not in METHODS:
        raise Refused(f"the method {name} is not a candidate: {', '.join(METHODS)} (spec #922 D6)")
    return METHODS[name]


@dataclass(frozen=True)
class State(pc_shots.State):
    """pc_shots' state with the window above the game in Z order: what an input must leave as it was, every field
    of it (#943 stop condition 1; stage 1 only logs the foreground window and the cursor)."""
    above: int


STATE_GONE = State(0, (0, 0), (0, 0, 0, 0), 0, 0, 0)  # no state to read: the window went between two looks


def differs(before: State, after: State) -> list[str]:
    return [f.name for f in fields(State) if getattr(before, f.name) != getattr(after, f.name)]


def halted(out: Path) -> str | None:
    """The session's halt (DIR/probe.halt), its reason, or None."""
    path = out / HALT_FILE
    return (path.read_text(encoding="utf-8").strip() or "halted") if path.exists() else None


class Session:
    """DIR/probe-state.json: the inputs sent in the session, the methods that broke the conditions, a halt, the input
    pending (counted, its record not complete yet), the pending inputs resolved, and the attempt count that numbers
    the shots. Written whole after each change, by the invocation that holds the SessionLock. A halt is DIR/probe.halt,
    which `halt` writes with or without the lock and nothing removes: no write of the state can clear it."""

    def __init__(self, out: Path):
        self.path = out / STATE_FILE
        doc = self._read()
        self.inputs: list[dict] = doc.get("inputs", [])
        self.violated: dict[str, dict] = doc.get("violated", {})
        self.halted: str | None = halted(out) or doc.get("halted")
        self.pending: dict | None = doc.get("pending")
        self.resolved: list[dict] = doc.get("resolved", [])
        self.attempts: int = doc.get("attempts", 0)
        self.mode: str | None = doc.get("mode", "ABC" if doc else None)

    @property
    def cap(self) -> int:
        return D_CAP if self.mode == "D" else CAP

    def _read(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        mode = {"mode": "D"} if self.mode == "D" else {}
        tmp.write_text(json.dumps({**mode, "cap": self.cap, "inputs": self.inputs, "violated": self.violated,
                                   "halted": self.halted, "pending": self.pending, "resolved": self.resolved,
                                   "attempts": self.attempts}, indent=1, ensure_ascii=False), encoding="utf-8")
        for tries in range(REPLACE_TRIES):
            try:
                tmp.replace(self.path)
                return
            except PermissionError:
                # Windows refuses the rename while another process has the file open a moment (a virus scan of the
                # file just written, seen in this file's tests); nothing here can keep that process off it
                if tries == REPLACE_TRIES - 1:
                    raise
                time.sleep(0.05)

    def left(self) -> int:
        return self.cap - len(self.inputs)

    def selected(self) -> str | None:
        """The first method whose CLICKS_PER_METHOD clicks all came out ok: the one the session goes on with."""
        if self.mode == "D":
            return None
        for method in METHODS:
            clicks = [i for i in self.inputs if i["action"] == "click" and i["method"] == method]
            if len(clicks) >= CLICKS_PER_METHOD and all(i.get("verdict") == Verdict.OK for i in clicks):
                return method
        return None

    def check(self, action: str, method: str, condition: str) -> None:
        """Refused when this input would pass a cap or the session or method is stopped."""
        if self.halted:
            raise Refused(f"the session is halted: {self.halted}")
        if (p := self.pending) is not None:
            raise Refused(f"input {p['n']} ({p['action']} {p['method']} under {p['condition']}, {p['time']}) is pending: "
                          f"its invocation ended before its record was complete and the game may have taken it; look "
                          f"at the screen, then `resolve --out DIR --note <what it shows>`")
        if sum(v["first"] for v in self.violated.values()) >= 2:
            raise Refused("two methods broke the conditions on their first click: the session stops, the user decides "
                          "(#943)")
        if method in self.violated:
            raise Refused(f"{method} broke the conditions earlier in the session ({self.violated[method]['reason']}): "
                          f"it takes no more input")
        mode = "D" if condition == "D" else "ABC"
        if self.mode not in (None, mode):
            raise Refused("condition D needs a separate session folder from conditions A/B/C")
        if mode == "D" and action == "esc":
            raise Refused("condition D takes clicks and drags only")
        self.mode = mode
        if self.left() <= 0:
            raise Refused(f"the session's {self.cap} inputs are used: input {self.cap + 1} is refused (#943)")
        same = [i for i in self.inputs if i["action"] == action]
        mine = [i for i in same if i["method"] == method]
        if mode == "D":
            limit = D_CLICKS if action == "click" else D_DRAGS
            if len(mine) >= limit:
                raise Refused(f"{method} has had its {limit} {action}s under condition D (#943)")
            return
        chosen = self.selected()
        if action in ("click", "drag") and chosen not in (None, method):
            raise Refused(f"{chosen} passed its {CLICKS_PER_METHOD} clicks: the session goes on with it alone (#943)")
        if action == "drag" and chosen is None:
            raise Refused(f"drags go only with the selected method, and none is yet: a method is selected once its "
                          f"{CLICKS_PER_METHOD} clicks all came out ok (#943)")
        if action == "click" and len(mine) >= CLICKS_PER_METHOD:
            raise Refused(f"{method} has had its {CLICKS_PER_METHOD} clicks (#943)")
        if action == "click" and sum(i["condition"] == condition for i in mine) >= CLICKS_PER_CONDITION:
            raise Refused(f"{method} has had its {CLICKS_PER_CONDITION} clicks under condition {condition} (#943)")
        if action == "drag" and len(same) >= DRAGS:
            raise Refused(f"the session's {DRAGS} drags are used (#943)")
        if action == "esc":
            if any(i["method"] == method for i in same):
                raise Refused(f"Esc with {method} went out once already (#943)")
            post = [i for i in same if i["method"] == KEYBOARDS["post"][0]]
            if method == KEYBOARDS["send"][0] and (not post or post[0].get("screen_changed") is not False):
                raise Refused("Esc with SendMessage goes only after Esc with PostMessage left the screen as it was "
                              "(#943)")

    def attempt(self) -> int:
        self.attempts += 1
        self.save()
        return self.attempts

    def take(self, action: str, method: str, condition: str, attempt: int, rect: tuple) -> int:
        """Count the input, before it is sent, and mark it pending with the game window's rect before it (what a
        WindowPos window must be back at): its number in the session."""
        entry = {"n": len(self.inputs) + 1, "action": action, "method": method, "condition": condition,
                 "attempt": attempt, "time": pc_shots.stamp()}
        self.inputs.append(entry)
        self.pending = {**entry, "rect": list(rect)}
        self.save()
        return len(self.inputs)

    def untake(self, n: int) -> None:
        """The input counted last was not sent after all (the look right before the send stopped it)."""
        assert n == len(self.inputs) and self.pending and self.pending["n"] == n
        self.inputs.pop()
        self.pending = None
        self.save()

    def mark_violated(self, n: int) -> None:
        self.inputs[n - 1]["verdict"] = Verdict.VIOLATED
        self.save()

    def finish(self, n: int, verdict: str, changed: bool) -> None:
        """The input's outcome on its entry, what selected() and the Esc rule read; its record is complete."""
        self.inputs[n - 1].update(verdict=verdict, screen_changed=changed)
        self.pending = None
        self.save()

    def resolve(self, note: str, verdict: str = Verdict.CUT) -> dict:
        """Clear the pending input once someone looked at the screen, with the verdict they saw (CUT, the default,
        never counts as passed; ok and 沒有效果 say whether the screen changed); a 違反條件 already noted stays, and a
        violation given here marks the method."""
        if self.mode == "D" and verdict == Verdict.OK:
            raise Refused("a pending condition D input has no complete cursor and landing evidence")
        p, self.pending = self.pending, None
        entry = self.inputs[p["n"] - 1]
        if entry.get("verdict") != Verdict.VIOLATED:
            entry["verdict"] = verdict
            if verdict in (Verdict.OK, Verdict.NO_EFFECT):
                entry["screen_changed"] = verdict == Verdict.OK
        self.resolved.append({**p, "note": note, "verdict": entry["verdict"], "resolved": pc_shots.stamp()})
        self.save()
        if entry["verdict"] == Verdict.VIOLATED and p["method"] not in self.violated:
            self.violate(p["action"], p["method"], f"resolved as 違反條件: {note}")
        return p

    def violate(self, action: str, method: str, reason: str) -> None:
        """Mark the method 違反條件; `first` when it was the method's first click (two such stop the session)."""
        first = action == "click" and sum(i["action"] == "click" and i["method"] == method for i in self.inputs) == 1
        self.violated[method] = {"reason": reason, "first": first, "time": pc_shots.stamp()}
        self.save()

    def summary(self) -> dict:
        count = {}
        for i in self.inputs:
            key = f"{i['action']} {i['method']}"
            count[key] = count.get(key, 0) + 1
        return {"used": len(self.inputs), "left": self.left(), "by_kind": count, "violated": self.violated,
                "halted": self.halted, "pending": self.pending, "selected": self.selected()}


def point(text: str) -> tuple[int, int]:
    """X,Y in game coordinates (1280x720)."""
    try:
        x, y = (int(v) for v in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not X,Y") from None
    if not (0 <= x < GAME_W and 0 <= y < GAME_H):
        raise argparse.ArgumentTypeError(f"{x},{y} is outside the game's {GAME_W}x{GAME_H}")
    return x, y


def to_client(look: pc.Look, x: int, y: int) -> tuple[int, int]:
    """Game coordinates on the window's client area: the inner controller takes them 1:1 (raw size, runner/pc.py)."""
    return round(x * look.width / GAME_W), round(y * look.height / GAME_H)


def along(a: tuple, b: tuple, n: int = 9) -> list[tuple[int, int]]:
    """n points from a to b, both ends included: what a drag passes over."""
    return [(round(a[0] + (b[0] - a[0]) * k / (n - 1)), round(a[1] + (b[1] - a[1]) * k / (n - 1))) for k in range(n)]


def cover_box(client: tuple, points: list[tuple]) -> tuple | None:
    """B's window on the screen (x, y, width, height): a quarter of the client area (client: x, y, width, height on
    the screen) each way, in the corner farthest from the input's points (screen pixels), COVER_MARGIN game pixels
    clear of each; None when no corner is."""
    cx, cy, cw, ch = client
    w, h, margin = cw // COVER_SHARE, ch // COVER_SHARE, math.ceil(COVER_MARGIN * cw / GAME_W)
    best, far = None, -1.0
    for x, y in ((cx, cy), (cx + cw - w, cy), (cx, cy + ch - h), (cx + cw - w, cy + ch - h)):
        if any(x - margin <= px < x + w + margin and y - margin <= py < y + h + margin for px, py in points):
            continue
        near = min((math.dist((x + w / 2, y + h / 2), p) for p in points), default=math.inf)
        if near > far:
            best, far = (x, y, w, h), near
    return best


def overlaps(a: tuple, b: tuple, margin: int = 0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw + margin and bx < ax + aw + margin and ay < by + bh + margin and by < ay + ah + margin


def free_spot(monitors: list[tuple], game: tuple, size=FOCUS_SIZE) -> tuple | None:
    """C's window (x, y, width, height): in a corner of a monitor's work area (x, y, width, height), clear of the game's
    window rect; None when every corner of every monitor touches it."""
    w, h, m = *size, FOCUS_MARGIN
    for mx, my, mw, mh in monitors:
        if mw < w + 2 * m or mh < h + 2 * m:
            continue
        for x, y in ((mx + m, my + m), (mx + mw - w - m, my + m), (mx + m, my + mh - h - m),
                     (mx + mw - w - m, my + mh - h - m)):
            if not overlaps((x, y, w, h), game, m):
                return x, y, w, h
    return None


def covered(desk, hwnd, points: list[tuple]) -> int | None:
    """The first window on top of the game at one of the points (screen pixels), or None when the game shows at all."""
    for x, y in points:
        top = desk.top_at(x, y)
        if top != hwnd:
            return top
    return None


def covered_refusal(top: int) -> str:
    return (f"AnchoredTouch does not touch a point another window covers ({top:#x} is on top of the game there; "
            f"lc-helper device.py uncovered); nothing sent")


@dataclass(frozen=True)
class Aim:
    """Where an input goes, as worked out before its shot: the client area's size and its origin on the screen that
    the coordinates came from, and the input's points on the screen (a drag's sampled path, its ends among them)."""
    size: tuple
    origin: tuple
    screen: list


class Condition:
    """The condition set up for one input: with it, the tool's own windows are open; leaving it closes them. setup()
    raises Refused when the condition cannot be had."""

    def __init__(self, desk, hwnd, name: str, screen_points: list[tuple]):
        self.desk, self.hwnd, self.name, self.points = desk, hwnd, name, screen_points
        self.own, self.info = [], {"condition": name, "what": CONDITIONS[name]}

    def __enter__(self):
        try:
            self.setup()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        while self.own:
            self.desk.close_window(self.own.pop())

    def setup(self):
        desk, hwnd = self.desk, self.hwnd
        if self.name == "A":
            if (fg := (desk.probe_state(hwnd) or STATE_GONE).foreground) != hwnd:
                raise Refused(f"condition A is unavailable: the game is not the foreground window ({fg:#x} is); the "
                              f"tool does not bring it forward")
        elif self.name == "B":
            ox, oy = desk.client_origin(hwnd)
            look = desk.look(hwnd)
            box = cover_box((ox, oy, look.width, look.height), self.points)
            if box is None:
                raise Refused("condition B is unavailable: every corner of the game is near the input's points")
            own = desk.open_window(box, topmost=True, focus=False)
            self.own.append(own)
            self.info.update(window=own, rect=list(box))
            centre = (box[0] + box[2] // 2, box[1] + box[3] // 2)
            if desk.top_at(*centre) != own:
                raise Refused(f"condition B is unavailable: the tool's window is not on top of the game at {centre}")
        elif self.name == "C":
            game = desk.look(hwnd).rect
            spot = free_spot(desk.monitors(), game)
            if spot is None:
                raise Refused("condition C is unavailable: no monitor has room for the tool's window clear of the game")
            own = desk.open_window(spot, topmost=False, focus=True)
            self.own.append(own)
            how = desk.take_focus(own)
            self.info.update(window=own, rect=list(spot), focus=how)
            if (fg := (desk.probe_state(hwnd) or STATE_GONE).foreground) != own:
                raise Refused(f"condition C is unavailable: the tool's window did not get the focus ({fg:#x} has it)")
        if (top := covered(desk, hwnd, self.points)) is not None:
            self.info["covered_by"] = top


class CursorTrace:
    """Read the cursor in screen pixels. Timestamps share a monotonic origin across the two phases."""

    def __init__(self, read):
        self.read, self.started = read, time.perf_counter()
        self.samples = []
        self.send_started: float | None = None

    def record(self, phase, observed, xy):
        self.samples.append({"phase": phase, "ms": round((observed - self.started) * 1000, 3), "xy": xy})

    def moved(self, phase) -> bool:
        points = {s["xy"] for s in self.samples if s["phase"] == phase and s["xy"] is not None}
        return len(points) > 1

    def before(self, sleep):
        for index in range(CURSOR_PRE_SAMPLES):
            if index:
                sleep(CURSOR_PRE_INTERVAL)
            xy = self.read()
            self.record("before", time.perf_counter(), xy)
        if not self.moved("before"):
            reason = "the cursor is still" if all(s["xy"] is not None for s in self.samples) else "could not read cursor motion"
            raise Refused(f"condition D is unavailable: {reason}")

    @contextmanager
    def during(self):
        ready, stopped = threading.Event(), threading.Event()
        samples = []

        def sample_until_stopped():
            ready.set()
            while not stopped.is_set():
                starting = time.perf_counter()
                xy = self.read()
                samples.append((starting, time.perf_counter(), xy))
                # Event.wait's Windows timeout can round to a system tick. Python's Windows sleep uses a
                # high-resolution timer. Check the stop flag again after each sleep.
                time.sleep(CURSOR_GESTURE_INTERVAL)

        worker = threading.Thread(target=sample_until_stopped, daemon=True)
        try:
            worker.start()
            ready.wait()
            yield
        finally:
            returned = time.perf_counter()
            stopped.set()
            if worker.ident is not None:
                worker.join()
            if self.send_started is not None:
                for starting, observed, xy in samples:
                    if self.send_started <= starting <= observed <= returned:
                        self.record("during", observed, xy)


class Probe:
    """One input of the session in DIR, on the game's window through `desk` (ProbeDesk, or a test's fake)."""

    def __init__(self, desk, out: Path, make=None, sleep=time.sleep, say=print):
        self.desk, self.out, self.make, self.sleep, self.say = desk, out, make, sleep, say
        self.log, self.session = pc_shots.Log(out), Session(out)

    def run(self, action: str, condition: str, method: str | None = None, keyboard: str = "post",
            points: tuple = (), ms: int = 400, dry_run: bool = False) -> int:
        """click (points: one), drag (points: from, to) or esc, holding the session's lock throughout; the exit
        code."""
        name = KEYBOARDS[keyboard][0] if action == "esc" else method
        base = {"method": name, "condition": condition, "dry_run": dry_run,
                "game": [list(p) for p in points]}
        try:
            mouse = pc.NULL if action == "esc" else method_value(method)
            key = KEYBOARDS[keyboard][1] if action == "esc" else pc.NULL
            if condition == "D" and action == "click" and pc_input_landing.tab_at(*points[0]) == pc_input_landing.ACCOUNT_TAB:
                raise Refused("condition D skips Settings > Account")
            if action == "drag" and math.dist(*points) > DRAG_MAX:
                raise Refused(f"a drag goes at most {DRAG_MAX} game pixels, not {math.dist(*points):.0f}")
            with SessionLock(self.out):
                self.session = Session(self.out)
                self.session.check(action, name, condition)
                return self._run(action, condition, name, mouse, key, points, ms, dry_run, base)
        except Refused as why:
            self.log(action, event="refused", **base, reason=str(why), left=self.session.left())
            self.say(f"refused: {why}")
            return 2

    def _run(self, action, condition, name, mouse, key, points, ms, dry_run, base) -> int:
        desk, ctl, cursor = self.desk, None, None
        try:
            hwnd = pc_shots.one_window(desk)
            look = desk.look(hwnd)
            client = [to_client(look, *p) for p in points]
            ox, oy = desk.client_origin(hwnd)
            path = along(*client) if action == "drag" else client
            screen = [(ox + x, oy + y) for x, y in path]
            if dry_run:
                mouse = key = pc.NULL
            ctl = pc.Controller(hwnd, desk, inner=lambda h: pc.win32_controller(h, mouse=mouse, keyboard=key,
                                                                                make=self.make),
                                window_back=False, say=lambda line: None,  # it checks the window itself
                                wait_idle=False)  # #943's condition D sends while the user moves the mouse (#994)
            if not ctl.connect():
                raise pc_shots.Stop(pc_shots.explain(ctl.problem) if ctl.problem else "the connect failed")
            with Condition(desk, hwnd, condition, screen) as cond:
                if name == "AnchoredTouch" and (top := cond.info.get("covered_by")) is not None:
                    raise Refused(covered_refusal(top))
                aim = Aim((look.width, look.height), (ox, oy), screen)
                if condition == "D":
                    cursor = CursorTrace(desk.cursor_pos)
                return self._input(ctl, hwnd, action, name, client, ms, dry_run, aim, base, cond.info, cursor)
        except Refused:
            raise
        except pc_shots.StateStop as stop:
            self.log(action, event="stop", **base, **stop.event())
            self.say(f"stop: {stop}")
            return 1
        except pc_shots.Stop as stop:
            self.log(action, event="stop", **base, reason=str(stop))
            self.say(f"stop: {stop}")
            return 1
        finally:
            if ctl is not None and (condition != "D" or cursor is not None and cursor.send_started is not None):
                ctl.inactive()

    def _input(self, ctl, hwnd, action, name, client, ms, dry_run, aim, base, setup, cursor) -> int:
        if cursor is not None:
            base["cursor_samples"] = cursor.samples
            cursor.before(self.sleep)
        desk, attempt = self.desk, self.session.attempt()
        image, _, _, _ = pc_shots.shot(ctl, desk, hwnd)
        settings_before = pc_input_landing.SettingsView.read(image) if cursor is not None else None
        if settings_before is not None and settings_before.tab == pc_input_landing.ACCOUNT_TAB:
            raise Refused("condition D is unavailable on Settings > Account")
        before_png = f"{attempt:03d}-before.png"
        pc_shots.save(image, self.out / before_png)
        before = self._state(hwnd)
        # The state as on the file (a halt written meanwhile), the input counted, then the last look at the window,
        # nothing between it and the send; an input the look stops is taken back, unsent.
        self.session = Session(self.out)
        self.session.check(action, name, base["condition"])
        n = None if dry_run else self.session.take(action, name, base["condition"], attempt, before.rect)
        send_called = False
        try:
            if cursor is not None and not dry_run:
                with cursor.during():
                    sent = self._send_sampled(ctl, hwnd, aim, name, action, client, ms, cursor)
            else:
                self._recheck(hwnd, name, aim)
                if not dry_run:
                    send_called = True
                    sent = self._send(ctl, action, client, ms)
        except BaseException:
            if n is not None and not send_called and (cursor is None or cursor.send_started is None):
                self.session.untake(n)
            raise
        finally:
            if cursor is not None and not dry_run:
                base["cursor_moved_during"] = cursor.moved("during")
        back, reason = None, None
        event = {"client": client, "setup": setup}
        if not dry_run:
            if name in WINDOW_POS:
                self.sleep(BACK_AFTER)
                ctl.inactive()
                now = desk.look(hwnd)
                back = now is not None and now.rect == before.rect
                if not back:  # blocked at once: the shot or the state after it may yet fail
                    reason = (f"the window did not come back after {name}: {list(before.rect)} -> "
                              f"{now and list(now.rect)}")
                    self.session.violate(action, name, reason)
                    self.session.mark_violated(n)
            if not sent and ctl.problem is not None and ctl.problem.code == "PcInputFailed":
                # The game's window did not take the input: noted, and cleared so the shot and the state after it
                # are still taken; a window gone or minimized stays held and stops the shot.
                event["problem"], ctl.problem = ctl.problem.message, None
        self.sleep(SETTLE)
        after_image, _, _, _ = pc_shots.shot(ctl, desk, hwnd)
        settings_after = pc_input_landing.SettingsView.read(after_image) if cursor is not None else None
        unexpected_account = settings_after is not None and settings_after.tab == pc_input_landing.ACCOUNT_TAB
        landing = pc_input_landing.check(action, base["game"], settings_before, settings_after) if (
            cursor is not None and not dry_run) else None
        halt_reason = None
        if unexpected_account:
            halt_reason = "the game opened Settings > Account"
            base["shot_withheld"] = "Settings > Account"
        elif landing and landing["result"] == "missed" and landing["before_tab"] != landing["after_tab"]:
            halt_reason = f"the {action} selected another Settings tab"
        if halt_reason:
            # Keep the halt even if the after-state read fails and the pending input needs manual resolution.
            self.session.halted = halt_reason
            self.session.save()
        shots = [before_png]
        if unexpected_account:
            if dry_run:
                raise pc_shots.Stop("Settings > Account opened during the dry run")
        else:
            after_png = f"{attempt:03d}-after.png"
            pc_shots.save(after_image, self.out / after_png)
            shots.append(after_png)
        after = self._state(hwnd)
        differ = differs(before, after)
        if cursor is not None:
            differ = [field for field in differ if field != "cursor"]
        changed = not recovery.same_screen(recovery.thumb(image), recovery.thumb(after_image))
        if differ and reason is None:
            reason = f"the state changed after the input: {', '.join(differ)}"
        verdict = (Verdict.VIOLATED if reason else Verdict.NOT_TAKEN if event.get("problem") else Verdict.DRY_RUN
                   if dry_run else Verdict.OK if changed else Verdict.NO_EFFECT)
        if landing is not None and reason is None and not event.get("problem"):
            event["landing"] = landing
            verdict = D_LANDING_VERDICT[landing["result"]]
            if halt_reason:
                verdict, reason = Verdict.MISSED, halt_reason
            elif verdict == Verdict.OK and not base["cursor_moved_during"]:
                verdict, reason = Verdict.REVIEW, "cursor motion was not observed during the input"
        if not dry_run:
            if verdict == Verdict.VIOLATED and name not in self.session.violated:
                self.session.violate(action, name, reason)
            self.session.finish(n, verdict, changed)
        self.log(action, event="input", **base, **event, n=n, attempt=attempt, before=asdict(before), after=asdict(after),
                 differs=differ, back_in_place=back, screen_changed=changed, verdict=verdict, reason=reason,
                 shots=shots, left=self.session.left())
        word = "dry run" if dry_run else f"input {n}/{self.session.cap}"
        self.say(f"{word}: {action} {name} under {base['condition']}: {verdict}"
                 f"{f' ({reason})' if reason else ''}, screen {'changed' if changed else 'unchanged'}; "
                 f"{self.session.left()} left")
        return EXIT[verdict]

    def _recheck(self, hwnd, name, aim: Aim) -> None:
        """The last look before the send. Refused at a halt written since the state was read; a stop when the window is
        not as the input was worked out for: the client area's size or origin moved, the game has a window of its own
        that the message would go to (#943: a dialog is a stop), or (AnchoredTouch) a point is covered now."""
        if (why := halted(self.out)) is not None:
            raise Refused(f"the session is halted: {why}")
        desk, look = self.desk, self.desk.look(hwnd)
        if look is None:
            raise pc_shots.Stop(pc_shots.explain(pc.trouble(None)))
        now = Aim((look.width, look.height), tuple(desk.client_origin(hwnd)), aim.screen)
        if (now.size, now.origin) != (tuple(aim.size), tuple(aim.origin)):
            raise pc_shots.Stop(f"the game's client area changed since the input's coordinates were worked out: size "
                                f"{aim.size} -> {now.size}, origin {aim.origin} -> {now.origin}; nothing sent")
        if popups := desk.popups(hwnd):
            raise pc_shots.Stop(f"the game has a window of its own ({', '.join(f'{h:#x}' for h in popups)}) that "
                                f"MaaFramework's message input would send to instead (the last active popup, v5.14.3 "
                                f"MessageInput.cpp); nothing sent")
        if name == "AnchoredTouch" and (top := covered(desk, hwnd, aim.screen)) is not None:
            raise pc_shots.Stop(covered_refusal(top))

    def _state(self, hwnd) -> State:
        if (state := self.desk.probe_state(hwnd)) is None:
            raise pc_shots.Stop(pc_shots.explain(pc.trouble(None)))
        return state

    def _send(self, ctl, action, client, ms) -> bool:
        if action == "click":
            return ctl.click(*client[0])
        if action == "drag":
            (x1, y1), (x2, y2) = client
            return ctl.swipe(x1, y1, x2, y2, ms)
        return ctl.click_key(ESC)

    def _send_sampled(self, ctl, hwnd, aim, name, action, client, ms, cursor) -> bool:
        # Use the controller's normal press guards and job handling. Start timing at the inner post,
        # after the controller is ready and the probe has checked the target and the halt one last time.
        def post():
            self._recheck(hwnd, name, aim)
            cursor.send_started = time.perf_counter()
            if action == "click":
                return ctl.inner.post_click(*client[0])
            return ctl.inner.post_swipe(*client[0], *client[1], ms)

        with ctl.pressing(*client[0], post) as sent:
            if sent is None and cursor.send_started is None:
                # The controller held a problem before post: nothing went out, so the input is taken back as an
                # input the last look stops is, not left pending or read as a window that did not come back.
                problem = ctl.problem
                raise pc_shots.Stop(problem.message if problem is not None else "the controller sent nothing")
            return sent is not None and ctl.released(sent[1], sent[0])


class OwnWindow:
    """A plain window of the tool's own, made by start() and pumped on a thread of its own, closed by close(). A
    close() before Windows has made it (Ctrl+C or a timeout while start() waits) has the thread destroy it as soon as
    it exists (adopt)."""

    CLASS_NAME = "maalcPcInputProbe"
    _wndproc = None

    def __init__(self, rect: tuple, topmost: bool, title: str):
        import ctypes
        from ctypes import wintypes

        self.ct, self.wt, self.u = ctypes, wintypes, ctypes.windll.user32
        self.rect, self.topmost, self.title = rect, topmost, title
        self.hwnd, self.thread_id, self.ready = 0, 0, threading.Event()
        self.lock, self.closing = threading.Lock(), False
        self.thread = threading.Thread(target=self._pump, daemon=True)

    def start(self) -> None:
        self.thread.start()
        if not self.ready.wait(5) or not self.hwnd:
            raise pc_shots.Stop("the tool could not open its own window")

    def adopt(self, hwnd: int) -> bool:
        """The window Windows made is this one's to show, or (False) closed already and to be destroyed."""
        with self.lock:
            if self.closing:
                return False
            self.hwnd = hwnd
            return True

    def _register_class(self):
        ct, wt, u = self.ct, self.wt, self.u
        LRESULT = ct.c_ssize_t
        WNDPROC = ct.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        if OwnWindow._wndproc is None:
            u.DefWindowProcW.restype, u.DefWindowProcW.argtypes = LRESULT, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]

            def proc(hwnd, msg, wparam, lparam):
                if msg == 0x0002:  # WM_DESTROY
                    u.PostQuitMessage(0)
                    return 0
                return u.DefWindowProcW(hwnd, msg, wparam, lparam)
            OwnWindow._wndproc = WNDPROC(proc)

            class WNDCLASSEXW(ct.Structure):
                _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ct.c_int),
                            ("cbWndExtra", ct.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                            ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                            ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]
            ct.windll.gdi32.CreateSolidBrush.restype = wt.HBRUSH
            ct.windll.kernel32.GetModuleHandleW.restype = wt.HMODULE
            wc = WNDCLASSEXW(cbSize=ct.sizeof(WNDCLASSEXW), lpfnWndProc=OwnWindow._wndproc,
                             hInstance=ct.windll.kernel32.GetModuleHandleW(None),
                             hbrBackground=ct.windll.gdi32.CreateSolidBrush(0x00FF00FF),  # magenta: easy to see
                             lpszClassName=self.CLASS_NAME)
            u.RegisterClassExW(ct.byref(wc))  # a second registration fails harmlessly (ERROR_CLASS_ALREADY_EXISTS)

    def _pump(self):
        ct, wt, u = self.ct, self.wt, self.u
        try:
            set_context = getattr(u, "SetThreadDpiAwarenessContext", None)
            if set_context is not None:  # the same pixels as ProbeDesk reads (runner/pc.py Win32Windows.aware)
                set_context.restype, set_context.argtypes = ct.c_void_p, [ct.c_void_p]
                set_context(pc.Win32Windows.PER_MONITOR_AWARE_V2)
            self._register_class()
            u.CreateWindowExW.restype = wt.HWND
            u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ct.c_int, ct.c_int, ct.c_int,
                                          ct.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
            # B: WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, WS_POPUP; C: WS_EX_TOOLWINDOW, WS_POPUP | WS_CAPTION
            ex = 0x8 | 0x08000000 | 0x80 if self.topmost else 0x80
            style = 0x80000000 if self.topmost else 0x80000000 | 0x00C00000
            x, y, w, h = self.rect
            hwnd = u.CreateWindowExW(ex, self.CLASS_NAME, self.title, style, x, y, w, h, None, None,
                                     ct.windll.kernel32.GetModuleHandleW(None), None)
            if hwnd and not self.adopt(int(hwnd)):
                u.DestroyWindow(hwnd)  # closed while Windows made it: never shown
                return
            if hwnd:
                self.thread_id = ct.windll.kernel32.GetCurrentThreadId()
                u.ShowWindow(wt.HWND(hwnd), 4 if self.topmost else 5)  # SW_SHOWNOACTIVATE, SW_SHOW
                u.UpdateWindow(wt.HWND(hwnd))
        finally:
            self.ready.set()
        if not self.hwnd:
            return
        msg = wt.MSG()
        while u.GetMessageW(ct.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ct.byref(msg))
            u.DispatchMessageW(ct.byref(msg))

    def close(self):
        with self.lock:
            self.closing, hwnd = True, self.hwnd
        if hwnd:
            self.u.PostMessageW(self.wt.HWND(hwnd), 0x0010, 0, 0)  # WM_CLOSE: DefWindowProc destroys it
        if self.thread.is_alive():
            self.thread.join(5)


class ProbeDesk(pc_shots.Win32Desk):
    """pc_shots' windows with what an input reads besides (the window above the game, the window at a screen point,
    the client area's origin, the monitors) and the tool's own windows, opened and focused. Reads are read only; the
    only windows it changes are its own."""

    def __init__(self):
        super().__init__()
        self.own: list[OwnWindow] = []  # each from before Windows makes it, so close_all() reaches one half made

    def probe_state(self, hwnd) -> State | None:
        base = self.state(hwnd)
        if base is None:
            return None
        self.user32.GetWindow.restype = self.wintypes.HWND
        above = int(self.user32.GetWindow(self.wintypes.HWND(hwnd), 3) or 0)  # GW_HWNDPREV
        return State(base.foreground, base.cursor, base.rect, base.style, base.exstyle, above)

    def cursor_pos(self) -> tuple[int, int] | None:
        p = self.wintypes.POINT()
        with self.aware():
            if self.user32.GetCursorPos(self.ctypes.byref(p)):
                return p.x, p.y
        return None

    def client_origin(self, hwnd) -> tuple[int, int]:
        p = self.wintypes.POINT(0, 0)
        with self.aware():
            self.user32.ClientToScreen(self.wintypes.HWND(hwnd), self.ctypes.byref(p))
        return p.x, p.y

    def top_at(self, x: int, y: int) -> int:
        u, wt = self.user32, self.wintypes
        u.WindowFromPoint.restype = u.GetAncestor.restype = wt.HWND
        u.WindowFromPoint.argtypes = [wt.POINT]
        with self.aware():
            return int(u.GetAncestor(u.WindowFromPoint(wt.POINT(x, y)), 2) or 0)  # GA_ROOT

    def monitors(self) -> list[tuple]:
        ct, wt, u = self.ctypes, self.wintypes, self.user32

        class MONITORINFO(ct.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

        out = []

        def each(monitor, _dc, _rect, _data):
            info = MONITORINFO()
            info.cbSize = ct.sizeof(MONITORINFO)
            if u.GetMonitorInfoW(monitor, ct.byref(info)):
                r = info.rcWork
                out.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
            return True

        proc = ct.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ct.POINTER(wt.RECT), wt.LPARAM)(each)
        with self.aware():
            u.EnumDisplayMonitors(None, None, proc, 0)
        return out

    def popups(self, hwnd) -> list[int]:
        """The game's windows a message to it would reach instead, MaaFramework's message input sending to the last
        active popup (v5.14.3 MessageInput.cpp): GetLastActivePopup when it is not the game, and every visible
        top-level window the game owns (GetWindow GW_OWNER)."""
        u, wt, ct = self.user32, self.wintypes, self.ctypes
        u.GetLastActivePopup.restype = u.GetWindow.restype = wt.HWND
        last = int(u.GetLastActivePopup(wt.HWND(hwnd)) or 0)
        out = [last] if last and last != hwnd else []

        def each(h, _):
            if u.IsWindowVisible(h) and int(u.GetWindow(h, 4) or 0) == hwnd and int(h) not in out:  # GW_OWNER
                out.append(int(h))
            return True

        u.EnumWindows(ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(each), 0)
        return out

    def open_window(self, rect: tuple, topmost: bool, focus: bool) -> int:
        own = OwnWindow(rect, topmost, "maalc probe B" if topmost else "maalc probe C")
        self.own.append(own)  # before it exists: a Ctrl+C or a timeout while Windows makes it still closes it
        try:
            own.start()
        except BaseException:
            own.close()  # before the remove: cut short in between, close_all() still reaches it
            self.own.remove(own)
            raise
        return own.hwnd

    def take_focus(self, hwnd) -> str:
        """Give the tool's own window the focus: SetForegroundWindow, else again with this thread's input attached to
        the foreground window's thread (Windows lets the foreground thread's queue set it). Which one worked, or
        `failed`."""
        u, wt = self.user32, self.wintypes
        u.GetForegroundWindow.restype = wt.HWND
        if u.SetForegroundWindow(wt.HWND(hwnd)) and int(u.GetForegroundWindow() or 0) == hwnd:
            return "SetForegroundWindow"
        fg = u.GetForegroundWindow()
        theirs = u.GetWindowThreadProcessId(fg, None) if fg else 0
        mine = self.ctypes.windll.kernel32.GetCurrentThreadId()  # the thread that calls SetForegroundWindow
        attached = bool(theirs and theirs != mine and u.AttachThreadInput(mine, theirs, True))
        try:
            u.SetForegroundWindow(wt.HWND(hwnd))
            u.BringWindowToTop(wt.HWND(hwnd))
        finally:
            if attached:
                u.AttachThreadInput(mine, theirs, False)
        return "AttachThreadInput" if int(u.GetForegroundWindow() or 0) == hwnd else "failed"

    def close_window(self, hwnd) -> None:
        for own in [o for o in self.own if o.hwnd == hwnd]:
            self.own.remove(own)
            own.close()

    def close_all(self) -> None:
        while self.own:
            self.own.pop().close()


def halt(out: Path, reason: str) -> int:
    """Halt the session: DIR/probe.halt first, which nothing removes, then probe-state.json under the lock. When
    another invocation keeps the lock past HALT_WAIT, probe.halt alone halts it: that invocation reads it again right
    before it sends."""
    log = pc_shots.Log(out)
    (out / HALT_FILE).write_text(reason, encoding="utf-8")
    try:
        with SessionLock(out, wait=HALT_WAIT):
            Session(out).save()  # status and the state file show the halt too
        lock = "held"
    except Refused as why:
        lock = f"halted without the lock, by {HALT_FILE} alone: {why}"
    log("halt", event="halt", reason=reason, lock=lock)
    print(f"halted: {reason}")
    return 0


RESOLVED = (Verdict.CUT, Verdict.OK, Verdict.NO_EFFECT, Verdict.VIOLATED)  # what `resolve --verdict` takes


def resolve(out: Path, note: str, verdict: str = Verdict.CUT) -> int:
    """Clear the pending input with what the screen showed, logged."""
    try:
        with SessionLock(out, wait=HALT_WAIT):
            session = Session(out)
            if session.pending is None:
                print("nothing pending")
                return 2
            pending = session.resolve(note, verdict)
            verdict = session.inputs[pending["n"] - 1]["verdict"]
    except Refused as why:
        print(f"refused: {why}")
        return 2
    pc_shots.Log(out)("resolve", event="resolve", pending=pending, note=note, verdict=verdict)
    print(f"resolved input {pending['n']} as {verdict}: {note}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, mouse=True):
        if mouse:
            p.add_argument("--method", required=True, help=", ".join(METHODS))
        p.add_argument("--condition", choices=list(CONDITIONS), required=True)
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--dry-run", action="store_true")

    c = sub.add_parser("click")
    common(c)
    c.add_argument("--at", type=point, required=True)
    d = sub.add_parser("drag")
    common(d)
    d.add_argument("--from", dest="start", type=point, required=True)
    d.add_argument("--to", dest="end", type=point, required=True)
    d.add_argument("--ms", type=int, default=400)
    e = sub.add_parser("esc")
    common(e, mouse=False)
    e.add_argument("--keyboard", choices=list(KEYBOARDS), default="post")
    s = sub.add_parser("status")
    s.add_argument("--out", type=Path, required=True)
    h = sub.add_parser("halt")
    h.add_argument("--out", type=Path, required=True)
    h.add_argument("--reason", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--note", required=True, help="what the screen shows now, as you looked at it")
    r.add_argument("--verdict", choices=RESOLVED, default=Verdict.CUT,
                   help="what the input did, as the screen shows it (default 中斷: it never counts as passed)")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(Session(a.out).summary(), indent=1, ensure_ascii=False))
        return 0
    if a.cmd == "halt":
        return halt(a.out, a.reason)
    if a.cmd == "resolve":
        return resolve(a.out, a.note, a.verdict)
    if a.cmd != "esc":
        try:
            method_value(a.method)  # a forbidden method is refused by name before anything else
        except Refused as why:
            print(f"refused: {why}")
            return 2
    if (why := pc_shots.lane_trouble()) is not None:
        print(f"refused: {why}")
        return 2
    probe = Probe(ProbeDesk(), a.out)
    try:
        if a.cmd == "click":
            return probe.run("click", a.condition, a.method, points=(a.at,), dry_run=a.dry_run)
        if a.cmd == "drag":
            return probe.run("drag", a.condition, a.method, points=(a.start, a.end), ms=a.ms, dry_run=a.dry_run)
        return probe.run("esc", a.condition, keyboard=a.keyboard, dry_run=a.dry_run)
    finally:
        probe.desk.close_all()


if __name__ == "__main__":
    sys.exit(main())
