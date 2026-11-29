"""Run PC recognitions on stills with the runner's bundle order (#945).

The maa-tools CI config uses the Project Interface's base resource. This test exercises the PC layer without
adding a resource choice to that interface.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCREENS = ROOT / "tests" / "screens"
TITLE_NODES = ("NavTitle", "GoToMirrorEntry", "RecoverTitle", "HomeGameUp")
PC_TITLE = "pc-title.png"
PC_TITLE_FADED = "pc-title-prompt-faded.png"
PC_GEAR_MENU = "pc-gear-menu.png"
PC_BATTLE_PASS = "pc-battle-pass.png"
PC_PASS_MISSIONS = "pc-pass-missions.png"
PC_SCREENS = (PC_TITLE, PC_TITLE_FADED, PC_GEAR_MENU, PC_BATTLE_PASS, PC_PASS_MISSIONS)
AGREEMENT_SCREENS = ("UserAgreement.png", "UserAgreementTicked.png")
NODES = (*TITLE_NODES, "SettingsMenu", "PassMissionsTab", "UserAgreement")


def recognize(paths, nodes):
    # Run in a child process, as in test_pc_resource.py: pytest holds MaaFramework in AgentServer mode.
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

    still = image(SCREENS / PC_TITLE)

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
                results[path.name] = {}
                for node in nodes:
                    detail = context.run_recognition(node, shot)
                    assert detail is not None, (path.name, node)
                    results[path.name][node] = {
                        "box": list(detail.box) if detail.hit else None,
                        "score": max((r.score for r in detail.all_results if hasattr(r, "score")), default=None),
                    }
            return True

    resource = Resource()
    for bundle in layers.bundles(ROOT / "assets", "pc"):
        assert resource.post_bundle(str(bundle)).wait().succeeded, bundle
    assert resource.register_custom_action("Probe", Probe())
    controller = Still()
    assert controller.post_connection().wait().succeeded
    tasker = Tasker()
    tasker.bind(resource, controller)
    assert tasker.post_task("Probe", {"Probe": {"action": "Custom", "custom_action": "Probe"}}).wait().succeeded
    return results


@pytest.fixture(scope="module")
def results():
    done = subprocess.run([sys.executable, __file__], cwd=ROOT, capture_output=True, text=True, timeout=90)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_the_pc_title_reads_for_entry_and_recovery(results):
    for shot in (PC_TITLE, PC_TITLE_FADED):
        assert all(results[shot][node]["box"] for node in TITLE_NODES), shot


def test_the_pc_gear_menu_reads_and_targets_return(results):
    box = results[PC_GEAR_MENU]["SettingsMenu"]["box"]
    assert box is not None
    x, y, width, height = box
    assert 491 <= x < x + width <= 789 and 398 <= y < y + height <= 439


def test_the_pc_pass_missions_tab_reads_only_when_unlit(results):
    unlit = results[PC_BATTLE_PASS]["PassMissionsTab"]
    lit = results[PC_PASS_MISSIONS]["PassMissionsTab"]
    assert unlit["box"] is not None and lit["box"] is None
    assert unlit["score"] - lit["score"] >= 0.10


def test_user_agreement_only_reads_the_dialog_captures_with_the_pc_resource(results):
    # The PC title artwork looks ticked to the brightness check in test_title_dialogs. AcceptTerms only runs on a dialog.
    assert {shot for shot in results if results[shot]["UserAgreement"]["box"]} == set(AGREEMENT_SCREENS)


@pytest.mark.parametrize(("node", "hits"), [
    ("NavTitle", {PC_TITLE, PC_TITLE_FADED}),
    ("SettingsMenu", {PC_GEAR_MENU}),
    ("PassMissionsTab", {PC_BATTLE_PASS}),
])
def test_each_override_hits_only_its_pc_pages(results, node, hits):
    assert {shot for shot in PC_SCREENS if results[shot][node]["box"]} == hits


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    paths = [SCREENS / name for name in (*PC_SCREENS, *AGREEMENT_SCREENS)]
    print(json.dumps(recognize(paths, NODES)))
