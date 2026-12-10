-- Concurrency control for wallet top-ups.
-- Run once after wallet_ledger.sql.
--
-- Payments already store idempotency_key + request_hash with
-- UNIQUE (customer_id, idempotency_key). Top-ups need the same
-- database guarantee: the cache middleware alone cannot stop
-- two concurrent requests, because both can miss the cache
-- before either one stores its response.

ALTER TABLE wallet_top_ups
    ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(128),
    ADD COLUMN IF NOT EXISTS request_hash CHAR(64);

CREATE UNIQUE INDEX IF NOT EXISTS uq_wallet_top_ups_requester_key
    ON wallet_top_ups (requester_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;