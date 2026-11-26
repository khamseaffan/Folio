CREATE TABLE IF NOT EXISTS usage (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid REFERENCES account (id) ON DELETE SET NULL,
    email text NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    provider text NOT NULL,
    model text NOT NULL,
    input_tokens bigint,
    output_tokens bigint,
    total_tokens bigint,
    expected_cost numeric,
    usage_missing boolean NOT NULL,
    message_id uuid,
    run_id uuid,
    operation text NOT NULL,
    estimated boolean NOT NULL DEFAULT false,
    CONSTRAINT usage_email_lowercase CHECK (email = lower(email)),
    CONSTRAINT usage_operation_allowed CHECK (
        operation IN ('chat', 'research', 'schedule', 'transcription', 'browser')
    ),
    CONSTRAINT usage_message_account_fkey FOREIGN KEY (message_id, account_id)
        REFERENCES message (id, account_id) ON DELETE SET NULL (message_id)
);

-- A table made before this column existed gets it here.
ALTER TABLE usage ADD COLUMN IF NOT EXISTS estimated boolean NOT NULL DEFAULT false;

CREATE INDEX IF NOT EXISTS usage_email
    ON usage (email);

CREATE INDEX IF NOT EXISTS usage_account_id_at
    ON usage (account_id, at)
    WHERE account_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS usage_account_id_provider_model
    ON usage (account_id, provider, model);

-- A usage row names the bot it was spent for, where that is known, and keeps the row when the
-- bot is deleted. Rows from before bots stay null.
ALTER TABLE usage ADD COLUMN IF NOT EXISTS bot_id uuid;

-- Safe to run again: the foreign key is added only while missing.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'usage_bot_account_fkey') THEN
        ALTER TABLE usage ADD CONSTRAINT usage_bot_account_fkey
            FOREIGN KEY (bot_id, account_id) REFERENCES bot (id, account_id)
            ON DELETE SET NULL (bot_id);
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS usage_bot_id ON usage (bot_id) WHERE bot_id IS NOT NULL;

-- A table made before the heartbeat was removed still allows its operation. Safe to run again: it
-- does nothing once the check no longer names it. It refuses, and changes nothing, while any usage
-- row still has that operation.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'usage'::regclass
          AND conname = 'usage_operation_allowed'
          AND pg_get_constraintdef(oid) LIKE '%''heartbeat''%'
    ) THEN
        IF EXISTS (SELECT 1 FROM usage WHERE operation = 'heartbeat') THEN
            RAISE EXCEPTION 'usage rows still have the operation heartbeat; remove them by hand first';
        END IF;
        ALTER TABLE usage DROP CONSTRAINT usage_operation_allowed;
        ALTER TABLE usage ADD CONSTRAINT usage_operation_allowed CHECK (
            operation IN ('chat', 'research', 'schedule', 'transcription', 'browser')
        );
    END IF;
END
$$;
