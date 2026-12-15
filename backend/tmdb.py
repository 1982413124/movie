"""TMDb transport and movie metadata shared by staff and the catalog worker."""

import hashlib
import time
import math
from email.utils import parsedate_to_datetime
import io
import json
import os
import re
import uuid
from datetime import date, datetime
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode, urlsplit
from urllib.request import proxy_bypass

from flask import Blueprint, jsonify, request
from PIL import Image
from psycopg import errors
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row

from admin_auth import AdminServiceError, admin_required, failure
from database.db import db_conn
from movie_domain import MAX_IMAGE_BYTES, valid_official_site_url
from movie_image_storage import image_exists, imported_filename, store_imported_image

tmdb = Blueprint("tmdb", __name__, url_prefix="/api/admin")
SYNC_FIELDS = (
    "age_rating",
    "title",
    "synopsis",
    "genre",
    "duration_minutes",
    "release_date",
    "poster_image",
    "backdrop_image",
    "trailer_url",
    "director",
    "cast_members",
    "official_site_url",
)


class SourceError(AdminServiceError):
    pass


class PauseSync(SourceError):
    """Stop the current batch when a failure affects the entire upstream service."""


@tmdb.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def read_source(host, path, limit, headers=None, *, timeout=6):
    for attempt in range(3):
        try:
            return request_once(host, path, limit, headers, timeout)
        except PauseSync as exc:
            delay = getattr(exc, "delay", 2**attempt)
            if attempt == 2 or delay > 15:
                raise
            time.sleep(delay)


def request_once(host, path, limit, headers, timeout):
    # Do not follow redirects. Only the metadata endpoint is given authorization.
    proxy = urlsplit(os.getenv("HTTPS_PROXY", ""))
    if proxy.scheme == "http" and proxy.hostname and not proxy_bypass(host):
        client = HTTPSConnection(proxy.hostname, proxy.port or 80, timeout=timeout)
        client.set_tunnel(host, 443)
    else:
        client = HTTPSConnection(host, timeout=timeout)
    try:
        client.request("GET", path, headers=headers or {})
        response = client.getresponse()
        if response.status in (401, 403):
            problem = PauseSync("TMDbの認証に失敗しました。サーバーの設定を確認してください。")
            problem.delay = math.inf
            raise problem
        if response.status == 429:
            problem = PauseSync("TMDbの利用上限に達しました。時間をおいて再試行してください。")
            retry = response.getheader("Retry-After")
            if retry:
                try:
                    problem.delay = int(retry) if retry.isdecimal() else max(
                        0, parsedate_to_datetime(retry).timestamp() - time.time())
                except (TypeError, ValueError, OverflowError):
                    problem.delay = math.inf
            raise problem
        if response.status >= 500:
            raise PauseSync("TMDbのサービスで障害が発生しています。時間をおいて再試行してください。")
        if response.status != 200:
            raise SourceError(f"TMDbから取得できませんでした（HTTP {response.status}）。")
        body = response.read(limit + 1)
        if not body or len(body) > limit or (isinstance(response.length, int) and response.length):
            raise SourceError("TMDbの応答が不完全か、サイズが上限を超えています。")
        return body
    except TimeoutError:
        raise PauseSync("TMDbへの接続がタイムアウトしました。") from None
    except (HTTPException, OSError, ValueError):
        raise PauseSync("TMDbに接続できないか、応答が不正です。") from None
    finally:
        client.close()


def fetch(path, **params):
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    if not token:
        raise PauseSync("TMDbの認証情報が設定されていません。")
    query = urlencode({"language": "ja-JP", **params})
    body = read_source("api.themoviedb.org", f"/3/{path}?{query}", 4_000_000,
                       {"Authorization": "Bearer " + token})
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except (ValueError, RecursionError):
        raise SourceError("TMDbの応答が不正です。") from None


IMAGE_FIELDS = {"poster_image": ("poster_path", "w500"), "backdrop_image": ("backdrop_path", "w1280")}


def download_images(values):
    images = {}
    for field, (_, size) in IMAGE_FIELDS.items():
        if field not in values:
            continue
        if image_exists(imported_filename(values[field])):
            images[field] = None
            continue
        # details() has already restricted the file name. Never use the response as a host.
        filename = values[field].rsplit("/", 1)[1]
        # The proxy allows 15 seconds for one detail request and up to two images.
        raw = read_source("image.tmdb.org", f"/t/p/{size}/{filename}", MAX_IMAGE_BYTES, timeout=3)
        try:
            with Image.open(io.BytesIO(raw), formats=("JPEG",)) as picture:
                if picture.width * picture.height > 20_000_000:
                    raise ValueError()
                output = io.BytesIO()
                picture.convert("RGB").save(output, "WEBP", quality=88)
                images[field] = output.getvalue()
        except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise SourceError("TMDbの画像を読み込めませんでした。") from None
    return images


def store_images(cur, values, images):
    try:
        for field, content in images.items():
            values[field] = store_imported_image(cur, values[field], content)
    except (OSError, ValueError):
        raise SourceError("TMDbの画像を保存できませんでした。保存先を確認してください。") from None


def records(value):
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def text(value, limit):
    if not isinstance(value, str) or len(value) > limit or re.search(r"[\x00\ud800-\udfff]", value):
        return ""
    return value.strip()


def movie_title(raw):
    return text(raw.get("title"), 255) or text(raw.get("original_title"), 255)


# One request can return multiple video languages. Always prefer official Japanese material.
VIDEO_LANGUAGES = "ja,en,ko,zh,fr,de,es,it,pt,hi,th,ru,sv,da,no,fi,pl,nl,id,vi,ar,ta,te,tl,ms,tr,uk,he,cs,fa,bn,ml,kn,el,hu,ro,ca,null"


def normalize_videos(rows):
    videos = []
    for raw in rows:
        if not isinstance(raw, dict) or not all(k in raw for k in ("site", "type", "key", "official")):
            raise SourceError("予告編の形式が不正です。")
        kind = raw.get("type")
        if raw.get("site") != "YouTube" or raw.get("official") is not True or kind not in ("Trailer", "Teaser"):
            continue
        key = text(raw["key"], 11)
        if not re.fullmatch("[A-Za-z0-9_-]{11}", key):
            continue
        videos.append({"key": key, "type": kind, "language": text(raw.get("iso_639_1"), 2),
                       "site": "YouTube", "official": True, "published_at": text(raw.get("published_at"), 40)})
    videos.sort(key=lambda v: v["published_at"], reverse=True)
    videos.sort(key=lambda v: (v["language"] != "ja", v["type"] != "Trailer"))
    seen = {}
    for video in videos:
        seen.setdefault(video["key"], video)
    return list(seen.values())


def save_candidates(db, movie_id, source_id, candidates):
    db.execute("""INSERT INTO movie_previews(movie_id,source_id,candidates,synced_at)
                  VALUES(%s,%s,%s,now()) ON CONFLICT(movie_id) DO UPDATE SET
                  source_id=EXCLUDED.source_id,candidates=EXCLUDED.candidates,attempted_at=now(),
                  synced_at=now(),sync_error=NULL""", (movie_id, source_id, Jsonb(candidates)))


def details(source_id, *, syncing=False, include_trailer=True, candidates=None):
    if not 0 < source_id <= 2147483647:
        raise SourceError("TMDb作品IDが不正です。")
    sections = "credits,release_dates" + (",videos" if include_trailer else "")
    options = {"include_video_language": VIDEO_LANGUAGES} if include_trailer else {}
    raw = fetch(f"movie/{source_id}", append_to_response=sections, **options)
    # A missing translation can seed a draft but must not replace an existing title.
    title = text(raw.get("title"), 255) if syncing else movie_title(raw)
    if type(raw.get("id")) is not int or raw["id"] != source_id or not title:
        raise SourceError("TMDbの作品情報が不正です。")
    result = {"title": title, "synopsis": text(raw.get("overview"), 10000)}
    runtime = raw.get("runtime")
    if type(runtime) is int and 0 < runtime <= 600:
        result["duration_minutes"] = runtime
    site = text(raw.get("homepage"), 2000)
    if valid_official_site_url(site):
        result["official_site_url"] = site
    for field, (key, size) in IMAGE_FIELDS.items():
        path = text(raw.get(key), 120)
        if re.fullmatch(r"/[a-zA-Z0-9_-]+\.jpg", path):
            result[field] = f"https://image.tmdb.org/t/p/{size}{path}"

    def group(name):
        section = raw.get(name)
        return section if isinstance(section, dict) else {}

    def names(rows, limit, separator="、"):
        return text(separator.join(filter(None, (text(r.get("name"), 255) for r in rows))), limit)

    result["genre"] = names(records(raw.get("genres")), 100)
    result["director"] = names(
        [r for r in records(group("credits").get("crew")) if r.get("job") == "Director"], 255
    )
    result["cast_members"] = names(records(group("credits").get("cast"))[:40], 4000, "\n")
    # Production companies are not necessarily Japanese distributors.
    rows = records(group("videos").get("results"))
    videos = normalize_videos([v for v in rows if all(k in v for k in ("site", "type", "key", "official"))])
    if candidates is not None:
        candidates.extend(videos)
    for video in videos:
        if video["type"] == "Trailer":
            result["trailer_url"] = "https://www.youtube.com/watch?v=" + video["key"]
            break
    dates = []
    for region in records(group("release_dates").get("results")):
        if region.get("iso_3166_1") == "JP":
            for entry in records(region.get("release_dates")):
                if type(entry.get("type")) is int and entry["type"] in (2, 3):
                    try:
                        stamp = text(entry.get("release_date"), 60)
                        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9:.]+(?:Z|[+-][0-9:]+)?)?", stamp):
                            continue
                        day = datetime.fromisoformat(stamp).date()
                        if 1900 <= day.year <= 2200:
                            dates.append((3 - entry["type"], day, text(entry.get("certification"), 20)))
                    except ValueError:
                        continue
    if dates:
        _, result["release_date"], result["age_rating"] = min(dates)
    result["original_title"] = text(raw.get("original_title"), 255)
    result = {key: value for key, value in result.items() if value}
    for key, maximum in (("popularity", 1e30), ("vote_average", 10), ("vote_count", 2**63-1)):
        value = raw.get(key)
        if type(value) in (int, float) and 0 <= value <= maximum and (key != "vote_count" or type(value) is int):
            result["tmdb_" + key] = value
    return result


@tmdb.get("/tmdb/search")
@admin_required
def search():
    query = request.args.get("q", "").strip()
    if not 1 <= len(query) <= 150:
        return failure("作品名を150文字以内で入力してください。", 422)
    data = fetch("search/movie", query=query, region="JP", include_adult="false")
    if not isinstance(data.get("results"), list):
        raise SourceError("TMDbの検索結果が不正です。")
    items = [
        r for r in records(data["results"])
        if type(r.get("id")) is int and 0 < r["id"] <= 2147483647 and movie_title(r)
    ]
    with db_conn() as conn:
        known = dict(
            conn.execute("SELECT tmdb_id,id FROM movies WHERE tmdb_id=ANY(%s)", ([r["id"] for r in items],))
        )
    return jsonify(
        results=[
            dict(
                id=r["id"],
                title=movie_title(r),
                year=text(r.get("release_date"), 10)[:4],
                existing=known.get(r["id"]),
            )
            for r in items
        ]
    )


def stamp_popularity(values):
    if "tmdb_popularity" in values:
        from datetime import timezone
        values["popularity_updated_at"] = datetime.now(timezone.utc)


def revision(values):
    payload = json.dumps({k:v for k,v in values.items() if not k.startswith("tmdb_")}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


@tmdb.get("/tmdb/<int:source_id>")
@admin_required
def preview(source_id):
    values = details(source_id)
    result = {k: v.isoformat() if isinstance(v, date) else v for k, v in values.items()}
    return jsonify(result | {"revision": revision(values)})


@tmdb.post("/tmdb/<int:source_id>/import")
@admin_required
def import_movie(source_id):
    if not 0 < source_id <= 2147483647:
        raise SourceError("TMDb作品IDが不正です。")
    with db_conn() as conn:
        if conn.execute("SELECT 1 FROM movies WHERE tmdb_id=%s", (source_id,)).fetchone():
            return failure("この作品は取込済みです。", 409)
    candidates = []
    values = details(source_id, candidates=candidates)
    images = download_images(values)
    movie_id = "movie-" + uuid.uuid4().hex
    try:
        with db_conn() as conn, conn.cursor() as cur:
            store_images(cur, values, images)
            stamp_popularity(values)
            cur.execute(
                f"""INSERT INTO movies (id,tmdb_id,is_published,auto_sync_enabled,last_synced_at,
                sync_attempted_at,{",".join(values)}) VALUES (%s,%s,FALSE,TRUE,now(),now(),{",".join(["%s"] * len(values))})""",
                (movie_id, source_id, *values.values()),
            )
            if candidates:
                save_candidates(cur, movie_id, source_id, candidates)
    except errors.UniqueViolation:
        return failure("この作品は取込済みです。", 409)
    return jsonify(id=movie_id), 201


def sync_one(movie_id, *, version=None, expected_revision=None, restore=()):
    # Never hold a row lock during a network request.
    with db_conn() as conn:
        before = conn.execute(
            "SELECT tmdb_id,updated_at,auto_sync_enabled,manual_fields FROM movies WHERE id=%s", (movie_id,)
        ).fetchone()
    if (
        not before
        or not before[0]
        or (not version and not before[2])
        or (version and before[1].isoformat() != version)
    ):
        return "skipped"
    try:
        candidates = []
        incoming = details(before[0], syncing=True, include_trailer=bool(version), candidates=candidates)
        if version and expected_revision != revision(incoming):
            return "skipped"
        protected = set(before[3]) - set(restore)
        incoming = {key: value for key, value in incoming.items() if key not in protected}
        if not set(restore) <= (set(before[3]) & incoming.keys()):
            return "skipped"
        images = download_images(incoming)
        problem = None
    except SourceError as exc:
        problem = exc
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM movies WHERE id=%s FOR UPDATE", (movie_id,))
        movie = cur.fetchone()
        if (
            not movie
            or movie["tmdb_id"] != before[0]
            or movie["updated_at"] != before[1]
            or (not version and not movie["auto_sync_enabled"])
        ):
            return "skipped"
        if problem is None:
            try:
                store_images(cur, incoming, images)
            except SourceError as exc:
                problem = exc
        if problem:
            cur.execute(
                """UPDATE movies SET sync_error=%s,sync_attempted_at=clock_timestamp(),
                updated_at=clock_timestamp() WHERE id=%s""",
                (str(problem), movie_id),
            )
            return "paused" if isinstance(problem, PauseSync) else "error"
        if incoming.get("duration_minutes") != movie["duration_minutes"]:
            cur.execute(
                """SELECT 1 FROM showings WHERE movie_id=%s
                AND show_date+start_time > CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tokyo' LIMIT 1""",
                (movie_id,),
            )
            if cur.fetchone():
                incoming.pop("duration_minutes", None)
        if not set(restore) <= incoming.keys():
            return "skipped"
        if candidates:
            save_candidates(cur, movie_id, before[0], candidates)
        stamp_popularity(incoming)
        incoming["manual_fields"] = sorted(protected)
        assignments = ",".join(f"{field}=%s" for field in incoming)
        cur.execute(
            f"""UPDATE movies SET {assignments},auto_sync_enabled=TRUE,sync_error=NULL,
            last_synced_at=clock_timestamp(),sync_attempted_at=clock_timestamp(),updated_at=clock_timestamp()
            WHERE id=%s""",
            (*incoming.values(), movie_id),
        )
    return "success"


@tmdb.post("/movies/<movie_id>/link")
@admin_required
def link_movie(movie_id):
    data=request.get_json(silent=True)
    if not isinstance(data,dict) or type(data.get("source")) is not int:
        return failure("照合する作品を選んでください。",422)
    source=data["source"]
    values=details(source)
    if revision(values)!=data.get("revision"):
        return failure("作品情報が変わりました。再度確認してください。",409)
    stats={k:v for k,v in values.items() if k.startswith("tmdb_")}
    stamp_popularity(stats)
    stats.update(tmdb_id=source, manual_fields=list(SYNC_FIELDS))
    try:
        with db_conn() as db:
            row=db.execute("SELECT updated_at FROM movies WHERE id=%s AND tmdb_id IS NULL FOR UPDATE",
                           (movie_id,)).fetchone()
            if not row or row[0].isoformat()!=data.get("updated_at"):
                return failure("作品を再読み込みしてください。",409)
            fields=",".join(f"{k}=%s" for k in stats)
            db.execute(f"UPDATE movies SET {fields},updated_at=clock_timestamp() WHERE id=%s",
                       (*stats.values(),movie_id))
    except errors.UniqueViolation:
        return failure("このTMDB作品は登録済みです。",409)
    from demand import recalculate
    recalculate()
    return jsonify(message="照合結果を保存しました。")


@tmdb.post("/movies/<movie_id>/sync")
@admin_required
def sync_movie(movie_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get("updated_at") or data.get("confirm_overwrite") is not True:
        return failure("同期対象の上書きを確認してください。", 422)
    restore = data.get("restore_fields", [])
    if not isinstance(restore, list) or any(k not in SYNC_FIELDS for k in restore):
        return failure("自動取得に戻す項目を確認してください。", 422)
    status = sync_one(movie_id, version=data["updated_at"], expected_revision=data.get("revision"), restore=restore)
    if status == "skipped":
        return failure("同期対象外か、作品または取込内容が変わりました。改めて確認してください。", 409)
    if status in ("error", "paused"):
        return failure("同期に失敗しました。作品一覧でエラーを確認してください。", 503)
    return jsonify(message="作品情報を更新し、自動同期を再開しました。")


def sync_due():
    with db_conn() as conn:
        ids = conn.execute("""SELECT id FROM movies WHERE tmdb_id IS NOT NULL AND auto_sync_enabled
            AND (sync_attempted_at IS NULL OR sync_attempted_at <= now()-interval '24 hours')
            ORDER BY sync_attempted_at NULLS FIRST,id""").fetchall()
    for (movie_id,) in ids:
        if sync_one(movie_id) == "paused":
            return False
    return True
