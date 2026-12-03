-- Aangan Capital LAP voice agent — call log / CRM schema (SQLite).
-- Every call, customer, turn, slot snapshot and decision is stored so the
-- dashboard can show the full picture after the call ends.

CREATE TABLE IF NOT EXISTS customers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    phone       TEXT,
    language    TEXT DEFAULT 'English',     -- English / Hindi
    city        TEXT,
    source      TEXT DEFAULT 'studio',      -- studio / web / phone / scenario / seed
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS calls (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id      INTEGER REFERENCES customers(id),
    customer_name    TEXT,
    phone            TEXT,
    language         TEXT DEFAULT 'English',
    channel          TEXT DEFAULT 'studio',  -- studio / web / phone / scenario
    provider_call_id TEXT,                   -- Bolna execution id
    status           TEXT DEFAULT 'in_progress', -- in_progress / completed / abandoned
    outcome          TEXT,                   -- qualified / disqualified / transfer / closed
    reason_code      TEXT,
    decision         TEXT,                   -- JSON Decision
    slots            TEXT,                   -- JSON slots snapshot
    started_at       TEXT DEFAULT (datetime('now')),
    ended_at         TEXT,
    duration         INTEGER DEFAULT 0,      -- seconds
    cost             REAL DEFAULT 0,
    recording_url    TEXT,
    transcript       TEXT,
    summary          TEXT,
    created_at       TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS turns (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id     INTEGER NOT NULL REFERENCES calls(id),
    role        TEXT NOT NULL,               -- agent / customer / system
    text        TEXT NOT NULL,
    at          TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_calls_customer ON calls(customer_id, started_at);
CREATE INDEX IF NOT EXISTS idx_calls_status ON calls(status, started_at);
CREATE INDEX IF NOT EXISTS idx_turns_call ON turns(call_id, id);
CREATE INDEX IF NOT EXISTS idx_customers_phone ON customers(phone);
