"""Short-lived audio only. Never expose the subscription key or store a recording."""

import base64
import os
import re

import httpx
from fastapi import HTTPException

ROOT = "https://api.sarvam.ai"
FORMATS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/wav": "wav"}
MAX_BYTES = 4 * 1024 * 1024


def configured():
    return bool(os.getenv("SARVAM_API_KEY", "").strip())


def post(path, **kwargs):
    if not configured():
        raise HTTPException(503, "Add SARVAM_API_KEY in .env and restart FastAPI.")
    try:
        response = httpx.post(
            ROOT + path, headers={"api-subscription-key": os.environ["SARVAM_API_KEY"]},
            timeout=18, **kwargs,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Sarvam request failed. Check your key, credits and audio format.") from None


def transcribe(audio: bytes, mime: str):
    if mime not in FORMATS:
        raise HTTPException(415, "Unsupported audio type.")
    if not audio:
        raise HTTPException(422, "The recording was empty.")
    if len(audio) > MAX_BYTES:
        raise HTTPException(413, "Please record a shorter reply.")
    data = post("/speech-to-text", data={"model": "saaras:v4", "mode": "codemix"},
                files={"file": ("reply." + FORMATS[mime], audio, mime)})
    text = data.get("transcript") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(422, "No speech detected. Please try again.")
    if len(text.strip()) > 250:
        raise HTTPException(422, "Please record a shorter reply, up to 250 characters.")
    return {"transcript": text.strip()}


def speak(text: str):
    if not text:
        raise HTTPException(422, "This turn has no spoken reply.")
    data = post("/text-to-speech", json={
        "text": text, "model": "bulbul:v3", "speaker": "shubh",
        "language_code": "hi-IN" if re.search(r"[\u0900-\u097f]", text) else "en-IN",
        "output_audio_codec": "wav",
    })
    try:
        audio = base64.b64decode(data["audios"][0], validate=True)
        if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise ValueError
        return audio
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "Sarvam returned invalid audio.") from None
