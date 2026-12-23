"""SQLite: learners, decks, cards, each learner's schedule for each card, reviews and quiz results."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from .srs import State, review, strength

SCHEMA = """
CREATE TABLE IF NOT EXISTS learners (id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, created REAL);
CREATE TABLE IF NOT EXISTS decks (id TEXT PRIMARY KEY, name TEXT NOT NULL, subject TEXT, notes TEXT, created REAL);
CREATE TABLE IF NOT EXISTS cards (id TEXT, deck_id TEXT, topic TEXT, kind TEXT, front TEXT, back TEXT, source TEXT, term TEXT,
                                  extra TEXT, position INTEGER, PRIMARY KEY (deck_id, id));
CREATE TABLE IF NOT EXISTS progress (learner_id TEXT, deck_id TEXT, card_id TEXT, reps INTEGER, interval REAL, ease REAL, due REAL,
                                     lapses INTEGER, last_grade INTEGER, PRIMARY KEY (learner_id, deck_id, card_id));
CREATE TABLE IF NOT EXISTS reviews (learner_id TEXT, deck_id TEXT, card_id TEXT, grade INTEGER, at REAL);
CREATE TABLE IF NOT EXISTS quizzes (id TEXT PRIMARY KEY, learner_id TEXT, deck_id TEXT, at REAL, score INTEGER, total INTEGER, detail TEXT);
CREATE INDEX IF NOT EXISTS reviews_by_learner ON reviews (learner_id, at);
"""


class Store:
    def __init__(self, path: str | Path = "padi.db"):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def _x(self, sql, args=()):
        with self.lock, self.db:
            return self.db.execute(sql, args)

    def _q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # learners
    def learner(self, name: str) -> dict:
        name = " ".join(name.split())[:60]
        if not name:
            raise ValueError("a learner needs a name")
        row = self._q("SELECT * FROM learners WHERE name = ?", (name,))
        if row:
            return row[0]
        lid = uuid.uuid4().hex[:10]
        self._x("INSERT INTO learners VALUES (?, ?, ?)", (lid, name, time.time()))
        return {"id": lid, "name": name}

    def learners(self) -> list[dict]:
        return self._q("SELECT * FROM learners ORDER BY name")

    # decks and cards
    def add_deck(self, name: str, subject: str, notes: str, cards: list[dict]) -> str:
        did = uuid.uuid4().hex[:10]
        self._x("INSERT INTO decks VALUES (?, ?, ?, ?, ?)", (did, name.strip() or "Untitled deck", subject, notes, time.time()))
        self.add_cards(did, cards)
        return did

    def add_cards(self, did: str, cards: list[dict]) -> int:
        start = (self._q("SELECT COALESCE(MAX(position), 0) AS m FROM cards WHERE deck_id = ?", (did,))[0]["m"]) + 1
        with self.lock, self.db:
            before = self.db.total_changes
            for i, c in enumerate(cards):
                self.db.execute("INSERT OR IGNORE INTO cards VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                (c["id"], did, c["topic"], c["kind"], c["front"], c["back"], c.get("source", ""), c.get("term", ""),
                                 json.dumps(c.get("extra") or {}), start + i))
            return self.db.total_changes - before

    def decks(self) -> list[dict]:
        return self._q("SELECT d.id, d.name, d.subject, d.created, COUNT(c.id) AS cards FROM decks d LEFT JOIN cards c ON c.deck_id = d.id "
                       "GROUP BY d.id ORDER BY d.created DESC")

    def deck(self, did: str) -> dict | None:
        row = self._q("SELECT * FROM decks WHERE id = ?", (did,))
        if not row:
            return None
        return {**row[0], "cards": self.cards(did)}

    def cards(self, did: str) -> list[dict]:
        rows = self._q("SELECT * FROM cards WHERE deck_id = ? ORDER BY position", (did,))
        for r in rows:
            r["extra"] = json.loads(r["extra"] or "{}")
        return rows

    def edit_card(self, did: str, cid: str, front: str, back: str) -> bool:
        return self._x("UPDATE cards SET front = ?, back = ? WHERE deck_id = ? AND id = ?", (front, back, did, cid)).rowcount > 0

    def delete_card(self, did: str, cid: str) -> bool:
        self._x("DELETE FROM progress WHERE deck_id = ? AND card_id = ?", (did, cid))
        return self._x("DELETE FROM cards WHERE deck_id = ? AND id = ?", (did, cid)).rowcount > 0

    def delete_deck(self, did: str) -> bool:
        for t in ("cards", "progress", "reviews", "quizzes"):
            self._x(f"DELETE FROM {t} WHERE deck_id = ?", (did,))
        return self._x("DELETE FROM decks WHERE id = ?", (did,)).rowcount > 0

    # studying
    def state(self, lid: str, did: str, cid: str) -> State:
        r = self._q("SELECT * FROM progress WHERE learner_id = ? AND deck_id = ? AND card_id = ?", (lid, did, cid))
        if not r:
            return State()
        r = r[0]
        return State(r["reps"], r["interval"], r["ease"], r["due"], r["lapses"], r["last_grade"])

    def due(self, lid: str, did: str, now: float | None = None, new_limit: int = 20, limit: int = 100) -> dict:
        """Cards due now (most overdue first), then new ones up to new_limit."""
        now = now or time.time()
        due = self._q("SELECT c.*, p.due, p.reps, p.interval FROM cards c JOIN progress p ON p.card_id = c.id AND p.deck_id = c.deck_id "
                      "AND p.learner_id = ? WHERE c.deck_id = ? AND p.due <= ? ORDER BY p.due LIMIT ?", (lid, did, now, limit))
        new = self._q("SELECT c.* FROM cards c WHERE c.deck_id = ? AND c.id NOT IN (SELECT card_id FROM progress WHERE learner_id = ? AND deck_id = ?) "
                      "ORDER BY c.position LIMIT ?", (did, lid, did, new_limit))
        total_new = self._q("SELECT COUNT(*) AS n FROM cards c WHERE c.deck_id = ? AND c.id NOT IN "
                            "(SELECT card_id FROM progress WHERE learner_id = ? AND deck_id = ?)", (did, lid, did))[0]["n"]
        for r in due + new:
            r["extra"] = json.loads(r.get("extra") or "{}")
        return {"due": due, "new": new, "due_count": len(due), "new_count": total_new}

    def grade(self, lid: str, did: str, cid: str, grade: int, now: float | None = None) -> State:
        now = now or time.time()
        if not self._q("SELECT 1 FROM cards WHERE deck_id = ? AND id = ?", (did, cid)):
            raise KeyError("no such card")
        s = review(self.state(lid, did, cid), grade, now)
        self._x("INSERT OR REPLACE INTO progress VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (lid, did, cid, s.reps, s.interval, s.ease, s.due, s.lapses, s.last_grade))
        self._x("INSERT INTO reviews VALUES (?, ?, ?, ?, ?)", (lid, did, cid, grade, now))
        return s

    def save_quiz(self, lid: str, did: str, score: int, total: int, detail: list) -> str:
        qid = uuid.uuid4().hex[:10]
        self._x("INSERT INTO quizzes VALUES (?, ?, ?, ?, ?, ?, ?)", (qid, lid, did, time.time(), score, total, json.dumps(detail)))
        return qid

    def progress(self, lid: str, did: str, now: float | None = None, tz_offset_min: int = 330) -> dict:
        """Per-topic strength, what is due over the next week, the study streak, and recent quizzes."""
        now = now or time.time()
        cards = self.cards(did)
        rows = {r["card_id"]: r for r in self._q("SELECT * FROM progress WHERE learner_id = ? AND deck_id = ?", (lid, did))}
        topics: dict[str, dict] = {}
        for c in cards:
            t = topics.setdefault(c["topic"], {"topic": c["topic"], "cards": 0, "seen": 0, "strength": 0.0, "lapses": 0})
            t["cards"] += 1
            r = rows.get(c["id"])
            if r:
                t["seen"] += 1
                t["strength"] += strength(State(r["reps"], r["interval"], r["ease"], r["due"], r["lapses"], r["last_grade"]))
                t["lapses"] += r["lapses"]
        for t in topics.values():
            t["strength"] = round(t["strength"] / max(1, t["cards"]), 3)
        forecast = [0] * 7
        for r in rows.values():
            day = int(max(0, r["due"] - now) // 86400)
            if day < 7:
                forecast[day] += 1
        offset = tz_offset_min * 60
        days = sorted({int((r["at"] + offset) // 86400) for r in self._q("SELECT at FROM reviews WHERE learner_id = ? AND deck_id = ?", (lid, did))})
        today, streak = int((now + offset) // 86400), 0
        d = today if today in days else today - 1
        while d in days:
            streak += 1
            d -= 1
        quizzes = self._q("SELECT at, score, total FROM quizzes WHERE learner_id = ? AND deck_id = ? ORDER BY at DESC LIMIT 10", (lid, did))
        known = sum(1 for r in rows.values() if r["reps"] > 0)
        return {"topics": sorted(topics.values(), key=lambda t: t["strength"]), "forecast": forecast, "streak": streak,
                "cards": len(cards), "known": known, "mature": sum(1 for r in rows.values() if r["interval"] >= 21),
                "reviews_today": sum(1 for r in self._q("SELECT at FROM reviews WHERE learner_id = ? AND deck_id = ?", (lid, did))
                                     if int((r["at"] + offset) // 86400) == today), "quizzes": quizzes}
