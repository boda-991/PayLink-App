-- Wallet + Ledger tables (FR-1, FR-3, FR-4, FR-5).
-- Run once after user.sql.
-- There is no balance column: balances are SUM(amount) from
-- ledger_entries, separated by balance_bucket.

CREATE TABLE wallets (
    wallet_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL UNIQUE REFERENCES users (user_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE wallet_top_ups (
    top_up_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wallet_id UUID NOT NULL REFERENCES wallets (wallet_id),
    requester_id UUID NOT NULL REFERENCES users (user_id),
    amount NUMERIC(19, 2) NOT NULL CHECK (amount > 0),
    method VARCHAR(20) NOT NULL CHECK (method IN ('card', 'agent_cash')),
    status VARCHAR(20) NOT NULL CHECK (status IN ('completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);

CREATE TABLE ledger_entries (
    entry_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wallet_id UUID NOT NULL REFERENCES wallets (wallet_id),
    entry_type VARCHAR(20) NOT NULL CHECK (
        entry_type IN (
            'topup',
            'hold',
            'release',
            'charge',
            'refund',
            'fee',
            'commission'
        )
    ),
    balance_bucket VARCHAR(20) NOT NULL CHECK (
        balance_bucket IN ('available', 'held')
    ),
    amount NUMERIC(19, 2) NOT NULL CHECK (amount <> 0),
    payment_id UUID,
    top_up_id UUID REFERENCES wallet_top_ups (top_up_id),
    refund_id UUID,
    commission_id UUID,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_wallet_top_ups_wallet_created_at
    ON wallet_top_ups (wallet_id, created_at DESC);

CREATE INDEX idx_ledger_entries_wallet_created_at
    ON ledger_entries (wallet_id, created_at DESC);