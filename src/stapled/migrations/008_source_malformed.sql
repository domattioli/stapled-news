-- Malformed records before source_cursor.byte_offset, so that a resumed run
-- judges the whole file and not only the part it reads itself. A table of its
-- own because ADD COLUMN cannot be repeated.

CREATE TABLE IF NOT EXISTS source_malformed (
    cursor_id INTEGER PRIMARY KEY,  -- source_cursor.id
    rows_malformed INTEGER NOT NULL
);
