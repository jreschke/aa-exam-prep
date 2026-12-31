-- T030 (schema): PrimeKG flattened into Postgres tables.
--
-- STATUS: SUPERSEDED for the default setup. PrimeKG now lives in a local
-- SQLite file (app/models/primekg_orm.py, scripts/load_primekg_sqlite.py)
-- instead - it's read-only reference data that doesn't need pgvector, and
-- loading it into Supabase eats into the 500MB free-tier database cap for
-- no benefit. This migration is kept for anyone who later moves to a paid
-- Postgres tier and wants PrimeKG unified with the rest of the data instead
-- of a separate SQLite file - it is NOT run by default.
--
-- node_index matches PrimeKG's own x_index/y_index columns from kg.csv, so
-- edges can reference nodes without needing a separate id-remapping step.
CREATE TABLE primekg_node (
    node_index   INTEGER PRIMARY KEY,
    node_id      TEXT NOT NULL,
    node_type    TEXT NOT NULL,
    node_name    TEXT NOT NULL,
    node_source  TEXT
);

CREATE INDEX idx_primekg_node_type ON primekg_node(node_type);
-- Full-text search on node_name, since primekg_lookup.py matches taxonomy
-- category names against node names rather than doing embedding search
-- (PrimeKG facts are short/structured, unlike free-text slide chunks).
CREATE INDEX idx_primekg_node_name_fts
    ON primekg_node USING gin (to_tsvector('english', node_name));

CREATE TABLE primekg_edge (
    id                 BIGSERIAL PRIMARY KEY,
    relation           TEXT NOT NULL,
    display_relation   TEXT,
    x_index            INTEGER NOT NULL REFERENCES primekg_node(node_index),
    y_index            INTEGER NOT NULL REFERENCES primekg_node(node_index)
);

CREATE INDEX idx_primekg_edge_x ON primekg_edge(x_index);
CREATE INDEX idx_primekg_edge_y ON primekg_edge(y_index);
