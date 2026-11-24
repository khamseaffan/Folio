CREATE TABLE IF NOT EXISTS report (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    thread_id uuid,
    run_id uuid NOT NULL,
    name text NOT NULL,
    question text NOT NULL,
    body text NOT NULL,
    stop_note text NOT NULL,
    status text NOT NULL DEFAULT 'ready',
    content_type text NOT NULL DEFAULT 'text/markdown',
    byte_size bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, account_id),
    UNIQUE (run_id),
    CONSTRAINT report_status_allowed CHECK (status = 'ready'),
    CONSTRAINT report_thread_account_fkey FOREIGN KEY (thread_id, account_id)
        REFERENCES thread (id, account_id) ON DELETE SET NULL (thread_id),
    CONSTRAINT report_run_account_fkey FOREIGN KEY (run_id, account_id)
        REFERENCES run (id, account_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS report_account_id_created_at
    ON report (account_id, created_at);

-- A report is tagged with the bot that wrote it, and outlives it with the tag cleared.
-- COMPAT(bots): nullable while old code can still insert a report without a bot.
ALTER TABLE report ADD COLUMN IF NOT EXISTS bot_id uuid;

-- Safe to run again: the foreign key is added only while missing.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'report_bot_account_fkey') THEN
        ALTER TABLE report ADD CONSTRAINT report_bot_account_fkey
            FOREIGN KEY (bot_id, account_id) REFERENCES bot (id, account_id)
            ON DELETE SET NULL (bot_id);
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS report_bot_id ON report (bot_id);

-- COMPAT(bots): backfill. The cleanup change removes it once no row lacks its bot.
-- A report with no bot gets the bot of its run, then of its thread. With neither, it gets the
-- default bot only when it is older than that bot, so a report of a deleted bot keeps its
-- cleared tag.
UPDATE report p
SET bot_id = owner.bot_id
FROM (
    SELECT rp.id,
           COALESCE(
               (SELECT ru.bot_id FROM run ru WHERE ru.id = rp.run_id AND ru.account_id = rp.account_id),
               (
                   SELECT t.bot_id FROM thread t
                   WHERE t.id = rp.thread_id AND t.account_id = rp.account_id
               ),
               (
                   SELECT d.id FROM bot d
                   WHERE d.account_id = rp.account_id
                     AND rp.created_at <= d.created_at
                     AND d.id = (
                         SELECT f.id FROM bot f
                         WHERE f.account_id = rp.account_id
                         ORDER BY f.created_at ASC, f.id ASC
                         LIMIT 1
                     )
               )
           ) AS bot_id
    FROM report rp
    WHERE rp.bot_id IS NULL
) owner
WHERE p.id = owner.id
  AND owner.bot_id IS NOT NULL;
