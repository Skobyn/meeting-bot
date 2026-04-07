"""
Test Harness for MeetBot Phase 0
==================================
This script:
1. Creates a LiveKit room (via the LiveKit server SDK)
2. Generates access tokens for the bot and a test participant
3. Launches the bot in the background
4. Simulates a test participant joining and sending audio
5. Prints token URLs you can open in the LiveKit Playground

Usage:
  python test_harness.py

Requirements:
  - LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET in .env or environment
  - Bot dependencies installed: pip install -r requirements.txt
"""

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path
from datetime import timedelta

from dotenv import load_dotenv

# Load .env file
load_dotenv(Path(__file__).parent / ".env")

try:
    from livekit.api import AccessToken, VideoGrants
except ImportError:
    print("ERROR: livekit package not installed. Run: pip install -r requirements.txt")
    sys.exit(1)


LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "")
LIVEKIT_API_KEY = os.environ.get("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.environ.get("LIVEKIT_API_SECRET", "")

ROOM_NAME = f"meetbot-test-{int(time.time())}"


def generate_token(identity: str, room: str, api_key: str, api_secret: str) -> str:
    """Generate a LiveKit access token for a participant."""
    token = AccessToken(api_key, api_secret)
    token.identity = identity
    token.name = identity
    token.ttl = timedelta(hours=1)
    token.add_grant(VideoGrants(
        room_join=True,
        room=room,
        can_publish=True,
        can_subscribe=True,
    ))
    return token.to_jwt()


def validate_env():
    """Check that required env vars are set."""
    missing = []
    if not LIVEKIT_URL:
        missing.append("LIVEKIT_URL")
    if not LIVEKIT_API_KEY:
        missing.append("LIVEKIT_API_KEY")
    if not LIVEKIT_API_SECRET:
        missing.append("LIVEKIT_API_SECRET")
    if missing:
        print(f"ERROR: Missing environment variables: {', '.join(missing)}")
        print("Create a .env file with these values. See README.md for setup.")
        sys.exit(1)


async def run_test():
    validate_env()

    print(f"\n{'='*60}")
    print(f"  MeetBot Phase 0 - Test Harness")
    print(f"{'='*60}")
    print(f"  Room: {ROOM_NAME}")
    print(f"  LiveKit URL: {LIVEKIT_URL}")
    print()

    # Generate tokens
    bot_token = generate_token("meetbot", ROOM_NAME, LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
    human_token = generate_token("test-human", ROOM_NAME, LIVEKIT_API_KEY, LIVEKIT_API_SECRET)

    print("✅ Tokens generated")
    print()
    print("🎙️  Join the room as a human participant:")
    print(f"   Open this URL in your browser:")
    print(f"   https://meet.livekit.io/custom?liveKitUrl={LIVEKIT_URL}&token={human_token}")
    print()
    print("🤖 Starting MeetBot...")
    print(f"   Token: {bot_token[:40]}...")
    print()

    # Set env vars for the bot process
    bot_env = {
        **os.environ,
        "LIVEKIT_URL": LIVEKIT_URL,
        "LIVEKIT_API_KEY": LIVEKIT_API_KEY,
        "LIVEKIT_API_SECRET": LIVEKIT_API_SECRET,
    }

    # Start the bot in a subprocess
    bot_proc = subprocess.Popen(
        [sys.executable, "bot.py", "dev"],
        env=bot_env,
        cwd=Path(__file__).parent,
    )

    print(f"✅ MeetBot started (PID: {bot_proc.pid})")
    print()
    print("📋 Instructions:")
    print("  1. Open the browser URL above")
    print("  2. Allow microphone access")
    print("  3. Talk to MeetBot — it will respond with ElevenLabs voice")
    print("  4. Press Ctrl+C here to stop the bot and save the transcript")
    print()
    print(f"{'='*60}")

    try:
        # Keep the harness alive
        while True:
            if bot_proc.poll() is not None:
                print(f"\n⚠️  Bot process exited with code: {bot_proc.returncode}")
                break
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑 Stopping MeetBot...")
        bot_proc.terminate()
        try:
            bot_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            bot_proc.kill()
        print("✅ Bot stopped. Check /tmp/meeting-bot-transcripts/ for transcript.")


if __name__ == "__main__":
    asyncio.run(run_test())
