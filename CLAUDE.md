# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Does

An on-demand Gmail management agent that:
1. Fetches emails (200 on first run; all new ones on subsequent runs)
2. Classifies each email as **Critical**, **Medium**, or **Trivial** using Claude
3. Labels Critical/Medium emails in Gmail and moves Trivial ones to Trash
4. Prints a summary with every Critical email listed explicitly

## Setup (one-time)

```bash
# Install dependencies
pip install -r requirements.txt

# Copy and fill in your Anthropic API key
cp .env.example .env

# Place your Google OAuth credentials here (see below)
# credentials.json  ← downloaded from Google Cloud Console
```

**Google credentials:**
1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a project → Enable the **Gmail API**
3. Create **OAuth 2.0 credentials** (Desktop App type)
4. Download as `credentials.json` and place it in this folder

## Running

```bash
python main.py
```

The first run opens a browser for Gmail OAuth consent and processes the 200 most recent emails. Subsequent runs only process emails newer than the last run.

## Commands

```bash
# Install deps
pip install -r requirements.txt

# Run the agent
python main.py

# Reset state (forces a re-scan from scratch on next run)
del state.json        # Windows
rm state.json         # Mac/Linux
```

## Architecture

| File | Responsibility |
|------|---------------|
| `main.py` | Orchestration — ties everything together, prints summary |
| `gmail_client.py` | Gmail API auth (OAuth), label management, fetch/label/trash |
| `classifier.py` | Calls Claude (`claude-sonnet-4-5`) in batches of 20 emails |
| `state.py` | Reads/writes `state.json` to track the last-processed timestamp |

**State tracking:** `state.json` stores `last_processed_after` as a Unix timestamp (seconds). First run sets it to `None`; after each run it's set to `newest_email_timestamp + 1`. Gmail's `after:` search operator accepts Unix timestamps.

**Classification batching:** Emails are grouped in batches of 20 and sent to Claude as a single prompt. Claude returns a JSON array `[{index, category, reason}]`. On parse failure the batch defaults to Medium.

## Key Files NOT in Git

- `.env` — Anthropic API key
- `credentials.json` — Google OAuth client secrets
- `token.json` — Generated OAuth token (auto-created on first run)
- `state.json` — Run state (delete to reset)
