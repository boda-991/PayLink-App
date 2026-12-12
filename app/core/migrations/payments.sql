-- app/core/migrations/payments.sql
-- Payment table.
-- Run once after user.sql, wallet_ledger.sql,
-- and biller_catalog.sql.

CREATE TABLE payments (
    payment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_reference VARCHAR(64) NOT NULL UNIQUE,
    customer_id UUID NOT NULL REFERENCES users (user_id),
    wallet_id UUID NOT NULL REFERENCES wallets (wallet_id),
    service_id UUID NOT NULL
        REFERENCES biller_services (service_id),
    customer_reference VARCHAR(128) NOT NULL,
    input_values JSONB NOT NULL,
    amount NUMERIC(18, 2) NOT NULL CHECK (amount > 0),
    fee NUMERIC(18, 2) NOT NULL CHECK (fee >= 0),
    status VARCHAR(20) NOT NULL CHECK (
        status IN (
            'initiated',
            'funds_held',
            'sent_to_biller',
            'completed',
            'failed',
            'unknown',
            'refunded'
        )
    ),
    idempotency_key VARCHAR(128) NOT NULL,
    request_hash CHAR(64) NOT NULL,
    biller_reference VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    UNIQUE (customer_id, idempotency_key)
);

ALTER TABLE ledger_entries
    ADD CONSTRAINT fk_ledger_entries_payment
    FOREIGN KEY (payment_id)
    REFERENCES payments (payment_id);

CREATE INDEX idx_payments_customer_created_at
    ON payments (customer_id, created_at DESC);

CREATE INDEX idx_payments_status
    ON payments (status);

CREATE INDEX idx_payments_service_id
    ON payments (service_id);