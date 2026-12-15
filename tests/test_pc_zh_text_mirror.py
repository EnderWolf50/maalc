"""What the mirror dungeon's nodes (#1016) added to the PC Simplified Chinese generator and its table (ADR 0018).

Two things the first batch (#1013, tests/test_pc_zh_text.py) did not need: a label the game draws in capitals from a mixed-case
string (`THEME PACK`), and an expected whose text is a key plus a value the key does not hold (`Parallel Superposition Mode :`
and ON). The committed files for the mirror nodes are held by tests/test_pc_zh_text.py; the recognition on the stills by
tests/test_pc_zh_mirror_recognition.py.
"""

import re

import pc_zh_text as pz

NODES = {
    "ThemePack": {"recognition": "OCR", "expected": "THEME ?PACK"},
    "ParallelModeOn": {"recognition": "OCR", "expected": r"Superposition.*:\s*[Oo0]N\b"},
}
EN = {"A:pack": "Select Floor {0} Theme Pack", "A:mode": "Parallel Superposition Mode : "}
ZH = {"A:pack": "选择{0}层主题卡包", "A:mode": "平行叠加模式："}


def test_a_label_the_game_draws_in_capitals_reads_as_its_mixed_case_string():
    # the string table has `Select Floor {0} Theme Pack`; the screen shows capitals, and the base expected is written for the screen
    table = {"nodes": {"ThemePack": {".": "<<A:pack>>"}}}
    assert pz.english_problems(table, NODES, EN) == []


def test_a_key_that_reads_as_neither_the_text_nor_its_capitals_is_still_a_problem():
    table = {"nodes": {"ThemePack": {".": "<<A:mode>>"}}}
    problems = pz.english_problems(table, NODES, EN)
    assert len(problems) == 1 and problems[0].startswith("ThemePack .:") and "THEME ?PACK" in problems[0]


MODE = {"template": r"<<A:mode>>.*[:：]\s*[Oo0]N\b", "screen": "<<A:mode>> ON"}


def test_an_entry_with_a_screen_text_checks_the_base_expected_against_that_text():
    # the key holds the label; ON is what the entry page adds to it
    table = {"nodes": {"ParallelModeOn": {".": MODE}}}
    assert pz.english_problems(table, NODES, EN) == []
    wrong = {"nodes": {"ParallelModeOn": {".": {**MODE, "screen": "<<A:mode>> OFF"}}}}
    problems = pz.english_problems(wrong, NODES, EN)
    assert len(problems) == 1 and "ParallelModeOn ." in problems[0] and "OFF" in problems[0]


def test_an_entry_with_a_screen_text_makes_its_template_into_the_layer():
    table = {"nodes": {"ParallelModeOn": {".": MODE}}}
    assert pz.layer(table, NODES, ZH) == {"ParallelModeOn": {"expected": r"平行叠加模式.*[:：]\s*[Oo0]N\b"}}


def test_the_keys_of_an_entry_with_a_screen_text_are_the_keys_the_table_names():
    table = {"nodes": {"ParallelModeOn": {".": MODE}, "ThemePack": {".": "<<A:pack>>"}}}
    assert pz.table_keys(table) == ["A:mode", "A:pack"]


def test_the_chinese_label_with_its_leading_icon_and_its_full_width_colon_reads_as_the_node_expects():
    # the entry page on the PC (tests/screens/pc-zh-mirror-entry.png): an icon read as a letter, then the label, a full-width colon
    expected = pz.layer({"nodes": {"ParallelModeOn": {".": MODE}}}, NODES, ZH)["ParallelModeOn"]["expected"]
    assert re.search(expected, "C平行叠加模式：ON") and re.search(expected, "平行叠加模式: oN")
    assert not re.search(expected, "C平行叠加模式：OFF")


def test_a_screen_text_with_a_tail_key_is_an_error():
    import pytest

    table = {"nodes": {"ParallelModeOn": {".": {"template": "<<A:mode>>", "screen": "<<A:mode!A:pack>> ON"}}}}
    with pytest.raises(ValueError, match="tail"):
        pz.english_problems(table, NODES, EN)
