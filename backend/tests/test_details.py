import json
from pathlib import Path

import pytest

from app.graph import conversation
from app.services.extraction import Extraction, local_extract


def chat(*replies):
    ctx = {}
    for turn, reply in enumerate(replies, 1):
        response = conversation.invoke({"context": ctx, "reply": reply, "turn": turn})
        ctx = response["context"]
    return response


def test_training_examples():
    lines = (Path(__file__).parents[1] / "data/examples.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    for line in lines:
        sample = json.loads(line)
        expected = Extraction.model_validate(sample["output"])
        assert local_extract(sample["input"], "problem") == expected


@pytest.mark.parametrize("digit,intent", [("1", "confirmed"), ("3", "reschedule")])
def test_collect_then_approve(digit, intent):
    steps = (digit, "Washer stopped spinning", "Near Central Park", "2 to 4 pm")
    readback = chat(*steps)
    assert readback["outcome"] == "readback"
    assert not readback["context"]["approved"]
    result = chat(*steps, "1")
    assert result["route"] == "decision"
    assert result["context"]["request"] == intent
    assert result["context"]["approved"]
    assert result["context"]["details"]["preferred_slot"] == "14:00-16:00"


def test_hindi_correction():
    steps = ("1", "फ्रिज ठंडा नहीं कर रहा है, हनुमान मंदिर के पास, कल दो से चार बजे।")
    assert chat(*steps)["outcome"] == "readback"
    result = chat(*steps, "2", "कल ४ से ६ बजे", "हाँ")
    assert result["context"]["approved"]
    assert result["context"]["details"]["landmark"] == "हनुमान मंदिर के पास"
    assert result["context"]["details"]["preferred_slot"] == "16:00-18:00"


def test_change_of_mind():
    steps = ("1", "Actually, I will not be home")
    assert chat(*steps)["context"]["expected"] == "choice"
    assert chat(*steps, "2")["outcome"] == "cancelled"
    assert chat(*steps, "3")["context"]["request"] == "reschedule"


def test_vague_window_never_becomes_booking():
    steps = ("3", "AC is leaking, near bank", "Come sometime after lunch, maybe")
    response = chat(*steps)
    assert response["context"]["details"]["preferred_slot"] is None
    assert response["context"]["expected"] == "preferred_slot"
    assert chat(*steps, "maybe")["route"] == "human"
    assert chat(*steps, "9 to 11 am")["outcome"] == "readback"


@pytest.mark.parametrize("reply", [
    "How much will the repair cost?", "What is the inspection fee and total repair cost?",
    "मरम्मत का खर्च कितना है?", "Can you replace my compressor for free?",
])
def test_unknown_question(reply):
    result = chat("1", reply)
    assert result["route"] == "human"
    assert "299" not in result["message"]


def test_grounded_answer_then_resume():
    steps = ("1", "AC is leaking", "What is the inspection fee?")
    answer = chat(*steps)
    assert "₹299" in answer["message"]
    assert answer["context"]["faq_id"] == "inspection_fee"
    assert answer["context"]["expected"] == "landmark"
    assert chat(*steps, "near bank")["context"]["expected"] == "preferred_slot"
    assert "₹299" in chat("जाँच शुल्क कितना है?")["message"]


@pytest.mark.parametrize("reply", ["There is a burning smell", "जलने की गंध आ रही है", "AC se dhua aa raha hai"])
def test_urgent_interruption(reply):
    assert chat(reply)["route"] == "human"
    assert chat("1", reply)["context"]["urgent"]
    assert chat("1", "AC is leaking, near school, 2 to 4 pm", reply)["outcome"] == "urgent"


def test_combined_interrupt():
    result = chat("3", "I smell smoke. Do not call me again")
    assert result["context"]["do_not_call"]
    assert result["context"]["urgent"]
    assert result["route"] == "human"
