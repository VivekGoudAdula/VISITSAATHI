from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from fastapi import FastAPI

from .agents.calling import Turn
from .db.store import Store
from .scenarios import run_scenarios
from .voice import router as voice_router

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def create_app(store: Store | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal store
        store = store or Store()
        app.state.store = store
        try:
            store.initialize()
            yield
        finally:
            store.mongo.close()

    api = FastAPI(title="VisitSaathi · Repair visit dispatch", lifespan=lifespan)
    api.include_router(voice_router)

    @api.post("/scenarios")
    def scenarios():
        """Exercise the eight fixed cases against a disposable reservation set."""
        return run_scenarios(store)

    @api.get("/schedule")
    def schedule():
        """Tomorrow's dispatch-ready visits in India, sorted by technician and time."""
        return store.schedule()

    @api.get("/waitlist")
    def waitlist():
        return store.waitlist()

    @api.get("/handoffs")
    def handoffs():
        """Urgent cases first. Respect the do_not_call flag during review."""
        return store.handoffs()

    @api.get("/visits")
    def list_visits():
        return store.visits()

    @api.post("/visits/{visit_id}/calls")
    def start_or_resume(visit_id: int):
        """Simulate the menu for a mock visit. No external call is placed."""
        call_id = store.start(visit_id)
        store.archive_pending()
        return store.history(call_id)[-1]

    @api.post("/calls/{call_id}/turns")
    def answer(call_id: UUID, event: Turn):
        """Send a digit, a call status or a customer reply in Hindi or English."""
        store.answer(call_id, event)
        store.archive_pending()
        return store.history(call_id)[event.turn]

    @api.get("/calls/{call_id}")
    def history(call_id: UUID):
        return store.history(call_id)

    return api


app = create_app()
