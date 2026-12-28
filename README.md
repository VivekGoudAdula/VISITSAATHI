# VisitSaathi

VisitSaathi confirms repair visits, collects details in English, Hindi or Hinglish and builds tomorrow's technician schedule. Three LangGraph agents share a FastAPI session. The dashboard starts with 10 fictional reservations, 3 technicians and 4 waitlisted customers. Try a text simulation, use Sarvam browser voice or opt in to one verified demo phone through Twilio.

![VisitSaathi dispatch overview with the visit queue and call simulator](docs/dashboard.png)

## Run locally

Use Python 3.13, Node.js 22.15 or newer in the Node 22 series, and Docker Compose. From the repository root in PowerShell, run the following commands.

```powershell
docker compose up -d --wait
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend
```

In a second terminal at the repository root, start the React dashboard.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

Open [VisitSaathi](http://127.0.0.1:5173). Vite proxies `/api` to the local FastAPI server on port 8000. Set `API_TARGET` before starting Vite to use another local backend.

### Dashboard walkthrough

1. In **Overview**, search by customer, appliance, technician or visit ID. Filter by status and select a visit. Start the simulation from the preview. On mobile, tap a row to open its controls.
2. Use the numbered replies or type as the customer. **Agent data** exposes the turn's structured fields, FAQ source and dispatch decision. Close a call and resume it from the queue. Completed visits open in read-only mode.
3. Check **Schedule** for confirmed jobs, held slots and openings. **Waitlist** shows remaining candidates. **Human review** opens the transcript behind each flag.
4. **Run scenarios** evaluates eight fixed conversations with local extraction in an isolated PostgreSQL transaction. The scenario lab checks outcomes and routes, then discards its temporary data. It does not call real numbers.

Visit changes in the simulator persist in the local databases. The board refreshes after closing the simulator and every 30 seconds while visible. Use the refresh button to reload on demand.

The [interactive API](http://127.0.0.1:8000/docs) and terminal simulator are also available. From the repository root, run the following command.

```powershell
.\.venv\Scripts\python.exe backend/demo.py
```

On a fresh seed, choose visit 1 and try these replies in sequence.

| Reply | What to look for |
| --- | --- |
| `7`, then `1` | One retry, then the first repair question |
| `What is the inspection fee?` | The mock fee, its FAQ source ID and the same pending question |
| `फ्रिज ठंडा नहीं कर रहा है, मंदिर के पास, दो से चार बजे` | All three fields and a read-back of 14:00–16:00 |
| `2`, then `4 to 6 pm` | Correct just the time and keep the landmark and problem |
| `1` | Move Asha to 16:00 with Suman and fill Vikram's freed 14:00 slot with Raj |

### Browser voice and live demo

Keep credentials in the repository root `.env` file. Copy [.env.example](.env.example) only for a new setup. Restart both Python services after editing it.

* **Browser voice** uses `SARVAM_API_KEY` for [Sarvam speech recognition and playback](https://docs.sarvam.ai/api-reference/authentication). Start a simulation, press **Listen** to hear the latest prompt or **Record reply** to use your microphone. Stop the recording, review the transcript and press **Send reply**. The browser sends audio to the backend for transcription. VisitSaathi stores the submitted conversation and discards the audio.
* **Phone demo** uses `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` and `VERIFIED_PHONE_NUMBER`. Use international numbers starting with +. Verify your own destination under Twilio Verified Caller IDs. Set `LIVE_CALLS_ENABLED=true` to enable the button. The server checks the destination with Twilio before every dial. A mock customer's phone number can never be selected. [Twilio trial restrictions](https://www.twilio.com/docs/usage/trials/try-out-voice) apply.

For phone calls only, keep the dashboard and API running. Start the callback service and then [ngrok](https://ngrok.com/docs/gateway/agent/api) in two more terminals at the repository root. Configure your ngrok account token once on your own machine.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.webhooks:app --app-dir backend --host 127.0.0.1 --port 8001 --no-access-log
```

```powershell
ngrok http http://127.0.0.1:8001 --inspect=false
```

Leave `PUBLIC_BASE_URL` blank for local ngrok. It is the HTTPS address Twilio uses to send keypad presses, speech results and call status back to VisitSaathi. The backend discovers it on port 4040. A manually configured HTTPS origin overrides discovery. Expose only port 8001, which checks Twilio signatures. Keep the dashboard and operator API on localhost.

Start a fresh simulation. Before sending any reply, choose **Call my phone**, check the last four digits, choose the language and press **Confirm call**. This uses Twilio minutes. Use the keypad for the menu and speak the visit details. The phone uses Twilio speech and keypad input. Both channels use the same agent and visit records. An opt-out on the demo phone suppresses calls across visits. Stop ngrok when done.

### Extraction modes

**Local demo** runs when `GROQ_API_KEY` is empty. This is a rule-based parser. Use one detail per turn or comma-separated phrases as in the [10 JSONL examples](backend/data/examples.jsonl). It supports the four demo windows and a small vocabulary. The simulator labels extracted data with its source.

**Groq** uses LangChain prompts and structured output. Copy `.env.example` to `.env` if needed, set `GROQ_API_KEY`, then restart the API. The default model is `openai/gpt-oss-20b`. Mock customer replies are sent to Groq in this mode. A timeout, invalid response or invented text fragment routes to review. Keep keys out of Git.

The [FAQ and price list](backend/data/faq.json) contains fictional service terms. Local retrieval matches bilingual phrases. With Groq enabled, the model checks whether the retrieved passage answers the question. The agent quotes the approved answer, records its source ID and resumes collection. A total repair quote has no source and requires a person.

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

The [conversation graph](backend/app/graph.py) checks for urgent reports and opt-outs on every active turn. If both occur it records both flags and suppresses future calls. Saying “I will not be home” pauses the request until the customer chooses cancellation or rescheduling. Vague times need clarification. Two consecutive unclear attempts trigger human review.

## API

1. `GET /visits` lists the mock visits.
2. `POST /visits/1/calls` starts or resumes the menu and returns the current turn and call ID.
3. `POST /calls/{call_id}/turns` accepts JSON such as `{"turn": 1, "reply": "7"}`. For a new reply, increment the turn. To retry a request, reuse the same turn and payload.
4. Use the same endpoint while the route is `menu` or `details`. The response includes `context.details`, the next expected input, and whether the customer approved the request.
5. `GET /calls/{call_id}` returns the recorded history, beginning with the prompt at turn 0.

A repeated request returns its original response, even after the menu closes. A conflicting reply or an out-of-order turn returns HTTP 409. A second real press of the same key uses a new turn and counts toward the retry limit.

## Dispatch

| Endpoint | Contents |
| --- | --- |
| [`GET /schedule`](http://127.0.0.1:8000/schedule) | Tomorrow's confirmed assignments ordered by technician and time, with a reason for each |
| [`GET /waitlist`](http://127.0.0.1:8000/waitlist) | Remaining eligible customers in arrival order |
| [`GET /handoffs`](http://127.0.0.1:8000/handoffs) | Urgent cases first, including the triggering reply, reason and contact restriction |

**Try the cancellation demo.** On a fresh seed, choose visit 2 and press 2. Isha takes Suman's 09:00 slot. Replay the same turn to see that the schedule and waitlist stay unchanged.

The [decision agent](backend/app/agents/decision.py) uses explicit rules for the four two-hour windows. A pending visit holds its original slot. The dispatch schedule starts empty because the agent requires customer approval, a problem, a landmark and a valid window. An unanswered call stays on hold. A request to stop calls suppresses future attempts without cancelling the reservation.

For an approved request, prefer the original technician if qualified and available, then the first qualified technician by ID. If the window is full, offer the next later opening, then an earlier one if needed. Keep the original reservation while the customer decides. Recheck the offered time on acceptance. If no alternative remains, send the case for human review.

The demo assumes waitlisted customers have already agreed to their listed windows. Cancellation or a move fills the freed slot with the earliest eligible entry by ID, matching date, time and technician skill. An unmatched slot stays open. [Scheduling queries](backend/app/db/schedule.py) lock the day during assignment. The visit change, waitlist claim and call response commit together. A PostgreSQL unique index independently rejects double bookings.

### Inspect the decisions

In PostgreSQL, the [schedule view](backend/app/db/schema.sql) filters by tomorrow in Asia/Kolkata.

```sql
SELECT technician, slot_start, slot_end, customer, appliance, reason
FROM tomorrow_schedule
ORDER BY technician, slot_start;
```

In MongoDB, use the `visits` database to find a decision document and list human handoffs.

```javascript
db.transcripts.findOne({ "context.decision": { $exists: true } })
db.transcripts.find(
  { "context.decision.action": "review" },
  { visit_id: 1, reply: 1, "context.decision": 1 }
)
```

## Storage

- **PostgreSQL** keeps the [relational schema](backend/app/db/schema.sql), contact preferences, visit status, attempts and turn history. Row locks and unique indexes protect active calls, turn numbers and technician slots.
- **MongoDB** stores one transcript document per turn with the extracted JSON, FAQ evidence and handoff flags. PostgreSQL checkpoints the same turn context for restart and retry. If a MongoDB write fails, the next call action or startup retries the copy using the same document ID.
- The [mock seed](backend/app/db/seed.sql) sets dates relative to tomorrow in India. An untouched demo rolls forward on startup when stale. Once a conversation starts, dates and decisions persist across restarts.

Use `docker compose stop` to stop both services. Local defaults are in [.env.example](.env.example). For optional LangSmith traces, copy it to `.env`, set your key and enable tracing for mock conversations only. Keep this development API local.

## Tests

### Dashboard

Use the local Compose services and an installed Chrome browser. From the repository root, run the production build and browser tests.

```powershell
Set-Location frontend
npm.cmd run build
..\.venv\Scripts\python.exe tests/run.py
```

The browser runner serves the production build with a temporary FastAPI server and opens headless Chrome. It uses a separate PostgreSQL schema and MongoDB database, with external model calls disabled. It removes those test stores on exit. With the project virtual environment activated, `npm.cmd test` runs the same suite after a build.

### Backend

With both containers running, execute the following from the repository root. Tests create and remove an isolated PostgreSQL schema and MongoDB database using the local Compose ports.

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q
```

Run `tests/test_dispatch.py::test_eight_assignment_cases` with pytest for the [eight assignment scenarios](docs/scenarios.md). Each database test uses a fresh seed. For tests without Docker, append `--ignore=tests/test_api.py --ignore=tests/test_dispatch.py --ignore=tests/test_voice.py` to the pytest command. Tests simulate Groq, Sarvam and Twilio responses. The [voice tests](backend/tests/test_voice.py) exercise signed callbacks, duplicate turns, missed calls and opt-outs without dialing.

[Implementation plan](docs/implementation-plan.md) · [Booking platform integration design (PDF)](output/pdf/visit-saathi-integration.pdf)
