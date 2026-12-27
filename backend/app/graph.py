"""One graph invocation per turn. The store checkpoints its context with the reply."""

import logging
import re
from copy import deepcopy

from langgraph.graph import END, START, StateGraph

from .agents.calling import MENU, OPT_OUT, CallState, calling_graph
from .agents.decision import decide
from .agents.details import MODEL_ERRORS, collect, interrupt, prompt, result, review, say
from .db.schedule import Schedule
from .services.extraction import language
from .services.faq import QUESTION, grounded_answer, retrieve

URGENT = re.compile(
    r"\bburning\b|\bsmoke\b|\bsparks?\b|\bsparking\b|jalne ki (?:smell|badbu)|"
    r"dhua|जलने की|जलने जैसी|धुआ|चिंगारी|जलने का", re.I)


class Conversation(CallState, total=False):
    context: dict


def prepare(state):
    ctx = deepcopy(state.get("context") or {})
    ctx.pop("faq_id", None)
    ctx.pop("engine", None)
    ctx.pop("decision", None)
    ctx.setdefault("details", {})
    reply = state["reply"]
    if language(reply) == "hi":
        ctx["language"] = "hi"
    ctx.setdefault("language", "en")
    return {"context": ctx}


def route_turn(state):
    reply = state["reply"]
    if URGENT.search(reply) or OPT_OUT.search(reply.replace("’", "'")):
        return "interrupt"
    if QUESTION.search(reply) or retrieve(reply):
        return "faq"
    return "collect" if state["context"].get("expected") else "calling"


def guard(state):
    reply = state["reply"]
    return interrupt(state["context"], urgent=bool(URGENT.search(reply)),
                     stop=bool(OPT_OUT.search(reply.replace("’", "'"))))


def menu(state):
    ctx = state["context"]
    attempt = ctx.get("menu_attempts", 0) + 1
    ctx["menu_attempts"] = attempt
    response = calling_graph.invoke({"reply": state["reply"], "turn": attempt})
    if response["route"] == "details":
        ctx.update(request=response["outcome"], expected="problem", approved=False)
        response["message"] = prompt(ctx)
    return result(ctx, response["outcome"], response["message"], response["route"])


def faq(state):
    ctx, reply = state["context"], state["reply"]
    doc = retrieve(reply)
    try:
        answer = grounded_answer(reply, doc, ctx["language"]) if doc else None
    except MODEL_ERRORS as exc:
        logging.warning("FAQ verification failed (%s)", type(exc).__name__)
        return review(ctx, "model_error")
    if not answer:
        msg = say(ctx, "I don’t have that information. I’ll pass your question to our team.",
                  "मेरे पास यह जानकारी नहीं है। मैं आपका सवाल टीम को भेज रही हूँ।")
        return result(ctx, "unknown_question", msg, "human")
    ctx["faq_id"] = doc["id"]
    collecting = bool(ctx.get("expected"))
    follow_up = prompt(ctx) if collecting else MENU
    return result(ctx, "faq_answered", f"{answer} {follow_up}", "details" if collecting else "menu")


def build_graph():
    graph = StateGraph(Conversation)
    graph.add_node("prepare", prepare)
    graph.add_edge(START, "prepare")
    nodes = {"calling": menu, "collect": collect, "interrupt": guard, "faq": faq}
    for name, handler in nodes.items():
        graph.add_node(name, handler)
        graph.add_edge(name, END)
    graph.add_conditional_edges("prepare", route_turn, list(nodes))
    return graph.compile(name="VisitSaathi")


conversation = build_graph()


def build_workflow():
    graph = StateGraph(Conversation, context_schema=Schedule)
    graph.add_node("conversation", conversation)
    graph.add_node("decision", decide)
    graph.add_edge(START, "conversation")
    graph.add_conditional_edges(
        "conversation",
        lambda state: END if state["route"] in {"menu", "details"} else "decision",
        ["decision", END],
    )
    graph.add_edge("decision", END)
    return graph.compile(name="VisitSaathi dispatch")


workflow = build_workflow()
