# Who's buried here?

A guessing game about popular companies and products that started after 2020 and shut down by 2026.
Built with LangGraph, LangChain and Streamlit.

## Set up

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.15 and every library for you.

    uv sync

Put your keys in `.env`, then check them:

    uv run check_keys.py

## Use it

    uv run streamlit run app.py      # play in the browser
    uv run dig.py                    # the agent finds a company and waits for your approval
    uv run dig.py --try "CNN+"       # try a company you name first
    uv run dig.py --improve data/easier_clues.json   # clearer clues for the saved companies
    uv run failure_tests.py --ten    # break things on purpose, then sort ten real companies
    uv run dig.py --add data/new_companies.json   # add 30 ready-made companies
    uv run dig.py --god-mode         # fill the deck to 100 companies without asking you
    uv run dig.py --move Gas 2       # change a saved company's level
    uv run play.py                   # play three sample companies in the terminal, no keys needed
    uv run pytest                    # run the tests, no keys needed

Add `ADMIN_PASSWORD=...` to `.env` to get an "Approve a company" page in the browser too.
`DAILY_AI_COMMENTS` limits how many live comments Gemini writes a day (200 if you don't set it).

## How a fact is trusted

The AI proposes facts with exact quotes. Plain code keeps a fact only if the quotes are really on
pages from two different sites and no page disagrees. Nothing is saved until you approve it.
