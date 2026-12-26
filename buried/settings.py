"""Loads the keys from .env and turns on LangSmith when its key is there."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DECK = ROOT / "data" / "deck.json"
SAMPLE_DECK = ROOT / "data" / "sample_deck.json"
GAMES = ROOT / "games.sqlite"
FINDER = ROOT / "finder.sqlite"
KEYS = ["EXA_API_KEY", "TAVILY_API_KEY", "GOOGLE_API_KEY", "NEBIUS_API_KEY", "LANGSMITH_API_KEY", "MEM0_API_KEY"]


def load() -> None:
    load_dotenv(ROOT / ".env", override=True)
    for key in KEYS:  # a stray space or quote is the usual copy-paste mistake
        if os.getenv(key):
            os.environ[key] = os.environ[key].strip().strip("'\"")
    if os.getenv("LANGSMITH_API_KEY"):
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        os.environ.setdefault("LANGSMITH_PROJECT", "whos-buried-here")
