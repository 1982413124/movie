"""Periodic TMDb catalog and trailer jobs. All network work runs outside row locks."""
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from psycopg import Error

import tmdb
from database.db import db_conn



MAX_PAGES = 500
WORKERS = 3


def fetch_releases():
    """Do not retire a listing on the strength of an incomplete upstream response."""
    ids = {}
    page = 1
    pages = None
    while True:
        data = tmdb.fetch("movie/now_playing", region="JP", language="ja-JP", page=page)
        total = data.get("total_pages")
        rows = data.get("results")
        if (type(total) is not int or not 1 <= total <= MAX_PAGES
                or type(data.get("page")) is not int or data["page"] != page
                or (pages is not None and pages != total) or not isinstance(rows, list) or not rows):
            raise tmdb.SourceError("日本公開一覧の応答が不完全です。")
        pages = total
        for row in rows:
            key = row.get("id") if isinstance(row, dict) else None
            if type(key) is not int or not 0 < key <= 2147483647:
                raise tmdb.SourceError("公開一覧の作品IDが不正です。")
            if not row.get("adult"):
                ids.setdefault(key, len(ids) + 1)
        if page == pages:
            if not ids:
                raise tmdb.SourceError("日本公開一覧を取得できませんでした。")
            return ids, pages
        page += 1
        time.sleep(.15)


def update_releases():
    with db_conn() as db:
        if db.execute("""SELECT 1 FROM tmdb_releases WHERE jp_position IS NOT NULL
                          AND observed_at > now() - interval '24 hours' LIMIT 1""").fetchone():
            return 0
    ids, pages = fetch_releases()
    with db_conn() as db, db.cursor() as cur:
        cur.execute("""UPDATE tmdb_releases SET jp_position=NULL
                       WHERE jp_position IS NOT NULL AND NOT (tmdb_id=ANY(%s))""", (list(ids),))
        cur.executemany("""INSERT INTO tmdb_releases(tmdb_id,jp_position) VALUES(%s,%s)
                        ON CONFLICT(tmdb_id) DO UPDATE SET jp_position=EXCLUDED.jp_position,
                        observed_at=now() WHERE NOT tmdb_releases.excluded""", ids.items())
    return pages


def register_release(source_id):
    values = tmdb.details(source_id, include_trailer=False)
    images = tmdb.download_images(values)
    with db_conn() as db, db.cursor() as cur:
        cur.execute("""SELECT 1 FROM tmdb_releases WHERE tmdb_id=%s AND NOT excluded
                       AND jp_position IS NOT NULL FOR UPDATE""", (source_id,))
        if not cur.fetchone():
            return None
        tmdb.store_images(cur, values, images)
        # National availability is never a booking period. Missing runtime stays a draft.
        cur.execute(
            f"""INSERT INTO movies(id,tmdb_id,is_published,auto_sync_enabled,last_synced_at,
                sync_attempted_at,{",".join(values)}) VALUES (%s,%s,%s,TRUE,now(),now(),
                {",".join(["%s"] * len(values))}) ON CONFLICT(tmdb_id) DO NOTHING RETURNING id""",
            ("movie-" + uuid.uuid4().hex, source_id, bool(values.get("duration_minutes")), *values.values()),
        )
        row = cur.fetchone()
        return row[0] if row else None


def video_candidates(source_id):
    data = tmdb.fetch(f"movie/{source_id}/videos", language="ja-JP", include_video_language=tmdb.VIDEO_LANGUAGES)
    if data.get("id") != source_id or not isinstance(data.get("results"), list):
        raise tmdb.SourceError("予告編の応答が不完全です。")
    return tmdb.normalize_videos(data["results"])


def match_manual(title, released, runtime):
    """An exact, unambiguous public film match can supply videos, never a metadata write."""
    params = {"query": title, "region": "JP", "include_adult": "false"}
    if released:
        params["year"] = released.year
    data = tmdb.fetch("search/movie", **params)
    if not isinstance(data.get("results"), list):
        raise tmdb.SourceError("予告編の照合に失敗しました。")
    matches = {r["id"] for r in tmdb.records(data["results"]) if tmdb.movie_title(r) == title
               and type(r.get("id")) is int and 0 < r["id"] <= 2147483647 and not r.get("adult")}
    if len(matches) != 1 or data.get("total_pages", 1) != 1:
        return None
    key = matches.pop()
    candidate = tmdb.details(key, include_trailer=False)
    if candidate["title"] != title or not runtime or candidate.get("duration_minutes") != runtime:
        return None
    if released and candidate.get("release_date") != released:
        return None
    return key


def refresh_previews(movie_id):
    with db_conn() as db:
        row = db.execute("""SELECT tmdb_id,title,release_date,duration_minutes,is_published
                            FROM movies WHERE id=%s""", (movie_id,)).fetchone()
    if not row:
        return "skipped"
    source_id, title, date, runtime, public = row
    problem = None
    try:
        # Private drafts without an external ID must not leak their title to another service.
        if not source_id and public:
            source_id = match_manual(title, date, runtime)
        candidates = video_candidates(source_id) if source_id else []
    except tmdb.SourceError as exc:
        problem = exc
    with db_conn() as db:
        if db.execute("""SELECT tmdb_id,title,release_date,duration_minutes,is_published
                         FROM movies WHERE id=%s FOR UPDATE""", (movie_id,)).fetchone() != row:
            return "skipped"
        if problem:
            db.execute("""INSERT INTO movie_previews(movie_id,sync_error) VALUES(%s,%s)
                          ON CONFLICT(movie_id) DO UPDATE SET attempted_at=now(), sync_error=EXCLUDED.sync_error""",
                       (movie_id, str(problem)[:255]))
            return "paused" if isinstance(problem, tmdb.PauseSync) else "error"
        tmdb.save_candidates(db, movie_id, source_id, candidates)
    return "video_refresh"


def sync_catalog():
    # Session lock covers the entire job, including between transactions, across worker/CLI.
    with db_conn() as lock:
        lock.autocommit = True
        if not lock.execute("SELECT pg_try_advisory_lock(hashtext('hal-tmdb-catalog'))").fetchone()[0]:
            return {"busy": True}
        summary = {"pages": 0, "added": 0, "video_refresh": 0, "error": 0, "paused": 0, "skipped": 0}
        try:
            summary["pages"] = update_releases()
        except tmdb.PauseSync:
            summary["paused"] += 1
            return summary
        except tmdb.SourceError:
            summary["error"] += 1

        if not tmdb.sync_due():
            summary["paused"] += 1
            return summary

        with db_conn() as db:
            new = db.execute("""SELECT r.tmdb_id FROM tmdb_releases r LEFT JOIN movies m USING(tmdb_id)
                                WHERE m.id IS NULL AND NOT r.excluded AND r.jp_position IS NOT NULL
                                ORDER BY r.jp_position""").fetchall()
        stop = Event()

        def process(job):
            if stop.is_set():
                return "skipped"
            action, key = job
            try:
                if action == "add":
                    result = "added" if register_release(key) else "skipped"
                else:
                    result = refresh_previews(key)
            except tmdb.PauseSync:
                result = "paused"
            except (tmdb.SourceError, Error, OSError):
                result = "error"
            if result == "paused":
                stop.set()
            time.sleep(.25)
            return result

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for status in pool.map(process, [("add", key) for key, in new]):
                summary[status] += 1
            if not stop.is_set():
                with db_conn() as db:
                    due = db.execute("""SELECT m.id FROM movies m LEFT JOIN movie_previews p ON p.movie_id=m.id
                        WHERE p.attempted_at IS NULL OR p.attempted_at <= now()-interval '24 hours'
                        OR (p.sync_error IS NOT NULL AND p.attempted_at <= now()-interval '1 hour')
                        ORDER BY p.attempted_at NULLS FIRST,m.id""").fetchall()
                for status in pool.map(process, [("preview", key) for key, in due]):
                    summary[status] += 1
        if summary["error"] or summary["paused"]:
            logging.warning("TMDb catalog worker stopped or had incomplete items: %s", summary)
        return summary
