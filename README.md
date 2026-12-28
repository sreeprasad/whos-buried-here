# Who's buried here?

A guessing game about popular companies and products that started after 2020 and shut down by 2026.
Built with LangGraph, LangChain and Streamlit.

https://whos-buried-here-484773567047.us-west1.run.app/

<img width="1920" height="909" alt="Screenshot 2026-12-27 at 21 47 35" src="https://github.com/user-attachments/assets/6ef52bcb-3825-482d-8766-b276596b8678" />


## How I build

<img width="3886" height="1962" alt="whos_buried_here" src="https://github.com/user-attachments/assets/0ea5ca85-3792-401f-93f4-0545c6a8116a" />


## How we know a fact is true

AI can make things up, so we never trust it on its own. Every fact goes through five steps:

1. **Exa and Tavily search the web.** They find pages about the company. If one stops working, the other takes over.
2. **Gemini reads the pages.** It writes down facts and copies the exact words that prove each one.
3. **Python Code checks Gemini's work.** It looks for those exact words on the real page. If they aren't there, the fact is thrown away.
4. **Python Code counts the websites.** At least two different websites must say the same thing. If any page disagrees, the fact is thrown away.
5. **A person says yes or no.** LangGraph pauses the agent and waits. Nothing is saved until a person says yes.

**Example:** one website says a company started in 2021, and another says 2023. We don't guess. We leave the year out.


`--god-mode` skips step 5, so no person checks those companies. 


