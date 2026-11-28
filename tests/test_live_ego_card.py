"""tools/live/ego_card.py: opens a sinner's E.G.O card while the bot runs, and times how long it stays (#468).

It reads the card with the EgoCard node's own templates and the planning phase with BattleTurn's, on the live captures
of tests/screens, and long-presses the portrait under a skill slot, as the investigation opened the card (2.5 s).
"""
from pathlib import Path

import cv2

from live import ego_card as ec

SCREENS = Path(__file__).resolve().parent / "screens"
CARDS = ["LuxBattleEgoCard.png", "BattleEgoCard.png", "LuxBattleEgoCards.png", "BattleEgoCardsTwo.png"]


def read(name):
    return cv2.imread(str(SCREENS / name))  # BGR, as MaaFramework's screencap


def test_the_card_is_read_with_the_ego_card_nodes_templates():
    assert all(ec.card_up(read(f)) for f in CARDS)
    assert not any(ec.card_up(read(f)) for f in ["BattleTurn.png", "BattlePause.png", "BattleMenu.png", "MainWindow.png"])


def test_the_cards_in_a_row_are_counted_by_their_details_buttons():
    # One card, two side by side (Details 0.96 and 0.93), three in a row (the side ones 0.87): the run's widest row.
    assert [ec.cards(read(f)) for f in CARDS] == [1, 1, 3, 2]
    assert ec.cards(read("BattleTurn.png")) == 0


def test_the_planning_phase_gives_the_win_rate_labels_x():
    # The pipeline's comment on BattleTurn: x 984 with 7 slots (BattleTurn.png), 1022 with 8 (BattleTurnEven.png).
    assert abs(ec.win_rate_x(read("BattleTurn.png")) - 984) <= 2
    assert abs(ec.win_rate_x(read("BattleTurnEven.png")) - 1022) <= 2
    assert ec.win_rate_x(read("BattlePause.png")) is None


class Bot:
    """The frames the screen shows in turn (the last one stays), a clock the sleeps move, the presses and lines."""

    def __init__(self, frames):
        self.frames, self.now, self.presses, self.said = [read(f) for f in frames], 0.0, [], []

    def grab(self):
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]

    def run(self, slot=0, attempts=2):
        return ec.open_card(self.grab, lambda x, y, s: self.presses.append((x, y, s)), self.said.append, slot=slot,
                            hold=2.5, attempts=attempts, clock=lambda: self.now, sleep=self.sleep)

    def sleep(self, s):
        self.now += s


def test_a_press_on_the_slots_portrait_opens_the_card_and_its_close_is_timed():
    bot = Bot(["BattlePause.png", "BattleTurn.png", "BattleEgoCard.png", "BattleEgoCard.png", "BattleTurn.png"])
    assert bot.run(slot=2) == 0
    assert bot.presses == [(524, 665, 2.5)]  # 7 slots 81 px apart, centred on x 605: the third at 524
    assert "card open: 1 card" in bot.said
    assert bot.said[-1].startswith("card gone") and "s after it showed" in bot.said[-1]


def test_a_press_that_opens_no_card_is_tried_again_3_s_later():
    bot = Bot(["BattleTurn.png"])
    assert bot.run(attempts=2) == 2 and len(bot.presses) == 2


def test_a_card_that_stays_is_a_failure():
    bot = Bot(["BattleTurn.png", "BattleEgoCard.png"])
    assert bot.run() == 1 and bot.said[-1].startswith("card still up")


def test_opening_a_card_on_the_pc_window_without_the_emulator_lane_looks_at_no_window(tmp_path, monkeypatch, capsys):
    # #949, spec #922 D14: the PC window is the emulator lane's
    import pytest

    from live import device, queue

    monkeypatch.delenv(queue.TICKET_ENV, raising=False)
    monkeypatch.setattr(device, "connect", lambda port: pytest.fail("the emulator was connected to"))
    monkeypatch.setattr(device, "connect_pc", lambda: pytest.fail("a window was looked at"))
    assert ec.main(["--device", "pc", "open", "--slot", "0", "--out", str(tmp_path)]) == 1
    assert "refused" in (out := capsys.readouterr().out) and "emulator lane" in out


def press_on_pc(tmp_path, monkeypatch, problem=None):
    """ec.main's open on the PC window, its press the only step: the swipes the controller got."""
    import pytest
    from test_live_pc_shots import hold_lane

    from live import device

    hold_lane(tmp_path, monkeypatch)
    swipes = []

    class Ctl:
        def post_swipe(self, *args):
            swipes.append(args)
            self.problem = problem
            return self

        def wait(self):
            return self
    monkeypatch.setattr(device, "connect", lambda port: pytest.fail("the emulator was connected to"))
    monkeypatch.setattr(device, "connect_pc", lambda takes_input=False: takes_input and Ctl())

    def open_card(screencap, press, say, slot, hold, attempts, timeout, shot):
        press(100, 200, 2.5)
        return 0
    monkeypatch.setattr(ec, "open_card", open_card)
    return ec.main(["--device", "pc", "open", "--slot", "0", "--out", str(tmp_path / "out")]), swipes


def test_opening_a_card_on_the_pc_window_presses_through_the_pc_window_controller(tmp_path, monkeypatch):
    # #946: the PC window controller takes input; a press is a swipe that stays on its point (device.press)
    assert press_on_pc(tmp_path, monkeypatch) == (0, [(100, 200, 100, 200, 2500)])


def test_a_pc_window_that_turns_unusable_stops_the_open_at_the_next_grab_with_why(tmp_path, monkeypatch):
    # the controller answers a minimized or closed window with a black frame: no card reads on it, so the reason stops it
    import numpy as np
    import pytest
    from test_live_pc_shots import Job, hold_lane

    from live import device
    from runner import pc

    hold_lane(tmp_path, monkeypatch)

    class Ctl:
        problem = None

        def post_screencap(self):
            self.problem = pc.Problem("PcMinimized", {}, "the game's window is minimized")
            return Job(np.zeros((720, 1280, 3), np.uint8))
    monkeypatch.setattr(device, "connect_pc", lambda takes_input=False: Ctl())
    grabs = []

    def open_card(grab, press, say, slot, hold, attempts, timeout, shot):
        grabs.append(grab())
        return 0
    monkeypatch.setattr(ec, "open_card", open_card)
    with pytest.raises(SystemExit, match="stop: the game's window is minimized"):
        ec.main(["--device", "pc", "open", "--slot", "0", "--out", str(tmp_path / "out")])
    assert grabs == []


def test_a_black_frame_of_the_pc_window_stops_the_open_with_why_though_no_problem_is_held(tmp_path, monkeypatch):
    # a minimize between the controller's look and its screencap (runner/pc.py: a known gap) gives black, no problem
    import numpy as np
    import pytest
    from test_live_pc_shots import Job, hold_lane

    from live import device

    hold_lane(tmp_path, monkeypatch)

    class Ctl:
        problem = None

        def post_screencap(self):
            return Job(np.zeros((720, 1280, 3), np.uint8))
    monkeypatch.setattr(device, "connect_pc", lambda takes_input=False: Ctl())
    monkeypatch.setattr(ec, "open_card", lambda grab, *rest: grab() is None)
    with pytest.raises(SystemExit, match="stop: the screencap of the game's window gave no image or a black one"):
        ec.main(["--device", "pc", "open", "--slot", "0", "--out", str(tmp_path / "out")])


def test_a_press_the_pc_window_did_not_take_stops_the_open_with_why(tmp_path, monkeypatch):
    import pytest

    from runner import pc

    problem = pc.Problem("PcInputFailed", {}, "the game's window did not take an input")
    with pytest.raises(SystemExit, match="stop: the game's window did not take an input"):
        press_on_pc(tmp_path, monkeypatch, problem)
