r"""The game as a LangGraph flow.

    pick -> clue -> wait_guess -> check --wrong--> clue
                        ^           |  \--right or 6 wrong--> grave_end
                        '--not counted                          |
    pick <----------------- next level or try another ----------'

The graph stops at `wait_guess` and `grave_end` with interrupt(), and the
checkpointer saves everything, so a refreshed page carries on where it was.
"""
from __future__ import annotations

import random
from typing import Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .deck import Deck
from .models import LEVELS, MAX_GUESSES, Company, norm


class GameState(TypedDict, total=False):
    level: int
    company_id: str
    played: list[str]
    guesses: list[str]
    clues: list[str]
    reactions: dict[str, str]  # guess number -> live comment, "" if there was none
    solved: list[int]
    notice: str
    status: Literal["guessing", "won", "lost", "finished", "empty"]


def build_game(deck: Deck, checkpointer=None, rng: random.Random | None = None):
    rng = rng or random.Random()

    def pick(state: GameState):
        level = state.get("level", 1)
        choices = deck.available(level, state.get("played", []))
        if not choices:
            return {"status": "empty", "level": level}
        company = rng.choice(choices)
        return {"level": level, "company_id": company.id, "status": "guessing",
                "played": [*state.get("played", []), company.id],
                "guesses": [], "clues": [], "reactions": {}, "notice": ""}

    def clue(state: GameState):
        company = deck.get(state["company_id"])
        return {"clues": [*state["clues"], company.clues[len(state["clues"])]]}

    def wait_guess(state: GameState) -> Command[Literal["check", "wait_guess", "grave_end"]]:
        answer = interrupt("guess")
        if answer.get("give_up"):
            return Command(goto="grave_end", update={"status": "lost", "notice": ""})
        if "reaction" in answer:  # Gemini's comment on the last guess arrived
            return Command(goto="wait_guess", update={
                "reactions": {**state.get("reactions", {}), str(answer["about"]): answer["reaction"]}})
        guess = str(answer.get("guess", "")).strip()[:60]
        if not norm(guess):
            return Command(goto="wait_guess", update={"notice": "Type a company name first."})
        if norm(guess) in map(norm, state["guesses"]):
            return Command(goto="wait_guess", update={"notice": f"You already tried {guess}."})
        return Command(goto="check", update={"guesses": [*state["guesses"], guess], "notice": ""})

    def check(state: GameState) -> Command[Literal["clue", "grave_end"]]:
        guess = state["guesses"][-1]
        if deck.get(state["company_id"]).matches(guess):
            solved = sorted({*state.get("solved", []), state["level"]})
            return Command(goto="grave_end", update={"status": "won", "solved": solved})
        if len(state["guesses"]) >= MAX_GUESSES:
            return Command(goto="grave_end", update={"status": "lost"})
        return Command(goto="clue", update={"notice": f"Not {guess}."})

    def grave_end(state: GameState) -> Command[Literal["pick", "__end__"]]:
        interrupt("continue")
        if state["status"] == "lost":
            return Command(goto="pick")  # same level, different company
        if state["level"] >= max(LEVELS):
            return Command(goto=END, update={"status": "finished"})
        return Command(goto="pick", update={"level": state["level"] + 1})

    graph = StateGraph(GameState)
    for node in (pick, clue, wait_guess, check, grave_end):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "pick")
    graph.add_conditional_edges("pick", lambda s: END if s["status"] == "empty" else "clue",
                                ["clue", END])
    graph.add_edge("clue", "wait_guess")
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


class Game:
    """What the screen talks to. One Game is one player's saved game."""

    def __init__(self, graph, deck: Deck, player: str):
        self._graph, self._deck = graph, deck
        self._config = {"configurable": {"thread_id": player}}

    def _state(self) -> GameState:
        return self._graph.get_state(self._config).values

    def _resume(self, waiting_for: str, answer: dict) -> dict:
        pending = [i.value for i in self._graph.get_state(self._config).interrupts]
        if pending != [waiting_for]:  # a double click, or an old page
            return self.view()
        self._graph.invoke(Command(resume=answer), self._config)
        return self.view()

    def start(self, level: int = 1) -> dict:
        """Start a new game, or carry on with a saved one."""
        state = self._state()
        if not state:
            self._graph.invoke({"level": level}, self._config)
        elif state["status"] == "guessing" and state["company_id"] not in self._deck:
            return self.new_game()  # the company was taken out of the deck
        return self.view()

    def new_game(self) -> dict:
        """Back to level 1. Companies already played are skipped while others are left."""
        played = self._state().get("played", [])
        if not self._deck.available(1, played):
            played = []
        self._graph.invoke({"level": 1, "played": played, "solved": []}, self._config)
        return self.view()

    def guess(self, text: str) -> dict:
        return self._resume("guess", {"guess": text})

    def wants_reaction(self) -> tuple[Company, str, int] | None:
        """The wrong guess that still needs a live comment, if any."""
        s = self._state()
        about = len(s.get("guesses", []))
        if s.get("status") != "guessing" or not about or str(about) in s.get("reactions", {}):
            return None
        return self._deck.get(s["company_id"]), s["guesses"][-1], about

    def add_reaction(self, about: int, text: str) -> dict:
        """Save the comment, unless the player has already guessed again."""
        waiting = self.wants_reaction()
        if not waiting or waiting[2] != about:
            return self.view()
        return self._resume("guess", {"reaction": text, "about": about})

    def give_up(self) -> dict:
        return self._resume("guess", {"give_up": True})

    def carry_on(self) -> dict:
        return self._resume("continue", {"go": True})

    def view(self) -> dict:
        """Everything the screen may show. The answer appears only at the end."""
        s = self._state()
        out = {k: s.get(k) for k in ("level", "status", "notice")}
        out |= {k: list(s.get(k, [])) for k in ("guesses", "clues", "solved")}
        out["reactions"] = [s.get("reactions", {}).get(str(n + 1), "") for n in range(len(out["guesses"]))]
        out["level_name"] = LEVELS[s["level"]]
        out["guesses_left"] = MAX_GUESSES - len(out["guesses"])
        if s["status"] == "empty" or s["company_id"] not in self._deck:
            out |= {"status": "empty", "guesses": [], "clues": [], "reactions": []}
            return out
        company = self._deck.get(s["company_id"])
        over = s["status"] != "guessing"
        out |= {"kind": company.kind, "years": f"{company.started} to {company.closed}"}
        out["clues"] = company.clues[:len(out["clues"])]  # improved clues show up at once
        out["letters"] = _letters(company.name, len(out["guesses"]), over)
        if over:
            out["answer"] = company.model_dump(include={"name", "started", "closed", "cause", "story"})
        return out


def _letters(name: str, wrong: int, over: bool) -> list[str | None]:
    """The name with hidden letters as None. Each wrong guess uncovers one, starting with the first."""
    spots = [i for i, ch in enumerate(name) if ch.isalnum()]
    order = [spots[0], *random.Random(name).sample(spots[1:], len(spots) - 1)]
    # never uncover more than half of a short name
    shown = set(order[: min(wrong, len(spots) // 2)])
    return [ch if over or i not in spots or i in shown else None for i, ch in enumerate(name)]
