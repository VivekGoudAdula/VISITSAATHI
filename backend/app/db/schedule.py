"""All writes use the same transaction as the call response."""

from dataclasses import dataclass
from datetime import time

from psycopg import Connection

from ..services.extraction import WINDOWS


@dataclass
class Schedule:
    db: Connection
    visit_id: int

    def lock_day(self):
        # The caller already locked this visit. Serialize only the short scheduling
        # step across calls for the same day, never the conversation or a model call.
        visit = self.db.execute("""
            SELECT v.*, t.name AS technician FROM visits v
            JOIN technicians t ON t.id = v.technician_id WHERE v.id = %s
        """, (self.visit_id,)).fetchone()
        self.db.execute("SELECT pg_advisory_xact_lock(7123, %s)", (visit["visit_date"].toordinal(),))
        return visit

    def openings(self, visit):
        rows = self.db.execute("""
            SELECT t.id, t.name, v.slot_start
            FROM technicians t JOIN technician_skills s ON s.technician_id = t.id
            LEFT JOIN visits v ON v.technician_id = t.id AND v.visit_date = %s
                AND v.status <> 'cancelled' AND v.id <> %s
            WHERE s.appliance = %s
            ORDER BY (t.id = %s) DESC, t.id
        """, (visit["visit_date"], self.visit_id, visit["appliance"], visit["technician_id"])).fetchall()
        techs = {row["id"]: row["name"] for row in rows}
        busy = {(row["id"], row["slot_start"]) for row in rows}
        choices = {}
        for window in WINDOWS:
            start = time.fromisoformat(window[:5])
            for tech_id, name in techs.items():
                if (tech_id, start) not in busy:
                    choices[window] = {"technician_id": tech_id, "technician": name}
                    break
        return choices

    def assign(self, technician_id, slot):
        self.db.execute("""
            UPDATE visits SET technician_id = %s, slot_start = %s, status = 'scheduled'
            WHERE id = %s
        """, (technician_id, time.fromisoformat(slot[:5]), self.visit_id))

    def cancel(self):
        self.db.execute("UPDATE visits SET status = 'cancelled' WHERE id = %s", (self.visit_id,))

    def refill(self, visit):
        day, tech, start = visit["visit_date"], visit["technician_id"], visit["slot_start"]
        entry = self.db.execute("""
            SELECT w.id, w.customer_id, c.name, w.appliance
            FROM waiting_list w JOIN customers c ON c.id = w.customer_id
            JOIN technician_skills s ON s.appliance = w.appliance AND s.technician_id = %s
            WHERE w.assigned_visit_id IS NULL AND w.visit_date = %s AND w.slot_start = %s
              AND NOT c.do_not_call
            ORDER BY w.id LIMIT 1 FOR UPDATE OF w
        """, (tech, day, start)).fetchone()
        if not entry:
            return {"action": "open", "reason": "No eligible waitlist entry matched the freed slot."}

        reason = f"First eligible waitlist entry for {visit['technician']} at {start:%H:%M}."
        new_visit = self.db.execute("""
            INSERT INTO visits (customer_id, appliance, visit_date, technician_id, slot_start, status, reason)
            VALUES (%s, %s, %s, %s, %s, 'scheduled', %s) RETURNING id
        """, (entry["customer_id"], entry["appliance"], day, tech, start, reason)).fetchone()
        self.db.execute("UPDATE waiting_list SET assigned_visit_id = %s WHERE id = %s",
                        (new_visit["id"], entry["id"]))
        return {"action": "backfilled", "visit_id": new_visit["id"], "waitlist_id": entry["id"],
                "technician_id": tech, "slot_start": start.strftime("%H:%M"), "reason": reason}
