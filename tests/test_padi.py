import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from padi import llm
from padi.app import create_app
from padi.extract import cards_from_notes, mcq
from padi.srs import DAY, State, review, strength
from padi.store import Store

NOTES = (Path(__file__).parent.parent / "examples" / "cell-biology.md").read_text(encoding="utf-8")


def by_front(cards, text):
    return next(c for c in cards if text in c.front)


def test_definitions_both_ways():
    cards = cards_from_notes(NOTES)
    c = by_front(cards, "“Osmosis”")
    assert c.kind == "def" and c.back.startswith("The movement of water across a selectively permeable membrane")
    r = by_front(cards, "Which term is this? The site of protein synthesis")
    assert r.back == "Ribosome" and "Ribosome" not in r.front


def test_people_theories_terms_numbers_and_lists():
    cards = cards_from_notes(NOTES)
    assert by_front(cards, "Who first described").back == "Robert Hooke"
    assert by_front(cards, "What does the cell theory state?").back.startswith("That all living things are made of cells")
    assert by_front(cards, "which supports the _____").back == "endosymbiotic theory"
    assert by_front(cards, "Prokaryotic ribosomes are _____").back == "70S"
    assert by_front(cards, "List the 4 stages of mitosis").back.split("\n") == ["• Prophase", "• Metaphase", "• Anaphase", "• Telophase"]
    assert by_front(cards, "Give 2 examples of prokaryotes").back == "• Bacteria\n• Archaea"
    assert len({c.front for c in cards}) == len(cards)


def test_no_junk_from_ordinary_sentences():
    cards = cards_from_notes("# Notes\n\nIt is a good idea to revise every day.\nThis is the end of the chapter.\nWe went home.")
    assert cards == []


def test_multiple_choice_has_plausible_options():
    cards = [c.as_dict() for c in cards_from_notes(NOTES)]
    qs = mcq(cards, 50, seed=3)
    assert qs and all(len(q["options"]) == 4 and q["answer"] in q["options"] and len(set(q["options"])) == 4 for q in qs)
    assert all(q["answer"].lower() not in q["question"].lower() for q in qs)
    assert not any("Hooke" in q["answer"] for q in qs)  # people are asked as "Who…", not as definitions
    mitosis = next(q for q in qs if q["answer"] == "Mitosis")
    assert "Meiosis" in mitosis["options"]  # the nearest wrong answer comes from the same topic


def test_sm2_schedule():
    now = 1_000_000.0
    s = review(State(), 3, now)
    assert (s.reps, s.interval) == (1, 1.0)
    s = review(s, 3, now)
    assert s.interval == 6.0
    s = review(s, 3, now)
    assert s.interval == 15.0 and s.due == now + 15 * DAY  # 6 × 2.5
    hard = review(s, 2, now)
    assert hard.interval == 18.0 and hard.ease < s.ease
    lapse = review(s, 1, now)
    assert lapse.reps == 0 and lapse.lapses == 1 and lapse.due == now + 600 and lapse.ease == 2.3
    assert strength(State()) == 0 and strength(State(reps=3, interval=42)) == 1.0
    with pytest.raises(ValueError):
        review(s, 5, now)


def test_store_due_and_progress(tmp_path):
    st = Store(tmp_path / "p.db")
    did = st.add_deck("Cells", "Bio", NOTES, [c.as_dict() for c in cards_from_notes(NOTES)])
    lid = st.learner("Reno")["id"]
    assert st.learner("  Reno ")["id"] == lid
    first = st.due(lid, did, new_limit=5)
    assert first["due_count"] == 0 and len(first["new"]) == 5
    now = 2_000_000.0
    for c in first["new"]:
        st.grade(lid, did, c["id"], 3, now)
    assert st.due(lid, did, now=now + 60, new_limit=0)["due_count"] == 0
    assert st.due(lid, did, now=now + DAY + 1, new_limit=0)["due_count"] == 5  # all back tomorrow
    st.grade(lid, did, first["new"][0]["id"], 1, now + DAY + 2)
    p = st.progress(lid, did, now=now + DAY + 3)
    assert p["known"] == 4 and p["cards"] > 20 and p["streak"] >= 1
    assert sum(p["forecast"]) == 5 and p["topics"][0]["strength"] <= p["topics"][-1]["strength"]


def test_api_end_to_end(tmp_path):
    c = TestClient(create_app(tmp_path / "p.db"))
    assert "<title>" in c.get("/").text
    assert c.post("/api/decks", json={"notes": "   "}).status_code == 422
    did = c.post("/api/decks/sample").json()["id"]
    s = c.get(f"/api/decks/{did}/study", params={"learner": "Reno"}).json()
    assert s["new_count"] > 20
    card = s["new"][0]
    assert c.post(f"/api/decks/{did}/review", json={"learner": "Reno", "card": card["id"], "grade": 9}).status_code == 422
    r = c.post(f"/api/decks/{did}/review", json={"learner": "Reno", "card": card["id"], "grade": 4}).json()
    assert r["interval_days"] == 4.0
    qs = c.get(f"/api/decks/{did}/quiz", params={"n": 5, "seed": 1}).json()
    assert len(qs) == 5 and "answer" not in qs[0]
    deck = c.get(f"/api/decks/{did}").json()
    terms = {x["id"]: x["term"] for x in deck["cards"]}
    answers = [{"card": q["card"], "chosen": terms[q["card"]] if i else "wrong"} for i, q in enumerate(qs)]
    m = c.post(f"/api/decks/{did}/quiz", json={"learner": "Reno", "answers": answers}).json()
    assert (m["score"], m["total"]) == (4, 5) and m["weak_topics"]
    again = c.get(f"/api/decks/{did}/study", params={"learner": "Reno", "new": 0}).json()
    assert again["due_count"] == 0  # the missed one is due in ten minutes, not yet
    p = c.get(f"/api/decks/{did}/progress", params={"learner": "Reno"}).json()
    assert p["quizzes"][0]["score"] == 4
    tsv = c.get(f"/api/decks/{did}/export.tsv")
    assert tsv.status_code == 200 and tsv.text.count("\n") == len(deck["cards"]) and "\tpadi " in tsv.text
    cid = deck["cards"][0]["id"]
    assert c.put(f"/api/decks/{did}/cards/{cid}", json={"front": "Q?", "back": "A."}).status_code == 200
    assert c.get(f"/api/decks/{did}").json()["cards"][0]["front"] == "Q?"


def test_model_cards_must_quote_the_notes(monkeypatch):
    monkeypatch.setenv("PADI_LLM_BASE_URL", "http://gw.test/v1")
    reply = {"cards": [
        {"topic": "Organelles", "kind": "def", "front": "What does the Golgi apparatus do?", "back": "Modifies, sorts and packages proteins.",
         "source": "the organelle that modifies, sorts and packages proteins from the ER"},
        {"topic": "Made up", "kind": "def", "front": "What is the nucleolus made of?", "back": "Cheese.", "source": "The nucleolus is made of cheese."},
    ]}

    def handler(req):
        body = json.loads(req.content)
        assert body["model"] == "smart" and "flashcards" in body["messages"][0]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "Here you go:\n" + json.dumps(reply)}}]})

    cards = llm.cards_with_model(NOTES, http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert [c.front for c in cards] == ["What does the Golgi apparatus do?"]  # the invented one is dropped
