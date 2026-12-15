"""Event, reward card and gift decisions, free of MaaFramework (docs/spec/03-decisions.md sections 10-12).

event_actions.py reads the pages and taps; everything here is plain data in, plain data out.
"""

import re
from difflib import SequenceMatcher
from typing import NamedTuple

import game_text
from gift_cells import name_id
from gift_search import select_count
from names import chinese
from ocrtext import compact, fold, has_key, normalize
from run_start import match_name
from settings import GIFT_KEYWORDS

ODDS = ("odds.very_low", "odds.low", "odds.normal", "odds.high", "odds.very_high")  # game text keys, the worst first
GIFT_SCORE = {"pack-want": 9, "want": 6, "material": 5.5, "main": 3, "other": 2, "owned": 0}  # by category (#416)
WANT_CLASSES = ("pack-want", "want", "material")  # gifts.want_kind's classes, scored in GIFT_SCORE (#416)
TIER_STEP = 0.5  # a main or other gift's score per tier above I (#381)
UNREAD_LEVELS = 2  # an Enemy Level Up badge that does not read counts as +2, the most seen live (#381)
KEYWORDS = tuple(GIFT_KEYWORDS)
REST = (4, True)  # _rank of the rest (level 5 of spec 03 section 10): screen order, the main keyword no tie-break


def pick_choice(options, keyword, override=None, closed=(), event=None):
    """Index of the event option to take (spec 03 section 10), or None when every option is closed: choice_plan's, with no gift wanted.

    options are each option's OCR text (its line plus the hint under it); closed are the indices that
    cannot be taken (greyed out, or a tap left the page as it was). Among the rest an override's option
    text wins when it matches. Then AALC's order (#233): ??? / random > direct gain > advantage check
    (pass to gain) > "gain ... depending on ..." > the rest; inside a tier an option with a main-keyword gift
    first, then the screen order. With the event's table options (match_event) each option is ranked by its
    own entry, found by its texts; an option no entry matches (or no table at all) is ranked by its hint.
    """
    return choice_plan(options, keyword, override, closed, event)[0]


def choice_plan(options, keyword, override=None, closed=(), event=None, want=None):
    """(index of the option to take, whether its check goes to the lowest-odds sinner) (spec 03 section 10, #420).

    See rank_event_choice for the ranking rules.
    """
    plan = rank_event_choice(options, keyword, override, closed, event, want)
    return plan.index, plan.lowest


class EventChoice(NamedTuple):
    index: int | None
    lowest: bool
    demoted: tuple[int, ...]


def rank_event_choice(options, keyword, override=None, closed=(), event=None, want=None, avoid=()):
    """Rank as in pick_choice, promoting options with a wanted gift (#420).

    `want(gift_id)` is "pack-want", "want", "material", "owned" or None (actions.want_of). Compare the best
    wanted gift's score first, then the ordinary levels and screen order. Send the lowest-odds sinner when
    the best wanted gift only comes from a failed check. If passing gives any gift ID in `avoid`, check
    for a fail-only target without counting those avoided pass gifts. Such an option uses ordinary
    ranking and checker selection. `demoted` holds those options' indices.
    Options giving only owned gifts rank as the rest (#623). An override's option wins over all of it.
    """
    open_ = [i for i in range(len(options)) if i not in closed]
    if override:
        for i in open_:
            if compact(override) in compact(options[i]):
                return EventChoice(i, False, ())
    entries = {i: _entry(options[i], event) if event else None for i in open_}
    wanted = {}
    demoted = []
    for i, entry in entries.items() if want else ():
        avoided_pass = {g for g, how in (entry or {}).get("gift_ids", ()) if how == "check_pass" and g in avoid}
        if avoided_pass:
            # A shared list can mark an avoided pass gift as wanted. It must not mask the fail-only target.
            _, fail_only = _wanted(entry, want, exclude=avoided_pass) or (0, False)
            if fail_only:
                demoted.append(i)
                continue
        if (wanted_rank := _wanted(entry, want)) is not None:
            wanted[i] = wanted_rank

    def rank(i):
        return REST if want and _all_owned(entries[i], want) else _rank(options[i], entries[i], keyword)
    best = min(open_, key=lambda i: (wanted.get(i) is None, -(wanted[i][0] if wanted.get(i) else 0), *rank(i), i), default=None)
    return EventChoice(best, bool(wanted.get(best) and wanted[best][1]), tuple(demoted))


def _all_owned(entry, want):
    """Whether a table option gives gifts (gift_ids) and the run holds every one of them (want "owned", #623)."""
    ids = [g for g, _ in (entry or {}).get("gift_ids", ())]
    return bool(ids) and all(want(g) == "owned" for g in ids)


def _wanted(entry, want, exclude=()):
    """(score, fail only) of the best wanted gift a table option gives, or None: fail only when every way that gift is given is check_fail.

    Between equally wanted gifts one not only a failed check gives decides, whatever the table's order.
    """
    best = None
    for gift_id, _ in (entry or {}).get("gift_ids", ()):
        if gift_id in exclude:
            continue
        kind = want(gift_id)
        score = GIFT_SCORE.get(kind) if kind in WANT_CLASSES else None
        if score is not None:
            fail_only = {how for g, how in entry["gift_ids"] if g == gift_id} == {"check_fail"}
            if best is None or (score, not fail_only) > (best[0], not best[1]):
                best = (score, fail_only)
    return best


def _hint(key, text):
    """Whether an option's hint or OCR text shows the words of game text `key` (a regex, tools/pc_zh_agent.yaml `hint.*`): the
    English one as written, case folded; a Chinese one over the folded text with its spaces dropped (#1017)."""
    if chinese():
        return re.search(fold(game_text.regex(key)).casefold(), normalize(text).replace(" ", ""))
    return re.search(game_text.regex(key), text, re.I)


def _keyword(keyword, text):
    """Whether the keyword's word (`keyword.<name>` game text) shows in text."""
    if chinese():
        return re.search(re.escape(fold(game_text.text(f"keyword.{keyword}"))), normalize(text).replace(" ", ""))
    return re.search(rf"\b{keyword}\b", text, re.I)


def _gift(text):
    # A third option's hint may be cut off at the panel edge: "... Pass to gain a Sinking".
    if chinese():
        words = "|".join(re.escape(fold(game_text.text(f"keyword.{k}"))) for k in KEYWORDS)
        return _hint("hint.gift", text) or re.search(fold(game_text.regex("hint.gain")).casefold() + f"({words})", normalize(text).replace(" ", ""))
    return re.search(rf"{game_text.regex('hint.gift')}|{game_text.regex('hint.gain')}({'|'.join(KEYWORDS)})\b", text, re.I)


def _rank(text, entry, keyword):
    """(tier, 0 when the main keyword is in it) of an option: by its table entry, else by its OCR'd hint.

    Tiers: 0 ???, 1 direct gain, 2 check (pass to gain), 3 "gain ... depending on", 4 the rest. A battle and a
    gift only when a check fails have no AALC tier: the rest, where the main keyword is no tie-break. So is a
    random gain whose hint states its chance ("Select for a 50% chance to gain"): it is not AALC's ??? template.
    """
    if entry:
        kind = entry["kind"]
        main = any(k == keyword for k, _ in entry.get("gifts", ()))
        if kind == "direct" or (kind == "random" and "???" in normalize(entry["hint"])):
            return (0 if kind == "random" else 1), not main
        if kind in ("check", "followup"):  # AALC matches "Advantage check" before "Gain ... depending on"
            if _hint("hint.check", entry["hint"]):
                return 2, not main
            if _hint("hint.depending", entry["hint"]):
                return 3, not main
            return REST  # a hint with neither text (901061, 901023, 971088) matches no AALC template
        return REST
    main = bool(_keyword(keyword, text))
    if "???" in normalize(text):  # LLC prints it full width
        return 0, not main
    if not _gift(text) or _hint("hint.battle", text):
        return REST
    if _hint("hint.check", text):
        return 2, not main
    return (3 if _hint("hint.depending", text) else 1), not main


def _entry(text, event, min_ratio=0.8):
    """The table option an on-screen option is: its OCR text (option line + hint) against each entry's text + hint.

    The OCR may stop short (a hint cut off at the panel edge): it is held against as much of the entry,
    but must cover the option line. Ties go to the entry closest in length; a tie between entries of
    different outcomes (kind, gift keywords or gift ids: pooled pages 971098 and 971099, 971105 and 971107
    differ only in the id) is None, as is no entry close enough: the hint ranks that option then.
    """
    s = _key(text)
    scored = []
    for o in event:
        target = _key(o["text"] + o["hint"])
        if len(s) >= len(_key(o["text"])) and s:
            scored.append((SequenceMatcher(None, s, target[:len(s)]).ratio(), -abs(len(target) - len(s)), o))
    scored.sort(key=lambda t: t[:2], reverse=True)
    if not scored or scored[0][0] < min_ratio:
        return None
    best = scored[0]
    if any(t[:2] == best[:2] and _outcome(t[2]) != _outcome(best[2]) for t in scored[1:]):
        return None
    return best[2]


def _outcome(o):
    return o["kind"], sorted(map(tuple, o.get("gifts", ()))), sorted(map(tuple, o.get("gift_ids", ())))


def match_event(story, events, min_ratio=0.85):
    """The table options of the event whose story ends as the OCR'd story box does, or None (spec 03 section 10).

    events are data/event_table.json's: key = the story's last letters and digits (the box shows a long story's
    end). The longest key that matches wins; pages with the same key (several only say "What will you do?")
    are pooled, each on-screen option finding its own entry by its texts.
    """
    return [o for e in _story_events(story, events, min_ratio) for o in e["options"]] or None


def event_ids(story, events, min_ratio=0.85):
    """The ids of the table events match_event pools for the story."""
    return {e["id"] for e in _story_events(story, events, min_ratio)}


def _story_events(story, events, min_ratio):
    s = _key(story)
    hits = [e for e in events if s and SequenceMatcher(None, e["key"], s[-len(e["key"]):]).ratio() >= min_ratio]
    longest = max((len(e["key"]) for e in hits), default=0)
    return [e for e in hits if len(e["key"]) == longest]


def choice_open(image, y):
    """Whether the event option whose first line is at y (1280x720 BGR) can be taken: its frame is red-brown.

    Live 2026-10-17 (#34): in a boss's rounds of questions an answer taken in an earlier round turns grey
    (red - blue ~0) and a tap on it does nothing; open options read red - blue ~20 left of their text.
    """
    b, _, r = image[y - 5:y + 5, 700:728].reshape(-1, 3).mean(0)
    return bool(r - b > 10)


CHOICE_LIST_Y = (165, 512)  # the option list's view; options past it are cut off
CARD_GAP = 50  # px between two edges at most for a card's bottom and the next card's top: 17-21 apart (9 under a lit card), a card's own 100-121


def choice_cards(image):
    """Option frames top to bottom in the list's view as (top, bottom) y, None for an edge cut off (1280x720 BGR).

    Read down the frames' left edge at x 700. Two edges under CARD_GAP apart are a card's bottom and the next
    card's top; an edge alone in the view is a top when a double line (~9 px), a bottom when a single one (~3 px).
    The gap goes before the thickness: the card a drag lifts over glows orange, its bottom edge 12-13 px (#196).
    EventChoicesUsed.png: [(170, 302), (320, 452), (469, None)], the third cut at the bottom.
    """
    y0, y1 = CHOICE_LIST_Y
    bright = image[y0:y1, 700].astype(int).sum(1) > 200
    edges = []  # [first, last] bright rows, gaps up to 6 px joined
    for y in (y0 + i for i in range(len(bright)) if bright[i]):
        if edges and y - edges[-1][1] <= 6:
            edges[-1][1] = y
        else:
            edges.append([y, y])

    def is_top(k):
        first, last = edges[k]
        if k and first - edges[k - 1][1] < CARD_GAP:
            return True
        if k + 1 < len(edges):
            return edges[k + 1][0] - last >= CARD_GAP
        if k:
            return False  # the last edge, a card's height below another: that card's bottom
        return last - first >= 6  # alone in the view: a double line is a top

    cards = []
    for k, (first, last) in enumerate(edges):
        if is_top(k):
            cards.append((first, None))
        elif cards and cards[-1][1] is None and cards[-1][0] is not None:
            cards[-1] = (cards[-1][0], last + 1)
        else:
            cards.append((None, last + 1))
    return cards


def choice_scrollbar(image):
    """Whether the option list shows its scrollbar (a brown track right of the options): more options than fit."""
    b, _, r = image[215:445, 1203:1213].reshape(-1, 3).mean(0)
    return bool(r > 40 and r - b > 20)


def odds_rank(caption):
    """0 (Very Low) to 4 (Very High) for a skill-check caption; None when it reads as none of them."""
    c = compact(caption)
    if game_text.language() != "en":  # a word of its own for each level: the longest one the caption holds
        shown = [compact(game_text.text(k)) for k in ODDS]
        found = [i for i, t in enumerate(shown) if t in c]
        return max(found, key=lambda i: len(shown[i])) if found else None
    words = [game_text.text(k) for k in ODDS]  # very low, low, normal, high, very high
    c = re.sub(r"[^a-z]", "", c)  # OCR drops the space and may misread the tail ("Normat")
    word = words[4].removesuffix(words[3]).strip()  # "very"
    very = c.startswith(word)
    rest = c[len(word):] if very else c
    level = next((w for w in (words[3], words[1], words[2]) if rest[:2] == w[:2]), None)
    if level is None or (very and level == words[2]):
        return None
    return words.index(f"{word} {level}" if very else level)


def pick_checker(captions, skip=(), lowest=False):
    """Index into captions [(text, x)] of the sinner to take the check: best odds, leftmost; None when none read.

    skip: indices a tap did nothing on. lowest: the worst odds instead (a gift only a failed check gives, #420).
    """
    ranked = [(odds_rank(t), x, i) for i, (t, x) in enumerate(captions) if odds_rank(t) is not None and i not in skip]
    return min(ranked, key=lambda r: ((r[0] if lowest else -r[0]), r[1]))[2] if ranked else None


def card_type(text):
    """The reward card type its text stands for, or None (spec 03 section 11)."""
    if has_key(text, "card.starlight"):
        return "Starlight"
    if has_key(text, "card.resource"):
        return "E.G.O Resource"
    if has_key(text, "card.cost"):
        return "Cost & Keyword Gift Chance" if has_key(text, "card.gift", "card.chance") else "Cost"
    if has_key(text, "card.gift"):
        return "Random E.G.O Gift"
    return None


def pick_card(types, order, taken=()):
    """Index of the reward card to take, skipping taken: the first type in the team's order, else the leftmost."""
    left = [i for i in range(len(types)) if i not in taken]
    return min(left, key=lambda i: (order.index(types[i]) if types[i] in order else len(order), i))


def gift_kind(text, keyword, owned, avoid=()):
    """"main", "other", "owned" or "avoid" for a gift card's OCR text; avoid: gift names the team takes last (#90)."""
    if any(names_gift(text, name) for name in avoid):
        return "avoid"
    if owned:
        return "owned"
    # ponytail: keyword = its word anywhere in the card text; a Bleed gift that says "Slash Skill"
    # counts for a Slash team too. Read the keyword icon if that picks wrong gifts.
    return "main" if _keyword(keyword, text) else "other"


def names_gift(text, name, min_ratio=0.8):
    """Whether OCR text names the gift: the name's longest word shows in it, an OCR slip or two allowed."""
    word, key = compact(max(name.split(), key=len)), compact(text)
    return any(SequenceMatcher(None, key[i:i + len(word)], word).ratio() >= min_ratio
               for i in range(max(1, len(key) - len(word) + 1)))


# Effects on the enemy as a trial's line shows them (data/trials.yaml's keys), case folded: "Offense Level+3", "Max HP
# +7.5%", "Damage Taken -5%". Minus Coin Power comes with Plus Coin Power, the same number: coin is one of them.
NUMBER = r"\s*(\d+(?:\.\d+)?)"
EFFECTS = {"offense": r"offense level\s*\+" + NUMBER, "defense": r"defense level\s*\+" + NUMBER,
           "hp": r"(?<!boss )max hp\s*\+" + NUMBER + "%", "boss_hp": r"boss max hp\s*\+" + NUMBER + "%",
           "clash": r"clash power\s*\+" + NUMBER, "final": r"(?<!skill )final power\s*\+" + NUMBER,
           "base": r"base power\s*\+" + NUMBER, "coin": r"plus coin power\s*\+" + NUMBER,
           "taken": r"damage taken\s*[-−–]" + NUMBER + "%", "dealt": r"damage dealt\s*\+" + NUMBER + "%",
           "defskill": r"defense skill final power\s*\+" + NUMBER}


# The same lines as LLC prints them (Simplified, data/trial_text.json's desc_cn: tests/test_trials.py reads every trial's with these)
NUMBER_CN = r"(\d+(?:\.\d+)?)"
EFFECTS_CN = {"offense": "攻击等级\\+" + NUMBER_CN, "defense": "防御等级\\+" + NUMBER_CN,
              "hp": "(?<!战)体力上限\\+" + NUMBER_CN + "%", "boss_hp": "头目遭遇战体力上限\\+" + NUMBER_CN + "%",
              "clash": "拼点威力\\+" + NUMBER_CN, "final": "(?<!技能)最终威力\\+" + NUMBER_CN,
              "base": "基础威力\\+" + NUMBER_CN, "coin": "加算硬币威力\\+" + NUMBER_CN,
              "taken": "受到的伤害[-−–]" + NUMBER_CN + "%", "dealt": "造成的伤害\\+" + NUMBER_CN + "%",
              "defskill": "守备技能最终威力\\+" + NUMBER_CN}


def parse_effects(text):
    """{effect: number} an effect line reads as (data/trials.yaml's keys); an effect without its number is left out."""
    t = normalize(text)
    if chinese():
        t = t.replace(" ", "")
        return {k: float(m[1]) for k, p in EFFECTS_CN.items() if (m := re.search(p, t))}
    return {k: float(m[1]) for k, p in EFFECTS.items() if (m := re.search(p, t))}


def trials_of(table, pool):
    """{name: entry} of data/trials.yaml's trials the pick after the floor-`pool` boss draws from; every trial when the
    floor is unknown (None)."""
    return {n: t for n, t in table["trials"].items() if pool is None or t["pool"] == pool}


def read_trial(name, line, trials):
    """(trial, how) a card shows: its name's and its effect line's OCR held against trials, the pool's (spec 03 section 12).

    The effect line goes first ("effects"): a pool's trials differ in what they do, and a numeral slip in the name
    ("Growth I" for Growth II, #381) does not touch it. It names the trial with the same effects whose values agree most
    (Body Up II shows Max HP +10%, its static data 12.5%); none when a value is cut off or two agree as much. Then the
    name ("name"): found exactly, else by match_name, and dropped when its numeral is not the one read (Keen I is
    neither Keen II nor III). Neither: (None, None).
    """
    read = parse_effects(line)
    alike = sorted(((sum(abs(t["effects"][k] - v) < 1e-6 for k, v in read.items()), n)
                    for n, t in trials.items() if read and set(t["effects"]) == set(read)), reverse=True)
    if alike and alike[0][0] and (len(alike) == 1 or alike[1][0] < alike[0][0]):
        return alike[0][1], "effects"
    exact = {compact(n): n for n in trials}
    found = exact.get(compact(name)) or match_name(name, list(trials))
    if found and _numeral(found) == _numeral(name):
        return found, "name"
    return None, None


def _numeral(s):
    m = re.search(r"(?<![A-Za-z])([IVX]+)\s*$" if chinese() else r"\s([IVX]+)\s*$", s)
    return m[1] if m else ""


def scores(trials, model, coins=0, overrides=None):
    """{name: score in pt} of trials (spec 03 section 12): the table's, and past early_pools each Coin unit beyond the
    run's coin_budget at coin_over instead of coin_in; coins: the units the run's trials took so far. An override
    (settings trial_risk_overrides) replaces the score."""
    left = max(0, model["coin_budget"] - coins)
    out = {}
    for n, t in trials.items():
        coin = t["effects"].get("coin", 0) if t["pool"] > model["early_pools"] else 0
        out[n] = t["score"] + (model["coin_over"] - model["coin_in"]) * max(0, coin - left)
    return out | {n: v for n, v in (overrides or {}).items() if n in out}


def burden(score, levels, model):
    """What a card's trial costs in pt: its score and model["level"] per Enemy Level Up; levels None (unread) counts
    UNREAD_LEVELS."""
    return score + model["level"] * (UNREAD_LEVELS if levels is None else levels)


def gift_score(category, tier):
    """A gift card's worth by its category (spec 03 section 12): pack-want 9, want 6, material 5.5, main 3, other 2, owned 0,
    avoid 0 (ranked last anyway); main and other TIER_STEP more per tier above I (unread: I), the want classes never."""
    return GIFT_SCORE.get(category, 0) + (TIER_STEP * (tier - 1) if tier and category in ("main", "other") else 0)


ROMAN = ("I", "II", "III", "IV", "V")
TITLE_ROW = 8  # px: boxes whose tops are this near the topmost line's are one title (a name may come as two boxes)


class Card(NamedTuple):
    """One gift card of the choice page, what the pick and its log need (#418).

    kind: main, other, owned or avoid, the page's own reading; category: what the card scores as, kind or the want class
    (pack-want, want, material, #416; owned: a wanted gift the run holds, #623), None meaning kind; tier: on a boss
    page, from the matched gift's data or the numeral over the icon if unmatched, otherwise None; burden: its trial's
    cost in pt, None without trials; label: the gift's name, or the title as read when no gift matches; gift_id: None
    then; trial: the log's words for its trial.
    """
    kind: str
    tier: int | None
    burden: float | None
    label: str
    gift_id: int | None
    trial: str | None
    category: str | None = None


def category(kind, want):
    """A card's category (#416): avoid > owned (the card's Owned, or `want` "owned": the run holds it, #623) > the want
    class (pack-want, want, material) > main > other."""
    return kind if kind in ("avoid", "owned") or not want else want


def card_title(lines):
    """The title of a card from its [(y, OCR line)]: the topmost lines, joined in the order read (left to right) ("Owned" is no title)."""
    rows = [(y, t) for y, t in lines if compact(t) != compact(game_text.text("event.owned"))]
    if not rows:
        return ""
    top = min(y for y, _ in rows)
    return " ".join(t for y, t in rows if y < top + TITLE_ROW)


def card_gift(lines, ids):
    """The id of the gift a card is, by the whole of its title line against every gift's name (ids: {English name: id}), else None.

    The title line alone: not the description, and not the longest word of it, so a description that says "gift" is no
    gift named Gift (9764).
    """
    title = card_title(lines)
    return name_id(title, ids) if title else None


def card_line(card):
    """A card for the gifts: log: `<name>/<kind> gift <score>[ tier N][ trial <trial>] total <gift - trial>`."""
    shown = card.category or card.kind
    gift = gift_score(shown, card.tier)
    tier = f" tier {ROMAN[card.tier - 1]}" if card.tier else ""
    if card.burden is None:
        return f"{card.label}/{shown} gift {gift:g}{tier} total {gift:g}"
    return f"{card.label}/{shown} gift {gift:g}{tier} trial {card.trial} total {gift - card.burden:g}"


def rank_gifts(cards):
    """Card indexes best first (spec 03 section 12).

    cards are Cards, or (kind, tier, burden or None); score = gift_score(category) - burden, ties to the lighter burden, then the leftmost.
    Without trials (burden None) the gift score alone. An avoided gift comes after every other card: taken only to fill
    the count, rather than a random trial (#90).
    """

    def key(i):
        kind, tier, cost = cards[i][:3]
        shown = (cards[i].category if isinstance(cards[i], Card) else None) or kind
        return (kind == "avoid", -(gift_score(shown, tier) - (cost or 0)), cost or 0, i)

    return sorted(range(len(cards)), key=key)


def pick_gifts(ranked, read, tap, has_trials=False):
    """Tap gift cards best first until Select n/m is full (spec 03 section 12); the cards tapped, in order.

    read() gives the Select button's OCR text off the screen; tap(i) taps card i; has_trials: Mounting Trials hang under
    the cards. With several cards and no count read, it is read again. A button that reads "Select" alone on a page
    without trials shows no count: a lone card, or a page that takes one card, where a tap on another moves the pick to
    it (#494); the best card alone is tapped. Any other read without n/m is a count missed, and so is "Select" alone on
    a page with trials, where every page seen showed its count (#494): cards are tapped in order until it reads, every
    card when it never does (#81).
    """
    shown = read()
    if select_count(shown) is None and len(ranked) > 1:
        shown = read()
    if not has_trials and compact(shown) == compact(game_text.text("card.select")):
        tap(ranked[0])
        return ranked[:1]
    count = select_count(shown)
    taken = []
    for i in ranked:
        if count and count[0] >= count[1]:
            break
        tap(i)
        taken.append(i)
        now = select_count(read())
        if count and now and now[0] < count[0]:  # it was picked already: pick it again, go on to the next
            tap(i)
            now = select_count(read())
        count = now or count
    return taken


def _key(s):
    """Letters and digits of s, lower case, as tools/event_table.py keys the table; a Chinese run's, ocrtext.compact (names.event_table)."""
    return compact(s) if chinese() else re.sub(r"[^a-z0-9]", "", s.lower())
