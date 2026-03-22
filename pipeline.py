#!/usr/bin/env python3
"""
Podcast pipeline — transcribe + summarise + email
Picks up downloaded episodes from the episodes/ folder,
sends each through Whisper → Claude → Gmail, then deletes the mp3.

Usage:
  python3 pipeline.py          # process all episodes in episodes/
  python3 pipeline.py --keep   # don't delete mp3s after processing

Setup:
  pip install openai anthropic python-dotenv
  Copy .env.example to .env and fill in your keys.
"""

import os
import argparse
import smtplib
from pathlib import Path
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import openai
import anthropic
from dotenv import load_dotenv

# ── Load secrets from .env ────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
GMAIL_SENDER = os.getenv("GMAIL_SENDER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
EMAIL_RECIPIENTS = [
    r.strip() for r in os.getenv("EMAIL_RECIPIENT", "").split(",") if r.strip()
]

EPISODES_DIR = BASE_DIR / "episodes"
WHISPER_MODEL = "whisper-1"
CLAUDE_MODEL = "claude-sonnet-4-20250514"
SUMMARY_LENGTH = "300-400 words"
# ─────────────────────────────────────────────────────────────────────────────


def check_config():
    """Warn early if any required env variables are missing."""
    missing = [
        k
        for k in [
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "GMAIL_SENDER",
            "GMAIL_APP_PASSWORD",
            "EMAIL_RECIPIENT",
        ]
        if not os.getenv(k)
    ]
    if missing:
        print("✗ Missing environment variables:")
        for k in missing:
            print(f"    {k}")
        print("\n  Add them to your .env file — see .env.example")
        raise SystemExit(1)


def find_episodes(episodes_dir: Path) -> list[Path]:
    """Return all .mp3 files under episodes/, sorted by modification time."""
    return sorted(episodes_dir.rglob("*.mp3"), key=lambda p: p.stat().st_mtime)


def compress_audio(mp3_path: Path) -> Path:
    """Compress audio to mono 64k mp3 using ffmpeg to stay under Whisper's 25MB limit."""
    import subprocess, tempfile  # noqa: E401

    fd, tmp_path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)
    tmp = Path(tmp_path)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(mp3_path), "-ac", "1", "-b:a", "32k", str(tmp)],
        check=True,
        capture_output=True,
    )
    return tmp


def transcribe(mp3_path: Path) -> str:
    """Send mp3 to OpenAI Whisper and return the transcript."""
    print("  🎙  Transcribing …")
    client = openai.OpenAI(api_key=OPENAI_API_KEY)

    size_mb = mp3_path.stat().st_size / 1_000_000
    compressed = None
    if size_mb > 24:
        print(f"  ⚙️  File is {size_mb:.1f} MB — compressing before upload …")
        compressed = compress_audio(mp3_path)
        print(f"  ⚙️  Compressed to {compressed.stat().st_size / 1_000_000:.1f} MB")
        upload_path = compressed
    else:
        upload_path = mp3_path

    try:
        with open(upload_path, "rb") as f:
            result = client.audio.transcriptions.create(
                model=WHISPER_MODEL,
                file=f,
                response_format="text",
            )
    finally:
        if compressed and compressed.exists():
            compressed.unlink()  # clean up temp file

    return result


def summarise(transcript: str, show: str, episode: str) -> str:
    """Ask Claude to summarise the transcript."""
    print("  ✍️  Summarising …")
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    message = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        messages=[
            {
                "role": "user",
                "content": (
                    f"This is a transcript from the investment podcast '{show}', "
                    f"episode: '{episode}'.\n\n"
                    f"Write a summary of {SUMMARY_LENGTH} aimed at an investor looking "
                    f"for ideas and inspiration. Structure it as follows:\n\n"
                    f"1. OVERVIEW — What the episode is about in 2-3 sentences.\n\n"
                    f"2. COMPANIES & ASSETS DISCUSSED — For each company or asset mentioned, "
                    f"briefly note what was said, and list any pros and cons brought up.\n\n"
                    f"3. KEY TAKEAWAYS — The most important investment insights or conclusions.\n\n"
                    f"Write in plain prose under each heading — no nested bullet points. "
                    f"IMPORTANT: Write the entire summary in the same language as the transcript.\n\n"
                    f"TRANSCRIPT:\n{transcript}"
                ),
            }
        ],
    )
    return message.content[0].text


def send_email(show: str, episode: str, summary: str):
    """Send the summary via Gmail."""
    print("  📧  Sending email …")
    subject = f"[{show}] {episode}"
    body = f"Show:    {show}\nEpisode: {episode}\n\n{'─' * 60}\n\n{summary}\n"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = GMAIL_SENDER
    msg["To"] = ", ".join(EMAIL_RECIPIENTS)
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(GMAIL_SENDER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_SENDER, EMAIL_RECIPIENTS, msg.as_string())


def main():
    parser = argparse.ArgumentParser(
        description="Transcribe, summarise, and email podcast episodes"
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="Keep mp3 files after processing (default: delete them)",
    )
    args = parser.parse_args()

    check_config()

    episodes = find_episodes(EPISODES_DIR)
    if not episodes:
        print("No episodes found in episodes/ — run download_episodes.py first.")
        return

    print(f"Found {len(episodes)} episode(s) to process.\n")

    for mp3 in episodes:
        # Folder name = show name  (episodes/Market Makers/ep.mp3)
        show = mp3.parent.name
        episode = mp3.stem  # filename without .mp3

        print(f"{'─' * 60}")
        print(f"  Show:    {show}")
        print(f"  Episode: {episode}")

        try:
            transcript = transcribe(mp3)
            summary = summarise(transcript, show, episode)
            send_email(show, episode, summary)

            if not args.keep:
                mp3.unlink()
                print(f"  🗑   Deleted {mp3.name}")

            print("  ✓ Done\n")

        except Exception as e:
            print(f"  ✗ Failed: {e}\n")

    print("Pipeline complete.")


if __name__ == "__main__":
    main()
