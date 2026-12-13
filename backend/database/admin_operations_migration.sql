-- Apply after the existing administrative, checkout, image and seat migrations.
ALTER TABLE movies
    ADD COLUMN IF NOT EXISTS backdrop_image TEXT,
    ADD COLUMN IF NOT EXISTS tmdb_id INTEGER UNIQUE CHECK (tmdb_id > 0),
    ADD COLUMN IF NOT EXISTS is_published BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS auto_sync_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS sync_attempted_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS sync_error VARCHAR(255);
-- TMDb previews with no confirmed runtime are saved unpublished.
ALTER TABLE movies ALTER COLUMN duration_minutes DROP NOT NULL;
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='movies'::regclass AND conname='chk_runtime_required') THEN
        ALTER TABLE movies ADD CONSTRAINT chk_runtime_required CHECK (
            duration_minutes IS NOT NULL OR (tmdb_id IS NOT NULL AND NOT is_published));
    END IF;
END $$;
ALTER TABLE foods ADD COLUMN IF NOT EXISTS image_url TEXT;
CREATE TABLE IF NOT EXISTS site_contents (
    id SERIAL PRIMARY KEY,
    content_type VARCHAR(20) NOT NULL CHECK (content_type IN ('banner','notice','food_recommendation')),
    title VARCHAR(150) NOT NULL CHECK (btrim(title) <> ''),
    body TEXT, image_url TEXT, link_url TEXT,
    food_id VARCHAR(100) REFERENCES foods(id) ON DELETE RESTRICT,
    starts_at TIMESTAMPTZ, ends_at TIMESTAMPTZ,
    display_order INTEGER NOT NULL DEFAULT 0 CHECK (display_order >= 0),
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (ends_at > starts_at),
    CHECK ((content_type='food_recommendation') = (food_id IS NOT NULL)),
    CHECK (content_type <> 'banner' OR NOT is_active OR image_url IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS showing_ticket_prices (
    showing_id VARCHAR(100) REFERENCES showings(id) ON DELETE CASCADE,
    ticket_type_id VARCHAR(50) REFERENCES ticket_types(id) ON DELETE RESTRICT,
    price INTEGER NOT NULL CHECK (price BETWEEN 0 AND 1000000),
    PRIMARY KEY (showing_id, ticket_type_id)
);


-- Volatile default gives old and new accounts distinct codes without renumbering.
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS member_code VARCHAR(20) UNIQUE NOT NULL
        DEFAULT upper(left(replace(gen_random_uuid()::text, '-', ''), 16)),
    ADD COLUMN IF NOT EXISTS membership_rank VARCHAR(12) NOT NULL DEFAULT 'bronze'
        CHECK (membership_rank IN ('bronze','silver','gold','platinum')),
    ADD COLUMN IF NOT EXISTS rank_month DATE;
CREATE TABLE IF NOT EXISTS membership_benefits (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    benefit_month DATE NOT NULL CHECK (extract(day FROM benefit_month) = 1),
    kind VARCHAR(20) NOT NULL CHECK (kind IN ('silver','gold','platinum','monthly')),
    status VARCHAR(12) NOT NULL CHECK (status IN ('available','used','revoked','expired')),
    granted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    used_at TIMESTAMPTZ,
    CHECK ((status='used') = (used_at IS NOT NULL)),
    UNIQUE (user_id, benefit_month, kind)
);
CREATE TABLE IF NOT EXISTS benefit_history (
    id BIGSERIAL PRIMARY KEY,
    benefit_id BIGINT NOT NULL REFERENCES membership_benefits(id) ON DELETE RESTRICT,
    event VARCHAR(12) NOT NULL CHECK (event IN ('granted','used','revoked','restored','expired')),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_benefit_once ON benefit_history(benefit_id,event)
    WHERE event IN ('granted','used','expired');
CREATE INDEX IF NOT EXISTS idx_benefit_events ON benefit_history(benefit_id,id);
CREATE INDEX IF NOT EXISTS idx_orders_member_created ON orders(user_id,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_movie_schedule ON showings(movie_id,show_date);

-- Existing scheduled performances keep their sale status.
ALTER TABLE screens ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT TRUE;
ALTER TABLE showings ADD COLUMN IF NOT EXISTS presentation_type varchar(20) NOT NULL DEFAULT 'standard'
    CHECK (presentation_type IN ('standard','subtitled','dubbed'));
ALTER TABLE showings ADD COLUMN IF NOT EXISTS publication_status varchar(16) NOT NULL DEFAULT 'on_sale'
    CHECK (publication_status IN ('on_sale','stopped','draft'));

ALTER TABLE foods ADD COLUMN IF NOT EXISTS size varchar(30),
    ADD COLUMN IF NOT EXISTS description text,
    ADD COLUMN IF NOT EXISTS allergen_info text,
    ADD COLUMN IF NOT EXISTS display_order integer NOT NULL DEFAULT 0 CHECK (display_order >= 0);
