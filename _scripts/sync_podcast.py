"""Add public Xiaoyuzhou episodes to the Jekyll archive."""

import argparse
from datetime import datetime
import html
import json
from pathlib import Path
import re
from urllib.request import urlopen
from zoneinfo import ZoneInfo


SITE = Path(__file__).resolve().parents[1]
PODCAST_ID = "67a141b57c5fb280f5b5403d"
SOURCE = f"https://www.xiaoyuzhoufm.com/podcast/{PODCAST_ID}"
EPISODE_URL = "https://www.xiaoyuzhoufm.com/episode/"
# Vol.31 is the last manually published episode before this sync was introduced.
FIRST_SYNC_AFTER = datetime.fromisoformat("2026-10-02T03:00:00+00:00")
POST_TIMEZONE = ZoneInfo("Asia/Shanghai")


def fetch_page():
    with urlopen(SOURCE, timeout=30) as response:
        return response.read(5_000_000).decode("utf-8")


def read_episodes(page):
    data = re.search(
        r'<script\b[^>]*\bid="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.DOTALL
    )
    if not data:
        raise ValueError("The public programme page no longer contains episode data.")
    programme = json.loads(data[1])["props"]["pageProps"]["podcast"]
    if programme["pid"] != PODCAST_ID or not programme["episodes"]:
        raise ValueError("The public page returned no episodes for the expected programme.")
    return programme["episodes"]


def normalize_title(title):
    """Use a numeric prefix and preserve the series and language labels."""
    numbered = re.match(
        r"^((?:[（(]EN[)）]\s*)?(?:(?:【[^】]+】|豆腐(?:两岸|国际|國際|问答))\s*)?)"
        r"(?:vol(?:ume)?\.?\s*([0-9]+)\.?(?![0-9])|([0-9]+)\.(?![0-9]))\s*",
        title,
        re.IGNORECASE,
    )
    if not numbered:
        return title
    prefix, volume, number = numbered.groups()
    return f"{prefix}{int(volume or number)}. {title[numbered.end():]}"


def render_post(episode, published):
    title = json.dumps(normalize_title(" ".join(episode["title"].split())), ensure_ascii=False)
    notes = episode.get("description") or ""
    # The source supplies plain text. Escape both HTML and Liquid syntax.
    notes = html.escape(notes).replace("{", "&#123;").replace("}", "&#125;")
    paragraphs = [
        "<p>" + paragraph.replace("\n", "<br>\n") + "</p>"
        for paragraph in re.split(r"\n\s*\n", notes.strip())
        if paragraph
    ]
    content = "\n\n".join(paragraphs)
    return (
        f"---\nlayout: post\ntitle: {title}\n"
        f"date: {published:%Y-%m-%d %H:%M:%S %z}\n"
        "header-img: img/post-bg-default.jpg\ncatalog: true\ntags:\n"
        "    - podcast\n---\n\n"
        f"## 简介\n\n{content}\n\n"
        f"## 收听\n\n[在小宇宙收听]({EPISODE_URL}{episode['eid']})\n"
    )


def sync(episodes, posts):
    existing = set()
    for path in posts.glob("*.md"):
        existing.update(re.findall(
            r"xiaoyuzhoufm\.com/episode/([0-9a-f]{24})", path.read_text(encoding="utf-8")
        ))

    # The public page shows a rolling window. Stop if it no longer overlaps
    # the archive, so a missed batch does not silently leave a gap.
    if not existing.intersection(episode["eid"] for episode in episodes):
        raise ValueError("No overlap with archived episodes. Check for a gap before resuming.")

    additions = {}
    for episode in episodes:
        episode_id = episode["eid"]
        published = datetime.fromisoformat(episode["pubDate"])
        if (
            episode_id in existing
            or published <= FIRST_SYNC_AFTER
            or episode.get("isPrivateMedia")
            or episode.get("payType") != "FREE"
        ):
            continue
        if not re.fullmatch(r"[0-9a-f]{24}", episode_id) or not episode["title"].strip():
            raise ValueError("The public page returned an episode with invalid metadata.")
        published = published.astimezone(POST_TIMEZONE)
        path = posts / f"{published:%Y-%m-%d}-podcast-{episode_id}.md"
        if not path.exists():
            additions[path] = render_post(episode, published)

    for path, content in sorted(additions.items()):
        with path.open("x", encoding="utf-8") as file:
            file.write(content)
        print(f"Added {path.name}")
    print(f"Added {len(additions)} episode(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-file", type=Path, help="Read a saved public programme page.")
    args = parser.parse_args()
    page = args.source_file.read_text(encoding="utf-8") if args.source_file else fetch_page()
    sync(read_episodes(page), SITE / "_posts")
