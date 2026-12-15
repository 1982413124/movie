ALTER TABLE movies
    ADD COLUMN IF NOT EXISTS original_title varchar(255),
    ADD COLUMN IF NOT EXISTS tmdb_popularity double precision CHECK (tmdb_popularity >= 0),
    ADD COLUMN IF NOT EXISTS tmdb_vote_average double precision CHECK (tmdb_vote_average BETWEEN 0 AND 10),
    ADD COLUMN IF NOT EXISTS tmdb_vote_count bigint CHECK (tmdb_vote_count >= 0),
    ADD COLUMN IF NOT EXISTS popularity_updated_at timestamptz,
    ADD COLUMN IF NOT EXISTS demand_score double precision CHECK (demand_score BETWEEN 0 AND 100),
    ADD COLUMN IF NOT EXISTS demand_basis jsonb,
    ADD COLUMN IF NOT EXISTS demand_calculated_at timestamptz,
    ADD COLUMN IF NOT EXISTS candidate boolean;

-- NULL follows the previously approved local season. FALSE explicitly opts out.
ALTER TABLE showings
    ADD COLUMN IF NOT EXISTS trailer_minutes integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS cleaning_minutes integer NOT NULL DEFAULT 20;

CREATE TABLE IF NOT EXISTS schedule_plans (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    version integer NOT NULL DEFAULT 1,
    updated_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    batch_key date UNIQUE,
    settings jsonb NOT NULL,
    baseline text NOT NULL,
    slots jsonb NOT NULL,
    result jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    summary jsonb
);
INSERT INTO cinema_migrations(name) VALUES ('planning-v1') ON CONFLICT DO NOTHING;
