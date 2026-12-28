# Who's buried here?

A guessing game about popular companies and products that started after 2020 and shut down by 2026.
Built with LangGraph, LangChain and Streamlit.

https://whos-buried-here-484773567047.us-west1.run.app/

<img width="1920" height="909" alt="Screenshot 2026-12-27 at 21 47 35" src="https://github.com/user-attachments/assets/6ef52bcb-3825-482d-8766-b276596b8678" />


## How I build

<img width="3886" height="1962" alt="whos_buried_here" src="https://github.com/user-attachments/assets/0ea5ca85-3792-401f-93f4-0545c6a8116a" />


## How we know a fact is true

AI can make things up, so we never trust it on its own. In a normal run, every company goes through six steps:

1. **Gemini decides what to search for.** If facts are missing, it is told what is missing and searches again.
2. **Exa and Tavily search the web.** They find pages about the company. If one stops working, the other takes over.
3. **Gemini reads the pages.** It writes down facts and copies the exact words that support each one.
4. **Python code checks Gemini's work.** It looks for those exact words on the page. If they aren't there, they don't count.
5. **Python code counts the websites.** At least two different websites must support the fact. If any page disagrees, the fact is thrown away.
6. **A person says yes or no.** LangGraph pauses the agent and waits. If the answer is no, the agent looks for another company.

LangGraph runs all the steps and remembers progress. LangChain connects to Gemini, Exa and Tavily.

`--god-mode` runs the same Python checks but saves without asking. 


