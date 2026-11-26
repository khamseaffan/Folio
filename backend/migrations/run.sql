CREATE TABLE IF NOT EXISTS run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    thread_id uuid,
    schedule_id uuid,
    -- The bot the run belongs to, and the bot that handed it over, if any. A bot's deletion clears
    -- the tag and keeps the run. depth counts the handoffs a run came through.
    bot_id uuid,
    from_bot_id uuid,
    depth integer NOT NULL DEFAULT 0,
    kind text NOT NULL,
    status text NOT NULL,
    task text NOT NULL,
    question text,
    work_ms integer NOT NULL DEFAULT 0,
    attempt_count integer NOT NULL DEFAULT 0,
    delivered_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    UNIQUE (id, account_id),
    CONSTRAINT run_kind_allowed CHECK (
        kind IN ('research', 'schedule', 'browser', 'web', 'handoff')
    ),
    CONSTRAINT run_status_allowed CHECK (
        status IN ('queued', 'working', 'waiting', 'ready', 'failed', 'cancelled', 'dead')
    ),
    CONSTRAINT run_thread_account_fkey FOREIGN KEY (thread_id, account_id)
        REFERENCES thread (id, account_id) ON DELETE SET NULL (thread_id),
    CONSTRAINT run_schedule_account_fkey FOREIGN KEY (schedule_id, account_id)
        REFERENCES schedule (id, account_id) ON DELETE SET NULL (schedule_id),
    CONSTRAINT run_bot_account_fkey FOREIGN KEY (bot_id, account_id)
        REFERENCES bot (id, account_id) ON DELETE SET NULL (bot_id),
    CONSTRAINT run_from_bot_account_fkey FOREIGN KEY (from_bot_id, account_id)
        REFERENCES bot (id, account_id) ON DELETE SET NULL (from_bot_id)
);

-- A table made before this column existed gets it here.
ALTER TABLE run ADD COLUMN IF NOT EXISTS started_at timestamptz;
ALTER TABLE run ADD COLUMN IF NOT EXISTS plan text;

CREATE INDEX IF NOT EXISTS run_status_queued
    ON run (status)
    WHERE status = 'queued';

CREATE UNIQUE INDEX IF NOT EXISTS run_one_in_flight_per_schedule
    ON run (schedule_id)
    WHERE schedule_id IS NOT NULL AND status IN ('queued', 'working', 'waiting');

-- The two keys that waited for this table. Each is added once.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'message_run_account_fkey') THEN
        ALTER TABLE message ADD CONSTRAINT message_run_account_fkey
            FOREIGN KEY (run_id, account_id) REFERENCES run (id, account_id)
            ON DELETE SET NULL (run_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'usage_run_account_fkey') THEN
        ALTER TABLE usage ADD CONSTRAINT usage_run_account_fkey
            FOREIGN KEY (run_id, account_id) REFERENCES run (id, account_id)
            ON DELETE SET NULL (run_id);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS run_bot_id ON run (bot_id);

-- What a bot received by handoff in the last hour is counted for its limit.
CREATE INDEX IF NOT EXISTS run_handoff_by_bot
    ON run (bot_id, created_at)
    WHERE kind = 'handoff';

-- A table made before the heartbeat was removed still allows its run kind. Safe to run again: it
-- does nothing once the check no longer names it. It refuses, and changes nothing, while any run
-- still has that kind.
DROP INDEX IF EXISTS run_heartbeat_by_bot;
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'run'::regclass
          AND conname = 'run_kind_allowed'
          AND pg_get_constraintdef(oid) LIKE '%''heartbeat''%'
    ) THEN
        IF EXISTS (SELECT 1 FROM run WHERE kind = 'heartbeat') THEN
            RAISE EXCEPTION 'run rows still have the kind heartbeat; remove them by hand first';
        END IF;
        ALTER TABLE run DROP CONSTRAINT run_kind_allowed;
        ALTER TABLE run ADD CONSTRAINT run_kind_allowed CHECK (
            kind IN ('research', 'schedule', 'browser', 'web', 'handoff')
        );
    END IF;
END
$$;
