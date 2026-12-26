# Failure tests, Dec 26, 2026 14:07

- PASS: Exa fails, so Tavily takes over. Exa failed (SearchFailed), then Tavily found 8 pages
- PASS: Gemini fails, so the saved clues carry on. Gemini refused, and the saved clues kept the game going
- PASS: Sources disagree, so the fact is left out. left out: Year it started: 2021 (1 site), 2023 (1 site); It had ten million users (sources disagree)
- PASS: A clue gives away the name, so it is refused. a clue and a live comment that said 'Gas' were both refused
- PASS: The page is refreshed, and the game carries on. guess 1 and 2 clues were still there

## 8 of 10 companies sorted correctly

- PASS  CNN+: kept (should be kept)
- PASS  Gas app: kept (should be kept)
- PASS  Poparazzi: kept (should be kept)
- FAIL  Humane AI Pin: it started in 2018, before 2021 (should be kept)
- FAIL  Highguard: the closing year needs two sites that agree (should be kept)
- PASS  Quibi: it started in 2020, before 2021 (should be turned down)
- PASS  Vine: it started in 2012, before 2021 (should be turned down)
- PASS  Google Stadia: it started in 2019, before 2021 (should be turned down)
- PASS  Threads: it started in 2019, before 2021 (should be turned down)
- PASS  Perplexity: a page says it is still running (should be turned down)
