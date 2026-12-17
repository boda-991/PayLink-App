ALTER TABLE payments
    ADD COLUMN IF NOT EXISTS agent_id UUID REFERENCES users (user_id),
    ADD COLUMN IF NOT EXISTS commission_rate NUMERIC(7, 6) CHECK (commission_rate BETWEEN 0 AND 1),
    ADD COLUMN IF NOT EXISTS failure_reason TEXT;

CREATE TABLE IF NOT EXISTS p4_payment_authorizations (
    authorization_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID NOT NULL REFERENCES users (user_id),
    agent_id UUID NOT NULL REFERENCES users (user_id),
    service_id UUID NOT NULL REFERENCES biller_services (service_id),
    amount NUMERIC(18, 2) NOT NULL CHECK (amount > 0),
    input_values JSONB NOT NULL,
    approved_total NUMERIC(19, 2) NOT NULL CHECK (approved_total >= amount),
    expires_at TIMESTAMPTZ NOT NULL DEFAULT now() + interval '5 minutes',
    CHECK (customer_id <> agent_id)
);

CREATE TABLE IF NOT EXISTS p4_fee_policy (
    singleton BOOLEAN PRIMARY KEY CHECK (singleton),
    policy JSONB NOT NULL CHECK (jsonb_typeof(policy) = 'object')
);

CREATE TABLE IF NOT EXISTS p4_audit (
    audit_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    reason TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agent_commissions (
    commission_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id UUID NOT NULL UNIQUE REFERENCES payments (payment_id),
    agent_id UUID NOT NULL REFERENCES users (user_id),
    amount NUMERIC(19, 2) NOT NULL CHECK (amount > 0)
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'p4_ledger_commission_fk'
                   AND conrelid = 'ledger_entries'::regclass) THEN
        ALTER TABLE ledger_entries ADD CONSTRAINT p4_ledger_commission_fk
            FOREIGN KEY (commission_id) REFERENCES agent_commissions (commission_id);
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS notifications (
    notification_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id UUID NOT NULL REFERENCES payments (payment_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('PaymentCompleted', 'PaymentFailed')),
    channel TEXT NOT NULL CHECK (channel IN ('sms', 'push', 'email')),
    destination TEXT NOT NULL,
    message TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 4),
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'delivered', 'undelivered')),
    due_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error TEXT,
    UNIQUE (payment_id, outcome, channel)
);

CREATE INDEX IF NOT EXISTS p4_notification_due
    ON notifications (due_at, notification_id) WHERE state = 'pending';
