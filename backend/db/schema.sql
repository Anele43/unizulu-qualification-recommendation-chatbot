-- ===========================================================================
-- schema.sql
-- ===========================================================================
-- The whole database for the UNIZULU Intelligent Qualification
-- Recommendation System. Seven tables.
--
-- This file IS the ER diagram. Every table, column, key and constraint in the
-- documentation should be traceable to a line here, and nothing should exist
-- in the database that is not written down in this file.
--
-- WHY SQLITE
-- ----------
-- No server to install or start, the entire database is one file, and it
-- speaks ordinary SQL. What it gives up - many simultaneous writers, access
-- over a network - costs a single university project nothing.
--
-- TWO CONVENTIONS USED THROUGHOUT
-- -------------------------------
-- 1. Timestamps are TEXT in ISO-8601 UTC ("2026-09-16T14:30:00Z"). SQLite has
--    no real date type, and ISO-8601 sorts correctly as plain text, so
--    ORDER BY on a timestamp column does what it looks like it does.
--
-- 2. Booleans are INTEGER 0 or 1. SQLite has no boolean type either.
--
-- PRIVACY
-- -------
-- This database holds the personal information and school marks of learners
-- who are mostly under 18. Three rules are enforced structurally, not by
-- remembering to be careful:
--
--   * No password is ever stored. Only a scrypt hash and its salt.
--   * No login token is ever stored. Only a hash of it, so a stolen copy of
--     this file cannot be used to sign in as anybody.
--   * Every table that holds learner data cascades on delete, so removing one
--     learner row removes every trace of that learner. That is what makes
--     "delete my account" a single statement rather than a hopeful one.
-- ===========================================================================

-- Foreign keys are OFF by default in SQLite, per connection. app/db/database.py
-- turns them on for every connection it opens; without that the ON DELETE
-- CASCADE rules below are decoration.
PRAGMA foreign_keys = ON;


-- ---------------------------------------------------------------------------
-- learners - one row per account
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS learners (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,

    -- COLLATE NOCASE means "Sfundo@Example.com" and "sfundo@example.com" are
    -- the same account. Without it a learner can register twice with the same
    -- address and then be unable to work out which one they are logging into.
    email           TEXT    NOT NULL UNIQUE COLLATE NOCASE,

    first_name      TEXT    NOT NULL,
    surname         TEXT    NOT NULL,

    -- Grade 10 is the earliest useful point, because that is when subject
    -- choice happens. The CHECK keeps a bad grade out of the database even if
    -- a future caller forgets to validate it.
    grade           INTEGER NOT NULL CHECK (grade IN (10, 11, 12)),

    -- Only meaningful for grade 12. 'writing' = still sitting matric,
    -- 'completed' = has final results. NULL for grades 10 and 11.
    matric_status   TEXT    CHECK (matric_status IN ('writing', 'completed')),

    -- The password itself is NEVER here. scrypt hash, and the random salt it
    -- was made with, stored as hex.
    password_hash   TEXT    NOT NULL,
    password_salt   TEXT    NOT NULL,

    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);


-- ---------------------------------------------------------------------------
-- learner_targets - the qualification a learner is aiming at
-- ---------------------------------------------------------------------------
-- Kept as its own table rather than a column on `learners` so that changing
-- your mind is recorded rather than overwritten. A learner who switches from
-- Nursing to Social Work leaves a history, which is worth having: it is the
-- difference between "what do you want to do" and "what have you wanted".
CREATE TABLE IF NOT EXISTS learner_targets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    learner_id          INTEGER NOT NULL
                        REFERENCES learners(id) ON DELETE CASCADE,

    -- Matches a `code` in app/data/qualifications.json, e.g. 'BSC-NUR'. It is
    -- deliberately NOT a foreign key: the qualification list lives in JSON so
    -- that non-programmers in the group can extend it, which means the
    -- database cannot enforce this. app/db/repository.py checks it instead.
    qualification_code  TEXT    NOT NULL,

    -- 1 for the learner's current choice, 0 for choices they have moved on
    -- from. Exactly one row per learner should be current.
    is_current          INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),

    chosen_at           TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_targets_learner
    ON learner_targets (learner_id, is_current);


-- ---------------------------------------------------------------------------
-- marks - one row per subject, per grade, per reporting period
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS marks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    learner_id      INTEGER NOT NULL
                    REFERENCES learners(id) ON DELETE CASCADE,

    -- The canonical subject name from SUBJECT_ALIASES in
    -- app/core/entity_extractor.py, e.g. 'mathematics'. Storing the canonical
    -- form rather than whatever the learner typed is what lets the recommender
    -- match a subject against a qualification's requirements.
    subject         TEXT    NOT NULL,

    percentage      INTEGER NOT NULL CHECK (percentage BETWEEN 0 AND 100),

    -- NOTE: the APS LEVEL IS NOT STORED. It is derived from the percentage by
    -- aps_calculator.percentage_to_level() every time it is needed. Storing it
    -- would create a second copy of one fact, and the two would eventually
    -- disagree - exactly the bug that made us remove the `aps` parameter from
    -- format_recommendations(). It also means correcting the APS scale in
    -- qualifications.json instantly corrects every historical record.

    grade           INTEGER NOT NULL CHECK (grade IN (10, 11, 12)),

    -- 1-4 for a school term. 0 means a final National Senior Certificate
    -- result, which belongs to the year rather than to any one term.
    term            INTEGER NOT NULL CHECK (term BETWEEN 0 AND 4),

    recorded_at     TEXT    NOT NULL,

    -- One mark per subject per term per grade. Re-submitting the same report
    -- corrects the existing row instead of adding a duplicate, which is what
    -- makes "I typed 65 but it was 66" a fix rather than a mess.
    UNIQUE (learner_id, subject, grade, term)
);

CREATE INDEX IF NOT EXISTS idx_marks_learner
    ON marks (learner_id, grade, term);


-- ---------------------------------------------------------------------------
-- auth_sessions - one row per active login
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS auth_sessions (
    -- The token the learner holds is a long random string that exists only in
    -- their browser. What we store is its SHA-256 hash, so this table cannot
    -- be used to impersonate anyone even if the file is copied.
    --
    -- SHA-256 without a salt is correct HERE and wrong for passwords: a token
    -- is 256 bits of randomness, so there is no guessable input to attack. A
    -- password is short and human-chosen, which is why it needs scrypt.
    token_hash      TEXT    PRIMARY KEY,

    learner_id      INTEGER NOT NULL
                    REFERENCES learners(id) ON DELETE CASCADE,

    created_at      TEXT    NOT NULL,
    expires_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_learner
    ON auth_sessions (learner_id);


-- ---------------------------------------------------------------------------
-- chat_messages - the conversation, so it survives a page refresh
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chat_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,

    -- NULL is allowed on purpose: someone can try the chatbot before creating
    -- an account, and those messages are still worth keeping for the demo.
    learner_id      INTEGER
                    REFERENCES learners(id) ON DELETE CASCADE,

    -- Which session_id the chat service used. Lets an anonymous conversation
    -- be found again before a learner has an id.
    session_key     TEXT    NOT NULL,

    role            TEXT    NOT NULL CHECK (role IN ('learner', 'bot')),
    message         TEXT    NOT NULL,

    -- What the pipeline decided about this message. Stored so the
    -- demonstration can replay a real conversation and show the reasoning,
    -- and so we can see later which questions the chatbot failed to classify.
    language        TEXT,
    intent          TEXT,
    used_llm        INTEGER NOT NULL DEFAULT 0 CHECK (used_llm IN (0, 1)),

    created_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chat_session
    ON chat_messages (session_key, id);


-- ---------------------------------------------------------------------------
-- password_reset_codes - the one-time codes emailed for "forgot password"
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS password_reset_codes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    learner_id      INTEGER NOT NULL
                    REFERENCES learners(id) ON DELETE CASCADE,

    -- The six digits are NEVER stored. Only their SHA-256 hash, so a copy of
    -- this file cannot be used to reset anybody's password.
    --
    -- Note honestly what hashing does and does not buy here: six digits is
    -- only a million possibilities, so an attacker who could guess freely
    -- would get through regardless of the hash. The real protection is the
    -- `attempts` column below - five wrong guesses and the code is dead - and
    -- the ten-minute expiry. The hash protects against someone who reads the
    -- database but cannot make guesses.
    code_hash       TEXT    NOT NULL,

    -- Wrong guesses so far. The code stops working at the limit in
    -- config.OTP_MAX_ATTEMPTS, which is what makes a six-digit code safe.
    attempts        INTEGER NOT NULL DEFAULT 0,

    -- Set to 1 the moment the code is accepted, so one code cannot reset a
    -- password twice.
    used            INTEGER NOT NULL DEFAULT 0 CHECK (used IN (0, 1)),

    created_at      TEXT    NOT NULL,
    expires_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reset_learner
    ON password_reset_codes (learner_id, used);


-- ---------------------------------------------------------------------------
-- password_reset_tokens - proof that a code was entered correctly
-- ---------------------------------------------------------------------------
-- Why a second table rather than letting the code itself set the new password:
-- the learner types the code on one screen and the new password on the next.
-- Sending the code again with the new password would mean it travels twice and
-- sits in the browser between screens. Instead, verifying the code exchanges it
-- for a single-use token that does one thing and expires in a few minutes.
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_hash      TEXT    PRIMARY KEY,
    learner_id      INTEGER NOT NULL
                    REFERENCES learners(id) ON DELETE CASCADE,
    created_at      TEXT    NOT NULL,
    expires_at      TEXT    NOT NULL
);
