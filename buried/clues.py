"""The gravedigger's live comment on a wrong guess.

The six clues are saved and approved, so they show at once. Gemini only adds one
sentence about the player's guess, and the game carries on if it can't.
"""
from __future__ import annotations

import logging
from datetime import date
from threading import Lock
from typing import Callable

from .models import Company

log = logging.getLogger(__name__)

# (company, wrong guess) -> one sentence
Reactor = Callable[[Company, str], str]
MAX_CHARS = 200


class LiveReactions:
    """AI comments with a daily limit, so visitors can't use up all your credit."""

    def __init__(self, reactor: Reactor, daily_limit: int):
        self.reactor, self.limit = reactor, daily_limit
        self._day, self._used, self._lock = date.today(), 0, Lock()

    def _take_one(self) -> bool:
        with self._lock:
            if date.today() != self._day:
                self._day, self._used = date.today(), 0
            self._used += 1
            return self._used <= self.limit

    def __call__(self, company: Company, guess: str) -> str:
        """The comment, or '' if the AI failed, said too much or gave away the name."""
        if not self._take_one():
            return ""
        try:
            text = " ".join((self.reactor(company, guess) or "").split())
        except Exception as err:  # an AI failure must not stop the game
            log.warning("No live comment: %s", err)
            return ""
        if len(text) > MAX_CHARS or company.leaks(text):
            log.warning("Live comment rejected")
            return ""
        return text
