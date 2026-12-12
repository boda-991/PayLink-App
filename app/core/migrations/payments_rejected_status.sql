BEGIN;

DO $$
DECLARE
    old_constraint TEXT;
BEGIN
    SELECT conname INTO old_constraint
    FROM pg_constraint
    WHERE conrelid = 'payments'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%''initiated''%';

    IF old_constraint IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE payments DROP CONSTRAINT %I',
            old_constraint
        );
    END IF;
END $$;

ALTER TABLE payments
    ADD CONSTRAINT payments_status_check CHECK (
        status IN (
            'initiated',
            'funds_held',
            'sent_to_biller',
            'completed',
            'failed',
            'unknown',
            'refunded',
            'rejected'
        )
    );

COMMIT;