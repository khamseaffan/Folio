-- A bot is one member of an account's team. Its conversation is its current thread, and every
-- other thread of the bot is an older conversation.
CREATE TABLE IF NOT EXISTS bot (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    name text NOT NULL,
    job text NOT NULL DEFAULT '',
    heartbeat_every_minutes integer,
    heartbeat_next_at timestamptz,
    current_thread_id uuid REFERENCES thread (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS bot_account_id_lower_name
    ON bot (account_id, lower(name));

CREATE INDEX IF NOT EXISTS bot_account_id_created_at
    ON bot (account_id, created_at);

-- Safe to run again: the key is added only while missing. A thread cannot name its bot in its own
-- table, because a bot also points to its current thread.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'thread_bot_id_fkey'
    ) THEN
        ALTER TABLE thread ADD CONSTRAINT thread_bot_id_fkey
            FOREIGN KEY (bot_id) REFERENCES bot (id) ON DELETE CASCADE;
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS thread_bot_id ON thread (bot_id);

-- The tick finds the bots whose heartbeat is due.
CREATE INDEX IF NOT EXISTS bot_heartbeat_next_at
    ON bot (heartbeat_next_at)
    WHERE heartbeat_every_minutes IS NOT NULL;
