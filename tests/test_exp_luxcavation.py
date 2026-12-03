"""ExpLuxcavation (#366): from wherever the last task left the game to the main window, Drive, Luxcavation's EXP tab
and the rightmost open stage's Enter; one battle later, back to the main window, a success. ThreadLuxcavation (#368),
in test_thread_luxcavation.py: the same to the Thread tab's open card, its Level Select and that list's bottom row.

The real task in a child process (daily_child.py), on a model of the game: a screenshot per screen, taps and the back
key that move between them. Enter opens the team page (LuxTeamSelect.png), its title already TEAMS #3: the team's row is neither tapped
nor dragged to, and the model takes To Battle! there. To Battle! goes straight to the battle (live 2026-10-27: no level warning, no start confirm); the model
plays it as an unknown screen, then the battlefield's VICTORY, then the results page (LuxResultVictory.png, LuxResultThread.png
or LuxResultDefeat.png), which stays until Confirm or the back key and leads back to the EXP or Thread tab.

The scenarios are the tasks' screen paths, a few of them in one scenario; each decision of the task (the plan, a result's
next step, the Consecutive Battle's count) is tested in process in test_luxcavation.py (#641).
"""

import json

import numpy as np
from daily_child import (GLOBAL_DEFAULTS, ROOT, bind, game_class, inside, interface as interface_json, live_frame, load,
                         result, run_child, said, screen)
from agent_patch import rebind

WINDOW_TAB = (790, 608, 70, 64)
DRIVE_TAB = (930, 600, 110, 80)
LUXCAVATION = (355, 97, 190, 125)  # Drive's Luxcavation button
EXP_TAB = (68, 234, 154, 60)
THREAD_TAB = (68, 304, 154, 60)
CARD_ENTER = (293, 462, 157, 36)  # the open card's Enter (LuxThread.png: Wrath's, at the left)
LEVEL_ENTERS = [(780, 243 + 101 * i, 100, 40) for i in range(3)]  # Lv40, Lv50, Lv60 of the Level Select; the last is the hardest
ENTERS = {"exp": (1000, 455, 240, 50), "locked": (660, 455, 240, 50),  # stage 9's Enter: the rightmost, the middle card
          "stage10": (1000, 455, 240, 50)}  # stage 10's, the rightmost (#886)
TEAM_ROW = (75, 365, 110, 36)  # the TEAMS #3 row of the team page's list (LuxTeamSelect.png), lit and on the title
TO_BATTLE = (1070, 560, 150, 55)
# The order marks 1-10 on the cards of LuxTeamSelect.png and LuxTeamSelectChain.png, read by the task's OCR as live.
TEAM_ORDER = ["Ryōshū", "Yi Sang", "Faust", "Hong Lu", "Rodion", "Ishmael", "Outis", "Heathcliff", "Sinclair", "Don Quixote"]
RESULT_CONFIRM = (1045, 540, 165, 60)  # the results page's Confirm (live 2026-10-27: (1125, 570))
# The bot's taps on To Battle! and on the results page's Confirm: each lies inside the other's box, so they are counted
# by the point.
TO_BATTLE_TAP, CONFIRM_TAP = [1145, 588], [1125, 570]
# A battle's event (live 2026-10-28, J1, LuxEvent*.png): the lit button bottom right (SKIP, Commence, Continue), the
# check's card alone at the right, the rightmost sinner of the check prompt (Very High).
EVENT_BUTTON = (1040, 612, 190, 66)
EVENT_CARD = (740, 110, 405, 140)
VERY_HIGH = (530, 620, 70, 70)
EVENT_PORTRAITS = (40, 620, 560, 70)
# The Consecutive Battle box (live 2026-10-27, tests/screens/LuxConsec*.png): a tap on the title opens its row, the row's
# buttons 1<<, -, +, >>10 change N from 1 to 10. Per page: title, row y, button xs.
BOX = {"exp": ((1110, 254), 286, {"one": 1008, "minus": 1038, "plus": 1179, "ten": 1209}),
       "thread": ((370, 226), 259, {"one": 272, "minus": 305, "plus": 436, "ten": 469}),
       "level": ((640, 183), 217, {"one": 530, "minus": 563, "plus": 716, "ten": 749})}
# The box moves with its card: the centre of the Enter under it on each page (LuxExp.png, LuxExpLocked.png, LuxThread.png), where
# BOX's numbers hold for stage 9 at the right and the Thread tab's card.
CARD = {"exp": (1079, 479), "locked": (738, 479), "thread": (372, 481), "stage10": (1079, 479)}
FIGHT_SHOTS = 4  # screenshots the battle takes before its results page: the first of them gray, the rest VICTORY on a win
# The pass page (#429, test_pass_task.py's): the main window's banner, the Pass Missions tab, the Daily tab.
BANNER = (940, 190, 270, 90)
TITLE_TAP = (540, 300, 200, 120)
MISSIONS_TAB = (305, 38, 140, 38)
DAILY_TAB = (256, 210, 30, 100)
PASS = {"underway": "PassMissionsDailyUnderway.png", "done": "PassMissionsDaily.png", "weekly": "PassMissionsWeekly.png"}

SCREENS = {"main": "MainWindow.png", "title": "Title.png", "drive": "Drive.png", "exp": "LuxExp.png", "locked": "LuxExpLocked.png",
           "stage10": "LuxExpStage10.png",
           "thread": "LuxThread.png", "team": "LuxTeamSelect.png", "scrolled": "LuxThreadScrolled.png", "levels": "LuxThreadLevels.png", "fight": None,
           "victory": "Victory.png", "win": "LuxResultVictory.png", "thread_win": "LuxResultThread.png", "lose": "LuxResultDefeat.png",
           "ev_story": "LuxEventStory.png", "ev_card": "LuxEventCard.png", "ev_check": "LuxEventCheck.png",
           "ev_commence": "LuxEventCommence.png", "ev_passed": "LuxEventPassed.png", "ev_text": "LuxEventText.png",
           "ev_continue": "LuxEventContinue.png", "chain_team": "LuxTeamSelectChain.png"}
# Each event screen and the tap that leads on from it, live 2026-10-28: SKIP, the card, the Very High sinner, Commence,
# SKIP, a tap on the text once SKIP is grey (live: on the dialog; anywhere off the button here), Continue back to the battle.
EVENT_STEPS = {"ev_story": (EVENT_BUTTON, "ev_card"), "ev_card": (EVENT_CARD, "ev_check"), "ev_check": (VERY_HIGH, "ev_commence"),
               "ev_commence": (EVENT_BUTTON, "ev_passed"), "ev_passed": (EVENT_BUTTON, "ev_text"),
               "ev_continue": (EVENT_BUTTON, "fight")}


# scenario: (start screen, team, count, retries, how the battles end, then for the Thread task the tab Luxcavation
# opens on and the page a battle ends on); the main window shows 182 Modules, an EXP stage takes 3, a Thread level 2. A
# battle the list does not reach ends in a win. CONSECUTIVE: the scenarios that fight their wins as Consecutive Battles
# (#375), off for the rest. DAILY: the scenarios in daily mode (#431), the rest fight count in count mode. They are the
# settings file's luxcavation.<task> (#813).
WIN, LOSE = ["win"], ["lose"]
SCENARIOS = {"drive": ("drive", "b", 1, 0, WIN), "lose_retry": ("locked", "b", 1, 1, LOSE + WIN),
             "x12": ("drive", "b", 12, 0, WIN), "done_today": ("drive", "b", 2, 0, WIN), "no_pass": ("drive", "b", 1, 0, WIN),
             "stage10": ("drive", "b", 1, 0, WIN), "stage10_x3": ("drive", "b", 3, 0, WIN)}
CONSECUTIVE = {"x12", "stage10", "stage10_x3"}
DAILY = {"drive", "done_today", "no_pass", "stage10"}
# #429: the pass page opening on its Weekly tab, the pass's Clear EXP Luxcavation row done (one won today: in daily
# mode nothing to fight, count 2 unused; count mode fights all the same, #431), no pass page (its hub's 60 s cut to 5;
# the main window live, as a still one that takes no tap is a frozen game, #440).
# #886: the EXP tab's rightmost open stage is the 10th, never cleared (LuxExpStage10.png): its card has no Consecutive
# Battle box until a battle on it is won.
STATES = {"drive": {"pass_tab": "weekly"}, "done_today": {"pass_row": "done"}, "lose_retry": {"pass_row": "done"},
          "no_pass": {"pass_row": None, "live": True, "override": {"ExpPassHub": {"timeout": 5000}}},
          "stage10": {"stage": "stage10"}, "stage10_x3": {"stage": "stage10"}}


def bonuses(png, n):
    """png (a Thread tab, Daily Bonuses 0/3) with its "0/3" painted over as n/3, or blank when n is None."""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.open(ROOT / "tests" / "screens" / png).convert("RGB")
    draw = ImageDraw.Draw(im)
    draw.rectangle((630, 24, 680, 53), fill=im.getpixel((620, 30)))
    if n is not None:
        draw.text((636, 25), f"{n}/3", fill=(40, 30, 20), font=ImageFont.load_default(size=26))
    return np.ascontiguousarray(np.array(im)[:, :, ::-1])


def child(task="ExpLuxcavation", scenarios=SCENARIOS, consecutive=CONSECUTIVE, states=None, daily=DAILY):
    """Run task from each of its scenarios (SCENARIOS' shape), those in `daily` in daily mode, the rest in count mode;
    print one JSON line {scenario: {succeeded, nodes, clicks, keys, options}}, options the agent's options lines.
    test_thread_luxcavation.py runs ThreadLuxcavation's on this model: one child run per file, as CI's shards split the
    tests by file (conftest.py). states: a scenario's model attributes other than the defaults (Game.set), and
    "override", the pipeline override it runs with."""
    actions, resource = load()
    (actions.ROOT / "config").mkdir()
    settings = json.loads((ROOT / "tests" / "settings_cases.json").read_text(encoding="utf-8"))["valid"]
    settings["teams"][1]["game_team"] = 3  # the row LuxTeamSelect.png has lit
    settings["teams"][1]["deployment_order"] = {"custom": TEAM_ORDER}  # its cards' order: no pick on the still screenshot

    class Game(game_class()):
        """The screen the game shows and what a tap or the back key does there."""

        images = {**{name: screen(png) if png else np.full((720, 1280, 3), 40, np.uint8) for name, png in SCREENS.items()},
                  **{f"pass_{name}": screen(png) for name, png in PASS.items()}, "pass": screen("PassBattlePass.png"),
                  "main_live": live_frame(screen(SCREENS["main"])),
                  **{f"{name}{n}": bonuses(SCREENS[name], n) for name in ("thread", "scrolled") for n in (0, 2, 3)}}

        def set(self, start, lux_tab="thread", after="thread"):
            self.screen, self.clicks, self.keys, self.shots = start, [], [], 0
            self.pass_row = "underway"  # the pass's Daily tab: "underway" (0 won today), "done"; None: no pass page
            self.pass_tab = "daily"  # the tab the pass page's Pass Missions opens on: "daily", "weekly"
            self.bonuses = 3  # the Thread tab's Daily Bonuses n/3 (n left)
            self.stage = "exp" if start != "locked" else "locked"
            self.unboxed = {"stage10"}  # the pages with no Consecutive Battle box: a stage never cleared (#886; Thread's, #900)
            self.outcomes = []  # each battle's end, in order: "win", "lose", or None (no results page: straight back to the tab)
            self.outcome = None
            self.lux_tab = lux_tab  # the tab Luxcavation opens on
            self.after = after  # the page a Thread battle ends on: "thread" or "levels"
            self.swipes = []
            self.drags = []  # the team list's
            self.event = False  # an event comes up on the battle's second screenshot
            self.reset_boxes()
            self.fights = []  # the N each battle started with
            self.presses = []  # the box's buttons pressed, by name
            self.live, self.frames = False, 0  # the main window's picture moves at every other screenshot, as a live game's banners
            self.frozen, self.stops, self.starts = False, 0, 0  # frozen: no tap taken until the game restarts (#440)

        def stop_app(self, intent):
            self.stops += 1
            self.frozen = False
            return True

        def start_app(self, intent):
            self.starts += 1
            self.screen = "title"
            return True

        def reset_boxes(self):
            """The game's Consecutive Battle goes back to x1 on leaving Luxcavation and after a result (live 2026-10-28)."""
            self.n, self.open, self.fight_box = {"exp": 1, "thread": 1, "level": 1}, False, "exp"

        def box(self):
            """The Consecutive Battle box the page on show has: its key in BOX, None where there is none."""
            return {"exp": "exp", "locked": "exp", "stage10": "exp", "thread": "thread", "levels": "level"}.get(self.screen)

        def shift(self):
            """How far the box on show lies from BOX's numbers: the card it is on is in the middle where stage 10 is locked."""
            card, home = CARD.get(self.screen), CARD.get(self.box())
            return (0, 0) if card is None else (card[0] - home[0], card[1] - home[1])

        def read(self, box, enter=None):
            """What the title reads at the roi LuxEnter hands over: nothing where the box is not, as on the real captures."""
            return self.n[box] if self.shown(box, enter) else None

        def shown(self, box, enter=None):
            """Whether the box's label is on show at the roi LuxEnter hands over (lux_actions.consecutive_shown)."""
            if self.box() != box or self.screen in self.unboxed:
                return False
            card = CARD.get(self.screen)
            return not (card and (enter is None or abs(enter[0] - card[0]) > 20 or abs(enter[1] - card[1]) > 20))

        def screencap(self):
            if self.screen == "fight":
                self.shots += 1
                if self.event and self.shots == 2:
                    self.event, self.screen = False, "ev_story"
                    return self.images["ev_story"]
                if self.shots > FIGHT_SHOTS:
                    self.screen = self.stage if self.outcome is None else "result"
                    if self.outcome == "win":
                        self.unboxed.clear()  # cleared once: the box shows from now on, on the Thread card and its Level Select too (#900)
                elif self.shots > 1 and self.outcome == "win":
                    return self.images["victory"]
            if self.screen == "team" and self.n[self.fight_box] > 1:
                return self.images["chain_team"]  # live 2026-10-28: Chain To Battle! after a Consecutive Battle x N
            if self.screen == "result":
                return self.images["thread_win" if self.outcome == "win" and self.after == "levels" else self.outcome]
            if self.screen in ("thread", "scrolled"):
                return self.images[f"{self.screen}{self.bonuses}"]
            if self.screen == "main" and self.live:
                self.frames += 1
                return self.images["main_live" if self.frames % 2 else "main"]
            return self.images[self.screen]

        def on_tap(self, x, y):
            if self.frozen:
                return True
            before = self.screen
            box = self.box()
            if box and self.tap_box(box, x, y):
                return True
            self.tap(x, y)
            if self.screen in ("drive", "main") or before == "result":
                self.reset_boxes()
            return True

        def tap_box(self, box, x, y):
            (title_x, title_y), row_y, buttons = BOX[box]
            dx, dy = self.shift()
            title_x, title_y, row_y, buttons = title_x + dx, title_y + dy, row_y + dy, {k: v + dx for k, v in buttons.items()}
            if abs(x - title_x) <= 40 and abs(y - title_y) <= 12:
                self.open = not self.open
                return True
            if not (self.open and abs(y - row_y) <= 12):
                return False
            for name, button_x in buttons.items():
                if abs(x - button_x) <= 14:
                    self.presses.append(name)
                    self.n[box] = {"one": 1, "minus": max(1, self.n[box] - 1), "plus": min(10, self.n[box] + 1), "ten": 10}[name]
                    return True
            return False

        def tap(self, x, y):
            s = self.screen
            if s in EVENT_STEPS and inside(EVENT_STEPS[s][0], x, y):
                self.screen = EVENT_STEPS[s][1]
            elif s == "ev_text" and not inside(EVENT_BUTTON, x, y):
                self.screen = "ev_continue"
            elif s == "drive" and inside(WINDOW_TAB, x, y):
                self.screen = "main"
            elif s == "title" and inside(TITLE_TAP, x, y):
                self.screen = "main"
            elif s == "main" and inside(BANNER, x, y) and self.pass_row:
                self.screen = "pass"
            elif s == "pass" and inside(MISSIONS_TAB, x, y):
                self.screen = "pass_weekly" if self.pass_tab == "weekly" else f"pass_{self.pass_row}"
            elif s == "pass_weekly" and inside(DAILY_TAB, x, y):
                self.screen = f"pass_{self.pass_row}"
            elif s == "main" and inside(DRIVE_TAB, x, y):
                self.screen = "drive"
            elif s == "drive" and inside(LUXCAVATION, x, y):
                self.screen = self.lux_tab  # the tab last left open
            elif s in ("thread", "scrolled") and inside(EXP_TAB, x, y):
                self.screen = self.stage
            elif s in ("exp", "locked", "stage10") and inside(THREAD_TAB, x, y):
                self.screen = "thread"
            elif s == "thread" and inside(CARD_ENTER, x, y):
                self.screen = "levels"
                self.n["level"] = self.n["thread"]  # the Level Select starts from the card's N (live 2026-10-27)
            elif s == "levels" and inside(LEVEL_ENTERS[-1], x, y):
                self.screen, self.fight_box = "team", "level"
                self.stage = self.after
            elif s in ENTERS and inside(ENTERS[s], x, y):
                self.screen, self.fight_box = "team", "exp"
            elif s == "team" and inside(TO_BATTLE, x, y):
                self.screen, self.shots = "fight", 0
                self.fights.append(self.n[self.fight_box])
                self.outcome = self.outcomes.pop(0) if self.outcomes else "win"
            elif s == "result" and inside(RESULT_CONFIRM, x, y):
                self.screen = self.stage  # live: the EXP or the Thread tab, not the Level Select
            return True

        def on_swipe(self, down, last):
            if abs(last[1] - down[1]) > abs(last[0] - down[0]):
                self.drags.append((down, last))  # the team list's scroll: a drag up or down, not the Thread tab's swipe
                return True
            self.swipes.append((down, last))
            if self.screen == "scrolled" and last[0] - down[0] > 300:  # the finger to the right: the left cards show
                self.screen = "thread"
            return True

        def on_key(self, keycode):
            before = self.screen
            self.key(keycode)
            if self.screen in ("drive", "main") or before == "result":
                self.reset_boxes()
            return True

        def key(self, keycode):
            if keycode == 4 and self.screen in ("exp", "locked", "stage10", "thread"):
                self.screen = "drive"
            elif keycode == 4 and self.screen == "levels":  # live 2026-10-26: back closes the Level Select
                self.screen = "thread"
            elif keycode == 4 and self.screen == "result":  # live 2026-10-27: back leaves the results page as Confirm does
                self.screen = self.stage
            elif keycode == 4 and self.screen.startswith("pass"):  # the pass pages have no tab bar (test_pass_task.py)
                self.screen = "main"
            return True

    game = Game()
    game.set("main")
    rebind("consecutive_now", lambda context, image, box, enter=None: game.read(box, enter))
    rebind("consecutive_shown", lambda context, image, box, enter=None: game.shown(box, enter))
    tasker = bind(resource, game)
    out = {"error": None}
    for scenario, (start, team, count, retries, outcomes, *rest) in scenarios.items():
        # the count set in daily mode too, as a user who switched back leaves it
        opts = {"mode": "daily" if scenario in daily else "count", "count": count, "team": team, "retries": retries,
                "consecutive": scenario in consecutive}
        (actions.ROOT / "config" / "settings.json").write_text(
            json.dumps({**settings, "luxcavation": {"exp": opts, "thread": opts}}), encoding="utf-8")
        game.set(start, *rest)
        game.outcomes = list(outcomes)
        game.event = scenario == "thread_event"
        state = dict((states or {}).get(scenario, {}))
        override = state.pop("override", {})
        for name, value in state.items():
            setattr(game, name, value)
        actions.LOG.clear()
        out[scenario] = {**result(tasker.post_task(task, override).wait().get(), game, actions),
                         "swipes": game.swipes, "drags": game.drags, "fights": game.fights, "presses": game.presses,
                         "restarts": [game.stops, game.starts],
                         "options": said(actions, " options: "), "log": list(actions.LOG)}
    print(json.dumps(out))


def test_exp_luxcavation_goes_home_first_enters_the_rightmost_open_stage_and_ends_home():
    out = run_child(__file__)
    o = out["drive"]
    print("\n".join(o["log"]))  # shown when the test fails: where the task went
    assert o["succeeded"], o["nodes"]
    taps = o["clicks"]
    # GoHome first (the Window tab); the pass page's banner and Pass Missions tab, which opens on the Weekly tab: the
    # Daily tab, no row tapped (#429: its Clear EXP Luxcavation row under way, nothing won today); the back key home; then
    # Drive, Luxcavation, the EXP tab (Thread was open), stage 9's Enter and To Battle!: the team (TEAMS #3) is on the
    # title already, its row neither tapped nor dragged to
    steps = (WINDOW_TAB, BANNER, MISSIONS_TAB, DAILY_TAB, DRIVE_TAB, LUXCAVATION, EXP_TAB, ENTERS["exp"], TO_BATTLE)
    assert [inside(box, *xy) for box, xy in zip(steps, taps)] == [True] * 9
    assert taps.count(taps[7]) == 1 and taps.count(taps[8]) == 1  # one battle
    assert not [xy for xy in taps if inside(TEAM_ROW, *xy)] and o["drags"] == []
    # Consecutive Battle off: the box is never touched
    assert o["fights"] == [1] and o["presses"] == [] and title_taps(o, "exp") == []
    # Its results page (live-1 F2): Victory read, Confirm, back on the EXP tab: done, and GoHome again (the back key,
    # then the Window tab)
    assert taps[9] == CONFIRM_TAP and o["nodes"].count("LuxResult") == 1
    assert o["keys"] == [4, 4] and inside(WINDOW_TAB, *taps[-1]) and len(taps) == 11
    assert o["nodes"].count("LuxTeamSelect") == 1
    assert o["nodes"][:5] == ["ExpLuxcavation", "ExpPassHome", "ExpPassHub", "PassBanner", "PassMissionsTab"]
    assert o["nodes"][5:9] == ["ExpPassDaily", "ExpPassRead", "ExpHome", "ExpHub"] and o["nodes"][-1] == "TaskDone"
    assert o["done"] == "EXP Luxcavation: 1 won"


def test_daily_mode_fights_no_exp_battle_once_the_pass_row_is_done_whatever_count_says():
    # #429: the pass page opens on its Daily tab, the row done, the day's 1 won: nothing fought; #431: count 2 unused
    o = run_child(__file__)["done_today"]
    assert o["succeeded"] and enters(o) == [] and o["nodes"][-1] == "TaskDone" and o["screen"] == "main"
    assert o["nodes"][4:6] == ["PassMissionsTab", "ExpPassRead"]
    assert o["done"] == "EXP Luxcavation: the pass's Clear EXP Luxcavation row done (1 won today), 1 a day: nothing to fight"
    assert not any(inside(DRIVE_TAB, *xy) for xy in o["clicks"])


def test_an_unread_pass_fights_nothing_and_ends_a_success():
    # #429 item 4: a battle more than the day's target costs Modules, so a day not read is a day not fought.
    o = run_child(__file__)["no_pass"]
    assert o["succeeded"], o["nodes"]
    assert enters(o) == [] and "ExpPassLost" in o["nodes"] and o["nodes"][-1] == "TaskDone"
    assert o["done"] == "EXP Luxcavation: the pass page was not reached in 60 s: nothing fought"
    assert not any(inside(DRIVE_TAB, *xy) for xy in o["clicks"])


def enters(o, stage="exp"):
    return [xy for xy in o["clicks"] if inside(ENTERS[stage], *xy)]


def confirms(o):
    return [xy for xy in o["clicks"] if xy == CONFIRM_TAP]


def test_a_defeat_counts_nothing_and_the_same_stage_is_played_again_within_the_retries():
    # live-1 F2, F3: the results page's red Defeat is the battle's result; Confirm, then the EXP tab's Enter again. The
    # stage is the rightmost open one, in the middle where the 10th is locked (LuxExpLocked.png, where the task starts).
    o = run_child(__file__)["lose_retry"]
    assert o["succeeded"], o["nodes"]
    assert len(enters(o, "locked")) == 2 and enters(o) == [] and len(confirms(o)) == 2 and o["nodes"].count("LuxResult") == 2
    assert o["nodes"][-1] == "TaskDone" and o["done"] == "EXP Luxcavation: 1 won"
    # count mode (#431): the pass row is done today, yet the pass page is never opened and the battle is fought
    assert not any(inside(BANNER, *xy) for xy in o["clicks"]) and "PassBanner" not in o["nodes"]
    assert o["nodes"][:4] == ["ExpLuxcavation", "ExpCountMode", "ExpHome", "ExpHub"]


def test_daily_mode_reads_the_day_whatever_count_the_file_holds():
    # #431: the count stays in the file in daily mode, as a user who switched back leaves it; the day decides (#813: the
    # options line shows what the file holds)
    o = run_child(__file__)["drive"]
    assert o["options"] == [f"options: {GLOBAL_DEFAULTS}, mode=daily, count=1, team=b, retries=0, consecutive=false"]
    assert o["succeeded"] and o["done"] == "EXP Luxcavation: 1 won"


def test_count_mode_fights_the_count_the_settings_file_holds():
    # luxcavation.exp mode count, count 12: twelve won
    o = run_child(__file__)["x12"]
    assert o["options"] == [f"options: {GLOBAL_DEFAULTS}, mode=count, count=12, team=b, retries=0, consecutive=true"]
    assert o["succeeded"] and o["fights"] == [10, 2] and o["done"] == "EXP Luxcavation: 12 won"


def test_a_stage_with_no_consecutive_battle_box_is_fought_one_battle_in_daily_mode():
    # #886 (live 2026-11-22): stage 10 newly open at the right, its card with no box; the day's one battle is fought there
    # as one battle, not stopped for a box that does not read.
    o = run_child(__file__)["stage10"]
    assert o["succeeded"], o["nodes"]
    assert o["fights"] == [1] and o["presses"] == [] and title_taps(o, "exp") == [] and len(enters(o, "stage10")) == 1
    assert o["done"] == "EXP Luxcavation: 1 won"


def test_count_mode_fights_one_battle_where_the_box_is_missing_then_the_rest_as_one_once_it_shows():
    # #886: count 3 on stage 10 never cleared: one battle; the win clears the stage and its box shows (the game's "Clear
    # Stage once to unlock Consecutive Battle"), so the next Enter sets x2 for the two left.
    o = run_child(__file__)["stage10_x3"]
    assert o["succeeded"], o["nodes"]
    assert o["fights"] == [1, 2] and o["presses"] == ["plus"] and o["done"] == "EXP Luxcavation: 3 won"


def test_exp_luxcavation_is_a_task_of_the_interface():
    interface = interface_json()
    assert {"name": "ExpLuxcavation", "label": "$ExpLuxcavation", "entry": "ExpLuxcavation"} in interface["task"]


def title_taps(o, box):
    (x, y), _, _ = BOX[box]
    return [xy for xy in o["clicks"] if abs(xy[0] - x) <= 40 and abs(xy[1] - y) <= 12]


def test_consecutive_splits_more_than_ten_wins_into_ten_and_the_rest():
    # #375: count 12 is x10, then x2: the title opened, >>10, closed; one battle; the game resets to x1 after a result, so
    # the second Enter from the same tab sets x2. The team page of a chain says Chain To Battle! and is known all the same.
    o = run_child(__file__)["x12"]
    assert o["succeeded"], o["nodes"]
    assert o["fights"] == [10, 2] and o["presses"] == ["ten", "plus"] and len(title_taps(o, "exp")) == 4
    assert len(enters(o)) == 2 and o["clicks"].count(TO_BATTLE_TAP) == 2 and o["done"] == "EXP Luxcavation: 12 won"
    assert o["nodes"].count("LuxTeamSelect") == 2 and o["keys"] == [4]  # count mode: no pass page, one trip home at the end


if __name__ == "__main__":
    child(states=STATES)
