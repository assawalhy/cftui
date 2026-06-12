import argparse
import asyncio
import http.cookiejar
import json
import logging
import os
import re
import sys
import webbrowser
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher
from typing import List, Optional, Dict, Tuple
from pathlib import Path

import requests
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll, Center
from textual.screen import ModalScreen, Screen
from textual.widgets import Header, Input, Tree, Static, Button
from textual.widgets.tree import TreeNode
from scrapling.fetchers import Fetcher

logging.getLogger('scrapling').setLevel(logging.WARNING)
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)

from latex_utils import process_math_text
from math_render import render_latex_image, img_to_ascii


CACHE_DIR = Path(__file__).parent / ".cache"
STATEMENTS_CACHE = CACHE_DIR / "statements"
PROBLEMS_CACHE = CACHE_DIR / "problems.json"
MATH_IMAGES_DIR = CACHE_DIR / "math_images"
COOKIE_FILE = CACHE_DIR / "cf_cookies.txt"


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


@dataclass
class Contest:
    id: int
    name: str
    phase: str
    start_time_str: str
    duration_str: str
    remaining_time: str
    problems: List[Problem] = field(default_factory=list)
    registered: bool = False


CREDENTIALS_FILE = os.path.expanduser('~/.cftui')


def load_credentials() -> Tuple[str, str]:
    handle = os.environ.get('CF_HANDLE', '')
    password = os.environ.get('CF_PASSWORD', '')
    if handle and password:
        return handle, password
    if os.path.isfile(CREDENTIALS_FILE):
        with open(CREDENTIALS_FILE) as f:
            for line in f:
                line = line.strip()
                if '=' in line:
                    k, v = line.split('=', 1)
                    k, v = k.strip(), v.strip()
                    if k == 'CF_HANDLE' and not handle:
                        handle = v
                    elif k == 'CF_PASSWORD' and not password:
                        password = v
    return handle, password


def login_cf(handle: str, password: str) -> Optional[requests.Session]:
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:136.0) Gecko/20100101 Firefox/136.0'})
    resp = session.get('https://codeforces.com/enter')
    if resp.status_code != 200:
        return None
    csrf = re.search(r'<input[^>]*name="csrf_token"[^>]*value="([^"]*)"', resp.text)
    ftaa = re.search(r'<input[^>]*name="ftaa"[^>]*value="([^"]*)"', resp.text)
    bfaa = re.search(r'<input[^>]*name="bfaa"[^>]*value="([^"]*)"', resp.text)
    if not csrf:
        return None
    data = {
        'csrf_token': csrf.group(1),
        'ftaa': ftaa.group(1) if ftaa else '',
        'bfaa': bfaa.group(1) if bfaa else '',
        'handleOrEmail': handle,
        'password': password,
        'action': 'enter',
    }
    resp = session.post('https://codeforces.com/enter', data=data)
    if resp.status_code != 200 or 'Invalid' in resp.text:
        return None
    save_session_cookies(session)
    return session


def check_registration(session: requests.Session, contest_id: int) -> bool:
    resp = session.get(f'https://codeforces.com/contestRegistration/{contest_id}')
    if resp.status_code != 200:
        return False
    return 'Already registered' in resp.text or 'already registered' in resp.text


def register_for_contest(session: requests.Session, contest_id: int) -> Tuple[bool, str]:
    resp = session.get(f'https://codeforces.com/contestRegistration/{contest_id}')
    if resp.status_code != 200:
        return False, 'Failed to load registration page'
    if 'Already registered' in resp.text or 'already registered' in resp.text:
        return True, 'Already registered'
    csrf = re.search(r'<input[^>]*name="csrf_token"[^>]*value="([^"]*)"', resp.text)
    ftaa = re.search(r'<input[^>]*name="ftaa"[^>]*value="([^"]*)"', resp.text)
    bfaa = re.search(r'<input[^>]*name="bfaa"[^>]*value="([^"]*)"', resp.text)
    if not csrf:
        return False, 'Could not find CSRF token'
    data = {
        'csrf_token': csrf.group(1),
        'ftaa': ftaa.group(1) if ftaa else '',
        'bfaa': bfaa.group(1) if bfaa else '',
        'action': 'register',
        'takePartAsVirtual': 'on',
        'confirmed': 'true',
    }
    resp = session.post(f'https://codeforces.com/contestRegistration/{contest_id}', data=data)
    if 'Successfully registered' in resp.text or 'Already registered' in resp.text:
        return True, 'Registration successful'
    err = re.search(r'<span[^>]*class="error"[^>]*>([^<]+)', resp.text)
    return False, err.group(1) if err else 'Registration failed'


def load_cached_session(handle: str, password: str) -> Optional[requests.Session]:
    if not COOKIE_FILE.is_file():
        return None
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:136.0) Gecko/20100101 Firefox/136.0'})
    jar = http.cookiejar.LWPCookieJar(str(COOKIE_FILE))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except Exception:
        return None
    session.cookies = jar
    try:
        resp = session.get('https://codeforces.com/', timeout=15)
    except Exception:
        return None
    if handle.lower() in resp.text.lower():
        return session
    return None


def save_session_cookies(session: requests.Session) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    jar = http.cookiejar.LWPCookieJar(str(COOKIE_FILE))
    for cookie in session.cookies:
        jar.set_cookie(cookie)
    jar.save(ignore_discard=True, ignore_expires=True)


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


def parse_cf_url(url: str) -> dict:
    """Parse a Codeforces URL. Returns dict with type='problem'|'contest' and ids, or None."""
    m = re.search(r'codeforces\.com/problemset/problem/(\d+)/([A-Za-z0-9]+)', url)
    if m:
        return {'type': 'problem', 'contest_id': int(m.group(1)), 'index': m.group(2)}
    m = re.search(r'codeforces\.com/contest/(\d+)(?:/problem/([A-Za-z0-9]+))?', url)
    if m:
        cid = int(m.group(1))
        idx = m.group(2)
        if idx:
            return {'type': 'problem', 'contest_id': cid, 'index': idx}
        return {'type': 'contest', 'contest_id': cid}
    return {}


def scrape_live_contests() -> List[Contest]:
    page = Fetcher.get("https://codeforces.com/contests")
    tables = page.css("table")
    if not tables:
        return []
    contests = []
    upcoming_table = tables[0]
    rows = upcoming_table.css("tr")[1:]
    for row in rows:
        cells = row.css("td")
        if len(cells) < 5:
            continue
        name_cell = cells[0]
        link = name_cell.find("a")
        name = name_cell.get_all_text().strip()
        contest_id = 0
        if link:
            href = link.attrib.get("href", "")
            if "/contest/" in href:
                try:
                    contest_id = int(href.split("/contest/")[1].split("/")[0])
                except (ValueError, IndexError):
                    pass
        start_text = cells[2].get_all_text().strip()
        duration_text = cells[3].get_all_text().strip()
        status_text = cells[4].get_all_text().strip()

        remaining = re.sub(r'Before\s*(start|registration)?', '', status_text).strip()
        if not remaining:
            if 'Final standings' in status_text:
                remaining = "Finished"
            elif 'Enter' in status_text or 'Register' in status_text:
                remaining = "Running"
            else:
                remaining = status_text

        if 'Before' in status_text:
            phase = "BEFORE"
        elif 'Final' in status_text:
            phase = "FINISHED"
        else:
            phase = "CODING"

        contests.append(Contest(
            id=contest_id, name=name, phase=phase,
            start_time_str=start_text, duration_str=duration_text,
            remaining_time=remaining,
        ))
    return contests


def compute_remaining_for_contest(c: Contest) -> str:
    now = datetime.now(timezone.utc)
    for fmt in ['%b/%d/%Y %H:%M', '%b/%d/%Y %H:%M:%S']:
        try:
            start = datetime.strptime(c.start_time_str.strip(), fmt).replace(tzinfo=timezone.utc)
            break
        except ValueError:
            continue
    else:
        return c.remaining_time
    duration_minutes = 0
    if ':' in c.duration_str:
        parts = c.duration_str.split(':')
        try:
            duration_minutes = int(parts[0]) * 60 + int(parts[1])
        except (ValueError, IndexError):
            pass
    if c.phase == "BEFORE":
        if start > now:
            delta = start - now
            days = delta.days
            hours = delta.seconds // 3600
            mins = (delta.seconds % 3600) // 60
            secs = delta.seconds % 60
            if days > 0:
                return f"{days}d {hours:02d}:{mins:02d}:{secs:02d}"
            return f"{hours:02d}:{mins:02d}:{secs:02d}"
        c.phase = "CODING"
    if c.phase == "CODING":
        end = start + timedelta(minutes=duration_minutes)
        if end > now:
            delta = end - now
            hours = delta.seconds // 3600
            mins = (delta.seconds % 3600) // 60
            secs = delta.seconds % 60
            return f"Remaining {hours:02d}:{mins:02d}:{secs:02d}"
        c.phase = "FINISHED"
        return "Finished"
    return "Finished"


def truncate_middle(text: str, max_len: int) -> str:
    if len(text) <= max_len or max_len < 5:
        return text
    half = (max_len - 3) // 2
    return text[:half] + "..." + text[-half:]


def scrape_contest_problems(contest_id: int) -> List[Problem]:
    resp = requests.get(
        f"https://codeforces.com/api/contest.standings?contestId={contest_id}&from=1&count=1"
    )
    data = resp.json()
    problems = []
    if data.get("status") == "OK" and data.get("result", {}).get("problems"):
        for p in data["result"]["problems"]:
            problems.append(Problem(
                contest_id=contest_id, index=p["index"],
                name=p["name"], rating=p.get("rating"),
                tags=p.get("tags", []),
            ))
    return problems


def render_problem_detail(detail: VerticalScroll, p: Problem, scores: Optional[Dict[str, float]] = None,
                          show_math_callback: Optional[str] = None) -> None:
    if scores is None:
        scores = {}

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
    if score_labels:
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


class MathPopup(ModalScreen):
    """Modal popup showing rendered math expression as ASCII art."""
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

    def __init__(self, plain_text: str, ascii_art: str = ""):
        super().__init__()
        self._plain_text = plain_text
        self._ascii_art = ascii_art

    def compose(self) -> ComposeResult:
        with Center():
            with Vertical(id="math-box"):
                yield Static(f"[bold]{self._plain_text}[/bold]", id="math-title")
                if self._ascii_art:
                    yield Static(self._ascii_art)
                yield Static("Press Escape to close", id="math-close")

    def key_escape(self) -> None:
        self.dismiss()


class MainScreen(Screen):
    CSS = """
    MainScreen {
        align: center middle;
    }
    #nav-title {
        text-align: center;
        margin-bottom: 2;
    }
    #nav-buttons {
        width: 40;
        height: auto;
    }
    #nav-buttons Button {
        width: 100%;
        margin-bottom: 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="nav-buttons"):
            yield Static("[bold]Codeforces Browser[/bold]", id="nav-title")
            yield Button("Problems", id="btn-problems", variant="primary")
            yield Button("Live Contests", id="btn-live", variant="primary")
            yield Button("Contests", id="btn-contests", variant="default")
            yield Button("Gyms", id="btn-gyms", variant="default")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-problems":
            self.app.push_screen(ProblemSearchScreen())
        elif bid == "btn-live":
            self.app.push_screen(LiveContestsScreen())
        elif bid == "btn-contests":
            self.notify("Coming soon", severity="warning")
        elif bid == "btn-gyms":
            self.notify("Coming soon", severity="warning")


class LiveContestsScreen(Screen):
    CSS = """
    LiveContestsScreen { layout: vertical; }
    #main-area { height: 1fr; }
    #contest-tree { width: 2fr; border: solid $primary; height: 100%; }
    #detail-panel { width: 3fr; border: solid $secondary; height: 100%; padding: 0 1; overflow-y: auto; }
    #status { dock: bottom; height: 1; background: $surface; color: $text; padding: 0 1; }
    #loading-notice { dock: top; height: 3; text-align: center; }
    """
    BINDINGS = [
        Binding("escape", "back", "Back"),
        Binding("r", "refresh", "Refresh"),
        Binding("ctrl+o", "open_in_browser", "Open"),
    ]

    def __init__(self, select_contest_id: Optional[int] = None):
        super().__init__()
        self._contests: List[Contest] = []
        self._selected_problem: Optional[Problem] = None
        self._select_contest_id = select_contest_id
        self._active_contest: Optional[Contest] = None
        self._session: Optional[requests.Session] = None
        self._handle: str = ""
        self._header_widget: Optional[Static] = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("[dim]Loading contests...[/dim]", id="loading-notice")
        with Horizontal(id="main-area"):
            yield Tree("", id="contest-tree")
            yield VerticalScroll(id="detail-panel")
        yield Static(id="status")

    def on_mount(self) -> None:
        tree = self.query_one("#contest-tree", Tree)
        tree.show_root = False
        self.run_worker(self._load(), exclusive=True)
        self.set_interval(15, self._refresh_times)

    async def _load(self) -> None:
        status = self.query_one("#status", Static)
        loading = self.query_one("#loading-notice", Static)
        status.update("Fetching contests page from codeforces.com...")
        try:
            self._contests = await asyncio.to_thread(scrape_live_contests)
            loading.remove()
        except Exception as e:
            loading.update(f"[red]Error: {e}[/red]")
            status.update("Failed to load contests")
            return

        def sort_key(c: Contest):
            for fmt in ['%b/%d/%Y %H:%M', '%b/%d/%Y %H:%M:%S']:
                try:
                    start = datetime.strptime(c.start_time_str.strip(), fmt).replace(tzinfo=timezone.utc)
                    break
                except ValueError:
                    start = None
            phase_order = 0 if c.phase == "CODING" else 1
            return (phase_order, start or datetime.max.replace(tzinfo=timezone.utc))

        self._contests.sort(key=sort_key)

        handle, password = load_credentials()
        if handle and password:
            self._session = await asyncio.to_thread(load_cached_session, handle, password)
            if self._session:
                self._handle = handle
                status.update(f"Cached session restored for {handle}")
            else:
                status.update("Logging in...")
                self._session = await asyncio.to_thread(login_cf, handle, password)
                self._handle = handle
            if self._session:
                status.update("Checking registration status...")
                for c in self._contests:
                    if c.phase == "BEFORE":
                        c.registered = await asyncio.to_thread(check_registration, self._session, c.id)

        tree = self.query_one("#contest-tree", Tree)

        for c in self._contests:
            phase_icon = "⏳" if c.phase == "BEFORE" else "▶"
            safe_name = truncate_middle(c.name, 48).replace('[', '\\[').replace(']', '\\]')
            check = " [green]✓[/green]" if c.registered else ""
            label = f"{phase_icon} {safe_name}{check}"
            node = tree.root.add(label)
            node._contest = c
            node._loaded = False

        if self._select_contest_id:
            for child in list(tree.root.children):
                c = getattr(child, '_contest', None)
                if c and c.id == self._select_contest_id:
                    await self._expand_contest(child)
                    child.expand()
                    break

        login_info = f" | Logged in as {self._handle}" if self._session else " | Not logged in"
        status.update(f"Loaded {len(self._contests)} live contests{login_info}")

    def _refresh_times(self) -> None:
        tree = self.query_one("#contest-tree", Tree)
        for child in list(tree.root.children):
            c = getattr(child, '_contest', None)
            if not c:
                continue
            c.remaining_time = compute_remaining_for_contest(c)

        self._rebuild_tree_labels()

        if self._header_widget:
            self._header_widget.update(self._contest_header_markup(self._active_contest))

    @on(Tree.NodeSelected)
    async def on_node_select(self, event: Tree.NodeSelected) -> None:
        node = event.node
        contest = getattr(node, "_contest", None)
        if contest:
            self._active_contest = contest
            detail = self.query_one("#detail-panel", VerticalScroll)
            if not getattr(node, "_loaded", False):
                await self._expand_contest(node)
            else:
                detail.remove_children()
                self._header_widget = Static(self._contest_header_markup(contest))
                detail.mount(self._header_widget)
            return
        p = getattr(node, "_problem", None)
        if p:
            self._selected_problem = p
            detail = self.query_one("#detail-panel", VerticalScroll)
            if not p.statement_latex:
                detail.remove_children()
                if self._active_contest:
                    self._header_widget = Static(self._contest_header_markup(self._active_contest))
                    detail.mount(self._header_widget)
                detail.mount(Static("[dim]Loading statement...[/dim]"))
                await asyncio.to_thread(fetch_statement, p)
            detail.remove_children()
            if self._active_contest:
                self._header_widget = Static(self._contest_header_markup(self._active_contest))
                detail.mount(self._header_widget)
            render_problem_detail(detail, p)
            asyncio.create_task(self._prefetch_contest(node))

    def _contest_header_markup(self, c: Contest) -> str:
        safe_time = c.remaining_time.replace('[', '\\[').replace(']', '\\]')
        items = "[@click=open_contest_problems]Problems[/] | [@click=open_standings]Standings[/] | [@click=open_friends]Friends[/]"
        reg_status = ""
        if c.phase == "BEFORE" and self._session:
            if c.registered:
                reg_status = "\n[green]Already registered ✓[/green]"
            else:
                reg_status = f"\n[yellow]Not registered[/yellow] — [@click=register_for_contest({c.id})]Register[/]"
        elif c.phase == "BEFORE" and not self._session:
            reg_status = "\n[dim]Set CF_HANDLE/CF_PASSWORD to register[/dim]"
        return f"[bold]{c.name}[/bold]\nRemaining: {safe_time}\n{items}{reg_status}"

    async def _expand_contest(self, node: TreeNode) -> None:
        contest = node._contest
        self._active_contest = contest
        status = self.query_one("#status", Static)
        detail = self.query_one("#detail-panel", VerticalScroll)
        status.update(f"Fetching problems for {contest.name}...")
        detail.remove_children()
        self._header_widget = Static(self._contest_header_markup(contest))
        detail.mount(self._header_widget)
        problems = await asyncio.to_thread(scrape_contest_problems, contest.id)
        contest.problems = problems
        for p in problems:
            leaf = node.add_leaf(f"{p.index} - {p.name}")
            leaf._problem = p
        node._loaded = True
        node.expand()
        status.update(f"{contest.name}: {len(problems)} problems")

    async def _prefetch_contest(self, node: TreeNode) -> None:
        sem = asyncio.Semaphore(5)

        async def fetch_one(p: Problem) -> None:
            async with sem:
                await asyncio.to_thread(fetch_statement, p)

        tasks = []
        for child in getattr(node.parent, 'children', []):
            cp = getattr(child, '_problem', None)
            if cp and cp != getattr(node, '_problem', None) and not cp.statement_latex:
                tasks.append(fetch_one(cp))
        if tasks:
            status = self.query_one("#status", Static)
            status.update(f"Prefetching {len(tasks)} statements...")
            await asyncio.gather(*tasks)
            status.update("")

    def action_back(self) -> None:
        self.dismiss()

    def action_refresh(self) -> None:
        self.run_worker(self._load(), exclusive=True)

    def action_open_in_browser(self) -> None:
        if self._selected_problem:
            webbrowser.open(self._selected_problem.link)

    def action_open_contest_problems(self) -> None:
        if self._active_contest:
            webbrowser.open(f"https://codeforces.com/contest/{self._active_contest.id}")

    def action_open_standings(self) -> None:
        if self._active_contest:
            webbrowser.open(f"https://codeforces.com/contest/{self._active_contest.id}/standings")

    def action_open_friends(self) -> None:
        if self._active_contest:
            webbrowser.open(f"https://codeforces.com/contest/{self._active_contest.id}/standings/friends")

    def action_register_for_contest(self, contest_id: str) -> None:
        cid = int(contest_id)
        if not self._session:
            self.notify("Log in required — set CF_HANDLE/CF_PASSWORD", severity="error")
            return
        success, msg = register_for_contest(self._session, cid)
        if success:
            if self._active_contest and self._active_contest.id == cid:
                self._active_contest.registered = True
            for c in self._contests:
                if c.id == cid:
                    c.registered = True
            self._rebuild_tree_labels()
            detail = self.query_one("#detail-panel", VerticalScroll)
            detail.remove_children()
            self._header_widget = Static(self._contest_header_markup(self._active_contest or self._contests[0]))
            detail.mount(self._header_widget)
            self.notify(f"✓ {msg}", severity="information")
        else:
            self.notify(f"Registration failed: {msg}", severity="error")

    def _rebuild_tree_labels(self) -> None:
        tree = self.query_one("#contest-tree", Tree)
        for node in list(tree.root.children):
            c = getattr(node, '_contest', None)
            if not c:
                continue
            phase_icon = "⏳" if c.phase == "BEFORE" else "▶"
            safe_name = truncate_middle(c.name, 48).replace('[', '\\[').replace(']', '\\]')
            check = " [green]✓[/green]" if c.registered else ""
            node.label = f"{phase_icon} {safe_name}{check}"


class ContestsScreen(Screen):
    CSS = """
    ContestsScreen { align: center middle; }
    """
    BINDINGS = [Binding("escape", "back", "Back")]

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Contests — coming soon")

    def action_back(self) -> None:
        self.dismiss()


class GymsScreen(Screen):
    CSS = """
    GymsScreen { align: center middle; }
    """
    BINDINGS = [Binding("escape", "back", "Back")]

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Gyms — coming soon")

    def action_back(self) -> None:
        self.dismiss()


class ProblemSearchScreen(Screen):
    CSS = """
    Screen { layout: vertical; }
    #search-box { dock: top; height: 3; padding: 0 1; }
    #main-area { height: 1fr; }
    #tree-panel { width: 2fr; border: solid $primary; height: 100%; }
    #detail-panel { width: 3fr; border: solid $secondary; height: 100%; padding: 0 1; overflow-y: auto; }
    #status { dock: bottom; height: 1; background: $surface; color: $text; padding: 0 1; }
    #scope-notice { dock: top; height: 1; background: $accent; color: $text; padding: 0 1; text-align: center; }
    """
    BINDINGS = [
        Binding("/", "focus_search", "Search"),
        Binding("escape", "back", "Back"),
        Binding("r", "refresh", "Refresh"),
        Binding("ctrl+o", "open_in_browser", "Open"),
    ]

    def __init__(self, scope_contest_id: Optional[int] = None,
                 highlight_problem: Optional[Tuple[int, str]] = None):
        super().__init__()
        self.problems: List[Problem] = []
        self.results: list = []
        self._loading = True
        self._results_cache: Dict[str, list] = {}
        self._selected_problem: Optional[Problem] = None
        self._fetch_task: Optional[asyncio.Task] = None
        self._scope_contest_id = scope_contest_id
        self._highlight = highlight_problem

    def compose(self) -> ComposeResult:
        yield Header()
        if self._scope_contest_id:
            yield Static(f"[bold]Contest {self._scope_contest_id}[/bold] — search within contest problems",
                         id="scope-notice")
        yield Input(placeholder="Search by name, contest ID, tag...", id="search-box")
        with Horizontal(id="main-area"):
            yield Tree("Problems", id="tree-panel")
            yield VerticalScroll(id="detail-panel")
        yield Static(id="status")

    def on_mount(self) -> None:
        self.run_worker(self._load(), exclusive=True)

    async def _load(self) -> None:
        self.problems = load_problems()
        if self._scope_contest_id:
            self.problems = [p for p in self.problems if p.contest_id == self._scope_contest_id]
            if not self.problems:
                self.problems = await asyncio.to_thread(scrape_contest_problems, self._scope_contest_id)
        self._loading = False

        if self._highlight:
            target = None
            for p in self.problems:
                if p.contest_id == self._highlight[0] and p.index == self._highlight[1]:
                    target = p
                    break
            if target:
                self._show_init_problem(target)
                return

        prefix = f"Contest {self._scope_contest_id}: " if self._scope_contest_id else ""
        self.query_one("#status", Static).update(
            f"{prefix}{len(self.problems)} problems. Type to search."
        )

    def _show_init_problem(self, p: Problem) -> None:
        self._selected_problem = p
        scores = {"name": 1.0, "contest": 1.0, "tags": 1.0, "statement": 1.0, "max": 1.0}
        self.results = [(p, scores)]
        self._rebuild_tree()
        tree = self.query_one("#tree-panel", Tree)
        for group_node in tree.root.children:
            for child in getattr(group_node, 'children', []):
                cp = getattr(child, '_problem', None)
                if cp is p:
                    tree.select_node(child)
                    break

    @on(Input.Changed, "#search-box")
    async def on_search(self, event: Input.Changed) -> None:
        if self._loading:
            return
        query = event.value.strip()
        if len(query) < 2:
            self.query_one("#tree-panel", Tree).clear()
            self.query_one("#detail-panel", VerticalScroll).remove_children()
            prefix = f"Contest {self._scope_contest_id}: " if self._scope_contest_id else ""
            self.query_one("#status", Static).update(
                f"{prefix}{len(self.problems)} problems. Type at least 2 chars."
            )
            return

        self.query_one("#status", Static).update("Searching...")
        await self._do_search(query)

    async def _do_search(self, query: str) -> None:
        self.results = search_problems(self.problems, query, max_results=150)

        if self._fetch_task:
            self._fetch_task.cancel()
            self._fetch_task = None

        self._rebuild_tree()

        need_stmt = [p for p, _ in self.results if not p.statement_latex]
        if need_stmt and len(query) > 3:
            self._fetch_task = asyncio.create_task(
                self._fetch_statements_async(need_stmt, query)
            )

    async def _fetch_statements_async(self, problems: List[Problem], query: str) -> None:
        sem = asyncio.Semaphore(5)

        async def fetch_one(p: Problem) -> None:
            async with sem:
                await asyncio.to_thread(fetch_statement, p)

        total = len(problems)
        for i in range(0, total, 5):
            batch = problems[i:i+5]
            self.query_one("#status", Static).update(
                f"Fetching statements... ({i+1}-{min(i+5, total)}/{total})"
            )
            await asyncio.gather(*[fetch_one(p) for p in batch])
            self.results = search_problems([p for p, _ in self.results], query, max_results=150)
            self._rebuild_tree()
        self.query_one("#status", Static).update(
            f"Found {len(self.results)} matches. Statements fetched."
        )

    def _rebuild_tree(self) -> None:
        tree = self.query_one("#tree-panel", Tree)
        tree.clear()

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

        sel = self._selected_problem
        if sel:
            for p, s in self.results:
                if p is sel:
                    detail = self.query_one("#detail-panel", VerticalScroll)
                    detail.remove_children()
                    render_problem_detail(detail, p, s)
                    break

    @on(Tree.NodeSelected)
    async def on_tree_select(self, event: Tree.NodeSelected) -> None:
        node = event.node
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

        p = getattr(node, "_problem", None)
        scores = getattr(node, "_scores", None)
        if p and scores:
            detail = self.query_one("#detail-panel", VerticalScroll)
            if not p.statement_latex:
                detail.remove_children()
                detail.mount(Static("[dim]Loading statement...[/dim]"))
                await asyncio.to_thread(fetch_statement, p)
            detail.remove_children()
            self._selected_problem = p
            render_problem_detail(detail, p, scores)
            asyncio.create_task(self._prefetch_visible(p))

    async def _prefetch_visible(self, current: Problem) -> None:
        sem = asyncio.Semaphore(5)
        tree = self.query_one("#tree-panel", Tree)

        async def fetch_one(p: Problem) -> None:
            async with sem:
                await asyncio.to_thread(fetch_statement, p)

        tasks = []
        for group_node in tree.root.children:
            for child in getattr(group_node, 'children', []):
                cp = getattr(child, '_problem', None)
                if cp and cp != current and not cp.statement_latex:
                    tasks.append(fetch_one(cp))

        if tasks:
            self.query_one("#status", Static).update(f"Prefetching {len(tasks)} statements...")
            await asyncio.gather(*tasks)
            query = self.query_one("#search-box", Input).value.strip()
            if query:
                self.results = search_problems([p for p, _ in self.results], query, max_results=150)
                self._rebuild_tree()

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

        ascii_path = img_dir / f"{idx}_ascii.txt"
        if not ascii_path.exists():
            ascii_art = img_to_ascii(str(img_path), 60)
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

    def action_back(self) -> None:
        self.dismiss()


class CfApp(App):
    TITLE = "Codeforces Browser"
    CSS = """
    Screen { layout: vertical; }
    """

    def __init__(self, cli_args):
        super().__init__()
        self._cli_args = cli_args

    def on_mount(self) -> None:
        args = self._cli_args

        if args.url:
            parsed = parse_cf_url(args.url)
            if parsed.get('type') == 'problem':
                self.push_screen(ProblemSearchScreen(
                    scope_contest_id=parsed['contest_id'],
                    highlight_problem=(parsed['contest_id'], parsed['index']),
                ))
            elif parsed.get('type') == 'contest':
                self.push_screen(LiveContestsScreen(select_contest_id=parsed['contest_id']))
            else:
                self.push_screen(ProblemSearchScreen())
        elif args.live_contests:
            self.push_screen(LiveContestsScreen())
        elif args.contests:
            self.push_screen(ContestsScreen())
        else:
            self.push_screen(MainScreen())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Codeforces Browser TUI")
    parser.add_argument('url', nargs='?', help='Problem or contest URL to open directly')
    parser.add_argument('--live-contests', action='store_true', help='Open live contests page')
    parser.add_argument('--contests', action='store_true', help='Open contests page')
    args = parser.parse_args()
    app = CfApp(args)
    app.run()
