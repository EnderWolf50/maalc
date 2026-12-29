"""The PC Simplified Chinese layer's pipeline file and the game text file the Agent reads, made from one table (#1013, ADR 0018).

Usage: uv run python tools/pc_zh_text.py [--release <tag>] [--unpack <dir>]  (default: the release the data files carry, the
client text under .local/unpack/)

The table, tools/pc_zh_table.yaml, is kept by hand: for each OCR node that changes language, the `expected` texts it reads
(a node's own, a sub-recognition's of all_of / any_of by its sub_name, a nested parameter's such as custom_action_param.next)
as a regex template over game text keys, or as language-free. A key is `<file stem>:<id>` of the game's text files: the
client's `EN_<stem>.json` and LLC's `LLC_zh-CN/<stem>.json`. Template syntax, in `<<...>>`:

    <<Stem:id>>        the key's text: its first line, its closing punctuation dropped, regex characters escaped, a space
                       any gap (`\\s*`), the game's `{0}` whatever it fills in (`.*?`)
    <<Stem:id#1>>      its second line (`#n`: line n)
    <<Stem:id!Other>>  what the key's text adds to Other's text (English tells `Retry` from `Retry Stage` by a look-ahead)

A slot's entry is a template, `{independent: why}`, or `{template: ..., screen: ...}`: the template, and the text the screen shows
in English as keys and letters (`<<Stem:id>> ON`: the label's key plus the value the key does not hold), which the base expected
is checked against in place of the keys one by one.

Everything else in a template is a regex as written. `confusions` maps a character to the characters the PC's OCR reads
for it on the stills (each from a #1011 read; a character with an entry becomes a class: `[关天]`).

The tool reads each key's Chinese from the pinned LLC release (llc_text.py's cache) and its English from the client text,
fails when a key's English does not read as the base node's `expected` (a season that rewords the English), and writes
  agent/game_text.json                           key -> {en, zh_cn}, for the Agent (#1014)
  tests/data/client_text.json                    the client's English of those keys: the test's own copy of it
  assets/resource/pc_zh_cn/pipeline/zh_cn.json   the layer: each changed node's fields, whole, over base and the PC layer
LLC is CC BY-NC-SA 4.0 (NOTICE.md); the files name the release.
"""

import argparse
import copy
import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "assets/resource/base/pipeline"
PC = REPO / "assets/resource/pc/pipeline"
LAYER_FILE = REPO / "assets/resource/pc_zh_cn/pipeline/zh_cn.json"
TABLE = REPO / "tools/pc_zh_table.yaml"
GAME_TEXT = REPO / "agent/game_text.json"
AGENT_TABLE = REPO / "tools/pc_zh_agent.yaml"
FOLD = REPO / "agent/cjk_fold.json"
SAMPLE = REPO / "tests/data/client_text.json"

KEY = re.compile(r"<<([^<>]+)>>")
REGEX_CHARS = re.compile(r"[.^$*+?()\[\]{}|\\/]")
CLOSING = re.compile(r"[\s。！？，、：；….!?,:;]+$")
NUMBER_OR_SPACE = re.compile(r"(\{\d\}|\s+)")
MARKUP = re.compile(r"<[^>]+>")


# --- text rules ------------------------------------------------------------------------------------------------------

def _line(text, number=0):
    lines = MARKUP.sub("", text).split("\n")
    return lines[number].strip() if number < len(lines) else ""


def _escape(char, confusions):
    if char in confusions:
        return "[" + char + confusions[char] + "]"
    return REGEX_CHARS.sub(lambda m: "\\" + m[0], char)


def fragment(text, confusions=None):
    """One line of game text as a regex: closing punctuation dropped (OCR drops or swaps it), a value slot (`{0}`: a floor, a size such as 2.36 GB) `.*?`, a space
    any gap, each character of `confusions` a class, the rest escaped."""
    confusions = confusions or {}
    out = []
    for part in NUMBER_OR_SPACE.split(CLOSING.sub("", text)):
        if re.fullmatch(r"\{\d\}", part):
            out.append(r".*?")
        elif part.isspace():
            out.append(r"\s*")
        else:
            out.append("".join(_escape(c, confusions) for c in part))
    return "".join(out)


def parse_key(reference):
    """(key, line, tail_of) of a `<<...>>` reference: `Stem:id`, `Stem:id#1`, `Stem:id!Other`."""
    key, _, tail_of = reference.partition("!")
    key, _, number = key.partition("#")
    return key, int(number or 0), tail_of or None


def render(template, texts, confusions=None):
    """A template's regex with each `<<key>>` filled from `texts` (key -> text)."""
    def fill(match):
        key, number, tail_of = parse_key(match[1])
        if key not in texts:
            raise KeyError(key)
        text = _line(texts[key], number)
        if tail_of:
            if tail_of not in texts:
                raise KeyError(tail_of)
            head = _line(texts[tail_of])
            if not text.startswith(head):
                raise ValueError(f"{key}: the text {text!r} does not start with {tail_of}'s {head!r}")
            text = text[len(head):]
        return fragment(text, confusions)
    return KEY.sub(fill, template)


def render_plain(screen, texts):
    """A screen text with each `<<key>>` replaced by the key's text (its line, trailing space dropped), not as a regex."""
    def fill(match):
        key, number, tail_of = parse_key(match[1])
        if tail_of:
            raise ValueError(f"{match[0]}: a screen text names whole keys, not a tail")
        return _line(texts[key], number)
    return KEY.sub(fill, screen)


# --- the pipeline ----------------------------------------------------------------------------------------------------

def load_pipeline(folder):
    nodes = {}
    for path in sorted(folder.glob("*.json")):
        lines = path.read_text(encoding="utf-8").splitlines()
        nodes |= json.loads("\n".join(ln for ln in lines if not ln.strip().startswith("//")))
    return nodes


def effective_nodes():
    """The nodes of a PC run before the Chinese layer: base, each field a PC layer node writes replacing base's."""
    nodes = load_pipeline(BASE)
    for name, spec in load_pipeline(PC).items():
        nodes[name] = {**nodes.get(name, {}), **spec}
    return nodes


def slots(spec, path=""):
    """(path, expected) of every OCR `expected` in a node: "." the node's own, `all_of.<sub_name>` (or `[i]`) a sub-recognition's,
    `custom_action_param.next` a nested parameter's."""
    if isinstance(spec, dict):
        expected = spec.get("expected")
        if isinstance(expected, list):
            raise TypeError(f"{path or '.'}: a list of expected texts is not handled")
        if isinstance(expected, str):
            yield (path or "."), expected
        for key, value in spec.items():
            if key != "expected":
                yield from slots(value, f"{path}.{key}" if path else key)
    elif isinstance(spec, list):
        for i, item in enumerate(spec):
            if isinstance(item, dict):
                yield from slots(item, f"{path}.{item.get('sub_name', f'[{i}]')}")


def _holder(spec, path):
    """The dict that holds the `expected` at `path`."""
    cur = spec
    for part in ([] if path == "." else path.split(".")):
        if isinstance(cur, list):
            cur = next((x for i, x in enumerate(cur) if isinstance(x, dict) and x.get("sub_name", f"[{i}]") == part), None)
        else:
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur is None:
            raise ValueError(f"no expected at {path}")
    return cur


def has_english(expected):
    """An expected with a letter outside its regex syntax (an escape such as \\d, a group such as (?i)): English text."""
    bare = re.sub(r"\\.", "", expected)
    bare = re.sub(r"\(\?[a-zA-Z:!=<]*", "(", bare)
    return bool(re.search(r"[A-Za-z]", bare))


# --- the table -------------------------------------------------------------------------------------------------------

def load_table():
    return yaml.safe_load(TABLE.read_text(encoding="utf-8"))


def template_of(entry):
    """The template of a table entry: the string itself, or the `template` of a `{template, screen}` entry; none for `{independent}`."""
    if isinstance(entry, dict):
        entry = entry.get("template")
    return entry if isinstance(entry, str) else None


def table_keys(table):
    """Every game text key the table's templates and screen texts name (a tail's too), sorted."""
    keys = set()
    for entries in table["nodes"].values():
        for entry in entries.values():
            parts = [template_of(entry) or "", entry.get("screen", "") if isinstance(entry, dict) else ""]
            for match in KEY.finditer(" ".join(parts)):
                key, _, tail_of = parse_key(match[1])
                keys |= {key, tail_of} - {None}
    return sorted(keys)


def untabled(table, spec, node):
    """The English `expected` of a node the table has no entry for."""
    entries = table["nodes"].get(node, {})
    return [(p, e) for p, e in slots(spec) if has_english(e) and p not in entries]


def unlisted(table, nodes):
    """The English expected texts that are on neither the table nor the pending list, as `Node path: 'expected'`."""
    return [f"{n} {p}: {e!r}" for n, spec in nodes.items() if n not in table["pending"] for p, e in untabled(table, spec, n)]


def layer(table, nodes, texts, confusions=None):
    """The layer: for each node the table translates, the top-level fields that hold a translated expected, whole."""
    out = {}
    for node, entries in table["nodes"].items():
        if node not in nodes:
            raise ValueError(f"{node}: not a node of base or the PC layer")
        spec = copy.deepcopy(nodes[node])
        have = dict(slots(nodes[node]))
        fields = set()
        for path, entry in entries.items():
            if path not in have:
                raise ValueError(f"{node}: no expected at {path}")
            if template_of(entry):
                _holder(spec, path)["expected"] = render(template_of(entry), texts, confusions)
                fields.add("expected" if path == "." else path.split(".")[0])
        if fields:
            out[node] = {field: spec[field] for field in spec if field in fields}
    return out


def _reads(pattern, text):
    """Whether `pattern` finds `text`, or `text` in capitals: the game draws some labels (THEME PACK, VICTORY) in capitals from a
    mixed-case string, and the base expected is written for the screen."""
    return bool(re.search(pattern, text) or re.search(pattern, text.upper()))


def english_problems(table, nodes, english):
    """Where a key's English text does not read as the base node's expected: the base's regex must find the text (its `{0}`
    a number). A key that names a tail (`!`) stands for what the regex must not read: neither the base nor the template may match it.
    An entry with a `screen` text is checked against that text, the keys filled in, as a whole."""
    problems = []
    plain = {k: re.sub(r"\{\d\}", "1", v) for k, v in english.items()}
    for node, entries in table["nodes"].items():
        have = dict(slots(nodes[node]))
        for path, entry in entries.items():
            template = template_of(entry)
            if not template:
                continue
            as_english = render(template, plain)
            if isinstance(entry, dict) and "screen" in entry:
                text = render_plain(entry["screen"], plain)
                if not _reads(have[path], text):
                    problems.append(f"{node} {path}: base expected {have[path]!r} does not match the screen text {text!r}")
                elif not _reads(as_english, text):
                    problems.append(f"{node} {path}: the template read in English, {as_english!r}, does not match the screen text {text!r}")
                continue
            for match in KEY.finditer(template):
                key, number, tail_of = parse_key(match[1])
                text = re.sub(r"\{\d\}", "1", _line(english[key], number))
                if tail_of:  # a text the regex must not read: neither the base nor the template in English may
                    if _reads(have[path], text) or _reads(as_english, text):
                        problems.append(f"{node} {path}: {key}, {text!r}, is a text the expected must not read, and one of them does")
                elif not _reads(have[path], text):
                    problems.append(f"{node} {path}: base expected {have[path]!r} does not match the client's text of {key}, {text!r}")
                elif not _reads(as_english, text):
                    problems.append(f"{node} {path}: the template read in English, {as_english!r}, does not match {key}, {text!r}")
    return problems


# --- the glyph fold (#1014) --------------------------------------------------------------------------------------------

def _opencc_dictionary(name):
    """{character: its first replacement} of one of OpenCC's one-character dictionaries (`from<TAB>to [to ...]`)."""
    import opencc

    path = Path(opencc.__file__).parent / "dictionary" / f"{name}.txt"
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        head, _, tails = line.partition("\t")
        if len(head) == 1 and tails and len(tails.split()[0]) == 1:
            out[head] = tails.split()[0]
    return out


def simplify_map():
    """Each Traditional character (Taiwan's and Hong Kong's variant glyphs too) -> its Simplified one, from OpenCC's dictionaries
    TSCharacters, TWVariantsRev and HKVariantsRev; the characters that stay themselves are left out."""
    to_simplified = _opencc_dictionary("TSCharacters")
    standard = {**_opencc_dictionary("HKVariantsRev"), **_opencc_dictionary("TWVariantsRev")}
    out = {}
    for char in sorted(set(to_simplified) | set(standard)):
        folded = to_simplified.get(standard.get(char, char), standard.get(char, char))
        if folded != char:
            out[char] = folded
    return out


def load_agent_table():
    return yaml.safe_load(AGENT_TABLE.read_text(encoding="utf-8"))


def misread_map(agent_table):
    """read character -> the character the text has, from the Agent table's `misreads`."""
    return {read: entry["is"] for read, entry in agent_table["misreads"].items()}


def confusions(table, agent_table):
    """character -> the characters the PC's OCR reads for it: the table's own `confusions`, plus each `misreads` entry of the Agent
    table turned round (the OCR read `天` where the text has `关`: `关` -> `天`). One list of measured misreads, two readers (#1010)."""
    out = dict(table.get("confusions") or {})
    for read, is_ in misread_map(agent_table).items():
        if read not in out.get(is_, ""):
            out[is_] = out.get(is_, "") + read
    return out


def misread_problems(agent_table):
    """Where a `misreads` entry does not say what it claims: `as` is `word` with the one character `read` where `is` is, and the
    two folds do not meet (a misread is folded after the script, so it may not be a Traditional character, and its target may not
    be one that is folded again)."""
    problems = []
    simplify = simplify_map()
    reads = agent_table["misreads"]
    for read, entry in reads.items():
        word, seen = entry["word"], entry["as"]
        differs = [(a, b) for a, b in zip(word, seen) if a != b]
        if len(word) != len(seen) or differs != [(entry["is"], read)]:
            problems.append(f"{read}: {seen!r} is not {word!r} with {read} for {entry['is']}")
        if read in simplify:
            problems.append(f"{read}: a Traditional character is folded in its script, not as a misread")
        if entry["is"] in reads or entry["is"] in simplify:
            problems.append(f"{read}: its target {entry['is']} is folded again")
    return problems


def fold_text(simplify, misreads):
    note = ("What ocrtext folds a CJK character to before a comparison (#1014). simplify: a Traditional character (Taiwan's and Hong "
            "Kong's variants too) to its Simplified one, written from OpenCC's TSCharacters, TWVariantsRev and HKVariantsRev "
            "dictionaries (OpenCC, Apache License 2.0; see NOTICE.md); the Agent reads this file and not OpenCC. misreads: a "
            "character the OCR read for another on the PC's Simplified Chinese screens, to the one the screen has (tools/pc_zh_agent.yaml "
            "keeps the evidence). Written by tools/pc_zh_text.py.")
    def rows(table):
        return ",\n".join(f"    {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(table.items()))
    return ("{\n" + f'  "note": {json.dumps(note)},\n  "simplify": {{\n{rows(simplify)}\n  }},\n  "misreads": {{\n{rows(misreads)}\n  }}\n' + "}\n")


# --- the Agent's keys (#1014) ------------------------------------------------------------------------------------------

def agent_sources(agent_table):
    """The game text keys (`Stem:id`) the Agent's entries take their Chinese from, sorted."""
    return sorted({e["from"] for e in agent_table["keys"].values() if "from" in e})


def event_hints():
    """{"en", "zh"}: every event option's hint, the client's English (data/event_table.json) and LLC's Simplified Chinese
    (data/event_text.json's `hint_cn`), for the entries of the table that no game text key holds."""
    data = REPO / "assets/resource/base/data"
    table = json.loads((data / "event_table.json").read_text(encoding="utf-8"))
    text = json.loads((data / "event_text.json").read_text(encoding="utf-8"))["events"]
    return {"en": [o["hint"] for part in ("events", "pages") for e in table[part] for o in e["options"] if o["hint"]],
            "zh": [o["hint_cn"] for e in text.values() for o in e["options"] if o.get("hint_cn")]}


def _plain(text):
    """A game text as the screen shows it: no rich text tags, its lines joined by a space."""
    return " ".join(MARKUP.sub("", text).split())


def _agent_ocrtext():
    """agent/ocrtext.py, the Agent's own comparison (the tool checks a key's text the way the Agent reads it)."""
    import sys

    agent = str(REPO / "agent")
    if agent not in sys.path:
        sys.path.insert(0, agent)
    import ocrtext

    return ocrtext


def agent_entries(agent_table, zh):
    """key -> {en, zh_cn} of the Agent's entries; `zh` is key -> LLC's Chinese text of each `from`. The Chinese: the entry's `zh` part,
    else the whole text without its tags and its closing punctuation; `same` entries give one string for both, `data` entries
    (an event option's hint, which no game text key holds) their own `en` and `zh`."""
    out = {}
    for key, entry in agent_table["keys"].items():
        if "same" in entry:
            out[key] = {"en": entry["same"], "zh_cn": entry["same"]}
        elif "data" in entry:
            out[key] = {"en": entry["en"], "zh_cn": entry["zh"]}
        else:
            out[key] = {"en": entry["en"], "zh_cn": entry.get("zh") or CLOSING.sub("", _plain(zh[entry["from"]]))}
        if entry.get("re"):
            out[key]["re"] = True  # the data says it: game_text.text refuses a pattern, game_text.regex a literal
    return out


def agent_problems(agent_table, en, zh=None, hints=None):
    """Where an Agent entry does not read in the game's text: its `en` (and its `zh`, when `zh` is given) must be in the text of
    `from` as ocrtext compares (a regex: it must match); `en` is the client's English, `zh` LLC's Chinese (key -> text). A `data`
    entry must read (a regex: match) in at least one of `hints`, the event options' hints of each language (event_hints)."""
    ocr = _agent_ocrtext()
    problems = []
    for key, entry in agent_table["keys"].items():
        if "same" in entry:
            problems += [f"{key}: a `same` entry needs a `why`"] if not entry.get("why") else []
            continue
        if "data" in entry:
            hints = hints or event_hints()
            for language, wanted in (("en", entry.get("en")), ("zh", entry.get("zh"))):
                if not wanted:
                    problems.append(f"{key}: a data entry needs its `{language}`")
                    continue
                shown = ocr.fold(wanted)  # the Agent compares folded text with a folded pattern
                reads = (lambda h: re.search(shown, ocr.normalize(h), re.I)) if entry.get("re") else (lambda h: ocr.compact(wanted) in ocr.compact(h))
                if not any(reads(h) for h in hints[language]):
                    problems.append(f"{key}: the {language} text {wanted!r} reads in no event option's hint")
            continue
        for language, texts, wanted in (("en", en, entry["en"]), ("zh", zh, entry.get("zh", ""))):
            if texts is None or (language == "zh" and not wanted):
                continue
            text = _plain(texts[entry["from"]])
            if entry.get("re"):
                shown = ocr.normalize(re.sub(r"\{\d\}", "1", text))
                if not re.search(wanted, shown, re.I):
                    problems.append(f"{key}: the {language} pattern {wanted!r} does not match {entry['from']}, {text!r}")
            elif ocr.compact(wanted) not in ocr.compact(text):
                problems.append(f"{key}: {wanted!r} is not in the {language} text of {entry['from']}, {text!r}")
        if entry.get("re") and not entry.get("zh"):
            problems.append(f"{key}: a regex entry needs its `zh`")
    return problems


# --- the files -------------------------------------------------------------------------------------------------------

def load_game_text():
    return json.loads(GAME_TEXT.read_text(encoding="utf-8"))


def zh_texts(game):
    return {k: v["zh_cn"] for k, v in game["keys"].items()}


def load_layer():
    lines = LAYER_FILE.read_text(encoding="utf-8").splitlines()
    return json.loads("\n".join(ln for ln in lines if not ln.strip().startswith("//")))


def layer_text(layer_nodes, release):
    header = ("// The PC Simplified Chinese layer (#1013, ADR 0018). Generated by tools/pc_zh_text.py from tools/pc_zh_table.yaml: do not edit.\n"
              f"// Chinese text: the Localize Limbus Company release {release} (LLC_zh-CN), CC BY-NC-SA 4.0 (see NOTICE.md).\n"
              "// A node here writes the fields that hold a changed expected, whole; MaaFramework merges them over base and the PC layer by field.\n")
    return header + json.dumps(layer_nodes, ensure_ascii=False, indent=4) + "\n"


def game_text_text(keys, release, client):
    from llc_text import credit
    head = {"note": ("Game text by key (`<file stem>:<id>` of the game's text files): the client's English "
                     f"(EN_<stem>.json, game client {client}) and the Localize Limbus Company release's Simplified Chinese "
                     "(LLC_zh-CN/<stem>.json, as the PC client shows it: not converted). The keys with a colon are the ones "
                     "tools/pc_zh_table.yaml names; the others (`shop.leave`) are the Agent's, from tools/pc_zh_agent.yaml: their English "
                     "is what the Agent matched before the keys existed, their Chinese the part of LLC's text it matches; a key with `\"re\": true` holds regexes (read it with regex()). Chinese text "
                     "licensed CC BY-NC-SA 4.0 (see NOTICE.md). Written by tools/pc_zh_text.py."),
            "client": client, **credit(release)}
    rows = ",\n".join(f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(keys.items()))
    lines = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in head.items())
    return "{\n" + lines + ',\n  "keys": {\n' + rows + "\n  }\n}\n"


def sample_text(english, client):
    rows = ",\n".join(f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(english.items()))
    note = ("The client's English text of the keys tools/pc_zh_table.yaml names and the `from` keys of tools/pc_zh_agent.yaml, copied from its EN_<stem>.json files: what "
            "tests/test_pc_zh_text.py reads the base nodes' expected texts against. Written by tools/pc_zh_text.py.")
    return "{\n" + f'  "note": {json.dumps(note)},\n  "client": {json.dumps(client)},\n  "text": {{\n' + rows + "\n  }\n}\n"


def _texts_of(rows_of, keys):
    """key -> text, from `rows_of(stem)` (id -> text); a key the source lacks stops the tool."""
    out, cache = {}, {}
    for key in keys:
        stem, _, ident = key.partition(":")
        rows = cache.setdefault(stem, rows_of(stem))
        if ident not in rows:
            raise ValueError(f"{key}: not in the source")
        out[key] = rows[ident]
    return out


def main():
    import llc_text
    from game_data import unpack_client
    from local_dir import local_dir

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", default=llc_text.current_release(), help="the LLC release tag; default: the one the data files carry")
    parser.add_argument("--unpack", type=Path, default=None, help="the client text folder; default: .local/unpack/")
    args = parser.parse_args()
    unpack = args.unpack or local_dir("unpack")
    table, nodes = load_table(), effective_nodes()
    agent = load_agent_table()
    keys = table_keys(table)
    every = sorted(set(keys) | set(agent_sources(agent)))
    z = llc_text.release_zip(args.release)
    zh = _texts_of(lambda stem: {x["id"]: x.get("content", x.get("name")) for x in llc_text.read(z, stem + ".json")}, every)
    english_dir = unpack / "raw/Localize/en"
    en = _texts_of(lambda stem: {x["id"]: x.get("content", x.get("name")) for x in json.loads(
        (english_dir / f"EN_{stem}.json").read_text(encoding="utf-8-sig"))["dataList"]}, every)
    failed = [(why, found) for why, found in (
        ("the client's English no longer reads as the base nodes' expected", english_problems(table, nodes, en)),
        ("an Agent entry of tools/pc_zh_agent.yaml does not read in the game's text", agent_problems(agent, en, zh)),
        ("a misread of tools/pc_zh_agent.yaml is not what it says", misread_problems(agent))) if found]
    if failed:
        raise SystemExit("\n".join(f"{why}:\n" + "\n".join(found) for why, found in failed))
    client = unpack_client(unpack)
    made = layer(table, nodes, zh, confusions(table, agent))
    entries = agent_entries(agent, zh)
    if clash := sorted(set(entries) & set(keys)):
        raise SystemExit(f"an Agent key is a game text key too: {clash}")
    GAME_TEXT.write_text(game_text_text({**{k: {"en": en[k], "zh_cn": zh[k]} for k in keys}, **entries}, args.release, client), encoding="utf-8")
    SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    SAMPLE.write_text(sample_text(en, client), encoding="utf-8")
    LAYER_FILE.write_text(layer_text(made, args.release), encoding="utf-8")
    FOLD.write_text(fold_text(simplify_map(), misread_map(agent)), encoding="utf-8")
    print(f"release {args.release}, client {client}: {len(keys)} keys, {len(made)} nodes in the layer")


if __name__ == "__main__":
    main()
