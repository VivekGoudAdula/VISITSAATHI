"""Real FastAPI and Twilio SDK with synthetic credentials and local transports."""

import base64
import json
from xml.etree import ElementTree

import httpx
import pytest
from fastapi.testclient import TestClient
from twilio.http.http_client import TwilioHttpClient
from twilio.http.response import Response
from twilio.request_validator import RequestValidator

from app.services import phone, sarvam
from app.webhooks import create_hooks

ACCOUNT = "AC" + "1" * 32
SID = "CA" + "2" * 32
HOST = "https://voice.example.test"
TARGET = "+12025550112"
TOKEN = "fake-token"
ACTION = {"X-Visit-Action": "dial"}
DIAL = {"confirmed": True, "language": "hi-IN"}


def start(client, visit=1):
    return client.post(f"/visits/{visit}/calls").json()["call_id"]


@pytest.fixture
def twilio(monkeypatch):
    for name, value in {
        "LIVE_CALLS_ENABLED": "true", "TWILIO_ACCOUNT_SID": ACCOUNT, "TWILIO_AUTH_TOKEN": TOKEN,
        "TWILIO_PHONE_NUMBER": "+12025550111", "VERIFIED_PHONE_NUMBER": TARGET, "PUBLIC_BASE_URL": HOST,
    }.items():
        monkeypatch.setenv(name, value)
    calls = []

    def fake(self, method, url, **kwargs):
        if method.upper() == "GET" and "OutgoingCallerIds" in url:
            body = {"outgoing_caller_ids": [{"phone_number": TARGET}], "next_page_uri": None}
            return Response(200, json.dumps(body))
        assert method.upper() == "POST" and url.endswith("/Calls.json")
        calls.append(kwargs["data"])
        return Response(201, json.dumps({"sid": SID, "status": "queued"}))

    monkeypatch.setattr(TwilioHttpClient, "request", fake)
    return calls


def signed(hooks, call, action, **extra):
    url = f"/twilio/{call}/{action}"
    data = {"CallSid": SID, "AccountSid": ACCOUNT, "To": TARGET, **extra}
    signature = RequestValidator(TOKEN).compute_signature(HOST + url, data)
    return hooks.post(url, data=data, headers={"X-Twilio-Signature": signature})


def test_disabled_by_default(api):
    client, _ = api
    path = f"/voice/{start(client)}"
    config = client.get(path).json()
    assert not config["sarvam"] and not config["phone"]["enabled"]
    assert client.post(path + "/dial", headers=ACTION, json=DIAL).status_code == 503
    assert client.post(path + "/speak/0").status_code == 503


def test_sarvam_browser(api, monkeypatch):
    client, _ = api
    call = start(client)
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test")
    audio = b"RIFF1234WAVEdata"

    def fake(url, headers, **kwargs):
        assert headers["api-subscription-key"] == "unit-test"
        if url.endswith("/speech-to-text"):
            assert kwargs["files"]["file"][1] == b"clip"
            assert kwargs["data"]["model"] == "saaras:v4"
            data = {"transcript": "मंदिर के पास"}
        else:
            assert kwargs["json"]["speaker"] == "shubh"
            assert kwargs["json"]["language_code"] == "en-IN"
            assert kwargs["json"]["text"].startswith("Press 1")
            data = {"audios": [base64.b64encode(audio).decode()]}
        return httpx.Response(200, request=httpx.Request("POST", url), json=data)

    monkeypatch.setattr(sarvam.httpx, "post", fake)
    response = client.post("/voice/transcribe", files={"file": ("a.webm", b"clip", "audio/webm;codecs=opus")})
    assert response.json()["transcript"] == "मंदिर के पास"
    assert len(client.get(f"/calls/{call}").json()) == 1
    assert client.post(f"/voice/{call}/speak/0").content == audio
    assert client.post(f"/voice/{call}/speak/-1").status_code == 404
    assert client.post("/voice/transcribe", files={"file": ("a.txt", b"x", "text/plain")}).status_code == 415


def test_verified_only(api, twilio, monkeypatch):
    client, _ = api
    path = f"/voice/{start(client)}/dial"
    assert client.post(path, json=DIAL).status_code == 403
    assert client.post(path, headers=ACTION, json={**DIAL, "to": TARGET}).status_code == 422
    assert client.post(path, headers=ACTION, json={**DIAL, "confirmed": False}).status_code == 422
    monkeypatch.setenv("VERIFIED_PHONE_NUMBER", "+12025550113")
    assert client.post(path, headers=ACTION, json=DIAL).status_code == 403
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://insecure.test")
    assert not phone.settings() and not twilio


def test_phone_booking(api, twilio):
    client, store = api
    call = start(client)
    path = f"/voice/{call}"
    dialed = client.post(path + "/dial", headers=ACTION, json=DIAL)
    assert dialed.status_code == 200, dialed.text
    assert dialed.json()["live"] and TARGET not in dialed.text
    assert client.post(path + "/dial", headers=ACTION, json=DIAL).status_code == 409
    assert client.post(f"/calls/{call}/turns", json={"turn": 1, "reply": "2"}).status_code == 409
    request, = twilio
    assert request["To"] == TARGET and request["Url"] == f"{HOST}/twilio/{call}/turn/0"
    with TestClient(create_hooks(store)) as hooks:
        assert hooks.get("/visits").status_code == 404
        assert hooks.post(path + "/dial", headers=ACTION, json=DIAL).status_code == 404
        assert hooks.post(f"/twilio/{call}/turn/1", data={"Digits": "2"}).status_code == 403
        assert signed(hooks, call, "turn/0", CallSid="CA-other").status_code == 403
        first = signed(hooks, call, "turn/0")
        gather = ElementTree.fromstring(first.content).find("Gather")
        assert gather.attrib["language"] == "hi-IN"
        assert gather.attrib["action"].endswith("/turn/1")
        assert "विज़िट" in gather.find("Say").text
        assert signed(hooks, call, "turn/1", Digits="1").status_code == 200
        assert signed(hooks, call, "turn/1", Digits="1").status_code == 200
        result = signed(hooks, call, "turn/2", SpeechResult="फ्रिज खराब है, मंदिर के पास, दो से चार बजे")
        assert "14:00-16:00" in result.text
        assert "Hangup" in signed(hooks, call, "turn/3", Digits="1").text
        assert signed(hooks, call, "status", CallStatus="completed").status_code == 204
    assert len(store.history(call)) == 4
    assert client.get("/schedule").json()[0]["customer"] == "Asha"


def test_phone_no_answer(api, twilio):
    client, store = api
    call = start(client)
    client.post(f"/voice/{call}/dial", headers=ACTION, json=DIAL)
    with TestClient(create_hooks(store)) as hooks:
        for value in ["ringing", "no-answer", "no-answer", "initiated"]:
            assert signed(hooks, call, "status", CallStatus=value).status_code == 204
    assert client.get(f"/voice/{call}").json()["phone"]["status"] == "no-answer"
    assert [r["outcome"] for r in store.history(call)] == ["started", "no_answer"]


def test_phone_suppression_across_mock_visits(api, twilio):
    client, store = api
    call = start(client)
    client.post(f"/voice/{call}/dial", headers=ACTION, json=DIAL)
    with TestClient(create_hooks(store)) as hooks:
        signed(hooks, call, "turn/1", SpeechResult="Do not call me again")
        signed(hooks, call, "status", CallStatus="completed")
    with store.connect() as db:
        db.execute("UPDATE calls SET started_at=now()-interval '1 day' WHERE id=%s", (call,))
    assert client.post(f"/voice/{start(client, 2)}/dial", headers=ACTION, json=DIAL).status_code == 409
    assert len(twilio) == 1


def test_tunnel_discovery(twilio, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    tunnels = [{"config": {"addr": "http://localhost:8000"}, "public_url": HOST}]
    def get(self, url):
        return httpx.Response(200, request=httpx.Request("GET", url), json={"tunnels": tunnels})
    monkeypatch.setattr(httpx.Client, "get", get)
    assert not phone.settings()
    tunnels.append({"config": {"addr": "http://127.0.0.1:8001"}, "public_url": HOST})
    assert phone.settings().base == HOST
