-- A ranked snapshot for Japan, independent of the theatre's screening dates.
-- Retain excluded IDs so a staff deletion isn't undone by the next worker.
CREATE TABLE IF NOT EXISTS tmdb_releases (
    tmdb_id integer PRIMARY KEY CHECK (tmdb_id > 0),
    jp_position integer CHECK (jp_position > 0),
    observed_at timestamptz NOT NULL DEFAULT now(),
    excluded boolean NOT NULL DEFAULT false
);

-- Keep player data separate from poster storage and movie edit versions.
CREATE TABLE IF NOT EXISTS movie_previews (
    movie_id varchar(100) PRIMARY KEY REFERENCES movies(id) ON DELETE CASCADE,
    source_id integer,
    candidates jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(candidates)='array'),
    attempted_at timestamptz NOT NULL DEFAULT now(),
    synced_at timestamptz,
    sync_error varchar(255)
);

-- Do not guess which fields were edited on a previously paused movie.
ALTER TABLE movies ADD COLUMN IF NOT EXISTS manual_fields text[] NOT NULL DEFAULT '{}';
UPDATE movies SET manual_fields = ARRAY['title','genre','duration_minutes','release_date',
    'synopsis','director','cast_members','official_site_url','poster_image','backdrop_image','trailer_url']
WHERE tmdb_id IS NOT NULL AND NOT auto_sync_enabled AND manual_fields='{}';
