"""Makes one tiny call per service and says which keys work. Never prints a key."""
import os

from buried import settings

settings.load()


def exa():
    from buried.search import exa_search
    assert exa_search("startup that shut down"), "no results"


def tavily():
    from buried.search import tavily_search
    assert tavily_search("startup that shut down"), "no results"


def gemini():
    from langchain_google_genai import ChatGoogleGenerativeAI
    from buried.brains import QUICK
    ChatGoogleGenerativeAI(model=QUICK[0], max_retries=1, timeout=30).invoke("Say ok")


def nebius():
    from langchain_nebius import ChatNebius
    from buried.brains import NEBIUS, NEBIUS_URL
    ChatNebius(model=NEBIUS, base_url=NEBIUS_URL, max_retries=1, timeout=30, max_tokens=5).invoke("Say ok")


def langsmith():
    from langsmith import Client
    list(Client().list_projects(limit=1))


def mem0():
    from mem0 import MemoryClient
    MemoryClient()


os.environ["LANGSMITH_TRACING"] = "false"  # a bad LangSmith key must not muddle the other checks
for key, check in zip(settings.KEYS, (exa, tavily, gemini, nebius, langsmith, mem0)):
    value = os.getenv(key, "")
    if not value:
        print(f"  --  {check.__name__:10} no key yet")
        continue
    try:
        check()
        print(f"  OK  {check.__name__}")
    except Exception as err:
        print(f"FAIL  {check.__name__:10} {type(err).__name__}: {str(err).replace(value, '[key]')[:160]}")
