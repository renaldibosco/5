"""Padi as a web app: decks made from notes, a study session, quizzes and progress."""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from . import llm
from .extract import cards_from_notes, mcq
from .store import Store

STATIC = Path(__file__).parent / "static"
SAMPLE = Path(__file__).parent.parent / "examples" / "cell-biology.md"


class Notes(BaseModel):
    notes: str
    name: str = ""
    subject: str = ""
    use_model: bool = False


class Learner(BaseModel):
    name: str


class Grade(BaseModel):
    learner: str
    card: str
    grade: int


class CardEdit(BaseModel):
    front: str
    back: str


class QuizAnswers(BaseModel):
    learner: str
    answers: list[dict]  # [{"card": id, "chosen": "term"}]


def make_cards(notes: str, use_model: bool) -> tuple[list[dict], str]:
    if use_model and llm.available():
        try:
            got = llm.cards_with_model(notes)
            if got:
                return [c.as_dict() for c in got], "model"
        except Exception:
            pass  # fall back to the rules
    return [c.as_dict() for c in cards_from_notes(notes)], "rules"


def create_app(db: str | Path | None = None) -> FastAPI:
    store = Store(db or os.environ.get("PADI_DB", "padi.db"))
    app = FastAPI(title="Padi", version="1.0.0")
    app.state.store = store

    def deck_or_404(did):
        d = store.deck(did)
        if not d:
            raise HTTPException(404, "no such deck")
        return d

    def learner_id(name):
        try:
            return store.learner(name)["id"]
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/")
    def page():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health():
        return {"ok": True, "model": llm.available()}

    @app.get("/api/learners")
    def learners():
        return store.learners()

    @app.post("/api/learners")
    def add_learner(body: Learner):
        try:
            return store.learner(body.name)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/preview")
    def preview(body: Notes):
        cards, how = make_cards(body.notes, body.use_model)
        return {"cards": cards, "made_by": how}

    @app.get("/api/decks")
    def decks():
        return store.decks()

    @app.post("/api/decks")
    def add_deck(body: Notes):
        if not body.notes.strip():
            raise HTTPException(422, "paste some notes first")
        cards, how = make_cards(body.notes, body.use_model)
        if not cards:
            raise HTTPException(422, "no cards could be made: write definitions like ‘Osmosis is the movement of …’ or ‘**Term**: meaning’")
        import re
        name = body.name.strip() or (re.search(r"(?m)^#\s+(.+)", body.notes) or [None, "My notes"])[1]
        did = store.add_deck(name, body.subject, body.notes, cards)
        return {"id": did, "cards": len(cards), "made_by": how}

    @app.post("/api/decks/sample")
    def sample():
        notes = SAMPLE.read_text(encoding="utf-8")
        cards = [c.as_dict() for c in cards_from_notes(notes)]
        return {"id": store.add_deck("Cell Biology — Unit 1", "B.Sc. Biotechnology", notes, cards), "cards": len(cards)}

    @app.get("/api/decks/{did}")
    def deck(did: str):
        return deck_or_404(did)

    @app.post("/api/decks/{did}/notes")
    def add_notes(did: str, body: Notes):
        deck_or_404(did)
        cards, how = make_cards(body.notes, body.use_model)
        return {"added": store.add_cards(did, cards), "made_by": how}

    @app.delete("/api/decks/{did}")
    def delete_deck(did: str):
        if not store.delete_deck(did):
            raise HTTPException(404, "no such deck")
        return {"deleted": did}

    @app.put("/api/decks/{did}/cards/{cid}")
    def edit(did: str, cid: str, body: CardEdit):
        if not body.front.strip() or not body.back.strip():
            raise HTTPException(422, "a card needs a question and an answer")
        if not store.edit_card(did, cid, body.front.strip(), body.back.strip()):
            raise HTTPException(404, "no such card")
        return {"saved": cid}

    @app.delete("/api/decks/{did}/cards/{cid}")
    def delete_card(did: str, cid: str):
        if not store.delete_card(did, cid):
            raise HTTPException(404, "no such card")
        return {"deleted": cid}

    @app.get("/api/decks/{did}/study")
    def study(did: str, learner: str, new: int = 20):
        deck_or_404(did)
        return store.due(learner_id(learner), did, new_limit=max(0, min(new, 100)))

    @app.post("/api/decks/{did}/review")
    def grade(did: str, body: Grade):
        deck_or_404(did)
        try:
            s = store.grade(learner_id(body.learner), did, body.card, body.grade)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        return {"interval_days": s.interval, "due": s.due, "ease": s.ease}

    @app.get("/api/decks/{did}/quiz")
    def quiz(did: str, n: int = 10, topic: str | None = None, seed: int | None = None):
        qs = mcq(deck_or_404(did)["cards"], max(1, min(n, 50)), seed=seed, topic=topic)
        if not qs:
            raise HTTPException(422, "a quiz needs at least four definitions in the deck")
        return [{k: v for k, v in q.items() if k != "answer"} for q in qs]

    @app.post("/api/decks/{did}/quiz")
    def mark(did: str, body: QuizAnswers):
        cards = {c["id"]: c for c in deck_or_404(did)["cards"]}
        detail, score, weak = [], 0, {}
        for a in body.answers:
            c = cards.get(a.get("card"))
            if not c:
                continue
            ok = str(a.get("chosen", "")).strip().lower() == c["term"].strip().lower()
            score += ok
            detail.append({"card": c["id"], "topic": c["topic"], "chosen": a.get("chosen"), "answer": c["term"], "correct": ok, "meaning": c["back"]})
            if not ok:
                weak[c["topic"]] = weak.get(c["topic"], 0) + 1
        lid = learner_id(body.learner)
        store.save_quiz(lid, did, score, len(detail), detail)
        for d in detail:  # a wrong answer in a quiz schedules the card for review now
            if not d["correct"]:
                store.grade(lid, did, d["card"], 1)
        return {"score": score, "total": len(detail), "detail": detail, "weak_topics": sorted(weak, key=lambda t: -weak[t])}

    @app.get("/api/decks/{did}/progress")
    def progress(did: str, learner: str):
        deck_or_404(did)
        return store.progress(learner_id(learner), did)

    @app.get("/api/decks/{did}/export.tsv")
    def export(did: str):
        d = deck_or_404(did)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter="\t", lineterminator="\n")
        for c in d["cards"]:
            w.writerow([c["front"], c["back"].replace("\n", "<br>"), f"padi {c['topic'].replace(' ', '_')} {c['kind']}"])
        name = "".join(ch if ch.isalnum() else "-" for ch in d["name"]).strip("-")[:40] or "deck"
        return Response(buf.getvalue(), media_type="text/tab-separated-values; charset=utf-8",
                        headers={"content-disposition": f'attachment; filename="{name}.tsv"'})

    return app
