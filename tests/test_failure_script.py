import sys

import failure_tests as ft
from buried import settings
from buried.search import SearchFailed
from test_finder import GOOD, FakeBrains, page, reading


class TenBrains(FakeBrains):
    def __init__(self, *_, **__):
        super().__init__()

    def react(self, *_):
        import os
        if os.environ["GOOGLE_API_KEY"].startswith("wrong"):
            raise RuntimeError("401")
        return "Nice try."

    def read_facts(self, name, pages):
        if name in ft.DOES_NOT_FIT:
            return reading([page("one.com", 2016), page("two.com", 2016)])
        return reading(GOOD)


def test_every_failure_is_shown(tmp_path, monkeypatch, capsys):
    import os
    monkeypatch.setenv("EXA_API_KEY", "real"); monkeypatch.setenv("GOOGLE_API_KEY", "real")

    def exa(q):
        if os.environ["EXA_API_KEY"].startswith("wrong"):
            raise SearchFailed("401")
        return GOOD

    old = [page("one.com", 2016), page("two.com", 2016)]
    tavily = lambda q: old if any(n in q for n in ft.DOES_NOT_FIT) else GOOD  # noqa: E731
    monkeypatch.setattr(ft, "ready_tools", lambda: [("Exa", exa), ("Tavily", tavily)])
    monkeypatch.setattr(ft, "Brains", TenBrains)
    monkeypatch.setattr(ft, "REPORT", tmp_path / "r.md")
    monkeypatch.setattr(sys, "argv", ["failure_tests.py", "--ten"])
    before = settings.DECK.exists()
    assert ft.main() == 0, capsys.readouterr().out
    out = capsys.readouterr().out
    assert out.count("PASS") == 16 and "10 of 10" in out and "10 of 10" in (tmp_path / "r.md").read_text()
    assert os.environ["EXA_API_KEY"] == "real" and settings.DECK.exists() == before


def test_a_search_that_breaks_is_not_counted_as_right(tmp_path, monkeypatch):
    def boom(q):
        raise SearchFailed("402")
    monkeypatch.setattr(ft, "ready_tools", lambda: [("Exa", boom)])
    monkeypatch.setattr(ft, "Brains", TenBrains)
    assert ft.sort_ten(tmp_path)[0] == 0
