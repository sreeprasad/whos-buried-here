"""Run the finder. It digs up one company, then waits for you to approve it."""
import argparse
import json
import logging
import sqlite3
import sys
import uuid
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from buried import settings

settings.load()
from buried import god_mode  # noqa: E402
from buried.brains import Brains, OutOfCalls  # noqa: E402
from buried.deck import Deck  # noqa: E402
from buried.finder import build_finder  # noqa: E402
from buried.models import LEVELS, Company  # noqa: E402
from buried.search import ready_tools  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="   ! %(message).140s")


def search_tools() -> list:
    ready = ready_tools()
    if not ready:
        sys.exit("Add an Exa or Tavily key to .env first.")
    if len(ready) == 1:
        print(f"Using {ready[0][0]} only, so there is no backup search yet.")
    return ready


def show_levels(deck: Deck) -> None:
    for level, label in LEVELS.items():
        names = [c.name for c in deck.companies() if c.level == level]
        print(f"{label} ({len(names)}): {', '.join(names) or 'none'}\n")


def main() -> None:
    options = argparse.ArgumentParser(description="Find a dead company and approve it.")
    options.add_argument("--try", dest="names", nargs="+", default=[], metavar="NAME", help="companies to try first")
    options.add_argument("--move", nargs=2, metavar=("NAME", "LEVEL"), help="change the level of a saved company")
    options.add_argument("--add", metavar="FILE", help="add ready-made companies from a JSON file")
    options.add_argument("--improve", metavar="FILE", help="change saved companies, for example with clearer clues")
    options.add_argument("--god-mode", action="store_true", help="fill the deck without asking you anything")
    options.add_argument("--count", type=int, default=100, help="how many companies the deck should reach in god mode")
    asked = options.parse_args()
    if asked.move:
        deck = Deck.load(settings.DECK)
        deck.set_level(asked.move[0], int(asked.move[1]))
        deck.save(settings.DECK)
        print(f"{asked.move[0]} is now level {asked.move[1]}.")
        return
    if asked.add:
        deck, new = Deck.load(settings.DECK), Deck.load(asked.add).companies()
        if not new:
            sys.exit(f"No companies found in {asked.add}")
        skipped = [c.name for c in new if deck.knows(c.name)]
        for c in new:
            if c.name not in skipped:
                deck.add(c)
        deck.save(settings.DECK)
        print(f"Added {len(new) - len(skipped)}. Already there: {', '.join(skipped) or 'none'}.\n")
        show_levels(deck)
        return
    if asked.improve:
        deck, changes = Deck.load(settings.DECK), json.loads(Path(asked.improve).read_text(encoding="utf-8"))
        done = [c for c in deck.companies() if c.id in changes]
        for c in done:
            deck.add(Company(**{**c.model_dump(), **changes[c.id]}))
        deck.save(settings.DECK)
        print(f"Improved {len(done)} of {len(deck.companies())} companies.")
        return
    if asked.god_mode:
        print(f"God mode: no approval, until the deck has {asked.count} companies. Press Ctrl+C to stop; nothing is lost.\n")
        why = god_mode.run(Brains(patient=True), search_tools(), settings.DECK, asked.count)
        deck = Deck.load(settings.DECK)
        print(f"\nStopped: {why}\n")
        show_levels(deck)
        print(f"The JSON is in {settings.DECK}")
        return
    con = sqlite3.connect(settings.FINDER, check_same_thread=False)
    finder = build_finder(Brains(), search_tools(), settings.DECK, SqliteSaver(con))
    config = {"configurable": {"thread_id": f"dig-{uuid.uuid4()}"}, "recursion_limit": 200}
    step, shown = {"skip": [], "suggested": asked.names}, 0
    while True:
        for state in finder.stream(step, config, stream_mode="values"):
            diary = state.get("diary", [])
            for line in diary[shown:]:
                print(" *", line)
            shown = len(diary)
        now = finder.get_state(config)
        if not now.interrupts:
            return
        ask = now.interrupts[0].value
        p = ask["puzzle"]
        print(f"\n=== {p['name']}, {p['started']} to {p['closed']} ===\n{p['story']}\nCause of death: {p['cause']}\n\nClues")
        for n, clue in enumerate(p["clues"], 1):
            print(f"  {n}. {clue}")
        if ask["fame"]:
            print(f"\nHow famous? {ask['fame']} out of 5, by Gemini's guess. That suggests level {ask['suggested_level']}.")
        print("\nConfirmed facts")
        for f in ask["facts"]:
            print(f"  + {f['text']}\n      {'  '.join(f['sources'][:3])}")
        if ask["left_out"]:
            print("\nLeft out")
            for line in ask["left_out"]:
                print(f"  - {line}")
        answer = ""
        while answer not in ("1", "2", "3", "n"):
            answer = input("\nApprove as level 1 easy, 2 medium or 3 hard? Or n to reject: ").strip().lower()
        step = Command(resume={"approve": answer != "n", "level": int(answer) if answer != "n" else None})


if __name__ == "__main__":
    try:
        main()
    except OutOfCalls as err:
        sys.exit(f"\n{err}")
