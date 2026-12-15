-- Stop workers and back up first. Do not discard timing metadata of published sessions.
BEGIN;
DO $$ BEGIN
 IF EXISTS(SELECT FROM showings WHERE trailer_minutes<>0 OR cleaning_minutes<>20) THEN
    RAISE EXCEPTION 'Retain planning columns for published shows';
 END IF;
END $$;
DROP TABLE schedule_plans, catalog_runs;
ALTER TABLE showings DROP COLUMN trailer_minutes, DROP COLUMN cleaning_minutes;
ALTER TABLE movies DROP COLUMN original_title, DROP COLUMN tmdb_popularity,
 DROP COLUMN tmdb_vote_average, DROP COLUMN tmdb_vote_count, DROP COLUMN popularity_updated_at,
 DROP COLUMN demand_score, DROP COLUMN demand_basis, DROP COLUMN demand_calculated_at, DROP COLUMN candidate;
DELETE FROM cinema_migrations WHERE name='planning-v1';
COMMIT;
