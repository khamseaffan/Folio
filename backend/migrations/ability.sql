CREATE TABLE IF NOT EXISTS ability (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    name text NOT NULL,
    body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ability_account_id
    ON ability (account_id);

-- An ability belongs to one bot, or to nobody, which means it is shared by every bot of the
-- account. Existing abilities were account-wide, so they stay shared (bot_id null).
ALTER TABLE ability ADD COLUMN IF NOT EXISTS bot_id uuid;

-- Safe to run again: the foreign key is added only while missing.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ability_bot_id_fkey'
    ) THEN
        ALTER TABLE ability ADD CONSTRAINT ability_bot_id_fkey
            FOREIGN KEY (bot_id, account_id) REFERENCES bot (id, account_id) ON DELETE CASCADE;
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS ability_account_id_bot_id
    ON ability (account_id, bot_id);
