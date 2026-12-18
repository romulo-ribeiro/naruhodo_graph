-- Naruhodo passage & bibliography evidence index (SQLite + FTS5 + sqlite-vec)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recordings (
    guid TEXT PRIMARY KEY,
    episode_number INTEGER,
    title TEXT NOT NULL,
    graph_node_id INTEGER,
    pub_date TEXT,
    show_note_url TEXT,
    media_url TEXT NOT NULL,
    media_sha256 TEXT,
    duration_sec REAL,
    transcript_provenance TEXT,
    transcript_hash TEXT,
    notes_hash TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_recordings_number ON recordings(episode_number);
CREATE INDEX IF NOT EXISTS idx_recordings_graph_node ON recordings(graph_node_id);

CREATE TABLE IF NOT EXISTS evidence (
    rowid INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_id TEXT NOT NULL UNIQUE,
    recording_guid TEXT NOT NULL REFERENCES recordings(guid) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('passage', 'reference')),
    display_text TEXT NOT NULL,
    search_text TEXT NOT NULL,
    speaker TEXT,
    start_sec REAL,
    end_sec REAL,
    source_url TEXT,
    target_url TEXT,
    canonical_key TEXT,
    doi TEXT,
    uncertain INTEGER NOT NULL DEFAULT 0,
    raw_note_text TEXT,
    is_boilerplate INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_evidence_recording_kind ON evidence(recording_guid, kind);
CREATE INDEX IF NOT EXISTS idx_evidence_canonical ON evidence(canonical_key);

-- Accent-insensitive Portuguese lexical search via FTS5 unicode61 remove_diacritics 2
CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts USING fts5(
    search_text,
    display_text,
    content='evidence',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS evidence_ai AFTER INSERT ON evidence BEGIN
    INSERT INTO evidence_fts(rowid, search_text, display_text)
    VALUES (new.rowid, new.search_text, new.display_text);
END;

CREATE TRIGGER IF NOT EXISTS evidence_ad AFTER DELETE ON evidence BEGIN
    INSERT INTO evidence_fts(evidence_fts, rowid, search_text, display_text)
    VALUES ('delete', old.rowid, old.search_text, old.display_text);
END;

CREATE TRIGGER IF NOT EXISTS evidence_au AFTER UPDATE ON evidence BEGIN
    INSERT INTO evidence_fts(evidence_fts, rowid, search_text, display_text)
    VALUES ('delete', old.rowid, old.search_text, old.display_text);
    INSERT INTO evidence_fts(rowid, search_text, display_text)
    VALUES (new.rowid, new.search_text, new.display_text);
END;
