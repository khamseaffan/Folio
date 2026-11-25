CREATE TABLE IF NOT EXISTS knowledge_file (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    -- A note belongs to one bot, or to nobody, which means it is shared by every bot of the
    -- account. The key names the account too, so a note cannot belong to a bot of another account.
    bot_id uuid,
    name text NOT NULL,
    body text NOT NULL,
    byte_size bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id),
    CONSTRAINT knowledge_file_bot_id_fkey FOREIGN KEY (bot_id, account_id)
        REFERENCES bot (id, account_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS knowledge_file_body_search
    ON knowledge_file USING gin (to_tsvector('english', body));

-- A private note and a shared note may share a name, and so may two bots' private notes.
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_file_owner_name
    ON knowledge_file (
        account_id,
        COALESCE(bot_id, '00000000-0000-0000-0000-000000000000'::uuid),
        name
    );
