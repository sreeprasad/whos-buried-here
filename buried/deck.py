"""The saved list of companies that people can play."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .models import Company, norm


class Deck:
    def __init__(self, companies: list[Company]):
        self._by_id = {c.id: c for c in companies}
        if len(self._by_id) != len(companies):
            raise ValueError("Two companies share an id")

    @classmethod
    def load(cls, path: str | Path) -> "Deck":
        if not Path(path).exists():
            return cls([])
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls([Company(**row) for row in rows])

    def get(self, company_id: str) -> Company:
        return self._by_id[company_id]

    def __contains__(self, company_id: str) -> bool:
        return company_id in self._by_id

    def available(self, level: int, played: list[str]) -> list[Company]:
        return [c for c in self._by_id.values() if c.level == level and c.id not in played]

    def companies(self) -> list[Company]:
        return list(self._by_id.values())

    def knows(self, name: str) -> bool:
        return any(c.matches(name) for c in self._by_id.values())

    def names(self) -> list[str]:
        return [c.name for c in self._by_id.values()]

    def add(self, company: Company) -> None:
        self._by_id[company.id] = company

    def save(self, path: str | Path) -> None:
        """Write to a side file first, so a crash can't leave half a deck."""
        path = Path(path)
        side = path.with_suffix(".tmp")
        rows = [c.model_dump() for c in self._by_id.values()]
        side.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(side, path)

    def set_level(self, name: str, level: int) -> None:
        for c in self._by_id.values():
            if norm(c.name) == norm(name):
                self._by_id[c.id] = Company(**{**c.model_dump(), "level": level})
                return
        raise SystemExit(f"{name} is not in the deck. It has: {', '.join(self.names()) or 'nothing yet'}")
