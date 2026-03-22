#!/usr/bin/env python3
"""
MP3 → Whisper → Claude → Gmail pipeline
Checks a webpage for new MP3 links, transcribes and summarises them, emails the result.

Setup:
  pip install requests beautifulsoup4 openai anthropic

Configuration: edit the CONFIG block below, or set environment variables.
"""

import os
import json
import hashlib
import smtplib
import tempfile
import requests
from pathlib import Path
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from bs4 import BeautifulSoup
import openai
import anthropic

# ─────────────────────────────────────────────
#  CONFIG  — edit these or set as env variables
# ─────────────────────────────────────────────
CONFIG = {
    # The webpage that lists the MP3 files
    "target_url": os.getenv("TARGET_URL", "https://example.com/episodes"),

    # OpenAI API key (get one at platform.openai.com)
    "openai_api_key": os.getenv("OPENAI_API_KEY", "YOUR_OPENAI_API_KEY"),

    # Anthropic API key (get one at console.anthropic.com)
    "anthropic_api_key": os.getenv("ANTHROPIC_API_KEY", "YOUR_ANTHROPIC_API_KEY"),

    # Gmail address you send FROM (must be the app-password account)
    "gmail_sender": os.getenv("GMAIL_SENDER", "you@gmail.com"),

    # Gmail App Password (NOT your normal password — see SETUP.md)
    "gmail_app_password": os.getenv("GMAIL_APP_PASSWORD", "xxxx xxxx xxxx xxxx"),

    # Address to deliver summaries to
    "email_recipient": os.getenv("EMAIL_RECIPIENT", "you@gmail.com"),

    # File that tracks which MP3s have already been processed
    "seen_file": os.getenv("SEEN_FILE", str(Path.home() / ".podcast_pipeline_seen.json")),

    # Whisper model — "whisper-1" is the only hosted option right now
    "whisper_model": "whisper-1",

    # Claude model for summarisation
    "claude_model": "claude-sonnet-4-20250514",

    # How long (words) you want the summary to be
    "summary_length": "150–200 words",
}
# ─────────────────────────────────────────────


def load_seen(path: str) -> set:
    """Load the set of already-processed MP3 URLs from disk."""
    try:
        with open(path) as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(path: str, seen: set):
    """Persist the seen-URLs set to disk."""
    with open(path, "w") as f:
        json.dump(list(seen), f, indent=2)


def find_mp3_links(url: str) -> list[str]:
    """Scrape a webpage and return all .mp3 hrefs as absolute URLs."""
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    links = []
    for tag in soup.find_all("a", href=True):
        href = tag["href"]
        if href.lower().endswith(".mp3"):
            # Make relative URLs absolute
            if href.startswith("http"):
                links.append(href)
            else:
                from urllib.parse import urljoin
                links.append(urljoin(url, href))
    return links


def download_mp3(url: str, dest_dir: str) -> str:
    """Download an MP3 to a temp directory and return the local path."""
    filename = url.split("/")[-1].split("?")[0] or "audio.mp3"
    dest = os.path.join(dest_dir, filename)
    print(f"  ↓ Downloading {filename} …")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)
    return dest


def transcribe(mp3_path: str, api_key: str, model: str) -> str:
    """Send an MP3 to Whisper and return the transcript text."""
    print(f"  🎙  Transcribing …")
    client = openai.OpenAI(api_key=api_key)
    with open(mp3_path, "rb") as audio_file:
        result = client.audio.transcriptions.create(
            model=model,
            file=audio_file,
            response_format="text",
        )
    return result  # already a plain string with response_format="text"


def summarise(transcript: str, source_url: str, api_key: str, model: str, length: str) -> str:
    """Ask Claude to summarise the transcript."""
    print(f"  ✍️  Summarising …")
    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model=model,
        max_tokens=1024,
        messages=[
            {
                "role": "user",
                "content": (
                    f"Below is a transcript from an audio file ({source_url}).\n\n"
                    f"Please write a clear, informative summary of {length}. "
                    "Focus on the key points, conclusions, and anything actionable. "
                    "Write in plain prose — no bullet points.\n\n"
                    f"TRANSCRIPT:\n{transcript}"
                ),
            }
        ],
    )
    return message.content[0].text


def send_email(sender: str, app_password: str, recipient: str, subject: str, body: str):
    """Send a plain-text email via Gmail SMTP."""
    print(f"  📧  Sending email to {recipient} …")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(sender, app_password)
        server.sendmail(sender, recipient, msg.as_string())


def process_url(mp3_url: str, cfg: dict) -> bool:
    """Full pipeline for a single MP3. Returns True on success."""
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            mp3_path = download_mp3(mp3_url, tmpdir)
            transcript = transcribe(mp3_path, cfg["openai_api_key"], cfg["whisper_model"])
            summary = summarise(
                transcript, mp3_url,
                cfg["anthropic_api_key"], cfg["claude_model"], cfg["summary_length"]
            )

            filename = mp3_url.split("/")[-1].split("?")[0]
            date_str = datetime.now().strftime("%Y-%m-%d")
            subject = f"[Podcast Summary] {filename} — {date_str}"
            body = (
                f"Source: {mp3_url}\n"
                f"Processed: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
                f"\n{'─'*60}\n\n"
                f"{summary}\n"
            )

            send_email(
                cfg["gmail_sender"], cfg["gmail_app_password"],
                cfg["email_recipient"], subject, body
            )
            return True

        except Exception as e:
            print(f"  ✗ Error processing {mp3_url}: {e}")
            return False


def main():
    cfg = CONFIG
    print(f"\n{'='*60}")
    print(f"Podcast pipeline — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"Checking: {cfg['target_url']}")
    print(f"{'='*60}")

    seen = load_seen(cfg["seen_file"])
    print(f"Already processed: {len(seen)} file(s)")

    try:
        all_links = find_mp3_links(cfg["target_url"])
    except Exception as e:
        print(f"✗ Could not fetch page: {e}")
        return

    new_links = [l for l in all_links if l not in seen]
    print(f"Found {len(all_links)} MP3(s) on page — {len(new_links)} new\n")

    if not new_links:
        print("Nothing to do.")
        return

    for url in new_links:
        print(f"Processing: {url}")
        success = process_url(url, cfg)
        if success:
            seen.add(url)
            save_seen(cfg["seen_file"], seen)   # save after each success
            print(f"  ✓ Done\n")


if __name__ == "__main__":
    main()
