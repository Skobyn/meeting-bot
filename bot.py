"""
Meeting Bot - Phase 0 (Audio Only)
====================================
Architecture:
  LiveKit Room → [Audio In] → Gemini Live API → [Text] → ElevenLabs TTS → [Audio Out] → LiveKit Room
                                                                    ↓
                                                            Transcript + Summary

Phase 1 upgrade points are marked with: # A2A-PHASE1: <description>
Phase 2 upgrade points are marked with: # A2A-PHASE2: <description>

ADK Pattern: This bot follows an ADK-style agent loop:
  1. Perceive (receive audio from LiveKit)
  2. Reason  (Gemini Live processes speech + generates response)
  3. Act     (ElevenLabs TTS → audio back to LiveKit)
  4. Reflect (transcript + summary at end)
"""

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

# LiveKit Agents SDK
from livekit import agents, rtc
from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions, cli
from livekit.agents.voice import VoicePipelineAgent
from livekit.agents import metrics
from livekit.plugins import elevenlabs, google, silero

# ─── Configuration ──────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("meeting-bot")

CREDENTIALS_DIR = Path(os.environ.get(
    "CREDENTIALS_DIR",
    str(Path.home() / ".openclaw/workspace/.credentials")
))

def load_elevenlabs_creds() -> dict:
    """Load ElevenLabs credentials from the shared credentials store."""
    creds_path = CREDENTIALS_DIR / "elevenlabs.json"
    if creds_path.exists():
        with open(creds_path) as f:
            return json.load(f)
    # Fallback to environment variables
    return {
        "api_key": os.environ.get("ELEVENLABS_API_KEY", ""),
        "voices": {"default": os.environ.get("ELEVENLABS_VOICE_ID", "")},
        "model": os.environ.get("ELEVENLABS_MODEL", "eleven_turbo_v2_5"),
    }

def load_gemini_creds() -> str:
    """Return the Gemini API key."""
    # Try env first (set by test harness or CI)
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_KEY")
    if key:
        return key
    # Try shared felix credentials
    gemini_key_path = Path.home() / ".openclaw/workspace/felix/.credentials/gemini-api-key.txt"
    if gemini_key_path.exists():
        return gemini_key_path.read_text().strip()
    raise RuntimeError("No Gemini API key found. Set GEMINI_API_KEY or provide gemini-api-key.txt")


# ─── Transcript Store ────────────────────────────────────────────────────────

@dataclass
class TranscriptEntry:
    speaker: str
    text: str
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "speaker": self.speaker,
            "text": self.text,
            "timestamp": datetime.fromtimestamp(self.timestamp).isoformat(),
        }


class TranscriptStore:
    """Thread-safe transcript accumulator.
    
    A2A-PHASE1: Replace with a shared A2A memory store so multiple agents
    (e.g., a Notes Agent) can consume the transcript in real time.
    """

    def __init__(self):
        self._entries: list[TranscriptEntry] = []
        self._lock = asyncio.Lock()

    async def add(self, speaker: str, text: str):
        async with self._lock:
            entry = TranscriptEntry(speaker=speaker, text=text)
            self._entries.append(entry)
            logger.info(f"[TRANSCRIPT] {speaker}: {text}")

    async def get_all(self) -> list[TranscriptEntry]:
        async with self._lock:
            return list(self._entries)

    async def to_json(self) -> str:
        entries = await self.get_all()
        return json.dumps([e.to_dict() for e in entries], indent=2)


# ─── Bot System Prompt ────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a helpful AI meeting assistant called MeetBot.
Your role is to:
- Listen to the conversation and respond helpfully when addressed
- Answer questions accurately and concisely
- Keep responses brief (1-3 sentences) to avoid dominating the conversation
- If asked to summarize, provide a clear bullet-point summary

You are in Phase 0 (audio only). In future phases you will have a video avatar.
Be friendly, professional, and concise.
"""


# ─── Main Bot Entry Point ─────────────────────────────────────────────────────

async def entrypoint(ctx: JobContext):
    """
    Main agent entrypoint. Called by LiveKit when a job is dispatched.
    
    ADK Pattern:
      - ctx = the "environment" the agent operates in
      - We initialize tools (STT, LLM, TTS) and wire them into a pipeline
    """
    logger.info(f"Starting MeetBot in room: {ctx.room.name}")

    # Load credentials
    el_creds = load_elevenlabs_creds()
    gemini_api_key = load_gemini_creds()

    # Wire Gemini API key
    os.environ["GOOGLE_API_KEY"] = gemini_api_key

    # Shared transcript store
    transcript = TranscriptStore()

    # ── Build the Voice Pipeline ──────────────────────────────────────────
    # STT: Google (Gemini-based) speech recognition
    # LLM: Gemini 1.5 Flash for fast responses
    # TTS: ElevenLabs streaming TTS
    #
    # A2A-PHASE1: Swap in a custom Gemini Live streaming STT plugin here
    # A2A-PHASE2: Add avatar video track publisher between TTS and output

    # Voice ID selection: prefer 'interviewer' voice, fallback to first available
    voices = el_creds.get("voices", {})
    voice_id = voices.get("interviewer") or voices.get("coach") or next(iter(voices.values()), "")
    el_model = el_creds.get("model", "eleven_turbo_v2_5")

    agent = VoicePipelineAgent(
        vad=silero.VAD.load(),
        stt=google.STT(model="gemini-2.0-flash-001", spoken_punctuation=False),
        llm=google.LLM(model="gemini-2.0-flash-001"),
        tts=elevenlabs.TTS(
            api_key=el_creds["api_key"],
            voice_id=voice_id,
            model=el_model,
            streaming_latency=3,  # optimize for low latency
        ),
        chat_ctx=agents.llm.ChatContext().append(
            role="system",
            text=SYSTEM_PROMPT,
        ),
    )

    # ── Transcript hooks ──────────────────────────────────────────────────
    @agent.on("user_speech_committed")
    def on_user_speech(msg: agents.llm.ChatMessage):
        asyncio.ensure_future(transcript.add("User", str(msg.content)))

    @agent.on("agent_speech_committed")
    def on_agent_speech(msg: agents.llm.ChatMessage):
        asyncio.ensure_future(transcript.add("MeetBot", str(msg.content)))

    # ── Connect and start ─────────────────────────────────────────────────
    await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)

    # Greet the room
    agent.start(ctx.room)
    await agent.say(
        "Hello! I'm MeetBot, your AI meeting assistant. I'm listening. Ask me anything.",
        allow_interruptions=True,
    )

    # ── Wait for room to close ────────────────────────────────────────────
    # A2A-PHASE1: Add a signal handler here so a Notes Agent can be spawned
    # with the full transcript via A2A when the room closes.
    try:
        await ctx.room.wait_for_disconnection()
    finally:
        await _save_transcript(ctx.room.name, transcript)


async def _save_transcript(room_name: str, transcript: TranscriptStore):
    """Save the transcript and generate a summary at the end of the session."""
    output_dir = Path(os.environ.get("TRANSCRIPT_DIR", "/tmp/meeting-bot-transcripts"))
    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_room = "".join(c if c.isalnum() else "-" for c in room_name)
    transcript_path = output_dir / f"{safe_room}-{ts}-transcript.json"

    entries = await transcript.get_all()
    payload = {
        "room": room_name,
        "session_start": ts,
        "entry_count": len(entries),
        "entries": [e.to_dict() for e in entries],
        "summary": _generate_local_summary(entries),
    }

    with open(transcript_path, "w") as f:
        json.dump(payload, f, indent=2)

    logger.info(f"Transcript saved to: {transcript_path}")
    logger.info(f"Summary: {payload['summary']}")

    # A2A-PHASE1: Post transcript to a Notes Agent via A2A message bus here
    # e.g., await a2a_client.publish("notes-agent", payload)


def _generate_local_summary(entries: list[TranscriptEntry]) -> str:
    """
    Lightweight local summary without an extra API call.
    
    A2A-PHASE1: Replace with a Gemini API call for intelligent summarization,
    or hand off to a dedicated Summary Agent via A2A.
    """
    if not entries:
        return "No conversation recorded."

    speakers = set(e.speaker for e in entries)
    total_turns = len(entries)
    user_turns = sum(1 for e in entries if e.speaker == "User")
    bot_turns = sum(1 for e in entries if e.speaker == "MeetBot")

    # Collect all text for a naive topic extraction
    full_text = " ".join(e.text for e in entries)
    word_count = len(full_text.split())

    return (
        f"Session had {total_turns} turns ({user_turns} user, {bot_turns} bot). "
        f"Participants: {', '.join(speakers)}. "
        f"~{word_count} words exchanged. "
        f"First message: \"{entries[0].text[:80]}...\""
        if entries else "No messages."
    )


# ─── Worker Bootstrap ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    # LiveKit Agent CLI: handles connection, job dispatch, graceful shutdown
    # Run with: python bot.py start
    # Or:       python bot.py dev  (local dev mode, auto-reconnect)
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            # A2A-PHASE1: Add worker metadata here for agent registry
            # e.g., agent_name="meeting-bot-v0", capabilities=["audio"]
        )
    )
