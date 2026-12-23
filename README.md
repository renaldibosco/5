# Padi — study from your own notes

**Padi** (படி: "study", and also "a step") turns the notes you already write into flashcards and quizzes, then schedules them so you see each one just before you would forget it. Paste a unit's notes, and in a second you have a deck: definitions both ways, fill-in-the-blanks for key terms and numbers, lists to recall, and four-option questions whose wrong answers come from your own notes, so they are the ones an examiner would use.

It runs on your own computer with no account and no API key. Point it at a model if you want it to write the cards (it then keeps only the cards it can quote from your notes).

<p align="center"><img src="docs/study.png" width="300" alt="A study session on a phone"> &nbsp; <img src="docs/quiz.png" width="300" alt="A quiz question"></p>

## Try it

```bash
pip install -e .
padi serve          # http://localhost:8060, then "Try the sample (Cell Biology)"
padi cards examples/cell-biology.md     # or just see the cards a notes file makes
```

Works on a phone browser: put your name at the top, tap a card to see the answer, and grade yourself.

## What it makes from your notes

Headings are the topics. From each line:

| You write | Padi asks |
|---|---|
| `- **Ribosome**: the site of protein synthesis, where mRNA is translated…` | *What is meant by "Ribosome"?* and the reverse, *Which term is this? The site of protein synthesis…* |
| `Osmosis is the movement of water across a selectively permeable membrane…` | *What is meant by "Osmosis"?* (and the reverse) |
| `The **cell theory** states that all living things are made of cells…` | *What does the cell theory state?* |
| `- **Robert Hooke**: first described "cells" in cork, in 1665.` | *Who first described "cells" in cork, in 1665?* and *What is Robert Hooke known for?* |
| `…which supports the **endosymbiotic theory**.` | *Fill in the blank: … which supports the _____.* |
| `Prokaryotic ribosomes are 70S, while eukaryotic cytoplasmic ribosomes are 80S.` | *Fill in the blank: Prokaryotic ribosomes are _____ …* |
| `The stages of mitosis are:` followed by four bullets | *List the 4 stages of mitosis.* |

Ordinary sentences ("It is a good idea to revise every day") make no cards, so a deck is not padded with junk. Every card can be corrected or deleted in the Cards tab.

## How the schedule works

Each card follows the SM-2 schedule that Anki grew from. You grade yourself:

- **Again**: you forgot. It comes back in ten minutes, and its ease drops a little.
- **Hard**, **Good**, **Easy**: the gap grows. First 1 day, then about 6, then each gap times the card's ease (about 2.5), so a card you know well is seen a handful of times a year, not every night.

Every learner on the same computer (or the same server) has their own schedule: type your name at the top. Wrong answers in a quiz put those cards straight back in your queue.

The Progress tab shows each topic weakest first, how many cards come due each day this week, your streak, and your quiz scores.

## With a model

```bash
export PADI_LLM_BASE_URL=http://localhost:8080/v1   # Sarathi (repo 1), OpenAI, Ollama: anything OpenAI-compatible
export PADI_LLM_API_KEY=sk-demo-team
export PADI_MODEL=smart
padi serve
```

The API's `use_model: true` then asks the model for cards, including "why" questions the rules cannot write. Each card must quote the sentence of your notes it came from; any card whose quote is not in your notes is dropped, so a model cannot slip in a fact you never wrote. If the model fails, the rules are used.

## Anki

Cards → **Export for Anki** gives a tab-separated file (question, answer, tags) that Anki imports as Basic notes.

## API

| | |
|---|---|
| `POST /api/preview` `{"notes"}` | the cards some notes would make |
| `POST /api/decks` `{"notes", "name", "subject"}` · `POST /api/decks/sample` | make a deck |
| `GET /api/decks` · `GET`/`DELETE /api/decks/{id}` | decks |
| `POST /api/decks/{id}/notes` `{"notes"}` | add more notes to a deck |
| `PUT`/`DELETE /api/decks/{id}/cards/{card}` | correct or remove a card |
| `GET /api/decks/{id}/study?learner=Name` | cards due now, then new ones |
| `POST /api/decks/{id}/review` `{"learner", "card", "grade": 1–4}` | grade a card |
| `GET /api/decks/{id}/quiz?n=10&topic=` · `POST /api/decks/{id}/quiz` `{"learner", "answers"}` | a quiz, and marking it |
| `GET /api/decks/{id}/progress?learner=Name` | topics, forecast, streak, quizzes |
| `GET /api/decks/{id}/export.tsv` | for Anki |

Everything is kept in one SQLite file (`PADI_DB`, default `padi.db`). There are no passwords: learners are names, which suits one computer or a class on a trusted network. Put it behind a login before opening it to the internet.

## Tests

```bash
pip install -e ".[dev]" && pytest -q
```

8 tests: definitions both ways; people, theories, key terms, numbers and lists; no cards from ordinary sentences; quiz options that are distinct, plausible and from the same topic; the SM-2 intervals and a lapse; due cards and progress over two days; the whole API including a quiz whose missed card is rescheduled and the Anki export; and model cards checked against the notes.

## Layout

```
padi/
  extract.py   notes → cards, and multiple-choice questions
  srs.py       the SM-2 schedule
  store.py     SQLite: learners, decks, cards, schedules, reviews, quizzes
  llm.py       optional model-written cards, checked against the notes
  app.py       FastAPI;  static/index.html  the web app
  cli.py       padi serve | cards
examples/cell-biology.md   a B.Sc. Biotechnology unit to try it on
```

MIT licence. Made by Paul Renaldi.
