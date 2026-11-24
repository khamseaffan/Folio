CREATE TABLE IF NOT EXISTS run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    thread_id uuid,
    schedule_id uuid,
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
        kind IN ('research', 'schedule', 'browser', 'web', 'handoff', 'heartbeat')
    ),
    CONSTRAINT run_status_allowed CHECK (
        status IN ('queued', 'working', 'waiting', 'ready', 'failed', 'cancelled', 'dead')
    ),
    CONSTRAINT run_thread_account_fkey FOREIGN KEY (thread_id, account_id)
        REFERENCES thread (id, account_id) ON DELETE SET NULL (thread_id),
    CONSTRAINT run_schedule_account_fkey FOREIGN KEY (schedule_id, account_id)
        REFERENCES schedule (id, account_id) ON DELETE SET NULL (schedule_id)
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

-- COMPAT(bots): both bot columns stay nullable while old code can still insert a run without
-- one. A bot's deletion clears the tag and keeps the run. depth counts the handoffs a run came
-- through; old code leaves the default.
ALTER TABLE run ADD COLUMN IF NOT EXISTS bot_id uuid;
ALTER TABLE run ADD COLUMN IF NOT EXISTS from_bot_id uuid;
ALTER TABLE run ADD COLUMN IF NOT EXISTS depth integer NOT NULL DEFAULT 0;

-- Safe to run again: each foreign key is added only while missing.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'run_bot_account_fkey') THEN
        ALTER TABLE run ADD CONSTRAINT run_bot_account_fkey
            FOREIGN KEY (bot_id, account_id) REFERENCES bot (id, account_id)
            ON DELETE SET NULL (bot_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'run_from_bot_account_fkey') THEN
        ALTER TABLE run ADD CONSTRAINT run_from_bot_account_fkey
            FOREIGN KEY (from_bot_id, account_id) REFERENCES bot (id, account_id)
            ON DELETE SET NULL (from_bot_id);
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS run_bot_id ON run (bot_id);

-- COMPAT(bots): backfill. The cleanup change removes it once no row lacks its bot.
-- A run with no bot gets the bot of its thread. A run whose thread is gone gets the default
-- bot only when it is older than that bot, so it dates from before bots. A run of a deleted
-- bot also has no thread and no bot, but it is newer, and it keeps its cleared tag.
UPDATE run r
SET bot_id = owner.bot_id
FROM (
    SELECT ru.id,
           COALESCE(
               (
                   SELECT t.bot_id FROM thread t
                   WHERE t.id = ru.thread_id AND t.account_id = ru.account_id
               ),
               (
                   SELECT d.id FROM bot d
                   WHERE d.account_id = ru.account_id
                     AND ru.created_at <= d.created_at
                     AND d.id = (
                         SELECT f.id FROM bot f
                         WHERE f.account_id = ru.account_id
                         ORDER BY f.created_at ASC, f.id ASC
                         LIMIT 1
                     )
               )
           ) AS bot_id
    FROM run ru
    WHERE ru.bot_id IS NULL
) owner
WHERE r.id = owner.id
  AND owner.bot_id IS NOT NULL;

-- A table made before bots keeps the old list of kinds, so the check is replaced once. Safe to
-- run again: it does nothing when the check already allows handoff and heartbeat runs.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'run'::regclass
          AND conname = 'run_kind_allowed'
          AND pg_get_constraintdef(oid) LIKE '%''handoff''%'
          AND pg_get_constraintdef(oid) LIKE '%''heartbeat''%'
    ) THEN
        ALTER TABLE run DROP CONSTRAINT IF EXISTS run_kind_allowed;
        ALTER TABLE run ADD CONSTRAINT run_kind_allowed CHECK (
            kind IN ('research', 'schedule', 'browser', 'web', 'handoff', 'heartbeat')
        );
    END IF;
END
$$;

-- What a bot received by handoff in the last hour is counted for its limit.
CREATE INDEX IF NOT EXISTS run_handoff_by_bot
    ON run (bot_id, created_at)
    WHERE kind = 'handoff';

-- A bot's acting heartbeat wakes in the last day are counted for its limit.
CREATE INDEX IF NOT EXISTS run_heartbeat_by_bot
    ON run (bot_id, created_at)
    WHERE kind = 'heartbeat';
