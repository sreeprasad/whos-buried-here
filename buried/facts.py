"""Decides which facts we trust. The AI only proposes; this code decides.

A fact is trusted when its exact quotes are really on pages from two different
sites and no page disagrees with it.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from pydantic import BaseModel, Field

from .search import Page

FIRST_YEAR, LAST_YEAR = 2021, 2026
MIN_SITES = 2


class YearClaim(BaseModel):
    """What one page says about when the company started or closed."""
    page: int = Field(description="Number of the page")
    kind: str = Field(description="'started' or 'closed'")
    year: int
    quote: str = Field(description="Exact words copied from the page, with the date in them")


class Support(BaseModel):
    page: int
    quote: str = Field(description="Exact words copied from the page")
    agrees: bool = Field(description="False if this page contradicts the statement")


class Claim(BaseModel):
    statement: str
    support: list[Support]


class PageReading(BaseModel):
    """Everything the fact checker got out of the pages."""
    years: list[YearClaim] = []
    claims: list[Claim] = []
    still_running: bool = Field(False, description="True if any page shows it is still running today")


class Fact(BaseModel):
    text: str
    sources: list[str]


class Checked(BaseModel):
    started: int | None = None
    closed: int | None = None
    still_running: bool = False
    facts: list[Fact] = []
    left_out: list[str] = []
    year_sources: list[str] = []

    @property
    def problem(self) -> str | None:
        """Why this company can't be used yet, or None if it fits the rule."""
        if self.still_running:
            return "a page says it is still running"
        if self.started is None:
            return "the start year needs two sites that agree"
        if self.closed is None:
            return "the closing year needs two sites that agree"
        if self.started < FIRST_YEAR:
            return f"it started in {self.started}, before {FIRST_YEAR}"
        if not self.started <= self.closed <= LAST_YEAR:
            return f"it closed in {self.closed}, which doesn't fit"
        if len(self.facts) < 4:
            return f"only {len(self.facts)} facts are confirmed, and it needs 4"
        return None

    @property
    def hopeless(self) -> bool:
        """True when more searching can't fix the problem."""
        return self.still_running or (self.started is not None and self.started < FIRST_YEAR)


def _flat(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _really_there(pages: list[Page], number: int, quote: str) -> bool:
    q = _flat(quote)
    return 0 <= number < len(pages) and len(q) >= 8 and q in _flat(pages[number].text)


def judge(pages: list[Page], reading: PageReading) -> Checked:
    out = Checked(still_running=reading.still_running)
    for kind in ("started", "closed"):
        sites: dict[int, set[str]] = defaultdict(set)
        urls: dict[int, list[str]] = defaultdict(list)
        for y in reading.years:
            if y.kind == kind and str(y.year) in y.quote and _really_there(pages, y.page, y.quote):
                sites[y.year].add(pages[y.page].site)
                urls[y.year].append(pages[y.page].url)
        ranked = Counter({year: len(s) for year, s in sites.items()}).most_common(2)
        if not ranked:
            continue
        year, votes = ranked[0]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0
        if votes >= MIN_SITES and votes >= 2 * runner_up:
            setattr(out, kind, year)
            out.year_sources += urls[year]
        else:
            said = ", ".join(f"{y} ({len(s)} site{'s' if len(s) > 1 else ''})" for y, s in sorted(sites.items()))
            out.left_out.append(f"Year it {kind}: {said}")
    for claim in reading.claims:
        real = [s for s in claim.support if _really_there(pages, s.page, s.quote)]
        yes = {pages[s.page].site: pages[s.page].url for s in real if s.agrees}
        if any(not s.agrees for s in real):
            out.left_out.append(f"{claim.statement} (sources disagree)")
        elif len(yes) < MIN_SITES:
            out.left_out.append(f"{claim.statement} ({'only one source' if yes else 'no real quote'})")
        else:
            out.facts.append(Fact(text=claim.statement, sources=list(yes.values())))
    return out
