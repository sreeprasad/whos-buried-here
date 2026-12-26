"""The approval page, driven without a browser and with pretend AI and search."""
import pytest
from streamlit.testing.v1 import AppTest

from buried import settings
from buried.deck import Deck
from test_finder import FakeBrains, tools


@pytest.fixture
def page(tmp_path, monkeypatch):
    import streamlit as st
    st.cache_resource.clear()
    for name in ("DECK", "GAMES", "FINDER"):
        monkeypatch.setattr(settings, name, tmp_path / name)
    monkeypatch.setattr(settings, "load", lambda: None)
    monkeypatch.setenv("GOOGLE_API_KEY", "x"); monkeypatch.setenv("ADMIN_PASSWORD", "open sesame")
    monkeypatch.setattr("buried.brains.Brains", FakeBrains)
    monkeypatch.setattr("buried.search.ready_tools", tools)

    def script():
        import runpy
        from buried import settings
        import streamlit as st
        real = st.navigation
        st.navigation = lambda pages, **k: type("N", (), {"run": lambda self: None})()
        try:
            space = runpy.run_path(str(settings.ROOT / "app.py"))
        finally:
            st.navigation = real
        space["approve"]()
    return AppTest.from_function(script, default_timeout=30)


def press(at, label):
    next(b for b in at.button if b.label == label).click().run()


def unlock(at, password="open sesame"):
    at.run(); at.text_input[0].set_value(password); press(at, "Open")


def test_wrong_password_shows_nothing(page):
    unlock(page, "guess")
    assert page.error and not any(b.label == "Find a company" for b in page.button)


def test_find_then_approve_on_the_web(page):
    unlock(page); press(page, "Find a company")
    assert not page.exception and any("Spoonly" in h.value for h in page.header) and not settings.DECK.exists()
    page.radio[0].set_value(3); press(page, "Bury it in the game")
    assert not page.exception and Deck.load(settings.DECK).get("spoonly").level == 3


def test_reject_on_the_web_saves_nothing(page):
    unlock(page); press(page, "Find a company"); press(page, "Throw it out and look again")
    assert not page.exception and not settings.DECK.exists()
