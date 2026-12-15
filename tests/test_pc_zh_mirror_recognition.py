"""The mirror dungeon on the PC Simplified Chinese layer (#1016, ADR 0018): its nodes and templates on zh-CN stills.

Each still runs through the runner's bundle order for a PC run in Simplified Chinese (base, pc, pc_zh_cn; runner/layers.py), as
tests/test_pc_zh_recognition.py does for the first batch. A page hits the nodes listed for it and no other of the mirror's.

The entry page is a real still (tests/screens/pc-zh-mirror-entry.png), and so is the Luxcavation formation page (REAL_HITS).
Nothing inside a run has one yet, so each of the other
pages is a synthetic still in tests/screens/pc-zh-synthetic/: the English still of the same page, the text the mirror's nodes
read drawn again in the Simplified text of the Localize Limbus Company release (the way of #847). Each is listed in that
folder's README.md, to be replaced by a real still at #953. A synthetic page hits what its English page hits; the English page
on the same layers hits none of the text the layer changed.

Run in child processes, as test_pc_zh_recognition.py: pytest holds MaaFramework in AgentServer mode. About 100 stills read by
45 nodes took 290 s in one child, close to the 300 s a test may take (it timed out on CI), so CHUNKS children each read a
share of the stills at the same time (110 s in all, measured locally; each child holds about 1 GB). Raising the limit with
tests/conftest.py's run_child would keep one slow child; sharing the work keeps the test far from the limit on a slow runner.
"""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SCREENS = ROOT / "tests" / "screens"
SYNTHETIC = SCREENS / "pc-zh-synthetic"
ZH_IMAGES = ROOT / "assets" / "resource" / "pc_zh_cn" / "image"
BASE_IMAGES = ROOT / "assets" / "resource" / "base" / "image"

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
             "pc-zh-lux-team-select": ["Formation", "TeamSelect"]}

# The synthetic pages, each with the nodes its English page hits (the map icon, MirrorMap, has no text and stays).
SYNTHETIC_HITS = {
    "adversity": ["AdversityPage"],
    "battle-menu": ["BattleMenu", "BattleTurn"],
    "battle-turn": ["BattleTurn"],
    "battle-turn-lit": ["BattleStart", "BattleTurn"],
    "defeat-screen": ["DefeatScreen"],
    "ego-card": ["EgoCard"],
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
    "lux-battle-menu": ["BattleTurn", "LuxBattleMenu"],
    "lux-event-commence": ["Event"],
    "map-node-panel": ["MapNodePanel"],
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
# templates and expected texts are Chinese, so only what has no text of its own hits (the map icon), and the one expected the table keeps in English.
ENGLISH_ON_ZH_LAYERS = {
    "BattleEgoCard": [], "BattleMenu": [], "BattleTurn": [], "BattleTurnLit": ["BattleStart"], "DefeatScreen": [], "EntryNewRun": [],
    "EntryParallelOn": [], "ExplorationReward": [], "GiftSearchForgo": [], "LuxBattleMenu": [], "MapNodePanel": [],
    "ParallelModeExtreme": [], "ParallelModePrompt": [], "ResumeDialog": [], "ThemePack": [], "WipeDialog": [],
    "ProgressPanel": ["MirrorMap"], "PauseExploration": ["MirrorMap"],
    "Victory": ["Victory"],  # the table keeps VICTORY beside 战斗胜利 (the big word may be a picture): the English one reads
}

# The templates of the mirror dungeon that carry text: each is redrawn in the layer, at the English one's size. The START plaque
# (Battle/BattleStart) is not: nothing shows whether the Chinese client translates that picture, so the English template stays.
TEXT_TEMPLATES = ("Battle/BattleMenuResume", "Battle/BattleTurn", "Battle/BattleTurnPressed",
                  "Battle/EgoCardDetails", "Battle/EgoCardResistances", "Map/MapNodePanel")


CHUNKS = 3  # children at the same time; each reads every CHUNKS-th still: about a third of the 290 s one child took


def read_all(chunk=0, chunks=1):
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(Path(__file__).parent))
    from test_pc_zh_recognition import recognize

    paths = (sorted(SCREENS.glob("pc-zh-*.png")) + [SYNTHETIC / f"{p}.synthetic.png" for p in SYNTHETIC_HITS]
             + [SCREENS / f"{p}.png" for p in ENGLISH_ON_ZH_LAYERS])
    return recognize(paths[chunk::chunks], NODES)


@pytest.fixture(scope="module")
def reads():
    def child(chunk):
        done = subprocess.run([sys.executable, __file__, str(chunk), str(CHUNKS)], cwd=ROOT, capture_output=True, text=True,
                              timeout=280)
        assert done.returncode == 0, done.stderr[-2000:]
        return json.loads(done.stdout.strip().splitlines()[-1])

    with ThreadPoolExecutor(CHUNKS) as pool:
        return {page: hits for part in pool.map(child, range(CHUNKS)) for page, hits in part.items()}


def test_the_real_pages_read_the_mirror_nodes_their_stills_show(reads):
    assert {p: reads[p] for p in REAL_HITS} == REAL_HITS


@pytest.mark.parametrize("page", sorted(SYNTHETIC_HITS))
def test_a_synthetic_zh_page_hits_what_its_english_page_hits(reads, page):
    assert reads[f"{page}.synthetic"] == SYNTHETIC_HITS[page]


@pytest.mark.parametrize("page", sorted(ENGLISH_ON_ZH_LAYERS))
def test_the_english_page_does_not_read_on_the_chinese_layers(reads, page):
    assert reads[page] == ENGLISH_ON_ZH_LAYERS[page]


def test_the_other_zh_pages_hit_no_mirror_node(reads):
    others = sorted(p.stem for p in SCREENS.glob("pc-zh-*.png") if p.stem not in REAL_HITS)
    assert len(others) >= 28  # the 30 stills less the two read above
    assert {p: reads[p] for p in others if reads[p]} == {}


def test_every_text_template_of_the_mirror_is_redrawn_at_the_english_ones_size():
    # a template of another size would be a different crop, not the same label in Chinese
    for name in TEXT_TEMPLATES:
        zh, en = ZH_IMAGES / f"{name}.png", BASE_IMAGES / f"{name}.png"
        assert zh.is_file(), f"no Chinese template for {name}"
        with Image.open(zh) as a, Image.open(en) as b:
            assert a.size == b.size, name
    assert not (ZH_IMAGES / "Battle/BattleStart.png").exists()


def test_the_synthetic_stills_are_the_listed_ones_and_each_is_named_for_replacement():
    readme = (SYNTHETIC / "README.md").read_text(encoding="utf-8")
    on_disk = sorted(p.name for p in SYNTHETIC.glob("*.png"))
    assert on_disk == sorted(f"{p}.synthetic.png" for p in SYNTHETIC_HITS)
    assert [n for n in on_disk if n not in readme] == []
    assert [n for n in on_disk if f"`{n}`" in readme and "#953" not in readme] == []
    assert "#953" in readme and "等 #953 換掉" in readme


if __name__ == "__main__":
    print(json.dumps(read_all(*map(int, sys.argv[1:]))))
