CREATE TABLE IF NOT EXISTS message (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    thread_id uuid NOT NULL,
    run_id uuid,
    role text NOT NULL,
    kind text NOT NULL,
    body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id),
    CONSTRAINT message_thread_account_fkey FOREIGN KEY (thread_id, account_id)
        REFERENCES thread (id, account_id) ON DELETE CASCADE,
    CONSTRAINT message_role_allowed CHECK (role IN ('person', 'assistant')),
    CONSTRAINT message_kind_allowed CHECK (
        kind IN (
            'chat', 'question', 'result', 'failure', 'handoff_in', 'handoff_out', 'heartbeat'
        )
    )
);

CREATE INDEX IF NOT EXISTS message_thread_id_created_at
    ON message (thread_id, created_at);

-- The other bot's name at the time of a handoff line, so it survives a rename or a delete.
-- COMPAT(bots): nullable, because every other line and every row of old code names no peer.
ALTER TABLE message ADD COLUMN IF NOT EXISTS peer_name text;

-- A table made before bots keeps the old list of kinds, so the check is replaced once. Safe to
-- run again: it does nothing when the check already allows the handoff and heartbeat lines.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'message'::regclass
          AND conname = 'message_kind_allowed'
          AND pg_get_constraintdef(oid) LIKE '%''handoff_in''%'
          AND pg_get_constraintdef(oid) LIKE '%''handoff_out''%'
          AND pg_get_constraintdef(oid) LIKE '%''heartbeat''%'
    ) THEN
        ALTER TABLE message DROP CONSTRAINT IF EXISTS message_kind_allowed;
        ALTER TABLE message ADD CONSTRAINT message_kind_allowed CHECK (
            kind IN (
                'chat', 'question', 'result', 'failure', 'handoff_in', 'handoff_out', 'heartbeat'
            )
        );
    END IF;
END
$$;
