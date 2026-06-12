# Codeforces Browser

A terminal user interface (TUI) for browsing Codeforces problems and live contests, built with [Textual](https://textual.textualize.io/).

![Screenshot](screenshot.png)

## Features

- **Problem Search** — search by name, contest ID, tags, or statement text with relevance scoring; results grouped by rating in a collapsible tree
- **Live Contests** — browse upcoming and ongoing Codeforces contests with countdown timers, auto-refresh every 15 seconds
- **LaTeX Math Rendering** — mathematical expressions in problem statements are detected, converted to plain-text ASCII and rendered as colored ASCII art in a popup
- **Registration Status** — auto-checks and displays registration for upcoming contests; one-click register (credentials via `CF_HANDLE`/`CF_PASSWORD` env or `~/.cftui`)
- **Browser Integration** — open problems, contests, standings, and friends standings in your default browser (`Ctrl+O`)
- **Credential Caching** — session cookies are persisted to `.cache/cf_cookies.txt`; subsequent launches skip the login round-trip

## Usage

```bash
# Run the TUI
./cftui

# Launch directly into live contests
./cftui --live-contests

# Launch directly into a specific contest
./cftui --contests 1234

# Open a Codeforces URL
./cftui https://codeforces.com/problemset/problem/2050/A

# Scrape problem data to JSON (CLI only)
python3 scrape_cf.py [limit]
```

### Keybindings

| Key | Action |
|---|---|
| `/` | Focus search box |
| `r` | Refresh |
| `Ctrl+O` | Open problem in browser |
| `Escape` | Go back / quit |

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Credentials (optional)

For registration features, set these environment variables or create `~/.cftui`:

```bash
export CF_HANDLE=your_handle
export CF_PASSWORD=your_password
```

Or in `~/.cftui`:

```
CF_HANDLE=your_handle
CF_PASSWORD=your_password
```

## Project Structure

| File | Purpose |
|---|---|
| `cf_tui.py` | Textual TUI app — all screens, CLI args, scraping helpers |
| `scrape_cf.py` | CLI-only problem scraper |
| `latex_utils.py` | LaTeX-to-plain-text conversion and math expression extraction |
| `math_render.py` | PNG rendering (matplotlib) and ASCII art fallback (Pillow) |
| `cftui` | Shell launcher (activates venv, runs `cf_tui.py`) |
| `.cache/` | Auto-generated cache directory (gitignored) |

## License

MIT
