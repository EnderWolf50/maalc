"""The first batch and the daily tasks of the PC Simplified Chinese layer on the PC stills (#1013, #1015, ADR 0018).

Each `pc-zh-*` still runs through the runner's bundle order for a PC run in Simplified Chinese (base, pc, pc_zh_cn;
runner/layers.py), as tests/test_pc_recognition.py does for the English PC stills with base and pc. The nodes are those of the
first batch (the title, the global popups, the navigation and the mailbox) and the daily tasks' (the enkephalin window, the
luxcavation, the pass missions) and the battle's turn screen (#952). A page hits the nodes listed for it and no other
of them. The English set (test_pc_recognition.py) and the emulator tests are not changed by it.

Run in a child process, as test_pc_recognition.py: pytest holds MaaFramework in AgentServer mode.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCREENS = ROOT / "tests" / "screens"
LAYERS = ("base", "pc", "pc_zh_cn")

# The first batch: each node of tools/pc_zh_table.yaml, the four templates the layer redraws, and the recognitions that read them.
FIRST_NODES = ("ClientOutdated", "Connecting", "DeviceRooted", "DownloadDialog", "Downloading", "GoToMirrorEntry", "HomeGameUp",
         "HomeProgressPanel", "HomeReached", "HomeWindowTab", "Loading", "MailClaimAll", "MailEmpty", "MailOpen", "Mailbox",
         "MaintenanceNotice", "ManagerLevelUp", "NavDrive", "NavMainTabs", "NavTitle", "Notices", "PopupButton",
         "PreviousSessionExpired", "RecoverTitle", "RecoverToWindow", "RetryPopup", "SettingsMenu", "UpdateDialog",
         "UserAgreement")
# The daily tasks (#1015): the OCR nodes the table covers and the templates the layer redraws (EnkephalinWindow, LuxPanel,
# LuxConsecLabel, LuxExpEnterButton as LuxExpEnter's template, LuxThreadEnterButton, LuxLevelSelect and the Level Select's Enter
# row (LuxThreadLevel), PassDailyLit, PassWeeklyLit, PassSeasonalLit, PassMissionsTab), read through their nodes.
DAILY_NODES = ("AssemblePrompt", "AssembleTooMany", "ChargePrompt", "EnkephalinWindow", "LuxConsecLabel", "LuxExpEnter",
               "LuxLost", "LuxPanel", "LuxResult", "LuxTeamSelect", "LuxThreadEnter", "LuxThreadLevel", "LuxWon", "PassBanner",
               "PassDailyLit", "PassExpRow", "PassMissionsTab", "PassSeasonalLit", "PassWeeklyLit")
# The battle's turn screen (#952): the Win Rate label of a turn waiting for input, redrawn (胜率) as a template.
BATTLE_NODES = ("BattleTurn",)
NODES = FIRST_NODES + DAILY_NODES + BATTLE_NODES

# What each still reads, from the stills themselves (looked at one by one, #1011's masked set). The tab bar of the main window
# (HomeReached, NavMainTabs: the Window tab lit, the Drive tab) and the Window tab unlit (HomeWindowTab) are the redrawn
# templates; the navigation reads through GoToMirrorEntry (Or of NavDrive, NavMainTabs, NavTitle) and HomeGameUp (Or of the
# title, the tab bar and CONNECTING). A page not listed reads none of them.
HITS = {
    "pc-zh-downloading-resources": ["Downloading"],  # the download screen's text is English on this client too
    "pc-zh-downloading-update": ["Downloading"],
    "pc-zh-drive": ["GoToMirrorEntry", "HomeGameUp", "HomeWindowTab", "NavDrive"],  # the Drive page: its card, the Window tab unlit
    "pc-zh-battle-pass": ["PassMissionsTab"],  # the pass page's Pass Missions tab, not the one lit
    # the Charge Enkephalin window over the main page (its title is the redrawn EnkephalinWindow; the Drive tab shows): the
    # boxes and Lunacy tabs ask "Recharge N Enkephalin?", the modules tab "Assemble Enkephalin Modules?"
    "pc-zh-enkephalin-boxes": ["ChargePrompt", "EnkephalinWindow", "GoToMirrorEntry", "NavMainTabs"],
    "pc-zh-enkephalin-lunacy": ["ChargePrompt", "EnkephalinWindow", "GoToMirrorEntry", "NavMainTabs"],
    "pc-zh-enkephalin-modules": ["AssemblePrompt", "EnkephalinWindow", "GoToMirrorEntry", "NavMainTabs"],
    "pc-zh-gear-menu": ["GoToMirrorEntry", "HomeGameUp", "HomeReached", "MailOpen", "NavMainTabs", "PassBanner", "SettingsMenu"],
    "pc-zh-lux-battle-turn": ["BattleTurn"],  # the EXP battle waiting for input at turn 1 (#952's live run): 胜率
    "pc-zh-lux-battle-turn-lit": ["BattleTurn"],  # 胜率 pressed, lit (#1033, a recording's frame)
    "pc-zh-lux-battle-turn-start": ["BattleTurn"],  # the START plaque over the label's corner (#1033): only the pressed template hits
    # Luxcavation: the panel title, the Consecutive Battle label of the cards that have one, the Enter of the lit tab
    "pc-zh-lux-exp": ["LuxConsecLabel", "LuxExpEnter", "LuxPanel"],
    "pc-zh-lux-thread": ["LuxConsecLabel", "LuxPanel", "LuxThreadEnter"],
    "pc-zh-mail": ["MailClaimAll", "MailEmpty", "Mailbox"],  # the empty box, its Claim All dimmed (the hub tries MailEmpty first)
    "pc-zh-main": ["GoToMirrorEntry", "HomeGameUp", "HomeReached", "MailOpen", "NavMainTabs", "PassBanner"],  # the pass banner reads SEASON 8
    "pc-zh-notices-event": ["Notices"],
    "pc-zh-notices-system": ["Notices"],
    # the pass missions page: the lit tab of the side bar and the row "Clear EXP Luxcavation N time(s)" (the thread row is no hit)
    "pc-zh-pass-missions-daily": ["PassDailyLit", "PassExpRow"],
    "pc-zh-lux-team-select": ["LuxTeamSelect"],  # the formation page: 编队 and 开始战斗
    "pc-zh-lux-thread-levels": ["LuxConsecLabel", "LuxPanel", "LuxThreadLevel"],  # the Level Select over the thread page (the panel title shows dimmed)
    "pc-zh-pass-missions-seasonal": ["PassExpRow", "PassSeasonalLit"],
    "pc-zh-pass-missions-weekly": ["PassExpRow", "PassWeeklyLit"],
    "pc-zh-sinners-teams": ["GoToMirrorEntry", "HomeGameUp", "HomeWindowTab", "NavMainTabs"],
    "pc-zh-title": ["GoToMirrorEntry", "HomeGameUp", "NavTitle", "RecoverTitle"],
    "pc-zh-title-connecting": ["Connecting", "GoToMirrorEntry", "HomeGameUp", "NavTitle", "RecoverTitle"],
    "pc-zh-title-download": ["DownloadDialog", "GoToMirrorEntry", "HomeGameUp", "NavTitle", "RecoverTitle"],
}
PAGES = sorted(p.stem for p in SCREENS.glob("pc-zh-*.png"))


def recognize(paths, nodes):
    import numpy as np
    from maa.controller import CustomController
    from maa.custom_action import CustomAction
    from maa.resource import Resource
    from maa.tasker import Tasker
    from PIL import Image

    from runner import layers

    def image(path):
        with Image.open(path) as png:
            return np.asarray(png.convert("RGB"))[:, :, ::-1].copy()

    still = image(paths[0])

    class Still(CustomController):
        def connect(self):
            return True

        def request_uuid(self):
            return "test"

        def screencap(self):
            return still

    results = {}

    class Probe(CustomAction):
        def run(self, context, argv):
            for path in paths:
                shot = image(path)
                results[path.stem] = sorted(node for node in nodes if getattr(context.run_recognition(node, shot), "hit", False))
            return True

    resource = Resource()
    for bundle in layers.bundles(ROOT / "assets", "pc", "zh_cn"):
        assert resource.post_bundle(str(bundle)).wait().succeeded, bundle
    assert resource.register_custom_action("Probe", Probe())
    controller = Still()
    assert controller.post_connection().wait().succeeded
    tasker = Tasker()
    tasker.bind(resource, controller)
    assert tasker.post_task("Probe", {"Probe": {"action": "Custom", "custom_action": "Probe"}}).wait().succeeded
    return results


@pytest.fixture(scope="module")
def reads():
    done = subprocess.run([sys.executable, __file__], cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("page", PAGES)
def test_a_zh_page_hits_the_layer_nodes_listed_for_it_and_none_other(reads, page):
    assert reads[page] == HITS.get(page, [])


def test_the_listed_pages_are_all_stills_of_the_set():
    assert sorted(HITS) == [p for p in sorted(HITS) if p in PAGES] and len(PAGES) >= 30


def test_the_layer_runs_the_runners_bundle_order():
    from runner import layers

    assert [b.name for b in layers.bundles(ROOT / "assets", "pc", "zh_cn")] == list(LAYERS)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    print(json.dumps(recognize([SCREENS / f"{page}.png" for page in PAGES], NODES)))
