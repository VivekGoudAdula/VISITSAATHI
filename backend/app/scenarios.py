"""Run fixed, synthetic conversations without altering the working dispatch board."""

from uuid import uuid4

from psycopg import sql

from .db.schedule import Schedule
from .db.store import SQL_DIR, Store
from .graph import workflow

# Visit number, description, turns, expected outcome, expected destination.
CASES = [
    (1, "Wrong key", ["7"], "wrong_key", "menu"),
    (2, "Unanswered call", ["no_answer"], "no_answer", "done"),
    (3, "Change of mind", ["1", "Actually, I will not be home"], "unavailable", "details"),
    (4, "Unclear preference", ["1", "Washer stopped spinning, near bank",
                              "Come sometime after lunch, maybe"], "clarify", "details"),
    (5, "Full time slot", ["3", "Fridge broken, near market, 9 to 11 am", "1"], "slot_full", "details"),
    (6, "Urgent repair", ["1", "There is a burning smell"], "urgent", "human"),
    (7, "Unknown price", ["1", "How much will the repair cost?"], "unknown_question", "human"),
    (8, "Contact opt-out", ["Do not call me again"], "opt_out", "stop"),
]


def run_scenarios(store: Store):
    results = []
    schema = sql.Identifier("scenario_" + uuid4().hex)
    with store.connect() as db, db.transaction(force_rollback=True):
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        db.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
        for script in ("schema.sql", "seed.sql"):
            db.execute((SQL_DIR / script).read_text(encoding="utf-8"))

        for visit, name, replies, expected, route in CASES:
            ctx = {"scenario": True}
            for turn, reply in enumerate(replies, 1):
                response = workflow.invoke(
                    {"turn": turn, "reply": reply, "context": ctx},
                    context=Schedule(db, visit),
                )
                ctx = response["context"]
            decision = ctx.get("decision", {})
            results.append({
                "name": name, "replies": replies, "expected": expected,
                "actual": response["outcome"], "route": response["route"],
                "message": response["message"] or decision.get("reason"),
                "passed": response["outcome"] == expected and response["route"] == route,
            })
    return results
