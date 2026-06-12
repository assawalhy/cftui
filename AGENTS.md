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
- Cache lives in `.cache/` (API response at `.cache/problems.json`, per-problem statements at `.cache/statements/{key}.json`, rendered math images at `.cache/math_images/{key}/{n}.png`)
- Scrapling selector methods: `.find()` (first), `.css()` (all), `.get_all_text()` (text), `.attrib` (attributes)

## LaTeX math handling

- `latex_utils.py` provides `process_math_text(text)` → `(plain_text, [[latex, plain_math], ...])`
- `latex_to_plain(s)` converts a single LaTeX expression to human-readable ASCII (e.g., `\sum_{i=1}^{n}` → `sum[i=1 to n]`)
- TUI stores both raw (with `$$$...$$$`) and converted text in cache
- Statement text is rendered with `@click`-enabled math expressions in cyan
- Clicking a math expression opens a `MathPopup` with colored ASCII art (rendered via matplotlib as PNG, then reduced to `#` chars with ANSI colors)
- `math_render.py` handles: `render_latex_image()` via matplotlib mathtext, `img_to_ascii()` via Pillow + ANSI chars

## Code style

- No comments in code
- Existing `scrape_cf.py` and `cf_tui.py` define shared conventions (dataclasses, naming, typing)
- TUI uses Textual framework: `@on(Input.Changed, "#search-box")` for events, `Tree.NodeSelected` for lazy tree expansion
- Problem statement markdown: split into `statement_markdown` (body), `input_specification`, `output_specification`, `notes` — each extracted from its respective `<div class="input-specification">`, `<div class="output-specification">`, `<div class="note">`
- TUI keybindings: `/` focus search, `r` refresh, `ctrl+o` open in browser, `escape` quit

## Project structure

- `latex_utils.py` — LaTeX-to-plain-text conversion and math extraction
- `math_render.py` — PNG rendering (matplotlib) and ASCII art fallback (Pillow)
- `scrape_cf.py` — CLI scraper (outputs `codeforces_problems.json`)
- `cf_tui.py` — Textual TUI app
- `.cache/` — auto-generated cache directory (gitignored)
