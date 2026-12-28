"""Public callback-only ASGI app. Tunnel this port, never the local operator API."""

from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import VoiceResponse

from .agents.calling import Turn
from .db.store import Store
from .services.phone import LIVE, settings

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

END_STATES = {"completed", "failed", "canceled", "busy", "no-answer"}
HINDI_MENU = "कल की विज़िट पक्की करने के लिए 1, रद्द करने के लिए 2 या समय बदलने के लिए 3 दबाएँ।"


async def authenticated(request: Request):
    signature = request.headers.get("X-Twilio-Signature", "")
    content_type = request.headers.get("content-type", "").split(";")[0]
    if not signature or request.url.query or content_type != "application/x-www-form-urlencoded":
        raise HTTPException(403, "Invalid webhook")
    cfg = settings()
    form = await request.form()
    if not (cfg and RequestValidator(cfg.token).validate(cfg.base + request.url.path, form, signature)
            and form.get("AccountSid") == cfg.account and form.get("To") == cfg.recipient
            and form.get("CallSid")):
        raise HTTPException(403, "Invalid webhook")
    request.state.callback_origin = cfg.base
    return form


def call_info(db, call_id, sid):
    row = db.execute("""
        SELECT phone_status, phone_language, closed FROM calls
        WHERE id=%s AND twilio_sid=%s FOR UPDATE
    """, (call_id, sid)).fetchone()
    if not row:
        raise HTTPException(403, "Call mismatch")
    return row


def twiml(call_id, row, language, origin):
    response = VoiceResponse()
    message = row["message"]
    if row["turn"] == 0:
        message = ("नमस्ते। यह विज़िट साथी का डेमो कॉल है। " + HINDI_MENU if language == "hi-IN"
                   else "Hello. This is a VisitSaathi demo call. " + message)
    waiting = row["route"] in {"menu", "details"} and row["turn"] < 8
    output = response
    if waiting:
        url = f"{origin}/twilio/{call_id}/turn/{row['turn'] + 1}"
        output = response.gather(input="dtmf speech", num_digits=1, timeout=6, speech_timeout="auto",
                                 language=language, action=url, method="POST", action_on_empty_result=True)
    elif row["route"] in {"menu", "details"}:
        message = "Please continue in the VisitSaathi dashboard."
    if message:
        spoken = "hi-IN" if any("\u0900" <= c <= "\u097f" for c in message) else "en-IN"
        output.say(message, voice="Polly.Aditi", language=spoken)
    if not waiting:
        response.hangup()
    return Response(str(response), media_type="application/xml")


def create_hooks(store=None):
    @asynccontextmanager
    async def lifespan(app):
        nonlocal store
        if store is not None:
            yield
            return
        store = Store()
        try:
            store.initialize()
            yield
        finally:
            store.mongo.close()

    hooks = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @hooks.post("/twilio/{call_id}/turn/{number}")
    def turn(call_id: UUID, number: int, request: Request, form=Depends(authenticated)):
        sid = form["CallSid"]
        with store.connect() as db:
            info = call_info(db, call_id, sid)
        if not 0 <= number <= 8 or info["phone_status"] in END_STATES:
            raise HTTPException(409, "Inactive call")
        if number:
            text = (form.get("Digits") or form.get("SpeechResult") or "").strip()
            reply = text if 0 < len(text) <= 250 else "silence"
            store.answer(call_id, Turn(turn=number, reply=reply), phone_sid=sid)
        row = store.history(call_id)[number]
        store.archive_pending()
        return twiml(call_id, row, info["phone_language"], request.state.callback_origin)

    @hooks.post("/twilio/{call_id}/status")
    def status(call_id: UUID, form=Depends(authenticated)):
        sid = form["CallSid"]
        value = form.get("CallStatus")
        with store.connect() as db:
            info = call_info(db, call_id, sid)
            old = info["phone_status"]
            if old in LIVE and (value in END_STATES or value in LIVE and LIVE.index(value) > LIVE.index(old)):
                db.execute("UPDATE calls SET phone_status=%s WHERE id=%s", (value, call_id))
        if value in END_STATES - {"completed"} and not info["closed"] and len(store.history(call_id)) == 1:
            store.answer(call_id, Turn(turn=1, reply="no_answer"), phone_sid=sid)
            store.archive_pending()
        return Response(status_code=204)

    return hooks


app = create_hooks()
