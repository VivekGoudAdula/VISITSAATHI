"""Turn approved preferences into a reservation or a clear next step."""

from langgraph.runtime import Runtime

from ..db.schedule import Schedule
from ..services.extraction import WINDOWS
from .details import prompt, result, review, say

REASONS = {
    "urgent": "Customer reported a potential safety hazard. Pause routine dispatch.",
    "unknown_question": "The FAQ does not cover the customer's question.",
    "model_error": "The extraction or FAQ check failed. Verify the reply manually.",
    "wrong_key": "Two unsuccessful menu attempts. Verify the customer's choice.",
    "silence": "No usable selection after the menu retry.",
    "unclear": "The requested details remained unclear after clarification.",
    "opt_out": "The customer requested no further calls. Keep the reservation on hold.",
    "no_answer": "No answer. Hold the reservation for a later confirmation attempt.",
    "cancelled": "Customer explicitly cancelled the visit.",
    "no_availability": "No other compatible time is available. Keep the original reservation.",
    "incomplete": "The visit lacks approved repair details or a valid time window.",
}


def explain(response, action, **data):
    reason = data.pop("reason", REASONS.get(response["outcome"], "Manual review required."))
    response["context"]["decision"] = {"action": action, "reason": reason, **data}
    return response


def offer(ctx, choices, requested, original):
    # Try a later window first, then an earlier one. Never switch without approval.
    alternatives = [slot for slot in choices if slot != original]
    if not alternatives:
        return explain(review(ctx, "no_availability"), "review")
    slot = next((s for s in alternatives if s > requested), alternatives[0])
    ctx.update(expected="alternative", offered_slot=slot, approved=False, misses=0)
    response = result(ctx, "slot_full", prompt(ctx))
    return explain(response, "offer", slot=slot,
                   reason=f"No qualified technician is free at {requested}. Offered {slot}.")


def book(ctx, schedule):
    fields = ctx["details"]
    requested = fields.get("preferred_slot")
    if not (ctx.get("approved") and fields.get("problem") and fields.get("landmark")
            and requested in WINDOWS):
        return explain(review(ctx, "incomplete"), "review")

    visit = schedule.lock_day()
    choices = schedule.openings(visit)
    original = next(slot for slot in WINDOWS if slot.startswith(visit["slot_start"].strftime("%H:%M")))
    if requested not in choices:
        return offer(ctx, choices, requested, original)

    tech = choices[requested]
    moved = requested != original or tech["technician_id"] != visit["technician_id"]
    schedule.assign(tech["technician_id"], requested)
    name = tech["technician"]
    message = say(ctx, f"Your visit is booked with {name} for {requested}.",
                  f"आपकी विज़िट {name} के साथ {requested} के लिए तय हो गई है।")
    response = result(ctx, "scheduled", message, "done")
    reason = (f"{name} is qualified and available for the approved move to {requested}."
              if moved else f"Customer approved the original {requested} visit with {name}.")
    decision = explain(response, "moved" if moved else "confirmed", **tech,
                       slot=requested, reason=reason, visit_date=visit["visit_date"].isoformat())
    if moved:
        ctx["decision"]["refill"] = schedule.refill(visit)
    return decision


def decide(state, runtime: Runtime[Schedule]):
    ctx, outcome = state["context"], state["outcome"]
    schedule = runtime.context
    if state["route"] == "human":
        return explain(state, "review", priority="urgent" if ctx.get("urgent") else "normal")
    if state["route"] == "stop":
        return explain(state, "suppress")
    if outcome == "cancelled":
        visit = schedule.lock_day()
        schedule.cancel()
        return explain({**state, "route": "done"}, "cancelled", refill=schedule.refill(visit))
    if outcome == "no_answer":
        return explain({**state, "route": "done"}, "hold")
    return book(ctx, schedule)
