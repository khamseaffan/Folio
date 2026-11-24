CREATE TABLE IF NOT EXISTS schedule (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    thread_id uuid NOT NULL,
    task text NOT NULL,
    when_text text NOT NULL,
    next_run_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id),
    CONSTRAINT schedule_thread_account_fkey FOREIGN KEY (thread_id, account_id)
        REFERENCES thread (id, account_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS schedule_next_run_at
    ON schedule (next_run_at)
    WHERE next_run_at IS NOT NULL;

-- A schedule belongs to one bot, and goes with it. COMPAT(bots): nullable while old code can
-- still insert a schedule without a bot; the cleanup change makes it NOT NULL.
ALTER TABLE schedule ADD COLUMN IF NOT EXISTS bot_id uuid;

-- Safe to run again: the foreign key is added only while missing.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'schedule_bot_account_fkey'
    ) THEN
        ALTER TABLE schedule ADD CONSTRAINT schedule_bot_account_fkey
            FOREIGN KEY (bot_id, account_id) REFERENCES bot (id, account_id)
            ON DELETE CASCADE;
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS schedule_bot_id ON schedule (bot_id);

-- COMPAT(bots): the cleanup removes schedule.thread_id; a schedule fires into its bot's current
-- thread, so deleting a conversation must not delete the schedule. The thread key now clears
-- the column instead of cascading. Safe to run again: the key is replaced only while it cascades.
ALTER TABLE schedule ALTER COLUMN thread_id DROP NOT NULL;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'schedule_thread_account_fkey'
          AND pg_get_constraintdef(oid) LIKE '%ON DELETE CASCADE%'
    ) THEN
        ALTER TABLE schedule DROP CONSTRAINT schedule_thread_account_fkey;
        ALTER TABLE schedule ADD CONSTRAINT schedule_thread_account_fkey
            FOREIGN KEY (thread_id, account_id) REFERENCES thread (id, account_id)
            ON DELETE SET NULL (thread_id);
    END IF;
END
$$;

-- COMPAT(bots): backfill. The cleanup change removes it once no row lacks its bot.
-- A schedule with no bot gets the bot of its thread (the default bot when the thread has none),
-- and is repointed to that bot's current thread, because a schedule fires into its bot's
-- conversation. Only schedules with no bot are touched, so a second run changes nothing.
UPDATE schedule s
SET bot_id = owner.bot_id,
    thread_id = COALESCE(owner.current_thread_id, s.thread_id)
FROM (
    SELECT sc.id, b.id AS bot_id, b.current_thread_id
    FROM schedule sc
    JOIN thread t ON t.id = sc.thread_id AND t.account_id = sc.account_id
    JOIN bot b ON b.account_id = sc.account_id
        AND b.id = COALESCE(
            t.bot_id,
            (
                SELECT d.id FROM bot d
                WHERE d.account_id = sc.account_id
                ORDER BY d.created_at ASC, d.id ASC
                LIMIT 1
            )
        )
    WHERE sc.bot_id IS NULL
) owner
WHERE s.id = owner.id;

-- COMPAT(bots): the cleanup removes this with the rest of the backfill. Old code deleted a thread
-- that had a schedule by cascade; the key now clears thread_id instead, so such a schedule is
-- left with neither a bot nor a thread and can never fire. It runs after the adoption above, so
-- a schedule that still has a thread was given its bot first and is never removed. Safe to run
-- again: a second run finds no such row.
DELETE FROM schedule WHERE bot_id IS NULL AND thread_id IS NULL;
