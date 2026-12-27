import pytest

from app.agents.calling import MENU, calling_graph


@pytest.mark.parametrize("reply,outcome,route", [
    ("1", "confirmed", "details"),
    ("2", "cancelled", "decision"),
    ("3", "reschedule", "details"),
    ("7", "wrong_key", "menu"),
    ("silence", "silence", "menu"),
    ("no_answer", "no_answer", "decision"),
    ("Do not call me again", "opt_out", "stop"),
    ("Please don’t call me", "opt_out", "stop"),
    ("Mujhe call mat karo", "opt_out", "stop"),
    ("मुझे कॉल मत करना", "opt_out", "stop"),
])
def test_first_turn(reply, outcome, route):
    result = calling_graph.invoke({"turn": 1, "reply": reply})
    assert (result["outcome"], result["route"]) == (outcome, route)
    assert bool(result["message"]) == (reply != "no_answer")
    assert (MENU in result["message"]) == (route == "menu")


@pytest.mark.parametrize("reply,route", [
    ("silence", "human"), ("7", "human"), ("1", "details"), ("never call me", "stop")
])
def test_last_attempt(reply, route):
    result = calling_graph.invoke({"turn": 2, "reply": reply})
    assert result["route"] == route
