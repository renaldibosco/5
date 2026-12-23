"""Optional: let a model write the cards, through any OpenAI-compatible endpoint (Sarathi, OpenAI, Ollama).

The model's cards are checked before they are used: each must quote its source from the notes,
so it cannot invent facts that are not in what the student wrote.
"""
from __future__ import annotations

import json
import os
import re

from .extract import Card

PROMPT = """You turn a student's notes into exam flashcards.
Write cards ONLY from facts stated in the notes. For each card give:
  topic (the nearest heading), kind (def, term, number, list or why), front (the question), back (the answer, short),
  source (the exact sentence from the notes it comes from, copied word for word).
Prefer questions an examiner would ask: definitions, differences, reasons ("why"), numbers, lists, steps.
Reply with JSON only: {"cards": [...]}"""


def available() -> bool:
    return bool(os.environ.get("PADI_LLM_BASE_URL") or os.environ.get("PADI_LLM_API_KEY"))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def cards_with_model(notes: str, http=None) -> list[Card]:
    import httpx

    url = os.environ.get("PADI_LLM_BASE_URL", "http://localhost:8080/v1").rstrip("/") + "/chat/completions"
    client = http or httpx.Client(timeout=120)
    r = client.post(url, headers={"authorization": f"Bearer {os.environ.get('PADI_LLM_API_KEY', '')}"},
                    json={"model": os.environ.get("PADI_MODEL", "smart"), "temperature": 0,
                          "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": notes[:60000]}]})
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0)) if m else {"cards": []}
    plain_notes = _norm(notes)
    out = []
    for c in data.get("cards", []):
        front, back, source = str(c.get("front", "")).strip(), str(c.get("back", "")).strip(), str(c.get("source", "")).strip()
        if not front or not back or not source or _norm(source) not in plain_notes:
            continue  # no quotable source in the notes: drop it
        kind = c.get("kind") if c.get("kind") in ("def", "term", "number", "list", "why") else "def"
        out.append(Card(str(c.get("topic") or "General")[:80], kind, front, back, source, str(c.get("term", ""))))
    return out
