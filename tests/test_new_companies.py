import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from buried import settings
from buried.deck import Deck

FILE = Path(__file__).parent.parent / "data" / "new_companies.json"


def test_the_ready_made_companies_are_sound():
    new = Deck.load(FILE).companies()
    assert Counter(c.level for c in new) == {1: 10, 2: 10, 3: 10}
    for c in new:
        assert 2025 <= c.started <= c.closed <= 2027
        assert len({urlparse(u).netloc for u in c.sources}) >= 2, c.name
        assert len(set(c.clues)) == 6 and max(map(len, c.clues)) < 120
        for other in new:
            if other is not c:
                assert not any(other.matches(n) for n in c.names), (c.name, other.name)


def test_add_twice_adds_once(tmp_path, monkeypatch, capsys):
    import dig
    monkeypatch.setattr(settings, "DECK", tmp_path / "deck.json")
    monkeypatch.setattr(sys, "argv", ["dig.py", "--add", str(FILE)])
    dig.main(); dig.main()
    out = capsys.readouterr().out
    assert "Added 30." in out and "Added 0." in out and len(Deck.load(tmp_path / "deck.json").names()) == 30
