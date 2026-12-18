-- Seed the three biller companies and their services.
-- Run this once after all migrations, on any database (new or existing).
-- It is safe to run more than once: existing rows are not duplicated.

INSERT INTO billers (biller_id, name, is_active)
SELECT gen_random_uuid(), 'ElectroCo', true
WHERE NOT EXISTS (SELECT 1 FROM billers WHERE name = 'ElectroCo');

INSERT INTO biller_services (service_id, biller_id, name, min_amount, max_amount, is_active)
SELECT gen_random_uuid(), b.biller_id, 'Electricity Bill', 5.00, 10000.00, true
FROM billers b
WHERE b.name = 'ElectroCo'
  AND NOT EXISTS (
    SELECT 1 FROM biller_services s
    WHERE s.biller_id = b.biller_id AND s.name = 'Electricity Bill'
  );

INSERT INTO service_input_fields (field_id, service_id, field_name, label, is_required, validation_rule)
SELECT gen_random_uuid(), s.service_id, 'meter_number', 'Meter Number', true, NULL
FROM biller_services s
JOIN billers b ON b.biller_id = s.biller_id
WHERE b.name = 'ElectroCo' AND s.name = 'Electricity Bill'
  AND NOT EXISTS (
    SELECT 1 FROM service_input_fields f
    WHERE f.service_id = s.service_id AND f.field_name = 'meter_number'
  );

INSERT INTO billers (biller_id, name, is_active)
SELECT gen_random_uuid(), 'AquaCo', true
WHERE NOT EXISTS (SELECT 1 FROM billers WHERE name = 'AquaCo');

INSERT INTO biller_services (service_id, biller_id, name, min_amount, max_amount, is_active)
SELECT gen_random_uuid(), b.biller_id, 'Water Bill', 5.00, 10000.00, true
FROM billers b
WHERE b.name = 'AquaCo'
  AND NOT EXISTS (
    SELECT 1 FROM biller_services s
    WHERE s.biller_id = b.biller_id AND s.name = 'Water Bill'
  );

INSERT INTO service_input_fields (field_id, service_id, field_name, label, is_required, validation_rule)
SELECT gen_random_uuid(), s.service_id, 'account_number', 'Account Number', true, NULL
FROM biller_services s
JOIN billers b ON b.biller_id = s.biller_id
WHERE b.name = 'AquaCo' AND s.name = 'Water Bill'
  AND NOT EXISTS (
    SELECT 1 FROM service_input_fields f
    WHERE f.service_id = s.service_id AND f.field_name = 'account_number'
  );

INSERT INTO billers (biller_id, name, is_active)
SELECT gen_random_uuid(), 'TopUpNet', true
WHERE NOT EXISTS (SELECT 1 FROM billers WHERE name = 'TopUpNet');

INSERT INTO biller_services (service_id, biller_id, name, min_amount, max_amount, is_active)
SELECT gen_random_uuid(), b.biller_id, 'Mobile Top-up', 5.00, 10000.00, true
FROM billers b
WHERE b.name = 'TopUpNet'
  AND NOT EXISTS (
    SELECT 1 FROM biller_services s
    WHERE s.biller_id = b.biller_id AND s.name = 'Mobile Top-up'
  );

INSERT INTO service_input_fields (field_id, service_id, field_name, label, is_required, validation_rule)
SELECT gen_random_uuid(), s.service_id, 'phone_number', 'Phone Number', true, NULL
FROM biller_services s
JOIN billers b ON b.biller_id = s.biller_id
WHERE b.name = 'TopUpNet' AND s.name = 'Mobile Top-up'
  AND NOT EXISTS (
    SELECT 1 FROM service_input_fields f
    WHERE f.service_id = s.service_id AND f.field_name = 'phone_number'
  );

UPDATE billers SET is_active = true
WHERE name IN ('ElectroCo', 'AquaCo', 'TopUpNet');

UPDATE biller_services s SET is_active = true
FROM billers b
WHERE b.biller_id = s.biller_id
  AND b.name IN ('ElectroCo', 'AquaCo', 'TopUpNet');
