CREATE TABLE IF NOT EXISTS schedule (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    -- A schedule belongs to one bot, and goes with it. It fires into the bot's current thread, so
    -- deleting a conversation clears thread_id and keeps the schedule.
    bot_id uuid NOT NULL,
    thread_id uuid,
    task text NOT NULL,
    when_text text NOT NULL,
    next_run_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id),
    CONSTRAINT schedule_bot_account_fkey FOREIGN KEY (bot_id, account_id)
        REFERENCES bot (id, account_id) ON DELETE CASCADE,
    CONSTRAINT schedule_thread_account_fkey FOREIGN KEY (thread_id, account_id)
        REFERENCES thread (id, account_id) ON DELETE SET NULL (thread_id)
);

CREATE INDEX IF NOT EXISTS schedule_next_run_at
    ON schedule (next_run_at)
    WHERE next_run_at IS NOT NULL;

CREATE INDEX IF NOT EXISTS schedule_bot_id ON schedule (bot_id);

-- A table made while bots were being introduced has the column without the rule. Safe to run
-- again: it does nothing once the column is required.
ALTER TABLE schedule ALTER COLUMN bot_id SET NOT NULL;
