"""A boss gift card read off the boss captures in tests/screens (#381): its Enemy Level Up badge, its trial's name and
effect line through event_actions.trial_card, its gift's tier through event_actions.gift_tier. The Select button of a gift page
read off its capture: its count, or none on a page that takes one card (#494).

trial_card runs inside a real MaaFramework task (resource bundle loaded, a still controller), so the OCR is the agent's
on the device. The pytest process holds MaaFramework in AgentServer mode, so the task runs in a child process: this file
run as a script, as test_map_cost.py does.
"""

import json
import os
import subprocess
import sys
import traceback
import types
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))  # run as a script: as pytest's pythonpath has it
sys.path.append(str(ROOT))  # runner.layers

SCREENS = ROOT / "tests" / "screens"
# capture -> (its pool: the floor whose boss was cleared, [(card centre x: the Acquire tab's right edge - 114, Enemy Level
# Up N, trial, the gift's tier in the gift data)]), labelled by eye
CARDS = {
    "BossGiftTrials.png": (2, [(374, 1, "Growth II", 1), (638, 2, "Resilient II", 2), (904, 1, "Offense Level Up II", 1)]),
    "BossGiftTrialsHard.png": (1, [(242, 1, "Defense Level Up", 2), (506, 1, "Defense Skill Up", 1),
                                   (771, 2, "Take Less Damage", 1), (1035, 2, "Growth I", 2)]),
    # live 2026-10-28: Resilient V's and its neighbours' effect lines wrap to a second line
    "BossGiftTrialsFloor3.png": (3, [(375, 2, "Resilient V", 1), (638, 1, "Final Power Boost", 2), (904, 1, "Keen III", 2)]),
}
# The floor-4 capture from #985 and a fight's gift page, whose numeral sits 8 px lower than a boss page's.
FLOOR_4 = "BossGiftTrialsFloor4.png"
TIERS = {"GiftChoice.png": [(639, 2)], FLOOR_4: [(375, 1), (639, 3), (903, 1)]}
# every gift page capture PickGift runs on -> the Select n/m its button shows, None for "Select" alone
COUNTS = {"BossGiftTrials.png": (0, 1), "BossGiftTrialsHard.png": (0, 2), "BossGiftTrialsFloor3.png": (0, 1),
          "GiftRefuseDialog.png": (0, 1), "GiftChoice.png": None, "GiftChoiceNoCount.png": None}


def load(name):
    return np.asarray(Image.open(SCREENS / name).convert("RGB"))[:, :, ::-1].copy()


# The same page with LLC's Simplified text drawn over it (tests/screens/pc-zh-synthetic): the cards read through the PC client's
# resource layers with the game language zh_cn (#1017). Synthetic: #953 replaces it with a real capture.
ZH = "pc-zh-synthetic/names/boss-gift-trials.synthetic.png"
ZH_CARDS = {ZH: CARDS["BossGiftTrials.png"]}


def child():
    """Read every labelled card through event_actions.trial_card in a MaaFramework task; print {capture x: [N, name, line]}.
    Run as `test_trial_screens.py zh`: the PC client's Simplified Chinese layers, and the stills of ZH_CARDS."""
    from runner import layers

    chinese = sys.argv[1:] == ["zh"]
    from maa.controller import CustomController
    from maa.custom_action import CustomAction
    from maa.resource import Resource
    from maa.tasker import Tasker

    resource = Resource()  # MaaFramework itself, before anything loads the AgentServer library
    stub = types.ModuleType("maa.agent.agent_server")
    stub.AgentServer = type("AgentServer", (), {"custom_action": staticmethod(lambda name: lambda c: c),
                                                "custom_recognition": staticmethod(lambda name: lambda c: c)})
    sys.modules["maa.agent"] = types.ModuleType("maa.agent")
    sys.modules["maa.agent.agent_server"] = stub
    import actions
    import event_actions

    class Still(CustomController):
        def connect(self):
            return True

        def request_uuid(self):
            return "test"

        def screencap(self):
            return np.zeros((720, 1280, 3), np.uint8)

        def __getattr__(self, name):  # nothing moves
            return lambda *args: True

    out = {}

    class Probe(CustomAction):
        def run(self, context, argv):
            try:
                for name, (_, cards) in (ZH_CARDS if chinese else CARDS).items():
                    image = load(name)
                    for x, *_ in cards:
                        out[f"{name} {x}"] = list(event_actions.trial_card(context, image, x))
                    if chinese:
                        out[f"{name} cards"] = event_actions.gift_cards(context, image)
                for name in () if chinese else COUNTS:
                    out[f"{name} count"] = actions.text(context, load(name), event_actions.GIFT_COUNT)
                    out[f"{name} cards"] = event_actions.gift_cards(context, load(name))
                if not chinese:
                    out[f"{FLOOR_4} log"] = pick_floor_4(context, actions, event_actions)
            except Exception:  # MaaFramework swallows it: hand it to the test
                out["error"] = traceback.format_exc()
            return True

    for bundle in layers.bundles(ROOT / "assets", "pc", "zh_cn") if chinese else [ROOT / "assets" / "resource" / "base"]:
        resource.post_bundle(bundle).wait()
    resource.register_custom_action("Probe", Probe())
    controller = Still()
    controller.post_connection().wait()
    tasker = Tasker()
    tasker.bind(resource, controller)
    tasker.post_task("Probe", {"Probe": {"action": "Custom", "custom_action": "Probe"}}).wait()
    print(json.dumps(out))


def pick_floor_4(context, actions, event_actions):
    """Run the action on the issue's capture, simulating the game's response to taps."""
    image = load(FLOOR_4)
    logs, taps = [], []

    def tap(context, x, y, wait):
        taps.append((x, y))

    def text(context, image, roi):
        if roi == event_actions.GIFT_COUNT and taps:
            return "Select 1/1"
        if roi == event_actions.REFUSE_GIFT and event_actions.GIFT_SELECT in taps:
            return ""
        return actions.text(context, image, roi)

    actions.RUN.update(settings={"trial_risk_overrides": []}, team={"keyword": "Sinking"})
    # The attached frame reads I/III/I here. Replay the numeral reads reported in #985 with the real OCR of its names.
    with patch.object(event_actions, "gift_tier", side_effect=[None, 2, 1]), patch.multiple(
                        event_actions, screen=lambda context: image, page_guard=lambda context, page: image,
                        until=lambda context, test, **kwargs: image if test(image) else None,
                        text=text, tap=tap, log=logs.append):
        assert event_actions.PickGift().run(context, None)
    return logs[0]


def run_child(*args, env=None, timeout=300):
    done = subprocess.run([sys.executable, __file__, *args], capture_output=True, text=True, timeout=timeout, cwd=ROOT,
                          env={**os.environ, **(env or {})})
    assert done.returncode == 0, done.stderr[-2000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert "error" not in out, out["error"]
    return out


@pytest.fixture(scope="module")
def read():
    return run_child()


@pytest.fixture(scope="module")
def read_zh():
    return run_child("zh", env={"MAALC_GAME_LANGUAGE": "zh_cn"})


CASES = [(name, pool, x, level, trial) for name, (pool, cards) in CARDS.items() for x, level, trial, _ in cards]


@pytest.mark.parametrize(("name", "pool", "x", "level", "trial"), [pytest.param(*c, id=f"{c[0]}-{c[2]}") for c in CASES])
def test_a_boss_card_reads_its_badge_and_its_trial_by_the_effect_line(read, name, pool, x, level, trial):
    import rewards
    table = yaml.safe_load((ROOT / "assets/resource/base/data/trials.yaml").read_text(encoding="utf-8"))
    got_level, got_name, line = read[f"{name} {x}"]
    assert got_level == level
    assert rewards.read_trial(got_name, line, rewards.trials_of(table, pool)) == (trial, "effects")
    assert rewards.read_trial(got_name, "", rewards.trials_of(table, pool)) == (trial, "name")  # the name alone too


@pytest.mark.parametrize(("name", "x", "tier"), [(n, x, t) for n, (_, cards) in CARDS.items() for x, _, _, t in cards]
                         + [(n, x, t) for n, cards in TIERS.items() for x, t in cards])
def test_the_tier_numeral_over_a_gift_card_reads_as_the_gift_data_s_tier(name, x, tier):
    # Four boss pages and one fight page, 14 cards of tiers I-III.
    import event_actions
    assert event_actions.gift_tier(load(name), x) == tier


# capture -> the gift id of each card, left to right, by its name on the capture (labelled by eye)
GIFTS = {"BossGiftTrialsHard.png": [9054, 9013, 9089, 9001], "BossGiftTrials.png": [9064, 9707, 9003],
         "BossGiftTrialsFloor3.png": [9003, 9047, 9066], "GiftChoice.png": [9007],
         "GiftChoiceNoCount.png": [9038, 9151, 9076]}


@pytest.mark.parametrize(("name", "ids"), GIFTS.items())
def test_every_card_of_a_gift_page_is_the_gift_its_title_line_names(read, name, ids):
    # #418: the title line against every gift's name (a boss page, a lone card, a normal page of three)
    import actions
    import rewards
    _, lines, _ = read[f"{name} cards"]
    assert [rewards.card_gift(card, actions.GIFT_IDS) for card in lines] == ids


@pytest.mark.parametrize(("name", "count"), COUNTS.items())
def test_the_select_button_reads_its_count_or_none(read, name, count):
    from gift_search import select_count
    assert select_count(read[f"{name} count"]) == count


def test_a_page_whose_select_shows_no_count_has_its_best_card_tapped_alone(read):
    import rewards
    taps = []
    rewards.pick_gifts([0, 2, 1], lambda: read["GiftChoiceNoCount.png count"], taps.append)
    assert taps == [0]


def test_boss_gift_choice_uses_the_tiers_of_the_gifts_named_on_the_capture(read):
    log = read[f"{FLOOR_4} log"]
    assert "Tomorrow's Fortune/other gift 2 tier I trial" in log
    assert "Grand Welcome/other gift 3 tier III trial" in log
    assert "Pendant of Nostalgia/owned gift 0 tier I trial" in log


@pytest.mark.parametrize(("name", "pool", "x", "level", "trial"), [(ZH, pool, x, level, trial) for pool, cards in ZH_CARDS.values() for x, level, trial, _ in cards])
def test_a_chinese_boss_card_reads_its_badge_and_its_trial_by_llc_s_effect_line_and_name(read_zh, name, pool, x, level, trial, monkeypatch):
    # #1017: the same three cards with LLC's text; the trial is told from the pool in English whatever the card shows
    import names
    import rewards
    monkeypatch.setenv("MAALC_GAME_LANGUAGE", "zh_cn")
    table = yaml.safe_load((ROOT / "assets/resource/base/data/trials.yaml").read_text(encoding="utf-8"))
    pool_trials = rewards.trials_of(table, pool)
    shown = names.trials_shown(pool_trials)
    by_shown = {shown[n]: t for n, t in pool_trials.items()}
    got_level, got_name, line = read_zh[f"{name} {x}"]
    assert got_level == level
    assert rewards.read_trial(got_name, line, by_shown) == (shown[trial], "effects")
    # The name alone: the synthetic numerals read as "ⅡI" and "Iı" (a measured risk for #953); a numeral slip is never another trial
    assert rewards.read_trial(got_name, "", by_shown)[0] in (shown[trial], None)


def test_every_card_of_a_chinese_gift_page_is_the_gift_its_chinese_title_line_names(read_zh, monkeypatch):
    # #1017: the title line against every gift's name, as LLC prints them
    import actions
    import rewards
    monkeypatch.setenv("MAALC_GAME_LANGUAGE", "zh_cn")
    actions.reload_gifts()
    try:
        _, lines, trials = read_zh[f"{ZH} cards"]
        assert [rewards.card_gift(card, actions.GIFT_IDS) for card in lines] == GIFTS["BossGiftTrials.png"]
        assert trials
    finally:
        monkeypatch.delenv("MAALC_GAME_LANGUAGE")
        actions.reload_gifts()


if __name__ == "__main__":
    child()
