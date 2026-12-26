import json
import random
import sqlite3
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from buried.clues import LiveReactions  # noqa: E402
from buried.deck import Deck  # noqa: E402
from buried.game import Game, build_game  # noqa: E402
from buried.models import Company  # noqa: E402


def fake(id, name, level, **kw):
    """An invented company, so tests never depend on real facts."""
    return Company(**{"id": id, "name": name, "level": level, "started": 2021, "closed": 2024,
                      "clues": [f"{id} clue {n}" for n in range(1, 7)], "cause": "test", "story": "test", **kw})


DECK = Deck([fake("a", "Zorblatt", 1), fake("b", "Quimby Labs", 2, aliases=["Quimby"]),
             fake("c", "Vexly", 3), fake("a2", "Plonk", 1)])
NAMES = {"a": "Zorblatt", "b": "Quimby Labs", "c": "Vexly", "a2": "Plonk"}


def new(deck=DECK, saver=None, player="p"):
    return Game(build_game(deck, saver, random.Random(1)), deck, player)


def answer(game):
    return NAMES[game._state()["company_id"]]


def test_full_game_won():
    g = new(); v = g.start()
    for level in (1, 2, 3):
        assert (v["level"], v["status"]) == (level, "guessing")
        g.guess("nope"); v = g.guess(answer(g))
        assert v["status"] == "won" and v["answer"]["name"] == answer(g)
        v = g.carry_on()
    assert v["status"] == "finished" and v["solved"] == [1, 2, 3]


def test_six_wrong_loses_then_new_company_same_level():
    g = new(); g.start(); first = answer(g)
    for n in range(6):
        assert len(g.view()["clues"]) == n + 1
        v = g.guess(f"wrong {n}")
    assert v["status"] == "lost" and v["guesses_left"] == 0 and v["answer"]["name"] == first
    v = g.carry_on()
    assert v["level"] == 1 and v["guesses"] == [] and answer(g) != first


def test_right_on_sixth_guess_wins():
    g = new(); g.start()
    for n in range(5):
        g.guess(f"wrong {n}")
    assert g.guess(answer(g))["status"] == "won"


def test_no_company_left_is_not_a_crash():
    g = new(); g.start()
    for _ in range(2):
        g.give_up(); v = g.carry_on()
    assert v["status"] == "empty"


def test_blank_and_repeat_guesses_are_free():
    g = new(); g.start(); g.guess("Acme")
    for text in ("", "  !! ", "acme", "A C M E"):
        v = g.guess(text)
        assert v["guesses"] == ["Acme"] and len(v["clues"]) == 2 and v["notice"]


def test_answer_never_reaches_the_screen_early():
    g = new(); v = g.start()
    for n in range(6):
        assert "answer" not in v and answer(g).lower() not in json.dumps(v).lower()
        assert None in v["letters"]
        v = g.guess(f"wrong {n}")


def test_each_wrong_guess_uncovers_a_letter():
    g = new(); g.start(); shown = []
    for n in range(5):
        shown.append(sum(ch is not None for ch in g.view()["letters"])); g.guess(f"wrong {n}")
    assert shown[:3] == [0, 1, 2] and shown == sorted(shown)
    assert g.view()["letters"][0] is not None


def test_clue_is_instant_and_the_comment_comes_later():
    g = new(); g.start(); v = g.guess("Acme")
    assert v["clues"][-1].endswith("clue 2") and v["reactions"] == [""]
    company, guess, about = g.wants_reaction()
    assert (company.name, guess, about) == (answer(g), "Acme", 1)
    v = g.add_reaction(1, "Colder than Acme")
    assert v["reactions"] == ["Colder than Acme"] and len(v["clues"]) == 2 and g.wants_reaction() is None
    assert g.guess(answer(g))["status"] == "won"


def test_late_comment_is_dropped():
    g = new(); g.start(); g.guess("Acme"); g.guess("Bolt")
    assert g.add_reaction(1, "too late")["reactions"] == ["", ""] and g.wants_reaction()[2] == 2
    g.guess(answer(g)); assert g.add_reaction(3, "x")["status"] == "won" and g.wants_reaction() is None


def test_failed_comment_is_not_asked_again():
    g = new(); g.start(); g.guess("Acme"); g.add_reaction(1, "")
    assert g.wants_reaction() is None


@pytest.mark.parametrize("said,shown", [("  Colder,\n my friend ", "Colder, my friend"), ("I am QUIMBY LABS!", ""), ("It's quimby-labs", ""),
                                        ("x" * 300, ""), (None, ""), (TimeoutError(), "")])
def test_live_comment_is_checked(said, shown):
    def reactor(c, guess):
        if isinstance(said, Exception):
            raise said
        return said
    assert LiveReactions(reactor, 9)(DECK.get("b"), "Acme") == shown


def test_daily_limit():
    r = LiveReactions(lambda c, g: "Cold", 2)
    assert [r(DECK.get("b"), "x") for _ in range(3)] == ["Cold", "Cold", ""]


def test_refresh_and_restart_keep_the_game(tmp_path):
    path = tmp_path / "g.sqlite"
    con = sqlite3.connect(path, check_same_thread=False)
    g = new(saver=SqliteSaver(con)); g.start(); before = g.guess("Acme"); con.close()
    con = sqlite3.connect(path, check_same_thread=False)
    g = new(saver=SqliteSaver(con)); assert g.start() == before
    assert g.guess(answer(g))["status"] == "won"; con.close()


def test_double_click_changes_nothing():
    g = new(); g.start(); before = g.guess("Acme")
    assert g.carry_on() == before
    won = g.guess(answer(g)); assert g.guess("late") == won


def test_two_players_do_not_mix():
    graph = build_game(DECK); a, b = Game(graph, DECK, "a"), Game(graph, DECK, "b")
    a.start(); b.start(); a.guess("Acme")
    assert b.view()["guesses"] == []


@pytest.mark.parametrize("text,ok", [("quimby labs", 1), ("QUIMBYLABS", 1), ("Quimby", 1), ("Quimby Lab", 1),
                                     ("Labs", 0), ("Quartz", 0), ("", 0)])
def test_matching(text, ok):
    assert DECK.get("b").matches(text) == bool(ok)


def test_company_rules():
    for bad in ({"started": 2020}, {"closed": 2028}, {"started": 2025}, {"clues": ["one"]},
                {"clues": ["I am Bad Co"] + ["x"] * 5}):
        with pytest.raises(ValueError):
            fake("z", "Bad Co", 1, **bad)


def test_sample_deck_is_valid():
    deck = Deck.load(ROOT / "data" / "sample_deck.json")
    assert all(len(deck.available(n, [])) == 1 for n in (1, 2, 3))


def test_new_game_skips_played_companies_then_reuses_them():
    g = new(); g.start(); first = answer(g); g.give_up()
    v = g.new_game()
    assert v["level"] == 1 and v["guesses"] == [] and answer(g) != first
    g.guess(answer(g)); v = g.new_game()
    assert v["status"] == "guessing" and v["solved"] == []


def test_company_removed_from_the_deck_starts_a_new_game():
    graph = build_game(DECK, rng=random.Random(1)); g = Game(graph, DECK, "p"); g.start(); gone = g._state()["company_id"]
    left = Deck([c for c in DECK._by_id.values() if c.id != gone])
    saver = graph.checkpointer
    g2 = Game(build_game(left, saver), left, "p")
    assert g2.view()["status"] == "empty" and g2.start()["status"] == "guessing"
