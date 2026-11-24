-- A bot is one member of an account's team. Its conversation is its current thread, and every
-- other thread of the bot is an older conversation.
CREATE TABLE IF NOT EXISTS bot (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    name text NOT NULL,
    job text NOT NULL DEFAULT '',
    heartbeat_every_minutes integer,
    heartbeat_next_at timestamptz,
    current_thread_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS bot_account_id_lower_name
    ON bot (account_id, lower(name));

CREATE INDEX IF NOT EXISTS bot_account_id_created_at
    ON bot (account_id, created_at);

-- COMPAT(bots): thread.bot_id stays nullable while old code can still insert a thread without
-- a bot; the cleanup change makes it NOT NULL once every service sets it.
-- Safe to run again: the foreign keys are added only while missing.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'thread_bot_id_fkey'
    ) THEN
        ALTER TABLE thread ADD CONSTRAINT thread_bot_id_fkey
            FOREIGN KEY (bot_id) REFERENCES bot (id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'bot_current_thread_id_fkey'
    ) THEN
        ALTER TABLE bot ADD CONSTRAINT bot_current_thread_id_fkey
            FOREIGN KEY (current_thread_id) REFERENCES thread (id) ON DELETE SET NULL;
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS thread_bot_id ON thread (bot_id);

-- COMPAT(bots): backfill step 1. An account with no bot gets the default bot, Folio.
INSERT INTO bot (account_id, name)
SELECT a.id, 'Folio'
FROM account a
WHERE NOT EXISTS (SELECT 1 FROM bot b WHERE b.account_id = a.id);

-- COMPAT(bots): backfill step 2, and the adoption of a thread that old code made without a bot.
-- Only threads with no bot are touched, and they become older conversations of the default
-- (oldest) bot, never its current thread.
UPDATE thread t
SET bot_id = (
    SELECT b.id
    FROM bot b
    WHERE b.account_id = t.account_id
    ORDER BY b.created_at ASC, b.id ASC
    LIMIT 1
)
WHERE t.bot_id IS NULL;

-- COMPAT(bots): backfill step 3. A bot with no current thread gets a fresh one, named for it.
DO $$
DECLARE
    pending record;
    made uuid;
BEGIN
    FOR pending IN
        SELECT id, account_id, name FROM bot WHERE current_thread_id IS NULL FOR UPDATE
    LOOP
        INSERT INTO thread (account_id, name, bot_id)
        VALUES (pending.account_id, pending.name, pending.id)
        RETURNING id INTO made;
        UPDATE bot SET current_thread_id = made WHERE id = pending.id;
    END LOOP;
END
$$;

-- The tick finds the bots whose heartbeat is due.
CREATE INDEX IF NOT EXISTS bot_heartbeat_next_at
    ON bot (heartbeat_next_at)
    WHERE heartbeat_every_minutes IS NOT NULL;
