import asyncio
import json
import os
import re
import sys
import webbrowser
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import List, Optional, Dict, Tuple
from pathlib import Path

import requests
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, Center
from textual.screen import ModalScreen
from textual.widgets import Header, Footer, Input, Tree, Static, Image
from textual.widgets.tree import TreeNode
from scrapling.fetchers import Fetcher

from latex_utils import process_math_text
from math_render import render_latex_image, img_to_ascii, detect_terminal_caps


CACHE_DIR = Path(__file__).parent / ".cache"
STATEMENTS_CACHE = CACHE_DIR / "statements"
PROBLEMS_CACHE = CACHE_DIR / "problems.json"
MATH_IMAGES_DIR = CACHE_DIR / "math_images"


@dataclass
class Problem:
    contest_id: int
    index: str
    name: str
    rating: Optional[int]
    tags: List[str]
    statement: str = ""
    statement_latex: str = ""
    input_specification: str = ""
    input_spec_latex: str = ""
    output_specification: str = ""
    output_spec_latex: str = ""
    notes: str = ""
    notes_latex: str = ""
    math_exprs: list = field(default_factory=list)
    test_cases: list = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.contest_id}{self.index}"

    @property
    def link(self) -> str:
        return f"https://codeforces.com/problemset/problem/{self.contest_id}/{self.index}"

    @property
    def contest_link(self) -> str:
        return f"https://codeforces.com/contest/{self.contest_id}"

    @property
    def searchable_text(self) -> str:
        return " ".join([self.statement, self.input_specification, self.output_specification, self.notes])


def load_problems() -> List[Problem]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    STATEMENTS_CACHE.mkdir(parents=True, exist_ok=True)
    if PROBLEMS_CACHE.exists():
        with open(PROBLEMS_CACHE) as f:
            data = json.load(f)
        problems = [Problem(**p) for p in data]
        print(f"Loaded {len(problems)} from cache", file=sys.stderr)
        return problems
    resp = requests.get("https://codeforces.com/api/problemset.problems")
    data = resp.json()
    problems = []
    for p in data["result"]["problems"]:
        problems.append(Problem(
            contest_id=p["contestId"], index=p["index"],
            name=p["name"], rating=p.get("rating"),
            tags=p.get("tags", []),
        ))
    with open(PROBLEMS_CACHE, "w") as f:
        json.dump([p.__dict__ for p in problems], f)
    print(f"Fetched {len(problems)} from API", file=sys.stderr)
    return problems


def _element_to_markdown(elem, skip_classes=None) -> str:
    if skip_classes is None:
        skip_classes = []
    parts = []

    def walk(e):
        if e.tag == "div":
            cls = e.attrib.get("class", "")
            if any(c in cls for c in skip_classes):
                return
        elif e.tag == "p":
            t = e.get_all_text().strip()
            if t: parts.append(t)
            return
        elif e.tag == "ul":
            for li in e.css("li"):
                t = li.get_all_text().strip()
                if t: parts.append(f"- {t}")
            return
        elif e.tag == "ol":
            for i, li in enumerate(e.css("li"), 1):
                t = li.get_all_text().strip()
                if t: parts.append(f"{i}. {t}")
            return
        elif e.tag == "pre":
            t = e.get_all_text().strip()
            if t: parts.append(f"```\n{t}\n```")
            return
        for c in e.children: walk(c)

    walk(elem)
    return "\n\n".join(parts)


def _extract_section(page, selector: str) -> str:
    section = page.find(selector)
    if not section:
        return ""
    return _element_to_markdown(section, skip_classes=["section-title"])


def fetch_statement(problem: Problem) -> None:
    cache_file = STATEMENTS_CACHE / f"{problem.key}.json"
    if cache_file.exists():
        with open(cache_file) as f:
            d = json.load(f)
            problem.statement = d.get("statement", "")
            problem.statement_latex = d.get("statement_latex", "")
            problem.test_cases = d.get("test_cases", [])
            problem.input_specification = d.get("input_specification", "")
            problem.input_spec_latex = d.get("input_spec_latex", "")
            problem.output_specification = d.get("output_specification", "")
            problem.output_spec_latex = d.get("output_spec_latex", "")
            problem.notes = d.get("notes", "")
            problem.notes_latex = d.get("notes_latex", "")
            problem.math_exprs = d.get("math_exprs", [])
            # Backfill plain text for old cache
            if not problem.statement and not problem.statement_latex:
                problem.statement = d.get("statement", "")
            if problem.statement_latex and not problem.math_exprs:
                problem.statement, problem.math_exprs = process_math_text(problem.statement_latex)
            if problem.input_spec_latex and not problem.input_specification:
                problem.input_specification, _ = process_math_text(problem.input_spec_latex)
            if problem.output_spec_latex and not problem.output_specification:
                problem.output_specification, _ = process_math_text(problem.output_spec_latex)
            if problem.notes_latex and not problem.notes:
                problem.notes, _ = process_math_text(problem.notes_latex)
        return
    try:
        page = Fetcher.get(problem.link)
        stmt = page.find(".problem-statement")
        raw_statement = ""
        if stmt:
            raw_statement = _element_to_markdown(stmt,
                skip_classes=["header", "sample-test", "input-specification", "output-specification", "note"])
        test_cases = []
        for s in page.css(".sample-test"):
            inp = s.find(".input pre")
            out = s.find(".output pre")
            if inp and out:
                test_cases.append({"input": inp.get_all_text().strip(), "output": out.get_all_text().strip()})
        raw_input_spec = _extract_section(page, ".input-specification")
        raw_output_spec = _extract_section(page, ".output-specification")
        raw_notes = _extract_section(page, ".note")

        statement, math_exprs = process_math_text(raw_statement)
        input_spec, _ = process_math_text(raw_input_spec)
        output_spec, _ = process_math_text(raw_output_spec)
        notes, _ = process_math_text(raw_notes)

        problem.statement = statement
        problem.statement_latex = raw_statement
        problem.test_cases = test_cases
        problem.input_specification = input_spec
        problem.input_spec_latex = raw_input_spec
        problem.output_specification = output_spec
        problem.output_spec_latex = raw_output_spec
        problem.notes = notes
        problem.notes_latex = raw_notes
        problem.math_exprs = math_exprs
        with open(cache_file, "w") as f:
            json.dump({
                "statement": statement,
                "statement_latex": raw_statement,
                "test_cases": test_cases,
                "input_specification": input_spec,
                "input_spec_latex": raw_input_spec,
                "output_specification": output_spec,
                "output_spec_latex": raw_output_spec,
                "notes": notes,
                "notes_latex": raw_notes,
                "math_exprs": math_exprs,
            }, f)
    except Exception as e:
        print(f"Error {problem.key}: {e}", file=sys.stderr)


def _build_statement_markup(latex_text: str, math_exprs: list, max_len: int = 0) -> str:
    """Build Rich markup from raw text with clickable math expressions."""
    if not latex_text:
        return ""
    if not math_exprs:
        safe = latex_text.replace('[', '\\[').replace(']', '\\]')
        return safe[:max_len] if max_len else safe

    pattern = re.compile(r'(\${3}[^$]+\${3}|\${2}[^$]+\${2})')
    parts = pattern.split(latex_text)

    result = []
    expr_idx = 0
    char_count = 0
    truncated = False

    for part in parts:
        if not part:
            continue
        if re.match(r'^\${3}[^$]+\${3}$|^\${2}[^$]+\${2}$', part):
            if expr_idx < len(math_exprs):
                _, plain_math = math_exprs[expr_idx]
                safe = plain_math.replace('[', '\\[').replace(']', '\\]')
                label = f"[@click=show_math({expr_idx})][cyan]{safe}[/cyan][/]"
                expr_idx += 1
                if max_len and char_count + len(label) > max_len:
                    truncated = True
                    break
                result.append(label)
                char_count += len(label)
        else:
            safe = part.replace('[', '\\[').replace(']', '\\]')
            if max_len:
                remaining = max_len - char_count
                if remaining <= 0:
                    truncated = True
                    break
                if len(safe) > remaining:
                    truncated = True
                    safe = safe[:remaining] + '...'
            result.append(safe)
            char_count += len(safe)

    if truncated:
        result.append(' [...]')

    return ''.join(result)


def compute_scores(query: str, problem: Problem) -> Dict[str, float]:
    q = query.lower().strip()
    if not q:
        return {"name": 0, "contest": 0, "tags": 0, "statement": 0, "max": 0}
    q_tokens = set(re.findall(r'\w+', q))
    s = {}
    name_lower = problem.name.lower()
    name_tokens = set(re.findall(r'\w+', name_lower))
    overlap = len(q_tokens & name_tokens)
    s["name"] = overlap / max(len(q_tokens), 1)
    if q in name_lower:
        s["name"] = max(s["name"], 0.6)
    names = name_lower.split()
    s["name"] = max(s["name"], max((SequenceMatcher(None, q, w).ratio() for w in names), default=0))
    cid = str(problem.contest_id)
    s["contest"] = 1.0 if q == cid or q == f"{cid}{problem.index.lower()}" or q == problem.key.lower() else 0.0
    tag_text = " ".join(problem.tags).lower()
    tag_tokens = set(re.findall(r'\w+', tag_text))
    s["tags"] = len(q_tokens & tag_tokens) / max(len(q_tokens), 1)
    st = problem.searchable_text.lower()
    st_words = set(re.findall(r'\w+', st))
    s["statement"] = len(q_tokens & st_words) / max(len(q_tokens), 1)
    if q in st:
        s["statement"] = max(s["statement"], 0.5)
    s["max"] = max(s.values())
    return s


def search_problems(problems: List[Problem], query: str, max_results: int = 200) -> list:
    if not query.strip():
        return []
    results = []
    for p in problems:
        scores = compute_scores(query, p)
        if scores["max"] > 0:
            results.append((p, scores))
    results.sort(key=lambda x: (-x[1]["max"], -x[1]["name"], -x[1]["statement"]))
    return results[:max_results]


def rating_group(rating: Optional[int]) -> str:
    if rating is None: return "Unrated"
    if rating < 500: return "< 500"
    if rating < 800: return "500-800"
    if rating < 1000: return "800-1000"
    if rating < 1200: return "1000-1200"
    if rating < 1400: return "1200-1400"
    if rating < 1600: return "1400-1600"
    if rating < 1800: return "1600-1800"
    if rating < 2000: return "1800-2000"
    if rating < 2200: return "2000-2200"
    if rating < 2400: return "2200-2400"
    if rating < 2600: return "2400-2600"
    if rating < 2800: return "2600-2800"
    if rating < 3000: return "2800-3000"
    return "3000+"


RATING_ORDER = [
    "Unrated", "< 500", "500-800", "800-1000", "1000-1200",
    "1200-1400", "1400-1600", "1600-1800", "1800-2000",
    "2000-2200", "2200-2400", "2400-2600", "2600-2800",
    "2800-3000", "3000+",
]


class MathPopup(ModalScreen):
    """Modal popup showing rendered math expression."""
    CSS = """
    MathPopup {
        align: center middle;
    }
    #math-box {
        width: auto;
        height: auto;
        max-width: 90%;
        max-height: 80%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    #math-title {
        text-align: center;
        margin-bottom: 1;
    }
    #math-close {
        text-align: center;
        margin-top: 1;
        color: $text-disabled;
    }
    """

    def __init__(self, plain_text: str, img_path: str = "", ascii_art: str = ""):
        super().__init__()
        self._plain_text = plain_text
        self._img_path = img_path
        self._ascii_art = ascii_art

    def compose(self) -> ComposeResult:
        with Center():
            with Vertical(id="math-box"):
                yield Static(f"[bold]{self._plain_text}[/bold]", id="math-title")
                if self._img_path:
                    yield Image(self._img_path)
                elif self._ascii_art:
                    yield Static(self._ascii_art)
                yield Static("Press Escape or click outside to close", id="math-close")

    def key_escape(self) -> None:
        self.dismiss()


class CfApp(App):
    TITLE = "Codeforces Search"
    CSS = """
    Screen { layout: vertical; }
    #search-box { dock: top; height: 3; padding: 0 1; }
    #main-area { height: 1fr; }
    #tree-panel { width: 2fr; border: solid $primary; height: 100%; }
    #detail-panel { width: 3fr; border: solid $secondary; height: 100%; padding: 0 1; overflow-y: auto; }
    #status { dock: bottom; height: 1; background: $surface; color: $text; padding: 0 1; }
    """
    BINDINGS = [
        Binding("/", "focus_search", "Search"),
        Binding("escape", "quit", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("ctrl+o", "open_in_browser", "Open"),
    ]

    def __init__(self):
        super().__init__()
        self.problems: List[Problem] = []
        self.results: list = []
        self._loading = True
        self._results_cache: Dict[str, list] = {}
        self._selected_problem: Optional[Problem] = None
        self._images_supported = False
        self._truecolor = False

    def compose(self) -> ComposeResult:
        yield Header()
        yield Input(placeholder="Search by name, contest ID, tag...", id="search-box")
        with Horizontal(id="main-area"):
            yield Tree("Problems", id="tree-panel")
            yield VerticalScroll(id="detail-panel")
        yield Static(id="status")

    def on_mount(self) -> None:
        caps = detect_terminal_caps()
        self._images_supported = caps['images']
        self._truecolor = caps['truecolor']
        self.run_worker(self._load(), exclusive=True)

    async def _load(self) -> None:
        self.problems = load_problems()
        self._loading = False
        self.query_one("#status", Static).update(f"Loaded {len(self.problems)} problems. Type to search.")

    @on(Input.Changed, "#search-box")
    async def on_search(self, event: Input.Changed) -> None:
        if self._loading:
            return
        query = event.value.strip()
        if len(query) < 2:
            self.query_one("#tree-panel", Tree).clear()
            self.query_one("#detail-panel", VerticalScroll).remove_children()
            self.query_one("#status", Static).update(f"{len(self.problems)} problems. Type at least 2 chars.")
            return

        self.query_one("#status", Static).update("Searching...")
        await self._do_search(query)

    async def _do_search(self, query: str) -> None:
        self.results = search_problems(self.problems, query, max_results=150)

        # Fetch statements for close matches to improve scoring
        need_stmt = [(p, s) for p, s in self.results if not p.statement and s["max"] < 0.8 and s["name"] < 0.5]
        if need_stmt and len(query) > 3:
            max_fetch = min(len(need_stmt), 20)
            for i, (p, _) in enumerate(need_stmt[:max_fetch]):
                self.query_one("#status", Static).update(f"Fetching statements... ({i+1}/{max_fetch})")
                await asyncio.get_event_loop().run_in_executor(None, fetch_statement, p)

            # Re-score
            self.results = search_problems([p for p, _ in self.results], query, max_results=150)

        self._rebuild_tree()

    def _rebuild_tree(self) -> None:
        tree = self.query_one("#tree-panel", Tree)
        tree.clear()
        detail = self.query_one("#detail-panel", VerticalScroll)
        detail.remove_children()

        if not self.results:
            self.query_one("#status", Static).update("No matches found.")
            return

        groups = defaultdict(list)
        for p, s in self.results:
            groups[rating_group(p.rating)].append((p, s))

        root = tree.root
        for key in RATING_ORDER:
            if key not in groups:
                continue
            items = groups[key]
            gn = root.add(f"{key} ({len(items)})", expand=False)
            gn._group_key = key
            gn._items = items
            gn._loaded = False

        self.query_one("#status", Static).update(
            f"Found {len(self.results)} matches in {len([k for k in RATING_ORDER if k in groups])} rating groups."
        )

    @on(Tree.NodeSelected)
    def on_tree_select(self, event: Tree.NodeSelected) -> None:
        node = event.node
        # Load children if group node
        items = getattr(node, "_items", None)
        if items is not None and not getattr(node, "_loaded", False):
            for p, scores in items:
                name_color = "green" if scores["name"] > 0 else "yellow" if scores["statement"] > 0 else "white"
                label = f"{p.contest_id}{p.index} - {p.name}"
                leaf = node.add_leaf(f"[{name_color}]{label}[/{name_color}]")
                leaf._problem = p
                leaf._scores = scores
            node._loaded = True
            node.expand()
            return

        # Show detail if leaf selected
        p = getattr(node, "_problem", None)
        scores = getattr(node, "_scores", None)
        if p and scores:
            self._show_detail(p, scores)

    def _show_detail(self, p: Problem, scores: Dict[str, float]) -> None:
        self._selected_problem = p
        detail = self.query_one("#detail-panel", VerticalScroll)
        detail.remove_children()

        lines = [
            f"[bold]{p.name}[/bold]",
            f"[dim]{p.key} | {p.contest_link}[/dim]",
            "",
            f"Rating: [yellow]{p.rating or 'N/A'}[/yellow]",
            f"Tags: [cyan]{', '.join(p.tags)}[/cyan]",
            "",
            f"Problem: {p.link}",
            f"Contest: {p.contest_link}",
        ]

        score_labels = []
        if scores.get("name", 0) > 0:
            score_labels.append(f"[green]name: {scores['name']:.2f}[/green]")
        if scores.get("contest", 0) > 0:
            score_labels.append(f"[blue]contest: {scores['contest']:.2f}[/blue]")
        if scores.get("tags", 0) > 0:
            score_labels.append(f"[magenta]tags: {scores['tags']:.2f}[/magenta]")
        if scores.get("statement", 0) > 0:
            score_labels.append(f"[yellow]statement: {scores['statement']:.2f}[/yellow]")
        lines.append("")
        lines.append("[bold]Match:[/bold] " + " | ".join(score_labels))

        if p.statement_latex:
            markup = _build_statement_markup(p.statement_latex, p.math_exprs)
            lines.append(f"\n[bold]Statement:[/bold]\n{markup}")
        elif p.statement:
            safe = p.statement.replace('[', '\\[').replace(']', '\\]')
            lines.append(f"\n[bold]Statement:[/bold]\n{safe}")

        for label, latex, plain in [
            ("Input", p.input_spec_latex, p.input_specification),
            ("Output", p.output_spec_latex, p.output_specification),
            ("Notes", p.notes_latex, p.notes),
        ]:
            if latex:
                markup = _build_statement_markup(latex, [])
                lines.append(f"\n[bold]{label}:[/bold]\n{markup}")
            elif plain:
                safe = plain.replace('[', '\\[').replace(']', '\\]')
                lines.append(f"\n[bold]{label}:[/bold]\n{safe}")

        if p.test_cases:
            lines.append("\n[bold]Sample Tests:[/bold]")
            for i, tc in enumerate(p.test_cases[:3], 1):
                inp = tc["input"][:300]
                out = tc["output"][:300]
                lines.append(f"\nTest {i}:")
                lines.append(f"Input:\n{inp}")
                lines.append(f"Output:\n{out}")

        detail.mount(Static("\n".join(lines)))

    def action_focus_search(self) -> None:
        self.query_one("#search-box", Input).focus()

    def action_open_in_browser(self) -> None:
        if self._selected_problem:
            webbrowser.open(self._selected_problem.link)

    def action_show_math(self, index: str) -> None:
        idx = int(index)
        p = self._selected_problem
        if not p or idx >= len(p.math_exprs):
            return

        latex_raw, plain_text = p.math_exprs[idx]
        img_dir = MATH_IMAGES_DIR / p.key
        img_dir.mkdir(parents=True, exist_ok=True)
        img_path = img_dir / f"{idx}.png"

        if not img_path.exists():
            ok = render_latex_image(latex_raw, str(img_path))
            if not ok:
                self.notify("Could not render equation")
                return

        if self._images_supported:
            self.push_screen(MathPopup(plain_text, img_path=str(img_path)))
        else:
            ascii_path = img_dir / f"{idx}_ascii.txt"
            if not ascii_path.exists():
                ascii_art = img_to_ascii(str(img_path), 60, self._truecolor)
                if ascii_art:
                    ascii_path.write_text(ascii_art)
            if ascii_path.exists():
                self.push_screen(MathPopup(plain_text, ascii_art=ascii_path.read_text()))

    def action_refresh(self) -> None:
        cache = CACHE_DIR / "problems.json"
        if cache.exists(): cache.unlink()
        self._loading = True
        self.results = []
        self.query_one("#tree-panel", Tree).clear()
        self.query_one("#detail-panel", VerticalScroll).remove_children()
        self.run_worker(self._load(), exclusive=True)


if __name__ == "__main__":
    app = CfApp()
    app.run()