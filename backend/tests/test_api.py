"""Exercise the real API and both local Compose databases in isolated namespaces."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo
from pymongo.errors import AutoReconnect

from app.agents.calling import MENU
from app.db.store import DEFAULT_DSN, DEFAULT_MONGO, Store
from app.main import create_app
from demo import simulate


@pytest.fixture(scope="module")
def api():
    name = "test_" + uuid4().hex
    schema = sql.Identifier(name)
    dsn = make_conninfo(DEFAULT_DSN, options=f"-c search_path={name}")
    store = Store(dsn, DEFAULT_MONGO.rsplit("/", 1)[0] + "/" + name)
    with psycopg.connect(DEFAULT_DSN, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            with TestClient(create_app(store)) as client:
                try:
                    yield client, store
                finally:
                    store.mongo.drop_database(name)
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


def start(client, visit):
    response = client.post(f"/visits/{visit}/calls")
    assert response.status_code == 200, response.text
    assert response.json()["message"] == MENU
    return response.json()["call_id"]


def answer(client, call, reply, turn=1):
    return client.post(f"/calls/{call}/turns", json={"turn": turn, "reply": reply})


def test_seed(api):
    client, store = api
    assert len(client.get("/visits").json()) == 10
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM technicians").fetchone()["count"] == 3
        assert db.execute("SELECT count(*) FROM waiting_list").fetchone()["count"] == 4


def test_retry_then_confirm(api):
    client, store = api
    call = start(client, 1)
    assert start(client, 1) == call
    first = answer(client, call, "7").json()
    assert first["route"] == "menu"
    assert answer(client, call, "1", 2).json()["route"] == "details"
    assert answer(client, call, "7").json() == first
    rows = client.get(f"/calls/{call}").json()
    assert [r["outcome"] for r in rows] == ["started", "wrong_key", "confirmed"]
    docs = store.transcripts.find({"call_id": call}).sort("turn")
    assert [doc["reply"] for doc in docs] == [None, "7", "1"]


def test_no_answer_allows_new_attempt(api):
    client, _ = api
    call = start(client, 2)
    assert answer(client, call, "no_answer").json()["outcome"] == "no_answer"
    assert client.get("/visits").json()[1]["status"] == "no_answer"
    assert start(client, 2) != call


def test_persistent_opt_out(api):
    client, store = api
    call = start(client, 3)
    assert answer(client, call, "Do not call me again").json()["route"] == "stop"
    store.initialize()
    assert client.get("/visits").json()[2]["do_not_call"]
    assert client.post("/visits/3/calls").status_code == 409


def test_real_repeated_key_hands_off(api):
    client, store = api
    call = start(client, 4)
    answer(client, call, "7")
    assert answer(client, call, "7", 2).json()["route"] == "human"
    assert store.transcripts.count_documents({"call_id": call, "route": "human"}) == 1
    assert client.get("/visits").json()[3]["status"] == "needs_review"


def test_duplicate_cancellation(api):
    client, store = api
    call = start(client, 5)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: answer(client, call, "2").json(), range(2)))
    assert results[0] == results[1]
    assert results[0]["outcome"] == "cancelled"
    assert len(client.get(f"/calls/{call}").json()) == 2
    assert store.transcripts.count_documents({"call_id": call, "turn": 1}) == 1
    assert client.post("/visits/5/calls").status_code == 409


def test_conflicting_and_invalid_events(api):
    client, _ = api
    call = start(client, 6)
    assert answer(client, call, " ", 1).status_code == 422
    assert answer(client, call, "1", 0).status_code == 422
    assert answer(client, call, "1", 2).status_code == 409
    assert answer(client, call, "3").json()["outcome"] == "reschedule"
    assert answer(client, call, "2").status_code == 409
    assert answer(client, call, "1", 2).json()["outcome"] == "clarify"
    assert answer(client, call, "cancel", 3).json()["outcome"] == "cancelled"
    assert answer(client, call, "1", 4).status_code == 409
    assert client.post("/visits/999/calls").status_code == 404
    assert answer(client, uuid4(), "1").status_code == 404


def test_recover_transcript_after_mongo_failure(api, monkeypatch):
    client, store = api
    call = start(client, 7)

    def offline(*args, **kwargs):
        raise AutoReconnect("simulated network outage")

    with monkeypatch.context() as patch:
        patch.setattr(store.transcripts, "replace_one", offline)
        saved = answer(client, call, "1").json()
        assert saved["outcome"] == "confirmed"
    assert store.transcripts.count_documents({"call_id": call}) == 1
    assert answer(client, call, "1").json() == saved
    assert store.transcripts.count_documents({"call_id": call}) == 2


def test_resume_details_and_archive_approval(api):
    client, store = api
    call = start(client, 8)
    assert answer(client, call, "3").json()["route"] == "details"
    saved = answer(client, call, "Washer stopped spinning", 2).json()
    assert client.post("/visits/8/calls").json() == saved
    assert answer(client, call, "What is the inspection fee?", 3).json()["context"]["faq_id"]
    readback = answer(client, call, "मंदिर के पास, दो से चार बजे", 4).json()
    assert readback["outcome"] == "readback"
    assert readback["context"]["request"] == "reschedule"
    assert client.get("/visits").json()[7]["status"] == "collecting"
    confirmed = answer(client, call, "1", 5).json()
    assert confirmed["route"] == "decision"
    assert answer(client, call, "1", 5).json() == confirmed
    doc = store.transcripts.find_one({"call_id": call, "turn": 5})
    assert doc["context"]["approved"]
    assert doc["context"]["details"]["preferred_slot"] == "14:00-16:00"
    assert len(client.get(f"/calls/{call}").json()) == 6


def test_combined_risk_and_opt_out_persist(api):
    client, store = api
    call = start(client, 9)
    answer(client, call, "1")
    row = answer(client, call, "Burning smell, do not call me again", 2).json()
    assert row["route"] == "human"
    assert store.transcripts.find_one({"call_id": call, "context.urgent": True})
    visit = client.get("/visits").json()[8]
    assert visit["do_not_call"] and visit["status"] == "needs_review"
    assert client.post("/visits/9/calls").status_code == 409


def test_change_of_mind_does_not_release_visit(api):
    client, _ = api
    call = start(client, 10)
    answer(client, call, "1")
    answer(client, call, "Actually, I will not be home", 2)
    assert client.get("/visits").json()[9]["status"] == "awaiting_choice"
    assert answer(client, call, "2", 3).json()["outcome"] == "cancelled"
    assert client.get("/visits").json()[9]["status"] == "cancelled"


def test_terminal_demo(api, capsys, monkeypatch):
    client, _ = api
    replies = iter(["2", "7", "1", "What is the inspection fee?",
                    "फ्रिज ठंडा नहीं कर रहा है, मंदिर के पास, दो से चार बजे", "2", "4 to 6 pm", "1"])
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    simulate(client)
    output = capsys.readouterr().out
    assert "₹299" in output
    assert "14:00-16:00" in output and "16:00-18:00" in output
    assert "Result: details_approved | Next: decision" in output
