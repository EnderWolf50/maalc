"""The battle's turn controls on the PC zh-CN client, through battle_actions on real stills (#1033).

The stills are turn 1 of #952's EXP battle: the label 胜率 at rest, lit after its tap, and with the START plaque swung over
its corner while the turn still waits. The lit and the plaque still are frames of a recording (video-compressed); the
template they check, Battle/BattleTurnPressed.png of the zh layer, is cut from turn 2. Run in a child process: pytest holds
MaaFramework in AgentServer mode.
"""

import sys

import pytest
from daily_child import ROOT, probe_child, run_child, screen

REST, LIT, PLAQUE = "pc-zh-lux-battle-turn.png", "pc-zh-lux-battle-turn-lit.png", "pc-zh-lux-battle-turn-start.png"
PLAYING = "BattlePause.png"  # an emulator still of a turn playing out: the pause button has no text and one template
LABEL = [946, 531]  # the label's top-left with 6 slots, where the agent counts the slots and the taps from


def child():
    sys.path.insert(0, str(ROOT))
    from runner import layers

    def body(context, actions, out):
        import battle_actions

        for png in (REST, LIT, PLAQUE, PLAYING):
            image = screen(png)
            label = actions.seen(context, image, "BattleTurn")
            out[png] = {"started": battle_actions.turn_started(context, image), "pressed": battle_actions.win_rate_on(context, image, *LABEL),
                        "label": label and list(label.box)[:2]}

    probe_child(body, layers=layers.bundles(ROOT / "assets", "pc", "zh_cn")[1:])  # base is loaded already


@pytest.fixture(scope="module")
def read():
    return run_child(__file__)


@pytest.mark.parametrize("png, started", [(REST, False), (LIT, False), (PLAQUE, False), (PLAYING, True)])
def test_a_turn_waiting_for_start_does_not_read_as_started(read, png, started):
    assert read[png]["started"] is started


@pytest.mark.parametrize("png, pressed", [(REST, False), (LIT, True), (PLAQUE, True), (PLAYING, False)])
def test_win_rate_reads_pressed_only_once_it_is_lit(read, png, pressed):
    assert read[png]["pressed"] is pressed


@pytest.mark.parametrize("png", [REST, LIT, PLAQUE])
def test_the_label_is_found_at_its_own_corner_whichever_template_hits(read, png):
    assert read[png]["label"] == LABEL


if __name__ == "__main__":
    child()
