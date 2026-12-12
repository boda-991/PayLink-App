-- app/core/migrations/biller_catalog.sql
-- Biller Catalog tables for FR-6 and FR-7.
-- Run once after user.sql and wallet_ledger.sql.

CREATE TABLE billers (
    biller_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL UNIQUE,
    is_active BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE biller_services (
    service_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    biller_id UUID NOT NULL REFERENCES billers (biller_id),
    name VARCHAR(100) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    min_amount NUMERIC(18, 2) NOT NULL,
    max_amount NUMERIC(18, 2) NOT NULL,

    CONSTRAINT uq_biller_services_biller_name
        UNIQUE (biller_id, name),
    CONSTRAINT ck_biller_services_min_amount_positive
        CHECK (min_amount > 0),
    CONSTRAINT ck_biller_services_max_amount_positive
        CHECK (max_amount > 0),
    CONSTRAINT ck_biller_services_amount_range
        CHECK (min_amount <= max_amount)
);

CREATE TABLE service_input_fields (
    field_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    service_id UUID NOT NULL REFERENCES biller_services (service_id),
    field_name VARCHAR(80) NOT NULL,
    label VARCHAR(100) NOT NULL,
    is_required BOOLEAN NOT NULL DEFAULT true,
    validation_rule TEXT,

    CONSTRAINT uq_service_input_fields_service_field
        UNIQUE (service_id, field_name)
);

CREATE INDEX idx_biller_services_biller_id
    ON biller_services (biller_id);

CREATE INDEX idx_service_input_fields_service_id
    ON service_input_fields (service_id);