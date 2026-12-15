-- Analytical schema (SQLite). Dates are stored as ISO-8601 text: 'YYYY-MM-DD' for
-- dates and 'YYYY-MM-DD HH:MM:SS' (UTC) for timestamps, which sort and compare
-- correctly as strings and work with SQLite's date()/strftime().

DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS event_items;
DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS data_source;

-- One row per distinct (de-duplicated) event.
CREATE TABLE events (
    event_id        INTEGER PRIMARY KEY,
    event_ts        TEXT    NOT NULL,
    event_date      TEXT    NOT NULL,
    event_name      TEXT    NOT NULL,
    user_id         TEXT    NOT NULL,
    session_id      TEXT    NOT NULL,
    transaction_id  TEXT
);

-- One row per item attached to an event (view_item, add_to_cart, purchase, ...).
-- Denormalised (event_name, user, session, date) so product analysis needs no join.
CREATE TABLE event_items (
    event_id        INTEGER NOT NULL,
    event_name      TEXT    NOT NULL,
    event_date      TEXT    NOT NULL,
    user_id         TEXT    NOT NULL,
    session_id      TEXT    NOT NULL,
    item_id         TEXT    NOT NULL,
    item_name       TEXT,
    item_category   TEXT,
    price           REAL,
    quantity        REAL,
    item_revenue    REAL
);

-- One row per session; the funnel flags are derived from that session's events.
CREATE TABLE sessions (
    session_id        TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL,
    session_start_ts  TEXT NOT NULL,
    session_date      TEXT NOT NULL,
    device_category   TEXT NOT NULL,
    country           TEXT NOT NULL,
    source            TEXT NOT NULL,
    medium            TEXT NOT NULL,
    channel           TEXT NOT NULL,
    n_events          INTEGER NOT NULL,
    session_number    INTEGER NOT NULL,   -- 1 = the user's first session
    is_first_session  INTEGER NOT NULL,
    has_session_start INTEGER NOT NULL,
    has_view_item     INTEGER NOT NULL,
    has_add_to_cart   INTEGER NOT NULL,
    has_begin_checkout INTEGER NOT NULL,
    has_purchase      INTEGER NOT NULL
);

-- One row per user, with first-touch (acquisition) attributes.
CREATE TABLE users (
    user_id              TEXT PRIMARY KEY,
    first_seen_date      TEXT NOT NULL,
    last_seen_date       TEXT NOT NULL,
    acquisition_channel  TEXT NOT NULL,
    first_device         TEXT NOT NULL,
    first_country        TEXT NOT NULL,
    n_sessions           INTEGER NOT NULL
);

-- One row per UNIQUE order (transaction_id), never per purchase event.
CREATE TABLE orders (
    transaction_id  TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL,
    session_id      TEXT NOT NULL,
    order_ts        TEXT NOT NULL,
    order_date      TEXT NOT NULL,
    revenue         REAL NOT NULL,
    n_items         INTEGER NOT NULL,
    order_number    INTEGER NOT NULL,     -- 1 = the user's first order
    is_repeat_order INTEGER NOT NULL
);

-- One row per (order, item).
CREATE TABLE order_items (
    transaction_id  TEXT NOT NULL,
    item_id         TEXT NOT NULL,
    item_name       TEXT,
    item_category   TEXT NOT NULL,
    price           REAL,
    quantity        REAL NOT NULL,
    item_revenue    REAL NOT NULL
);

-- Provenance of the loaded data. The dashboard reads this to show a banner when
-- the data is synthetic.
CREATE TABLE data_source (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE INDEX idx_events_session   ON events(session_id);
CREATE INDEX idx_events_name      ON events(event_name);
CREATE INDEX idx_sessions_user    ON sessions(user_id);
CREATE INDEX idx_sessions_date    ON sessions(session_date);
CREATE INDEX idx_orders_user      ON orders(user_id);
CREATE INDEX idx_order_items_txn  ON order_items(transaction_id);
