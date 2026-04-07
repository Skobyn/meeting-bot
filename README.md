# MeetBot — Phase 0 (Audio Only)

An AI meeting assistant that joins a LiveKit room, listens to participants,
responds via Gemini Live + ElevenLabs TTS, and generates a transcript + summary.

```
LiveKit Room → [Audio In] → Gemini 2.0 Flash (STT + LLM) → ElevenLabs TTS → [Audio Out] → LiveKit Room
                                                                        ↓
                                                                Transcript JSON
```

## Architecture

| Layer | Technology | Phase |
|-------|-----------|-------|
| Meeting room | LiveKit Cloud (free tier) | Phase 0 ✅ |
| Speech-to-Text | Google STT (Gemini-based) via livekit-agents | Phase 0 ✅ |
| Language model | Gemini 2.0 Flash | Phase 0 ✅ |
| Text-to-Speech | ElevenLabs Turbo v2.5 | Phase 0 ✅ |
| Avatar video tile | *(not yet)* | Phase 1 |
| Real-time lip-sync | *(not yet)* | Phase 2 |

## Setup

### 1. Prerequisites

- Python 3.11+
- A [LiveKit Cloud](https://cloud.livekit.io) account (free tier works)
- Gemini API key (already configured in this workspace)
- ElevenLabs API key (already configured in this workspace)

### 2. Install dependencies

```bash
cd /home/node/.openclaw/workspace-adlan/projects/meeting-bot
pip install -r requirements.txt
```

### 3. Configure credentials

```bash
cp .env.example .env
# Edit .env with your LiveKit credentials
```

**LiveKit credentials** — get from [LiveKit Cloud Dashboard](https://cloud.livekit.io/projects):
- `LIVEKIT_URL` — e.g. `wss://your-project.livekit.cloud`
- `LIVEKIT_API_KEY` — e.g. `APIxxxxxxx`
- `LIVEKIT_API_SECRET` — the secret key

**Gemini** — already wired via `GEMINI_KEY` env var or felix credentials file.

**ElevenLabs** — already wired via `/home/node/.openclaw/workspace/.credentials/elevenlabs.json`.

### 4. Run the test harness

```bash
python test_harness.py
```

This will:
1. Generate a LiveKit room
2. Start the bot in dev mode
3. Print a browser URL to join as a human participant
4. Let you talk to the bot live

### 5. Run the bot standalone

```bash
# Dev mode (auto-reconnect, verbose logging)
python bot.py dev

# Production mode
python bot.py start
```

## APIs That Need Keys

| API | Status | Where to get |
|-----|--------|-------------|
| LiveKit Cloud | ⚠️ **Needs keys** | https://cloud.livekit.io → API Keys |
| Gemini | ✅ Pre-configured | `GEMINI_KEY` env var or felix credentials |
| ElevenLabs | ✅ Pre-configured | `/home/node/.openclaw/workspace/.credentials/elevenlabs.json` |

## Transcripts

Transcripts are saved to `/tmp/meeting-bot-transcripts/` as JSON:

```json
{
  "room": "meetbot-test-1234567890",
  "session_start": "2026-04-07T...",
  "entry_count": 12,
  "entries": [
    { "speaker": "User", "text": "Hello bot", "timestamp": "..." },
    { "speaker": "MeetBot", "text": "Hello! I'm MeetBot...", "timestamp": "..." }
  ],
  "summary": "Session had 12 turns..."
}
```

## Phase Upgrade Guide

### Phase 1: Video tile (static avatar)
- Add a `VideoTrackPublisher` in `bot.py` that streams a static PNG/looping MP4
- Marked in code with: `# A2A-PHASE1:`
- Spawn a `Notes Agent` via A2A to consume transcript in real time

### Phase 2: Real-time lip-sync avatar
- Integrate PikaStreaming API, HeyGen Live, or D-ID streaming
- Replace static video with lip-synced avatar driven by TTS audio
- Marked in code with: `# A2A-PHASE2:`

## Project Structure

```
meeting-bot/
├── bot.py              # Main bot (LiveKit agent entrypoint)
├── test_harness.py     # Test script: launches room + bot
├── requirements.txt    # Python dependencies
├── .env.example        # Env var template
└── README.md           # This file
```

## Notes

- Phase 0 is audio-only — no video tile, no avatar
- Gemini 2.0 Flash handles both STT and LLM in the `livekit-agents` pipeline
- ElevenLabs Turbo v2.5 is used for low-latency TTS (~75ms)
- The bot uses Silero VAD for voice activity detection
- Transcripts are saved locally; Phase 1 should push to GCS or Firestore
