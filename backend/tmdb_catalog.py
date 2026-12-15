"""Periodic TMDb catalog and trailer jobs. All network work runs outside row locks."""

import logging
import os
from datetime import datetime, timedelta
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from auto_schedule import JAPAN
from movie_domain import japan_today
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
        if (
            type(total) is not int
            or not 1 <= total <= MAX_PAGES
            or type(data.get("page")) is not int
            or data["page"] != page
            or (pages is not None and pages != total)
            or not isinstance(rows, list)
            or not rows
        ):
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
        time.sleep(0.15)


def update_releases():
    with db_conn() as db:
        if db.execute("""SELECT 1 FROM tmdb_releases WHERE jp_position IS NOT NULL
                          AND observed_at > now() - interval '24 hours' LIMIT 1""").fetchone():
            return 0
    ids, pages = fetch_releases()
    with db_conn() as db, db.cursor() as cur:
        cur.execute(
            """UPDATE tmdb_releases SET jp_position=NULL
                       WHERE jp_position IS NOT NULL AND NOT (tmdb_id=ANY(%s))""",
            (list(ids),),
        )
        cur.executemany(
            """INSERT INTO tmdb_releases(tmdb_id,jp_position) VALUES(%s,%s)
                        ON CONFLICT(tmdb_id) DO UPDATE SET jp_position=EXCLUDED.jp_position,
                        observed_at=now() WHERE NOT tmdb_releases.excluded""",
            ids.items(),
        )
    return pages


def video_candidates(source_id):
    data = tmdb.fetch(
        f"movie/{source_id}/videos", language="ja-JP", include_video_language=tmdb.VIDEO_LANGUAGES
    )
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
    matches = {
        r["id"]
        for r in tmdb.records(data["results"])
        if tmdb.movie_title(r) == title
        and type(r.get("id")) is int
        and 0 < r["id"] <= 2147483647
        and not r.get("adult")
    }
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
        row = db.execute(
            """SELECT tmdb_id,title,release_date,duration_minutes,is_published
                            FROM movies WHERE id=%s""",
            (movie_id,),
        ).fetchone()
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
        if (
            db.execute(
                """SELECT tmdb_id,title,release_date,duration_minutes,is_published
                         FROM movies WHERE id=%s FOR UPDATE""",
                (movie_id,),
            ).fetchone()
            != row
        ):
            return "skipped"
        if problem:
            db.execute(
                """INSERT INTO movie_previews(movie_id,sync_error) VALUES(%s,%s)
                          ON CONFLICT(movie_id) DO UPDATE SET attempted_at=now(), sync_error=EXCLUDED.sync_error""",
                (movie_id, str(problem)[:255]),
            )
            return "paused" if isinstance(problem, tmdb.PauseSync) else "error"
        tmdb.save_candidates(db, movie_id, source_id, candidates)
    return "video_refresh"


def discover(first, last, report):
    if first > last:
        return []
    ids = []
    page = 1
    while True:
        data = tmdb.fetch(
            "discover/movie",
            language="ja-JP",
            region="JP",
            page=page,
            include_adult="false",
            include_video="false",
            with_release_type="3|2",
            sort_by="popularity.desc",
            **{"release_date.gte": first.isoformat(), "release_date.lte": last.isoformat()},
        )
        report["pages"] += 1
        pages, total, rows = (data.get(k) for k in ("total_pages", "total_results", "results"))
        if (
            type(pages) is not int
            or type(total) is not int
            or min(pages, total) < 0
            or data.get("page") != page
            or not isinstance(rows, list)
        ):
            raise tmdb.SourceError("Discoverのページ情報が不正です。")
        if pages > MAX_PAGES or total > MAX_PAGES * 20:
            if first == last:
                raise tmdb.SourceError("1日の取得上限を超えました。")
            mid = first + timedelta(days=(last - first).days // 2)
            return discover(first, mid, report) + discover(mid + timedelta(days=1), last, report)
        if not rows and total or page > max(1, pages):
            raise tmdb.SourceError("Discoverの応答が不完全です。")
        for r in rows:
            if not isinstance(r, dict) or type(r.get("id")) is not int:
                raise tmdb.SourceError("作品IDが不正です。")
            if not r.get("adult") and not r.get("video"):
                ids.append(r["id"])
        if page >= pages:
            return ids
        page += 1


def identify(movie):
    # Do not disclose unreleased internal drafts or attach on a single title match.
    if (
        not movie["is_published"]
        or not movie["duration_minutes"]
        or not (movie["release_date"] or movie["director"])
    ):
        return None
    names = {n for n in (movie["title"], movie["original_title"]) if n}
    sources = set()
    for name in sorted(names):
        data = tmdb.fetch("search/movie", query=name, region="JP", include_adult="false")
        if data.get("total_pages", 1) > 1:
            return None
        sources.update(
            r["id"]
            for r in tmdb.records(data.get("results"))
            if type(r.get("id")) is int
            and not r.get("adult")
            and names.intersection((r.get("title"), r.get("original_title")))
        )
    matches = []
    for source in sorted(sources):
        d = tmdb.details(source, include_trailer=False)
        if (
            movie["duration_minutes"] == d.get("duration_minutes")
            and (not movie["director"] or movie["director"] == d.get("director"))
            and (not movie["release_date"] or movie["release_date"] == d.get("release_date"))
            and names.intersection((d["title"], d.get("original_title")))
        ):
            matches.append(source)
    return matches[0] if len(matches) == 1 else None


def collect(db, report, dry, backfill):
    today = japan_today()
    first = today - timedelta(days=int(os.getenv("HAL_PAST_DAYS", "60")))
    last = today + timedelta(days=int(os.getenv("HAL_FUTURE_DAYS", "90")))
    with db.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT id,tmdb_id,updated_at,title,original_title,duration_minutes,director,
            is_published,release_date,auto_sync_enabled,manual_fields,age_rating,
            EXISTS(SELECT FROM showings s WHERE s.movie_id=m.id AND s.show_date>=current_date) scheduled
            FROM movies m ORDER BY id""")
        films = cur.fetchall()
    report.update(before=len(films), unmatched=[], linked=0, duplicates=0, filtered=0)
    known = {m["tmdb_id"]: m for m in films if m["tmdb_id"]}
    excluded = {r[0] for r in db.execute("SELECT tmdb_id FROM tmdb_releases WHERE excluded")}
    pending = {}
    for m in films:
        if m["tmdb_id"]:
            continue
        try:
            source = identify(m)
        except tmdb.PauseSync:
            raise
        except tmdb.SourceError:
            source = None
            report["error"] += 1
        if not source or source in known or source in excluded:
            report["unmatched"].append(m["id"])
        else:
            pending.setdefault(source, []).append(m)
    for key, group in pending.items():
        if len(group) == 1:
            known[key] = group[0]
        else:
            report["unmatched"].extend(m["id"] for m in group)
    ids = []
    if not backfill:
        try:
            ids = discover(first, today, report) + discover(today + timedelta(days=1), last, report)
            if not dry:
                update_releases()
        except tmdb.PauseSync:
            raise
        except tmdb.SourceError as exc:
            report.update(error=report["error"] + 1, message=str(exc))
    new = list(dict.fromkeys(k for k in ids if k not in known and k not in excluded))
    report["duplicates"] = len(ids) - len(new) - sum(k in excluded for k in ids)
    stop = Event()

    def fetch_item(key):
        if stop.is_set():
            return "skipped"
        m = known.get(key)
        try:
            clips = []
            values = tmdb.details(key, syncing=bool(m), candidates=clips)
            if not m and not (values.get("release_date") and first <= values["release_date"] <= last):
                return "filtered"
            if m:
                if not m["auto_sync_enabled"]:
                    values = {k: v for k, v in values.items() if k.startswith("tmdb_")}
                else:
                    for field in m["manual_fields"]:
                        values.pop(field, None)
                    if m["scheduled"]:
                        values.pop("duration_minutes", None)
                    if m["age_rating"]:
                        values.pop("age_rating", None)
            tmdb.stamp_popularity(values)
            images = {}
            if not dry:
                for field in tmdb.IMAGE_FIELDS:
                    if field in values:
                        try:
                            images.update(tmdb.download_images({field: values[field]}))
                        except tmdb.PauseSync:
                            raise
                        except tmdb.SourceError:
                            values.pop(field)
                            images[field] = False
            return values, images, clips
        except tmdb.PauseSync as exc:
            stop.set()
            return exc
        except tmdb.SourceError as exc:
            return exc

    # Bounded batches keep image bytes and transaction durations small.
    keys = list(known) + new
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for offset in range(0, len(keys), 18):
            chunk = keys[offset : offset + 18]
            results = list(pool.map(fetch_item, chunk))
            with db.transaction(), db.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id,updated_at FROM movies WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
                    ([known[k]["id"] for k in chunk if k in known],),
                )
                versions = {r["id"]: r["updated_at"] for r in cur.fetchall()}
                cur.execute(
                    "SELECT DISTINCT movie_id FROM showings WHERE movie_id=ANY(%s) AND show_date>=current_date",
                    (list(versions),),
                )
                scheduled = {r["movie_id"] for r in cur.fetchall()}
                for key, item in zip(chunk, results):
                    m = known.get(key)
                    if m and versions.get(m["id"]) != m["updated_at"]:
                        report["skipped"] += 1
                        continue
                    if isinstance(item, str):
                        report[item] += 1
                        continue
                    if isinstance(item, tmdb.SourceError):
                        report["paused" if isinstance(item, tmdb.PauseSync) else "error"] += 1
                        report["message"] = str(item)
                        if not dry and m and m["auto_sync_enabled"]:
                            cur.execute(
                                "UPDATE movies SET sync_attempted_at=now(),sync_error=%s WHERE id=%s",
                                (str(item), m["id"]),
                            )
                        continue
                    values, images, clips = item
                    if m and m["id"] in scheduled:
                        values.pop("duration_minutes", None)
                    if dry:
                        report["updated" if m else "added"] += 1
                        report["linked"] += int(bool(m and not m["tmdb_id"]))
                        report["popularity"] += int("tmdb_popularity" in values)
                        continue
                    try:
                        with db.transaction():
                            if False in images.values():
                                report["image_errors"] += 1
                            tmdb.store_images(
                                cur, values, {f: v for f, v in images.items() if v is not False}
                            )
                            if m:
                                mid = m["id"]
                                if not m["tmdb_id"]:
                                    values["tmdb_id"] = key
                                    values["manual_fields"] = list(tmdb.SYNC_FIELDS)
                                if m["auto_sync_enabled"]:
                                    values.update(
                                        last_synced_at=datetime.now(JAPAN),
                                        sync_error=None,
                                        sync_attempted_at=datetime.now(JAPAN),
                                        updated_at=datetime.now(JAPAN),
                                    )
                                if values:
                                    fields = ",".join(f"{f}=%s" for f in values)
                                    cur.execute(
                                        f"UPDATE movies SET {fields} WHERE id=%s", (*values.values(), mid)
                                    )
                            else:
                                mid = "movie-" + uuid.uuid4().hex
                                cur.execute(
                                    """INSERT INTO tmdb_releases(tmdb_id) VALUES(%s)
                                            ON CONFLICT DO NOTHING""",
                                    (key,),
                                )
                                cur.execute(
                                    "SELECT excluded FROM tmdb_releases WHERE tmdb_id=%s FOR UPDATE", (key,)
                                )
                                if cur.fetchone()["excluded"]:
                                    report["skipped"] += 1
                                    continue
                                cur.execute(
                                    f"""INSERT INTO movies(id,tmdb_id,is_published,auto_sync_enabled,
                                    last_synced_at,sync_attempted_at,{",".join(values)}) VALUES
                                    (%s,%s,FALSE,TRUE,now(),now(),{",".join(["%s"] * len(values))})
                                    ON CONFLICT(tmdb_id) DO NOTHING""",
                                    (mid, key, *values.values()),
                                )
                                if not cur.rowcount:
                                    report["skipped"] += 1
                                    continue
                            if clips and (not m or m["auto_sync_enabled"]):
                                tmdb.save_candidates(cur, mid, key, clips)
                                report["video_refresh"] += 1
                            report["updated" if m else "added"] += 1
                            report["linked"] += int(bool(m and not m["tmdb_id"]))
                            report["popularity"] += int("tmdb_popularity" in values)
                    except (Error, tmdb.SourceError, OSError):
                        report["error"] += 1
            if stop.is_set():
                report["skipped"] += len(keys) - offset - len(chunk)
                break


def sync_catalog(*, dry=False, backfill=False, daily=False):
    with db_conn() as db:
        db.autocommit = True
        if not db.execute("SELECT pg_try_advisory_lock(hashtext('hal-tmdb-catalog'))").fetchone()[0]:
            return {"busy": True}
        if (
            daily
            and db.execute("""SELECT 1 FROM catalog_runs WHERE finished_at>=current_date+time '03:00'
                AND summary->>'backfill'='false' LIMIT 1""").fetchone()
        ):
            return {"already": True}
        report = dict(
            pages=0,
            added=0,
            updated=0,
            video_refresh=0,
            error=0,
            paused=0,
            skipped=0,
            image_errors=0,
            popularity=0,
            dry=dry,
            backfill=backfill,
        )
        if not dry:
            run = db.execute("INSERT INTO catalog_runs DEFAULT VALUES RETURNING id").fetchone()[0]
        try:
            collect(db, report, dry, backfill)
        except tmdb.SourceError as exc:
            report.update(paused=1, message=str(exc))
        except Exception:
            report.update(error=report["error"] + 1, message="同期が中断しました。再実行してください。")
            logging.error("Catalog batch interrupted")
        if not dry:
            from demand import recalculate

            recalculate()
            after, upcoming, missing = (
                db.execute("""SELECT count(*),count(*) FILTER(WHERE release_date>current_date),
                count(*) FILTER(WHERE tmdb_popularity IS NULL) FROM movies""").fetchone()
            )
            report.update(after=after, upcoming=upcoming, missing=missing)
            db.execute(
                "UPDATE catalog_runs SET summary=%s,finished_at=now() WHERE id=%s", (Jsonb(report), run)
            )
        return report
