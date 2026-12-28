-- Fictional records, deliberately without phone numbers.
INSERT INTO customers (id, name) VALUES
    (1, 'Asha'), (2, 'Ravi'), (3, 'Meera'), (4, 'Adil'), (5, 'Priya'),
    (6, 'Rohan'), (7, 'Nisha'), (8, 'Amit'), (9, 'Sana'), (10, 'Kabir'),
    (11, 'Isha'), (12, 'Raj'), (13, 'Arjun'), (14, 'Neha')
ON CONFLICT (id) DO NOTHING;

INSERT INTO technicians VALUES (1, 'Vikram'), (2, 'Suman'), (3, 'Arif')
ON CONFLICT (id) DO NOTHING;

INSERT INTO technician_skills VALUES
    (1, 'Refrigerator'), (1, 'Washer'), (1, 'Microwave'),
    (2, 'Refrigerator'), (2, 'Washer'), (2, 'Microwave'),
    (3, 'AC'), (3, 'Refrigerator')
ON CONFLICT DO NOTHING;

INSERT INTO visits (id, customer_id, appliance, visit_date, technician_id, slot_start)
SELECT id, id, appliance, (now() AT TIME ZONE 'Asia/Kolkata')::date + 1, tech, slot::time
FROM (VALUES
    (1, 'Refrigerator', 1, '14:00'), (2, 'Washer', 2, '09:00'),
    (3, 'AC', 3, '09:00'), (4, 'Washer', 1, '09:00'),
    (5, 'Refrigerator', 2, '11:00'), (6, 'AC', 3, '11:00'),
    (7, 'Microwave', 1, '11:00'), (8, 'Washer', 2, '14:00'),
    (9, 'AC', 3, '16:00'), (10, 'Microwave', 1, '16:00')
) AS seed(id, appliance, tech, slot)
ON CONFLICT (id) DO NOTHING;

INSERT INTO waiting_list (id, customer_id, appliance, slot_start) VALUES
    (1, 11, 'Washer', '09:00'), (2, 12, 'Refrigerator', '14:00'),
    (3, 13, 'AC', '11:00'), (4, 14, 'Microwave', '16:00')
ON CONFLICT (id) DO NOTHING;

-- Keep an untouched mock board current across restarts. Never move a worked visit.
WITH refreshed AS (
    UPDATE visits SET visit_date = (now() AT TIME ZONE 'Asia/Kolkata')::date + 1
    WHERE id BETWEEN 1 AND 10 AND status = 'pending'
      AND visit_date <= (now() AT TIME ZONE 'Asia/Kolkata')::date
      AND NOT EXISTS (SELECT 1 FROM calls)
      AND NOT EXISTS (SELECT 1 FROM visits WHERE status <> 'pending' OR id > 10)
    RETURNING visit_date
)
UPDATE waiting_list SET visit_date = (SELECT visit_date FROM refreshed LIMIT 1)
WHERE id BETWEEN 1 AND 4 AND assigned_visit_id IS NULL AND EXISTS (SELECT 1 FROM refreshed);
