"""Collect only missing fields and require explicit approval before scheduling."""

import logging
import re

from groq import GroqError
from langchain_core.exceptions import OutputParserException

from ..services.extraction import extract, local_extract

MODEL_ERRORS = (GroqError, OutputParserException, ValueError, TimeoutError)
UNAVAILABLE = re.compile(
    r"(?:not|won't|wont|can't|cannot|n't) (?:be |at |be at )?(?:home|available)|"
    r"out of town|ghar (?:par |pe )?nahi|घर (?:पर |पे )?नहीं", re.I)

QUESTIONS = {
    "problem": ("What is wrong with the appliance?", "मशीन में क्या खराबी है?"),
    "landmark": ("What landmark is near your home?", "आपके घर के पास कौन सा लैंडमार्क है?"),
    "preferred_slot": (
        "Which time tomorrow works for you? 9–11 am, 11 am–1 pm, 2–4 pm or 4–6 pm?",
        "कल कौन सा समय ठीक रहेगा? 9 से 11, 11 से 1, 2 से 4 या 4 से 6?",
    ),
    "choice": ("Press 2 to cancel or 3 to reschedule.", "रद्द करने के लिए 2 या समय बदलने के लिए 3 दबाएँ।"),
    "correction": ("Please tell me what to correct.", "कृपया बताइए क्या बदलना है।"),
}


def say(ctx, en, hi):
    return hi if ctx.get("language") == "hi" else en


def prompt(ctx):
    if ctx["expected"] == "alternative":
        slot = ctx["offered_slot"]
        return say(ctx, f"That window is full. Press 1 to accept {slot} or 2 to choose another time.",
                   f"वह समय उपलब्ध नहीं है। {slot} के लिए 1 या दूसरा समय चुनने के लिए 2 दबाएँ।")
    if ctx["expected"] == "approval":
        d = ctx["details"]
        summary = f"{d['problem']} · {d['landmark']} · {d['preferred_slot']}"
        return summary + say(ctx, ". Press 1 to approve this request or 2 to correct it.",
                              "। सही है तो 1, बदलना है तो 2 दबाएँ।")
    return say(ctx, *QUESTIONS[ctx["expected"]])


def result(ctx, outcome, message, route="details"):
    return {"context": ctx, "outcome": outcome, "route": route, "message": message}


def review(ctx, reason="unclear"):
    return result(ctx, reason, say(ctx, "Our team will review this request.",
                                  "हमारी टीम इस अनुरोध की जाँच करेगी।"), "human")


def interrupt(ctx, *, urgent=False, stop=False):
    ctx.update(urgent=urgent, do_not_call=stop, approved=False)
    if urgent:
        msg = say(ctx, "I’ve flagged this for urgent human review.",
                  "मैंने इसे तुरंत सहायता के लिए टीम को भेज दिया है।")
        if stop:
            msg += say(ctx, " We won’t call you again.", " हम दोबारा कॉल नहीं करेंगे।")
        return result(ctx, "urgent", msg, "human")
    return result(ctx, "opt_out", say(ctx, "We won’t call you again.",
                                       "हम दोबारा कॉल नहीं करेंगे।"), "stop")


def clarify(ctx):
    ctx["misses"] = ctx.get("misses", 0) + 1
    if ctx["misses"] >= 2:
        return review(ctx)
    return result(ctx, "clarify", prompt(ctx))


def unavailable(ctx):
    ctx.update(expected="choice", approved=False, misses=0)
    return result(ctx, "unavailable", prompt(ctx))


def collect(state):
    ctx = state["context"]
    reply = state["reply"]
    text = reply.casefold().replace("’", "'").strip(" .!।")
    step = ctx["expected"]
    if UNAVAILABLE.search(text):
        return unavailable(ctx)
    if text in {"cancel", "cancel my visit", "cancel it", "रद्द करो", "cancel karo"} or (
        step == "choice" and text == "2"
    ):
        return result(ctx, "cancelled", say(ctx, "Your visit is cancelled.",
                                             "आपकी विज़िट रद्द हो गई है।"), "decision")
    if text in {"reschedule", "reschedule it", "change the time", "समय बदलो"} or (
        step == "choice" and text == "3"
    ):
        ctx.update(request="reschedule", misses=0)
        ctx["details"].update(time_phrase=None, preferred_slot=None)
        return advance(ctx)
    if step == "choice":
        return clarify(ctx)
    if step == "alternative":
        if text in {"1", "yes", "haan", "हाँ", "हां"}:
            ctx["details"]["preferred_slot"] = ctx.pop("offered_slot")
            ctx["approved"] = True
            return result(ctx, "details_approved", "", "decision")
        if text in {"2", "no", "नहीं", "nahi"}:
            ctx.pop("offered_slot")
            ctx["details"].update(preferred_slot=None, time_phrase=None)
            return advance(ctx)
    if step == "approval":
        if text in {"1", "yes", "correct", "haan", "हाँ", "हां"}:
            ctx["approved"] = True
            return result(ctx, "details_approved", say(ctx, "Thank you. We’ll check availability.",
                          "धन्यवाद। हम उपलब्धता जाँचेंगे।"), "decision")
        if text in {"2", "no", "नहीं", "nahi"}:
            ctx["expected"] = "correction"
            return result(ctx, "correction", prompt(ctx))
    if text in {"silence", "no_answer", "yes", "no", "ok"} or text.isdigit():
        return clarify(ctx)

    try:
        if ctx.get("scenario"):
            parsed, engine = local_extract(reply, step), "local"
        else:
            parsed, engine = extract(reply, step)
    except MODEL_ERRORS as exc:
        logging.warning("Extraction failed (%s)", type(exc).__name__)
        return review(ctx, "model_error")
    ctx.update(engine=engine, language=parsed.language)
    if parsed.intent in {"urgent", "opt_out"}:
        return interrupt(ctx, urgent=parsed.intent == "urgent", stop=parsed.intent == "opt_out")
    if parsed.intent == "unavailable":
        return unavailable(ctx)
    if parsed.intent == "question":
        return review(ctx, "unknown_question")
    fields = ctx["details"]
    if parsed.intent == "unclear" or not (parsed.problem or parsed.landmark or parsed.time_phrase):
        return clarify(ctx)
    if parsed.problem:
        fields["problem"] = parsed.problem
    if parsed.landmark:
        fields["landmark"] = parsed.landmark
    if parsed.time_phrase:
        fields.update(time_phrase=parsed.time_phrase, preferred_slot=parsed.preferred_slot)
        if not parsed.preferred_slot and step == "preferred_slot":
            return clarify(ctx)
    return advance(ctx)


def advance(ctx):
    fields = ctx["details"]
    ctx["misses"] = 0
    ctx["expected"] = next(
        (key for key in ("problem", "landmark", "preferred_slot") if not fields.get(key)),
        "approval",
    )
    outcome = "readback" if ctx["expected"] == "approval" else "collecting"
    return result(ctx, outcome, prompt(ctx))
