"""The web app. Run it with: uv run streamlit run app.py"""
import hmac
import os
import re
import sqlite3
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import streamlit as st
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from buried import settings

settings.load()
from buried.clues import LiveReactions  # noqa: E402
from buried.deck import Deck  # noqa: E402
from buried.game import Game, build_game  # noqa: E402

st.set_page_config(page_title="Who's buried here?", page_icon="🪦", layout="wide")
SCREEN = Path(__file__).parent / "screen"


@st.cache_resource
def saver(path: str) -> SqliteSaver:
    return SqliteSaver(sqlite3.connect(path, check_same_thread=False))


@st.cache_resource
def brains():
    from buried.brains import Brains
    return Brains()


@st.cache_resource
def reactions():
    """Gemini comments on wrong guesses when there is a key. Also a few helpers to run it in."""
    if not os.getenv("GOOGLE_API_KEY"):
        return None, None
    return LiveReactions(lambda *a: brains().react(*a), int(os.getenv("DAILY_AI_COMMENTS", "200"))), ThreadPoolExecutor(8)


@st.cache_resource(max_entries=2)
def game_graph(path: str, changed: float):
    """Built again whenever the deck file changes, so new companies show up at once."""
    deck = Deck.load(path)
    return build_game(deck, saver(str(settings.GAMES))), deck


def grave_screen():
    parts = {kind: (SCREEN / f"grave.{kind}").read_text(encoding="utf-8") for kind in ("html", "css", "js")}
    return st.components.v2.component("graveyard", **parts)


def play() -> None:
    # leave room for the menu when it is there, and hide the empty bar when it isn't
    menu = bool(os.getenv("ADMIN_PASSWORD"))
    st.html(f"<style>.stMainBlockContainer{{padding:{'3.75rem' if menu else '0'} 0 0!important;max-width:none!important}}"
            f"[data-testid=stHeader]{{{'background:#2a1230' if menu else 'display:none'}}}</style>")
    path = settings.DECK if settings.DECK.exists() else settings.SAMPLE_DECK
    graph, deck = game_graph(str(path), path.stat().st_mtime)

    def on_move() -> None:
        move = st.session_state.grave.get("move") or {}
        kind = move.get("type")
        st.session_state.tick = st.session_state.get("tick", 0) + 1
        if kind == "hello":
            player = str(move.get("player", ""))
            st.session_state.player = player if re.fullmatch(r"[0-9a-zA-Z-]{12,64}", player) else str(uuid.uuid4())
            return
        if "player" not in st.session_state:
            return
        game = Game(graph, deck, st.session_state.player)
        if kind == "guess":
            game.guess(str(move.get("text", "")))
        elif kind in ("give_up", "carry_on", "new_game"):
            getattr(game, kind)()

    game = None
    if "player" in st.session_state:
        game = Game(graph, deck, st.session_state.player)
        view = game.start()
        data = {"view": view, "tick": st.session_state.get("tick", 0)}
    else:
        data = {"hello": True}
    grave_screen()(key="grave", data=data, on_move_change=on_move)

    # The saved clue is already on screen. Now fetch Gemini's comment and add it when it comes.
    react, helpers = reactions()
    waiting = game.wants_reaction() if game and react else None
    if waiting:
        company, guess, about = waiting
        job, spot = helpers.submit(react, company, guess), st.empty()
        while not job.done():
            time.sleep(0.1)
            spot.empty()  # lets Streamlit drop this wait as soon as the player guesses again
        game.add_reaction(about, job.result())
        st.session_state.tick = st.session_state.get("tick", 0) + 1
        st.rerun()


def approve() -> None:
    st.title("Approve a company")
    if not st.session_state.get("owner"):
        with st.form("door"):
            typed = st.text_input("Password", type="password")
            if st.form_submit_button("Open"):
                if hmac.compare_digest(typed.encode(), os.environ["ADMIN_PASSWORD"].encode()):
                    st.session_state.owner = True
                    st.rerun()
                time.sleep(1)
                st.error("That's not the password.")
        return

    from buried.brains import OutOfCalls
    from buried.finder import build_finder
    from buried.search import ready_tools

    tools = ready_tools()
    if not tools or not os.getenv("GOOGLE_API_KEY"):
        st.warning("The agent needs a Gemini key and an Exa or Tavily key in .env.")
        return
    finder = build_finder(brains(), tools, settings.DECK, saver(str(settings.FINDER)))

    def run(step) -> None:
        with st.status("The agent is digging...", expanded=True) as box:
            shown = 0
            try:
                for state in finder.stream(step, config(), stream_mode="values"):
                    diary = state.get("diary", [])
                    for line in diary[shown:]:
                        st.write(line)
                    shown = len(diary)
            except OutOfCalls as err:
                box.update(label=str(err), state="error")
                st.stop()
            box.update(label="Done digging", state="complete")

    def config() -> dict:
        return {"configurable": {"thread_id": st.session_state.dig}, "recursion_limit": 200}

    saved = Deck.load(settings.DECK)
    counts = ", ".join(f"{len(saved.available(n, []))} {name}" for n, name in ((1, "easy"), (2, "medium"), (3, "hard")))
    st.write(f"In the game now: {counts}.")
    waiting = finder.get_state(config()).interrupts if "dig" in st.session_state else ()
    if not waiting:
        name = st.text_input("Company to try first (optional)", placeholder="Artifact")
        if st.button("Find a company", type="primary"):
            st.session_state.dig = f"web-{uuid.uuid4()}"
            run({"skip": [], "suggested": [name] if name.strip() else []})
            st.rerun()
        if "dig" in st.session_state:
            st.info((finder.get_state(config()).values.get("diary") or ["Nothing yet"])[-1])
        if saved.names():
            st.download_button("Download the deck", settings.DECK.read_bytes(), "deck.json", "application/json")
        return

    ask = waiting[0].value
    p = ask["puzzle"]
    st.header(f"{p['name']}, {p['started']} to {p['closed']}")
    st.write(p["story"])
    st.write(f"**Cause of death:** {p['cause']}")
    if ask["fame"]:
        st.write(f"**How famous?** {ask['fame']} out of 5, by Gemini's guess")
    clues, facts = st.columns(2)
    with clues:
        st.subheader("Clues")
        for n, clue in enumerate(p["clues"], 1):
            st.write(f"{n}. {clue}")
    with facts:
        st.subheader("Checked facts")
        for f in ask["facts"]:
            links = " · ".join(f"[source {n}]({url})" for n, url in enumerate(f["sources"], 1))
            st.write(f"- {f['text']} ({links})")
        for line in ask["left_out"]:
            st.write(f"- :red[Left out:] {line}")
    level = st.radio("Level", [1, 2, 3], index=ask["suggested_level"] - 1, format_func=lambda n: {1: "1 Easy", 2: "2 Medium", 3: "3 Hard"}[n], horizontal=True)
    yes, no = st.columns(2)
    if yes.button("Bury it in the game", type="primary", width="stretch"):
        run(Command(resume={"approve": True, "level": level}))
        st.rerun()
    if no.button("Throw it out and look again", width="stretch"):
        run(Command(resume={"approve": False}))
        st.rerun()


pages = [st.Page(play, title="Play", default=True)]
if os.getenv("ADMIN_PASSWORD"):
    pages.append(st.Page(approve, title="Approve a company"))
st.navigation(pages, position="top" if len(pages) > 1 else "hidden").run()
