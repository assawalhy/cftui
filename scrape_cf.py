import json
import re
import time
import asyncio
import requests
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict
from scrapling.fetchers import Fetcher, StealthyFetcher


@dataclass
class TestCase:
    input: str
    output: str


@dataclass
class Problem:
    name: str
    problem_link: str
    contest_link: str
    rating: Optional[int]
    tags: List[str]
    test_cases: List[TestCase]
    statement_markdown: str


def fetch_problem_list_from_api() -> List[dict]:
    """Fetch all problems from Codeforces API."""
    resp = requests.get("https://codeforces.com/api/problemset.problems")
    data = resp.json()
    if data["status"] != "OK":
        raise Exception("Failed to fetch problem list from API")
    return data["result"]["problems"]


async def fetch_ratings_from_problemset() -> Dict[str, int]:
    """Fetch all problem ratings from the problemset page."""
    print("Fetching ratings from problemset page...")
    page = await StealthyFetcher.async_fetch("https://codeforces.com/problemset")
    
    ratings = {}
    rows = page.css("table.problems tr")
    for row in rows:
        cells = row.css("td")
        if len(cells) >= 4:
            problem_id = cells[0].get_all_text().strip()
            rating_text = cells[3].get_all_text().strip()
            if problem_id and rating_text.isdigit():
                ratings[problem_id] = int(rating_text)
    
    print(f"Found {len(ratings)} problem ratings")
    return ratings


async def fetch_problem_details(problem_info: dict, ratings: Dict[str, int]) -> Optional[Problem]:
    """Fetch detailed information for a single problem."""
    contest_id = problem_info["contestId"]
    index = problem_info["index"]
    name = problem_info["name"]
    tags = problem_info.get("tags", [])
    
    problem_key = f"{contest_id}{index}"
    problem_link = f"https://codeforces.com/problemset/problem/{contest_id}/{index}"
    contest_link = f"https://codeforces.com/contest/{contest_id}"
    
    rating = ratings.get(problem_key)
    
    page = Fetcher.get(problem_link)
    
    page_tags = []
    tag_elems = page.css(".tag-box")
    for tag in tag_elems:
        tag_text = tag.get_all_text().strip()
        if tag_text:
            page_tags.append(tag_text)
    
    if not page_tags:
        page_tags = tags
    
    test_cases = []
    sample_tests = page.css(".sample-test")
    for sample in sample_tests:
        input_elem = sample.find(".input pre")
        output_elem = sample.find(".output pre")
        if input_elem and output_elem:
            test_cases.append(TestCase(
                input=input_elem.get_all_text().strip(),
                output=output_elem.get_all_text().strip()
            ))
    
    statement_markdown = convert_statement_to_markdown(page)
    
    return Problem(
        name=name,
        problem_link=problem_link,
        contest_link=contest_link,
        rating=rating,
        tags=page_tags,
        test_cases=test_cases,
        statement_markdown=statement_markdown
    )


def convert_statement_to_markdown(page) -> str:
    """Convert problem statement HTML to markdown."""
    statement = page.find(".problem-statement")
    if not statement:
        return ""
    
    parts = []
    
    def process_element(elem):
        if elem.tag == "div":
            class_attr = elem.attrib.get("class", "")
            if "header" in class_attr or "tag-box" in class_attr or "sample-test" in class_attr:
                return
        elif elem.tag == "p":
            text = elem.get_all_text().strip()
            if text:
                parts.append(text)
            return
        elif elem.tag == "pre":
            text = elem.get_all_text().strip()
            if text:
                parts.append(f"```\n{text}\n```")
            return
        elif elem.tag == "ul":
            for li in elem.css("li"):
                text = li.get_all_text().strip()
                if text:
                    parts.append(f"- {text}")
            return
        elif elem.tag == "ol":
            for i, li in enumerate(elem.css("li"), 1):
                text = li.get_all_text().strip()
                if text:
                    parts.append(f"{i}. {text}")
            return
        elif elem.tag in ["h2", "h3"]:
            text = elem.get_all_text().strip()
            if text:
                level = "##" if elem.tag == "h2" else "###"
                parts.append(f"{level} {text}")
            return
        elif elem.tag == "table":
            parts.append(html_table_to_markdown(elem))
            return
        
        for child in elem.children:
            process_element(child)
    
    process_element(statement)
    
    return "\n\n".join(parts)


def html_table_to_markdown(table) -> str:
    """Convert HTML table to markdown table."""
    rows = table.css("tr")
    if not rows:
        return ""
    
    markdown_rows = []
    for i, row in enumerate(rows):
        cells = row.css("th, td")
        cell_texts = [cell.get_all_text().strip().replace("|", "\\|") for cell in cells]
        markdown_rows.append("| " + " | ".join(cell_texts) + " |")
        
        if i == 0:
            markdown_rows.append("| " + " | ".join(["---"] * len(cell_texts)) + " |")
    
    return "\n".join(markdown_rows)


async def main(limit: Optional[int] = None):
    print("Fetching problem list from Codeforces API...")
    problems_info = fetch_problem_list_from_api()
    print(f"Found {len(problems_info)} problems")
    
    ratings = await fetch_ratings_from_problemset()
    
    if limit:
        problems_info = problems_info[:limit]
        print(f"Limited to first {limit} problems")
    
    problems = []
    for i, problem_info in enumerate(problems_info, 1):
        contest_id = problem_info["contestId"]
        index = problem_info["index"]
        name = problem_info["name"]
        print(f"[{i}/{len(problems_info)}] Scraping {contest_id}{index} - {name}...")
        try:
            problem = await fetch_problem_details(problem_info, ratings)
            if problem:
                problems.append(asdict(problem))
        except Exception as e:
            print(f"  Error: {e}")
        
        await asyncio.sleep(0.5)
    
    with open("codeforces_problems.json", "w", encoding="utf-8") as f:
        json.dump(problems, f, ensure_ascii=False, indent=2)
    
    print(f"\nSaved {len(problems)} problems to codeforces_problems.json")


if __name__ == "__main__":
    import sys
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    asyncio.run(main(limit))