"""Generate a public-data SVG dashboard for the GitHub profile (stdlib only)."""
import json
import os
import re
from collections import Counter
from datetime import date, timedelta
from html import escape
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

USER = os.environ["GITHUB_REPOSITORY_OWNER"]
TOKEN = os.environ["GH_TOKEN"]
API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
GRAPHQL = os.environ.get("GITHUB_GRAPHQL_URL", "https://api.github.com/graphql")


def request(url, payload=None):
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "HPS03-profile-dashboard",
    }
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    with urlopen(Request(url, data=body, headers=headers), timeout=40) as res:
        return json.load(res)


query = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""
result = request(GRAPHQL, {"query": query, "variables": {"login": USER}})
if result.get("errors") or not result.get("data", {}).get("user"):
    raise RuntimeError("GitHub could not return the public contribution calendar")
calendar = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
days = sorted(
    (date.fromisoformat(day["date"]), day["contributionCount"])
    for week in calendar["weeks"] for day in week["contributionDays"]
)
today = date.today()
days = [(d, n) for d, n in days if d <= today]
longest = run = 0
last = None
for day, count in days:
    run = (run + 1 if last == day - timedelta(days=1) else 1) if count else 0
    longest = max(longest, run)
    last = day
recent = days[:]
if recent and recent[-1] == (today, 0):
    recent.pop()
current = 0
expected = recent[-1][0] if recent else today
for day, count in reversed(recent):
    if day != expected or count == 0:
        break
    current += 1
    expected -= timedelta(days=1)

repos = []
page = 1
while True:
    batch = request(f"{API}/users/{quote(USER)}/repos?type=owner&per_page=100&page={page}")
    repos.extend(r for r in batch if not r.get("private", False))
    if len(batch) < 100:
        break
    page += 1

languages = Counter()
for repo in repos:
    if repo.get("fork") or repo["name"].lower() == USER.lower():
        continue
    languages.update(request(f"{API}/repos/{quote(USER)}/{quote(repo['name'])}/languages"))
total_bytes = sum(languages.values())
stars = sum(r.get("stargazers_count", 0) for r in repos)

parts = [
    '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="290" viewBox="0 0 960 290" role="img" aria-labelledby="title desc">',
    '<title id="title">GitHub public activity and languages</title>',
    '<desc id="desc">Public GitHub repositories, stars, contribution totals and streaks over the calendar window, with language proportions by code bytes.</desc>',
    '<rect x="1" y="1" width="958" height="288" rx="17" fill="#0b1220" stroke="#334155"/>',
    '<path d="M482 18V256" stroke="#334155"/>',
    '<g font-family="Segoe UI, Arial, sans-serif">',
    '<text x="28" y="40" font-size="21" font-weight="700" fill="#67e8f9">GitHub activity</text>',
    '<text x="506" y="40" font-size="21" font-weight="700" fill="#67e8f9">Repository languages</text>',
]


def metric(x, y, label, value):
    parts.extend([
        f'<rect x="{x}" y="{y}" width="140" height="76" rx="9" fill="#132238" stroke="#243b53"/>',
        f'<text x="{x+13}" y="{y+24}" font-size="12" fill="#cbd5e1">{escape(label)}</text>',
        f'<text x="{x+13}" y="{y+56}" font-size="26" font-weight="700" fill="#f1f5f9">{escape(str(value))}</text>',
    ])


metric(28, 58, "Contributions", f"{calendar['totalContributions']:,}")
metric(180, 58, "Public repos", len(repos))
metric(332, 58, "Stars earned", stars)
metric(28, 145, "Current streak", f"{current} days")
metric(180, 145, "Longest streak", f"{longest} days")
metric(332, 145, "Days active", sum(n > 0 for _, n in days))
parts.append('<text x="28" y="249" font-size="12" fill="#94a3b8">Contributions &amp; streaks: past year · Repositories &amp; stars: public</text>')

palette = ["#22d3ee", "#60a5fa", "#818cf8", "#34d399", "#fbbf24", "#94a3b8"]
top = languages.most_common(5)
remaining = total_bytes - sum(n for _, n in top)
if remaining:
    top.append(("Other", remaining))
if total_bytes:
    x = 506.0
    for i, (name, count) in enumerate(top):
        width = 422 * count / total_bytes
        parts.append(f'<rect x="{x:.2f}" y="58" width="{width:.2f}" height="12" fill="{palette[i]}"/>')
        x += width
    for i, (name, count) in enumerate(top):
        y = 96 + i * 26
        share = 100 * count / total_bytes
        parts.extend([
            f'<circle cx="512" cy="{y-5}" r="5" fill="{palette[i]}"/>',
            f'<text x="524" y="{y}" font-size="15" fill="#e2e8f0">{escape(name)}</text>',
            f'<text x="928" y="{y}" font-size="15" fill="#e2e8f0" text-anchor="end">{share:.1f}%</text>',
        ])
else:
    parts.append('<text x="506" y="104" font-size="15" fill="#cbd5e1">No language data available.</text>')

parts.append('<text x="506" y="249" font-size="12" fill="#94a3b8">Code bytes in owned, non-fork public repositories; excludes profile repo.</text>')
parts.append(f'<text x="28" y="275" font-size="11" fill="#94a3b8">Refreshed {today.isoformat()} UTC · GitHub API</text>')
parts.append('</g></svg>')
Path("assets").mkdir(exist_ok=True)
Path("assets/github-dashboard.svg").write_text("\n".join(parts), encoding="utf-8")
