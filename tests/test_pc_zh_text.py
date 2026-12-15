"""The PC Simplified Chinese layer's generator and the table behind it (#1013, ADR 0018).

Three seams: the text rules of one template (`render`), a layer built from a table and the game's text (`layer`), and the
committed files, which are checked against each other with no LLC download: the table, the generated layer
(assets/resource/pc_zh_cn/pipeline), the key -> {en, zh_cn} file (agent/game_text.json) and the client's English sample
(tests/data/client_text.json). The recognition of the layer on the PC stills is tests/test_pc_zh_recognition.py.
"""

import json
import re

import pytest

import pc_zh_text as pz


# --- one template -------------------------------------------------------------------------------------------------

TEXTS = {
    "MainUIText:mailbox": "邮箱",
    "MainUIText:empty_mailbox_notice": "暂无邮件。",
    "ErrorCodeMsg:outdated": "当前游戏客户端不是最新版本。\n请更新客户端。",
    "MirrorDungeonUI_8:floor": "西西弗之镜 第{0}层",
    "MainUIText:close": "关闭",
    "A:retry": "重试",
    "A:retry_stage": "重试关卡",
    "A:dot": "a.b(c)",
}


def test_a_key_in_a_template_is_the_game_text_without_its_closing_punctuation():
    assert pz.render("^<<MainUIText:mailbox>>$", TEXTS) == "^邮箱$"
    assert pz.render("<<MainUIText:empty_mailbox_notice>>", TEXTS) == "暂无邮件"


def test_a_key_reads_its_first_line_or_the_line_after_a_hash():
    assert pz.render("<<ErrorCodeMsg:outdated>>", TEXTS) == "当前游戏客户端不是最新版本"
    assert pz.render("<<ErrorCodeMsg:outdated#1>>", TEXTS) == "请更新客户端"


def test_a_value_slot_and_a_space_of_the_text_read_as_anything_and_any_gap():
    # the game's "{0}" is what it fills in (a floor, a size such as 2.36 GB); OCR reads a space between CJK words as nothing or a space
    assert pz.render("<<MirrorDungeonUI_8:floor>>", TEXTS) == r"西西弗之镜\s*第.*?层"


def test_the_regex_characters_of_a_text_are_escaped():
    assert pz.render("<<A:dot>>", TEXTS) == r"a\.b\(c\)"


def test_the_literal_parts_of_a_template_stay_as_written():
    assert pz.render(r"^(<<MainUIText:close>>|OK|F\s*\d)$", TEXTS) == r"^(关闭|OK|F\s*\d)$"


def test_a_tail_key_is_what_one_text_adds_to_another():
    # English tells Retry from Retry Stage with a look-ahead for " Stage"; the Chinese texts differ by the same kind of tail
    assert pz.render(r"^<<A:retry>>(?!\s*<<A:retry_stage!A:retry>>)", TEXTS) == r"^重试(?!\s*关卡)"
    with pytest.raises(ValueError, match="does not start with"):
        pz.render("<<A:retry!MainUIText:close>>", TEXTS)


def test_a_character_the_ocr_reads_wrong_on_the_pc_becomes_a_class():
    assert pz.render("<<MainUIText:close>>", TEXTS, {"关": "天"}) == "[关天]闭"
    assert pz.render("<<MainUIText:mailbox>>", TEXTS, {"邮": "曲B", "箱": "相"}) == "[邮曲B][箱相]"


def test_a_key_the_game_text_lacks_is_named_in_the_error():
    with pytest.raises(KeyError, match="MainUIText:nope"):
        pz.render("<<MainUIText:nope>>", TEXTS)


# --- a layer from a table -----------------------------------------------------------------------------------------

NODES = {
    "Mailbox": {
        "recognition": "And",
        "all_of": [
            {"recognition": "OCR", "sub_name": "Title", "roi": [1, 2, 3, 4], "expected": "^Mailbox$"},
            {"recognition": "OCR", "sub_name": "Close", "roi": [5, 6, 7, 8], "expected": "^Close$"},
        ],
        "action": "Click",
    },
    "Notices": {"recognition": "OCR", "roi": [1, 1, 1, 1], "expected": "Notifs$", "action": "Click"},
    "Open": {"action": "Custom", "custom_action_param": {"next": {"roi": [9, 9, 9, 9], "expected": "^Mailbox$"}, "timeout": 3}},
    "Rooted": {"recognition": "OCR", "expected": r"^\W*50025\W*$"},
    "Loading": {"recognition": "OCR", "expected": "NOW LOADING"},
}
TABLE = {"nodes": {
    "Mailbox": {"all_of.Title": "^<<MainUIText:mailbox>>$", "all_of.Close": "^<<MainUIText:close>>$"},
    "Notices": {".": "<<MainUIText:mailbox>>$"},
    "Open": {"custom_action_param.next": "^<<MainUIText:mailbox>>$"},
    "Loading": {".": {"independent": "the client draws it in English on the zh screen"}},
}}


def test_a_layer_holds_each_changed_field_whole_and_nothing_else():
    out = pz.layer(TABLE, NODES, TEXTS)
    assert out == {
        "Mailbox": {"all_of": [
            {"recognition": "OCR", "sub_name": "Title", "roi": [1, 2, 3, 4], "expected": "^邮箱$"},
            {"recognition": "OCR", "sub_name": "Close", "roi": [5, 6, 7, 8], "expected": "^关闭$"},
        ]},
        "Notices": {"expected": "邮箱$"},
        # the nested parameter is written whole: MaaFramework replaces a nested object as a unit
        "Open": {"custom_action_param": {"next": {"roi": [9, 9, 9, 9], "expected": "^邮箱$"}, "timeout": 3}},
    }
    assert NODES["Mailbox"]["all_of"][0]["expected"] == "^Mailbox$"  # the base node is not touched


def test_a_slot_the_node_does_not_have_is_an_error_that_names_it():
    with pytest.raises(ValueError, match="Mailbox.*all_of.Nope"):
        pz.layer({"nodes": {"Mailbox": {"all_of.Nope": "x"}}}, NODES, TEXTS)
    with pytest.raises(ValueError, match="Ghost"):
        pz.layer({"nodes": {"Ghost": {".": "x"}}}, NODES, TEXTS)


# --- the English check --------------------------------------------------------------------------------------------

EN = {"MainUIText:mailbox": "Mailbox", "MainUIText:close": "Close", "MirrorDungeonUI_8:floor": "Mirror of Sisyphe - F{0}"}


def test_the_english_check_passes_when_each_key_reads_as_its_base_expected():
    assert pz.english_problems({"nodes": {
        "Mailbox": {"all_of.Title": "^<<MainUIText:mailbox>>$", "all_of.Close": "^<<MainUIText:close>>$"}}}, NODES, EN) == []
    # a regex the English text does not match as the base writes it, and a {0} filled with a number
    assert pz.english_problems({"nodes": {"Notices": {".": "<<MainUIText:mailbox>>"}}}, NODES, EN) == [
        "Notices .: base expected 'Notifs$' does not match the client's text of MainUIText:mailbox, 'Mailbox'"]
    nodes = {"Floor": {"expected": r"Before Entry|F\s*\d"}}
    assert pz.english_problems({"nodes": {"Floor": {".": "<<MirrorDungeonUI_8:floor>>"}}}, nodes, EN) == []


def test_a_season_that_renames_the_english_text_fails_the_check():
    renamed = {**EN, "MainUIText:mailbox": "Post Office"}
    problems = pz.english_problems({"nodes": {"Mailbox": {"all_of.Title": "^<<MainUIText:mailbox>>$"}}}, NODES, renamed)
    assert len(problems) == 1 and problems[0].startswith("Mailbox all_of.Title:") and "Post Office" in problems[0]


# --- which expected texts count as English --------------------------------------------------------------------------

@pytest.mark.parametrize("expected, english", [
    ("^Mailbox$", True), ("(?i)^\\W*[A-Z]?\\s*Skip$", True), ("^\\W*50025\\W*$", False), ("^\\d{2,3}$", False),
    ("\\d\\s*[KMG]B", True), ("^\\s*[+-]?\\d+%?$", False), ("(?i)\\d+", False),
])
def test_an_expected_with_a_letter_outside_its_regex_syntax_is_english(expected, english):
    assert pz.has_english(expected) is english


def test_an_english_expected_on_neither_the_table_nor_the_pending_list_is_named_with_its_node():
    # the language-free expected (digits only) is not English, and a tabled one needs no entry of its own
    empty = {"nodes": {}, "pending": {}}
    assert pz.unlisted(empty, NODES) == [
        "Mailbox all_of.Title: '^Mailbox$'", "Mailbox all_of.Close: '^Close$'", "Notices .: 'Notifs$'",
        "Open custom_action_param.next: '^Mailbox$'", "Loading .: 'NOW LOADING'"]
    assert pz.unlisted(TABLE | {"pending": {"Notices": "later"}}, NODES) == []
    partial = {"nodes": {"Mailbox": {"all_of.Title": "^<<MainUIText:mailbox>>$"}}, "pending": {}}
    assert [x for x in pz.unlisted(partial, NODES) if x.startswith("Mailbox")] == ["Mailbox all_of.Close: '^Close$'"]


# --- the committed files --------------------------------------------------------------------------------------------

def test_every_base_expected_with_english_in_it_is_on_the_table_or_the_pending_list():
    table = pz.load_table()
    left = pz.unlisted(table, pz.effective_nodes())
    assert left == [], f"on neither the table nor `pending` of tools/pc_zh_table.yaml: {left}"


def test_the_pending_list_names_only_nodes_that_still_have_an_untabled_english_expected():
    # the later tickets empty it; a node they tabled has to leave it, or the list hides what is no longer pending
    table, nodes = pz.load_table(), pz.effective_nodes()
    stale = [n for n in table["pending"] if n not in nodes or not pz.untabled(table, nodes[n], n)]
    assert stale == [], f"pending, but every English expected of it is tabled: {stale}"
    assert [n for n in table["pending"] if n in table["nodes"]] == [], "a node is on the table and pending both"


def test_a_node_the_table_names_exists_and_has_a_slot_for_each_of_its_entries():
    table = pz.load_table()
    nodes = pz.effective_nodes()
    for node, entries in table["nodes"].items():
        assert node in nodes, node
        have = dict(pz.slots(nodes[node]))
        assert [p for p in entries if p not in have] == [], node


def test_the_zh_layer_is_what_the_table_and_the_game_text_make():
    table = pz.load_table()
    texts = pz.zh_texts(pz.load_game_text())
    assert pz.layer(table, pz.effective_nodes(), texts, pz.confusions(table, pz.load_agent_table())) == pz.load_layer()


def test_the_characters_the_ocr_misread_on_a_pc_still_are_classes_in_the_zh_expected():
    # the Agent table's measured misreads (each with its still) are the pipeline's confusions too: one list, two readers
    confusions = pz.confusions({"confusions": {"邮": "曲"}}, {"misreads": {
        "天": {"is": "关", "still": "pc-zh-settings-general"}, "户": {"is": "启", "still": "pc-zh-settings-general"},
        "后": {"is": "启", "still": "pc-zh-settings-general"}}})
    assert confusions == {"邮": "曲", "关": "天", "启": "户后"}
    assert pz.fragment("关闭", confusions) == "[关天]闭"
    layer = json.dumps(pz.load_layer(), ensure_ascii=False)
    assert "[关天]" in layer and "关闭" not in layer.replace("[关天]闭", "")


def test_the_layer_has_an_override_for_each_node_on_the_table_that_changes_language():
    table = pz.load_table()
    layer = pz.load_layer()
    translated = {n for n, entries in table["nodes"].items() if any(pz.template_of(v) for v in entries.values())}
    assert sorted(translated - set(layer)) == [] and sorted(set(layer) - translated) == []
    # a node whose every expected is language-free has none: the English one is right on the Chinese screen
    assert [n for n, entries in table["nodes"].items() if not any(pz.template_of(v) for v in entries.values()) and n in layer] == []


def test_the_game_text_file_carries_the_release_and_both_languages_of_every_key_the_table_names():
    table = pz.load_table()
    game = pz.load_game_text()
    assert re.fullmatch(r"\d{10}", game["zh_release"]) and game["license"] == "CC BY-NC-SA 4.0"
    used = pz.table_keys(table)
    assert used and sorted(set(used) - set(game["keys"])) == []
    for key in used:
        assert set(game["keys"][key]) == {"en", "zh_cn"} and all(game["keys"][key].values()), key


def test_the_game_text_english_is_the_clients_sample_and_the_sample_reads_as_each_base_expected():
    # the sample is a copy of the client's own English text (tests/data), not a product of the generator's source
    table = pz.load_table()
    sample = json.loads(pz.SAMPLE.read_text(encoding="utf-8"))
    game = pz.load_game_text()
    keys = pz.table_keys(table)
    assert sorted(set(keys) - set(sample["text"])) == []
    assert {k: game["keys"][k]["en"] for k in keys} == {k: sample["text"][k] for k in keys}
    assert pz.english_problems(table, pz.effective_nodes(), sample["text"]) == []


def test_the_layer_file_names_its_llc_release_and_license_in_its_header():
    head = pz.LAYER_FILE.read_text(encoding="utf-8").splitlines()[:6]
    release = pz.load_game_text()["zh_release"]
    assert all(line.startswith("//") for line in head[:3]) and any(release in line for line in head)
    assert any("CC BY-NC-SA 4.0" in line for line in head) and any("tools/pc_zh_text.py" in line for line in head)


def test_the_english_check_catches_a_template_whose_second_alternative_skips_a_look_ahead():
    # Chinese has one word where English has two (Retry, Try Again): a second alternative would read the Retry Stage button too
    nodes = {"Retry": {"expected": r"^(Retry(?!\s*Stage)|Try Again)"}}
    en = {"A:retry": "Retry", "A:retry_stage": "Retry Stage"}
    good = {"nodes": {"Retry": {".": r"^<<A:retry>>(?!\s*<<A:retry_stage!A:retry>>)"}}}
    assert pz.english_problems(good, nodes, en) == []
    bad = {"nodes": {"Retry": {".": r"^<<A:retry>>(?!\s*<<A:retry_stage!A:retry>>)|<<A:retry>>"}}}
    assert len(pz.english_problems(bad, nodes, en)) == 1 and "Retry Stage" in pz.english_problems(bad, nodes, en)[0]


def test_the_retry_popup_of_the_chinese_layer_does_not_read_the_retry_stage_button():
    expected = pz.load_layer()["RetryPopup"]["all_of"][1]["expected"]
    assert re.search(expected, "重试") and not re.search(expected, "重试关卡")


# --- the daily tasks (#1015) ----------------------------------------------------------------------------------------

DAILY = ("AssemblePrompt", "AssembleTooMany", "ChargePrompt", "LuxLost", "LuxResult", "LuxTeamSelect", "LuxWon", "PassBanner",
         "PassExpRow")


def test_the_daily_nodes_are_on_the_table_and_no_longer_pending():
    table = pz.load_table()
    assert [n for n in DAILY if n not in table["nodes"]] == []
    assert [n for n, why in table["pending"].items() if "#1015" in why or n in DAILY] == []


def test_the_daily_prompts_and_labels_of_the_layer_read_the_clients_chinese_text():
    layer = pz.load_layer()
    for node, text in {"AssemblePrompt": "要制作脑啡肽模块吗？", "AssembleTooMany": "无法制作脑啡肽模块；您的库存已满。",
                       "ChargePrompt": "要补充140脑啡肽吗？", "LuxWon": "战斗胜利", "LuxLost": "战斗失败",
                       "PassExpRow": "清剿经验采光1次"}.items():
        assert re.search(layer[node]["expected"], text), node
    # the thread row of the missions page is not the EXP row
    assert not re.search(layer["PassExpRow"]["expected"], "清剿纺锤采光1次")
    assert all(re.search(sub["expected"], text) for sub, text in zip(
        layer["LuxResult"]["all_of"], ("通关奖励", "模块消耗"), strict=True))
    assert all(re.search(sub["expected"], text) for sub, text in zip(
        layer["LuxTeamSelect"]["all_of"], ("编队", "开始战斗"), strict=True))

# --- the mirror dungeon's nodes (#1016, ADR 0018) --------------------
# What the mirror dungeon's nodes (#1016) added to the PC Simplified Chinese generator and its table (ADR 0018).
# 
# Two things the first batch (#1013, above) did not need: a label the game draws in capitals from a mixed-case
# string (`THEME PACK`), and an expected whose text is a key plus a value the key does not hold (`Parallel Superposition Mode :`
# and ON). The committed files for the mirror nodes are held by the tests above; the recognition on the stills by
# tests/test_pc_zh_mirror_recognition.py.

MIRROR_NODES = {
    "ThemePack": {"recognition": "OCR", "expected": "THEME ?PACK"},
    "ParallelModeOn": {"recognition": "OCR", "expected": r"Superposition.*:\s*[Oo0]N\b"},
}
MIRROR_EN = {"A:pack": "Select Floor {0} Theme Pack", "A:mode": "Parallel Superposition Mode : "}
MIRROR_ZH = {"A:pack": "选择{0}层主题卡包", "A:mode": "平行叠加模式："}


def test_a_label_the_game_draws_in_capitals_reads_as_its_mixed_case_string():
    # the string table has `Select Floor {0} Theme Pack`; the screen shows capitals, and the base expected is written for the screen
    table = {"nodes": {"ThemePack": {".": "<<A:pack>>"}}}
    assert pz.english_problems(table, MIRROR_NODES, MIRROR_EN) == []


def test_a_key_that_reads_as_neither_the_text_nor_its_capitals_is_still_a_problem():
    table = {"nodes": {"ThemePack": {".": "<<A:mode>>"}}}
    problems = pz.english_problems(table, MIRROR_NODES, MIRROR_EN)
    assert len(problems) == 1 and problems[0].startswith("ThemePack .:") and "THEME ?PACK" in problems[0]


MODE = {"template": r"<<A:mode>>.*[:：]\s*[Oo0]N\b", "screen": "<<A:mode>> ON"}


def test_an_entry_with_a_screen_text_checks_the_base_expected_against_that_text():
    # the key holds the label; ON is what the entry page adds to it
    table = {"nodes": {"ParallelModeOn": {".": MODE}}}
    assert pz.english_problems(table, MIRROR_NODES, MIRROR_EN) == []
    wrong = {"nodes": {"ParallelModeOn": {".": {**MODE, "screen": "<<A:mode>> OFF"}}}}
    problems = pz.english_problems(wrong, MIRROR_NODES, MIRROR_EN)
    assert len(problems) == 1 and "ParallelModeOn ." in problems[0] and "OFF" in problems[0]


def test_an_entry_with_a_screen_text_makes_its_template_into_the_layer():
    table = {"nodes": {"ParallelModeOn": {".": MODE}}}
    assert pz.layer(table, MIRROR_NODES, MIRROR_ZH) == {"ParallelModeOn": {"expected": r"平行叠加模式.*[:：]\s*[Oo0]N\b"}}


def test_the_keys_of_an_entry_with_a_screen_text_are_the_keys_the_table_names():
    table = {"nodes": {"ParallelModeOn": {".": MODE}, "ThemePack": {".": "<<A:pack>>"}}}
    assert pz.table_keys(table) == ["A:mode", "A:pack"]


def test_the_chinese_label_with_its_leading_icon_and_its_full_width_colon_reads_as_the_node_expects():
    # the entry page on the PC (tests/screens/pc-zh-mirror-entry.png): an icon read as a letter, then the label, a full-width colon
    expected = pz.layer({"nodes": {"ParallelModeOn": {".": MODE}}}, MIRROR_NODES, MIRROR_ZH)["ParallelModeOn"]["expected"]
    assert re.search(expected, "C平行叠加模式：ON") and re.search(expected, "平行叠加模式: oN")
    assert not re.search(expected, "C平行叠加模式：OFF")


def test_a_screen_text_with_a_tail_key_is_an_error():
    table = {"nodes": {"ParallelModeOn": {".": {"template": "<<A:mode>>", "screen": "<<A:mode!A:pack>> ON"}}}}
    with pytest.raises(ValueError, match="tail"):
        pz.english_problems(table, MIRROR_NODES, MIRROR_EN)


# --- the Agent's half of the tables (#1014, ADR 0018) --------------------
# The Agent's half of the PC Simplified Chinese tables (#1014, ADR 0018): tools/pc_zh_agent.yaml and what tools/pc_zh_text.py
# writes from it, agent/cjk_fold.json and the Agent's keys of agent/game_text.json. No LLC download: the committed files are
# checked against the table and against OpenCC's tables, which the dev group installs.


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
        assert bool(keys[key].get("re")) == bool(entry.get("re")), key  # a `re: true` of the table is in the data (regenerate)
        assert keys[key]["zh_cn"] != keys[key]["en"] or "same" in entry or entry.get("zh") is None, key


def test_every_key_the_agent_asks_for_by_name_is_in_the_game_text_file():
    keys = pz.load_game_text()["keys"]
    asked = set()
    for path in (pz.REPO / "agent").glob("*.py"):
        asked |= set(re.findall(r"""(?:has_key|shows_key)\([^"'()]*(?:,\s*)?((?:"[\w.:]+"(?:,\s*)?)+)""", path.read_text(encoding="utf-8")))
        asked |= set(re.findall(r"""game_text\.(?:text|regex|fill|pattern)\(\s*"([\w.:]+)\"""", path.read_text(encoding="utf-8")))
    names = {n for group in asked for n in re.findall(r"[\w.:]+", group)}
    assert names and sorted(n for n in names if n not in keys) == []


def test_a_data_entry_must_read_in_an_event_hint_of_each_language():
    # #1017: an event option's hint is each event's own text, no key of the game's text files holds it
    table = {"keys": {"hint.check": {"data": "an event option's hint", "re": True, "en": r"\bcheck\b", "zh": "判定"}}, "misreads": {}}
    hints = {"en": ["Wrath Advantage check. Pass to gain a Burn E.G.O Gift."], "zh": ["暴怒优势判定 成功时，获得1件烧伤E.G.O饰品"]}
    assert pz.agent_problems(table, None, None, hints) == []
    assert pz.agent_entries(table, None) == {"hint.check": {"en": r"\bcheck\b", "zh_cn": "判定", "re": True}}
    assert pz.agent_sources(table) == []
    missing = pz.agent_problems({"keys": {"hint.check": {"data": "x", "re": True, "en": r"\bcheck\b", "zh": "战斗胜利后"}}}, None, None, hints)
    assert len(missing) == 1 and "战斗胜利后" in missing[0]
    assert pz.agent_problems({"keys": {"hint.x": {"data": "x", "en": "check"}}}, None, None, hints)  # no zh: a data entry names both


def test_the_hint_entries_read_in_the_event_data_of_each_language():
    # every hint key of the table matches at least one hint of the event table (English) and of the event text (LLC's)
    assert pz.agent_problems(pz.load_agent_table(), None, None) == []
    assert {k for k in pz.load_agent_table()["keys"] if k.startswith("hint.")} == {"hint.check", "hint.depending", "hint.battle", "hint.gift", "hint.gain"}


def test_the_keyword_keys_name_the_eleven_gift_keywords_in_the_game_text_file():
    keys = pz.load_game_text()["keys"]
    from settings import GIFT_KEYWORDS
    assert {k: keys[f"keyword.{k}"]["zh_cn"] for k in GIFT_KEYWORDS} == {
        "Burn": "烧伤", "Bleed": "流血", "Tremor": "震颤", "Rupture": "破裂", "Sinking": "沉沦", "Poise": "呼吸法", "Charge": "充能",
        "Slash": "斩击", "Pierce": "突刺", "Blunt": "打击", "Keywordless": "泛用"}
