"""Custom actions: the choices MirrorHub hands to the Agent (ADR 0002).

The Pipeline decides which screen is up; these decide what to pick on it.
Coordinates are on the 1280x720 screenshot (spec 07).
"""

import functools
import json
import re
import time
import urllib.request
from collections import deque
from pathlib import Path

import numpy as np
import yaml
from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from maa.define import Rect

import game_text
import gift_cells
import hub_text
import names
import recovery
import resource_package
import resource_update
import run_start
import settlement
import task_options
from gifts import main_keyword, resolve_list, want_kind
from ocrtext import floor_number, has_key, normalize
from reasons import Reason, code_line, of_node
from settings import SettingsError, data_dir, gift_tables, load_settings
from team_queue import migrate_cursor, resumed_team

# Same <root> as main.ROOT; resource/ sits under it in a release, under assets/ in the repo.
ROOT = Path(__file__).resolve().parent.parent

# This run's plan, made on the entry page: {"settings", "team", "difficulty"}.
# Memory only (ADR 0003); an agent restarted mid-run makes one up from the team queue (current_run). TaskStart
# keeps it for the same task when the client interrupted the last one (no done, no stop): the run is picked up as before
# the task chain.
RUN = {}
# This task's own state (#364, ADR 0010), reset by TaskStart: the runs claimed since it started (the run count stop,
# spec 01; never saved), why it is done ("done", None while it runs), which ends it a success (TaskDone), its entry
# node, and "ended" once done() or stop() ended it. Set as a task needs them: "modules" and "gate_backs" (the mirror's new
# run gate), "settled" (a mirror run claimed or given up: none is under way until the next is planned, #436),
# "forfeits" (the forfeit reasons of the runs given up since the last claim: too many in a row stop the task, #560),
# "assemble" (Assemble Modules' reads and confirms), "charge" (Charge Enkephalin's count and its steps), "l3"
# (restart_game's restarts that went through, #520). "options": the task's options as its start read them (options()).
TASK = {"runs": 0, "done": None}
# Stuck detection and recovery (spec 06), memory only: the last node seen ("node", its id) and the
# screen type it handled ("kind"), a pending stuck for MirrorHub's Stuck node ("flag": (kind, start
# level, reason)), this run's Ladder, this launch's game restarts ("restarts", a recovery.Restarts), and the reason
# of an account-level stop this launch ("halted", #362 D8): every later task then fails at its entry; the TapUntil
# nodes with a settle whose tap the game took since its last recovery or restart, and when ("taken", #58).
STUCK = {"node": None, "kind": None, "flag": None, "watch": recovery.Watchdog(), "ladder": recovery.Ladder(),
         "restarts": recovery.Restarts(), "taken": {},
         "away": recovery.Away(),  # the game out of front while the hub recognises nothing (#530)
         "updates": 0,  # game restarts for update notices since this agent started (AcceptUpdate)
         "halted": None,
         "still": False}  # the pending stuck is on a screen that stood still, which L1 checks for a frozen game (#960)
SCREENS = deque(maxlen=20)  # the last screens MirrorHub handed out: the evidence on a stop
LOG = deque(maxlen=500)


def end_battle():
    """The battle is over: the next one starts its turns and its clock afresh."""
    RUN.pop("turn", None)
    RUN.pop("battle_start", None)


TO_BATTLE = (1145, 588)  # the team page's button before a Luxcavation battle


def log(msg):
    LOG.append(f"{time.strftime('%H:%M:%S')} {msg}")
    print(f"[maalc] {msg}", flush=True)


def screen(context):
    return context.tasker.controller.post_screencap().wait().get()


def tap(context, x, y, wait=1.0):
    context.tasker.controller.post_click(x, y).wait()
    time.sleep(wait)


def back(context):
    """Android's back key (BACK_KEY)."""
    context.tasker.controller.post_click_key(BACK_KEY).wait()


def box_centre(box):
    """(x, y) of an [x, y, w, h] box's centre."""
    x, y, w, h = box
    return x + w // 2, y + h // 2


def param(raw, default=None):
    """A node's custom_action_param or custom_recognition_param, parsed; default when it is empty."""
    return json.loads(raw) if raw else default


def next_names(context, node):
    """The names of the node's next list, in order."""
    return [n["name"] for n in context.get_node_data(node)["next"]]


def flag_hit(**detail):
    """A recognition hit on a state, not a place on screen: its box the screen's first pixel."""
    return CustomRecognition.AnalyzeResult(box=(0, 0, 1, 1), detail=detail)


def until(context, done, timeout=2.0, least=0.0, every=0.2):
    """Screenshots every `every` s until done(image) holds: that image, or None after timeout s (#58).

    least: s to wait before the first look, where the game ignores taps during an animation.

    A task that is stopping (the runner's stop, #812) ends the wait at once with None, as a timeout does: a stop waits
    for the custom action under way to return.
    """
    time.sleep(least)
    end = time.monotonic() + timeout
    while True:
        image = screen(context)
        if done(image):
            return image
        if time.monotonic() >= end or context.tasker.stopping:
            return None
        time.sleep(every)


def shows(context, roi, pattern, flags=re.I):
    """A done(image) for until(): the OCR text in roi matches pattern."""
    return lambda image: re.search(pattern, normalize(text(context, image, roi)), flags) is not None


def shows_key(context, roi, key):
    """A done(image) for until(): the OCR text in roi has the game text of key.

    English matches as `shows` always did (the key's text as a case-blind regex on normalized text, so a space the OCR dropped is
    no match); another language goes through ocrtext.has_key, compact text (#1014).
    """
    def done(image):
        read = text(context, image, roi)
        if game_text.language() == "en":
            return re.search(re.escape(game_text.text(key)), normalize(read), re.I) is not None
        return has_key(read, key)
    return done


def gone(context, spec, image):
    """A done(image) for until(): the words of spec ({"roi", "expected"}) that matched in image read there no more.

    Their own words, not the whole pattern: ClaimPopup's Rewards Acquired turns into Pass Level Up, which the same
    pattern matches. Nothing matching in image: nothing to wait for, done at once.
    """
    found = re.search(spec["expected"], normalize(text(context, image, spec["roi"])), re.I)
    return lambda image: found is None or found[0] not in normalize(text(context, image, spec["roi"]))


def tap_then(context, x, y, done, timeout=2.0, lively="HomeReached"):
    """Tap, then until() done(image) holds: that image, or None after timeout s (#115).

    The wait also tells the watchdog whether the game took the tap (#440): no page, every screenshot of the wait the
    same as its first to the byte (a frozen game repeats its bytes), and that screenshot the screen of lively, a node of
    recovery.LIVELY (the main window, whose banners always move on a live game; the title for its own tap, #506), is a
    dead tap. Not other still pages: a live game's map, or the title under a dialog, can let a tap go by.
    recovery.DEAD_TAPS of them in a row flag the game frozen, a stuck from L3, for the hub's Stuck node (GoHome's
    HomeFrozen).
    """
    shots = {"first": None, "still": True}

    def watch(image):
        if shots["first"] is None:
            shots["first"] = image
        elif shots["still"] and not np.array_equal(image, shots["first"]):
            shots["still"] = False
        return done(image)

    tap(context, x, y, wait=0)
    image = until(context, watch, timeout=timeout)
    first = shots["first"]
    dead = image is None and shots["still"] and seen(context, first, lively) is not None
    if why := STUCK["watch"].tapped(recovery.thumb(first) if dead else None):
        stuck(f"{recovery.LIVELY[lively]} {why}", level=3)
    return image


def log_change(node, image, began, unseen="no change"):
    """Log how long the screen after a node's tap or key took to come, from before it (image: until()'s, None when it
    never did: then the line says unseen); a live run reads each wait from these lines (#254)."""
    log(f"{node}: {'screen changed' if image is not None else unseen} after {time.monotonic() - began:.1f} s")


def tap_moved(context, x, y, timeout=1.0):
    """Tap, then until() the screen moves: that screen, or None after timeout s (nothing took the tap)."""
    before = screen(context)
    return tap_then(context, x, y, lambda im: moved(before, im), timeout=timeout)


def tap_settled(context, x, y, timeout=1.5):
    """Tap, wait for the screen to move, then for it to stop (still): a page or dialog that animates in or out.

    A still() straight after the tap can look before the animation starts and see a screen at rest.
    """
    tap_moved(context, x, y, timeout)
    return still(context, timeout=timeout)


def tap_shown(context, x, y, done, timeout=2.0, rest=1.5):
    """tap_then(), then still(): a page or dialog read or tapped on once it stops moving. Its last screenshot, or None
    when done(image) never held."""
    image = tap_then(context, x, y, done, timeout=timeout)
    if image is None:
        return None
    settled = still(context, timeout=rest)
    return image if settled is None else settled


def still(context, timeout=2.0, roi=None, share=0.03, runs=1):
    """The first screenshot that looks like the one 0.2 s before it: a fade in or out has ended; None after timeout s.
    With roi (x, y, w, h), only that part is compared; share is recovery.same_screen's. runs: that many alike pairs
    in a row, for a swing, which looks alike 0.1 s either side of its turn (#246).

    MirrorHub, polling every 300 ms, can hand out a page while it is still fading in or the last one fading out.
    """
    def thumb(image):
        if roi:
            x, y, w, h = roi
            image = image[y:y + h, x:x + w]
        return recovery.thumb(image)
    last, alike = [thumb(screen(context))], [0]

    def done(image):
        small = thumb(image)
        alike[0] = alike[0] + 1 if recovery.same_screen(last[0], small, share) else 0
        last[0] = small
        return alike[0] >= runs
    return until(context, done, timeout=timeout, least=0.2)


class PageGone(Exception):
    """The page an action works on went away mid-action (#118): by hand, a popup, a disconnect."""


class PageEnded(PageGone):
    """The page gave way to the one it ends on (ENDS_ON)."""


def on_page(context, image, *nodes):
    """The first of nodes (MirrorHub's screen nodes) that hits on image, or None."""
    return next((n for n in nodes if seen(context, image, n)), None)


POPUPS = ("Connecting", "RetryPopup", "PopupButton")  # MirrorHub's global popups: answered before any page
# Windows that leave a page's anchor readable under them, answered by MirrorHub before that page. #213: a GET! window
# over the map after a fight leaves its buttons (MirrorMap) lit. Not the shop's: Shop closes its own GET! windows.
# #850: the Hidden Battle window may come after RouteMap tapped an event node; the map reads under it, and a tap
# through it could land on its Enter. #434: the map reads under the floor 5 and 10 prompts too
# (ParallelModePromptOverMap.png, ParallelModeExtremeOverMap.synthetic.png): live (#852) the floor 5 one rose over the
# map once the boss was beaten, before the run's Victory, and a tap through it could land on its Confirm.
COVERS = {"MirrorMap": ("GiftGet", "HiddenBattle", "ParallelModePrompt", "ExtremeModePrompt")}
# Windows that hide a page's anchor where the action's own taps close them anyway: they pass its guard as its page.
# #309: an event's GET! windows, over its page or the map it ends on, close on any tap, the text taps on the dead corner too.
TAPPED_THROUGH = {"Event": ("GiftGet",)}
# The page an action's page gives way to, looked for after its own and its TAPPED_THROUGH windows: seen, the page is gone
# without the 1 s look again (#511). MirrorMap hits under the GET! windows an event ends with too: GiftGet first.
ENDS_ON = {"Event": ("MirrorMap",)}


def page_guard(context, home, image=None):
    """Before a tap: a screenshot that still shows home (MirrorHub's node for the action's page) or one of its
    TAPPED_THROUGH windows; PageEnded at once on the page it ends on (ENDS_ON); else PageGone.

    ADR 0007, #118: an action that taps on for long checks its page first, so a screen changed under it is
    handed back to MirrorHub at once instead of tapped blind until the action gives up. A miss is looked at
    again for up to 1 s: a page fading or a dialog dropping in can hide its anchor for a moment.
    A global popup reads through to the page under it (maatools: the title's nodes hit under RetryCountdown.png), so
    one of POPUPS showing is the page gone too: MirrorHub answers it first. So is one of home's COVERS.
    image: a screenshot just taken, looked at first.
    """
    pages, ends = (home, *TAPPED_THROUGH.get(home, ())), ENDS_ON.get(home, ())

    def shown(im):
        page = on_page(context, im, *POPUPS, *COVERS.get(home, ()), *pages, *ends)
        if page in ends:
            raise PageEnded(home)
        return page in pages

    if image is not None and shown(image):
        return image
    image = until(context, shown, timeout=1.0)
    if image is None:
        raise PageGone(home)
    return image


def hub_name(context):
    """The hub of the task under way, for the log: the first node down its entry's next chain that lists TaskDone, as
    every hub does (#364). MirrorDungeon's is MirrorHub, ExpLuxcavation's ExpHub (live-1 F4), past the pass page's hub,
    which lists no TaskDone (#429): the chain goes on through the first next that has a next of its own, not a hub's
    Stuck node. The entry itself is not one, though ChargeEnkephalin's next list also names TaskDone (a count of 0
    ends there)."""
    entry = name = TASK.get("entry") or "MirrorDungeon"
    for _ in range(8):
        data = context.get_node_data(name) or {}
        nexts = [n["name"] for n in data.get("next", [])]
        if "TaskDone" in nexts and name != entry:
            return name
        if not (nexts := [n for n in nexts if n != "TaskDone" and (context.get_node_data(n) or {}).get("next")]):
            break
        name = nexts[0]
    return "the hub"


def hands_back(run):
    """An action's run(): PageGone ends it with True, for the task's hub (MirrorHub, ExpHub, ...) to look at the screen
    now up (#118). SettingsError (settings that do not load, as when current_run makes the run plan up after a restart
    mid-run) ends it through the stop procedure, as any bad settings do (#668)."""
    @functools.wraps(run)
    def wrapped(self, context, argv):
        try:
            return run(self, context, argv)
        except PageGone as e:
            log(f"{type(self).__name__}: {e} is gone: back to {hub_name(context)}")
            return True
        except SettingsError as e:
            return stop(context, str(e))
    return wrapped


def grid_moved(before, after):
    """Whether the gift search grid shows other gifts: a tab switched, or a scroll went somewhere."""
    return np.abs(after[228:625, 85:775].astype(int) - before[228:625, 85:775].astype(int)).mean() >= 2


def moved(before, after):
    """Whether any 40x40 block of the screen changed by more than 8 levels: a tap took (#58)."""
    return bool((np.abs(recovery.thumb(before) - recovery.thumb(after)) > 8).any())


def swipe(context, x1, y1, x2, y2, ms=500, wait=1.0):
    context.tasker.controller.post_swipe(x1, y1, x2, y2, ms).wait()
    time.sleep(wait)


def scroll(context, x, y, dx, dy, ignored=None):
    """Drag the content under (x, y) by (dx, dy) px and let go without a fling (spec 07).

    The game's drag threshold eats the first move, so the finger first moves 10 px and rests 0.1 s (a move
    right after it can be eaten too), then moves (dx, dy) in 20 px moves 10 ms apart. The game flings the content
    on with the speed the finger still has at the lift, decaying while it rests, so it rests SCROLL_HOLD s first.
    ignored(image) judges a screenshot taken as the rest starts: when it says the content did not follow the finger,
    nothing moves to fling, so the finger lifts at once and that screenshot is returned (#486). Else None, the
    screenshot's time taken out of the rest.
    """
    d = max(abs(dx), abs(dy), 1)
    lx, ly = x + round(10 * dx / d), y + round(10 * dy / d)
    press(context, [(x, y), (lx, ly), (lx + dx, ly + dy)], settle=0, dwell=0.1, pause=0.01, step=20)
    end = time.monotonic() + SCROLL_HOLD
    image = screen(context) if ignored else None
    stayed = image is not None and ignored(image)
    if not stayed:
        time.sleep(max(0.0, end - time.monotonic()))
    context.tasker.controller.post_touch_up().wait()
    return image if stayed else None


# Live 2026-10-18 (#114): with these moves (~1000 px/s) a 0.55 s rest left at most 1 px of fling in 126 drags of
# 50-300 px on the map, the team list and the gift grid, 0.62-0.77 s each (1 px and 0.73-1.25 s before);
# 0.5 s left 2 px, 0.4 s 6 px. Resting 0.05 s after the threshold move, 1 drag in ~200 lost a whole 20 px move.
# At ~330 px/s the fling was +1/+6/+19/+58/+176 px for 0.5/0.3/0.2/0.1/0 s.
SCROLL_HOLD = 0.55


def drag(context, points, settle=0.3, dwell=0.1, hold=0.0, pause=0.02, step=10):
    """One touch through points: down on the first, settle s, then step px moves pause s apart, dwell s on each point.

    Lifts on the last point after hold s; at once by default: a finger held on a battle skill opens its details.
    """
    press(context, points, settle, dwell, pause, step)
    time.sleep(hold)
    context.tasker.controller.post_touch_up().wait()


def press(context, points, settle, dwell, pause, step):
    """drag without its rest and lift: the finger goes down and moves through points, and stays down on the last."""
    ctl = context.tasker.controller
    ctl.post_touch_down(*points[0]).wait()
    time.sleep(settle)
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        n = max(1, max(abs(x1 - x0), abs(y1 - y0)) // step)
        for k in range(1, n + 1):
            ctl.post_touch_move(round(x0 + (x1 - x0) * k / n), round(y0 + (y1 - y0) * k / n)).wait()
            time.sleep(pause)
        if (x1, y1) != points[-1]:
            time.sleep(dwell)


def ocr(context, image, roi, only_rec=False):
    """Every OCR result in roi as (text, (x, y, w, h)); only_rec reads roi as one line, no text detection."""
    detail = context.run_recognition("ReadText", image, {"ReadText": {"recognition": "OCR", "roi": roi, "only_rec": only_rec}})
    return [(r.text, tuple(r.box)) for r in (detail.all_results if detail else [])]


def text(context, image, roi, only_rec=False):
    return " ".join(t for t, _ in ocr(context, image, roi, only_rec))


MAP_TITLE = [40, 85, 240, 35]  # "Exploring Floor 3", the map's top left


def map_floor(context, image):
    """The floor number the map's title shows; None when it is covered or unreadable.

    Swept 2026-10-19 over every 0.25 s from the 10 theme pack pulls of two runs: the last floor's number, a gap,
    the new one; never a third number. tests/screens/MapBoss.png reads "Floar 3". Swept 2026-11-25 over the 245 captures
    of tests/screens (#552), 3 of the hits synthetic: a number on the 33 the map's title shows on, dimmed behind the
    Dungeon Progress panel or a dialog too; none on the other 212.
    Lives here, not in map_actions, because stop_floors needs it and map_actions imports this module.
    """
    return floor_number(text(context, image, MAP_TITLE), r"fl[a-z]*")


def number(s):
    found = re.sub(r"\D", "", s)
    return int(found) if found else None


def address(context):
    return context.tasker.controller.info.get("adb_serial", "default")


def run_team(settings, team):
    """The team a run plays: the settings' team plus `list`, the gift list it uses, and `keyword`, its main keyword, which
    that list decides (spec 04 section 13)."""
    gift_list = resolve_list(team["gift_list"], settings["gift_lists"])
    return {**team, "list": gift_list, "keyword": main_keyword(gift_list)}


def options():
    """This task's options (task_options), as its start read them (TaskStart, #777): SettingsError when it read none."""
    if "options" not in TASK:
        raise SettingsError(["the task's options were not read at its start"])
    return TASK["options"]


def option(key, default):
    """This task's option key, as its start read it; default when it read none or not that one."""
    return TASK.get("options", {}).get(key, default)


def current_run(context):
    """The run plan; made up from settings, the task's options and the team queue when the agent restarted mid-run."""
    if "settings" not in RUN:  # a run plan, not just counters left by an action
        settings = load_settings(ROOT, need_team=True)
        run = options()
        # The weekly bonuses left when the run began are not known: the difficulty is known when both answers agree.
        began = {run_start.run_difficulty(run["difficulty"], left, run["target_floor"]) for left in (0, 1)}
        difficulty = began.pop() if len(began) == 1 else None
        team, known = resumed_team(settings, difficulty)
        RUN.update(settings=settings, team=run_team(settings, team), difficulty=difficulty, planned=known)
        # The guard turns left are unknown after a restart: they count as used up (spec 03 section 8).
        how = "from the team queue" if known else "assumed: the team queue does not tell the run's team"
        log(f"no run plan in memory: team {team['name']!r} {how}, difficulty {difficulty or 'unknown'}, no guard turns")
    return RUN


# Stuck detection, recovery and the stop procedure (spec 06).
def stuck(reason, level=1, still=False):
    """Hand the screen being handled to recovery: the hub's Stuck node picks it up next (MirrorHub's Recover, a daily
    hub's DailyRecover). level: the least recovery level it starts at. still: the screen stood still (the watchdog), so
    L1 checks whether the game is frozen (#960).

    Returns True, for the action to return: its [JumpBack] leads to the hub.
    """
    log(f"stuck: {reason}")
    STUCK["flag"] = (None, level, reason)  # StuckFlag fills in the screen type
    STUCK["still"] = still
    return True


def done(reason):
    """This task has nothing left to do (#364): TaskDone, next on the hub, ends it a success and the client's list goes
    on. Not the stop procedure: no evidence, no runs.jsonl line, no webhook.

    Returns True, for the action to return: its [JumpBack] leads to the hub.
    """
    log(f"done: {reason}")
    TASK.update(done=reason, ended=True)
    return True


def run_line(run, outcome, hard, floors, bonuses=0):
    """This run's runs.jsonl line (spec 06 執行記錄). floors: the floors passed; None when not read (stop_floors), and
    target_reached is None then too."""
    team = run["team"] if run.get("planned") else None
    counts = STUCK["ladder"].counts
    target = option("target_floor", 5)
    return {
        "start": run.get("start"), "end": settlement.now(),
        "team": team and team["id"], "team_name": team and team["name"],
        "difficulty": None if hard is None else "hard" if hard else "normal", "weekly_bonus": bonuses,
        "target": target, "floors": floors, "target_reached": settlement.target_reached(floors, target),
        "result": outcome, "l1": counts[1], "l2": counts[2], "l3": counts[3],
        **({"gift_search": run["gift_search"]} if "gift_search" in run else {}),
    }


def stop_floors(context):
    """The floors a stopped run passed, for run_line; None when they cannot be read.

    From the theme pack page's floor, less one; a run the bot began (it has a start) that saw no such page passed none.
    A run picked up before its next theme pack page (#552) stands on the floor the map's title shows on the screen now,
    else on the last one the map or the entry page showed (RUN["shown_floor"]): it passed the floors before it, so
    the same number as a run that saw the page. A floor 1 passed none, a real 0.
    """
    if "floor" in RUN or "start" in RUN:
        return max(RUN.get("floor", 1) - 1, 0)
    try:
        shown = map_floor(context, screen(context))
    except RuntimeError as e:  # no screenshot: the line is written all the same
        log(f"the floor was not read: {e}")
        shown = None
    floor = RUN.get("shown_floor") if shown is None else shown
    return None if floor is None else max(floor - 1, 0)


def stop(context, reason, line=None, whole_list=False):
    """The stop procedure (spec 06 停止程序): evidence, a `stop` line in runs.jsonl, the webhook.

    line is this run's line when the caller knows it better (Settle); otherwise one is made up from the run plan, in a
    Mirror Dungeon task that stops before it touched the run too, unless it ended one already (#436). whole_list: an account-level stop (maintenance,
    an outdated client, root on in the emulator, a download or the terms with their auto setting off, an update that keeps
    coming back), which every later task would meet too: post_stop then empties the client's queue (#364). Returns False, for the action to
    return: that ends the task.
    """
    log(f"stop: {reason}")
    if coded := code_line(reason):  # the settings window's sentence for it (#881)
        log(coded)
    TASK["ended"] = True
    if line is None and TASK.get("entry") == "MirrorDungeon" and not TASK.get("settled"):
        try:
            current_run(context)
        except SettingsError as e:
            log(f"no runs.jsonl line: {e}")
    if line is None and "settings" in RUN:
        line = run_line(RUN, "stop", RUN.get("floor_hard", RUN.get("difficulty") == "hard"), stop_floors(context))
    if line:
        settlement.append_run(ROOT, line)
    folder = ROOT / "logs" / "evidence" / settlement.now().replace(":", "-")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for i, image in enumerate([*SCREENS, screen(context)]):  # the last one: the screen now
            (folder / f"{i:02}.png").write_bytes(recovery.png(image))
        (folder / "agent.log").write_text("\n".join(LOG) + "\n", encoding="utf-8")
        log(f"evidence: {folder}")
    except OSError as e:
        log(f"evidence not saved: {e}")
    if url := option("webhook_url", None):
        body = json.dumps({**(line or {}), "reason": reason, "evidence": str(folder)}, ensure_ascii=False).encode()
        try:
            urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"}), timeout=10).close()
            log("webhook sent")
        except (OSError, ValueError) as e:
            log(f"webhook failed: {e}")
    if whole_list:
        log("account-level stop: the rest of the task list is cancelled")
        STUCK["halted"] = reason  # post_stop cancels the list the runner posted up front; a caller that posts one task
        # at a time (MaaDebugger) is not reached by it
        context.tasker.post_stop()
    return False


def rebuild_entry(context, entry):
    """The task's entry node again, from the bundle the update just loaded (#772). A task posted with an override of its
    entry node has that node, next included, built from the bundle loaded at the post: after a reload the task would go
    on from the old pipeline's next."""
    node = context.tasker.resource.get_node_data(entry)
    if node:  # none: the reload failed and left no bundle, and the task fails at its next node anyway
        context.override_pipeline({entry: node})


@AgentServer.custom_action("TaskStart")
class TaskStart(CustomAction):
    """A task's entry node (#364, ADR 0010): a task list runs its tasks on one agent, so what the last task left in
    memory goes: its Ladder, the watchdog, the screens kept for evidence, this task's runs and restarts. The run goes too
    once the last task ended (done, stop); one the client interrupted stays for the same task, which picks it up (#362 D3).
    The failed game restarts in a row and the update restarts (STUCK restarts, updates) still count per bot launch. After
    an account-level stop this launch the task fails here, before any tap, evidence or webhook (#362 D8): it would meet
    the same screen.

    Then, before any tap, it reads the task's options from the settings file (TASK["options"], #777, #813): what
    options() gives every reader. Settings that do not load leave the task to unread. A file still at an older version
    logs its migration's note first (settings.NOTES). A subclass's own start goes on from begin(). An update before them
    that reloaded the bundle (#772) hands the task its entry node from the new one (rebuild_entry)."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        if STUCK["halted"]:
            log(f"skip: account-level stop earlier this launch ({STUCK['halted']}): {argv.node_name} not run")
            return False
        if TASK.get("ended", True) or TASK.get("entry") != argv.node_name or "settings" not in RUN:
            RUN.clear()
        else:
            log(f"the last {argv.node_name} was interrupted: its run is picked up")
        TASK.clear()
        TASK.update(runs=0, done=None, entry=argv.node_name, ended=False)
        STUCK.update(node=None, kind=None, flag=None, still=False, watch=recovery.Watchdog(), ladder=recovery.Ladder())
        SCREENS.clear()
        log(f"task {argv.node_name} started")
        # before the line below: it names the package this task runs on
        if resource_update.update(data_dir().parent, log, context.tasker):
            rebuild_entry(context, argv.node_name)
        log(resource_package.log_line(data_dir().parent))
        if argv.node_name == "MirrorDungeon" and (note := migrate_cursor(ROOT, address(context))):
            log(note)
        # an older file's note (where its options come from now, #813) is logged also when the file then fails a check
        notes = []
        try:
            settings = load_settings(ROOT, notes=notes)
        except SettingsError as e:
            settings, load_error = None, e
        for note in notes:
            log(note)
        if settings is None:
            return self.unread(context, load_error)
        values = task_options.read(settings, argv.node_name)
        log(task_options.line(values))
        TASK["options"] = values  # the stop procedure's webhook from here on
        return self.begin(context, argv, settings)

    def unread(self, context, error):
        """The settings did not load, so the task has no options; it goes on, as before it read them: MirrorDungeon's
        PlanRun fails it when it loads the settings itself, and a task with no options of its own takes the defaults
        (allowed, no webhook)."""
        return True

    def begin(self, context, argv, settings):
        """The task's own start once its options are read. MirrorDungeon fails on a target floor past 5 its teams cannot
        play (task_options.target_floor_errors), as PlanRun fails it on bad settings."""
        if argv.node_name != "MirrorDungeon":
            return True
        if errors := task_options.target_floor_errors(TASK["options"], settings):
            log(f"stop: {task_options.OptionsError(errors)}")
            return False
        return True


# A hub's own steps, no screen: the watchdog keeps the screen handled before them. The hubs themselves are found by
# their next list, which names the Stuck node (StuckFlag). ChargePanel and the pass missions' claims repeat on the same
# picture on purpose (a window that stays open after Confirm, a row to claim after a row): a count of them is not a stuck,
# so each bounds itself (ChargePanel's reads and Cancels, the claims' max_hit).
PASS_NODES = ("BattleHUD", "BattleHUDLost", "HubText", "HubTextLost", "ExpText", "ExpTextLost", "ChargePanel",
              "PassDailyClaim", "PassWeeklyClaim", "PassSeasonalClaim", "PassSeasonalEndClaim")


@AgentServer.custom_recognition("StuckFlag")
class StuckFlag(CustomRecognition):
    """A hub's Stuck node (MirrorHub's Stuck, ExpStuck, AssembleStuck ...): watches every screen the hub hands out, hits while
    a stuck waits for recovery.

    It runs first on each pass of a hub, so the task's last node is the screen just
    handled and argv.image what it left: the watchdog, the evidence and the run time limit work from them. A pass with
    no node handled since the last one may read the foreground (Away): the game out of front for a while starts a stuck
    at L3, sooner than the hub's timeout (#530).
    """

    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        ids = argv.task_detail.node_id_list
        now = time.monotonic()
        if ids and ids[-1] != STUCK["node"]:
            STUCK["node"] = ids[-1]
            STUCK["away"].handled(now)
            node = context.tasker.get_node_detail(ids[-1])
            if node and node.name not in ("MirrorDungeon", "GlobalStuck", argv.node_name, *PASS_NODES) and not self.hub(context, node.name, argv.node_name):
                self.see(node.name, argv.image)
            # A clear inside PickThemePack would erase the recognition get_node_detail loads eagerly (#999). Cleared on
            # the first new node read after the pack, whatever it is: a recovery right after ThemePack would otherwise
            # carry the clear into a later run's floor 1.
            if (floor := TASK.pop("cache_clear_floor", None)) is not None:
                if context.tasker.clear_cache():
                    log(f"floor {floor}: cleared MaaFramework's runtime cache")
                else:
                    log(f"floor {floor}: MaaFramework could not clear its runtime cache")
        elif not STUCK["flag"] and STUCK["away"].due(now) and (why := STUCK["away"].read(foreground(context), now)):
            self.away(why, argv.image)
        if STUCK["flag"] and STUCK["flag"][0] is None:
            STUCK["flag"] = (STUCK["kind"], *STUCK["flag"][1:])  # reported by the action of the node just handled
        return flag_hit() if STUCK["flag"] else None

    @staticmethod
    def hub(context, name, stuck_node):
        """Whether the node is a hub, not a screen: its next list holds this Stuck node."""
        return stuck_node in next_names(context, name)

    @staticmethod
    def away(why, image):
        """The game out of front while the hub recognised nothing: a stuck at L3, as Recover gives a hub timeout with the
        game out of front (#86), on the same screen type, and its screen kept in logs/unknown/ as a timeout keeps it."""
        keep_unknown(image)
        reason = f"nothing recognised; {why}"
        log(f"stuck: {reason}")
        STUCK["flag"] = (nothing_recognised(), 3, reason)

    @staticmethod
    def see(kind, image):
        STUCK["kind"] = kind
        SCREENS.append(image)
        STUCK["ladder"].progress(kind)
        STUCK["restarts"].progress(kind)
        if STUCK["flag"]:
            return
        if kind == "Downloading":  # the game is away; the floor gets its whole time once the download is done
            restart_floor_clock()
        if why := STUCK["watch"].see(kind, recovery.thumb(image), time.monotonic()):
            stuck(f"{kind}: {why}", still=why.startswith(recovery.STILL))
        elif recovery.over_time(kind, RUN.get("deadline"), time.time()):
            RUN.pop("deadline")  # once a floor: the next floor starts the clock again
            stuck(f"floor {RUN.get('floor', '?')} over its time limit", level=2)


AgentServer.custom_recognition("HubText")(hub_text.HubText)


@AgentServer.custom_recognition("GameAway")
class GameAway(CustomRecognition):
    """GoHome's HomeGameAway: hits when another app (the launcher, the Play Store) or no window has the focus, so the
    game is started without waiting for a hub timeout (#365). Not when the front package cannot be read."""

    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        app = foreground(context)
        return flag_hit(app=app) if app not in (None, recovery.GAME) else None


@AgentServer.custom_recognition("LuxCountMode")
class LuxCountMode(CustomRecognition):
    """Hits when the Luxcavation task LuxStart began runs in count mode (#431): ExpCountMode, which skips the pass page."""

    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        return flag_hit() if RUN["lux"]["mode"] == "count" else None


@AgentServer.custom_action("StopTask")
class StopTask(CustomAction):
    """End the task a failure through the stop procedure (evidence, log, webhook); the param says why. Not the whole list:
    the next task of the client's list starts from its own GoHome."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        return stop(context, of_node(argv.node_name, f"{argv.node_name}: {param(argv.custom_action_param, '')}"))


# GoHome's nodes with a max_hit: MaaFramework counts their hits for the whole task, so each go_home() and each L3
# (restart_game) clears them (#937 review: a task runs GoHome two or three times, and the back arrow brings it home
# without an L3, so the 5 back keys of its first GoHome were gone in the next).
GO_HOME_MAX_HIT = ("HomeBack", "HomeBackArrow", "HomeGameAway", "HomeWindowTab", "HomeMirror", "HomeProgressPanel")


def go_home(context):
    """Run the GoHome task here (spec 01), its limited nodes counted afresh: True once it ended on the main window
    (HomeReached), False when it did not (GoHome has run the stop procedure itself). Not the task's status: a sub-task
    that stopped the tasker (Halt in a battle) ends succeeded too (#514)."""
    for node in GO_HOME_MAX_HIT:
        context.clear_hit_count(node)
    detail = context.run_task("GoHome")
    last = detail and detail.node_id_list and context.tasker.get_node_detail(detail.node_id_list[-1])
    return bool(last and last.name == "HomeReached")


def restart_game(context, reason, kind=None):
    """L3 outside the mirror's Ladder (spec 06), for GoHome's HomeLost and the daily hubs' DailyRecover: RecoverL3 within
    the task's L3_PER_TASK that went through (one that did not is not counted, as Ladder.failed uncharges the run) and the
    launch's Restarts, then GoHome's back keys, game starts and Window tab taps count afresh and the game state is
    forgotten. kind: the screen type the game is stuck on; None for HomeLost, which no hub read. True once RecoverL3
    ran, through or not (GoHome goes on from wherever it left the game); False after the stop procedure, its own or the
    one of a Halt inside RecoverL3 (DeviceRooted)."""
    if TASK.get("l3", 0) >= recovery.L3_PER_TASK:
        return stop(context, Reason(f"{reason}; game restarted {recovery.L3_PER_TASK} times this task", "Stuck"))
    if why := STUCK["restarts"].attempt(kind):
        return stop(context, Reason(f"{reason}; {why}", "Stuck"))
    log(f"recovery L3: {reason} (restart {STUCK['restarts'].in_a_row} of {recovery.L3_FAILED_IN_A_ROW} in a row, "
        f"{TASK.get('l3', 0) + 1} of {recovery.L3_PER_TASK} this task)")
    detail = context.run_task("RecoverL3")
    if STUCK["halted"]:  # as Recover's
        return False
    if detail and detail.status.succeeded:
        TASK["l3"] = TASK.get("l3", 0) + 1
    else:
        log("L3 did not go through")
    for node in GO_HOME_MAX_HIT:
        context.clear_hit_count(node)
    forget_game_state()
    return True


@AgentServer.custom_recognition("StuckWaiting")
class StuckWaiting(CustomRecognition):
    """GoHome's HomeFrozen: hits while a stuck waits for recovery. In GoHome only tap_then's dead taps on the title raise
    one (#506). Not StuckFlag: GoHome feeds no watchdog."""

    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        return flag_hit() if STUCK["flag"] else None


@AgentServer.custom_action("HomeFrozen")
class HomeFrozen(CustomAction):
    """GoHome on a game frozen on the title (#506): restart it (restart_game); GoHome goes on from the new title."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        _, _, reason = STUCK["flag"]
        STUCK["flag"] = None
        return restart_game(context, reason)


def stays_unknown(context, node):
    """Whether the node hits on the screens its hub knows nothing of (its recognition is StaysUnknown)."""
    reco = context.get_node_data(node)["recognition"]
    return reco["type"] == "Custom" and reco["param"]["custom_recognition"] == "StaysUnknown"


def hub_knows(context, hub, node):
    """A done(image) for until(): one of the nodes of hub's next list but node hits, a screen the hub knows besides it.
    Not a StaysUnknown node (#937): its screen is one the hub does not know, and its look would wait out its own
    timeout inside this one."""
    known = [n for n in next_names(context, hub) if n != node and not stays_unknown(context, n)]
    return lambda image: any(seen(context, image, n) for n in known)


@AgentServer.custom_recognition("StaysUnknown")
class StaysUnknown(CustomRecognition):
    """Hits once none of the hub's other screens (the nodes of its next but this one; param {"hub", "timeout": s}) shows
    on a screenshot for timeout s. GoHome's back key (HomeBack) waits out a moment no template reads this way: the
    title's glitch warps the whole picture for about 1 s (#495; live 2026-11-08, 3 glitches of 0.9-1.3 s, NavTitle
    0.51-0.61). A screen that shows in the meantime is the hub's next pass, not the back key's.
    "on": a node that must hit on a screenshot taken after the wait; the hit is its box, for the action to tap
    (HomeBackArrow's BackArrow, #937)."""

    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        p = json.loads(argv.custom_recognition_param)
        if until(context, hub_knows(context, p["hub"], argv.node_name), timeout=p["timeout"]) is not None:
            return None
        if "on" not in p:
            return flag_hit()
        found = seen(context, screen(context), p["on"])
        return CustomRecognition.AnalyzeResult(box=found.box, detail={"on": p["on"]}) if found else None


@AgentServer.custom_action("HomeLost")
class HomeLost(CustomAction):
    """GoHome's on_error (#362 D4): 60 s of nothing known, or the back key used up; HomeConnecting's, its param saying why
    (#540). The game is restarted (restart_game) and GoHome goes again from the title; once the restarts are used up, the
    stop procedure ends the task."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        return restart_game(context, param(argv.custom_action_param) or "the main window was not reached")


@AgentServer.custom_action("HomeMirror")
class HomeMirror(CustomAction):
    """GoHome on the mirror's map (HomeMirror, #958) or its Dungeon Progress panel, whatever lies under it
    (HomeProgressPanel, #991): L2's way out (RecoverL2), which pauses the run and lands on the main window. GoHome goes
    on from wherever it left the game: HomeReached, or the node's second try."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        detail = context.run_task("RecoverL2")
        through = detail and detail.status.succeeded
        log(f"{argv.node_name}: {'run paused (To Window)' if through else 'To Window did not go through'}")
        return True


@AgentServer.custom_action("DailyRecover")
class DailyRecover(CustomAction):
    """A daily hub's Stuck node (#440, spec 06): the daily pages have L3 only. A stuck that starts at L3, a game frozen on
    the main window (tap_then), restarts the game; GoHome takes it to the main window and the node's next goes back to its
    hub, whose taps count afresh (two dead taps are MailOpen's whole max_hit): the task's own flow, TASK and the run's plan
    kept, the game state forgotten as after any recovery. Any other stuck ends the task through the stop procedure, the
    param saying why."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        kind, level, reason = STUCK["flag"]
        STUCK["flag"] = None
        if level < 3:
            return stop(context, Reason(f"{argv.node_name}: {param(argv.custom_action_param, '')}", "Stuck"))
        if not restart_game(context, reason, kind):
            return False
        hub = context.get_node_data(argv.node_name)["next"][0]["name"]
        for node in next_names(context, hub):
            context.clear_hit_count(node)
        return go_home(context)


@AgentServer.custom_action("GoHomeRun")
class GoHomeRun(CustomAction):
    """A daily task's first step, after its TaskStart: the main window, wherever the last task left the game."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        return go_home(context)



@AgentServer.custom_recognition("DoneFlag")
class DoneFlag(CustomRecognition):
    """TaskDone, on every task's hub: hits once an action found nothing left to do (done); its empty next ends the task
    a success (#364)."""

    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        return flag_hit(done=TASK["done"]) if TASK["done"] else None


def ocr_texts(context, image, node):
    """Every text the OCR node read on image, hit or not."""
    return [t for t, _ in node_results(context, image, node)]


@AgentServer.custom_action("Recover")
class Recover(CustomAction):
    """Run the recovery level the Ladder gives (Pipeline RecoverL1-3), or stop (spec 06).

    MirrorHub's timeout (GlobalStuck, no flag set) counts as a stuck on the last screen handed out.
    A level that does not go through climbs straight to the next one.
    """

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        unknown = STUCK["flag"] is None  # MirrorHub's own timeout: a screen it has no node for
        flag = STUCK["flag"] or (nothing_recognised(), 1, "MirrorHub recognised nothing for 60 s")
        still = unknown or STUCK["still"]  # a screen that stood still: L1 checks it for a frozen game (#960)
        STUCK["flag"], STUCK["still"] = None, False
        if unknown:  # also during a download: its progress screen is one to have a capture of
            keep_unknown(screen(context))
        if STUCK["watch"].held(time.monotonic()):
            log(f"{flag[2]}: a download is under way, waiting")
            return True
        kind, start, reason = flag
        if unknown and (app := foreground(context)) not in (None, recovery.GAME):
            # #86: the Play Store, the home screen, or a game whose window never took focus (live, black 5 min after
            # an update): the back key and To Window do nothing there, so the game is restarted at once.
            start, reason = 3, f"{reason}; {recovery.not_in_front(app)}"
        while True:
            level, why = STUCK["ladder"].stuck(kind, start, STUCK["restarts"])
            if level is None:
                return stop(context, Reason(f"{reason}; {why}", "Stuck"))
            log(f"recovery L{level}: {reason}")
            before = screen(context) if level == 1 and still else None
            detail = context.run_task(f"RecoverL{level}")
            if STUCK["halted"]:  # the restarted game showed what ends the list (DeviceRooted's Halt): it has run stop()
                return False
            if detail and detail.status.succeeded:
                if before is not None and back_key_ignored(context, before):
                    log(f"L1: the back key did not change the frozen screen, the same to the pixel {recovery.FROZEN_LOOK} s "
                        "after RecoverL1: L3")
                    start, reason = 3, f"{reason}; the back key did not change the frozen screen"
                    continue
                break
            log(f"L{level} did not go through")
            STUCK["ladder"].failed(level)
        forget_game_state()
        return True


def back_key_ignored(context, before):
    """After RecoverL1: whether every screenshot for recovery.FROZEN_LOOK s is the very same as before its back key, a
    frozen game (#960). Not while the task is stopping: until() then ends at once and tells nothing about the game."""
    changed = until(context, lambda image: not np.array_equal(image, before), timeout=recovery.FROZEN_LOOK)
    return changed is None and not context.tasker.stopping


def nothing_recognised():
    """The screen type of a stuck on a screen no node recognised: the last one handed out, then nothing. Any screen a hub
    hands out after it gets past it."""
    return f"{STUCK['kind']}, then nothing recognised"


def keep_unknown(image):
    """Keep a screen no node recognised in logs/unknown/ (recovery.keep_capture); the line names the floor it was on (#848)."""
    stamp = settlement.now().replace(":", "-")
    try:
        recovery.keep_capture(ROOT, "unknown", image, stamp, recovery.UNKNOWN_KEEP)
        log(f"unknown screen kept in logs/unknown/{stamp}.png (floor {RUN.get('floor') or '?'})")
    except OSError as e:
        log(f"unknown screen not saved: {e}")


def keep_floor_capture(kind, floor, image):
    """Keep image in logs/floors/<time>-floorNN-<kind>.png (#848): kind is "pack" (the theme pack page), "map" or
    "settlement" (the Exploration Reward window). Only in a run whose target is above 5; a page from floor
    recovery.FLOOR_FROM on, the window on any floor; each kind once a floor, the first time the action sees it. floor None
    (not read since the agent restarted): none. floor may be a function that reads it, called only in such a run, so a
    run with a target of 5 spends no read on it. Only recorded: nothing is decided from it."""
    if option("target_floor", 5) <= 5:
        return
    if callable(floor):
        floor = floor()
    if floor is None or (kind != "settlement" and floor < recovery.FLOOR_FROM):
        return
    seen = RUN.setdefault("stills", set())
    if (floor, kind) in seen:
        return
    seen.add((floor, kind))  # a failed save too: a full disk logs once a page, not at every look
    stamp = f"{settlement.now().replace(':', '-')}-floor{floor:02}-{kind}"
    try:
        recovery.keep_capture(ROOT, "floors", image, stamp, recovery.FLOOR_KEEP)
        log(f"floor {floor} {kind}: screen kept in logs/floors/{stamp}.png")
    except OSError as e:
        log(f"floor {floor} {kind}: screen not saved: {e}")


def foreground(context):
    """The package in front (recovery.focused_package), None when it cannot be read (not an adb controller, a failed
    shell job)."""
    job = context.tasker.controller.post_shell("dumpsys window").wait()
    try:  # a failed job may still hand out the last command's output
        return recovery.focused_package(job.get()) if job.succeeded else None
    except RuntimeError:
        return None


def forget_game_state():
    """The game came back from a recovery or a restart: drop the streak, the battle clock and the map retries.

    A shop visit keeps the rest of RUN["shop"] (what it paid for or tapped, Shop lists it) but not fuse_scanned: a fuse
    page that made none may have been a game that took no tap (#459), so the next round reads it again."""
    STUCK["watch"].reset()
    STUCK["taken"].clear()
    for key in ("turn", "battle_start", "map_misses", "event_tried", "map_plan", "map_entered"):
        RUN.pop(key, None)
    RUN.get("shop", {}).pop("fuse_scanned", None)
    RUN["resumed"] = True


def run_continued():
    """Whether this agent process did not see the run's floor from its theme pack on: a restart or a recovery since (#379)."""
    return bool(RUN.get("resumed")) or "floor" not in RUN


def restart_floor_clock():
    """The floor time limit starts over (spec 06 每層超時); only in a run the bot started, which has floor_limit."""
    if "floor_limit" in RUN:
        RUN["deadline"] = time.time() + RUN["floor_limit"]


def allowed(key):
    """The task's option key (auto_accept_terms, auto_download, keep_dismissed_screens); on, the default, when the task
    read no options."""
    return option(key, True)


def dismissed_due(node, now):
    """Whether the node's screen goes to logs/dismissed/ at time.monotonic() now (run.keep_dismissed_screens): a GAPPED
    node once per DISMISSED_GAP."""
    gap = DISMISSED_GAP if node in GAPPED else 0
    return allowed("keep_dismissed_screens") and now - DISMISSED_AT.get(node, -gap) >= gap


def keep_dismissed(node, image, now):
    """Keep image in logs/dismissed/ under the time and node (#244), a GAPPED node's gap starting at now; a full disk is
    logged, not raised, so the screen is still answered, and starts no gap."""
    stamp = f"{settlement.now().replace(':', '-')}-{node}"
    try:
        recovery.keep_capture(ROOT, "dismissed", image, stamp, recovery.DISMISSED_KEEP)
    except OSError as e:
        log(f"{node}: screen not saved: {e}")
        return
    if node in GAPPED:
        DISMISSED_AT[node] = now
    log(f"{node}: screen kept in logs/dismissed/{stamp}.png")


DISMISSED_AT = {}  # node name -> time.monotonic() of its last kept screen (GAPPED nodes only)
DISMISSED_GAP = 60  # seconds: a node that keeps coming back is kept once per gap
# Kept at most once per gap, every other node each time: RetryPopup comes back on a dropped link; a floor 5/10 prompt
# whose button does not read is looked at again every 1.5 s (ParallelPrompt), and so is a Hidden Battle window a Skip
# did not close (#850). Each would fill the folder with itself.
GAPPED = {"RetryPopup", "ParallelModePrompt", "ExtremeModePrompt", "HiddenBattle"}


def popup_button(detail):
    """The text of the button PopupButton recognised: its PopupButtonText sub-result, which the And already read."""
    for sub in getattr(detail.best_result, "sub_results", []):
        if sub.name == "PopupButtonText" and sub.best_result:
            return sub.best_result.text
    return ""


@AgentServer.custom_action("DismissShot")
class DismissShot(CustomAction):
    """Keep the screen in logs/dismissed/ (run.keep_dismissed_screens), then close it (#244): the back key with
    {"back": true}, else a tap on the recognised box. File name: time and node, so what the bot closed can be told later.
    RetryPopup: one screen per DISMISSED_GAP, or a dropped link fills the folder with one popup (GAPPED).
    "until": a node that hits once the popup is gone (the main window's lit tab under the Mailbox); every 0.2 s, at
    most "timeout" s, until it hits and the popup's own node misses, instead of a post_delay (#258).
    "known": a hub; every 0.2 s, at most "timeout" s, until one of its other screens shows (hub_knows), instead of a
    post_delay (HomeBack, #58).
    """

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        p = param(argv.custom_action_param) or {}  # "null" when the node sets none
        now = time.monotonic()
        keep = dismissed_due(argv.node_name, now)
        popup = argv.node_name == "PopupButton"
        image = screen(context) if keep or popup else None  # one capture for the kept screen and the popup's text
        if keep:
            keep_dismissed(argv.node_name, image, now)
        if popup:  # what was closed, e.g. the previous session's "Please claim your rewards" (#382)
            log(f"popup: {text(context, image, DIALOG_TEXT)!r}: pressed {popup_button(argv.reco_detail)!r}")
        began = time.monotonic() if "until" in p or "known" in p else None
        if p.get("back"):
            back(context)
        else:
            context.tasker.controller.post_click(*box_centre(argv.box)).wait()
        if "until" in p:
            def closed(im):
                return seen(context, im, p["until"]) is not None and seen(context, im, argv.node_name) is None
            log_change(argv.node_name, until(context, closed, timeout=p["timeout"]), began)
        if "known" in p:  # a screen may change into one the hub does not know (the map's panel, #958): not "no change"
            log_change(argv.node_name, until(context, hub_knows(context, p["known"], argv.node_name),
                                             timeout=p["timeout"]), began, f"no screen {p['known']} knows")
        return True


@AgentServer.custom_action("ConfirmDownload")
class ConfirmDownload(CustomAction):
    """Confirm the title's download dialog (the matched button), then hold the stuck detection until its progress
    screen (Downloading, a waiting screen) is up. The floor's clock starts over: the download takes the game away (#86).
    """

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        if not allowed("auto_download"):
            return stop(context, Reason("the game asks to download data: run.auto_download is off", "DownloadOff"),
                        whole_list=True)
        context.tasker.controller.post_click(*box_centre(argv.box)).wait()
        STUCK["watch"].hold(time.monotonic(), recovery.DOWNLOAD_HOLD)
        restart_floor_clock()  # live 2026-10-21: 32 min of download would trip it, and L3 mid-download
        log(f"download confirmed: nothing counts as stuck for {recovery.DOWNLOAD_HOLD // 60} min")
        return True


UPDATE_RESTARTS = 2  # game restarts for update notices per bot launch: one that keeps coming back stops the bot


@AgentServer.custom_action("AcceptUpdate")
class AcceptUpdate(CustomAction):
    """Press the game's own update notice (UpdateDialog), then restart the game: it closes itself or goes back to the
    title, and the download dialog comes up there (ConfirmDownload). Not a stuck: no recovery level is charged."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        if not allowed("auto_download"):
            return stop(context, Reason("the game has an update: run.auto_download is off", "UpdateOff"), whole_list=True)
        if STUCK["updates"] >= UPDATE_RESTARTS:
            return stop(context, Reason(f"the game asked for an update {UPDATE_RESTARTS + 1} times since the bot started",
                                      "UpdateRepeats", times=UPDATE_RESTARTS + 1), whole_list=True)
        STUCK["updates"] += 1
        context.tasker.controller.post_click(*box_centre(argv.box)).wait()
        log("game update accepted: restarting the game")
        time.sleep(3)  # kept (#58): the game takes the tap before it is stopped; once per game update, nothing to time
        detail = context.run_task("RecoverL3")
        if STUCK["halted"]:  # as Recover's
            return False
        if not (detail and detail.status.succeeded):
            log("the restart after the update did not reach the title")
        forget_game_state()
        return True


# The User Agreement's two "I agree." boxes (top-left of their inside, AGREE_SIZE square) and its Confirm, live 2026-10-21.
AGREE_BOXES, AGREE_SIZE = ((338, 452), (828, 452)), 19
AGREE_CONFIRM = (831, 513)


def agree_ticked(image, x, y):
    """A white tick in the box; unticked it is black inside (live: 0 % of its pixels over 150 grey, ticked 26-30 %).

    Read only once UserAgreement hit: on 6 other screens of tests/screens both boxes read ticked (test_title_dialogs).
    """
    return (image[y:y + AGREE_SIZE, x:x + AGREE_SIZE].mean(axis=2) > 150).mean() > 0.1


@AgentServer.custom_action("AcceptTerms")
class AcceptTerms(CustomAction):
    """Tick both boxes of the title's User Agreement, then Confirm once both read ticked (run.auto_accept_terms)."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        if not allowed("auto_accept_terms"):
            return stop(context, Reason("User Agreement: run.auto_accept_terms is off", "TermsOff"), whole_list=True)
        image = screen(context)
        for x, y in AGREE_BOXES:
            if not agree_ticked(image, x, y):
                image = tap_then(context, x + AGREE_SIZE // 2, y + AGREE_SIZE // 2, lambda i, x=x, y=y: agree_ticked(i, x, y))
                if image is None:
                    log("User Agreement: a box did not tick")
                    return True  # MirrorHub looks again
        if not all(agree_ticked(image, x, y) for x, y in AGREE_BOXES):
            return True
        tap(context, *AGREE_CONFIRM, wait=2)  # kept (#58, #258): once per game update, no log has one to time
        log("User Agreement accepted")
        return True


@AgentServer.custom_action("Halt")
class Halt(CustomAction):
    """Stop on a screen the bot must not act on (the maintenance notice, a client too old for the server, the root
    warning); the reason goes to the log and the webhook. An account-level stop: the whole task list ends."""

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        return stop(context, of_node(argv.node_name, f"{argv.node_name}: {param(argv.custom_action_param, '')}"),
                    whole_list=True)


# s after a taken tap that TapUntil's settle holds: a login's CONNECTINGs, GoHome's 60 s wait on each, and the gaps
# between them (#58). A title met later (a session expired) is tapped at once.
SETTLE_WITHIN = 120


@AgentServer.custom_action("TapUntil")
class TapUntil(CustomAction):
    """A Click node that waits for the page that follows instead of a post_delay (#115).

    Param: {"target": [x, y, w, h], "next": {"roi": [...], "expected": regex} or a list of them (any),
    "gone": {"roi": [...], "expected": regex}, "left": true, "until": node, "timeout": s (default 3), "lively": a node of
    recovery.LIVELY}; any of "next", "gone", "left" and "until", the first to hold ends it. The page it leaves may still
    read like itself for a moment; MirrorHub would act on it twice.
    gone: the node's own roi and expected (#254), for a page whose next one is not known or reads the same (ClaimPopup).
    left: the node's own recognition misses, for a node that is no OCR (a template: the daily pages' tabs and buttons).
    until: that node's recognition hits, for a next page a template knows. The Window tab glows on the old page before
    the main window comes, and that glow misses the tab's own template (#496).
    lively: the screen whose still wait is a dead tap (tap_then), HomeReached by default.
    settle: s; within SETTLE_WITHIN s of a taken tap of this node (a page came), and no recovery or restart since, a
    later hit first waits up to settle s for a page to come by itself or the node to miss, and taps only when neither
    does. The title between two CONNECTINGs of one login (#58): the game's own gap, which a tap there does not answer.
    No target: the node's box.
    """

    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        p = json.loads(argv.custom_action_param)
        x, y = box_centre(p.get("target", argv.box))
        nxt = p.get("next", [])
        pages = [shows(context, n["roi"], n["expected"]) for n in (nxt if isinstance(nxt, list) else [nxt])]
        if "gone" in p:
            pages.append(gone(context, p["gone"], screen(context)))
        if p.get("left"):
            pages.append(lambda im: seen(context, im, argv.node_name) is None)
        if "until" in p:
            pages.append(lambda im: seen(context, im, p["until"]) is not None)
        began = time.monotonic()
        if "settle" in p and began - STUCK["taken"].get(argv.node_name, -SETTLE_WITHIN) < SETTLE_WITHIN:
            if until(context, lambda im: any(page(im) for page in pages) or seen(context, im, argv.node_name) is None,
                     timeout=p["settle"]) is not None:
                log(f"{argv.node_name}: not tapped again, the screen moved on by itself (or a glitch hid it) after "
                    f"{time.monotonic() - began:.1f} s")
                return True
            log(f"{argv.node_name}: still up {p['settle']} s after its last tap was taken: tapped again")
            began = time.monotonic()
        image = tap_then(context, x, y, lambda im: any(page(im) for page in pages), timeout=p.get("timeout", 3),
                         lively=p.get("lively", "HomeReached"))
        if "settle" in p and image is not None:
            STUCK["taken"][argv.node_name] = time.monotonic()
        log_change(argv.node_name, image, began)
        return True


def finish(context, reason):
    """A task with nothing left to do: the main window (GoHome) first, as a daily task's end (live-2 G4), then done."""
    return go_home(context) and done(reason)


# Read by the helpers above or by two or more page sections (#676): each section moves to a module of its own that
# imports only actions, so what they share stays here, or the page modules would import each other.
BACK_KEY = 4  # Android's back key (L1's too): closes the node panel
GET_TITLE, GET_CONFIRM = [520, 160, 240, 40], (640, 532)
GET_NAME = [320, 405, 180, 80]  # the red plate under the gift's icon
GIFTS = []  # every gift a cell may show (#297)
GIFT_NAMES = {}
GIFT_IDS = {}  # a name plate's gift (#329): its name as this run's screen shows it, English or LLC's Simplified (#1017)
GIFT_TIERS = {}


def reload_gifts():
    """Fill the gift tables in place, at import and after an update of data/ (resource_update.clear_data_caches).

    The shop and gift choice actions import these tables by name and keep references to the same objects.
    """
    GIFTS[:] = gift_cells.load()
    GIFT_NAMES.clear()
    GIFT_NAMES.update({e["id"]: e["en"] for e in GIFTS})
    GIFT_IDS.clear()
    GIFT_IDS.update({names.gift_shown(e["id"], e["en"]): e["id"] for e in GIFTS})
    GIFT_TIERS.clear()
    GIFT_TIERS.update({e["id"]: e["tier"] for e in GIFTS})


reload_gifts()


def get_window(context, image):
    """Whether an E.G.O Gift GET! window is over image: its title reads "Gift GET", not a bare "get" of other words (#623;
    over tests/screens only the three GET! windows, test_gift_cells.py)."""
    return has_key(text(context, image, GET_TITLE), "get.gift_title")


def get_plate(context, image):
    """The name on the GET! window's plate (GET_NAME), its lines put in order (gift_cells.plate_name, #623)."""
    return gift_cells.plate_name(ocr(context, image, GET_NAME))


def hold(ids):
    """The run holds `ids` from now on (RUN["owned"]), each once: a gift page's card is held at its Select, and its GET!
    window comes after (#623). Returns the ones it did not hold yet."""
    held = RUN.setdefault("owned", [])
    new = [i for i in dict.fromkeys(ids) if i not in held]
    held.extend(new)
    return new


def note_got(context, image, last=""):
    """The run holds the gift of the GET! window over image from now on (hold, #623), and the log says so once: an
    event's, the starting gift's, an observed gift's, a reward card's. The line adds the plate as read when it is not the
    gift's name (#869: a misread can hold a gift the run never got). `last`, the plate read on this window before: the
    same plate again is no second line. A plate read empty keeps `last`. Returns (plate as read, its gift's id or None)."""
    name = get_plate(context, image) or last
    gift_id = gift_cells.name_id(name, GIFT_IDS)
    if name != last:
        if gift_id is None:
            log(f"GET!: {name!r} names no gift: not held")
        elif hold([gift_id]):
            log(f"GET!: {GIFT_NAMES[gift_id]} held" + ("" if name == GIFT_NAMES[gift_id] else f" (read {name!r})"))
    return name, gift_id


DIALOG_TEXT = [360, 280, 560, 140]
DIALOG_CANCEL, DIALOG_CONFIRM = (515, 493), (763, 493)


def node_results(context, image, node):
    """Every (text, box) the OCR node read on image, hit or not."""
    detail = context.run_recognition(node, image)
    return [(r.text, tuple(r.box)) for r in (detail.all_results if detail else [])]


def run_packs():
    """The ids of the theme packs the run pulled so far, or None when unknown: the agent restarted mid-run (ADR 0003). The gift list's exclusive recipes lock their materials all the same when it is None (gifts.lockers, #306)."""
    return RUN.get("packs")


def columns(results):
    """OCR results grouped into cards left to right as (x centre, [lines top to bottom]); lines within 80 px are one card."""
    lines = sorted((x + w // 2, y, t) for t, (x, y, w, h) in results)
    groups = []
    for line in lines:
        if groups and line[0] - groups[-1][-1][0] < 80:
            groups[-1].append(line)
        else:
            groups.append([line])
    return [(g[0][0], [t for _, _, t in sorted(g, key=lambda line: line[1])]) for g in groups]


FEATURE_MATCH = {"MapNodeFocusedHex", "MapNodeEvent", "MapNodeShop"}  # the pipeline's FeatureMatch nodes
FEATURE_PAD, FEATURE_ALIGN = 64, 32  # px of the screen kept around a FeatureMatch roi; grid of the cut's corner


def seen(context, image, node, roi=None):
    """The node's hit on image, its roi overridden and clipped to the screen; None on a miss.

    #156: FeatureMatch runs SIFT over the whole image it is handed, its roi only masking the keypoints:
    ~0.18 s per template on a full screen whatever the roi (41 map captures offline, #163). So a FEATURE_MATCH node gets the roi with a
    FEATURE_PAD margin cut out (corner on a FEATURE_ALIGN grid, as SIFT's octaves halve), the box put back.
    Only detail.box is put back: best_result and the result lists stay in the cut-out's coordinates.
    """
    override, dx, dy = None, 0, 0
    if roi:
        x, y, w, h = roi
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(1280, x + w), min(720, y + h)
        if node in FEATURE_MATCH:
            dx, dy = (max(0, v - FEATURE_PAD) // FEATURE_ALIGN * FEATURE_ALIGN for v in (x0, y0))
            image = image[dy:y1 + FEATURE_PAD, dx:x1 + FEATURE_PAD]
        override = {node: {"roi": [x0 - dx, y0 - dy, x1 - x0, y1 - y0]}}
    detail = context.run_recognition(node, image, override)
    if not detail or not detail.hit:
        return None
    if dx or dy:
        detail.box = Rect(detail.box[0] + dx, detail.box[1] + dy, detail.box[2], detail.box[3])
    return detail


def saturation(image):
    """HSV S (0-255) of a BGR image."""
    hi, lo = image.max(axis=2).astype(int), image.min(axis=2).astype(int)
    return (hi - lo) * 255 // np.maximum(hi, 1)


def data(name):
    return yaml.safe_load((data_dir() / name).read_text(encoding="utf-8")) or {}


def owned_now(visit):
    """A copy of the gifts the visit counts as owned (gifts.purchases): visit["owned"] once a page was read
    (shop_actions.note_owned), else only what this visit bought (visit["bought"]): an owned gift not read counts as none
    (spec 03), a gift bought counts."""
    return list(visit["owned"] if visit.get("owned") is not None else visit.get("bought", ()))


def leave_shop():
    """The shop visit RUN["shop"] is over, left by its Leave or without it (#118): the run holds what the visit counted as owned
    (owned_now), RUN["owned"], for the gift pages and events after it. A visit that read no owned page adds what it bought
    and the run does not hold yet."""
    visit = RUN.pop("shop", None)
    if visit and visit.get("owned") is not None:
        RUN["owned"] = owned_now(visit)
    elif visit:
        hold(owned_now(visit))


def want_of(run):
    """`want(gift_id)` -> "pack-want" | "want" | "material" | "owned" | None for the team's list (gifts.want_kind), the run's
    packs and the gifts the run holds (RUN["owned"]: the last shop visit's, plus the cards taken on gift pages and the gifts
    of the GET! windows since, note_got). Every gift the run holds is "owned" (0), on the list or not and with no list too:
    taken again it only turns into an afterimage (the user, 2026-11-21, #869). Else None for a team with no list."""
    gift_list, held = run["team"].get("list"), RUN.get("owned", [])

    def want(gift_id):
        if gift_id in held:
            return "owned"
        return want_kind(gift_list, gift_id, run_packs(), held) if gift_list else None
    return want


WHITE_GOSSYPIUM = 9020  # its id in data/gift_search.json


def avoided_gifts(team):
    """Gifts the team never takes or buys, and fuses or sells first: White Gossypium unless it allows it (#90)."""
    if team.get("allow_white_gossypium", True):
        return []
    g = next(e for e in gift_tables()[0] if e["id"] == WHITE_GOSSYPIUM)
    return [{"name": g["en"], "keyword": g["keyword"], "tier": g["tier"], "id": g["id"]}]


def on_map(context, image):
    """Whether image shows the map (or its node panel): the shop was left."""
    return on_page(context, image, "MirrorMap", "MapNodePanel") is not None
