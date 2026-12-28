"""Local-only controls. This router is never mounted on the public callback app."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from .services import phone, sarvam

router = APIRouter(prefix="/voice")


class Dial(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["en-IN", "hi-IN"]
    confirmed: Literal[True]


@router.get("/{call_id}")
def capabilities(call_id: UUID, request: Request):
    return {"sarvam": sarvam.configured(), "phone": phone.state(request.app.state.store, call_id)}


@router.post("/transcribe")
def transcribe(file: UploadFile):
    mime = (file.content_type or "").split(";")[0].lower()
    return sarvam.transcribe(file.file.read(sarvam.MAX_BYTES + 1), mime)


@router.post("/{call_id}/speak/{turn}")
def speak(call_id: UUID, turn: int, request: Request):
    rows = request.app.state.store.history(call_id)
    if turn < 0 or turn >= len(rows):
        raise HTTPException(404, "Turn not found")
    audio = sarvam.speak(rows[turn]["message"])
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post("/{call_id}/dial")
def dial(call_id: UUID, body: Dial, request: Request, x_visit_action: str = Header("")):
    if x_visit_action != "dial" or request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Start the call from the local dashboard.")
    return phone.dial(request.app.state.store, call_id, body.language)
