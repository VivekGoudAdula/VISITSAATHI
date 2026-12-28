"""Only the local operator can initiate a call, to one fixed verified phone."""

import hashlib
import os
import re
import httpx
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from requests import RequestException
from twilio.base.exceptions import TwilioException, TwilioRestException
from twilio.http.http_client import TwilioHttpClient
from twilio.rest import Client

LIVE = ("queued", "initiated", "ringing", "in-progress")


@dataclass(frozen=True, repr=False)
class Phone:
    account: str
    token: str
    sender: str
    recipient: str
    base: str

    @property
    def key(self):
        # Suppress future calls to the same demo phone across all fictional visits.
        return hashlib.sha256(self.recipient.encode()).hexdigest()


def tunnel_url():
    """Use only an HTTPS tunnel explicitly bound to our private callback port."""
    try:
        with httpx.Client(timeout=4, trust_env=False) as client:
            tunnels = client.get("http://127.0.0.1:4040/api/tunnels").raise_for_status().json()["tunnels"]
        for tunnel in tunnels:
            if (tunnel["config"]["addr"].rstrip("/") in {"http://127.0.0.1:8001", "http://localhost:8001"}
                    and tunnel["public_url"].startswith("https://")):
                return tunnel["public_url"]
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        pass
    return ""


def settings():
    if os.getenv("LIVE_CALLS_ENABLED", "").lower() != "true":
        return None
    values = [os.getenv(name, "").strip() for name in (
        "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER",
        "VERIFIED_PHONE_NUMBER", "PUBLIC_BASE_URL",
    )]
    cfg = Phone(*values[:-1], (values[-1] or tunnel_url()).rstrip("/"))
    if (not all(values[:-1])
            or not re.fullmatch(r"AC[0-9a-fA-F]{32}", cfg.account)
            or not re.fullmatch(r"https://[a-zA-Z0-9.-]+", cfg.base)
            or not all(re.fullmatch(r"\+[1-9]\d{7,14}", n) for n in (cfg.sender, cfg.recipient))
            or cfg.sender == cfg.recipient):
        return None
    return cfg


def state(store, call_id: UUID):
    cfg = settings()
    with store.connect() as db:
        row = db.execute("""
            SELECT phone_status, closed, started_at > now() - interval '5 minutes' AS recent
            FROM calls WHERE id=%s
        """, (call_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Call not found")
    status = row["phone_status"]
    return {"enabled": bool(cfg), "suffix": cfg.recipient[-4:] if cfg else None,
            "status": status, "live": status in LIVE and row["recent"] and not row["closed"]}


def client_for(cfg):
    return Client(cfg.account, cfg.token, http_client=TwilioHttpClient(timeout=8, max_retries=0))


def dial(store, call_id: UUID, language: str):
    cfg = settings()
    if not cfg:
        raise HTTPException(503, "Configure the verified phone and enable live calls in .env.")
    with store.connect() as db:
        # Serialize the short dial operation, including double-clicks from two tabs.
        db.execute("SELECT pg_advisory_xact_lock(7124, 1)")
        row = db.execute("""
            SELECT a.closed, a.phone_status, c.do_not_call
            FROM calls a JOIN visits v ON a.visit_id=v.id JOIN customers c ON v.customer_id=c.id
            WHERE a.id=%s FOR UPDATE
        """, (call_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Call not found")
        if row["closed"] or row["phone_status"] or row["do_not_call"] or db.execute(
            "SELECT 1 FROM call_responses WHERE call_id=%s AND turn>0", (call_id,)
        ).fetchone():
            raise HTTPException(409, "Only a fresh, eligible menu can start a phone call.")
        if db.execute("""
            SELECT 1 FROM calls a JOIN visits v ON v.id=a.visit_id
            JOIN customers c ON c.id=v.customer_id WHERE a.phone_key=%s AND
            (c.do_not_call OR a.started_at > now() - interval '30 seconds' AND a.phone_status IS NOT NULL
             OR a.phone_status = ANY(%s) AND a.started_at > now() - interval '5 minutes')
        """, (cfg.key, list(LIVE))).fetchone():
            raise HTTPException(409, "This phone opted out or a recent call is still active.")

        client = client_for(cfg)
        try:
            verified = client.outgoing_caller_ids.list(phone_number=cfg.recipient, limit=1)
            if not any(item.phone_number == cfg.recipient for item in verified):
                raise HTTPException(403, "Add your phone to Twilio Verified Caller IDs first.")
            url = f"{cfg.base}/twilio/{call_id}"
            call = client.calls.create(
                to=cfg.recipient, from_=cfg.sender, url=f"{url}/turn/0", method="POST",
                status_callback=f"{url}/status", status_callback_method="POST",
                status_callback_event=["initiated", "ringing", "answered", "completed"],
                timeout=25, time_limit=210,
            )
        except TwilioRestException as exc:
            raise HTTPException(502, f"Twilio rejected the request (code {exc.code}). Check the console.") from None
        except (TwilioException, RequestException):
            raise HTTPException(502, "Twilio did not respond. Check the console before retrying.") from None
        db.execute("""
            UPDATE calls SET twilio_sid=%s, phone_key=%s, phone_language=%s,
                phone_status='queued', started_at=now() WHERE id=%s
        """, (call.sid, cfg.key, language, call_id))
    return state(store, call_id)
