"""The mirror dungeon on the PC Simplified Chinese layer (#1016, ADR 0018): its nodes and templates on zh-CN stills.

The entry page is a real still (tests/screens/pc-zh-mirror-entry.png), and so is the Luxcavation formation page (REAL_HITS).
Nothing inside a run has one yet, so each of the other
pages is a synthetic still in tests/screens/pc-zh-synthetic/: the English still of the same page, the text the mirror's nodes
read drawn again in the Simplified text of the Localize Limbus Company release (the way of #847). Each is listed in that
folder's README.md, to be replaced by a real still at #953. A synthetic page hits what its English page hits; the English page
on the same layers hits none of the text the layer changed.

The reads are in tests/test_pc_zh_mirror_reads_<n>.py, one child each (tests/pc_zh_mirror.py); this file holds what needs no child.
"""

from pathlib import Path

from PIL import Image

import pc_zh_mirror as mirror

ROOT = Path(__file__).resolve().parent.parent
SYNTHETIC = mirror.SYNTHETIC
SYNTHETIC_HITS = mirror.SYNTHETIC_HITS
ZH_IMAGES = ROOT / "assets" / "resource" / "pc_zh_cn" / "image"
BASE_IMAGES = ROOT / "assets" / "resource" / "base" / "image"

# The templates of the mirror dungeon that carry text: each is redrawn in the layer, at the English one's size. The START plaque
# (Battle/BattleStart) is not: nothing shows whether the Chinese client translates that picture, so the English template stays.
TEXT_TEMPLATES = ("Battle/BattleMenuResume", "Battle/BattleTurn", "Battle/BattleTurnPressed",
                  "Battle/EgoCardDetails", "Battle/EgoCardResistances", "Map/MapNodePanel")


def test_each_part_has_its_file_and_names_its_number():
    files = sorted(Path(__file__).parent.glob("test_pc_zh_mirror_reads_*.py"))
    assert [f.name for f in files] == [f"test_pc_zh_mirror_reads_{n}.py" for n in range(1, mirror.PARTS + 1)]
    for n, file in enumerate(files):
        assert f"PART = {n}\n" in file.read_text(encoding="utf-8"), file.name


def test_every_still_is_read_in_one_part_and_has_an_expected_answer():
    stills = [path.stem for part in range(mirror.PARTS) for path in mirror.part_paths(part)]
    assert sorted(stills) == sorted(mirror.EXPECTED) and len(set(stills)) == len(stills)
    others = [s for s in mirror.EXPECTED if s.startswith("pc-zh-") and s not in mirror.REAL_HITS]
    assert len(others) >= 28 and all(mirror.EXPECTED[s] == [] for s in others)  # the 30 stills less the two with a hit
    assert all(mirror.EXPECTED[s] == hits for s, hits in mirror.REAL_HITS.items())
    assert all(mirror.EXPECTED[f"{p}.synthetic"] == hits for p, hits in mirror.SYNTHETIC_HITS.items())
    assert all(mirror.EXPECTED[p] == hits for p, hits in mirror.ENGLISH_ON_ZH_LAYERS.items())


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
