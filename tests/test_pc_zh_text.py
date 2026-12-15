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
    import re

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
