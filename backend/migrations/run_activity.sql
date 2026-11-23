-- What a research run did, one line at a time, so the person can follow it while it works.
CREATE TABLE IF NOT EXISTS run_activity (
    id bigserial PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    run_id uuid NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    kind text NOT NULL,
    text text NOT NULL,
    url text,
    CONSTRAINT run_activity_kind_allowed
        CHECK (kind IN ('search', 'read', 'skipped', 'plan', 'write')),
    CONSTRAINT run_activity_run_account_fkey FOREIGN KEY (run_id, account_id)
        REFERENCES run (id, account_id) ON DELETE CASCADE
);

-- A table made before the plan and write lines keeps the old list, so the check is replaced
-- once. Safe to run again: it does nothing when the check already allows them.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'run_activity'::regclass
          AND conname = 'run_activity_kind_allowed'
          AND pg_get_constraintdef(oid) LIKE '%''plan''%'
          AND pg_get_constraintdef(oid) LIKE '%''write''%'
    ) THEN
        ALTER TABLE run_activity DROP CONSTRAINT IF EXISTS run_activity_kind_allowed;
        ALTER TABLE run_activity ADD CONSTRAINT run_activity_kind_allowed
            CHECK (kind IN ('search', 'read', 'skipped', 'plan', 'write'));
    END IF;
END
$$;

-- Which model did the work for the line, shown to the person as a short label.
ALTER TABLE run_activity ADD COLUMN IF NOT EXISTS model text;

CREATE INDEX IF NOT EXISTS run_activity_by_run ON run_activity (run_id, id);
