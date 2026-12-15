"""The first batch of the PC Simplified Chinese layer on the PC stills (#1013, ADR 0018).

Each `pc-zh-*` still runs through the runner's bundle order for a PC run in Simplified Chinese (base, pc, pc_zh_cn;
runner/layers.py), as tests/test_pc_recognition.py does for the English PC stills with base and pc. The nodes are those of the
first batch: the title, the global popups, the navigation and the mailbox. A page hits the nodes listed for it and no other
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
NODES = ("ClientOutdated", "Connecting", "DeviceRooted", "DownloadDialog", "Downloading", "GoToMirrorEntry", "HomeGameUp",
         "HomeProgressPanel", "HomeReached", "HomeWindowTab", "Loading", "MailClaimAll", "MailEmpty", "MailOpen", "Mailbox",
         "MaintenanceNotice", "ManagerLevelUp", "NavDrive", "NavMainTabs", "NavTitle", "Notices", "PopupButton",
         "PreviousSessionExpired", "RecoverTitle", "RecoverToWindow", "RetryPopup", "SettingsMenu", "UpdateDialog",
         "UserAgreement")

# What each still reads, from the stills themselves (looked at one by one, #1011's masked set). The tab bar of the main window
# (HomeReached, NavMainTabs: the Window tab lit, the Drive tab) and the Window tab unlit (HomeWindowTab) are the redrawn
# templates; the navigation reads through GoToMirrorEntry (Or of NavDrive, NavMainTabs, NavTitle) and HomeGameUp (Or of the
# title, the tab bar and CONNECTING). A page not listed reads none of them.
HITS = {
    "pc-zh-downloading-resources": ["Downloading"],  # the download screen's text is English on this client too
    "pc-zh-downloading-update": ["Downloading"],
    "pc-zh-drive": ["GoToMirrorEntry", "HomeGameUp", "HomeWindowTab", "NavDrive"],  # the Drive page: its card, the Window tab unlit
    "pc-zh-enkephalin-boxes": ["GoToMirrorEntry", "NavMainTabs"],  # a window over the main page: the Drive tab shows
    "pc-zh-enkephalin-lunacy": ["GoToMirrorEntry", "NavMainTabs"],
    "pc-zh-enkephalin-modules": ["GoToMirrorEntry", "NavMainTabs"],
    "pc-zh-gear-menu": ["GoToMirrorEntry", "HomeGameUp", "HomeReached", "MailOpen", "NavMainTabs", "SettingsMenu"],
    "pc-zh-mail": ["MailClaimAll", "MailEmpty", "Mailbox"],  # the empty box, its Claim All dimmed (the hub tries MailEmpty first)
    "pc-zh-main": ["GoToMirrorEntry", "HomeGameUp", "HomeReached", "MailOpen", "NavMainTabs"],
    "pc-zh-notices-event": ["Notices"],
    "pc-zh-notices-system": ["Notices"],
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
def test_a_zh_page_hits_the_first_batch_nodes_listed_for_it_and_none_other(reads, page):
    assert reads[page] == HITS.get(page, [])


def test_the_listed_pages_are_all_stills_of_the_set():
    assert sorted(HITS) == [p for p in sorted(HITS) if p in PAGES] and len(PAGES) >= 27


def test_the_layer_runs_the_runners_bundle_order():
    from runner import layers

    assert [b.name for b in layers.bundles(ROOT / "assets", "pc", "zh_cn")] == list(LAYERS)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    print(json.dumps(recognize([SCREENS / f"{page}.png" for page in PAGES], NODES)))
