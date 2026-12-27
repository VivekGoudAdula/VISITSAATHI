"""Run the actual LangChain + Groq adapter against an in-process mock HTTP transport."""

import json

import httpx
import pytest

from app.graph import conversation
from app.services.extraction import structured_model


@pytest.fixture
def groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-only")
    structured_model.cache_clear()
    requests = []

    def install(payload):
        def respond(client, request, **kwargs):
            body = json.loads(request.content)
            requests.append(body)
            if isinstance(payload, Exception):
                raise payload
            return httpx.Response(200, request=request, json={
                "id": "mock", "created": 1, "object": "chat.completion", "model": body["model"],
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(payload),
                }}],
            })

        monkeypatch.setattr(httpx.Client, "send", respond)
        return requests

    yield install
    structured_model.cache_clear()


def turn(reply):
    return conversation.invoke({
        "turn": 2, "reply": reply,
        "context": {"expected": "problem", "request": "confirmed", "approved": False},
    })


def test_groq_structured_request(groq):
    fields = dict(problem="फ्रिज खराब है", landmark="Near Park", preferred_slot="14:00-16:00",
                  time_phrase="2 to 4 pm", language="hi", intent="update")
    requests = groq(fields)
    response = turn("फ्रिज खराब है, Near Park, 2 to 4 pm")
    assert response["outcome"] == "readback"
    assert response["context"]["engine"] == "groq"
    schema = requests[0]["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"]["additionalProperties"] is False
    assert set(schema["schema"]["required"]) == set(fields)


@pytest.mark.parametrize("supported", [True, False])
def test_retrieved_fact_in_prompt(groq, supported):
    requests = groq({"supported": supported})
    response = turn("How much is the inspection fee?")
    assert "₹299" in requests[0]["messages"][0]["content"]
    assert ("₹299" in response["message"]) == supported
    assert response["route"] == ("details" if supported else "human")


@pytest.mark.parametrize("failure", [
    httpx.ReadTimeout("injected timeout"),
    {"problem": "missing required fields"},
    dict(problem="invented", landmark=None, time_phrase=None, preferred_slot=None,
         language="en", intent="update"),
])
def test_no_silent_fallback_when_groq_fails(groq, failure):
    groq(failure)
    response = turn("AC stopped running")
    assert response["outcome"] == "model_error"
    assert response["route"] == "human"
    assert not response["context"]["approved"]


@pytest.mark.parametrize("time", ["after lunch", "4 to 6 pm", "2 to 4 am"])
def test_model_cannot_invent_a_window(groq, time):
    groq(dict(problem="AC broken", landmark="near bank", time_phrase=time,
              preferred_slot="14:00-16:00", language="en", intent="update"))
    response = turn(f"AC broken, near bank, {time}")
    assert response["context"]["expected"] == "preferred_slot"
    assert response["context"]["details"]["preferred_slot"] is None
