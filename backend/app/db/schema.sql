CREATE TABLE IF NOT EXISTS customers (
    id integer PRIMARY KEY,
    name text NOT NULL,
    do_not_call boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS technicians (
    id integer PRIMARY KEY,
    name text NOT NULL
);

CREATE TABLE IF NOT EXISTS visits (
    id integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers,
    appliance text NOT NULL,
    visit_date date NOT NULL,
    technician_id integer NOT NULL REFERENCES technicians,
    slot_start time NOT NULL,
    status text NOT NULL DEFAULT 'pending'
);

CREATE UNIQUE INDEX IF NOT EXISTS one_visit_per_slot
    ON visits (technician_id, visit_date, slot_start) WHERE status <> 'cancelled';

CREATE TABLE IF NOT EXISTS waiting_list (
    id integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers,
    appliance text NOT NULL,
    slot_start time NOT NULL
);

CREATE TABLE IF NOT EXISTS calls (
    id uuid PRIMARY KEY,
    visit_id integer NOT NULL REFERENCES visits,
    started_at timestamptz NOT NULL DEFAULT now(),
    closed boolean NOT NULL DEFAULT false
);

CREATE UNIQUE INDEX IF NOT EXISTS one_active_call ON calls (visit_id) WHERE NOT closed;

ALTER TABLE calls ADD COLUMN IF NOT EXISTS twilio_sid text UNIQUE;
ALTER TABLE calls ADD COLUMN IF NOT EXISTS phone_status text;
ALTER TABLE calls ADD COLUMN IF NOT EXISTS phone_language text;
ALTER TABLE calls ADD COLUMN IF NOT EXISTS phone_key text;

CREATE TABLE IF NOT EXISTS call_responses (
    call_id uuid REFERENCES calls,
    turn integer CHECK (turn >= 0),
    reply text,
    outcome text NOT NULL,
    route text NOT NULL,
    message text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    archived boolean NOT NULL DEFAULT false,
    PRIMARY KEY (call_id, turn)
);

-- Also upgrades an existing Agent 1 database without clearing history.
ALTER TABLE call_responses ADD COLUMN IF NOT EXISTS context jsonb NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS technician_skills (
    technician_id integer REFERENCES technicians,
    appliance text,
    PRIMARY KEY (technician_id, appliance)
);

-- Preserve seed IDs 1-10. New visits come from a separate sequence.
CREATE SEQUENCE IF NOT EXISTS new_visit_id START WITH 1001;
ALTER TABLE visits ALTER COLUMN id SET DEFAULT nextval('new_visit_id');
ALTER TABLE visits ADD COLUMN IF NOT EXISTS reason text;
ALTER TABLE waiting_list ADD COLUMN IF NOT EXISTS assigned_visit_id integer UNIQUE REFERENCES visits;
ALTER TABLE waiting_list ADD COLUMN IF NOT EXISTS visit_date date NOT NULL
    DEFAULT ((now() AT TIME ZONE 'Asia/Kolkata')::date + 1);

-- Held reservations protect slots but only scheduled visits are dispatchable.
CREATE OR REPLACE VIEW tomorrow_schedule AS
SELECT v.id AS visit_id, v.visit_date, v.technician_id, t.name AS technician,
       v.slot_start, v.slot_start + interval '2 hours' AS slot_end,
       c.name AS customer, v.appliance, v.reason
FROM visits v JOIN technicians t ON t.id = v.technician_id
JOIN customers c ON c.id = v.customer_id
WHERE v.status = 'scheduled'
  AND v.visit_date = (now() AT TIME ZONE 'Asia/Kolkata')::date + 1;
