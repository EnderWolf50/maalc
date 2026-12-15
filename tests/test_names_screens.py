"""The names the mirror's lookups find on a page, read off a still in the PC client's Simplified Chinese (#1017).

The stills are tests/screens/pc-zh-synthetic's: an English capture with LLC's text drawn over the names (synthetic, #953 replaces them
with real captures). The pages are read by the agent's own readers through the PC client's resource layers, in a MaaFramework task
(a child process, as test_trial_screens.py: the pytest process holds MaaFramework in AgentServer mode). The English pages these stand
beside are read in test_pack_cover.py, test_rewards.py and test_trial_screens.py, unchanged.
"""

import json
import os
import subprocess
import sys
import traceback
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))  # run as a script: as pytest's pythonpath has it
sys.path.append(str(ROOT))  # runner.layers

SCREENS = ROOT / "tests" / "screens" / "pc-zh-synthetic" / "names"
PACKS = "theme-pack-cards.synthetic.png"  # ThemePackNormal.png's five cards, by their English names left to right
PACK_CARDS = ["Automated Factory", "The Outcast", "The Unloving", "Nagel und Hammer", "The Forgotten"]
EVENT = "event-options.synthetic.png"  # EventChoices.png (event 901069): its two options
EVENT_OPTIONS = ["Shake hands.", "Push the hand away."]
GIFTS = "gift-choice-cards.synthetic.png"  # GiftChoiceNoCount.png: a normal page of three gifts
GIFT_IDS = [9038, 9151, 9076]


def load(name):
    return np.asarray(Image.open(SCREENS / name).convert("RGB"))[:, :, ::-1].copy()


def child():
    """Read the pack titles and the event options through the agent's readers; print {key: read}."""
    from maa.controller import CustomController
    from maa.custom_action import CustomAction
    from maa.resource import Resource
    from maa.tasker import Tasker

    from runner import layers

    resource = Resource()  # MaaFramework itself, before anything loads the AgentServer library
    stub = types.ModuleType("maa.agent.agent_server")
    stub.AgentServer = type("AgentServer", (), {"custom_action": staticmethod(lambda name: lambda c: c),
                                                "custom_recognition": staticmethod(lambda name: lambda c: c)})
    sys.modules["maa.agent"] = types.ModuleType("maa.agent")
    sys.modules["maa.agent.agent_server"] = stub
    import event_actions
    import run_start_actions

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
                out["packs"] = run_start_actions.pack_titles(context, load(PACKS))
                out["options"] = event_actions.Event.shown(context, load(EVENT), False)
                out["gifts"] = event_actions.gift_cards(context, load(GIFTS))
            except Exception:  # MaaFramework swallows it: hand it to the test
                out["error"] = traceback.format_exc()
            return True

    for bundle in layers.bundles(ROOT / "assets", "pc", "zh_cn"):
        resource.post_bundle(bundle).wait()
    resource.register_custom_action("Probe", Probe())
    controller = Still()
    controller.post_connection().wait()
    tasker = Tasker()
    tasker.bind(resource, controller)
    tasker.post_task("Probe", {"Probe": {"action": "Custom", "custom_action": "Probe"}}).wait()
    print(json.dumps(out))


def run_child(timeout=300):
    done = subprocess.run([sys.executable, __file__], capture_output=True, text=True, timeout=timeout, cwd=ROOT,
                          env={**os.environ, "MAALC_GAME_LANGUAGE": "zh_cn", "PYTHONIOENCODING": "utf-8"}, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-2000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert "error" not in out, out["error"]
    return out


@pytest.fixture(scope="module")
def read():
    return run_child()


@pytest.fixture
def chinese(monkeypatch):
    monkeypatch.setenv("MAALC_GAME_LANGUAGE", "zh_cn")


def test_each_card_of_a_chinese_theme_pack_page_is_the_pack_its_llc_title_names(read, chinese):
    import names
    import run_start
    cards = read["packs"]
    assert len(cards) == 5
    shown = [names.pack_shown(n) for n in PACK_CARDS]
    got = [run_start.match_title(" ".join(lines), shown) for _, lines in cards]
    assert [names.pack_english(g) for g in got] == PACK_CARDS


def test_each_option_of_a_chinese_event_page_is_the_table_option_by_its_llc_text(read, chinese):
    import names
    import rewards
    event = next(e for e in names.event_table() if e["id"] == 901069)
    options = [text for text, _ in read["options"]]
    assert len(options) == 2
    entries = [rewards._entry(t, event["options"]) for t in options]
    assert [e["text"] for e in entries] == [o["text"] for o in event["options"]]  # LLC's text: "和它握手。", "推开手。"
    english = next(e for e in json.loads((ROOT / "assets/resource/base/data/event_table.json").read_text(encoding="utf-8"))["events"]
                   if e["id"] == 901069)
    assert [o["text"] for o in english["options"]] == EVENT_OPTIONS
    assert [entries[i]["kind"] for i in range(2)] == [o["kind"] for o in english["options"]]


def test_each_card_of_a_chinese_gift_page_is_the_gift_by_its_llc_name_and_its_owned_mark_reads(read, chinese):
    import actions
    import rewards
    actions.reload_gifts()
    try:
        _, lines, _ = read["gifts"]
        assert [rewards.card_gift(card, actions.GIFT_IDS) for card in lines] == GIFT_IDS
        assert [any(rewards.compact(t) == rewards.compact("已拥有") for _, t in card) for card in lines] == [False, True, False]
    finally:
        os.environ.pop("MAALC_GAME_LANGUAGE", None)
        actions.reload_gifts()


def test_the_covers_name_the_cards_of_a_chinese_pack_page_by_the_same_signature(chinese):
    # #1017's signature decision: the picture and the title band, as in English. The Chinese titles drawn over ThemePackNormal.png
    # leave every card named right (correlation 0.87-0.98, leads 0.10-0.30; the picture band alone loses The Outcast to
    # The Dream Ending: lead 0.095 < MIN_LEAD, which is why the title band stays). Synthetic: #953 measures real LLC cards.
    import pack_cover
    page = load(PACKS)
    n = len(PACK_CARDS)
    allowed = set(PACK_CARDS) | {"The Dream Ending"}
    found = [pack_cover.read_cover(page, 640 + (i - (n - 1) / 2) * pack_cover.PITCH, allowed) for i in range(n)]
    assert [f and f[0] for f in found] == PACK_CARDS
    assert min(f[1] for f in found) > 0.8


if __name__ == "__main__":
    child()
