#!/usr/bin/env python3
"""
Podcast downloader — supports multiple shows via RSS feeds.

Usage:
  python3 download_episodes.py               # download all new episodes from all shows
  python3 download_episodes.py --limit 1     # download only the latest new episode per show
  python3 download_episodes.py --list        # list available episodes, don't download
  python3 download_episodes.py --reset       # clear seen-list (re-download everything)

Dependencies:
  pip install requests
"""

import json
import argparse
import requests
import xml.etree.ElementTree as ET
from pathlib import Path

# ── CONFIG — add your podcasts here ──────────────────────────────────────────
PODCASTS = [
    {
        "name": "Market Makers",
        "rss": "https://feeds.acast.com/public/shows/marketmakers",
    },
    {
        "name": "Sparpodden",
        "rss": "https://anchor.fm/s/ffb8ee44/podcast/rss",
    },
]

BASE_DIR = Path(__file__).parent  # folder the script lives in
DOWNLOAD_DIR = BASE_DIR / "episodes"  # ignored by .gitignore
SEEN_FILE = BASE_DIR / ".seen.json"  # dot-file, also ignored
# ─────────────────────────────────────────────────────────────────────────────

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "audio/webm,audio/ogg,audio/wav,audio/*;q=0.9,*/*;q=0.5",
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
    # "Referer": "https://open.acast.com/",
}


def load_seen(path: Path) -> set:
    try:
        return set(json.loads(path.read_text()))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(path: Path, seen: set):
    path.write_text(json.dumps(list(seen), indent=2))


def fetch_episodes(rss_url: str) -> list[dict]:
    """Parse an RSS feed and return episodes as a list of dicts."""
    resp = requests.get(rss_url, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    root = ET.fromstring(resp.content)
    channel = root.find("channel")
    episodes = []

    for item in channel.findall("item"):
        enclosure = item.find("enclosure")
        if enclosure is None:
            continue
        mp3_url = enclosure.get("url", "")
        if not mp3_url:
            continue

        title = item.findtext("title", "Unknown").strip()
        pub_date = item.findtext("pubDate", "").strip()
        guid = item.findtext("guid", mp3_url).strip()

        episodes.append(
            {
                "title": title,
                "pub_date": pub_date,
                "url": mp3_url,
                "guid": guid,
            }
        )

    return episodes


def safe_filename(title: str) -> str:
    keep = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_#.")
    name = "".join("_" if c == " " else c if c in keep else "" for c in title)
    return name[:80].strip() + ".mp3"


def download_episode(episode: dict, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = safe_filename(episode["title"])
    dest = dest_dir / filename

    if dest.exists():
        print(f"  ↳ Already on disk: {filename}")
        return dest

    print(f"  ↓ Downloading: {filename}")
    with requests.get(episode["url"], headers=HEADERS, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        downloaded = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                f.write(chunk)
                downloaded += len(chunk)
                if total:
                    pct = downloaded / total * 100
                    print(
                        f"\r    {pct:.1f}%  ({downloaded / 1_000_000:.1f} MB)",
                        end="",
                        flush=True,
                    )
    print()
    return dest


def main():
    parser = argparse.ArgumentParser(
        description="Download podcast episodes from RSS feeds"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1,
        help="Max new episodes to download per show (default: all)",
    )
    parser.add_argument(
        "--list", action="store_true", help="List episodes without downloading"
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear seen-list so all episodes are treated as new",
    )
    args = parser.parse_args()

    if args.reset:
        SEEN_FILE.unlink(missing_ok=True)
        print("Seen-list cleared.\n")

    seen = load_seen(SEEN_FILE)

    for podcast in PODCASTS:
        name = podcast["name"]
        rss = podcast["rss"]
        print(f"\n{'─' * 60}")
        print(f"  {name}")
        print(f"{'─' * 60}")

        try:
            episodes = fetch_episodes(rss)
        except Exception as e:
            print(f"  ✗ Could not fetch feed: {e}")
            continue

        print(f"  {len(episodes)} episode(s) in feed")

        if args.list:
            print(f"\n  {'#':<4} {'Date':<28} Title")
            print(f"  {'─' * 70}")
            for i, ep in enumerate(episodes, 1):
                marker = "✓" if ep["guid"] in seen else " "
                print(f"  {i:<4} {ep['pub_date'][:22]:<28} [{marker}] {ep['title']}")
            continue

        new_eps = [ep for ep in episodes if ep["guid"] not in seen]
        if args.limit:
            new_eps = new_eps[: args.limit]

        if not new_eps:
            print("  Nothing new to download.")
            continue

        # Each show gets its own subfolder:
        show_dir = DOWNLOAD_DIR / name
        print(f"  {len(new_eps)} new episode(s) → {show_dir}\n")

        for ep in new_eps:
            print(f"  Episode: {ep['title']}")
            print(f"  Date:    {ep['pub_date']}")
            try:
                path = download_episode(ep, show_dir)
                seen.add(ep["guid"])
                save_seen(SEEN_FILE, seen)
                size_mb = path.stat().st_size / 1_000_000
                print(f"  ✓ Saved ({size_mb:.1f} MB)\n")
            except Exception as e:
                print(f"  ✗ Failed: {e}\n")

    print("\nDone.")


if __name__ == "__main__":
    main()
