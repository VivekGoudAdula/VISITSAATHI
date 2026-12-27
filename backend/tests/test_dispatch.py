"""Exercise all three agents through the public endpoints."""

from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest


def start(client, visit):
    response = client.post(f"/visits/{visit}/calls")
    assert response.status_code == 200, response.text
    return response.json()["call_id"]


def send(client, call, turn, reply):
    response = client.post(f"/calls/{call}/turns", json={"turn": turn, "reply": reply})
    assert response.status_code == 200, response.text
    return response.json()


def run_call(client, visit, *replies):
    call = start(client, visit)
    return [send(client, call, i, text) for i, text in enumerate(replies, 1)]


def test_eight_assignment_cases(api):
    client, store = api
    assert client.get("/schedule").json() == []
    wrong, = run_call(client, 1, "7")
    assert (wrong["outcome"], wrong["route"]) == ("wrong_key", "menu")
    missed, = run_call(client, 2, "no_answer")
    assert missed["context"]["decision"]["action"] == "hold"
    _, changed = run_call(client, 3, "1", "Actually, I will not be home")
    assert changed["context"]["expected"] == "choice"
    vague = run_call(client, 4, "1", "Washer stopped spinning, near bank",
                     "Come sometime after lunch, maybe")[-1]
    assert vague["outcome"] == "clarify"
    assert vague["context"]["details"]["preferred_slot"] is None
    full = run_call(client, 5, "3", "Fridge is broken, near market, 9 to 11 am", "1")[-1]
    assert full["outcome"] == "slot_full"
    assert full["context"]["offered_slot"] == "14:00-16:00"
    assert not full["context"]["approved"]
    urgent = run_call(client, 6, "1", "There is a burning smell")[-1]
    assert urgent["context"]["decision"]["priority"] == "urgent"
    quote = run_call(client, 7, "1", "How much will the repair cost?")[-1]
    assert quote["outcome"] == "unknown_question" and "299" not in quote["message"]
    stop, = run_call(client, 8, "Do not call me again")
    assert stop["context"]["decision"]["action"] == "suppress"
    assert client.post("/visits/8/calls").status_code == 409
    assert client.get("/schedule").json() == []
    queue = client.get("/handoffs").json()
    assert [case["visit_id"] for case in queue] == [6, 7]
    assert all(case["reason"] and case["reply"] for case in queue)
    assert store.transcripts.count_documents({"context.decision.action": "review"}) == 2


def test_full_offer_approval_and_faq(api):
    client, _ = api
    call = start(client, 1)
    send(client, call, 1, "3")
    send(client, call, 2, "Fridge broken, near bank, 9 to 11 am")
    offer = send(client, call, 3, "1")
    assert offer["context"]["offered_slot"] == "16:00-18:00"
    assert client.get("/visits").json()[0]["slot_start"] == "14:00:00"
    assert client.get("/schedule").json() == []
    assert "16:00-18:00" in send(client, call, 4, "What is the inspection fee?")["message"]
    booked = send(client, call, 5, "1")
    assert booked["context"]["decision"]["action"] == "moved"
    assert booked["context"]["decision"]["refill"]["waitlist_id"] == 2
    assert send(client, call, 5, "1") == booked
    rows = client.get("/schedule").json()
    assert [(r["technician"], r["customer"]) for r in rows] == [("Suman", "Asha"), ("Vikram", "Raj")]
    assert all(r["reason"] for r in rows)


def test_offer_rechecked_when_another_visit_takes_slot(api):
    client, _ = api
    offer = run_call(client, 5, "3", "Fridge broken, near market, 9 to 11 am", "1")[-1]
    assert offer["context"]["offered_slot"] == "14:00-16:00"
    run_call(client, 3, "3", "AC broken, near school, 2 to 4 pm", "1")
    next_offer = send(client, offer["call_id"], 4, "1")
    assert next_offer["context"]["offered_slot"] == "16:00-18:00"
    declined = send(client, offer["call_id"], 5, "2")
    assert declined["context"]["expected"] == "preferred_slot"
    assert client.get("/visits").json()[4]["slot_start"] == "11:00:00"


def test_race_for_last_compatible_slot(api):
    client, store = api
    calls = [run_call(client, visit, "3", "Washer broken, near school, 4 to 6 pm")[-1]["call_id"]
             for visit in (2, 4)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda call: send(client, call, 3, "1"), calls))
    assert sorted(r["outcome"] for r in responses) == ["no_availability", "scheduled"]
    schedule = client.get("/schedule").json()
    assert len(schedule) == 2  # one successful move and one waitlist replacement
    assert sum(row["slot_start"] == "16:00:00" for row in schedule) == 1
    assert sum(row["customer"] == "Isha" for row in schedule) == 1
    assert len(client.get("/handoffs").json()) == 1
    with store.connect() as db, pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("UPDATE visits SET technician_id=2, slot_start='16:00' WHERE id=1")


def test_cancellation_backfills_once_and_survives_restart(api):
    client, store = api
    event, = run_call(client, 2, "2")
    assert event["context"]["decision"]["refill"]["waitlist_id"] == 1
    assert send(client, event["call_id"], 1, "2") == event
    store.initialize()
    assert len(client.get("/waitlist").json()) == 3
    row, = client.get("/schedule").json()
    assert (row["customer"], row["technician"], row["slot_start"]) == ("Isha", "Suman", "09:00:00")
    second, = run_call(client, 4, "2")
    assert second["context"]["decision"]["refill"]["action"] == "open"


def test_fifo_skips_wrong_skill_and_suppressed_customers(api):
    client, store = api
    with store.connect() as db:
        db.execute("UPDATE waiting_list SET slot_start='09:00'")
        db.execute("UPDATE customers SET do_not_call=true WHERE id=11")
    first, = run_call(client, 3, "2")
    assert first["context"]["decision"]["refill"]["waitlist_id"] == 2
    second, = run_call(client, 4, "2")
    assert second["context"]["decision"]["refill"]["waitlist_id"] == 4


def test_original_slot_and_tomorrow_filter(api):
    client, store = api
    booked = run_call(client, 1, "1", "Fridge broken, near school, 2 to 4 pm", "1")[-1]
    decision = booked["context"]["decision"]
    assert decision["action"] == "confirmed" and "refill" not in decision
    assert client.get("/schedule").json()[0]["visit_id"] == 1
    with store.connect() as db:
        db.execute("UPDATE visits SET visit_date=visit_date + 1 WHERE id=1")
    assert client.get("/schedule").json() == []


def test_dashboard_scenarios_leave_active_call_unchanged(api):
    client, store = api
    call = start(client, 1)
    send(client, call, 1, "1")
    visits = client.get("/visits").json()
    assert visits[0]["active"] and visits[0]["call_id"] == call
    cases = client.post("/scenarios").json()
    assert len(cases) == 8 and all(row["passed"] for row in cases)
    assert client.get("/visits").json() == visits
    assert client.get("/handoffs").json() == []
    assert store.transcripts.count_documents({}) == 2
    send(client, call, 2, "Cancel")
    visit = client.get("/visits").json()[0]
    assert not visit["active"] and visit["call_id"] == call
