"""GoHome (#365, spec 00 daily tasks): back to the main window from wherever the last task left the game.

The real task in a child process (daily_child.py), on a model of the game: a screenshot per screen, taps and the back key
that move between them, and `dumpsys window` for the front package.
"""

import json
import time
from unittest.mock import MagicMock

import numpy as np
import pytest
from daily_child import (GAME, ROOT, bind, game_class, inside, interface as interface_json, load, result, run_child, run_task,
                         screen)
from agent_patch import patch_all, rebind
import recovery
from recovery import L2_SCREENS
from test_pipeline import config_cases, load_nodes, strip

HOLD = 0.5  # s: how long the child holds the stop task that an account-level stop queues behind its task
WINDOW_TAB = (790, 608, 70, 64)  # the bottom tab bar's Window tab
MAILBOX_CLOSE = (690, 530, 175, 45)
SETTINGS_RETURN = (500, 370, 280, 45)
TITLE_TAP = (540, 300, 200, 120)
# The mirror's map and its Dungeon Progress panel (#958), measured on tests/screens/MirrorMap.png, ProgressPanel.png
# and PauseExploration.png: the map's gear, the panel's To Window and Forfeit, Pause Exploration's Confirm.
MAP_GEAR = (1210, 22, 45, 45)
TO_WINDOW = (696, 373, 83, 125)
FORFEIT = (500, 373, 83, 125)
PAUSE_CONFIRM = (652, 470, 218, 38)
# The top-left back arrows (BackArrow, #937), where its templates read: Thread Luxcavation's page (LuxThread.png) and the
# entry page's (EntryNewRun.png).
LUX_BACK = (61, 27, 70, 40)
ENTRY_BACK = (57, 21, 78, 52)
# The captures of tests/screens BackArrow reads: the ones maatools.config.mts lists it on. On all 248 captures (2026-11-29,
# OpenCV's TM_CCOEFF_NORMED, TemplateMatch's default method, in BackArrow's roi) its three templates score 0.9416-1.0 on
# these 55 (GiftSearchForgo.png lowest); on the 193 others at most 0.7011 (StartingGift.png, UNREAD_ARROW_SCREENS below),
# at most 0.3660 on the 186 with no top-left arrow (EventChoicesLitBottom.png). The threshold, 0.82, is the middle of
# 0.9416 and 0.7011 (spec 07).
ARROW_SCREENS = {image for image, hits in config_cases().items() if "BackArrow" in hits}
# The PC client's Battle Pass pages (#945) carry the same top-left arrow; maatools.config.mts lists base-only cases, so
# the PC captures that BackArrow reads are named here (tests/test_pc_recognition.py checks their PC nodes).
ARROW_SCREENS |= {"pc-battle-pass.png", "pc-pass-missions.png"}
# The same arrow on the zh-CN PC client's pages (#1011): the Battle Pass and its missions, the help pager, Luxcavation, the entry.
ARROW_SCREENS |= {"pc-zh-battle-pass.png", "pc-zh-pass-missions-daily.png", "pc-zh-pass-missions-weekly.png",
                  "pc-zh-help-mirror-p1.png", "pc-zh-help-mirror-p2.png", "pc-zh-lux-exp.png", "pc-zh-lux-thread.png",
                  "pc-zh-mirror-entry.png"}
# The daily tasks' stills (#1015) with the same arrow: the Luxcavation formation page and the Level Select over the thread page
# (the arrow at the top left on both), and the seasonal tab of the pass missions (the daily and weekly ones are listed above).
ARROW_SCREENS |= {"pc-zh-lux-team-select.png", "pc-zh-lux-thread-levels.png", "pc-zh-pass-missions-seasonal.png"}
# A top-left back arrow the templates do not read, so BackArrow misses it: the mirror's starting gift page
# (StartingGift*.png, 0.7011, and GiftGet.png with it dimmed under the GET! window) and the starlight page
# (Starlight*.png, 0.6199-0.6203, its arrow a size smaller). GoHome's back key alone acts there, as before #937.
UNREAD_ARROW_SCREENS = {"StartingGift.png", "StartingGiftSearchOff.png", "StartingGiftPicked.png", "GiftGet.png",
                        "StarlightPage.png", "StarlightConfirm.png", "StarlightConfirmConnecting.png"}
# Every capture of tests/screens the map template reads (HomeMirror, #958): the map, and what opens over it with the
# map's buttons still reading. MapNodePanel.png is not one: the node panel hides them.
MAP_SCREENS = {
    "MirrorMap.png", "MapBoss.png", "MapBossCost500.png", "MapBossDarkAfterShop.png", "MapCards.png", "MapCostFloor3.png",
    "MapCostFloor4.png", "MapCostHard85.png", "MapEvent.png", "MapFloor4.png", "MapFloor4Panned.png", "MapFloor5Shop.png",
    "MapFloor5ShopAgain.png", "MapFocused.png", "MapHardF5Warn.png", "MapHardRest.synthetic.png",
    "MapHardTwoColsMidDown.png", "MapHardTwoColsUp.png", "MapHardTwoColsUpOnly.png", "MapPanned.png", "MapRock.png",
    "MapShop.png", "MapZoomed.png", "MapInfinityFloor6.png", "MapInfinityFloor7Line2.png",  # floors 6-7 (#854)
    # over the map: Dungeon Progress (the back key, the gear), its Forfeit and Pause Exploration dialogs, a GET! window,
    # the Hidden Battle window and the prompts after floors 5 and 10
    "DungeonProgress.png", "DungeonProgressNormal.png", "ProgressPanel.png", "ForfeitDialog.png", "PauseExploration.png",
    "GiftGetOverMap.png", "HiddenBattleOverMap.synthetic.png", "ParallelModePromptOverMap.png",
    "ParallelModeExtremeOverMap.synthetic.png"}

# Every capture of tests/screens the Dungeon Progress panel's own text reads on (HomeProgressPanel, #991): the panel over
# the map, and over an event page (live 2026-11-29). ResumeDialog.png's title reads Dungeon Progress too, its buttons
# no To Window.
PANEL_SCREENS = {"DungeonProgress.png", "DungeonProgressNormal.png", "ProgressPanel.png", "EventProgressPanel.png"}

# screen name -> tests/screens image (None: black, the game is not up)
SCREENS = {"main": "MainWindow.png", "drive": "Drive.png", "sinners": "SinnersTab.png", "mailbox": "Mailbox.png",
           "settings": "SettingsMenu.png", "entry": "EntryNewRun.png", "title": "Title.png", "black": None,
           "battle": "LuxBattleTurn.png", "event": "LuxEventStory.png", "pressed": "WindowTabPressed.png",
           "rooted": "RootWarning.png", "map": "MirrorMap.png", "panel": "ProgressPanel.png",
           "pause": "PauseExploration.png", "thread": "LuxThread.png", "eventpanel": "EventProgressPanel.png"}
# where a tap moves: (screens it works on, its box, the screen it shows)
TAPS = [(("drive", "sinners"), WINDOW_TAB, "main"), (("mailbox",), MAILBOX_CLOSE, "main"),
        (("settings",), SETTINGS_RETURN, "main"), (("title",), TITLE_TAP, "main"), (("map",), MAP_GEAR, "panel"),
        (("panel", "eventpanel"), TO_WINDOW, "pause"), (("pause",), PAUSE_CONFIRM, "main"),
        (("thread",), LUX_BACK, "drive")]


def limited_nodes(nodes):
    """GoHome's nodes with a max_hit: in its next list, and among HomeText's entries (HomeProgressPanel, #991)."""
    hub = strip(nodes["GoHome"]["next"]) + nodes["HomeText"]["custom_recognition_param"]["entries"]
    return {n for n in hub if "max_hit" in nodes[n]}


class SleptClock:
    """The agent's time module during a GoHome scenario not in WALL (#677): its sleeps are real, so the agent keeps
    MaaFramework's pace, but its monotonic() moves only by what it slept. A screenshot or a recognition that a busy CI
    machine makes slow takes no time on this clock, so the waits the agent logs, how many looks a wait's timeout allows,
    and the model's back_lag read the same on any machine: a fixed 2 s sleep still shows 2 s, a wait for a screen that
    comes after 0.8 s of polling shows 0.8 s. A loop that reads monotonic() without sleeping would never end on it;
    the agent's waits (until()) sleep between looks. MaaFramework's own waits (a node's timeout) stay on the real clock."""

    def __init__(self):
        self.now = time.monotonic()  # from the real clock's reading: what the agent kept before compares as before

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        time.sleep(seconds)
        self.now += seconds

    def __getattr__(self, name):  # time(), strftime() ...: the real module's
        return getattr(time, name)


# The back key's and the top-left arrow's waits cut short in the scenarios of #937: their tests count presses.
QUICK_BACK = {"HomeBack": {"custom_recognition_param": {"hub": "GoHome", "timeout": 0.5},
                           "custom_action_param": {"back": True, "known": "GoHome", "timeout": 0.5}},
              "HomeBackArrow": {"custom_recognition_param": {"hub": "GoHome", "timeout": 0.5, "on": "BackArrow"},
                                "custom_action_param": {"known": "GoHome", "timeout": 0.5}}}

# The GoHome scenarios whose back key changes nothing keep the real clock: each of their waits runs out, and on a
# SleptClock it would last its timeout in sleeps alone, its screenshots on top. Their tests count keys, not seconds.
WALL = ("stuck", "restart", "restarts_used", "event", "rooted_restart", "thread_back_dead", "thread_stuck",
        "mirror_event_panel_dead")


def child():
    """Run GoHome from each start, and a daily task's own steps that run it (go_home, #514); print one JSON line
    {scenario: {succeeded, nodes, clicks, keys, starts ...}}."""
    from maa.custom_action import CustomAction
    from maa.event_sink import NotificationType
    from maa.tasker import TaskerEventSink

    actions, resource = load()

    class Game(game_class()):
        images = {name: screen(png) if png else np.zeros((720, 1280, 3), np.uint8) for name, png in SCREENS.items()}

        def set(self, start, focus=GAME, lag=0, splash=0, press=0, back_lag=0.0):
            self.screen, self.focus, self.clicks, self.keys, self.starts, self.stops = start, focus, [], [], 0, 0
            self.lag, self.splash, self.pending = lag, splash, None  # lag: screenshots a tap's screen takes to show
            self.press = press  # screenshots the Drive page shows the tapped Window tab glowing before the main window
            self.back_lag, self.back_at = back_lag, None  # back_lag: s of black after the entry page's back key

        def screencap(self):
            if self.back_at is not None and actions.time.monotonic() >= self.back_at:
                self.screen, self.back_at = "drive", None
            if self.pending:
                self.pending[1] -= 1
                if self.pending[1] < 0:
                    self.screen, self.pending = self.pending[0], None
            if self.focus == GAME and self.screen == "title" and self.splash > 0:  # the game's start, before its title
                self.splash -= 1
                return self.images["black"]
            return self.images["black" if self.focus != GAME else self.screen]

        def on_tap(self, x, y):
            to = next((to for on, box, to in TAPS if self.screen in on and inside(box, x, y)), self.screen)
            if self.press and self.screen == "drive" and to == "main":
                self.screen, self.pending = "pressed", [to, self.press]
            elif self.lag and to != self.screen:
                self.pending = [to, self.lag]
            else:
                self.screen = to
            return True

        def on_key(self, keycode):
            if keycode == 4 and self.screen in ("map", "panel"):  # live (spec 06): the map's back key opens and closes the panel
                self.screen = "panel" if self.screen == "map" else "map"
            if keycode == 4 and self.screen == "entry":  # the entry page's back: the Drive tab
                if self.back_lag:
                    self.screen, self.back_at = "black", actions.time.monotonic() + self.back_lag
                else:
                    self.screen = "drive"
            return True

        def start_app(self, intent):
            self.starts += 1
            self.focus, self.screen = GAME, "title"
            return True

        def stop_app(self, intent):
            self.stops += 1
            self.focus = "com.android.launcher"
            return True

    game = Game()
    game.set("main")
    # MaaFramework's Linux build (CI) does not pass post_shell to a custom controller ("Shell is not supported for this
    # controller type"), so foreground() reads None there and GameAway never hits: read the model's dumpsys directly.
    rebind("foreground", lambda context: recovery.focused_package(game.shell("dumpsys window", 0)))
    tasker = bind(resource, game)

    class HoldsTheStop(TaskerEventSink):
        """Holds the task Tasker::post_stop queues behind an account-level stop (MaaTaskerPostStop) for HOLD s: the
        tasker is still stopping when the next scenario comes, as on CI 2026-11-08 (#564)."""
        held = 0

        def on_tasker_task(self, tasker, noti_type, detail):
            if noti_type == NotificationType.Starting and detail.entry == "MaaTaskerPostStop":
                time.sleep(HOLD)
                self.held += 1

    holder = HoldsTheStop()
    tasker.add_sink(holder)
    out = {"error": None}
    def sweep(context, node="HomeMirror"):  # #958, #991: every capture the node's recognition hits, by MaaFramework itself
        shots = sorted(p.name for p in (ROOT / "tests" / "screens").glob("*.png"))
        return [name for name in shots if actions.seen(context, screen(name), node) is not None]

    def arrow_sweep(context):  # #937: every capture BackArrow reads, by MaaFramework itself
        shots = sorted(p.name for p in (ROOT / "tests" / "screens").glob("*.png"))
        return [name for name in shots if actions.seen(context, screen(name), "BackArrow") is not None]

    def twice(context):  # #937 review: GoHomeRun's go_home() and finish()'s in one task; the first needs the arrow
        first = actions.go_home(context)
        keys, clicks = len(game.keys), len(game.clicks)
        game.screen = "entry"  # a page the back key leaves
        second = actions.go_home(context)
        return {"first": first, "second": second, "first_keys": game.keys[:keys], "first_clicks": game.clicks[:clicks],
                "keys": game.keys[keys:], "clicks": game.clicks[clicks:], "starts": game.starts}

    calls = {"go_home": actions.go_home, "finish": lambda context: actions.finish(context, "nothing left"), "sweep": sweep,
             "arrow_sweep": arrow_sweep, "twice": twice, "panel_sweep": lambda context: sweep(context, "HomeProgressPanel")}
    returned = {}

    class RunsGoHome(CustomAction):
        def run(self, context, argv):
            returned["value"] = calls[json.loads(argv.custom_action_param)](context)
            return True

    resource.register_custom_action("RunsGoHome", RunsGoHome())
    actions.RUN["lux"] = {"name": "Thread Luxcavation", "mode": "daily"}
    actions.ROOT.joinpath("logs").mkdir(exist_ok=True)
    for scenario, (start, entry, call) in {
        "go_home_main": ("main", "RunsGoHome", "go_home"), "go_home_battle": ("battle", "RunsGoHome", "go_home"),
        "finish_battle": ("battle", "RunsGoHome", "finish"), "lux_home_battle": ("battle", "ThreadHome", None),
        "sweep": ("main", "RunsGoHome", "sweep"), "arrow_sweep": ("main", "RunsGoHome", "arrow_sweep"),
        "panel_sweep": ("main", "RunsGoHome", "panel_sweep"),
        "twice": ("thread", "RunsGoHome", "twice"),
    }.items():
        game.set(start)
        returned.clear()
        actions.LOG.clear()
        stops = len(list(actions.ROOT.joinpath("logs").rglob("agent.log")))
        override = {"RunsGoHome": {"action": "Custom", "custom_action": "RunsGoHome", "custom_action_param": call},
                    "ThreadHome": {"next": []}}
        if scenario == "twice":  # an L3 (a wrong outcome) cut short too
            override.update(QUICK_BACK, GoHome={"timeout": 4000})
        detail = run_task(tasker, scenario, entry, override)
        out[scenario] = {**result(detail, game, actions), "returned": returned.get("value"), "log": list(actions.LOG),
                         "stopped": len(list(actions.ROOT.joinpath("logs").rglob("agent.log"))) - stops,
                         "halted": actions.STUCK["halted"]}
        actions.STUCK["halted"] = None
    actions.RUN.clear()
    for scenario, (start, focus, *model) in {
        "drive": ("drive", GAME), "sinners": ("sinners", GAME), "main": ("main", GAME), "mailbox": ("mailbox", GAME),
        "settings": ("settings", GAME), "entry": ("entry", GAME), "closed": ("black", "com.android.launcher"),
        # the entry page's back key: 0.8 s of a screen GoHome knows nothing of before the Drive page (#58), on the
        # agent's SleptClock, so a busy CI machine's slow glances do not stretch it (#677)
        "entry_slow": ("entry", GAME, 0, 0, 0, 0.8),
        # the Window tab's page shows 4 screenshots after the tap; the game shows black for 15 before its title
        "drive_late": ("drive", GAME, 4), "closed_slow": ("black", "com.android.launcher", 0, 15),
        # the tapped Window tab glows on the Drive page for 2 screenshots before the main window (#496)
        "drive_pressed": ("drive", GAME, 0, 0, 2),
        # the Mailbox closes 3 screenshots after its Close (#258)
        "mailbox_late": ("mailbox", GAME, 3),
        # #958: the list stopped mid-run and started again on the mirror's map, or on its Dungeon Progress panel
        "mirror_map": ("map", GAME), "mirror_panel": ("panel", GAME),
        # #991 (live 2026-11-29): the same panel over an event page, where the map template does not read
        "mirror_event_panel": ("eventpanel", GAME),
        # these last: they change the model's methods
        "stuck": ("entry", GAME), "restart": ("entry", GAME), "restarts_used": ("entry", GAME), "event": ("event", GAME),
        # #991: the panel over an event page takes no tap: To Window does nothing, nor does the back key
        "mirror_event_panel_dead": ("eventpanel", GAME),
        # the Window tab shows its tap but the page never changes: tapped up to its limit (the taps stay ignored after it)
        "tab_stuck": ("drive", GAME),
        # the same, with a game restart left: the restarted game opens on the Drive page and takes the Window tab's tap again
        "tab_restart": ("drive", GAME),
        # #648: root on in the emulator. Each start of the game brings the Warning [50025] window: GoHome's own start, a
        # restart (L3) from a page the back key does not leave, and the window already up; each ends the list (post_stop)
        "rooted": ("black", "com.android.launcher"), "rooted_restart": ("entry", GAME), "rooted_up": ("rooted", GAME),
        # #937 (live 2026-11-25): Thread Luxcavation's page took 5 back keys with no change. Its top-left arrow
        # leaves it; and an arrow that does not either, so L3 restarts the game, which opens on the main window
        "thread_back_dead": ("thread", GAME), "thread_stuck": ("thread", GAME),
        # J2 (live 2026-10-28): the last task stopped mid-battle; it ends the task list (post_stop): last
        "battle": ("battle", GAME),
    }.items():
        game.set(start, focus, *model)
        if scenario in ("stuck", "restart", "restarts_used"):  # the back key does nothing: pressed up to its limit
            game.on_key = lambda keycode: True
        if scenario == "restart":  # the restarted game works again, and its title opens on a page with no tab bar
            game.start_app = lambda intent, game=game: (Game.start_app(game, intent), setattr(game, "on_key", Game.on_key.__get__(game)))[0]
            game.on_tap = lambda x, y, game=game: (setattr(game, "screen", "entry") if game.screen == "title" else Game.on_tap(game, x, y)) or True
        # stuck: the restarts in a row that L3 allows were used up before; restart: none were.
        in_a_row = 0 if scenario in ("restart", "tab_restart", "rooted_restart", "thread_stuck") else recovery.L3_FAILED_IN_A_ROW
        actions.ROOT.joinpath("logs").mkdir(exist_ok=True)
        stops = len(list(actions.ROOT.joinpath("logs").rglob("agent.log")))
        override = {"GoHome": {"timeout": 4000}}
        if scenario in ("tab_stuck", "tab_restart"):  # the tab's tap is ignored; its wait cut short
            game.on_tap = lambda x, y: True
            override["GoHome"]["timeout"] = 8000
            override["HomeWindowTab"] = {"custom_action_param": {"until": "HomeReached", "timeout": 0.1}}
        if scenario == "mirror_event_panel_dead":  # each L2's wait for Pause Exploration cut short
            game.on_tap = lambda x, y: True
            override.update(QUICK_BACK, RecoverToWindow={"timeout": 500})
        if scenario in ("tab_restart", "restarts_used"):  # no title after the restart: its 180 s wait cut short
            override["RecoverStartApp"] = {"timeout": 3000}
        if scenario == "tab_restart":
            game.start_app = lambda intent, game=game: (Game.start_app(game, intent), setattr(game, "screen", "drive"),
                                                        setattr(game, "on_tap", Game.on_tap.__get__(game)))[0]
        if scenario == "restarts_used":  # one restart left, and the restarted game is as stuck as before
            in_a_row = recovery.L3_FAILED_IN_A_ROW - 1
            game.start_app = lambda intent, game=game: (setattr(game, "focus", GAME), setattr(game, "screen", "entry"), True)[-1]
        if scenario.startswith("thread"):  # the model's own methods back, after the scenarios above changed them; the
            for name in ("on_key", "on_tap", "start_app"):  # task's L3 count afresh, as a new task's TaskStart clears it
                game.__dict__.pop(name, None)
            actions.TASK.pop("l3", None)
        if scenario == "thread_stuck":  # the page takes no tap either; the restarted game's title opens the main window
            game.on_tap = lambda x, y, game=game: game.screen == "thread" or Game.on_tap(game, x, y)
        if scenario.startswith("thread"):
            override.update(QUICK_BACK)
        if scenario.startswith("rooted"):  # the warning after every start; the back key does nothing
            game.on_key = lambda keycode: True
            game.start_app = lambda intent, game=game: (Game.start_app(game, intent), setattr(game, "screen", "rooted"))[0]
            override["RecoverStartApp"] = {"timeout": 3000}
        actions.STUCK["restarts"] = recovery.Restarts()
        for _ in range(in_a_row):
            actions.STUCK["restarts"].attempt(None)
        actions.LOG.clear()
        clock = time if scenario in WALL else SleptClock()
        rebind("time", clock)
        began = clock.monotonic()
        try:
            detail = run_task(tasker, scenario, "GoHome", override)
        finally:
            rebind("time", time)
        out[scenario] = {**result(detail, game, actions), "starts": game.starts,
                         "seconds": clock.monotonic() - began, "log": list(actions.LOG),
                         "stops": game.stops, "in_a_row": actions.STUCK["restarts"].in_a_row,
                         "stopped": len(list(actions.ROOT.joinpath("logs").rglob("agent.log"))) - stops,
                         "halted": actions.STUCK["halted"]}
        actions.STUCK["halted"] = None
    out["held"] = holder.held
    print(json.dumps(out))


def test_go_home_reaches_the_main_window_from_each_start():
    out = run_child(__file__)
    for name in ("drive", "sinners"):  # the tab bar is up with another tab open: tap Window, no back key
        o = out[name]
        assert o["succeeded"] and o["keys"] == [] and o["nodes"][-1] == "HomeReached", name
        assert len(o["clicks"]) == 1 and inside(WINDOW_TAB, *o["clicks"][0]), name
    # Already home: nothing is pressed.
    assert out["main"]["succeeded"] and out["main"]["clicks"] == [] and out["main"]["keys"] == []
    # A popup over the main window comes first, even though the Window tab still shows lit under the settings menu.
    assert out["mailbox"]["succeeded"] and len(out["mailbox"]["clicks"]) == 1
    assert inside(MAILBOX_CLOSE, *out["mailbox"]["clicks"][0]) and out["mailbox"]["nodes"][-1] == "HomeReached"
    assert out["settings"]["succeeded"] and "SettingsMenu" in out["settings"]["nodes"]
    # A Mailbox slow to close is waited for until the main window shows (#258): a 1.5 s sleep took no screenshot, so the
    # look after it still saw the box and pressed Close again.
    o = out["mailbox_late"]
    assert o["succeeded"] and len(o["clicks"]) == 1 and o["keys"] == [] and o["nodes"][-1] == "HomeReached", o
    # A page with no tab bar: the back key, then the tab.
    assert out["entry"]["succeeded"] and out["entry"]["keys"] == [4] and len(out["entry"]["clicks"]) == 1


def test_the_back_key_waits_for_a_screen_go_home_knows_not_a_fixed_2_s():
    # #58: HomeBack slept 2 s after the key whatever came. It waits for the next screen GoHome knows now, at most those
    # 2 s; one that comes within them gets no second back key, and the wait ends when it comes. The waits read on the
    # agent's SleptClock (#677): the Drive page comes 0.8 s after the key, and the next look, 0.2 s on at most, sees it.
    o = run_child(__file__)["entry_slow"]
    assert o["succeeded"] and o["keys"] == [4] and len(o["clicks"]) == 1 and o["nodes"][-1] == "HomeReached", json.dumps(o)
    waits = [float(line.split("after ")[1].split(" s")[0]) for line in o["log"] if "HomeBack: screen changed after" in line]
    assert len(waits) == 1 and 0.8 <= waits[0] <= 1.0, json.dumps(o)
    o = run_child(__file__)["entry"]
    assert any("HomeBack: screen changed after" in line for line in o["log"]), json.dumps(o)  # within the 2 s


def test_go_home_starts_the_game_when_it_is_not_in_front_and_taps_through_the_title():
    o = run_child(__file__)["closed"]
    assert o["succeeded"] and o["starts"] == 1 and o["keys"] == []
    assert "HomeGameAway" in o["nodes"] and "NavTitle" in o["nodes"] and o["nodes"][-1] == "HomeReached"


def test_go_home_waits_for_the_screens_not_for_fixed_delays():
    # #362: the Window tab's tap waits until the main window shows (#496), so a page that comes late is not tapped twice;
    # the game's start waits for its title, not 10 s.
    o = run_child(__file__)["drive_late"]
    assert o["succeeded"] and len(o["clicks"]) == 1 and inside(WINDOW_TAB, *o["clicks"][0]) and o["keys"] == []
    o = run_child(__file__)["closed_slow"]
    assert o["succeeded"] and o["starts"] == 1 and "GoHomeLost" not in o["nodes"] and "HomeGameUp" in o["nodes"]
    assert "NavTitle" in o["nodes"] and o["nodes"][-1] == "HomeReached"
    # A fixed wait in the agent's own steps, on its SleptClock (#677): what it slept, not how slow the machine is. The
    # child runs every node's post_delay at 0 (#480), so HomeGameAway's old 10 s one is test_pipeline.py's to catch.
    assert run_child(__file__)["closed"]["seconds"] < 10


def test_go_home_presses_no_back_key_while_the_tapped_window_tab_glows_on_the_old_page():
    # #496: 13 of 18 live Window tab taps since #375 were followed by a back key and its 2 s. The tapped tab glows on
    # the Drive page before the main window shows, 0.23 and 0.37 s on the 2 taps of a daily task's recording
    # (WindowTabPressed.png is a frame of it); neither tab template reads the glow, so GoHome's next look found nothing
    # it knew.
    o = run_child(__file__)["drive_pressed"]
    assert o["succeeded"] and o["keys"] == [] and o["nodes"][-1] == "HomeReached", o
    assert len(o["clicks"]) == 1 and inside(WINDOW_TAB, *o["clicks"][0]), o


def test_go_home_fails_after_a_limited_number_of_back_keys_when_the_game_restarts_are_used_up():
    o = run_child(__file__)["stuck"]
    assert o["succeeded"] is False and o["keys"] == [4] * 5 and o["stops"] == 0
    assert o["nodes"][-1] == "GoHomeLost" and o["stopped"] == 1  # the stop procedure ran: evidence and its log


def test_go_home_that_cannot_reach_the_main_window_restarts_the_game_and_goes_again():
    # D4 (#362): L3 within its limit per bot launch, then GoHome from the title. The back key's limit starts over:
    # the restarted game's page with no tab bar takes one more.
    o = run_child(__file__)["restart"]
    assert o["succeeded"] and o["nodes"][-1] == "HomeReached" and o["stopped"] == 0
    assert (o["stops"], o["starts"], o["in_a_row"]) == (1, 1, 1)
    assert o["keys"] == [4] * 6 and "GoHomeLost" in o["nodes"] and "NavTitle" in o["nodes"]


def test_go_home_stops_once_the_last_restart_did_not_help():
    o = run_child(__file__)["restarts_used"]
    assert o["succeeded"] is False and o["stops"] == 1 and o["in_a_row"] == 3 and o["stopped"] == 1
    assert o["nodes"].count("GoHomeLost") == 2


def test_go_home_in_a_battle_ends_the_task_list_without_a_back_key():
    # J2 (live 2026-10-28): in a battle the back key opens the pause menu, Give Up one tap away. Nothing is pressed: the
    # stop procedure, and the rest of the list goes, as after an account-level stop, for the user to end it by hand.
    o = run_child(__file__)["battle"]
    # MaaFramework ends a task that stopped its tasker as succeeded. 5.16.1 omits the interrupted node.
    assert o["succeeded"] is True and o["nodes"] == ["GoHome"] and o["keys"] == [] and o["clicks"] == [], json.dumps(o)
    assert o["stopped"] == 1 and o["halted"].startswith("HomeInBattle: "), json.dumps(o)


def test_go_home_into_the_root_warning_ends_the_task_list_and_restarts_nothing_more():
    # #648: live, three L3 in a row ran and failed. The first look at the window stops: after GoHome's own start of the
    # game, inside an L3, and with the window already up (GoHome's HomeText).
    # rooted_restart's L3 comes after the entry page's back key and its back arrow (#937), 2 taps that change nothing.
    for name, starts, stops, arrows in (("rooted", 1, 0, 0), ("rooted_restart", 1, 1, 2), ("rooted_up", 0, 0, 0)):
        o = run_child(__file__)[name]
        assert (o["starts"], o["stops"], o["stopped"]) == (starts, stops, 1), f"{name}: {json.dumps(o)}"
        assert len(o["clicks"]) == arrows and all(inside(ENTRY_BACK, *c) for c in o["clicks"]), f"{name}: {json.dumps(o)}"
        assert (o["halted"] or "").startswith("DeviceRooted: ") and "root" in o["halted"], f"{name}: {json.dumps(o)}"
        assert any("stop code: DeviceRooted" in line for line in o["log"]), f"{name}: {json.dumps(o)}"


def test_a_task_step_that_runs_go_home_hears_whether_the_main_window_was_reached():
    # #514: MaaFramework ends a sub-task that stopped its tasker as succeeded, so GoHome halted in a battle read as home.
    o = run_child(__file__)["go_home_main"]
    assert o["returned"] is True and o["keys"] == [] and o["clicks"] == [] and o["stopped"] == 0, json.dumps(o)
    o = run_child(__file__)["go_home_battle"]
    assert o["returned"] is False and o["halted"].startswith("HomeInBattle: ") and o["stopped"] == 1, json.dumps(o)


def test_a_scenario_after_an_account_level_stop_posts_once_the_tasker_has_stopped():
    # #564: MaaFramework ignores a post while the tasker still stops (task id 0, no detail); on CI 2026-11-08 the
    # scenario after finish_battle posted while its stop task still ran, and the child died on the missing detail.
    # go_home_battle, finish_battle, lux_home_battle, the three rooted ones and battle each end in an account-level stop
    # whose stop task the child holds, and the scenario after each but the last ran.
    out = run_child(__file__)
    assert out["held"] == 7, out["held"]
    assert out["finish_battle"]["stopped"] == out["lux_home_battle"]["stopped"] == 1, json.dumps(out)
    assert out["drive"]["succeeded"] and out["drive"]["nodes"][-1:] == ["HomeReached"], json.dumps(out)


def test_finish_on_a_battle_records_no_done_after_the_stop():
    o = run_child(__file__)["finish_battle"]
    assert o["returned"] is False and o["done"] is None and o["stopped"] == 1, json.dumps(o)


def test_lux_home_on_a_battle_stops_once_and_reads_no_modules():
    o = run_child(__file__)["lux_home_battle"]
    assert o["nodes"] == [] and o["stopped"] == 1 and o["halted"].startswith("HomeInBattle: "), json.dumps(o)
    assert not any("Modules" in line for line in o["log"]), json.dumps(o)


def test_go_home_on_an_event_page_presses_back_then_restarts_the_game():
    # The user (2026-10-28): the event screens of Luxcavation and the mirror look the same, so no screen reading tells
    # them apart; an event page gets the old way, the back key (5 times, live: the story page did not change), then L3.
    # The restarts are used up here: L3 runs the stop procedure, and the list is not ended.
    o = run_child(__file__)["event"]
    assert o["succeeded"] is False and o["keys"] == [4] * 5 and o["clicks"] == []
    assert o["nodes"][-1] == "GoHomeLost" and o["stopped"] == 1 and o["halted"] is None, o


def test_a_back_key_that_brings_no_screen_go_home_knows_says_so():
    # #958: the log said `HomeBack: no change after 2.4 s` while the map's back key opened and closed the panel: the
    # screen changed, only into none GoHome knows.
    lines = [line for line in run_child(__file__)["event"]["log"] if " HomeBack: " in line and " after " in line]
    assert len(lines) == 5 and all("no screen GoHome knows after" in line for line in lines), lines


def test_go_home_taps_the_top_left_back_arrow_once_the_back_key_is_used_up():
    # #937 (live 2026-11-25): Thread Luxcavation's page took 5 back keys with no change, then GoHome waited out its 60 s
    # into L3. The page's own back arrow now comes after the 5th key, before any restart; then the Window tab.
    o = run_child(__file__)["thread_back_dead"]
    assert o["succeeded"] and o["nodes"][-1] == "HomeReached" and "GoHomeLost" not in o["nodes"], json.dumps(o)
    assert o["keys"] == [4] * 5 and (o["starts"], o["stops"], o["stopped"]) == (0, 0, 0), json.dumps(o)
    assert len(o["clicks"]) == 2 and inside(LUX_BACK, *o["clicks"][0]) and inside(WINDOW_TAB, *o["clicks"][1]), json.dumps(o)
    assert o["nodes"].index("HomeBackArrow") > max(i for i, n in enumerate(o["nodes"]) if n == "HomeBack"), json.dumps(o)
    assert any("HomeBackArrow: screen changed after" in line for line in o["log"]), json.dumps(o)


def test_a_back_arrow_that_changes_nothing_still_ends_in_l3():
    # #937: the arrow is tapped twice at most (a dropped tap gets one more); a page that takes neither key nor tap
    # times GoHome out into GoHomeLost's L3 as before, and the restarted game opens on the main window.
    o = run_child(__file__)["thread_stuck"]
    assert o["succeeded"] and o["nodes"][-1] == "HomeReached" and "GoHomeLost" in o["nodes"], json.dumps(o)
    assert o["keys"] == [4] * 5 and (o["starts"], o["stops"], o["in_a_row"]) == (1, 1, 1), json.dumps(o)
    arrows = [c for c in o["clicks"] if inside(LUX_BACK, *c)]
    assert len(arrows) == 2 and o["clicks"][:2] == arrows, json.dumps(o)
    lines = [line for line in o["log"] if "HomeBackArrow: " in line and " after " in line]
    assert len(lines) == 2 and all("no screen GoHome knows after" in line for line in lines), json.dumps(o)
    assert any("recovery L3: the main window was not reached" in line for line in o["log"]), json.dumps(o)


def test_a_second_go_home_in_the_same_task_presses_the_back_key_again_after_the_arrow():
    # #937 review: MaaFramework keeps max_hit counts for the whole task, and only L3 cleared GoHome's. Before the arrow,
    # 5 dead back keys always led to L3; now the arrow brings the bot home without one, and the task's next go_home()
    # (every daily task runs two: GoHomeRun and finish()) started with HomeBack used up. Each go_home() counts afresh.
    o = run_child(__file__)["twice"]
    r = o["returned"]
    assert r["first"] and r["first_keys"] == [4] * 5 and inside(LUX_BACK, *r["first_clicks"][0]), json.dumps(o)
    assert r["second"] and r["keys"] == [4] and len(r["clicks"]) == 1 and inside(WINDOW_TAB, *r["clicks"][0]), json.dumps(o)
    assert r["starts"] == 0 and not any("recovery L3" in line for line in o["log"]), json.dumps(o)


def test_go_home_clears_the_hit_count_of_every_limited_node_of_its_hub():
    # #937 review: one list of GoHome's limited nodes, for go_home() and L3 alike; a node given a max_hit later joins it.
    import actions  # here, not at the top: the child imports the agent only after patching it (daily_child.load)
    nodes = load_nodes()
    limited = limited_nodes(nodes)
    assert set(actions.GO_HOME_MAX_HIT) == limited, limited


def test_the_back_arrow_reads_the_top_left_arrows_and_nothing_else():
    # #937: BackArrow through MaaFramework and the agent's seen(), on every capture of tests/screens: each one the config
    # lists it on (Luxcavation, the Battle Pass, the entry page, the help pager, Gift Search, the team pages), and no
    # other (the main window's tabs, an event, a battle, the map ...).
    # The arrows it does not read miss too (UNREAD_ARROW_SCREENS), as maatools.config.mts says.
    hits = set(run_child(__file__)["arrow_sweep"]["returned"])
    assert not ARROW_SCREENS & UNREAD_ARROW_SCREENS, sorted(ARROW_SCREENS & UNREAD_ARROW_SCREENS)
    assert hits == ARROW_SCREENS, f"missed: {sorted(ARROW_SCREENS - hits)}; read on: {sorted(hits - ARROW_SCREENS)}"


def test_go_home_taps_a_window_tab_that_does_not_open_its_page_only_a_limited_number_of_times():
    # Review of #375: HomeWindowTab had no limit, so a tab that showed its tap but never changed the page was tapped
    # until the end of time (a JumpBack gives GoHome a fresh timeout each time). 10 taps, then GoHomeLost's L3.
    o = run_child(__file__)["tab_stuck"]
    assert o["succeeded"] is False and len(o["clicks"]) == 10 and all(inside(WINDOW_TAB, *c) for c in o["clicks"]), o
    assert o["nodes"][-1] == "GoHomeLost" and o["stopped"] == 1, o


def test_go_home_taps_the_window_tab_again_after_the_game_restarted():
    # Review of #375: L3 cleared HomeBack's and HomeGameAway's hit counts but not HomeWindowTab's, so a task that used its
    # 10 taps could not tap the restarted game's Window tab at all.
    o = run_child(__file__)["tab_restart"]
    assert o["succeeded"] and o["in_a_row"] == 1 and "GoHomeLost" in o["nodes"], o
    assert len(o["clicks"]) == 11 and all(inside(WINDOW_TAB, *c) for c in o["clicks"]), o


@pytest.mark.parametrize("name, taps, node", [("mirror_map", [MAP_GEAR, TO_WINDOW, PAUSE_CONFIRM], "HomeMirror"),
                                               ("mirror_panel", [TO_WINDOW, PAUSE_CONFIRM], "HomeProgressPanel"),
                                               ("mirror_event_panel", [TO_WINDOW, PAUSE_CONFIRM], "HomeProgressPanel")])
def test_go_home_on_the_mirrors_map_or_its_panel_pauses_the_run_without_a_restart(name, taps, node):
    # #958 (live 2026-11-25): the list stopped mid-run and started again on the map. The map's back key only opens and
    # closes Dungeon Progress (spec 06), so GoHome's 5 back keys went open, close, open, close, open, then its L3. Now
    # L2's way out: the gear (on the map), To Window, Pause Exploration's Confirm, and the main window with the run paused
    # for the list's MirrorDungeon task to Resume. No back key, no restart, never Forfeit. The restarts in a row are used
    # up here (as in every scenario but the restart ones): an L3 would have run the stop procedure.
    # #991: the panel by its own text (HomeText's HomeProgressPanel), over the map (the same taps as HomeMirror's) and
    # over an event page (live 2026-11-29), where the map template does not read and the back keys went to L3.
    o = run_child(__file__)[name]
    assert o["succeeded"] and o["nodes"][-1] == "HomeReached" and node in o["nodes"], json.dumps(o)
    assert (o["keys"], o["starts"], o["stops"], o["stopped"]) == ([], 0, 0, 0), json.dumps(o)
    assert len(o["clicks"]) == len(taps) and all(inside(box, *c) for box, c in zip(taps, o["clicks"])), json.dumps(o)
    assert not any(inside(FORFEIT, *c) for c in o["clicks"]), json.dumps(o)
    assert any(f"{node}: run paused" in line for line in o["log"]), json.dumps(o)


def test_a_dungeon_progress_panel_that_takes_no_tap_is_tried_twice_then_left_to_the_back_key_and_l3():
    # #991: To Window that does nothing. HomeProgressPanel's two tries, then HomeText no longer picks it (hub_text.used_up):
    # without that, HomeText would hit on every look with nothing to act, and GoHome would never time out. Then the back
    # key and GoHomeLost's L3 as on any page GoHome does not know; the restarts are used up, so L3 runs the stop procedure.
    o = run_child(__file__)["mirror_event_panel_dead"]
    assert o["succeeded"] is False and o["nodes"][-1] == "GoHomeLost" and o["stopped"] == 1, json.dumps(o)
    assert o["nodes"].count("HomeProgressPanel") == 2 and "HomeMirror" not in o["nodes"], json.dumps(o)
    assert len(o["clicks"]) == 2 and all(inside(TO_WINDOW, *c) for c in o["clicks"]), json.dumps(o)
    assert o["keys"] == [4] * 5, json.dumps(o)
    assert sum("HomeProgressPanel: To Window did not go through" in line for line in o["log"]) == 2, json.dumps(o)


def test_go_home_reads_the_dungeon_progress_panel_by_its_text_after_the_popups():
    # #991: the panel by OCR whatever lies under it (an event page's back key opens it too), so one of HomeText's
    # entries (#365), after the popups; its title and its To Window label (the title alone reads on the entry page's
    # Resume dialog too). L2's way out as HomeMirror's: RecoverL2 tries the panel's own To Window before the map's gear.
    nodes = load_nodes()
    node = nodes["HomeProgressPanel"]
    title, label = node["all_of"]
    assert node["recognition"] == "And" and title == "RecoverToWindow" and nodes[title]["expected"] == "Dungeon Progress"
    assert label["recognition"] == "OCR" and label["expected"] == "Window"
    assert node["custom_action"] == "HomeMirror" and node["max_hit"] == 2
    entries = nodes["HomeText"]["custom_recognition_param"]["entries"]
    assert entries[-1] == "HomeProgressPanel" and "PopupButton" in entries
    assert strip(nodes["RecoverL2"]["next"]) == ["RecoverToWindow", "RecoverGear"]


def test_the_panel_node_reads_the_dungeon_progress_panel_and_nothing_else():
    # #991: HomeProgressPanel through MaaFramework and the agent's seen(), on every capture of tests/screens (261 on
    # 2026-11-29): the panel over the map and over an event page (PANEL_SCREENS); no Resume dialog, Forfeit or Pause
    # Exploration dialog, map, event or other page.
    hits = set(run_child(__file__)["panel_sweep"]["returned"])
    assert hits == PANEL_SCREENS, f"read on: {sorted(hits - PANEL_SCREENS)}; missed: {sorted(PANEL_SCREENS - hits)}"


def test_go_home_pauses_the_run_the_way_l2_does_and_reads_no_ocr_of_its_own():
    # #958: one way out of the map, L2's (RecoverL2), not a second one. The map template alone: it reads under the open
    # panel too (maatools.config.mts: DungeonProgress.png, ProgressPanel.png), and GoHome's next lists no OCR (#365).
    nodes = load_nodes()
    node = nodes["HomeMirror"]
    assert node["recognition"] == "Or" and node["any_of"] == ["MirrorMap"] and set(node["any_of"]) <= L2_SCREENS
    assert nodes["MirrorMap"]["recognition"] == "TemplateMatch"
    assert node["custom_action"] == "HomeMirror" and node["max_hit"] == 2
    hub = strip(nodes["GoHome"]["next"])
    assert hub.index("HomeInBattle") < hub.index("HomeMirror") < hub.index("HomeBack")


def test_home_mirror_hits_the_map_and_what_opens_over_it_and_nothing_else():
    # #958: every capture of tests/screens (261 on 2026-11-29) through MaaFramework and the agent's seen(): 34 hits, the
    # map and what opens over it (MAP_SCREENS); no page of the main window, the entry page, a battle, an event, the shop
    # or the theme packs.
    hits = run_child(__file__)["sweep"]["returned"]
    assert set(hits) == MAP_SCREENS, f"hits not listed: {set(hits) - MAP_SCREENS}; listed, missed: {MAP_SCREENS - set(hits)}"


def test_a_restart_lets_go_home_use_each_of_its_limited_nodes_afresh(monkeypatch):
    # Review of #375: L3 clears the hit counts of GoHome's nodes that have a max_hit, or the restarted game could not use
    # them; HomeMirror (#958) is one of them.
    import actions

    nodes = load_nodes()
    limited = limited_nodes(nodes)
    context = MagicMock()
    context.run_task.return_value.status.succeeded = True
    monkeypatch.setitem(actions.STUCK, "restarts", recovery.Restarts())
    monkeypatch.setitem(actions.STUCK, "halted", None)
    patch_all(monkeypatch, "TASK", {})
    patch_all(monkeypatch, "forget_game_state", lambda: None)
    assert actions.restart_game(context, "test")
    assert {c.args[0] for c in context.clear_hit_count.call_args_list} == limited


def test_go_home_is_not_a_task_of_the_interface():  # the daily tasks run it themselves (#365); no PI entry of its own
    interface = interface_json()
    assert "GoHome" not in [t["name"] for t in interface["task"]]


if __name__ == "__main__":
    child()
