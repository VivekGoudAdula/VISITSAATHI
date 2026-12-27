# Agent 3 verification

The [dispatch tests](../backend/tests/test_dispatch.py) run the FastAPI endpoints against isolated PostgreSQL and MongoDB data. The eight cases below use one seeded day with ten held reservations. Input comes from the text simulator in local mode.

| Case | Customer input | Observed result |
| --- | --- | --- |
| 1 | Presses 7 | Saved `wrong_key` and repeated the menu. |
| 2 | Does not answer | Recorded `no_answer` and held the reservation for another attempt. |
| 3 | Presses 1, then says “Actually, I will not be home” | Asked the customer to cancel or reschedule. The reservation stayed in place. |
| 4 | “Come sometime after lunch, maybe” | Asked for a specific window and left the preferred slot empty. |
| 5 | Requests the full 09:00–11:00 window for visit 5 | Offered 14:00–16:00 and waited for explicit approval. |
| 6 | Reports a burning smell | Paused dispatch and put the triggering message at the top of the human queue. |
| 7 | “How much will the repair cost?” | Sent the question for human review without quoting the inspection fee. |
| 8 | “Do not call me again” | Saved the opt-out and rejected a second call attempt with HTTP 409. |

No visit in this run was ready to dispatch. The human queue contained visits 6 and 7 in priority order. The other two seeded visits had no calls.

## Scheduling checks

The following scenarios each start with a fresh database fixture.

- **Approved move.** Asha accepted 16:00–18:00 with Suman after requesting a full window. Raj filled Vikram’s 14:00–16:00 slot. Repeating the approval left exactly two scheduled visits.
- **Stale offer.** Another customer took the proposed 14:00–16:00 opening. The agent rechecked availability, offered 16:00–18:00 and kept the original reservation when the customer declined.
- **Concurrent requests.** Two washer repairs competed for the last compatible 16:00–18:00 slot. One moved, one went to review and Isha took the vacated 09:00–11:00 slot. A direct duplicate write also failed the PostgreSQL uniqueness check.
- **Repeated cancellation.** Replaying a cancellation and rerunning initialization left one replacement and three waiting customers. A second cancellation with no eligible match left the slot open.

## Reproduce

From the repository root with the Python environment installed, run the following in PowerShell.

```powershell
docker compose up -d --wait
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -v tests/test_dispatch.py
```

These tests exercise the three agents, scheduling transactions and transcript storage. They make no external phone or model requests.
