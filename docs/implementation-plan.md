# VisitSaathi

**Repository** `visit-saathi` · **Scope** Two days · **Scenario** Appliance repair dispatch

The dispatcher should be able to answer three questions before tomorrow morning. Who will be home? Which technician should go? Which cases need a person to step in?

## The demo to build around

Open tomorrow's board with 10 synthetic visits, 3 technicians and 4 waitlisted customers. Start one call on the operator's verified phone. Keep a browser microphone and a text keypad available for the same visit.

1. Press 1. Say “फ्रिज ठंडा नहीं कर रहा है, हनुमान मंदिर के पास, कल दो से चार बजे।” The UI should show the problem, landmark and time as they are extracted. Skip questions the caller already answered.
2. Read back the details. On approval, show the actual technician assignment and its reason, or offer another window if the requested one is full.
3. Simulate a cancellation on another visit. Show the slot moving to the first eligible waitlisted customer. Replay the callback and demonstrate that nothing gets booked twice.
4. Simulate a burning smell. The urgent case should appear in the human queue with the exact sentence that triggered it.

All examples use mock bookings. No customer phone field is ever a dial target. Start each demo from a resettable seed with slots relative to tomorrow in Asia/Kolkata.

## One graph for both channels

```mermaid
flowchart TD
    Web["React · text, keypad or Sarvam voice"] --> API["FastAPI · normalize each turn"]
    Phone["Twilio · keypad, speech and status callbacks"] --> API
    API --> Guard{"Every turn · check intent and risk"}
    Guard -->|Menu or call status| Call["1 · Calling agent"]
    Guard -->|Follow-up| Details
    Call -->|Confirm or reschedule| Details["2 · Detail agent"]
    Call -->|Cancel or no answer| Decide["3 · Decision agent"]
    Call -->|Wrong key, one retry| Call
    Details -->|Missing or ambiguous| Details
    Details -->|FAQ| Retrieve["Retrieve FAQ or price entry"]
    Retrieve -->|Supported| Details
    Retrieve -->|Unknown| Human["Human queue · evidence and reason"]
    Details -->|Approved details or changed intent| Decide
    Decide -->|Full, offer alternative| Details
    Decide -->|Unresolved| Human
    Decide -->|Commit result| Board["Tomorrow's board and waitlist"]
    Guard -->|Urgent issue or retry limit| Human
    Guard -->|Opt-out| Stop["Suppress future calls and end"]
```

The routing guard runs before ordinary dialogue on every input. Opt-out immediately suppresses calls. Only unresolved booking questions or urgent flags need a human, and a suppressed customer must never enter a callback list. If urgency and opt-out occur together, preserve both flags.

**LangGraph** owns the session state, routing, pauses for input and human handoff. Key the thread by call attempt and link it to a visit. Persist the current step, collected fields, retry counts, pending offer, evidence and final reason. Each callback resumes the existing thread.

**LangChain + Groq** interpret free speech with a Pydantic schema. Keep missing values null. Keep the caller's original time phrase beside the normalized window. Python owns menu logic, validation, availability and transactions. The model has no direct write access.

**RAG** uses a small bilingual FAQ and mock price list. Start with local text retrieval over English, Hindi and Roman Hindi aliases. Show the matching entry ID in the transcript. A known inspection fee is never an estimate for a complete repair. Unsupported questions go to a human.

## Build and push sequence

Use an empty GitHub repository. Push each tested milestone separately to `main`. Record its commit ID and the tests run. Keep keys, local phone numbers, raw live recordings and private traces out of Git.

| When | Milestone | Proof before push |
| --- | --- | --- |
| Day 1, first 30 min | Check the Twilio trial and local tools | Test a short menu and one keypad return on the approved device when configured. If unavailable, continue the browser path immediately. |
| Day 1 | 1. Calling agent | Seed both stores, start FastAPI and LangGraph, handle 1/2/3, wrong keys, silence, no answer and opt-out. Verify response history and duplicate callbacks. **Push 1** |
| Day 1 | 2. Detail agent | Exercise Hindi, English and mixed utterances, self-correction, missing details, known and unknown prices, urgent interruptions and read-back. Include 10 validated JSONL examples. **Push 2** |
| Day 2, morning | 3. Decision agent | Run all 8 cases against the connected graph. Test concurrent slot claims, reallocation, human handoff and one-line explanations. **Push 3** |
| Day 2 | React and voice | Verify text, keypad, microphone, call status and live schedule changes. Exercise the real phone path if provisioned. Keep the live button disabled until configured. **Push 4** |
| Day 2, final block | Review package | Verify clean setup, record results, include diagrams, database queries, two redacted LangSmith links and a three-minute demo. **Push 5** |

Enable LangSmith from the first graph run. Capture a successful booking and a genuine error from a controlled model timeout test, labelled as an injected fault. Show recovery separately. A normal human handoff is a valid outcome.

## UI and voice

One React + TypeScript screen has a visit list, an active call panel and a technician timetable. Selecting a visit reveals its transcript, extracted JSON, FAQ evidence and decision. A human queue shows priority, reason and review action. “Run 8 cases” executes isolated fixtures against the backend, separate from the working schedule.

- **Browser** uses Sarvam Saaras for speech recognition and Bulbul for spoken replies. Text and keypad input stay available when audio fails.
- **Phone** uses Twilio Gather for speech and digits, Play for cached Sarvam prompts and Say for dynamic read-back or fallback. Keep the normal call short. Bound retries and use a timeout fallback. No trial streaming dependency.
- **Live mode** is off by default. An operator action can call only a server-configured, verified, consenting demo number. Check suppression first. Expose only signed Twilio webhook routes through the public tunnel and serve prompt audio via time-limited links. Keep operator controls private.
- **UI and README copy** “Live calls are restricted to the verified demo phone and depend on Twilio trial availability. All customer records are fictional. Simulations never dial a number.”

See [Twilio trial limits](https://www.twilio.com/docs/usage/trials), [Voice trial verbs](https://www.twilio.com/docs/usage/trials/try-out-voice), [India calling guidelines](https://www.twilio.com/en-us/guidelines/in/voice), [Saaras](https://docs.sarvam.ai/api/api-guides-tutorials/models/saaras) and [Bulbul](https://docs.sarvam.ai/api/api-guides-tutorials/models/bulbul).

## Scheduling rules and storage

Use four fixed, non-overlapping two-hour windows per technician. Seed 10 of the 12 positions and include one fully occupied window. Treat the waitlist as pre-approved for its listed windows. These are demo assumptions.

- Keep the original reservation until cancellation or a successful move. A no-answer stays unconfirmed and off the ready-to-dispatch list. Changing one's mind requires clarification before releasing a reservation.
- On cancellation or a move, select the oldest eligible waiting entry that matches the freed window and technician skill. If no one qualifies, leave the slot open. Record the reason either way.
- **PostgreSQL** owns customers, visits, technicians, waiting list, call responses and schedule. A transaction locks affected rows. Enforce uniqueness of active (technician, date, window) and active visit assignment. On conflict, reload availability and offer another option. Deduplicate repeated events by attempt and turn, keeping genuine repeated key presses.
- **MongoDB** stores variable-length transcripts, extracted JSON and decision history linked by visit and attempt ID. A failed document write can be retried by event ID without repeating the booking.

## Eight acceptance cases

These are expected results. Publish measured results after the implementation runs.

| Input | Required observable outcome |
| --- | --- |
| 7 | Save the wrong key, repeat the menu once, then escalate if still invalid. |
| No answer | Store the provider outcome, flag follow-up and leave the reservation unconfirmed. |
| 1, then “I will not be home” | Revoke readiness. Ask whether to cancel or move. Do not infer cancellation. |
| “After lunch, maybe” | Offer a concrete open window. Require approval or flag ambiguity. |
| Full slot | Offer the next compatible window without overwriting the original. |
| Burning smell | Interrupt collection and create an urgent handoff. Block routine dispatch. |
| Unknown total repair cost | Explain the price is unknown and hand off. Do not quote the inspection fee as the total. |
| “Do not call me again” | Persist suppression, end the call and verify that the next dial attempt is blocked. |

## Repository layout

```text
backend/
  app/
    agents/          calling.py, details.py, decision.py
    graph/           state, transitions and interrupt handling
    api/             sessions, schedule and webhooks
    services/        retrieval, scheduling, Groq, Sarvam and Twilio
    db/              PostgreSQL and MongoDB repositories
  data/              mock seed, bilingual FAQ, price list and examples.jsonl
  tests/             scenarios, database and provider contract tests
frontend/
  src/               components, API client and call state
docs/                plan, flow, results and demo notes
output/pdf/          one-page integration design
compose.yaml         local PostgreSQL and MongoDB
.env.example         names and safe placeholders only
README.md            setup, demo, design decisions, queries and trace links
```

Keep hand-written source files at or below 250 lines unless a specific exception is justified. Use one backend process and simple polling for the dashboard. No separate agent servers or vector database.

## Three-minute recording

| Time | Show |
| --- | --- |
| 0:00–0:15 | Seed counts, tomorrow's board and the verified-phone restriction. |
| 0:15–1:10 | A bilingual call, parsed JSON, read-back, confirmation and actual schedule update. |
| 1:10–1:40 | Cancel a visit, refill it and replay the same webhook. Show the unchanged booking count. |
| 1:40–2:10 | Urgent handoff, unknown price and all eight measured scenario results. |
| 2:10–2:40 | PostgreSQL schema and tomorrow's schedule query by technician. MongoDB saved document and human-handoff query. |
| 2:40–3:00 | Successful and failed LangSmith traces, flow diagram and [platform integration design](../output/pdf/visit-saathi-integration.pdf). |
