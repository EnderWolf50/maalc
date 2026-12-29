"""The mirror dungeon on the PC Simplified Chinese layer (#1016, ADR 0018): its nodes and templates on zh-CN stills.

The entry page is a real still (tests/screens/pc-zh-mirror-entry.png), and so are the Luxcavation formation page and battle turn
(REAL_HITS). Nothing inside a mirror run has one yet, so each of the other
pages is a synthetic still in tests/screens/pc-zh-synthetic/: the English still of the same page, the text the mirror's nodes
read drawn again in the Simplified text of the Localize Limbus Company release (the way of #847). Each is listed in that
folder's README.md, to be replaced by a real still at #953. A synthetic page hits what its English page hits, except where the node
is a template: the layer has only BattleTurn's (#952), so the other English templates apply and the redrawn labels miss. The English
page on the same layers hits its template nodes and none of the text the layer changed.

The reads are in tests/test_pc_zh_mirror_reads_<n>.py, one child each (tests/pc_zh_mirror.py); this file holds what needs no child.
"""

from pathlib import Path

import pc_zh_mirror as mirror

ROOT = Path(__file__).resolve().parent.parent
ZH_IMAGES = ROOT / "assets" / "resource" / "pc_zh_cn" / "image"
BASE_IMAGES = ROOT / "assets" / "resource" / "base" / "image"

# The templates of the mirror dungeon that carry text and have no Simplified Chinese version: nothing has been cut from a real
# screen of them yet (#953), so the English templates apply on PC zh. The START plaque (Battle/BattleStart) is listed too,
# though nothing shows whether the Chinese client translates that picture at all.
TEXT_TEMPLATES = ("Battle/BattleMenuResume", "Battle/BattleStart", "Battle/BattleTurnPressed",
                  "Battle/EgoCardDetails", "Battle/EgoCardResistances", "Map/MapNodePanel")

def test_each_part_has_its_file_and_names_its_number():
    files = sorted(Path(__file__).parent.glob("test_pc_zh_mirror_reads_*.py"))
    assert [f.name for f in files] == [f"test_pc_zh_mirror_reads_{n}.py" for n in range(1, mirror.PARTS + 1)]
    for n, file in enumerate(files, 1):
        assert f"PART = {n}\n" in file.read_text(encoding="utf-8"), file.name


def test_every_still_is_read_in_one_part_and_has_an_expected_answer():
    stills = [path.stem for part in range(1, mirror.PARTS + 1) for path in mirror.part_paths(part)]
    assert sorted(stills) == sorted(mirror.EXPECTED) and len(set(stills)) == len(stills)
    others = [s for s in mirror.EXPECTED if s.startswith("pc-zh-") and s not in mirror.REAL_HITS]
    assert len(others) >= 28  # the 30 stills less the two with a hit
    # no two of the four kinds of still share a name, or one answer would hide another
    assert len(mirror.EXPECTED) == len(mirror.all_paths())


def test_the_english_templates_of_the_mirror_apply_until_a_real_chinese_one_is_cut():
    for name in TEXT_TEMPLATES:
        assert (BASE_IMAGES / f"{name}.png").is_file(), name
        assert not (ZH_IMAGES / f"{name}.png").exists(), f"{name}: a zh template needs a real still (#953)"


def test_the_battle_turn_template_is_drawn_in_chinese():
    assert (ZH_IMAGES / "Battle/BattleTurn.png").is_file()  # cut from tests/screens/pc-zh-lux-battle-turn.png (#952)


def test_the_synthetic_stills_are_the_listed_ones_and_each_is_named_for_replacement():
    readme = (mirror.SYNTHETIC / "README.md").read_text(encoding="utf-8")
    on_disk = sorted(p.name for p in mirror.SYNTHETIC.glob("*.png"))
    assert on_disk == sorted(f"{p}.synthetic.png" for p in mirror.SYNTHETIC_HITS)
    assert [n for n in on_disk if n not in readme] == []
    assert [n for n in on_disk if f"`{n}`" in readme and "#953" not in readme] == []
    assert "#953" in readme and "等 #953 換掉" in readme
