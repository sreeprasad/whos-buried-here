"""The agent that finds a dead company and turns it into a puzzle.

    decide --> find ------> decide
          \\-> look_up ----> decide      (searches, then checks every fact)
          \\-> drop -------> decide
          \\-> write --> approve --> save or drop

`decide` is the AI choosing its own next step. Plain code then checks that the
step is allowed, so the AI can't skip the fact check or your approval.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from threading import Lock
from typing import Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .brains import Move, OutOfCalls
from .deck import Deck
from .facts import Checked, judge
from .models import Company, norm
from .search import Page, Search, search_with_backup

log = logging.getLogger(__name__)
MAX_STEPS = 14
MAX_LOOKUPS = 3
MIN_FAME = 3
LEVEL_BY_FAME = {5: 1, 4: 2, 3: 3, 2: 3, 1: 3}
saving = Lock()
BACKUP_SEARCHES = [
    "popular startups and apps launched after 2020 that shut down",
    "remembering the startups we lost 2023 2024 2025",
    "viral app launched 2022 shutting down announcement",
    "AI startup founded 2022 shut down 2025 2026",
    "streaming service or social network launched 2021 discontinued",
]


class FinderState(TypedDict, total=False):
    skip: list[str]          # already used, dropped or rejected
    god_mode: bool           # save without asking, and stop after the suggested names
    suggested: list[str]     # names you asked it to try first
    candidates: list[str]
    fame: dict[str, int]     # name -> 1 to 5, the AI's guess
    company: str
    pages: list[dict]
    checked: dict | None
    lookups: int
    move: dict
    steps: int
    diary: list[str]         # what the agent did, in plain words
    puzzle: dict | None
    status: Literal["working", "saved", "stopped"]


def build_finder(brains, tools: list[tuple[str, Search]], deck_path: str | Path, checkpointer=None):

    def clear(state: FinderState, note: str) -> dict:
        """Forget the current company and never pick it again."""
        name = state.get("company", "")
        return {"company": "", "pages": [], "checked": None, "lookups": 0, "puzzle": None,
                "skip": [*state["skip"], name] if name else state["skip"],
                "diary": [*state["diary"], note]}

    def begin(state: FinderState):
        skip = [*state.get("skip", []), *Deck.load(deck_path).names()]
        first = [n.strip() for n in state.get("suggested", []) if norm(n) and norm(n) not in map(norm, skip)]
        return {"skip": skip, "candidates": first, "fame": state.get("fame", {}), "god_mode": state.get("god_mode", False),
                "company": "", "pages": [], "checked": None, "lookups": 0, "steps": 0, "diary": [],
                "puzzle": None, "status": "working"}

    def usual_move(state: FinderState) -> Move:
        """A sensible next step without AI. Used when the AI fails or picks a step that isn't allowed."""
        if state["company"] and state["checked"]:
            checked = Checked(**state["checked"])
            if not checked.problem:
                return Move(action="write", why="Everything is confirmed")
            if checked.hopeless or state["lookups"] >= (2 if state["god_mode"] else MAX_LOOKUPS):
                return Move(action="drop", why=checked.problem)
            return Move(action="look_up", company=state["company"], why=checked.problem,
                        query=f"{state['company']} company founded launched year shut down closed why")
        if state["candidates"]:
            name = state["candidates"][0]
            return Move(action="look_up", company=name, query=f"{name} startup app launched shut down", why="Next in line")
        return Move(action="find", query=BACKUP_SEARCHES[state["steps"] % len(BACKUP_SEARCHES)], why="No company to work on")

    def allowed(move: Move, state: FinderState) -> bool:
        checked = Checked(**state["checked"]) if state["checked"] else None
        if move.action == "write":
            return bool(checked and not checked.problem)
        if move.action == "drop":
            return bool(state["company"])
        if move.action == "look_up":
            target = move.company or state["company"]
            new = norm(target) != norm(state["company"])
            if not move.query.strip() or not norm(target) or norm(target) in map(norm, state["skip"]):
                return False
            if new:
                return not state["company"] and norm(target) in map(norm, state["candidates"])
            return state["lookups"] < MAX_LOOKUPS and not (checked and checked.hopeless)
        return bool(move.query.strip()) and not state["company"]

    def decide(state: FinderState) -> Command[Literal["find", "look_up", "drop", "write", "__end__"]]:
        if state["steps"] >= MAX_STEPS:
            return Command(goto=END, update={"status": "stopped",
                           "diary": [*state["diary"], f"Stopped after {MAX_STEPS} steps without a good company"]})
        if state["god_mode"]:  # one company at a time by fixed rules, which saves AI calls
            if not state["company"] and not state["candidates"]:
                return Command(goto=END, update={"status": "stopped"})
            move = usual_move(state)
            return Command(goto=move.action, update={"move": move.model_dump(), "steps": state["steps"] + 1,
                           "diary": [*state["diary"], f"{move.action}: {move.why}"]})
        checked = Checked(**state["checked"]) if state["checked"] else None
        situation = "\n".join([
            f"Current company: {state['company'] or 'none'}",
            f"Still missing: {(checked.problem or 'nothing, it is ready') if checked else 'not looked up yet'}",
            f"Confirmed facts: {len(checked.facts) if checked else 0}",
            f"Look-ups used on it: {state['lookups']} of {MAX_LOOKUPS}",
            f"Waiting companies: {', '.join(state['candidates'][:10]) or 'none'}",
            f"Never use: {', '.join(state['skip']) or 'none'}",
            "What you did so far:", *[f"- {d}" for d in state["diary"][-8:]]])
        try:
            move = brains.next_move(situation)
        except Exception as err:
            log.warning("Planner failed: %s", err)
            move = None
        note = ""
        if move is None or not allowed(move, state):
            note = " (backup plan)"
            move = usual_move(state)
        label = {"find": "Search for companies", "look_up": f"Look up {move.company or state['company']}",
                 "drop": f"Drop {state['company']}", "write": f"Write the puzzle for {state['company']}"}[move.action]
        return Command(goto=move.action, update={"move": move.model_dump(), "steps": state["steps"] + 1,
                       "diary": [*state["diary"], f"{label}: {move.why}{note}"]})

    def find(state: FinderState):
        pages, tool, problems = search_with_backup(state["move"]["query"], tools)
        names: list = []
        if pages:
            try:
                names = brains.read_names(pages, state["skip"])
            except OutOfCalls:
                raise
            except Exception as err:
                log.warning("Reading names failed: %s", err)
                problems.append("couldn't read the results")
        known = {*map(norm, state["skip"]), *map(norm, state["candidates"])}
        new = {n.name: n.fame for n in names if norm(n.name) and norm(n.name) not in known}
        fresh = sorted((n for n in new if new[n] >= MIN_FAME), key=lambda n: -new[n])
        return {"candidates": [*state["candidates"], *fresh], "fame": {**state["fame"], **new},
                "diary": [*state["diary"], *problems, f"{tool} gave {len(pages)} pages and {len(fresh)} new names"
                          + (f", and {len(new) - len(fresh)} too little known" if len(new) > len(fresh) else "")]}

    def look_up(state: FinderState):
        name = state["move"]["company"] or state["company"]
        same = norm(name) == norm(state["company"])
        old = [Page(**p) for p in state["pages"]] if same else []
        # Tavily first here, so a normal run uses both tools
        pages, tool, problems = search_with_backup(state["move"]["query"], tools[::-1])
        seen = {p.url for p in old}
        pages = [*old, *[p for p in pages if p.url not in seen]][:14]
        checked = None
        if pages:
            try:
                checked = judge(pages, brains.read_facts(name, pages))
            except OutOfCalls:
                raise
            except Exception as err:
                log.warning("Fact check failed: %s", err)
                problems.append("the fact check failed")
        checked = checked or (Checked(**state["checked"]) if same and state["checked"] else Checked())
        result = checked.problem or f"ready, with {len(checked.facts)} confirmed facts"
        by = f", {brains.checked_by} checked them" if getattr(brains, "checked_by", "") else ""
        return {"company": name, "pages": [p.model_dump() for p in pages], "checked": checked.model_dump(),
                "lookups": state["lookups"] + 1 if same else 1,
                "candidates": [c for c in state["candidates"] if norm(c) != norm(name)],
                "diary": [*state["diary"], *problems, f"{tool} read {len(pages)} pages{by}: {result}"]}

    def drop(state: FinderState):
        return clear(state, f"Dropped {state['company']}")

    def write(state: FinderState) -> Command[Literal["approve", "decide"]]:
        checked, name, complaint = Checked(**state["checked"]), state["company"], ""
        for _ in range(3):
            try:
                draft = brains.write_puzzle(name, checked.started, checked.closed, checked.facts, complaint)
                clues = [c.strip() for c in draft.clues]
                if len(set(map(norm, clues))) != 6 or not all(clues):
                    raise ValueError("Write exactly six different clues")
                company = Company(id=re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"), name=name,
                                  aliases=[a for a in draft.aliases if len(norm(a)) > 1], level=1, kind=draft.kind.strip()[:40], started=checked.started, closed=checked.closed,
                                  clues=clues, cause=draft.cause, story=draft.story,
                                  facts=[f.text for f in checked.facts],
                                  sources=sorted({u for f in checked.facts for u in f.sources} | set(checked.year_sources)))
                return Command(goto="approve", update={"puzzle": company.model_dump()})
            except OutOfCalls:
                raise
            except Exception as err:  # bad draft or AI failure: say why and try again
                log.warning("Puzzle rejected: %s", err)
                complaint = str(err)[:300]
        return Command(goto="decide", update=clear(state, f"Dropped {name}: no good clues after three tries"))

    def approve(state: FinderState) -> Command[Literal["save", "decide"]]:
        fame = state["fame"].get(state["company"])
        if state["god_mode"]:
            puzzle = {**state["puzzle"], "level": LEVEL_BY_FAME.get(fame, 3), "approved_by": "god mode"}
            return Command(goto="save", update={"puzzle": puzzle})
        answer = interrupt({"puzzle": state["puzzle"], "fame": fame,
                            "suggested_level": LEVEL_BY_FAME.get(fame, 2),
                            "left_out": state["checked"]["left_out"],
                            "facts": state["checked"]["facts"]})
        if answer.get("approve") is True and answer.get("level") in (1, 2, 3):
            return Command(goto="save", update={"puzzle": {**state["puzzle"], "level": answer["level"]}})
        return Command(goto="decide", update=clear(state, f"You rejected {state['company']}") | {"steps": 0})

    def save(state: FinderState):
        with saving:  # god mode saves from several companies at once
            deck = Deck.load(deck_path)
            deck.add(Company(**state["puzzle"]))
            deck.save(deck_path)
        return {"status": "saved", "diary": [*state["diary"], f"Saved {state['company']}"]}

    graph = StateGraph(FinderState)
    for node in (begin, decide, find, look_up, drop, write, approve, save):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "begin")
    for node in ("begin", "find", "look_up", "drop"):
        graph.add_edge(node, "decide")
    graph.add_edge("save", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())
