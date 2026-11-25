CREATE TABLE IF NOT EXISTS thread (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    name text NOT NULL DEFAULT 'New thread',
    summary text,
    -- The bot the thread belongs to. Its key is added by bot.sql, because a bot also points to
    -- its current thread.
    bot_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id)
);

CREATE INDEX IF NOT EXISTS thread_account_id_created_at
    ON thread (account_id, created_at);

-- A table made while bots were being introduced has the column without the rule. Safe to run
-- again: it does nothing once the column is required.
ALTER TABLE thread ALTER COLUMN bot_id SET NOT NULL;
