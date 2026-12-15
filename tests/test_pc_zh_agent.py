"""The Agent's half of the PC Simplified Chinese tables (#1014, ADR 0018): tools/pc_zh_agent.yaml and what tools/pc_zh_text.py
writes from it, agent/cjk_fold.json and the Agent's keys of agent/game_text.json. No LLC download: the committed files are
checked against the table and against OpenCC's tables, which the dev group installs."""

import json

import pytest

import pc_zh_text as pz


def test_the_fold_file_is_what_opencc_and_the_table_make():
    fold = json.loads(pz.FOLD.read_text(encoding="utf-8"))
    assert fold["simplify"] == pz.simplify_map()
    assert fold["misreads"] == pz.misread_map(pz.load_agent_table())


def test_the_simplify_map_folds_taiwan_and_hong_kong_glyphs_too():
    fold = pz.simplify_map()
    assert fold["臺"] == "台" and fold["裡"] == "里" and fold["啟"] == "启"  # a Taiwan variant, then its standard form's Simplified one
    assert "关" not in fold and "闭" not in fold  # a Simplified character stays


def test_each_misread_is_the_word_with_one_character_changed():
    assert pz.misread_problems(pz.load_agent_table()) == []


def test_a_misread_entry_that_is_not_what_it_says_is_caught():
    table = {"misreads": {"天": {"is": "关", "word": "关闭", "as": "关闭", "still": "x"}}}
    assert "is not" in pz.misread_problems(table)[0]
    table = {"misreads": {"關": {"is": "关", "word": "关闭", "as": "關闭", "still": "x"}}}
    assert any("Traditional" in p for p in pz.misread_problems(table))
    table = {"misreads": {"天": {"is": "关", "word": "关闭", "as": "天闭", "still": "x"}, "关": {"is": "闭", "word": "闭", "as": "关", "still": "x"}}}
    assert any("folded again" in p for p in pz.misread_problems(table))


@pytest.mark.parametrize("read", sorted(pz.misread_map(pz.load_agent_table())))
def test_each_misread_names_a_still_that_exists(read):
    entry = pz.load_agent_table()["misreads"][read]
    assert (pz.REPO / "tests" / "screens" / f"{entry['still']}.png").is_file()


def test_each_agent_entry_reads_in_the_client_english_sample():
    sample = json.loads((pz.REPO / "tests" / "data" / "client_text.json").read_text(encoding="utf-8"))["text"]
    table = pz.load_agent_table()
    assert pz.agent_problems(table, sample) == []


def test_the_game_text_file_holds_every_agent_entry_in_both_languages():
    keys = pz.load_game_text()["keys"]
    for key, entry in pz.load_agent_table()["keys"].items():
        assert key in keys, key
        assert keys[key]["en"] and keys[key]["zh_cn"], key
        assert keys[key]["zh_cn"] != keys[key]["en"] or "same" in entry or entry.get("zh") is None, key


def test_every_key_the_agent_asks_for_by_name_is_in_the_game_text_file():
    import re

    keys = pz.load_game_text()["keys"]
    asked = set()
    for path in (pz.REPO / "agent").glob("*.py"):
        asked |= set(re.findall(r"""(?:has_key|shows_key)\([^"'()]*(?:,\s*)?((?:"[\w.:]+"(?:,\s*)?)+)""", path.read_text(encoding="utf-8")))
        asked |= set(re.findall(r"""game_text\.(?:text|fill|pattern)\(\s*"([\w.:]+)\"""", path.read_text(encoding="utf-8")))
    names = {n for group in asked for n in re.findall(r"[\w.:]+", group)}
    assert names and sorted(n for n in names if n not in keys) == []
