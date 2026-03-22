# Podcast Pipeline — Setup Guide

## What this does
1. Scrapes a webpage for .mp3 links
2. Downloads any new ones to a temp folder (auto-deleted after)
3. Transcribes them with OpenAI Whisper
4. Summarises with Claude (Anthropic)
5. Emails you the summary via Gmail
6. Remembers what it has already processed so it never duplicates

---

## Step 1 — Install dependencies

```bash
pip install requests beautifulsoup4 openai anthropic
```

---

## Step 2 — Get your API keys

### OpenAI (Whisper)
1. Go to https://platform.openai.com/api-keys
2. Create a new key
3. Add a small credit ($5 is plenty to start)

### Anthropic (Claude / summaries)
1. Go to https://console.anthropic.com/
2. Create a new key
3. Add a small credit ($5 is plenty to start)

---

## Step 3 — Set up Gmail App Password

You need an **App Password**, not your normal Gmail password.
Google blocks direct login from scripts for security reasons.

1. Go to https://myaccount.google.com/security
2. Enable **2-Step Verification** (required)
3. Search for "App passwords" at the top of that page
4. Create one named e.g. "podcast-pipeline"
5. Copy the 16-character password (format: `xxxx xxxx xxxx xxxx`)

---

## Step 4 — Configure the script

Open `podcast_pipeline.py` and edit the CONFIG block near the top:

```python
CONFIG = {
    "target_url":        "https://the-website.com/episodes",  # ← your target page
    "openai_api_key":    "sk-...",                            # ← OpenAI key
    "anthropic_api_key": "sk-ant-...",                        # ← Anthropic key
    "gmail_sender":      "you@gmail.com",                     # ← your Gmail
    "gmail_app_password":"xxxx xxxx xxxx xxxx",               # ← App Password
    "email_recipient":   "you@gmail.com",                     # ← where to send
    ...
}
```

**Tip:** You can also set these as environment variables instead of editing the file,
which is more secure:

```bash
export TARGET_URL="https://the-website.com/episodes"
export OPENAI_API_KEY="sk-..."
export ANTHROPIC_API_KEY="sk-ant-..."
export GMAIL_SENDER="you@gmail.com"
export GMAIL_APP_PASSWORD="xxxx xxxx xxxx xxxx"
export EMAIL_RECIPIENT="you@gmail.com"
```

---

## Step 5 — Test it manually

```bash
python3 podcast_pipeline.py
```

You should see output like:
```
============================================================
Podcast pipeline — 2026-03-21 09:00
Checking: https://the-website.com/episodes
============================================================
Already processed: 0 file(s)
Found 3 MP3(s) on page — 3 new

Processing: https://the-website.com/ep42.mp3
  ↓ Downloading ep42.mp3 …
  🎙  Transcribing …
  ✍️  Summarising …
  📧  Sending email to you@gmail.com …
  ✓ Done
```

---

## Step 6 — Schedule it (daily, automatic)

On Linux (laptop or Raspberry Pi), use **cron**:

```bash
crontab -e
```

Add this line to run every day at 08:00:

```
0 8 * * * /usr/bin/python3 /path/to/podcast_pipeline.py >> /tmp/podcast_pipeline.log 2>&1
```

Replace `/path/to/podcast_pipeline.py` with the actual path, e.g.:
```
0 8 * * * /usr/bin/python3 /home/yourname/podcast_pipeline.py >> /tmp/podcast_pipeline.log 2>&1
```

To check logs later:
```bash
cat /tmp/podcast_pipeline.log
```

---

## Migrating to Raspberry Pi later

1. Copy `podcast_pipeline.py` to your Pi (e.g. via `scp` or a USB stick)
2. Run `pip install requests beautifulsoup4 openai anthropic` on the Pi
3. Set up the same cron job as above
4. Done — the script is identical, only the machine changes

The `seen_file` (tracks processed URLs) lives at `~/.podcast_pipeline_seen.json`.
If you want to carry over your history, copy that file too.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `No MP3s found` | The site may load links with JavaScript — share the URL and I can help adapt the scraper |
| Gmail auth error | Double-check App Password, make sure 2FA is on |
| Whisper file too large | Whisper API limit is 25 MB per file |
| `ModuleNotFoundError` | Run `pip install requests beautifulsoup4 openai anthropic` |

---

## Cost estimate (rough)

| Item | Rate | 1hr podcast |
|---|---|---|
| Whisper transcription | $0.006/min | ~$0.36 |
| Claude summary | ~$0.003/summary | ~$0.003 |
| **Total per episode** | | **~$0.36** |

For 4 episodes/month ≈ **$1.50/month**.
