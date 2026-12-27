# VisitSaathi

A repair-visit calling agent for a dispatcher with 10 mock visits, 3 technicians and 4 waitlisted customers. **Agent 1** runs a simulated keypad conversation through FastAPI and LangGraph. No phone numbers, API keys or paid services are required.

## Run locally

Use Python 3.13 and Docker Compose. From the repository root in PowerShell, run the following commands.

```powershell
docker compose up -d --wait
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend
```

In a second terminal, run the simulator or open the [interactive API](http://127.0.0.1:8000/docs).

```powershell
.\.venv\Scripts\python.exe backend/demo.py
```

Choose visit 1, type `7`, then `1`. The agent repeats the menu, accepts the confirmation and returns a call history link. The confirmation records customer intent. Details and final dispatch are separate steps.

## Calling rules

> Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule.

| Input | Stored outcome | Next step |
| --- | --- | --- |
| `1` | confirmed | Collect repair details |
| `2` | cancelled | Release the reservation for scheduling |
| `3` | reschedule | Collect preferences, keeping the old slot |
| `7` or another invalid choice | wrong_key | Repeat the menu once |
| `silence` | silence | Repeat the menu once |
| Second invalid or silent turn | wrong_key or silence | Mark for human review |
| `no_answer` | no_answer | Keep unconfirmed and allow a later attempt |
| “Do not call me again” | opt_out | Suppress future attempts for that customer |

The graph recognizes common English, Hindi and Roman Hindi opt-out phrases. The rest of this menu uses explicit keypad and call-status inputs. Downstream routes are saved for the next agents. Live calling, speech, detail extraction and automatic scheduling are planned in the [implementation plan](docs/implementation-plan.md).

## API

1. `GET /visits` lists the mock visits.
2. `POST /visits/1/calls` starts or resumes the menu and returns the current turn and call ID.
3. `POST /calls/{call_id}/turns` accepts JSON such as `{"turn": 1, "reply": "7"}`. For a new reply, increment the turn. To retry a request, reuse the same turn and payload.
4. `GET /calls/{call_id}` returns the recorded history, beginning with the prompt at turn 0.

A repeated request returns its original response, even after the menu closes. A conflicting reply or an out-of-order turn returns HTTP 409. A second real press of the same key uses a new turn and counts toward the retry limit.

## Storage

- **PostgreSQL** keeps the [relational schema](backend/app/db/schema.sql), contact preferences, visit status, attempts and turn history. Row locks and unique indexes protect active calls, turn numbers and technician slots.
- **MongoDB** stores one transcript document per turn so later agents can add extraction and decision fields. If a write fails, the PostgreSQL row stays pending. The next call action or application startup retries the copy using the same document ID.
- The [mock seed](backend/app/db/seed.sql) sets dates relative to tomorrow in India when first loaded. Database volumes persist across restarts. Running the seed again preserves existing visits and opt-outs.

Use `docker compose stop` to stop both services. Local defaults are in [.env.example](.env.example). For optional LangSmith traces, copy it to `.env`, set your key and enable tracing for mock conversations only. Keep this development API local.

## Tests

With both containers running, execute the following from the repository root. Tests create and remove an isolated PostgreSQL schema and MongoDB database using the local Compose ports.

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q
```

For graph tests without Docker, append `tests/test_calling.py` to the pytest command.

[Booking platform integration design (PDF)](output/pdf/visit-saathi-integration.pdf)
