import json

import pytest

from buried import god_mode
from buried.brains import Candidate, Draft, OutOfCalls
from buried.deck import Deck
from buried.search import Page, SearchFailed
from test_finder import FACTS, GOOD, FakeBrains, page, reading


class GodBrains(FakeBrains):
    """Finds five new invented names per search. Names with 'Old' started too early."""
    def __init__(self, stop_after=None, names=None):
        super().__init__(); self.n = 0; self.stop_after = stop_after; self.fixed = names; self.written = 0
    def next_move(self, situation):
        raise AssertionError("god mode must not spend calls on planning")
    def read_names(self, pages, skip):
        if self.fixed is not None:
            return self.fixed
        self.n += 1
        return [Candidate(name=f"{'Old' if k == 4 else 'Brand'}{self.n}x{k}", fame=5 - k) for k in range(5)]
    def read_facts(self, name, pages):
        return reading([page("one.com", 2016), page("two.com", 2016)] if name.startswith("Old") else GOOD)
    def write_puzzle(self, *a):
        self.written += 1
        if self.stop_after and self.written > self.stop_after:
            raise OutOfCalls("used up")
        return Draft(aliases=[], clues=[f"Clue number {n}" for n in range(6)], cause="Broke", story="It sold spoons.")
    def sort_levels(self, companies):
        return {c.name: n % 3 + 1 for n, c in enumerate(companies)} | {"Stranger": 1}


def look(q):
    return [page("one.com", 2016), page("two.com", 2016)] if "Old" in q else GOOD


def go(tmp_path, brains, target=20, search=look):
    said = []
    why = god_mode.run(brains, [("Exa", search)], tmp_path / "deck.json", target, said.append)
    return why, Deck.load(tmp_path / "deck.json"), said


def test_fills_the_deck_exactly_and_sorts_it(tmp_path):
    why, deck, _ = go(tmp_path, GodBrains())
    rows = json.loads((tmp_path / "deck.json").read_text())
    assert len(rows) == 20 and "20 companies" in why
    assert all(len(r["clues"]) == 6 and r["approved_by"] == "god mode" and len(r["sources"]) >= 2 for r in rows)
    assert {n: sum(r["level"] == n for r in rows) for n in (1, 2, 3)} == {1: 7, 2: 7, 3: 6}


def test_same_fact_rules_apply(tmp_path):
    names = [Candidate(name="Oldie", fame=5), Candidate(name="Brandy", fame=4)]
    why, deck, _ = go(tmp_path, GodBrains(names=names))
    # these pages say 2022 for everything, so only the reader's 2016 quotes are missing and Oldie can't be confirmed
    assert deck.names() == ["Brandy"] and "ran out of places" in why
    assert "Oldie" in json.loads((tmp_path / "god_mode_tried.json").read_text())


def test_stops_when_calls_run_out_and_carries_on_later(tmp_path):
    why, deck, _ = go(tmp_path, GodBrains(stop_after=7))
    first = set(deck.names())
    assert why == "used up" and 5 <= len(first) <= 7
    why, deck, _ = go(tmp_path, GodBrains())
    assert len(deck.names()) == 20 and first <= set(deck.names())


def test_broken_search_stops_instead_of_blaming_companies(tmp_path):
    def boom(q):
        raise SearchFailed("402 no credit")
    why, deck, _ = go(tmp_path, GodBrains(), search=boom)
    assert "Search stopped working" in why and not (tmp_path / "god_mode_tried.json").exists()


def test_your_own_levels_are_kept(tmp_path):
    go(tmp_path, GodBrains(), 4)
    deck = Deck.load(tmp_path / "deck.json"); c = deck.companies()[0]
    deck.add(c.model_copy(update={"approved_by": "you", "level": 3})); deck.save(tmp_path / "deck.json")
    _, deck, _ = go(tmp_path, GodBrains(), 8)
    assert deck.get(c.id).level == 3 and deck.get(c.id).approved_by == "you"


def test_little_known_names_are_only_used_when_short(tmp_path):
    names = [Candidate(name="Quiet", fame=2), Candidate(name="Nobody", fame=1), Candidate(name="Loud", fame=5)]
    _, deck, said = go(tmp_path, GodBrains(names=names))
    assert set(deck.names()) == {"Loud", "Quiet"}
