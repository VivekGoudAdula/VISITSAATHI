"""PostgreSQL is authoritative. Copy committed turns to MongoDB for review."""

import logging
import os
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from ..agents.calling import MENU, Turn
from ..graph import conversation

SQL_DIR = Path(__file__).parent
DEFAULT_DSN = "postgresql://saathi:local_demo@127.0.0.1:55432/visits"
DEFAULT_MONGO = "mongodb://127.0.0.1:57017/visits"


class Store:
    def __init__(self, dsn=None, mongo_url=None):
        self.dsn = dsn or os.getenv("VISIT_POSTGRES_URL", DEFAULT_DSN)
        self.mongo = MongoClient(
            mongo_url or os.getenv("VISIT_MONGO_URL", DEFAULT_MONGO),
            serverSelectionTimeoutMS=1500,
        )
        self.transcripts = self.mongo.get_default_database().transcripts

    def connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)

    def initialize(self):
        with self.connect() as db:
            for script in ("schema.sql", "seed.sql"):
                db.execute((SQL_DIR / script).read_text(encoding="utf-8"))
        self.archive_pending()

    def archive_pending(self):
        # A stable document ID makes replay safe even after an interrupted write.
        try:
            with self.connect() as db:
                rows = db.execute("""
                    SELECT c.visit_id, r.call_id::text, r.turn, r.reply,
                           r.message, r.outcome, r.route, r.created_at, r.context
                    FROM call_responses r JOIN calls c ON r.call_id = c.id
                    WHERE NOT archived ORDER BY r.created_at
                """).fetchall()
                for row in rows:
                    key = f"{row['call_id']}:{row['turn']}"
                    self.transcripts.replace_one({"_id": key}, row, upsert=True)
                    db.execute(
                        "UPDATE call_responses SET archived=true WHERE call_id=%s AND turn=%s",
                        (row["call_id"], row["turn"]),
                    )
        except PyMongoError:
            logging.warning("Transcript write deferred until the next call or restart.")

    def visits(self):
        with self.connect() as db:
            return db.execute("""
                SELECT v.*, c.name AS customer, c.do_not_call, t.name AS technician
                FROM visits v JOIN customers c ON c.id=v.customer_id
                JOIN technicians t ON t.id=v.technician_id ORDER BY v.id
            """).fetchall()

    def history(self, call_id: UUID):
        with self.connect() as db:
            rows = db.execute("""
                SELECT call_id, turn, reply, message, outcome, route, created_at, context
                FROM call_responses WHERE call_id=%s ORDER BY turn
            """, (call_id,)).fetchall()
            if not rows:
                raise HTTPException(404, "Call not found")
            return rows

    def start(self, visit_id: int):
        with self.connect() as db:
            visit = db.execute("""
                SELECT v.status, c.do_not_call FROM visits v
                JOIN customers c ON c.id=v.customer_id WHERE v.id=%s FOR UPDATE
            """, (visit_id,)).fetchone()
            if not visit:
                raise HTTPException(404, "Visit not found")
            if visit["do_not_call"]:
                raise HTTPException(409, "Customer opted out")
            active = db.execute(
                "SELECT id FROM calls WHERE visit_id=%s AND NOT closed", (visit_id,)
            ).fetchone()
            if active:
                return active["id"]
            if visit["status"] not in {"pending", "no_answer", "confirmed", "reschedule"}:
                raise HTTPException(409, "This visit already has a response")
            call_id = uuid4()
            db.execute("INSERT INTO calls (id, visit_id) VALUES (%s,%s)", (call_id, visit_id))
            db.execute("""
                INSERT INTO call_responses (call_id, turn, outcome, route, message)
                VALUES (%s, 0, 'started', 'menu', %s)
            """, (call_id, MENU))
            return call_id

    def answer(self, call_id: UUID, event: Turn):
        with self.connect() as db:
            call = db.execute("""
                SELECT a.closed, a.visit_id, v.customer_id, c.do_not_call
                FROM calls a JOIN visits v ON v.id=a.visit_id
                JOIN customers c ON c.id=v.customer_id WHERE a.id=%s FOR UPDATE
            """, (call_id,)).fetchone()
            if not call:
                raise HTTPException(404, "Call not found")
            previous = db.execute("""
                SELECT turn, reply, context FROM call_responses WHERE call_id=%s ORDER BY turn
            """, (call_id,)).fetchall()
            if event.turn < len(previous):
                if previous[event.turn]["reply"] != event.reply:
                    raise HTTPException(409, "Turn already used for another reply")
                return
            if call["closed"] or call["do_not_call"] or event.turn != len(previous):
                raise HTTPException(409, "Call closed or turn out of order")

            result = conversation.invoke(
                {**event.model_dump(), "context": previous[-1]["context"]},
                config={"configurable": {"thread_id": str(call_id)}},
            )
            outcome, route = result["outcome"], result["route"]
            context = result["context"]
            db.execute("""
                INSERT INTO call_responses (call_id, turn, reply, outcome, route, message, context)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (call_id, event.turn, event.reply, outcome, route, result["message"], Jsonb(context)))
            if route == "menu":
                return
            if context.get("do_not_call"):
                db.execute("UPDATE customers SET do_not_call=true WHERE id=%s", (call["customer_id"],))
            if route == "details":
                status = "awaiting_choice" if context["expected"] == "choice" else "collecting"
            else:
                status = "needs_review" if route == "human" else outcome
            db.execute("UPDATE visits SET status=%s WHERE id=%s", (status, call["visit_id"]))
            if route != "details":
                db.execute("UPDATE calls SET closed=true WHERE id=%s", (call_id,))
