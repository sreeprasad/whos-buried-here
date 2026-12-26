"""Fills the deck without asking anyone: search, check facts, write clues, sort, save.

The fact rules are the same as always. Only the human approval is skipped, and every
company saved this way is marked "god mode" in the deck. It can stop and carry on later:
saved companies are skipped, and so are the ones it already turned down.
"""
from __future__ import annotations

import json
import logging
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from .brains import OutOfCalls
from .deck import Deck
from .finder import build_finder, saving
from .models import LEVELS, norm
from .search import search_with_backup

log = logging.getLogger(__name__)
KINDS = ["social media app", "AI startup", "AI gadget", "streaming service", "crypto exchange", "NFT marketplace",
         "grocery delivery startup", "fintech app", "electric car startup", "video game studio", "online game",
         "Twitter alternative", "health startup", "food startup", "edtech startup", "dating app", "photo app",
         "audio or podcast app", "metaverse platform", "smart home product", "travel startup", "news site",
         "fashion or shopping app", "chatbot", "robotics startup", "Google product", "Meta app", "Amazon service",
         "Microsoft product", "browser or search engine"]
SEARCHES = (["biggest startup failures of companies founded in 2021 or 2022", "famous products launched and killed 2021 2022 2023",
             "startups we lost in 2023", "startups we lost in 2024", "startups we lost in 2025", "startups that shut down in 2026",
             "AI graveyard list of AI products that shut down", "apps that went viral and then shut down 2021 2022 2023"]
            + [f"popular {kind} launched in 2021 or 2022 that shut down" for kind in KINDS]
            + [f"{kind} launched in 2023 or 2024 shutting down" for kind in KINDS])
AT_ONCE = 3


def run(brains, tools, deck_path: Path, target: int, say=print) -> str:
    """Add companies until the deck holds `target`. Return why it stopped."""
    finder = build_finder(brains, tools, deck_path)
    tried_path = Path(deck_path).with_name("god_mode_tried.json")
    tried: dict[str, str] = json.loads(tried_path.read_text()) if tried_path.exists() else {}
    known, spare = {*map(norm, tried)}, []  # spare = less known names, used only when we run short
    queue: list[tuple[str, int]] = []
    searches, broken = iter(SEARCHES), 0

    def size() -> int:
        with saving:
            return len(Deck.load(deck_path).names())

    def more_names() -> bool:
        """Search until there is something to work on. False when every search is used."""
        nonlocal broken
        for query in searches:
            pages, _, problems = search_with_backup(query, tools)
            broken = 0 if pages else broken + 1
            if broken >= 5:
                raise RuntimeError(f"Search stopped working: {problems[-1]}")
            if not pages:
                continue
            try:
                found = brains.read_names(pages, [])
            except OutOfCalls:
                raise
            except Exception as err:
                log.warning("Skipped a search: %s", err)
                continue
            deck = Deck.load(deck_path)
            fresh = [(n.name, n.fame) for n in found if norm(n.name) and norm(n.name) not in known and not deck.knows(n.name)]
            known.update(norm(n) for n, _ in fresh)
            queue.extend(f for f in fresh if f[1] >= 3)
            spare.extend(f for f in fresh if f[1] == 2)
            queue.sort(key=lambda f: -f[1])
            say(f"   searched: {query} ({len(fresh)} new names)")
            if queue:
                return True
        queue.extend(spare)
        spare.clear()
        return bool(queue)

    def dig(name: str, fame: int) -> dict:
        return finder.invoke({"skip": [], "suggested": [name], "fame": {name: fame}, "god_mode": True},
                             {"configurable": {"thread_id": f"god-{norm(name)}"}, "recursion_limit": 60})

    why, jobs = "", {}
    helpers = ThreadPoolExecutor(AT_ONCE)
    try:
        while not why:
            have = size()
            if have >= target:
                why = f"The deck has {have} companies."
                break
            while len(jobs) < min(AT_ONCE, target - have) and (queue or more_names()):
                name, fame = queue.pop(0)
                jobs[helpers.submit(dig, name, fame)] = name
            if not jobs:
                why = "I ran out of places to search."
                break
            for job in wait(jobs, return_when=FIRST_COMPLETED).done:
                name = jobs.pop(job)
                try:
                    end = job.result()
                except OutOfCalls:
                    raise
                except Exception as err:
                    log.warning("%s went wrong: %s", name, err)
                    continue
                if end["status"] == "saved":
                    say(f"{size():3}/{target}  + {name}")
                    continue
                diary = end["diary"]
                if any(line.startswith("none read") for line in diary):
                    broken += 1  # the search failed, so this isn't the company's fault
                    if broken >= 5:
                        raise RuntimeError("Search stopped working")
                    continue
                broken = 0
                reason = next((line.split(": ", 1)[1] for line in reversed(diary) if line.startswith("drop: ")), diary[-1])
                tried[name] = reason
                tried_path.write_text(json.dumps(tried, indent=1, ensure_ascii=False), encoding="utf-8")
                say(f"         - {name}: {reason}")
    except KeyboardInterrupt:
        why = "You stopped it."
        say("\nStopping. Finishing the companies in progress, then sorting. This can take a minute or two...")
    except (OutOfCalls, RuntimeError) as err:
        why = str(err)
    finally:
        helpers.shutdown(wait=True, cancel_futures=True)

    sort_levels(brains, deck_path, say)
    return why


def sort_levels(brains, deck_path: Path, say=print) -> None:
    """Let the AI compare all god-mode companies side by side. Levels you chose yourself stay."""
    deck = Deck.load(deck_path)
    mine = [c for c in deck.companies() if c.approved_by == "god mode"]
    if len(mine) < len(LEVELS):
        return
    try:
        levels = brains.sort_levels(mine)
    except Exception as err:
        say(f"Couldn't sort the levels this time ({err}). They keep the first guess.")
        return
    for c in mine:
        if levels.get(c.name) in LEVELS:
            deck.set_level(c.name, levels[c.name])
    deck.save(deck_path)
