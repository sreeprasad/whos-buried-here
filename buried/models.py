"""What we store about one dead company, and the text checks around its name."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from pydantic import BaseModel, Field, model_validator

MAX_GUESSES = 6
LEVELS = {1: "Easy", 2: "Medium", 3: "Hard"}


def norm(text: str) -> str:
    """'Post News!' -> 'postnews', so spacing and capitals never matter."""
    return re.sub(r"[^a-z0-9+]", "", text.lower())


class Company(BaseModel):
    id: str
    name: str
    aliases: list[str] = []
    kind: str = ""  # what it was, such as "Photo app". Shown from the start
    level: int = Field(ge=1, le=3)
    started: int = Field(ge=2021)
    closed: int = Field(le=2027)  # 2027 is for closings that are already announced
    clues: list[str] = Field(min_length=MAX_GUESSES, max_length=MAX_GUESSES)
    cause: str
    story: str
    facts: list[str] = []
    sources: list[str] = []
    approved_by: str = "you"  # or "god mode", or who researched it

    @model_validator(mode="after")
    def _sane(self):
        if self.closed < self.started:
            raise ValueError(f"{self.name} closed before it started")
        for clue in [*self.clues, self.kind]:
            if self.leaks(clue):
                raise ValueError(f"A saved clue gives away {self.name}: {clue}")
        return self

    @property
    def names(self) -> list[str]:
        return [self.name, *self.aliases]

    def matches(self, guess: str) -> bool:
        """True for the name, an alias, or a small typo in a longer name."""
        g = norm(guess)
        if not g:
            return False
        for name in map(norm, self.names):
            if g == name:
                return True
            if len(name) >= 6 and SequenceMatcher(None, g, name).ratio() >= 0.86:
                return True
        return False

    def leaks(self, text: str) -> bool:
        """True if the text contains the answer, even with odd spacing."""
        for name in self.names:
            words = re.findall(r"[a-z0-9+]+", name.lower())
            pattern = r"[\W_]*".join(map(re.escape, words))
            if re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", text.lower()):
                return True
        return False
