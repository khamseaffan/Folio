-- A bot is one member of an account's team. Its conversation is its current thread.
CREATE TABLE IF NOT EXISTS bot (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    name text NOT NULL,
    job text NOT NULL DEFAULT '',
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

-- A table made before the heartbeat was removed has its two columns. Safe to run again: it does
-- nothing once they are gone. It refuses, and changes nothing, while any bot still has a value
-- in one of them, so no setting is lost without being seen.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'bot'
          AND column_name IN ('heartbeat_every_minutes', 'heartbeat_next_at')
    ) THEN
        IF EXISTS (
            SELECT 1 FROM bot
            WHERE heartbeat_every_minutes IS NOT NULL OR heartbeat_next_at IS NOT NULL
        ) THEN
            RAISE EXCEPTION
                'bot rows still hold a heartbeat setting; clear them by hand before this migration';
        END IF;
        DROP INDEX IF EXISTS bot_heartbeat_next_at;
        ALTER TABLE bot DROP COLUMN IF EXISTS heartbeat_every_minutes;
        ALTER TABLE bot DROP COLUMN IF EXISTS heartbeat_next_at;
    END IF;
END
$$;
