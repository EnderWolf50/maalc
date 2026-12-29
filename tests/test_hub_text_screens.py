"""HubText's pass on real captures (#157): every screen whose own OCR reads it is picked.

Shrunk to the det model's 960 px, the one pass over a hub's 1210 px of rois read the Formation popup's button as
"✓Confirm" and no SKIP on an event's choices, and left both screens out. The pass runs in a real MaaFramework task
(resource bundle loaded, a still controller); the pytest process holds MaaFramework in AgentServer mode, so the task
runs in a child process: this file run as a script, as test_map_cost.py does.
"""

import json
import subprocess
import sys
import traceback
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))  # run as a script: as pytest's pythonpath has it

SCREENS = ROOT / "tests" / "screens"
# (hub text node, capture) -> a screen its pass must pick
PICKS = {("HubText", "FormationNoSinners.png"): "PopupButton", ("HomeText", "FormationNoSinners.png"): "PopupButton",
         ("ExpText", "FormationNoSinners.png"): "PopupButton", ("ExpText", "EventChoicesLitTop.png"): "Event",
         ("ExpText", "EventChoicesLitBottom.png"): "Event", ("ExpText", "EventChoicesScrolledBack.png"): "Event",
         # #456: MirrorHub handed ID Skill Search's select mode (Leave reads Return there) comes to Shop by its title, whose
         # to_main leaves by Return; the plain shop still by Leave.
         ("HubText", "ShopIdSkillSearchSelect.png"): "Shop", ("HubText", "Shop.png"): "Shop",
         # #85: the expired-run dialog, titled Notifs like the notices, comes to its own node
         ("HubText", "PreviousSessionExpired.png"): "PreviousSessionExpired",
         # #851: the Adversity page of floors 11-15 (synthetic until #855), by its title
         ("HubText", "AdversityPage.synthetic.png"): "AdversityPage",
         # #850: the Hidden Battle window (synthetic, the game's text) over the floor-5 map
         ("HubText", "HiddenBattleOverMap.synthetic.png"): "HiddenBattle",
         # #85: "Manager Level Increased!" over a results page (live 2026-12-14, EXP Luxcavation): its Confirm sits lower than
         # PopupButton's roi, and the results page's own Confirm shows behind it
         ("ExpText", "ManagerLevelUp.png"): "ManagerLevelUp", ("HomeText", "ManagerLevelUp.png"): "ManagerLevelUp",
         ("HubText", "ManagerLevelUp.png"): "ManagerLevelUp",
         # #1023: the attendance event over the main window, once a day after the reset: every hub's server popups
         ("HomeText", "AttendanceCheck.png"): "AttendanceCheck", ("ExpText", "AttendanceCheck.png"): "AttendanceCheck",
         ("HubText", "AttendanceCheck.png"): "AttendanceCheck", ("MailText", "AttendanceCheck.png"): "AttendanceCheck"}
# (hub text node, capture) -> a node whose recognition box (the part of the screen it acts on) is read too
BOXES = {("HubText", "PreviousSessionExpired.png"): "PreviousSessionExpired",
         ("HubText", "HiddenBattleOverMap.synthetic.png"): "HiddenBattle",
         ("ExpText", "ManagerLevelUp.png"): "ManagerLevelUp",
         ("HomeText", "AttendanceCheck.png"): "AttendanceCheck"}


def child():
    """Print {"<hub> <capture>": [picked], "<hub> <capture> own": [entries whose own OCR hits]}."""
    from maa.controller import CustomController
    from maa.custom_action import CustomAction
    from maa.resource import Resource
    from maa.tasker import Tasker

    import hub_text as ht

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
                for hub, capture in PICKS:
                    image = np.asarray(Image.open(SCREENS / capture).convert("RGB"))[:, :, ::-1].copy()
                    nodes, rois = ht.screens(context, hub)
                    out[f"{hub} {capture}"] = ht.pick(nodes, ht.ocr_pass(context, image, rois))
                    out[f"{hub} {capture} own"] = [n for n, _, specs in nodes
                                                   if specs is not None and context.run_recognition(n, image).hit]
                    if (hub, capture) in BOXES:
                        detail = context.run_recognition(BOXES[hub, capture], image)
                        out[f"{hub} {capture} box"] = list(detail.box) if detail and detail.hit else None
            except Exception:  # MaaFramework swallows it: hand it to the test
                out["error"] = traceback.format_exc()
            return True

    resource = Resource()
    resource.post_bundle(ROOT / "assets" / "resource" / "base").wait()
    resource.register_custom_action("Probe", Probe())
    controller = Still()
    controller.post_connection().wait()
    tasker = Tasker()
    tasker.bind(resource, controller)
    tasker.post_task("Probe", {"Probe": {"action": "Custom", "custom_action": "Probe"}}).wait()
    print(json.dumps(out))


@pytest.fixture(scope="module")
def picked():
    done = subprocess.run([sys.executable, __file__], capture_output=True, text=True, timeout=300, cwd=ROOT)
    assert done.returncode == 0, done.stderr[-2000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert "error" not in out, out["error"]
    return out


@pytest.mark.parametrize(("hub", "capture"), list(PICKS))
def test_the_pass_picks_every_screen_its_own_ocr_reads(picked, hub, capture):
    own = picked[f"{hub} {capture} own"]
    assert PICKS[hub, capture] in own  # the screen is up: its own OCR reads it
    assert set(own) <= set(picked[f"{hub} {capture}"])


def test_the_expired_run_dialog_is_answered_by_its_own_node_before_the_notices(picked):
    """Both read the dialog (its title is Notifs); the first picked entry is the one MirrorHub acts on."""
    pick = picked["HubText PreviousSessionExpired.png"]
    own = picked["HubText PreviousSessionExpired.png own"]
    assert "Notices" in own and "PreviousSessionExpired" in own
    assert pick.index("PreviousSessionExpired") < pick.index("Notices")
    assert "PopupButton" not in pick[:pick.index("PreviousSessionExpired")]


def test_the_expired_run_dialog_is_tapped_on_confirm_not_cancel(picked):
    """The node's box is Confirm's word and its centre the tap (TapUntil without a target); Cancel is left of it."""
    confirm, cancel = (662, 477, 208, 38), (410, 477, 208, 38)  # the two buttons' frames on the capture
    tapped_on(picked["HubText PreviousSessionExpired.png box"], confirm, cancel)


def tapped_on(box, hit, miss):
    """The centre of box, the tap, lies in the frame hit and left or right of the frame miss."""
    x, y, w, h = box
    tap = (x + w // 2, y + h // 2)
    assert hit[0] <= tap[0] < hit[0] + hit[2] and hit[1] <= tap[1] < hit[1] + hit[3], (tap, box)
    assert not (miss[0] <= tap[0] < miss[0] + miss[2])


def test_the_hidden_battle_window_is_answered_before_the_map_and_tapped_on_skip(picked):
    """#850: the first entry picked (the map is in the tail, after every entry); DismissShot taps the node's box, Skip's
    word; Enter is right of it."""
    assert picked["HubText HiddenBattleOverMap.synthetic.png"][0] == "HiddenBattle"
    skip, enter = (459, 456, 161, 35), (641, 456, 160, 35)  # the two buttons' frames on the fixture
    tapped_on(picked["HubText HiddenBattleOverMap.synthetic.png box"], skip, enter)


def test_the_manager_level_up_popup_is_tapped_on_its_own_confirm_not_the_results_pages(picked):
    """#85: the first entry picked in the Luxcavation, the home and the mirror hubs; the tap is the popup's parchment Confirm
    at the middle, not the results page's dark Confirm at the bottom right."""
    for hub in ("ExpText", "HomeText", "HubText"):
        assert picked[f"{hub} ManagerLevelUp.png"][0] == "ManagerLevelUp"
    popup, results = (483, 524, 315, 36), (1047, 540, 160, 60)  # the two buttons' frames on the capture
    tapped_on(picked["ExpText ManagerLevelUp.png box"], popup, results)



def test_the_attendance_popup_is_closed_by_its_x_and_never_by_catch_up(picked):
    """#1023: the first entry picked in every hub that reads the server's popups (the daily tasks' and the mirror's); the
    tap is the X at the top right. Attendance Catch-up, at the bottom, spends 130 Paid Lunacy: the tap lies outside it on
    both axes, and so does the whole box the node acts on."""
    for hub in ("HomeText", "ExpText", "HubText", "MailText"):
        assert picked[f"{hub} AttendanceCheck.png"][0] == "AttendanceCheck"
    close, catch_up = (1128, 136, 60, 58), (660, 562, 146, 42)  # the X's circle and the Catch-up button on the capture
    box = picked["HomeText AttendanceCheck.png box"]
    tapped_on(box, close, catch_up)
    x, y, w, h = box
    cx, cy, cw, ch = catch_up
    assert x + w <= cx or cx + cw <= x or y + h <= cy or cy + ch <= y, (box, catch_up)


if __name__ == "__main__":
    child()
