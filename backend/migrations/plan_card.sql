-- The research plan card a bot shows in a thread. The card is a message of its own kind
-- ('plan_card') whose body is the plan as plain text; this table holds the card itself and what
-- the person answered. A card is answered once: the claim in card_store.py is one conditional
-- update on status.
CREATE TABLE IF NOT EXISTS plan_card (
    message_id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    payload jsonb NOT NULL,
    status text NOT NULL DEFAULT 'open',
    answer jsonb,
    -- The answer as the message the person sent, and so the plan a research run starts from.
    answer_text text,
    answered_at timestamptz,
    CONSTRAINT plan_card_message_fkey FOREIGN KEY (message_id, account_id)
        REFERENCES message (id, account_id) ON DELETE CASCADE,
    CONSTRAINT plan_card_status_allowed CHECK (status IN ('open', 'answered')),
    CONSTRAINT plan_card_answer_matches CHECK (
        (status = 'answered') = (answer IS NOT NULL AND answer_text IS NOT NULL
                                 AND answered_at IS NOT NULL)
    )
);
