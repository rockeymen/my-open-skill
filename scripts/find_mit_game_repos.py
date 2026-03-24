#!/usr/bin/env python3
"""Search GitHub for MIT-licensed game repositories and render an HTML report."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any


API_BASE = "https://api.github.com"
USER_AGENT = "my-open-skill/1.0"


@dataclass
class RepoMatch:
    owner: str
    name: str
    full_name: str
    html_url: str
    description: str
    topics: list[str] = field(default_factory=list)
    language: str = ""
    stargazers_count: int = 0
    forks_count: int = 0
    open_issues_count: int = 0
    updated_at: str = ""
    created_at: str = ""
    homepage: str = ""
    license_spdx: str = ""
    license_name: str = ""
    default_branch: str = ""
    preview_image_url: str = ""
    matched_queries: list[str] = field(default_factory=list)

    @property
    def score(self) -> tuple[int, int, int]:
        return (
            len(self.matched_queries),
            self.stargazers_count,
            self.forks_count,
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Search GitHub for MIT-licensed game projects and export HTML."
    )
    parser.add_argument(
        "--query",
        action="append",
        required=True,
        help="Free-text GitHub repository search query. Repeat for multiple angles.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Output HTML file path.",
    )
    parser.add_argument(
        "--title",
        default="GitHub MIT Game Projects Report",
        help="Report title shown in the hero section.",
    )
    parser.add_argument(
        "--intro",
        default="This page collects MIT-licensed open-source game repositories discovered on GitHub for the requested game direction.",
        help="Intro paragraph shown in the hero section.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=12,
        help="Maximum number of repositories to include in the final report.",
    )
    parser.add_argument(
        "--per-query",
        type=int,
        default=10,
        help="How many search hits to fetch per query before de-duplication.",
    )
    parser.add_argument(
        "--min-stars",
        type=int,
        default=0,
        help="Drop repositories with fewer than this many stars.",
    )
    parser.add_argument(
        "--sort",
        choices=("stars", "updated"),
        default="stars",
        help="GitHub repository search sort mode.",
    )
    parser.add_argument(
        "--featured-count",
        type=int,
        default=3,
        help="Number of featured cards to show first.",
    )
    return parser.parse_args()


def build_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_json(url: str, headers: dict[str, str]) -> Any:
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
    return json.loads(body.decode("utf-8"))


def search_repositories(
    query: str,
    per_query: int,
    sort: str,
    headers: dict[str, str],
) -> list[dict[str, Any]]:
    qualified_query = f"{query} license:mit archived:false fork:false"
    params = urllib.parse.urlencode(
        {
            "q": qualified_query,
            "sort": sort,
            "order": "desc",
            "per_page": per_query,
        }
    )
    url = f"{API_BASE}/search/repositories?{params}"
    payload = fetch_json(url, headers)
    return payload.get("items", [])


def fetch_repository(owner: str, repo: str, headers: dict[str, str]) -> dict[str, Any]:
    url = f"{API_BASE}/repos/{owner}/{repo}"
    return fetch_json(url, headers)


def fetch_readme(owner: str, repo: str, headers: dict[str, str]) -> dict[str, Any] | None:
    url = f"{API_BASE}/repos/{owner}/{repo}/readme"
    try:
        return fetch_json(url, headers)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def iso_to_date(value: str) -> str:
    if not value:
        return ""
    return value.split("T", 1)[0]


def decode_readme_content(readme: dict[str, Any]) -> str:
    content = readme.get("content")
    if not content:
        return ""
    encoding = readme.get("encoding")
    if encoding != "base64":
        return ""
    try:
        return base64.b64decode(content).decode("utf-8", errors="replace")
    except ValueError:
        return ""


def normalize_image_url(
    image_ref: str, owner: str, repo: str, default_branch: str
) -> str:
    image_ref = image_ref.strip()
    if not image_ref:
        return ""
    if image_ref.startswith(("http://", "https://")):
        return image_ref
    if image_ref.startswith("//"):
        return f"https:{image_ref}"
    if image_ref.startswith("/"):
        image_ref = image_ref.lstrip("/")
    image_ref = image_ref.replace("\\", "/")
    image_ref = re.sub(r"^\./", "", image_ref)
    return (
        f"https://raw.githubusercontent.com/"
        f"{owner}/{repo}/{default_branch}/{urllib.parse.quote(image_ref, safe='/')}"
    )


def extract_first_image_url(
    readme_text: str,
    owner: str,
    repo: str,
    default_branch: str,
) -> str:
    if not readme_text:
        return ""

    markdown_matches = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme_text)
    html_matches = re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', readme_text, re.I)
    candidates = markdown_matches + html_matches

    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate or candidate.lower().startswith("data:"):
            continue
        normalized = normalize_image_url(candidate, owner, repo, default_branch)
        lower = normalized.lower()
        if any(ext in lower for ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")):
            return normalized
    return ""


def collect_matches(args: argparse.Namespace) -> list[RepoMatch]:
    headers = build_headers()
    merged: dict[str, RepoMatch] = {}

    for query in args.query:
        items = search_repositories(query, args.per_query, args.sort, headers)
        for item in items:
            owner = item["owner"]["login"]
            name = item["name"]
            time.sleep(0.1)
            details = fetch_repository(owner, name, headers)
            license_info = details.get("license") or {}
            if license_info.get("spdx_id") != "MIT":
                continue
            stars = details.get("stargazers_count", 0)
            if stars < args.min_stars:
                continue

            full_name = details["full_name"]
            match = merged.get(full_name)
            if match is None:
                match = RepoMatch(
                    owner=owner,
                    name=name,
                    full_name=full_name,
                    html_url=details["html_url"],
                    description=details.get("description") or "No description provided.",
                    topics=details.get("topics") or [],
                    language=details.get("language") or "",
                    stargazers_count=stars,
                    forks_count=details.get("forks_count", 0),
                    open_issues_count=details.get("open_issues_count", 0),
                    updated_at=iso_to_date(details.get("updated_at", "")),
                    created_at=iso_to_date(details.get("created_at", "")),
                    homepage=details.get("homepage") or "",
                    license_spdx=license_info.get("spdx_id") or "",
                    license_name=license_info.get("name") or "",
                    default_branch=details.get("default_branch") or "main",
                )
                readme = fetch_readme(owner, name, headers)
                if readme:
                    readme_text = decode_readme_content(readme)
                    match.preview_image_url = extract_first_image_url(
                        readme_text,
                        owner,
                        name,
                        match.default_branch,
                    )
                merged[full_name] = match
            if query not in match.matched_queries:
                match.matched_queries.append(query)

    matches = sorted(merged.values(), key=lambda repo: repo.score, reverse=True)
    return matches[: args.limit]


def slugify(text: str) -> str:
    cleaned = []
    last_dash = False
    for char in text.lower():
        if char.isalnum():
            cleaned.append(char)
            last_dash = False
            continue
        if not last_dash:
            cleaned.append("-")
            last_dash = True
    slug = "".join(cleaned).strip("-")
    return slug or "report"


def render_badges(repo: RepoMatch) -> str:
    badges = ['<span class="badge good">MIT</span>']
    if repo.language:
        badges.append(f'<span class="badge">{escape(repo.language)}</span>')
    badges.append(f'<span class="badge">Stars {repo.stargazers_count}</span>')
    for topic in repo.topics[:3]:
        badges.append(f'<span class="badge">{escape(topic)}</span>')
    return "\n".join(badges)


def render_list_items(repo: RepoMatch) -> str:
    items = [
        f"<li>Matched queries: {escape(', '.join(repo.matched_queries))}</li>",
        f"<li>Updated: {escape(repo.updated_at or 'Unknown')}</li>",
        f"<li>Forks / Issues: {repo.forks_count} / {repo.open_issues_count}</li>",
        "<li>Commercial use check: review art, audio, fonts, and third-party assets separately.</li>",
    ]
    if repo.homepage:
        items.insert(2, f'<li>Homepage: <a href="{escape(repo.homepage)}" target="_blank" rel="noopener noreferrer">{escape(repo.homepage)}</a></li>')
    return "\n".join(items)


def escape(text: str) -> str:
    return html.escape(text, quote=True)


def render_card(repo: RepoMatch, featured: bool = False) -> str:
    classes = "card featured" if featured else "card"
    media_html = ""
    if repo.preview_image_url:
        media_html = (
            f'\n          <a class="card-media" href="{escape(repo.html_url)}" '
            'target="_blank" rel="noopener noreferrer">'
            f'<img src="{escape(repo.preview_image_url)}" alt="{escape(repo.full_name)} preview"></a>'
        )
    return f"""
        <article class="{classes}">
          {media_html}
          <h3><a href="{escape(repo.html_url)}" target="_blank" rel="noopener noreferrer">{escape(repo.full_name)}</a></h3>
          <div class="badge-row">
            {render_badges(repo)}
          </div>
          <p>{escape(repo.description)}</p>
          <ul>
            {render_list_items(repo)}
          </ul>
        </article>""".strip()


def render_html(title: str, intro: str, queries: list[str], matches: list[RepoMatch], featured_count: int) -> str:
    today = dt.date.today().isoformat()
    featured = matches[:featured_count]
    remaining = matches[featured_count:]
    search_query_text = " / ".join(queries)
    page_title = escape(title)
    hero_intro = escape(intro)
    query_badges = "\n".join(
        f'<span class="badge">{escape(query)}</span>' for query in queries
    )
    featured_html = "\n".join(render_card(repo, featured=True) for repo in featured)
    remaining_html = "\n".join(render_card(repo) for repo in remaining)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{page_title}</title>
  <style>
    :root {{
      --bg: #f4efe6;
      --panel: #fffaf2;
      --panel-2: #f7f0e4;
      --text: #1f1c18;
      --muted: #5f574d;
      --line: #d7c8b0;
      --accent: #9d4edd;
      --accent-2: #c77dff;
      --ok: #2d6a4f;
      --warn: #9c6644;
      --shadow: 0 12px 30px rgba(77, 58, 36, 0.12);
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      color: var(--text);
      background:
        radial-gradient(circle at top left, rgba(199, 125, 255, 0.16), transparent 28%),
        radial-gradient(circle at top right, rgba(255, 196, 61, 0.16), transparent 24%),
        linear-gradient(180deg, #f8f4ed 0%, #efe6d8 100%);
      line-height: 1.6;
    }}

    .wrap {{
      width: min(1100px, calc(100% - 32px));
      margin: 0 auto;
      padding: 36px 0 60px;
    }}

    .hero {{
      background: linear-gradient(135deg, rgba(157, 78, 221, 0.12), rgba(255, 245, 222, 0.72));
      border: 1px solid rgba(157, 78, 221, 0.18);
      border-radius: 24px;
      padding: 28px;
      box-shadow: var(--shadow);
      margin-bottom: 24px;
    }}

    h1, h2, h3 {{
      margin: 0 0 12px;
      line-height: 1.2;
    }}

    h1 {{
      font-size: clamp(28px, 4vw, 42px);
      letter-spacing: -0.03em;
    }}

    h2 {{
      font-size: clamp(22px, 3vw, 30px);
      margin-top: 28px;
    }}

    h3 {{
      font-size: 20px;
    }}

    p {{
      margin: 0 0 12px;
    }}

    .meta {{
      color: var(--muted);
      font-size: 14px;
    }}

    .grid {{
      display: grid;
      gap: 18px;
      grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      margin-top: 18px;
    }}

    .card {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 20px;
      padding: 20px;
      box-shadow: var(--shadow);
      overflow: hidden;
    }}

    .card.featured {{
      background: linear-gradient(180deg, rgba(255, 255, 255, 0.9), rgba(247, 240, 228, 0.98));
      border-color: rgba(157, 78, 221, 0.28);
    }}

    .card-media {{
      display: block;
      margin: -20px -20px 16px;
      overflow: hidden;
      border-bottom: 1px solid var(--line);
      background:
        linear-gradient(135deg, rgba(157, 78, 221, 0.08), rgba(255, 236, 179, 0.55));
    }}

    .card-media img {{
      display: block;
      width: 100%;
      aspect-ratio: 16 / 9;
      object-fit: cover;
      transition: transform 180ms ease;
    }}

    .card-media:hover img {{
      transform: scale(1.02);
    }}

    .badge-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin: 10px 0 14px;
    }}

    .badge {{
      display: inline-block;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.03em;
      text-transform: uppercase;
      background: var(--panel-2);
      border: 1px solid var(--line);
      color: var(--muted);
    }}

    .badge.good {{
      color: var(--ok);
      border-color: rgba(45, 106, 79, 0.25);
      background: rgba(45, 106, 79, 0.08);
    }}

    .badge.warn {{
      color: var(--warn);
      border-color: rgba(156, 102, 68, 0.25);
      background: rgba(156, 102, 68, 0.08);
    }}

    a {{
      color: #7b2cbf;
      text-decoration: none;
      font-weight: 600;
    }}

    a:hover {{
      text-decoration: underline;
    }}

    ul {{
      margin: 10px 0 0 18px;
      padding: 0;
    }}

    .section-note {{
      color: var(--muted);
      max-width: 900px;
    }}

    .tips {{
      margin-top: 28px;
      padding: 20px;
      border-radius: 20px;
      background: rgba(255, 250, 242, 0.9);
      border: 1px solid var(--line);
      box-shadow: var(--shadow);
    }}

    .footer {{
      margin-top: 24px;
      color: var(--muted);
      font-size: 14px;
    }}

    code {{
      background: rgba(0, 0, 0, 0.05);
      padding: 2px 6px;
      border-radius: 6px;
      font-family: Consolas, "Courier New", monospace;
      font-size: 0.95em;
    }}

    @media (max-width: 640px) {{
      .wrap {{
        width: min(100% - 20px, 1100px);
        padding-top: 20px;
      }}

      .hero,
      .card,
      .tips {{
        padding: 16px;
      }}
    }}
  </style>
</head>
<body>
  <main class="wrap">
    <section class="hero">
      <h1>{page_title}</h1>
      <p>{hero_intro}</p>
      <div class="badge-row">
        <span class="badge good">MIT Only</span>
        <span class="badge">{len(matches)} Repositories</span>
        <span class="badge">GitHub</span>
        {query_badges}
      </div>
      <p class="meta">Generated on {today}. Search angles: <code>{escape(search_query_text)}</code>.</p>
    </section>

    <section>
      <h2>Featured Projects</h2>
      <p class="section-note">These projects ranked highest after de-duplication, prioritizing repositories that match multiple search angles and have stronger GitHub activity.</p>
      <div class="grid">
{featured_html}
      </div>
    </section>

    <section>
      <h2>More MIT-Licensed Matches</h2>
      <p class="section-note">The list below stays restricted to repositories whose GitHub repository metadata currently reports <code>MIT</code>. You should still confirm whether bundled art, music, fonts, or submodules carry separate licenses.</p>
      <div class="grid">
{remaining_html}
      </div>
    </section>

    <section class="tips">
      <h2>How To Use This Report</h2>
      <ul>
        <li>Open the featured repositories first. They usually combine better keyword fit with healthier stars and forks.</li>
        <li>If you want production-ready foundations, manually inspect commit recency, issue activity, release tags, and engine version compatibility.</li>
        <li>If your target is commercial use, review non-code assets separately even when the repository license is MIT.</li>
        <li>For narrow genres, rerun the report with 2 to 5 query variants instead of one broad search phrase.</li>
      </ul>
    </section>

    <p class="footer">Generated by <code>scripts/find_mit_game_repos.py</code>. This is a local static HTML report and can be opened directly in a browser.</p>
  </main>
</body>
</html>
"""


def main() -> int:
    args = parse_args()
    matches = collect_matches(args)
    if not matches:
        print("No MIT-licensed repositories matched the requested searches.", file=sys.stderr)
        return 1

    output_dir = os.path.dirname(os.path.abspath(args.output))
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    document = render_html(
        title=args.title,
        intro=args.intro,
        queries=args.query,
        matches=matches,
        featured_count=max(1, min(args.featured_count, len(matches))),
    )
    with open(args.output, "w", encoding="utf-8") as handle:
        handle.write(document)

    print(f"Wrote {len(matches)} repositories to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
