import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from buried.brains import Candidate, Draft, Move, OutOfCalls
from buried.deck import Deck
from buried.facts import Claim, PageReading, Support, YearClaim, judge
from buried.finder import MAX_STEPS, build_finder
from buried.search import Page, SearchFailed, search_with_backup

FACTS = ["It sold talking spoons", "Two chefs founded it", "Ten million people used it", "It ran out of money"]


def page(site, start=2022, close=2024, extra=""):
    return Page(url=f"https://www.{site}/a", text=f"Spoonly was launched in {start}. Spoonly shut down in {close}. "
                                                 + ". ".join(FACTS) + ". " + extra)


def reading(pages, facts=FACTS, **kw):
    years = []
    for i, p in enumerate(pages):
        words = p.text.split()
        years += [YearClaim(page=i, kind="started", year=int(words[4][:4]), quote=" ".join(words[:5])),
                  YearClaim(page=i, kind="closed", year=int(words[9][:4]), quote=" ".join(words[5:10]))]
    claims = [Claim(statement=f, support=[Support(page=i, quote=f, agrees=True) for i in range(len(pages))]) for f in facts]
    return PageReading(years=years, claims=claims, **kw)


GOOD = [page("one.com"), page("two.com")]


class FakeBrains:
    """Stands in for Gemini and Nebius. Each part can be told to misbehave."""
    def __init__(self, moves=None, names=("Spoonly",), read=None, drafts=None):
        self.moves, self.names, self.read, self.drafts = iter(moves or []), list(names), read, iter(drafts or [])
        self.seen = []

    def next_move(self, situation):
        self.seen.append(situation)
        move = next(self.moves, None)
        if move is None:
            raise TimeoutError("planner down")
        return move

    def read_names(self, pages, skip):
        return [n if isinstance(n, Candidate) else Candidate(name=n, fame=4) for n in self.names]

    def read_facts(self, company, pages):
        return self.read(company, pages) if self.read else reading(pages)

    def write_puzzle(self, company, started, closed, facts, complaint):
        d = next(self.drafts, None)
        if isinstance(d, Exception):
            raise d
        return d or Draft(aliases=["", "Spoonly app"], clues=[f"Clue number {n}" for n in range(6)], cause="Broke", story="It sold spoons.")


def tools(pages=GOOD, exa=None, tavily=None):
    return [("Exa", exa or (lambda q: pages)), ("Tavily", tavily or (lambda q: pages))]


def boom(q):
    raise SearchFailed("401")


def run(tmp_path, brains, t=None, saver=None, thread="t"):
    f = build_finder(brains, t or tools(), tmp_path / "deck.json", saver)
    c = {"configurable": {"thread_id": thread}, "recursion_limit": 200}
    f.invoke({"skip": []}, c)
    return f, c


def test_nothing_is_saved_without_approval(tmp_path):
    f, c = run(tmp_path, FakeBrains())
    assert f.get_state(c).interrupts and not (tmp_path / "deck.json").exists()
    out = f.invoke(Command(resume={"approve": True, "level": 2}), c)
    assert out["status"] == "saved"
    saved = Deck.load(tmp_path / "deck.json").get("spoonly")
    assert (saved.level, saved.started, saved.closed) == (2, 2022, 2024) and len(saved.sources) == 2 and saved.facts == FACTS


@pytest.mark.parametrize("answer", [{"approve": False}, {"approve": True}, {"approve": True, "level": 9}, {"approve": "yes", "level": 1}])
def test_anything_but_a_clear_yes_is_a_no(tmp_path, answer):
    f, c = run(tmp_path, FakeBrains())
    f.invoke(Command(resume=answer), c)
    assert not (tmp_path / "deck.json").exists() and "Spoonly" in f.get_state(c).values["skip"]


def test_tavily_takes_over_when_exa_fails_and_back(tmp_path):
    for t in (tools(exa=boom), tools(tavily=boom)):
        f, c = run(tmp_path, FakeBrains(), t)
        s = f.get_state(c)
        assert s.interrupts and any("failed (SearchFailed)" in d for d in s.values["diary"])


def test_one_search_tool_is_enough(tmp_path):
    f, c = run(tmp_path, FakeBrains(), [("Exa", lambda q: GOOD)])
    s = f.get_state(c)
    assert s.interrupts and not any("failed" in d for d in s.values["diary"])


def test_only_tools_with_a_key_are_used(monkeypatch):
    import dig
    monkeypatch.setenv("EXA_API_KEY", "x"); monkeypatch.setenv("TAVILY_API_KEY", "")
    assert [name for name, _ in dig.search_tools()] == ["Exa"]
    monkeypatch.setenv("EXA_API_KEY", "")
    with pytest.raises(SystemExit):
        dig.search_tools()


def test_both_searches_down_stops_politely(tmp_path):
    f, c = run(tmp_path, FakeBrains(), tools(exa=boom, tavily=boom))
    v = f.get_state(c).values
    assert v["status"] == "stopped" and v["steps"] == MAX_STEPS


def test_planner_chooses_its_own_search(tmp_path):
    asked = []
    def spy(q):
        asked.append(q); return GOOD
    b = FakeBrains([Move(action="find", query="dead spoon startups", why="x"),
                    Move(action="look_up", company="Spoonly", query="Spoonly founder", why="x")])
    f, c = run(tmp_path, b, tools(exa=spy, tavily=spy))
    assert asked == ["dead spoon startups", "Spoonly founder"] and f.get_state(c).interrupts


def test_planner_cannot_skip_the_fact_check(tmp_path):
    b = FakeBrains([Move(action="write", why="trust me")] * 3)
    f, c = run(tmp_path, b)
    diary = f.get_state(c).values["diary"]
    assert "backup plan" in diary[0] and any(d.startswith("Look up Spoonly") for d in diary)


def test_old_company_is_dropped_and_next_one_tried(tmp_path):
    def read(name, pages):
        old = [page("one.com", 2016), page("two.com", 2016)]
        return reading(old if name == "Oldie" else GOOD)
    def look(q):
        return [page("one.com", 2016), page("two.com", 2016)] if "Oldie" in q else GOOD
    f, c = run(tmp_path, FakeBrains(names=["Oldie", "Spoonly"], read=read), tools(exa=look, tavily=look))
    v = f.get_state(c).values
    assert v["company"] == "Spoonly" and "Oldie" in v["skip"]


def test_company_already_in_the_game_is_skipped(tmp_path):
    f, c = run(tmp_path, FakeBrains()); f.invoke(Command(resume={"approve": True, "level": 1}), c)
    f, c = run(tmp_path, FakeBrains(), thread="again")
    assert f.get_state(c).values["status"] == "stopped"


def test_leaky_and_broken_drafts_are_rewritten(tmp_path):
    leak = Draft(aliases=[], clues=["I am Spoonly", *"abcde"], cause="x", story="x")
    short = Draft(aliases=[], clues=["one"], cause="x", story="x")
    f, c = run(tmp_path, FakeBrains(drafts=[leak, short]))
    assert f.get_state(c).interrupts
    f, c = run(tmp_path, FakeBrains(drafts=[leak, short, RuntimeError("down")]))
    assert "Spoonly" in f.get_state(c).values["skip"]


def test_approval_survives_a_restart(tmp_path):
    con = sqlite3.connect(tmp_path / "f.sqlite", check_same_thread=False)
    run(tmp_path, FakeBrains(), saver=SqliteSaver(con)); con.close()
    con = sqlite3.connect(tmp_path / "f.sqlite", check_same_thread=False)
    f = build_finder(FakeBrains(), tools(), tmp_path / "deck.json", SqliteSaver(con))
    out = f.invoke(Command(resume={"approve": True, "level": 3}), {"configurable": {"thread_id": "t"}})
    assert out["status"] == "saved"; con.close()


# --- the fact check itself ---

def test_two_pages_of_one_site_count_once():
    pages = [page("one.com"), Page(url="https://blog.one.com/b", text=GOOD[0].text)]
    out = judge(pages, reading(pages))
    assert out.started is None and not out.facts and "only one source" in out.left_out[-1]


def test_sources_that_disagree_drop_the_fact():
    r = reading(GOOD); r.claims[0].support[1].agrees = False
    out = judge(GOOD, r)
    assert FACTS[0] not in [f.text for f in out.facts] and any("disagree" in x for x in out.left_out)


def test_year_needs_a_clear_majority():
    split = [page("one.com"), page("two.com"), page("three.com", close=2023), page("four.com", close=2023)]
    assert judge(split, reading(split)).closed is None
    clear = [page("one.com"), page("two.com"), page("three.com", close=2023)]
    assert judge(clear, reading(clear)).closed == 2024


def test_invented_quotes_are_ignored():
    r = reading(GOOD, facts=["It won an Oscar"])
    r.years[0].quote = "Spoonly was born in 2022"; r.years[0].page = 99
    out = judge(GOOD, r)
    assert not out.facts and "no real quote" in out.left_out[-1] and out.started is None


def test_still_running_is_never_used():
    assert "still running" in judge(GOOD, reading(GOOD, still_running=True)).problem


def test_backup_reports_what_broke():
    assert search_with_backup("q", tools(exa=lambda q: [])) == (GOOD, "Tavily", ["Exa found nothing"])


def test_exa_and_tavily_hidden_errors_are_raised(monkeypatch):
    from langchain_exa import ExaSearchResults
    from langchain_tavily import TavilySearch
    from buried.search import exa_search, tavily_search
    monkeypatch.setenv("EXA_API_KEY", "x"); monkeypatch.setenv("TAVILY_API_KEY", "x")
    monkeypatch.setattr(ExaSearchResults, "_run", lambda *a, **k: "ValueError('401')")
    monkeypatch.setattr(TavilySearch, "_run", lambda *a, **k: {"error": ValueError("401")})
    for tool in (exa_search, tavily_search):
        with pytest.raises(SearchFailed):
            tool("q")


class FakeModel:
    def __init__(self, answer):
        self.answer = answer
    def with_structured_output(self, *a, **k):
        return self
    def invoke(self, _):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_gemini_checks_facts_when_nebius_is_missing_or_down(monkeypatch):
    from buried.brains import CAREFUL, Brains
    monkeypatch.setenv("GOOGLE_API_KEY", "x"); monkeypatch.setenv("NEBIUS_API_KEY", "")
    assert [n for n, _ in Brains().checkers] == CAREFUL
    monkeypatch.setenv("NEBIUS_API_KEY", "x")
    b = Brains()
    assert [n for n, _ in b.checkers] == ["Nebius", *CAREFUL]
    good = reading(GOOD)
    for nebius, who in ((good, "Nebius"), (TimeoutError(), "Gemini"), (None, "Gemini")):
        b.checkers = [("Nebius", FakeModel(nebius)), ("Gemini", FakeModel(good))]
        assert b.read_facts("Spoonly", GOOD) is good and b.checked_by == who
    b.checkers = [("Nebius", FakeModel(TimeoutError()))]
    with pytest.raises(RuntimeError):
        b.read_facts("Spoonly", GOOD)


@pytest.fixture
def brains(monkeypatch):
    from buried import brains as b
    monkeypatch.setenv("GOOGLE_API_KEY", "x"); monkeypatch.setattr(b, "BUSY_WAIT", 0)
    return b.Brains


DAY = RuntimeError("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier")
MOVE = Move(action="find", query="q", why="w")


def test_used_up_model_hands_over_and_is_not_asked_again(brains):
    b = brains(); big = FakeModel(DAY)
    models = [("big", big), ("small", FakeModel(MOVE))]
    assert b._ask(models, Move, "?") == (MOVE, "small")
    big.answer = MOVE
    assert b._ask(models, Move, "?") == (MOVE, "small")


def test_every_model_used_up_says_so(brains):
    with pytest.raises(OutOfCalls, match="midnight"):
        brains()._ask([("big", FakeModel(DAY))], Move, "?")


def test_patient_brains_wait_for_a_busy_model(brains):
    class Busy(FakeModel):
        left = 2
        def invoke(self, _):
            self.left -= 1
            if self.left >= 0:
                raise RuntimeError("429 per minute")
            return MOVE
    assert brains(patient=True)._ask([("m", Busy(None))], Move, "?") == (MOVE, "m")
    with pytest.raises(RuntimeError):
        brains()._ask([("m", Busy(None))], Move, "?")


def test_little_known_companies_are_skipped_and_famous_ones_go_first(tmp_path):
    names = [Candidate(name="Nobody", fame=1), Candidate(name="Known", fame=3), Candidate(name="Spoonly", fame=5)]
    f, c = run(tmp_path, FakeBrains(names=names))
    s = f.get_state(c)
    ask = s.interrupts[0].value
    assert s.values["company"] == "Spoonly" and s.values["candidates"] == ["Known"]
    assert (ask["fame"], ask["suggested_level"]) == (5, 1)


def test_your_suggestion_is_tried_first(tmp_path):
    f = build_finder(FakeBrains(names=["Other"]), tools(), tmp_path / "deck.json")
    c = {"configurable": {"thread_id": "s"}, "recursion_limit": 200}
    f.invoke({"skip": [], "suggested": [" Spoonly ", ""]}, c)
    s = f.get_state(c)
    assert s.values["company"] == "Spoonly" and s.interrupts[0].value["suggested_level"] == 2


def test_move_a_company_to_another_level(tmp_path):
    f, c = run(tmp_path, FakeBrains()); f.invoke(Command(resume={"approve": True, "level": 1}), c)
    deck = Deck.load(tmp_path / "deck.json"); deck.set_level("spoonly", 3); deck.save(tmp_path / "deck.json")
    assert Deck.load(tmp_path / "deck.json").get("spoonly").level == 3
    with pytest.raises(SystemExit):
        deck.set_level("Nope", 1)
