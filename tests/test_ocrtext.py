import json
from pathlib import Path

import pytest

from ocrtext import compact, digits, floor_number, fraction, fractions, has, normalize, only_fraction


@pytest.mark.parametrize("read, expected", [
    ("Ｌｅａｖｅ　ｔｈｅ　ｓｈｏｐ", "leave the shop"),  # full-width forms and an ideographic space
    ("Ryōshū", "ryoshu"),
    ("  LEAVE   the\tShop ", "leave the shop"),
    ("Straße", "strasse"),
    ("", ""),
    (None, ""),
])
def test_normalize(read, expected):
    assert normalize(read) == expected


@pytest.mark.parametrize("read, phrase, expected", [
    ("Leave the shop?", "Leave the shop", True),
    ("LEAVETHE SHOP?", "Leave the shop", True),  # OCR drops a space and shouts
    ("Ｐｕｒｃｈａｓｅ", "Purchase", True),
    ("E.G.0 Gift", "E.G.O Gift", False),  # O read as 0 in a word is not undone: digits() is for numbers only
    ("EGO Gift", "E.G.O Gift", True),  # the dots dropped
    ("Keyword Refresh", "Keyword Selection", False),
])
def test_has(read, phrase, expected):
    assert has(read, phrase) is expected


def test_has_any_phrase():
    assert has("Claim the rewards?", "without using", "Claim the rewards")
    assert not has("", "x")


def test_compact_keys_names_alike():
    assert compact("Ryōshū's Ｇｉｆｔ") == compact("ryoshus gift") == "ryoshusgift"


@pytest.mark.parametrize("read, expected", [
    ("SELECT FLOOR 3 THEME PACK", 3),
    ("SELECT FLOOR 12 THEME PACK", 12),
    ("Floor 15", 15),
    ("Floor12 [HARD]", 12),  # OCR drops the space
    ("ＦＬＯＯＲ １０", 10),  # full-width forms
    ("Floor 123", None),  # three digits are not a floor
    ("Floor", None),
    ("Select theme pack", None),
    ("", None),
    (None, None),
])
def test_floor_number(read, expected):
    assert floor_number(read) == expected


def test_floor_number_takes_the_label_of_the_caller():
    assert floor_number("Exploring Floar 7", r"fl[a-z]*") == 7
    assert floor_number("Exploring Floar 7") is None


@pytest.mark.parametrize("read, cost", [
    ("3302", 3302),
    ("33O2", 3302),  # OCR reads digits as look-alike letters (#82)
    ("l5S", 155),
    ("2B4", 284),
    ("１２０", 120),  # full-width digits
    ("", None),
    ("Cost", None),  # no digit at all: not a number
])
def test_digits_reads_look_alike_letters_as_digits(read, cost):
    assert digits(read) == cost


def test_fraction_reads_n_over_m():
    assert fraction("Select 2 / 3") == (2, 3)
    assert fraction("Total Participants 12/12") == (12, 12)  # two digits
    assert fraction("Select") is None
    assert fractions("22/136 > 2/136") == [(22, 136), (2, 136)]


@pytest.mark.parametrize("texts, n", [
    (["Daily Bonuses", "2/3"], 2),
    (["2", "/ 3"], 2),  # the strings are read as one
    (["2/3", "1/3"], None),  # more than one: not sure
    (["2/10"], None),  # another cap
    (["Daily Bonuses"], None),
])
def test_only_fraction_takes_the_one_n_of_its_cap(texts, n):
    assert only_fraction(texts, 3) == n


# --- glyph folding (#1014, ADR 0018) ----------------------------------------
# Glyph folding in ocrtext (#1014, ADR 0018): CJK text compares as Simplified, so the PC's LLC text (Simplified) is
# found in a read that comes out Traditional or with a character the OCR got wrong.
# 
# The Traditional forms come from OpenCC's tables (tools/pc_zh_text.py writes agent/cjk_fold.json from them); the misreads
# were measured on the PC stills (tests/screens/pc-zh-*.png, the table in tools/pc_zh_agent.yaml). English text is not changed.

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


def test_the_english_label_of_floor_number_is_for_an_english_read_only(monkeypatch):
    import game_text

    monkeypatch.setenv(game_text.LANGUAGE_ENV, "en")
    assert floor_number("Exploring Floar 7", english_label=r"fl[a-z]*") == 7
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "zh_cn")
    assert floor_number("选择12层主题卡包", english_label=r"fl[a-z]*") == 12  # the label is English's tolerance: floor.number reads this
