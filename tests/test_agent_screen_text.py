"""No English left in the Agent where it compares what the screen shows (#1014, ADR 0018).

The Agent matches the screen's text through `has`, `shows`, a regex over a read, or a comparison of a read with a word. Each of
those takes its words from game_text (`text(key)`), so the run's game language decides them; this test reads every agent module
and fails on an English word written into one of those places. What is left on EXEMPT is named, with why:

- language-free: the word is the same on every client (a digit, an icon's letters, a protocol word);
- name data (#1017): a name or description the Agent looks up in a data file (gifts, events, theme packs, trials, graces, reward
  cards), which the mirror's name lookups take from the data files' LLC text.
"""

import ast
import re
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parent.parent / "agent"
READERS = {"compact", "normalize", "text", "ocr"}  # what turns the screen into a string the Agent compares
KEY = re.compile(r"[a-z_]+\.[a-z_0-9]+")  # a game text key, for a parameter that takes one
WORD = re.compile(r"[A-Za-z]{3,}")  # an English word outside a regex's own syntax (\d, \s, (?i))

# (module, the literal as written): why it stays English
EXEMPT = {
    ("rewards.py", r"\bcheck\b"): "name data (#1017): an event option's hint, from the event table's text",
    ("rewards.py", r"\bdepending on\b"): "name data (#1017): an event option's hint",
    ("rewards.py", r"\bwin the battle|\d%\s*chance"): "name data (#1017): an event option's hint",
    ("rewards.py", "???"): "language-free: the game's own mark of a random option",
    ("rewards.py", r"E\.?\s*G\.?\s*O\b.*Gift|\bgain an? ("): "name data (#1017): an event option's hint, the gift it gives",
    ("rewards.py", r"\s([IVX]+)\s*$"): "language-free: the Roman numeral that ends a trial's name",
    ("recovery.py", r"mCurrentFocus=(?:null|Window\{\S+ \S+ ([^/\s}]+))"): "language-free: Android's dumpsys window, not the game's screen",
    ("run_start.py", " BokGak"): "name data (#1017): the line a theme pack's re-run copy shows, with its pack's name",
    ("run_start.py", "LIMBUS"): "name data (#1017): what a theme pack card shows besides its title (the logo)",
    ("run_start.py", "COMPANY"): "name data (#1017): the theme pack card's logo",
    ("run_start.py", "LIMBUS COMPANY"): "name data (#1017): the theme pack card's logo",
    ("run_start.py", "CAUTION"): "name data (#1017): the theme pack card's stamp",
    ("run_start.py", "CLEAR BONUS"): "name data (#1017): the theme pack card's caption",
}


def words(s):
    return WORD.search(re.sub(r"\\.", "", s))


KEYED = {"text", "fill", "pattern", "has_key", "shows_key"}  # game_text.text(key) and the callers that take a key: their string is a key, not a word


def call_name(call):
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def takes_a_key(call):
    f = call.func
    return call_name(call) in {"has_key", "shows_key"} or (
        isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "game_text" and f.attr in KEYED)


def strings(node):
    """Every string constant under node except a subscript's key (`spec["expected"]`) and a game text key
    (`game_text.text("shop.leave")`, `has_key(read, "shop.leave")`)."""
    skip = {id(n.slice) for n in ast.walk(node) if isinstance(n, ast.Subscript)}
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and takes_a_key(n):
            skip |= {id(x) for x in ast.walk(n)}
    return [n.value for n in ast.walk(node) if id(n) not in skip and isinstance(n, ast.Constant) and isinstance(n.value, str)]


def literals(node, names):
    """The strings under node, a module-level constant's by its name too."""
    out = strings(node)
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and n.id in names:
            out.extend(names[n.id])
    return out


def module_constants(tree):
    """{NAME: its strings} of the module's top-level assignments."""
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            if found := strings(n.value):
                out[n.targets[0].id] = found
    return out


def reads_screen(node):
    return any(isinstance(n, ast.Call) and call_name(n) in READERS for n in ast.walk(node))


def sites(path):
    """(line, literal) of each English literal where the module compares a read with a word."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = module_constants(tree)
    found = []

    def add(node, where, keyed=False):
        for lit in literals(where, names):
            if words(lit) and not (keyed and KEY.fullmatch(lit)):
                found.append((node.lineno, lit))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = call_name(node)
            if name == "has":
                for arg in node.args[1:]:
                    add(node, arg)
            elif name == "open_offer" and len(node.args) >= 3:  # takes the dialog title's key
                add(node, node.args[2], keyed=True)
            elif name == "shows" and len(node.args) >= 3:
                add(node, node.args[2])
            elif name in {"search", "match", "fullmatch", "findall", "finditer", "split"} and node.args and len(node.args) >= 2:
                if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "re":
                    add(node, node.args[0])
        elif isinstance(node, ast.Dict):  # a spec for gone(): {"roi": ..., "expected": regex}
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "expected":
                    add(node, v)
        elif isinstance(node, ast.FunctionDef):  # a default that names a word, as open_offer's title
            for arg, default in zip(reversed(node.args.args), reversed(node.args.defaults)):
                if arg.arg in {"title", "word", "label"}:
                    add(node, default, keyed=True)
        elif isinstance(node, ast.Compare) and len(node.comparators) == 1:
            left, right = node.left, node.comparators[0]
            if isinstance(node.ops[0], (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                for word_side, other in ((left, right), (right, left)):
                    if literals(word_side, names) and reads_screen(other):
                        add(node, word_side)
    return found


AGENT_MODULES = sorted(p for p in AGENT.glob("*.py") if p.name not in {"game_text.py", "ocrtext.py", "settings.py", "memlog.py", "resource_update.py", "resource_package.py"})


@pytest.mark.parametrize("path", AGENT_MODULES, ids=lambda p: p.name)
def test_no_english_is_written_where_the_agent_compares_the_screen(path):
    left = [(line, lit) for line, lit in sites(path) if (path.name, lit) not in EXEMPT]
    assert left == [], f"{path.name}: English where a read of the screen is compared; give it a key (agent/game_text.json, tools/pc_zh_agent.yaml)"


def test_every_exemption_still_names_a_literal_of_its_module():
    stale = [(m, lit) for (m, lit) in EXEMPT if lit not in {x for _, x in sites(AGENT / m)} and lit != "???"]
    assert stale == [], "an exemption nothing needs any more: delete it"


def found_in(tmp_path, source):
    path = tmp_path / "m.py"
    path.write_text(source, encoding="utf-8")
    return [lit for _, lit in sites(path)]


def test_the_scan_finds_an_english_word_in_each_place_the_agent_compares_the_screen(tmp_path):
    source = (
        "WORDS = ('Leave',)\n"
        "def f(read, image):\n"
        "    has(read, 'Confirm')\n"
        "    shows(context, image, 'Cancel')\n"
        "    re.search(r'Floor\\s*(\\d)', read)\n"
        "    compact(read) == 'retry'\n"
        "    has(read, *WORDS)\n"
    )
    assert found_in(tmp_path, source) == ["Confirm", "Cancel", r"Floor\s*(\d)", "retry", "Leave"]


def test_the_scan_lets_a_game_text_key_and_a_word_that_is_not_compared_pass(tmp_path):
    source = (
        "def f(read, image, spec):\n"
        "    has_key(read, 'shop.leave')\n"
        "    shows_key(context, image, 'shop.leave')\n"
        "    has(read, game_text.text('shop.leave'))\n"
        "    log('Confirm pressed')\n"
        "    spec['expected'] == compact(read)\n"
        "    re.search(r'\\d+\\s*/\\s*\\d+', read)\n"
    )
    assert found_in(tmp_path, source) == []


def test_the_scan_finds_a_word_in_a_gone_spec_a_title_default_and_an_open_offer_call(tmp_path):
    source = (
        "def f(context, slot, title='Purchase'):\n"
        "    gone(context, {'roi': R, 'expected': 'Choices'}, image)\n"
        "    Shop.open_offer(context, slot, 'Replace')\n"
    )
    assert sorted(found_in(tmp_path, source)) == ["Choices", "Purchase", "Replace"]
