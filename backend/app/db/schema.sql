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
