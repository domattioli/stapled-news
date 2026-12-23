-- Indexes for per-row point lookups that otherwise scan the whole table.
-- Not UNIQUE: article is unique per (outlet_id, url), so one url may legally
-- appear under two outlets in existing databases.

CREATE INDEX IF NOT EXISTS idx_article_url ON article(url);
CREATE INDEX IF NOT EXISTS idx_claim_article_id ON claim(article_id);
CREATE INDEX IF NOT EXISTS idx_claim_event_id ON claim(event_id);
