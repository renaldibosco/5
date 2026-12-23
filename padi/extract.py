"""Notes in, cards out — without a model.

Markdown notes are read the way a student reads them: the headings are the topics, and from
each line it pulls what an examiner would ask:

  definition   "**Ribosome**: the site of protein synthesis…"  or  "Osmosis is the movement of…"
               → "What is meant by ‘Ribosome’?"  and the reverse, "Which term: the site of protein synthesis…?"
  key term     a **bold** term inside a sentence → a fill-in-the-blank
  number       "Prokaryotic ribosomes are 70S…" → the number blanked out
  list         "The stages of mitosis are:" + bullets → "List the 4 stages of mitosis"

Multiple-choice questions take their wrong answers from other terms in the same notes, nearest
topic first, so they are plausible.
"""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import asdict, dataclass, field

LEAD = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
BOLD_DEF = re.compile(r"^\*\*(?P<t>[^*]{2,70})\*\*\s*(?:[:–—]|\s-\s)\s*(?P<d>.{8,})$")
COLON_DEF = re.compile(r"^(?P<t>[A-Z][\w’'()/ ,-]{1,50}?)\s*[:–—]\s+(?P<d>.{12,})$")
IS_DEF = re.compile(r"^(?:An?\s+|The\s+)?(?P<t>[\w’'()/ -]{2,45}?)\s+(?:is|are)\s+(?P<d>(?:an?|the)\s+.{12,})$", re.I)
VERB_DEF = re.compile(r"^(?:An?\s+|The\s+)?(?P<t>[\w’'()/ -]{2,45}?)\s+(?:refers to|means|is defined as|is the term for|describes)\s+(?P<d>.{12,})$", re.I)
NUMBER = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?(?:\s?(?:S|%|°C|°F|nm|µm|um|mm|cm|m|kg|g|mg|µg|mL|ml|L|kDa|Da|bp|kb|Mb|million|billion|thousand))?)(?![\w])")
LIST_LEAD = re.compile(r"^(?P<lead>.{4,80}?)(?:\s+(?:are|include|includes|is))?\s*:\s*$")
CLAIM_DEF = re.compile(r"^(?P<the>The\s+)?(?P<t>\*\*[^*]{2,50}\*\*|[A-Za-z][\w’' -]{2,45}?)\s+(?P<v>states|proposes|describes|explains|says|suggests|predicts)\s+(?P<that>that\s+)?(?P<d>.{12,})$")
PERSON_VERBS = {"first", "stated", "proposed", "discovered", "showed", "found", "coined", "gave", "described", "extended", "named",
                "invented", "developed", "isolated", "introduced", "observed", "demonstrated", "won"}
YEAR = re.compile(r"^(1[5-9]\d\d|20\d\d)$")
STOPWORD_TERMS = {"this", "it", "they", "these", "there", "that", "which", "one", "each", "the", "an", "a", "examples", "example"}


@dataclass
class Card:
    topic: str
    kind: str          # def | reverse | term | number | list
    front: str
    back: str
    source: str
    term: str = ""
    id: str = ""
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.id:
            self.id = hashlib.sha1(f"{self.kind}|{self.front}|{self.back}".encode()).hexdigest()[:14]

    def as_dict(self):
        return asdict(self)


def _clean(s: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    return " ".join(s.replace("`", "").split())


def _plain(s: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*|\*(.+?)\*|_(.+?)_", lambda m: m.group(1) or m.group(2) or m.group(3), s)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z*“\"(])", text) if s.strip()]


def _ok_term(t: str) -> bool:
    t = t.strip().strip("*").strip()
    return 1 <= len(t.split()) <= 6 and t.lower() not in STOPWORD_TERMS and not re.match(r"^(it|this|they|these|there|that|he|she)\b", t, re.I)


def _definition(line: str) -> tuple[str, str] | None:
    for rx in (BOLD_DEF, COLON_DEF, VERB_DEF, IS_DEF):
        m = rx.match(line)
        if m:
            term, d = _plain(m.group("t")).strip(" :"), _plain(m.group("d")).strip()
            if rx is COLON_DEF and len(term.split()) > 4:
                continue
            if _ok_term(term) and len(d.split()) >= 3:
                return term, d.rstrip(".") + "."
    return None


def _blocks(md: str):
    """(topic, kind, text) for every paragraph sentence and bullet; kind is 'line' or 'bullet', plus list groups."""
    topic, path = "General", []
    lines = md.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        raw = lines[i].rstrip()
        m = re.match(r"^(#{1,4})\s+(.*)", raw)
        if m:
            level = len(m.group(1))
            path = path[: level - 1] + [_clean(m.group(2))]
            topic = path[-1] if len(path) == 1 else path[-1]
            i += 1
            continue
        if not raw.strip():
            i += 1
            continue
        if LEAD.match(raw):
            yield topic, "bullet", _clean(LEAD.sub("", raw))
            i += 1
            continue
        # a paragraph: join until a blank line, heading or bullet
        para = [raw.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not LEAD.match(lines[i]) and not re.match(r"^#{1,4}\s", lines[i]):
            para.append(lines[i].strip())
            i += 1
        text = _clean(" ".join(para))
        # "The stages of mitosis are:" followed by bullets
        if LIST_LEAD.match(text) and i < len(lines):
            j, items = i, []
            while j < len(lines) and (LEAD.match(lines[j]) or not lines[j].strip()):
                if lines[j].strip():
                    items.append(_clean(LEAD.sub("", lines[j])))
                elif items:
                    break
                j += 1
            if 2 <= len(items) <= 10 and all(len(_plain(x).split()) <= 7 for x in items):
                yield topic, "list", (LIST_LEAD.match(text).group("lead"), items)
                i = j
                continue
        for s in _sentences(text):
            yield topic, "line", s


def _person(term: str, definition: str) -> bool:
    words = term.split()
    return 2 <= len(words) <= 4 and all(w[:1].isupper() for w in words) and definition.split()[0].lower() in PERSON_VERBS


def cards_from_notes(md: str) -> list[Card]:
    cards: list[Card] = []
    seen_terms: set[str] = set()
    for topic, kind, text in _blocks(md):
        if kind == "list":
            lead, items = text
            lead_plain = re.sub(r"\s+(are|include|includes|is)$", "", _plain(lead).rstrip(":").strip(), flags=re.I)
            if lead_plain.lower().startswith("examples of"):
                front = f"Give {len(items)} examples of {lead_plain[12:]}."
            else:
                subject = re.sub(r"^the\s+", "", lead_plain, flags=re.I)
                front = f"List the {len(items)} {subject[0].lower() + subject[1:]}."
            cards.append(Card(topic, "list", front, "\n".join(f"• {_plain(x)}" for x in items), f"{lead} " + "; ".join(items)))
            continue
        line = text
        claim = CLAIM_DEF.match(line)
        if claim and _ok_term(_plain(claim.group("t"))):
            term = _plain(claim.group("t")).strip()
            base = {"states": "state", "proposes": "propose", "describes": "describe", "explains": "explain", "says": "say",
                    "suggests": "suggest", "predicts": "predict"}[claim.group("v")]
            d = _plain(claim.group("d")).rstrip(".")
            back = ("That " + d if claim.group("that") else d[0].upper() + d[1:]) + "."
            cards.append(Card(topic, "def", f"What does {'the ' if claim.group('the') else ''}{term} {base}?", back, _plain(line), term))
            seen_terms.add(term.lower())
            continue
        d = _definition(line)
        if d:
            term, definition = d
            key = term.lower()
            if key not in seen_terms:
                seen_terms.add(key)
                if _person(term, definition):
                    did = definition.rstrip(".")
                    cards.append(Card(topic, "def", f"What is {term} known for?", did[0].upper() + did[1:] + ".", _plain(line), term))
                    cards.append(Card(topic, "reverse", f"Who {did}?", term, _plain(line), term, extra={"person": True}))
                    continue
                cards.append(Card(topic, "def", f"What is meant by “{term}”?", definition[0].upper() + definition[1:], _plain(line), term))
                hidden = re.sub(re.escape(term), "____", definition, flags=re.I)
                cards.append(Card(topic, "reverse", f"Which term is this? {hidden[0].upper() + hidden[1:]}", term, _plain(line), term))
                continue
        bold = re.findall(r"\*\*([^*]{2,50})\*\*", line)
        if bold and len(_plain(line).split()) >= 6:
            term = bold[0]
            blank = _plain(line).replace(term, "_____", 1)  # blank after unmarking, so the underscores stay
            if "_____" in blank:
                cards.append(Card(topic, "term", f"Fill in the blank: {blank}", term, _plain(line), term))
                continue
        plain = _plain(line)
        nums = [n for n in NUMBER.findall(plain) if not YEAR.match(n) or len(plain.split()) >= 6]
        if nums and len(plain.split()) >= 6:
            n = nums[0]
            blank = plain.replace(n, "_____", 1)
            back = n if len(nums) == 1 else n
            cards.append(Card(topic, "number", f"Fill in the blank: {blank}", back, plain))
    # identical fronts can come from repeated notes: keep the first
    out, fronts = [], set()
    for c in cards:
        if c.front not in fronts:
            fronts.add(c.front)
            out.append(c)
    return out


def mcq(cards: list[dict], n: int = 10, seed: int | None = None, topic: str | None = None) -> list[dict]:
    """Four-option questions from definition cards: the definition, and four terms to choose from."""
    rng = random.Random(seed)
    defs = [c for c in cards if c["kind"] == "def" and c.get("term") and not c["front"].endswith("known for?")]
    pool = [c for c in defs if not topic or c["topic"] == topic]
    if len(defs) < 4 or not pool:
        return []
    rng.shuffle(pool)
    out = []
    for c in pool[:n]:
        others = [d for d in defs if d["term"].lower() != c["term"].lower()]
        # nearest first: same topic, then similar length
        others.sort(key=lambda d: (d["topic"] != c["topic"], abs(len(d["term"]) - len(c["term"])), rng.random()))
        wrong = [d["term"] for d in others[:3]]
        options = wrong + [c["term"]]
        rng.shuffle(options)
        hidden = re.sub(re.escape(c["term"]), "____", c["back"], flags=re.I)
        out.append({"card": c["id"], "topic": c["topic"], "question": hidden, "options": options, "answer": c["term"]})
    return out
