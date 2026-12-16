CREATE SCHEMA IF NOT EXISTS trade;
CREATE TABLE trade.sources (
    name text PRIMARY KEY,
    endpoint text NOT NULL CHECK (endpoint LIKE 'https://api.wto.org/%')
);
INSERT INTO trade.sources VALUES
    ('eping','https://api.wto.org/eping/notifications/search'),
    ('timeseries','https://api.wto.org/timeseries/v1/data');

CREATE TABLE trade.runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL REFERENCES trade.sources,
    scope text NOT NULL CHECK (scope IN ('live','history','query')),
    parameters jsonb NOT NULL,
    started timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished timestamptz,
    state text NOT NULL CHECK (state IN ('running','failed','current','limited')),
    count integer NOT NULL DEFAULT 0 CHECK (count >= 0),
    new_versions integer NOT NULL DEFAULT 0,
    UNIQUE (id,source)
);
CREATE INDEX runs_latest ON trade.runs(source,scope,id DESC);
CREATE TABLE trade.versions (
    source text NOT NULL REFERENCES trade.sources,
    identity_key text NOT NULL CHECK (identity_key <> ''),
    checksum text NOT NULL CHECK (length(checksum)=64),
    payload jsonb NOT NULL,
    recorded timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(source,identity_key,checksum)
);
CREATE TABLE trade.members (
    run_id bigint NOT NULL,
    source text NOT NULL,
    identity_key text NOT NULL,
    checksum text NOT NULL,
    PRIMARY KEY(run_id,identity_key),
    FOREIGN KEY(run_id,source) REFERENCES trade.runs(id,source),
    FOREIGN KEY(source,identity_key,checksum) REFERENCES trade.versions
);
CREATE INDEX version_history ON trade.members(source,identity_key,run_id DESC);
CREATE TABLE trade.operators (
    name text PRIMARY KEY,
    role text NOT NULL CHECK (role IN ('analyst','operator','admin')),
    digest text NOT NULL UNIQUE,
    active boolean NOT NULL DEFAULT true
);
CREATE TABLE trade.audit (
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor text REFERENCES trade.operators(name),
    action text NOT NULL,
    allowed boolean NOT NULL
);
