# Convention: Single-responsibility commits

Each commit should address exactly one logical change. No mixing of unrelated features, refactors, or config changes in the same commit.

## Project conventions

- Activate venv before running: `source venv/bin/activate`
- Run TUI with: `./cftui` (activates venv and launches cf_tui.py)
- Scrape problems with: `python3 scrape_cf.py [limit]`
- Use Scrapling: `StealthyFetcher.async_fetch()` for JS-rendered pages, `Fetcher.get()` for static HTML
- API: `https://codeforces.com/api/problemset.problems` — returns `contestId`, `index`, `name`, `rating`, `tags`
- Problem URL: `https://codeforces.com/problemset/problem/{contestId}/{index}`
- Contest URL: `https://codeforces.com/contest/{contestId}`
- Cache lives in `.cache/` (API response at `.cache/problems.json`, per-problem statements at `.cache/statements/{key}.json`)
- Scrapling selector methods: `.find()` (first), `.css()` (all), `.get_all_text()` (text), `.attrib` (attributes)

## Code style

- No comments in code
- Existing `scrape_cf.py` and `cf_tui.py` define shared conventions (dataclasses, naming, typing)
- TUI uses Textual framework: `@on(Input.Changed, "#search-box")` for events, `Tree.NodeSelected` for lazy tree expansion
- Problem statement markdown: split into `statement_markdown` (body), `input_specification`, `output_specification`, `notes` — each extracted from its respective `<div class="input-specification">`, `<div class="output-specification">`, `<div class="note">`
