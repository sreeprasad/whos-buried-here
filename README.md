# Who's buried here?

A guessing game about popular companies and products that started after 2020 and shut down by 2026.
Built with LangGraph, LangChain and Streamlit.

https://whos-buried-here-484773567047.us-west1.run.app/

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

## How a fact is trusted

The AI proposes facts with exact quotes. Plain code keeps a fact only if the quotes are really on
pages from two different sites and no page disagrees. Nothing is saved until you approve it.

## How we know a fact is true

AI can make things up, so we never trust it on its own. Every fact goes through five steps:

1. **Exa and Tavily search the web.** They find pages about the company. If one stops working, the other takes over.
2. **Gemini reads the pages.** It writes down facts and copies the exact words that prove each one.
3. **Python Code checks Gemini's work.** It looks for those exact words on the real page. If they aren't there, the fact is thrown away.
4. **Python Code counts the websites.** At least two different websites must say the same thing. If any page disagrees, the fact is thrown away.
5. **A person says yes or no.** LangGraph pauses the agent and waits. Nothing is saved until a person says yes.

**Example:** one website says a company started in 2021, and another says 2023. We don't guess. We leave the year out.


`--god-mode` skips step 5, so no person checks those companies. 

