-- Operational review log used by ticketdesk.server.
-- Real event/primary-reference analysis is built separately in analysis.sqlite.
-- These rows are review decisions, not actual purchases, sales or price updates.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS review_log (
    id INTEGER PRIMARY KEY,
    recorded_at TEXT NOT NULL,
    lot_id TEXT NOT NULL CHECK (length(trim(lot_id)) > 0),
    disposition TEXT NOT NULL CHECK (disposition IN ('accept','hold','escalate')),
    note TEXT NOT NULL CHECK (length(trim(note)) BETWEEN 10 AND 2000),
    inputs_json TEXT NOT NULL CHECK (json_valid(inputs_json)),
    result_json TEXT NOT NULL CHECK (json_valid(result_json))
);

CREATE INDEX IF NOT EXISTS ix_review_lot ON review_log(lot_id,recorded_at);

-- A correction is a new decision row; the original input/output stays intact.
-- REPLACE normally bypasses delete triggers unless recursive_triggers is ON.
-- Reject an existing explicit ID before its replacement can delete the row.
CREATE TRIGGER IF NOT EXISTS prevent_review_replace
BEFORE INSERT ON review_log
WHEN EXISTS (SELECT 1 FROM review_log WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'review_log is append-only'); END;

CREATE TRIGGER IF NOT EXISTS prevent_review_update
BEFORE UPDATE ON review_log
BEGIN SELECT RAISE(ABORT, 'review_log is append-only'); END;

CREATE TRIGGER IF NOT EXISTS prevent_review_delete
BEFORE DELETE ON review_log
BEGIN SELECT RAISE(ABORT, 'review_log is append-only'); END;

-- SQL-facing view avoids repeatedly parsing nested policy output in reports.
-- Views hold no data, so it is rebuilt to pick up new policy fields.
DROP VIEW IF EXISTS review_outcomes;
CREATE VIEW review_outcomes AS
SELECT
    id,
    recorded_at,
    lot_id,
    disposition,
    json_extract(result_json, '$.event_id') AS event_id,
    json_extract(result_json, '$.as_of') AS as_of,
    json_extract(result_json, '$.method') AS method,
    json_extract(result_json, '$.input_hash') AS input_hash,
    json_extract(result_json, '$.status') AS status,
    json_extract(result_json, '$.priority') AS priority,
    json_extract(result_json, '$.floor_tier') AS floor_tier,
    json_extract(result_json, '$.below_cost') AS below_cost,
    json_extract(result_json, '$.hours_to_event') AS hours_to_event,
    json_extract(result_json, '$.currency') AS currency,
    json_extract(result_json, '$.current_price_cents') AS current_price_cents,
    json_extract(result_json, '$.suggested_price_cents') AS suggested_price_cents,
    json_extract(result_json, '$.price_delta_cents') AS price_delta_cents,
    json_extract(result_json, '$.qualified_secondary_count') AS qualified_secondary_count
FROM review_log;
