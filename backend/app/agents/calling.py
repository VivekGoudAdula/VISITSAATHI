"""Menu rules. No network calls or database writes in the graph."""

import re
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

MENU = "Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule."
OPT_OUT = re.compile(
    r"\b(?:do not|don't|dont|never)\s+call\b|\bstop calling\b|"
    r"\bcall mat (?:kar|karo|karna|kijiye)\b|(?:कॉल|फोन|फ़ोन) मत (?:कर|कीजिए)",
    re.IGNORECASE,
)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    turn: int = Field(ge=1, strict=True)
    reply: str = Field(min_length=1, max_length=250)


class CallState(TypedDict, total=False):
    turn: int
    reply: str
    outcome: str
    route: Literal["menu", "details", "decision", "human", "stop", "done"]
    message: str


def classify(state: CallState) -> CallState:
    text = state["reply"].casefold().replace("’", "'")
    if OPT_OUT.search(text):
        return {"outcome": "opt_out"}
    choices = {
        "1": "confirmed",
        "2": "cancelled",
        "3": "reschedule",
        "no_answer": "no_answer",
        "silence": "silence",
    }
    return {"outcome": choices.get(text, "wrong_key")}


def choose_route(state: CallState) -> str:
    match state["outcome"]:
        case "confirmed" | "reschedule":
            return "details"
        case "cancelled" | "no_answer":
            return "decision"
        case "opt_out":
            return "stop"
        case _:
            return "menu" if state["turn"] == 1 else "human"


def respond(state: CallState) -> CallState:
    messages = {
        "confirmed": "Thank you for confirming. We’ll collect the repair details next.",
        "reschedule": "Let’s find another time. We’ll keep your slot until you approve a new one.",
        "cancelled": "Your visit for tomorrow has been cancelled. Thank you for letting us know.",
        "opt_out": "Understood. We won’t call you again.",
        "no_answer": "",  # The phone never connected.
    }
    return {"route": choose_route(state), "message": messages[state["outcome"]]}


def retry(state: CallState) -> CallState:
    reason = "I didn’t hear a selection." if state["outcome"] == "silence" else "That key is invalid."
    return {"route": "menu", "message": f"{reason} {MENU}"}


def handoff(state: CallState) -> CallState:
    return {"route": "human", "message": "I couldn’t confirm your choice. Our team will review it."}


def build_graph():
    builder = StateGraph(CallState)
    builder.add_node("classify", classify)
    builder.add_edge(START, "classify")
    for name, handler in [("respond", respond), ("retry", retry), ("handoff", handoff)]:
        builder.add_node(name, handler)
        builder.add_edge(name, END)
    builder.add_conditional_edges("classify", choose_route, {
        "menu": "retry", "human": "handoff", "details": "respond",
        "decision": "respond", "stop": "respond",
    })
    return builder.compile(name="VisitSaathi calling agent")


calling_graph = build_graph()
