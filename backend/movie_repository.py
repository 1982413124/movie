from psycopg.rows import dict_row
from database.db import db_conn
from movie_domain import japan_today, movie_status, youtube_id

MOVIE_COLUMNS = """m.id, m.title, m.genre, m.duration_minutes, m.age_rating,
    m.synopsis, m.poster_image, m.backdrop_image, m.release_date, m.screening_start, m.screening_end,
    m.trailer_url, m.director, m.cast_members, m.distributor, m.official_site_url,
    m.created_at, m.updated_at,
    (SELECT jp_position FROM tmdb_releases r WHERE r.tmdb_id=m.tmdb_id AND NOT r.excluded) AS jp_position,
    COALESCE((SELECT jsonb_path_query_array(v.candidates, '$[*].key')
              FROM movie_previews v WHERE v.movie_id=m.id), '[]'::jsonb) AS preview_keys"""


SYNC_COLUMNS = """,m.tmdb_id,m.is_published,m.auto_sync_enabled,m.last_synced_at,
    m.sync_attempted_at,m.sync_error,m.manual_fields,m.original_title,m.tmdb_popularity,
    m.tmdb_vote_count,m.tmdb_vote_average,m.popularity_updated_at,m.demand_score,m.demand_basis,
    m.demand_calculated_at,coalesce(m.candidate,m.is_published AND m.screening_start IS NOT NULL
    AND m.screening_end IS NOT NULL) AS candidate"""


def serialize_movie(row):
    result = dict(row)
    result["status"] = movie_status(row["screening_start"], row["screening_end"])
    result["youtube_id"] = youtube_id(row["trailer_url"])
    for key in ("release_date", "screening_start", "screening_end", "created_at", "updated_at"):
        result[key] = row[key].isoformat() if row[key] else None
    for key in ("last_synced_at", "sync_attempted_at", "popularity_updated_at","demand_calculated_at"):
        if row.get(key):
            result[key] = row[key].isoformat()
    if "manual_fields" in row:
        result["missing_fields"] = [field for field in ("genre", "synopsis", "release_date", "duration_minutes",
            "poster_image", "director", "cast_members", "official_site_url") if not row[field]]
        if not result["youtube_id"] and not result["preview_keys"]:
            result["missing_fields"].append("trailer_url")
        result["release_conflict"] = bool(row["jp_position"] and row["release_date"] and row["release_date"] > japan_today())
    return result


def list_movies(*, scope="all", admin=False, include_times=False, with_progress=False):
    # The public catalog only needs dates and start times for its filters.
    times = """, COALESCE((SELECT json_agg(json_build_object('movie_id', s.movie_id,
        'show_date', s.show_date, 'start_time', s.start_time, 'presentation_type', s.presentation_type) ORDER BY s.show_date, s.start_time)
        FROM showings s JOIN screens room ON room.id=s.screen_id
        WHERE s.movie_id = m.id AND room.is_active AND s.publication_status='on_sale' AND s.show_date + s.start_time > CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tokyo'
        AND EXISTS (SELECT FROM seats a WHERE a.screen_id=s.screen_id AND NOT EXISTS (
            SELECT FROM reservation_seats rs JOIN orders o ON o.id=rs.order_id
            WHERE rs.showing_id=s.id AND rs.seat_id=a.id AND rs.released_at IS NULL
            AND o.order_status IN ('pending','paid')) AND NOT EXISTS (
            SELECT FROM seat_holds h WHERE h.showing_id=s.id AND h.seat_id=a.id AND h.expires_at>now()))), '[]'::json)
        AS showtimes""" if include_times else ""
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        if with_progress:
            # Check before reading the films. A finishing worker may require one final refresh.
            cur.execute("""SELECT EXISTS(SELECT 1 FROM pg_locks
                WHERE locktype='advisory' AND granted AND objsubid=1
                AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
                AND objid=hashtext('hal-tmdb-catalog')::oid) AS updating""")
            updating = cur.fetchone()["updating"]
        # Keep private demand metrics out of the public catalog. Only expose the ordering.
        order = "m.demand_score DESC NULLS LAST, m.id" if include_times and not admin else "m.updated_at DESC, m.id"
        cur.execute(f"""SELECT {MOVIE_COLUMNS}{SYNC_COLUMNS if admin else ''},
            (SELECT count(*) FROM showings s WHERE s.movie_id = m.id) AS showing_count,
            EXISTS (SELECT 1 FROM reservation_seats rs JOIN showings s ON s.id = rs.showing_id WHERE s.movie_id = m.id) AS has_reservations{times}
            FROM movies m WHERE (%s OR m.is_published) ORDER BY {order}""", (admin,))
        movies = [serialize_movie(row) for row in cur.fetchall()]
        if admin:
            from demand import ranking
            today = japan_today().isoformat()
            groups = {
                "upcoming": lambda m: (m["release_date"] or "") > today,
                "playing": lambda m: m["is_published"] and m["status"]=="NOW_SHOWING",
                "candidate": lambda m: m["candidate"],
                "pending": lambda m: not m["is_published"],
                "unmatched": lambda m: not m["tmdb_id"],
            }
            if scope in groups:
                movies = list(filter(groups[scope],movies))
            ranking(movies)
        return {"movies": movies, "updating": updating} if with_progress else movies


def get_movie(movie_id, *, admin=False):
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        return fetch_movie(cur, movie_id, admin=admin)


def fetch_movie(cur, movie_id, *, admin=False):
    cur.execute(f"""SELECT {MOVIE_COLUMNS}{SYNC_COLUMNS if admin else ''}
        FROM movies m WHERE m.id = %s AND (%s OR m.is_published)""", (movie_id,admin))
    row = cur.fetchone()
    return serialize_movie(row) if row else None


def list_showings(cur, movie_id=None, *, admin=False, showing_id=None):
    extra = "sh.updated_at," if admin else ""
    if admin or movie_id is not None:
        extra += """ COALESCE((SELECT json_object_agg(ticket_type_id,price)
            FROM showing_ticket_prices WHERE showing_id=sh.id), '{}'::json) AS prices,"""
    cur.execute(f"""SELECT {extra} sh.id, sh.movie_id, m.title AS movie_title, sh.screen_id,
        sh.presentation_type, sh.publication_status, sc.name AS screen_name, sc.seat_count AS capacity, t.theater_name,
        sh.show_date::text, sh.start_time::text, sh.end_time::text, sh.trailer_minutes, sh.cleaning_minutes,
        (SELECT count(*) FROM reservation_seats rs JOIN orders o ON o.id = rs.order_id
            WHERE rs.showing_id = sh.id AND rs.released_at IS NULL
            AND o.order_status IN ('pending', 'paid')) AS reserved_count,
        (SELECT count(*) FROM seat_holds h WHERE h.showing_id = sh.id
            AND h.expires_at > clock_timestamp()) AS held_count,
        EXISTS (SELECT 1 FROM reservation_seats rs WHERE rs.showing_id = sh.id) AS has_reservations
        FROM showings sh JOIN movies m ON m.id = sh.movie_id
        JOIN screens sc ON sc.id = sh.screen_id JOIN theaters t ON t.id = sc.theater_id
        WHERE (%s::text IS NULL OR sh.movie_id = %s)
          AND (%s::text IS NULL OR sh.id = %s) AND (%s OR (m.is_published AND sc.is_active
              AND (sh.publication_status='on_sale' OR (%s AND sh.publication_status='stopped'))))
        ORDER BY sh.show_date, sh.start_time, sc.name""", (movie_id, movie_id, showing_id, showing_id, admin, movie_id is not None and showing_id is None))
    rows = cur.fetchall()
    if admin:
        for row in rows:
            row["updated_at"] = row["updated_at"].isoformat()
    return rows
