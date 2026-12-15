"""Glyph folding in ocrtext (#1014, ADR 0018): CJK text compares as Simplified, so the PC's LLC text (Simplified) is
found in a read that comes out Traditional or with a character the OCR got wrong.

The Traditional forms come from OpenCC's tables (tools/pc_zh_text.py writes agent/cjk_fold.json from them); the misreads
were measured on the PC stills (tests/screens/pc-zh-*.png, the table in tools/pc_zh_agent.yaml). English text is not changed.
"""

import json
from pathlib import Path

import pytest

from ocrtext import compact, has, normalize

ROOT = Path(__file__).resolve().parent.parent

# One phrase of the PC client, as it is (Simplified), as a Traditional text spells it, and as the OCR read it on a still:
# 关闭 read 天闭 (pc-zh-settings-general), 音量 read 音是 (same page), 投掷硬币 read 投执硬币 (same page).
SAME_WORD = [
    ("关闭", "關閉", "天闭"),
    ("音量", "音量", "音是"),
    ("投掷硬币", "投擲硬幣", "投执硬币"),
    ("设置", "設置", "设置"),
    ("邮箱", "郵箱", "邮箱"),
]


@pytest.mark.parametrize("simplified, traditional, misread", SAME_WORD)
def test_the_same_word_compares_alike_in_either_script_and_as_the_ocr_misread_it(simplified, traditional, misread):
    assert compact(simplified) == compact(traditional) == compact(misread)
    for read in (simplified, traditional, misread):
        assert has(read, simplified) and has(read, traditional) and has(read, misread)


def test_a_phrase_inside_a_longer_read_is_found_whatever_its_script():
    assert has("確認要關閉嗎？", "关闭")
    assert has("天闭", "關閉")


def test_a_different_word_is_not_folded_into_the_same_one():
    assert not has("设置", "关闭")
    assert not has("邮箱", "邮件")


def test_normalize_gives_the_simplified_form_of_a_traditional_text():
    assert normalize("開啟 設置") == "开启 设置"
    assert normalize("臺灣") == "台湾"


@pytest.mark.parametrize("text, expected", [
    ("Leave the shop?", "leave the shop?"),
    ("E.G.O Gift GET!", "e.g.o gift get!"),
    ("Ryōshū's Skill", "ryoshu's skill"),
    ("  LEAVE   the\tShop ", "leave the shop"),
    ("Floor 12 [HARD]", "floor 12 [hard]"),
])
def test_english_compares_as_it_did(text, expected):
    # the folding touches CJK characters only: no letter, digit or accent rule of the English text moves
    assert normalize(text) == expected


def test_the_fold_file_is_the_tables_it_names():
    fold = json.loads((ROOT / "agent" / "cjk_fold.json").read_text(encoding="utf-8"))
    assert fold["simplify"]["關"] == "关" and fold["simplify"]["閉"] == "闭" and fold["simplify"]["幣"] == "币"
    assert all(len(k) == 1 and len(v) == 1 for k, v in {**fold["simplify"], **fold["misreads"]}.items())
    assert fold["misreads"]["天"] == "关" and fold["misreads"]["是"] == "量" and fold["misreads"]["执"] == "掷"
    assert set(fold["simplify"]).isdisjoint(fold["misreads"]), "a misread is folded after the script, not in it"
