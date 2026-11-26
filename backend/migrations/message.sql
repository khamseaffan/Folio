CREATE TABLE IF NOT EXISTS message (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    thread_id uuid NOT NULL,
    run_id uuid,
    role text NOT NULL,
    kind text NOT NULL,
    body text NOT NULL,
    -- The other bot's name at the time of a handoff line, so it survives a rename or a delete.
    peer_name text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id),
    CONSTRAINT message_thread_account_fkey FOREIGN KEY (thread_id, account_id)
        REFERENCES thread (id, account_id) ON DELETE CASCADE,
    CONSTRAINT message_role_allowed CHECK (role IN ('person', 'assistant')),
    CONSTRAINT message_kind_allowed CHECK (
        kind IN (
            'chat', 'question', 'result', 'failure', 'handoff_in', 'handoff_out', 'plan_card'
        )
    )
);

CREATE INDEX IF NOT EXISTS message_thread_id_created_at
    ON message (thread_id, created_at);

-- A table made before plan cards keeps the old list of kinds, so the check is replaced once. Safe
-- to run again: it does nothing when the check already allows the plan card kind.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'message'::regclass
          AND conname = 'message_kind_allowed'
          AND pg_get_constraintdef(oid) NOT LIKE '%''plan_card''%'
    ) THEN
        ALTER TABLE message DROP CONSTRAINT message_kind_allowed;
        ALTER TABLE message ADD CONSTRAINT message_kind_allowed CHECK (
            kind IN (
                'chat', 'question', 'result', 'failure', 'handoff_in', 'handoff_out', 'heartbeat',
                'plan_card'
            )
        );
    END IF;
END
$$;

-- A table made before the heartbeat was removed still allows its kind. Safe to run again: it does
-- nothing once the check no longer names it. It refuses, and changes nothing, while any message
-- still has that kind.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'message'::regclass
          AND conname = 'message_kind_allowed'
          AND pg_get_constraintdef(oid) LIKE '%''heartbeat''%'
    ) THEN
        IF EXISTS (SELECT 1 FROM message WHERE kind = 'heartbeat') THEN
            RAISE EXCEPTION 'message rows still have the kind heartbeat; remove them by hand first';
        END IF;
        ALTER TABLE message DROP CONSTRAINT message_kind_allowed;
        ALTER TABLE message ADD CONSTRAINT message_kind_allowed CHECK (
            kind IN (
                'chat', 'question', 'result', 'failure', 'handoff_in', 'handoff_out', 'plan_card'
            )
        );
    END IF;
END
$$;
