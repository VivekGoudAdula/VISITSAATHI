"""Serve the real API with temporary local data for the Playwright suite."""

import os
import subprocess
import sys
from pathlib import Path
from threading import Thread
from time import sleep
from uuid import uuid4

import psycopg
import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from psycopg import sql
from psycopg.conninfo import make_conninfo
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(GROQ_API_KEY="", LANGSMITH_TRACING="false", SARVAM_API_KEY="", LIVE_CALLS_ENABLED="false")

from app.db.store import DEFAULT_DSN, DEFAULT_MONGO, Store
from app.main import create_app


def run():
    name = "browser_" + uuid4().hex
    schema = sql.Identifier(name)
    dsn = make_conninfo(DEFAULT_DSN, options=f"-c search_path={name}")
    store = Store(dsn, DEFAULT_MONGO.rsplit("/", 1)[0] + "/" + name)
    api = create_app(store)
    # Initialize the mounted API's state, including its voice routes.
    app = FastAPI(lifespan=lambda _: api.router.lifespan_context(api))
    app.mount("/api", api)
    app.mount("/", StaticFiles(directory=ROOT / "frontend" / "dist", html=True))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = Thread(target=server.run, daemon=True)
    with psycopg.connect(DEFAULT_DSN, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            thread.start()
            while thread.is_alive() and not server.started:
                sleep(0.1)
            if not server.started:
                raise RuntimeError("Test API failed to start")
            port = server.servers[0].sockets[0].getsockname()[1]
            env = dict(os.environ, TEST_BOARD_URL=f"http://127.0.0.1:{port}")
            return subprocess.call(
                ["node", "node_modules/@playwright/test/cli.js", "test"],
                cwd=ROOT / "frontend", env=env,
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            with MongoClient(DEFAULT_MONGO) as mongo:
                mongo.drop_database(name)
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


if __name__ == "__main__":
    sys.exit(run())
