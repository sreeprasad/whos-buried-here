"""Breaks things on purpose and shows that the agent carries on.

    uv run failure_tests.py          # five failures, about ten real calls
    uv run failure_tests.py --ten    # also sorts ten real companies: five fit the rule, five don't

Your deck, your .env and your saved games are never touched.
"""
import argparse
import logging
import os
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from buried import settings

settings.load()
from buried.brains import Brains, OutOfCalls  # noqa: E402
from buried.clues import LiveReactions  # noqa: E402
from buried.deck import Deck  # noqa: E402
from buried.facts import Claim, PageReading, Support, YearClaim, judge  # noqa: E402
from buried.finder import build_finder  # noqa: E402
from buried.game import Game, build_game  # noqa: E402
from buried.search import Page, ready_tools, search_with_backup  # noqa: E402

logging.basicConfig(level=logging.ERROR)
logging.getLogger("buried").setLevel(logging.CRITICAL)  # the failures below are on purpose
REPORT = settings.ROOT / "data" / "test_results.md"
FITS = ["CNN+", "Gas app", "Poparazzi", "Humane AI Pin", "Highguard"]
DOES_NOT_FIT = ["Quibi", "Vine", "Google Stadia", "Threads", "Perplexity"]


class Skip(Exception):
    pass


@contextmanager
def broken_key(name: str):
    """Swap a real key for a wrong one, so the service itself says no."""
    real = os.environ.get(name)
    os.environ[name] = "wrong-on-purpose"
    try:
        yield
    finally:
        os.environ.pop(name)
        if real is not None:
            os.environ[name] = real


def exa_fails(_):
    tools = ready_tools()
    if [name for name, _ in tools] != ["Exa", "Tavily"]:
        raise Skip("needs both the Exa and Tavily keys")
    with broken_key("EXA_API_KEY"):
        pages, used, problems = search_with_backup("startup that shut down in 2024", tools)
    assert used == "Tavily" and pages, problems
    return f"{problems[0]}, then Tavily found {len(pages)} pages"


def gemini_fails(folder):
    deck = Deck.load(settings.SAMPLE_DECK)
    game = Game(build_game(deck), deck, "test")
    game.start()
    seen = game.guess("Vine")
    company, guess, about = game.wants_reaction()
    problem = []

    def react(*a):
        try:
            return Brains().react(*a)
        except Exception as err:
            problem.append(err)
            raise

    with broken_key("GOOGLE_API_KEY"):
        comment = LiveReactions(react, 5)(company, guess)
    assert problem, "Gemini answered even with a wrong key"
    game.add_reaction(about, comment)
    assert comment == "" and len(seen["clues"]) == 2 and game.guess("Quibi")["status"] == "guessing"
    return "Gemini refused, and the saved clues kept the game going"


def sources_disagree(_):
    def page(site, year):
        return Page(url=f"https://{site}/a", text=f"Spoonly was launched in {year}. It had ten million users.")
    pages = [page("one.com", 2021), page("two.com", 2023)]
    years = [YearClaim(page=n, kind="started", year=y, quote=f"Spoonly was launched in {y}") for n, y in enumerate((2021, 2023))]
    users = Claim(statement="It had ten million users", support=[
        Support(page=0, quote="It had ten million users", agrees=True),
        Support(page=1, quote="It had ten million users", agrees=False)])
    result = judge(pages, PageReading(years=years, claims=[users]))
    assert result.started is None and not result.facts and result.problem
    return "left out: " + "; ".join(result.left_out)


def clue_leaks(_):
    company = Deck.load(settings.SAMPLE_DECK).companies()[0]
    try:
        type(company)(**{**company.model_dump(), "clues": [f"My name is {company.name}.", *company.clues[1:]]})
    except ValueError:
        pass
    else:
        raise AssertionError("a saved clue leaked the name")
    assert LiveReactions(lambda *_: f"It was {company.name}!", 5)(company, "Vine") == ""
    return f"a clue and a live comment that said '{company.name}' were both refused"


def page_refreshed(folder):
    deck, path = Deck.load(settings.SAMPLE_DECK), str(Path(folder) / "games.sqlite")

    def open_game():
        con = sqlite3.connect(path, check_same_thread=False)
        return con, Game(build_game(deck, SqliteSaver(con)), deck, "test")

    con, game = open_game()
    game.start()
    before = game.guess("Vine")
    con.close()
    con, again = open_game()
    after = again.start()
    con.close()
    assert after == before
    return f"guess {len(after['guesses'])} and {len(after['clues'])} clues were still there"


def sort_ten(folder) -> tuple[int, list[str]]:
    brains, tools, right, lines = Brains(patient=True), ready_tools(), 0, []
    for name, fits in [*((n, True) for n in FITS), *((n, False) for n in DOES_NOT_FIT)]:
        finder = build_finder(brains, tools, Path(folder) / f"{len(lines)}.json")
        end = finder.invoke({"skip": [], "suggested": [name], "fame": {name: 5}, "god_mode": True},
                            {"configurable": {"thread_id": name}, "recursion_limit": 60})
        saved, diary = end["status"] == "saved", end["diary"]
        broke = not saved and any(d.startswith("none read") or d == "the fact check failed" for d in diary)
        why = "kept" if saved else next((d.split(": ", 1)[1] for d in reversed(diary) if d.startswith("drop: ")), diary[-1])
        ok = saved == fits and not broke
        right += ok
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}: {'could not be checked' if broke else why}"
                     f" (should be {'kept' if fits else 'turned down'})")
        print("  " + lines[-1], flush=True)
    return right, lines


def main() -> int:
    options = argparse.ArgumentParser(description="Break things on purpose.")
    options.add_argument("--ten", action="store_true", help="also sort ten real companies")
    asked = options.parse_args()
    tests = [("Exa fails, so Tavily takes over", exa_fails), ("Gemini fails, so the saved clues carry on", gemini_fails),
             ("Sources disagree, so the fact is left out", sources_disagree),
             ("A clue gives away the name, so it is refused", clue_leaks),
             ("The page is refreshed, and the game carries on", page_refreshed)]
    report, failed = [f"# Failure tests, {datetime.now():%b %d, %Y %H:%M}", ""], 0
    with tempfile.TemporaryDirectory() as folder:
        for title, test in tests:
            try:
                mark, note = "PASS", test(folder)
            except Skip as why:
                mark, note = "SKIP", str(why)
            except Exception as err:
                mark, note, failed = "FAIL", f"{type(err).__name__}: {str(err)[:150]}", failed + 1
            print(f"{mark}  {title}\n      {note}", flush=True)
            report.append(f"- {mark}: {title}. {note}")
        if asked.ten:
            print("\nSorting ten companies. This takes a few minutes.")
            try:
                right, lines = sort_ten(folder)
                failed += right < 8
                print(f"\n{'PASS' if right >= 8 else 'FAIL'}  {right} of 10 sorted correctly (the goal is 8)")
                report += ["", f"## {right} of 10 companies sorted correctly", "", *[f"- {x}" for x in lines]]
            except OutOfCalls as err:
                print(f"\nSTOPPED  {err}")
                report += ["", f"Ten-company test stopped: {err}"]
                failed += 1
    REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\nSaved in {REPORT}")
    return failed


if __name__ == "__main__":
    sys.exit(min(main(), 1))
