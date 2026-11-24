CREATE TABLE IF NOT EXISTS knowledge_file (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    name text NOT NULL,
    body text NOT NULL,
    byte_size bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id),
    UNIQUE (account_id, name)
);

CREATE INDEX IF NOT EXISTS knowledge_file_body_search
    ON knowledge_file USING gin (to_tsvector('english', body));

-- A note belongs to one bot, or to nobody, which means it is shared by every bot of the account.
-- Existing notes were account-wide, so they stay shared (bot_id null) and nothing is lost.
ALTER TABLE knowledge_file ADD COLUMN IF NOT EXISTS bot_id uuid;

-- Safe to run again: the foreign key is added only while missing. It names the account too, so a
-- note cannot belong to a bot of another account.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'knowledge_file_bot_id_fkey'
    ) THEN
        ALTER TABLE knowledge_file ADD CONSTRAINT knowledge_file_bot_id_fkey
            FOREIGN KEY (bot_id, account_id) REFERENCES bot (id, account_id) ON DELETE CASCADE;
    END IF;
END
$$;

-- COMPAT(bots): the old rule of one name per account is replaced by one name per owner, and this
-- drop (safe to run again) is removed by the cleanup change once no database still has it.
ALTER TABLE knowledge_file DROP CONSTRAINT IF EXISTS knowledge_file_account_id_name_key;

-- A private note and a shared note may share a name, and so may two bots' private notes.
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_file_owner_name
    ON knowledge_file (
        account_id,
        COALESCE(bot_id, '00000000-0000-0000-0000-000000000000'::uuid),
        name
    );
