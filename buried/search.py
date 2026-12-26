"""Web search with a backup. Exa and Tavily both hide failures in their return
values, so every answer is checked and turned into a real error here."""
from __future__ import annotations

import logging
import os
from typing import Callable
from urllib.parse import urlparse

from pydantic import BaseModel

log = logging.getLogger(__name__)


class SearchFailed(Exception):
    pass


class Page(BaseModel):
    url: str
    title: str = ""
    text: str

    @property
    def site(self) -> str:
        """The site a page belongs to, so two pages of one site count once."""
        host = (urlparse(self.url).hostname or "").removeprefix("www.")
        parts = host.split(".")
        keep = 3 if len(parts) > 2 and len(parts[-1]) == 2 and len(parts[-2]) <= 3 else 2
        return ".".join(parts[-keep:])


Search = Callable[[str], list[Page]]
PAGE_CHARS = 4000


def exa_search(query: str) -> list[Page]:
    from langchain_exa import ExaSearchResults

    found = ExaSearchResults().invoke({"query": query, "num_results": 8, "type": "auto",
                                       "text_contents_options": {"max_characters": PAGE_CHARS}})
    if isinstance(found, str):
        raise SearchFailed(found[:200])
    rows = getattr(found, "results", found)
    get = lambda r, k: (r.get(k) if isinstance(r, dict) else getattr(r, k, None)) or ""  # noqa: E731
    return [Page(url=get(r, "url"), title=get(r, "title"), text=get(r, "text")) for r in rows]


def tavily_search(query: str) -> list[Page]:
    from langchain_tavily import TavilySearch

    found = TavilySearch(max_results=8, search_depth="basic", include_raw_content=True).invoke({"query": query})
    if not isinstance(found, dict) or found.get("error"):
        raise SearchFailed(str(found)[:200])
    return [Page(url=r["url"], title=r.get("title") or "",
                 text=(r.get("raw_content") or r.get("content") or "")[:PAGE_CHARS])
            for r in found.get("results", [])]


def search_with_backup(query: str, tools: list[tuple[str, Search]]) -> tuple[list[Page], str, list[str]]:
    """Try each tool in order. Return (pages, tool that worked, what went wrong before it)."""
    problems: list[str] = []
    for name, tool in tools:
        try:
            pages = [p for p in tool(query) if p.url and p.text.strip()]
            if pages:
                return pages, name, problems
            problems.append(f"{name} found nothing")
        except Exception as err:  # one broken tool must not stop the agent
            log.warning("%s failed: %s", name, err)
            problems.append(f"{name} failed ({type(err).__name__})")
    return [], "none", problems


def ready_tools() -> list[tuple[str, Search]]:
    """Only the search tools that have a key. One is enough; two gives a backup."""
    tools = [("Exa", exa_search, "EXA_API_KEY"), ("Tavily", tavily_search, "TAVILY_API_KEY")]
    return [(name, tool) for name, tool, key in tools if os.getenv(key)]
