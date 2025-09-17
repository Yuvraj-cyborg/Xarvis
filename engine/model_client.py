import sys
import json
import os
import re
import subprocess
from pathlib import Path
from dotenv import load_dotenv
from tts import synthesize_voice
from google import generativeai as genai

# Configure Gemini
load_dotenv()  # current working directory
# Also try engine dir and repo root to be robust regardless of where the process starts
_here = Path(__file__).resolve().parent
load_dotenv(_here / ".env")
load_dotenv(_here.parent / ".env")
# Load API key from envs and sanitize common accidental characters
_api_key = (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip().rstrip("%")
genai.configure(api_key=_api_key)

MODEL_NAME = "gemini-2.5-flash"
GENERATION_CONFIG = {"response_mime_type": "application/json"}

SYSTEM_PROMPT = """
You are Xarvis, a macOS AI voice assistant.

Always return ONLY a JSON object with the following schema:
{
  "response_text": string,
  "intent": string,
  "arguments": object,
  "command": string
}

Rules:
- For opening apps: use intent "open_app".
- For sending emails: use intent "send_email".
- For everything else: give a descriptive response.
- The "command" field should be a valid macOS shell command.

Examples:

User: "Open Spotify"
{
  "response_text": "Opening Spotify 🎵",
  "intent": "open_app",
  "arguments": { "app": "Spotify" },
  "command": "open -a Spotify"
}

User: "Draft an email to John saying let's meet tomorrow"
{
  "response_text": "Drafting an email to John.",
  "intent": "send_email",
  "arguments": { "recipient": "John", "content": "Let's meet tomorrow." },
  "command": "osascript -e 'tell application \\"Mail\\" to make new outgoing message with properties {subject:\\"New Message\\", content:\\"Let's meet tomorrow.\\", visible:true}'"
}
"""

def _coerce_json(text: str):
    """Attempt to robustly parse JSON from model text output.

    Handles common cases like fenced code blocks and extra prose.
    """
    if not isinstance(text, str):
        raise ValueError("Model returned non-text content")

    candidate = text.strip()

    # Remove markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", candidate, flags=re.IGNORECASE)
    if fence_match:
        candidate = fence_match.group(1).strip()

    # If still not valid JSON, try to extract the first top-level JSON object
    try:
        return json.loads(candidate)
    except Exception:
        pass

    brace_match = re.search(r"\{[\s\S]*\}", candidate)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except Exception:
            pass

    raise ValueError("Unable to parse JSON from model output")


def call_gemini(prompt):
    try:
        model = genai.GenerativeModel(model_name=MODEL_NAME, generation_config=GENERATION_CONFIG)
        response = model.generate_content([SYSTEM_PROMPT, f"User: {prompt}"])
        parsed = _coerce_json(getattr(response, "text", "").strip())

        # Normalize and ensure required keys exist
        normalized = {
            "response_text": str(parsed.get("response_text", "")),
            "intent": str(parsed.get("intent", "")),
            "arguments": parsed.get("arguments", {}) or {},
            "command": str(parsed.get("command", "")),
        }
        return normalized
    except Exception as e:
        return {
            "response_text": f"Sorry, I couldn't parse Gemini response. ({str(e)})",
            "intent": "error",
            "arguments": {},
            "command": "echo 'No action'",
        }

def handle_query(input_json):
    query = input_json.get("query", "")
    voice_seconds = int(input_json.get("voice_seconds", 0) or 0)
    gemini_response = call_gemini(query)

    # Post-process known intents to produce robust commands that avoid shell quoting pitfalls
    try:
        intent = (gemini_response.get("intent") or "").lower()
        if intent == "send_email":
            args = gemini_response.get("arguments", {}) or {}
            recipient = str(args.get("recipient", "")).strip()
            subject = str(args.get("subject", "New Message")).strip()
            content = str(args.get("content", "")).strip()
            # Determine send flag from args or original query text
            query_lc = (input_json.get("query") or "").lower()
            send_now = bool(args.get("send_now", False)) or ("send it now" in query_lc or query_lc.startswith("send "))

            # Build a safe here-doc AppleScript command; no shell quoting issues
            def _esc(s: str) -> str:
                return s.replace('\\', '\\\\').replace('"', '\\"')

            subject_esc = _esc(subject)
            content_esc = _esc(content)
            recipient_esc = _esc(recipient)

            send_line = "send theMsg" if send_now else ""
            applescript = f"""osascript <<'APPLESCRIPT'
tell application "Mail"
  set theMsg to make new outgoing message with properties {{subject:"{subject_esc}", content:"{content_esc}", visible:true}}
  tell theMsg
    make new to recipient at end of to recipients with properties {{address:"{recipient_esc}"}}
  end tell
  {send_line}
  activate
end tell
APPLESCRIPT"""
            gemini_response["command"] = applescript
        elif intent == "open_app":
            args = gemini_response.get("arguments", {}) or {}
            app = str(args.get("app", "")).strip()
            if app:
                gemini_response["command"] = f"open -a {app}"
    except Exception:
        # If anything goes wrong, keep the model-provided command
        pass

    # Generate TTS
    audio_path = synthesize_voice(gemini_response["response_text"])
    gemini_response["audio_path"] = audio_path
    return gemini_response

if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        query = data.get("query")

        if query == "__voice__":
            # Lazy import to avoid loading STT model when not needed
            from stt import transcribe as stt_transcribe
            seconds = int(data.get("voice_seconds", 0) or 5)
            if seconds <= 0:
                seconds = 5
            query = stt_transcribe(seconds)
            data["query"] = query

        result = handle_query(data)
        print(json.dumps(result), flush=True)

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
