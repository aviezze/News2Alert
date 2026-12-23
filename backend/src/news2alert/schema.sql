-- $ns is "real" or "demo". $only is the quality rule that keeps the two apart.
CREATE SCHEMA IF NOT EXISTS $ns;

CREATE TABLE IF NOT EXISTS $ns.ticks (
    symbol        text             NOT NULL,
    event_time    timestamptz      NOT NULL,
    price         double precision NOT NULL CHECK (price > 0),
    volume        bigint,
    received_time timestamptz      NOT NULL,
    source        text             NOT NULL,
    quality       text             NOT NULL CHECK ($only),
    PRIMARY KEY (symbol, event_time)
);

CREATE TABLE IF NOT EXISTS $ns.bars (
    symbol        text             NOT NULL,
    interval      text             NOT NULL,
    ts            timestamptz      NOT NULL,
    open          double precision NOT NULL,
    high          double precision NOT NULL,
    low           double precision NOT NULL,
    close         double precision NOT NULL,
    volume        bigint,
    source        text             NOT NULL,
    quality       text             NOT NULL CHECK ($only),
    PRIMARY KEY (symbol, interval, ts)
);

CREATE TABLE IF NOT EXISTS $ns.news (
    id           text             PRIMARY KEY,
    source       text             NOT NULL,
    label        text             NOT NULL,
    kind         text             NOT NULL,
    title        text             NOT NULL,
    url          text,
    author       text,
    published_at timestamptz      NOT NULL,
    seen_at      timestamptz      NOT NULL,
    symbols      text[]           NOT NULL,
    market       boolean          NOT NULL,
    tone         text             NOT NULL,
    confidence   double precision NOT NULL,
    score        double precision NOT NULL,
    model        text             NOT NULL,
    promo        text[]           NOT NULL,
    reach        integer          NOT NULL,
    also         text[]           NOT NULL,
    simulated    boolean          NOT NULL CHECK (simulated = ('$ns' = 'demo'))
);
CREATE INDEX IF NOT EXISTS news_newest ON $ns.news (published_at DESC);
CREATE INDEX IF NOT EXISTS news_symbols ON $ns.news USING gin (symbols);

-- For a database made before this column existed.
ALTER TABLE $ns.news ADD COLUMN IF NOT EXISTS author_days integer;
ALTER TABLE $ns.news ADD COLUMN IF NOT EXISTS routine text NOT NULL DEFAULT '';
ALTER TABLE $ns.news ADD COLUMN IF NOT EXISTS readings text NOT NULL DEFAULT '{}';
ALTER TABLE $ns.news DROP CONSTRAINT IF EXISTS news_tone_check;
ALTER TABLE $ns.news ADD COLUMN IF NOT EXISTS also_at timestamptz[] NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS $ns.shocks (
    id         text             PRIMARY KEY,
    symbol     text             NOT NULL,
    severity   text             NOT NULL CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    direction  smallint         NOT NULL,
    score      double precision NOT NULL,
    move       double precision NOT NULL,
    started_at timestamptz      NOT NULL,
    peak_at    timestamptz      NOT NULL,
    ended_at   timestamptz,
    reasons    text[]           NOT NULL,
    causes     text             NOT NULL,
    simulated  boolean          NOT NULL CHECK (simulated = ('$ns' = 'demo'))
);
CREATE INDEX IF NOT EXISTS shocks_newest ON $ns.shocks (started_at DESC);

CREATE TABLE IF NOT EXISTS $ns.signals (
    symbol  text             NOT NULL,
    day     date             NOT NULL,
    score   double precision NOT NULL,
    price   double precision NOT NULL,
    unusual smallint         NOT NULL,
    PRIMARY KEY (symbol, day)
);

CREATE TABLE IF NOT EXISTS $ns.desk (id smallint PRIMARY KEY CHECK (id = 1), value text NOT NULL);

-- One desk per account. With sign-in off there is only number 1.
ALTER TABLE $ns.desk DROP CONSTRAINT IF EXISTS desk_id_check;
ALTER TABLE $ns.desk ALTER COLUMN id TYPE integer;

CREATE TABLE IF NOT EXISTS $ns.accounts (
    id         serial      PRIMARY KEY,
    email      text        NOT NULL UNIQUE,
    password   text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS $ns.sessions (
    token   text        PRIMARY KEY,
    account integer     NOT NULL REFERENCES $ns.accounts ON DELETE CASCADE,
    until   timestamptz NOT NULL
);

-- Whether the address was shown to be theirs. Accounts from before this column have to show it once; the owner does not.
ALTER TABLE $ns.accounts ADD COLUMN IF NOT EXISTS proven boolean NOT NULL DEFAULT false;
UPDATE $ns.accounts SET proven = true WHERE id = 1 AND NOT proven;

CREATE TABLE IF NOT EXISTS $ns.chats (
    account integer     PRIMARY KEY,
    chat    bigint      NOT NULL UNIQUE,
    name    text        NOT NULL,
    paused  boolean     NOT NULL DEFAULT false,
    since   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS $ns.stories (
    id           text        PRIMARY KEY,
    symbol       text        NOT NULL,
    severity     text        NOT NULL,
    direction    smallint    NOT NULL,
    title        text        NOT NULL,
    url          text,
    label        text        NOT NULL,
    published_at timestamptz NOT NULL,
    at           timestamptz NOT NULL,
    reasons      text[]      NOT NULL
);
CREATE INDEX IF NOT EXISTS stories_at ON $ns.stories (at DESC);

CREATE TABLE IF NOT EXISTS $ns.rumours (
    id         text        PRIMARY KEY,
    symbol     text        NOT NULL,
    changed_at timestamptz NOT NULL,
    value      text        NOT NULL
);

-- Results days, dividends and the like, as companies filed them.
CREATE TABLE IF NOT EXISTS $ns.events (
    symbol   text        NOT NULL,
    kind     text        NOT NULL,
    day      date        NOT NULL,
    title    text        NOT NULL,
    url      text,
    filed_at timestamptz NOT NULL,
    PRIMARY KEY (symbol, kind, day)
);

CREATE TABLE IF NOT EXISTS $ns.briefs (
    day   date        NOT NULL,
    part  text        NOT NULL,
    at    timestamptz NOT NULL,
    value text        NOT NULL,
    PRIMARY KEY (day, part)
);

-- Requests to Gemini, by its own day. It is counted here because a free host forgets everything else when it restarts.
CREATE TABLE IF NOT EXISTS $ns.gemini_use (day date PRIMARY KEY, used integer NOT NULL);
ALTER TABLE $ns.gemini_use ADD COLUMN IF NOT EXISTS asked integer NOT NULL DEFAULT 0;  -- of these, for questions of readers

-- What happened once in the life of this database: old filings were sorted, or more shares were added.
CREATE TABLE IF NOT EXISTS $ns.done (what text PRIMARY KEY, at timestamptz NOT NULL);

-- What the signals learned today, for a free host that starts again often. Only the newest is kept.
CREATE TABLE IF NOT EXISTS $ns.lessons (day date PRIMARY KEY, value bytea NOT NULL);
-- Its past days and quarter-hours, for the same reason.
CREATE TABLE IF NOT EXISTS $ns.kept_bars (day date PRIMARY KEY, value bytea NOT NULL);
