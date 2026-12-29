"""What the files that read the PC Simplified Chinese layer's mirror dungeon nodes on stills share (#1016, ADR 0018): the
stills, what each must hit, and the child process that reads a part of them.

Each still runs through the runner's bundle order for a PC run in Simplified Chinese (base, pc, pc_zh_cn; runner/layers.py), as
tests/test_pc_zh_recognition.py does for the first batch. A still hits the nodes listed for it and no other of the mirror's.

About 100 stills read by 45 nodes (an OCR read each, 45 ms) take 190 s of one child. The stills are read in PARTS children, one
per tests/test_pc_zh_mirror_reads_<n>.py: CI splits the files over its shards, and no test runs near
the 300 s a test may take (it timed out on CI as one child, and a split into 3 children in one file still took 280 s on a slow
runner). Each part is 12 or 13 stills, about 25 s locally. The pytest process holds MaaFramework in AgentServer mode, so a part
runs in a child process, this file run as a script (python tests/pc_zh_mirror.py <part>); each child holds about 1 GB.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCREENS = ROOT / "tests" / "screens"
SYNTHETIC = SCREENS / "pc-zh-synthetic"

PARTS = 8  # the number of tests/test_pc_zh_mirror_reads_<n>.py

# every recognition of the mirror dungeon's pages and of its battle screens
NODES = ("AdversityPage", "BattleMenu", "BattlePause", "BattleStart", "BattleTurn", "ClaimPopup", "DefeatScreen", "EgoCard", "Event",
         "ExplorationComplete", "ExplorationReward", "ExtremeModePrompt", "Formation", "GiftChoice", "GiftGet", "GiftRefuseDialog",
         "GiftSearch", "GiftSearchForgo", "HiddenBattle", "LevelWarning", "LuxBattleMenu", "MapNodePanel", "MirrorEnterDialog",
         "MirrorEntryNewRun", "MirrorEntryPaused", "MirrorEntryUnclaimed", "MirrorMap", "ParallelModeOff", "ParallelModeOn",
         "ParallelModePrompt", "ProgressPanel", "RecoverPauseConfirm", "ResumeDialog", "RewardCard", "RewardCardForgo", "RunVictory",
         "Shop", "ShopFusionAvailable", "StarlightConfirm", "StarlightPage", "StartingGift", "TeamSelect", "ThemePack", "Victory",
         "WipeDialog")

# The real entry page: a paused run at floor 1 (西西弗之镜 第1层) with the Parallel Superposition Mode ON.
REAL_HITS = {"pc-zh-mirror-entry": ["MirrorEntryPaused", "ParallelModeOn"],
             # The Luxcavation formation page (#1015), a page of the daily tasks that hits the mirror's team nodes: the English
             # LuxTeamSelect.png hits TeamSelect and Formation too (its Clear Selection button is the formation page's).
             "pc-zh-lux-team-select": ["Formation", "TeamSelect"],
             # The EXP battle waiting for input (#952), its Win Rate label lit and with the START plaque over it (#1033): the two zh
             # templates of the label, cut from real pictures. The plaque hangs tilted there: BattleStart, an upright one, misses.
             "pc-zh-lux-battle-turn": ["BattleTurn"], "pc-zh-lux-battle-turn-lit": ["BattleTurn"],
             "pc-zh-lux-battle-turn-start": ["BattleTurn"]}

# The synthetic pages, each with the nodes its English page hits (the map icon, MirrorMap, has no text and stays). The layer has two
# zh templates of the mirror's (BattleTurn's, cut from real pictures; the rest #953): the pages whose node is a template miss, their
# label drawn over in Chinese with another font; measured, only the START plaque, not drawn again, still hits (battle-turn-lit).
SYNTHETIC_HITS = {
    "adversity": ["AdversityPage"],
    "battle-menu": [],
    "battle-turn": [],
    "battle-turn-lit": ["BattleStart"],
    "defeat-screen": ["DefeatScreen"],
    "ego-card": [],
    "enter-dialog": ["MirrorEnterDialog", "MirrorEntryNewRun", "ParallelModeOff"],
    "entry-new-run": ["MirrorEntryNewRun", "ParallelModeOff"],
    "entry-paused": ["MirrorEntryPaused", "ParallelModeOff"],
    "entry-unclaimed": ["MirrorEntryUnclaimed", "ParallelModeOff"],
    "event-check": ["Event"],
    "event-choices": ["Event"],
    "event-progress-panel": ["Event", "ProgressPanel"],
    "event-result": ["Event"],
    "event-story": ["Event"],
    "exploration-complete": ["ExplorationComplete"],
    "exploration-reward": ["ExplorationComplete", "ExplorationReward"],
    "formation": ["Formation"],
    "gift-choice": ["GiftChoice"],
    "gift-get": ["GiftGet"],
    "gift-refuse-dialog": ["GiftChoice", "GiftRefuseDialog"],
    "gift-search": ["GiftChoice", "GiftSearch"],
    "gift-search-forgo": ["GiftChoice", "GiftSearch", "GiftSearchForgo"],
    "hidden-battle": ["HiddenBattle", "MirrorMap"],
    "level-warning": ["LevelWarning", "TeamSelect"],
    "lux-battle-menu": [],
    "lux-event-commence": ["Event"],
    "map-node-panel": [],
    "parallel-extreme": ["ExtremeModePrompt"],
    "parallel-prompt": ["ParallelModePrompt"],
    "pass-level-up": ["ClaimPopup", "ExplorationComplete"],
    "pause-exploration": ["MirrorMap", "RecoverPauseConfirm"],
    "progress-panel": ["MirrorMap", "ProgressPanel"],
    "resume-dialog": ["MirrorEntryPaused", "ParallelModeOff", "ResumeDialog"],
    "reward-card": ["RewardCard"],
    "reward-card-forgo": ["RewardCard", "RewardCardForgo"],
    "rewards-acquired": ["ClaimPopup", "ExplorationComplete"],
    "run-victory": ["RunVictory"],
    "shop": ["Shop"],
    "shop-fusion": ["Shop", "ShopFusionAvailable"],
    "shop-select-sinner": ["Shop"],
    "starlight-confirm": ["StarlightConfirm", "StarlightPage"],
    "starlight-page": ["StarlightPage"],
    "starting-gift": ["StartingGift"],
    "team-select": ["TeamSelect"],
    "theme-pack": ["ThemePack"],
    "victory": ["Victory"],
    "wipe-dialog": ["WipeDialog"],
}

# The English stills the synthetic ones come from, read on the same layers: the text is English there, the layer's
# expected texts are Chinese, so only what has no text of its own hits (the map icon), the one expected the table keeps in English,
# and the mirror's template nodes, which are the English templates until #953 cuts Chinese ones. BattleTurn has zh templates
# for both looks of the label (#952, #1033): the English Win Rate label misses them.
ENGLISH_ON_ZH_LAYERS = {
    "BattleEgoCard": ["EgoCard"], "BattleMenu": ["BattleMenu"], "BattleTurn": [],
    "BattleTurnLit": ["BattleStart"], "DefeatScreen": [], "EntryNewRun": [],
    "EntryParallelOn": [], "ExplorationReward": [], "GiftSearchForgo": [], "LuxBattleMenu": ["LuxBattleMenu"], "MapNodePanel": ["MapNodePanel"],
    "ParallelModeExtreme": [], "ParallelModePrompt": [], "ResumeDialog": [], "ThemePack": [], "WipeDialog": [],
    "ProgressPanel": ["MirrorMap"], "PauseExploration": ["MirrorMap"],
    "Victory": ["Victory"],  # the table keeps VICTORY beside 战斗胜利 (the big word may be a picture): the English one reads
}


# What every still must hit, by its name: the real pages, the synthetic ones, the English ones on these layers, and the other
# zh stills, which hit no node of the mirror.
EXPECTED = ({p.stem: [] for p in SCREENS.glob("pc-zh-*.png")} | REAL_HITS
            | {f"{p}.synthetic": hits for p, hits in SYNTHETIC_HITS.items()} | ENGLISH_ON_ZH_LAYERS)


def all_paths():
    return (sorted(SCREENS.glob("pc-zh-*.png")) + [SYNTHETIC / f"{p}.synthetic.png" for p in SYNTHETIC_HITS]
            + [SCREENS / f"{p}.png" for p in ENGLISH_ON_ZH_LAYERS])


def part_paths(part):
    """The stills child number `part` reads: the PARTS-th share, `part` counted from 1 as the file names are, so the real, synthetic and English ones spread alike."""
    return all_paths()[part - 1::PARTS]


def read_part(part):
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(Path(__file__).parent))
    from test_pc_zh_recognition import recognize

    return recognize(part_paths(part), NODES)


def reads_fixture(part):
    """A module-scoped fixture: {still: the mirror nodes it hits} for the stills of `part`, read in one child."""

    @pytest.fixture(scope="module")
    def reads():
        done = subprocess.run([sys.executable, __file__, str(part)], cwd=ROOT, capture_output=True, text=True, timeout=280)
        assert done.returncode == 0, done.stderr[-2000:]
        return json.loads(done.stdout.strip().splitlines()[-1])

    return reads


def stills(part):
    return [path.stem for path in part_paths(part)]


if __name__ == "__main__":
    print(json.dumps(read_part(int(sys.argv[1]))))
