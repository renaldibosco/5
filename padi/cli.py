"""padi serve | cards notes.md | export"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .extract import cards_from_notes


def main(argv=None):
    p = argparse.ArgumentParser(prog="padi", description="study from your own notes: flashcards, quizzes, spaced repetition")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="the web app"); s.add_argument("--port", type=int, default=8060)
    c = sub.add_parser("cards", help="print the cards a notes file makes"); c.add_argument("notes"); c.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "serve":
        import uvicorn
        from .app import create_app
        uvicorn.run(create_app(), host="0.0.0.0", port=a.port)
    else:
        cards = cards_from_notes(Path(a.notes).read_text(encoding="utf-8"))
        if a.json:
            json.dump([c.as_dict() for c in cards], sys.stdout, ensure_ascii=False, indent=1)
        else:
            for c in cards:
                print(f"[{c.topic}] ({c.kind}) {c.front}\n    → {c.back.replace(chr(10), ' ')}")
            print(f"\n{len(cards)} cards")


if __name__ == "__main__":
    main()
