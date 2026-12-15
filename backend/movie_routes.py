import io
import re
import uuid
import warnings

from flask import Blueprint, current_app, jsonify, request, send_file, send_from_directory
from psycopg import errors
from psycopg.rows import dict_row
from werkzeug.exceptions import RequestEntityTooLarge
from PIL import Image, ImageOps, UnidentifiedImageError

from admin_auth import admin_required, failure
from tmdb import SYNC_FIELDS
from database.db import db_conn
from movie_domain import IMAGE_TYPES, MAX_IMAGE_BYTES, MOVIE_DETAIL_LIMITS, MOVIE_FIELDS, validate_movie
from movie_repository import fetch_movie, get_movie, list_movies, list_showings
from auto_schedule import ScheduleInputError, allocate_showings, daily_showings_from, schedule_message
from movie_image_storage import check_reference, read_database_image, save_image, upload_directory, uses_database

movies = Blueprint("movie_management", __name__, url_prefix="/api")
Image.MAX_IMAGE_PIXELS = 20_000_000


@movies.before_request
def body_limit():
    request.max_content_length = MAX_IMAGE_BYTES + 128 * 1024
    request.max_form_parts = 8


@movies.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    if not request.path.startswith("/api/media/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@movies.errorhandler(RequestEntityTooLarge)
def too_large(_error):
    return failure("画像は5MB以下にしてください。", 413)


@movies.get("/movies")
def public_movies():
    try:
        return jsonify(list_movies(include_times=request.args.get("include") == "showtimes",
                                   with_progress=request.args.get("progress") == "1"))
    except Exception:
        current_app.logger.exception("Movie list failed")
        return failure("作品を取得できませんでした。再試行してください。", 503)


def movie_detail(movie_id, *, admin=False):
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        movie = fetch_movie(cur, movie_id, admin=admin)
        if not movie:
            return failure("作品が見つかりません。", 404)
        showings = list_showings(cur, movie_id, admin=admin)
        detail = {"movie": movie, "showings": showings}
        if not admin:
            cur.execute("SELECT id, label, current_price AS price FROM ticket_types ORDER BY current_price DESC, id")
            detail["ticket_types"] = cur.fetchall()
    return jsonify(detail)


@movies.get("/movies/<movie_id>")
def public_movie(movie_id):
    try:
        return movie_detail(movie_id)
    except Exception:
        current_app.logger.exception("Movie detail failed")
        return failure("作品を取得できませんでした。再試行してください。", 503)


@movies.get("/admin/movies")
@admin_required
def admin_movies():
    return jsonify({"movies": list_movies(admin=True,scope=request.args.get("scope","all"))})


@movies.get("/admin/movies/<movie_id>")
@admin_required
def admin_movie(movie_id):
    return movie_detail(movie_id, admin=True)


def validated_input(*, editing=False):
    payload = request.get_json(silent=True)
    clean, problems = validate_movie(payload, editing=editing)
    if isinstance(payload, dict) and type(payload.get("is_published", True)) is not bool:
        problems["is_published"] = "公開設定を確認してください。"
    return payload, clean, problems


def missing_image(cur, clean):
    return any(url.startswith("/api/cinema/media/") and not check_reference(cur, url)
               for url in (clean["poster_image"], clean["backdrop_image"]))


@movies.post("/admin/movies")
@admin_required
def create_movie():
    payload, clean, problems = validated_input()
    if problems:
        return jsonify({"message": "入力内容を確認してください。", "errors": problems}), 422
    automatic = payload.get("auto_schedule", False)
    if type(automatic) is not bool:
        return jsonify({"message": "自動割り当ての設定を確認してください。", "errors": {"auto_schedule": "自動割り当ての設定を確認してください。"}}), 422
    try:
        daily = daily_showings_from(payload) if automatic else None
        movie_id = "movie-" + uuid.uuid4().hex
        with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
            if missing_image(cur, clean):
                return failure("画像が見つかりません。もう一度アップロードしてください。", 422)
            cur.execute(f"INSERT INTO movies (id, is_published, {', '.join(MOVIE_FIELDS)}) VALUES ({', '.join(['%s'] * (len(MOVIE_FIELDS) + 2))})",
                        (movie_id, payload.get("is_published", True), *(clean[field] for field in MOVIE_FIELDS)))
            result = allocate_showings(cur, {**clean, "id": movie_id}, daily) if automatic else None
        message = "映画を登録しました。" + (schedule_message(result) if result else "")
        return jsonify({"movie": get_movie(movie_id, admin=True), "auto_schedule": result, "message": message}), 201
    except ScheduleInputError as error:
        return jsonify({"message": str(error), "errors": error.fields}), 422
    except Exception:
        current_app.logger.exception("Movie creation and scheduling failed")
        return failure("映画と上映回を保存できませんでした。再試行してください。", 503)


@movies.post("/admin/movies/<movie_id>/auto-schedule")
@admin_required
def auto_schedule_movie(movie_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return failure("1日の上映回数を指定してください。", 422)
    try:
        daily = daily_showings_from(payload)
        with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM movies WHERE id = %s FOR UPDATE", (movie_id,))
            movie = cur.fetchone()
            if not movie:
                return failure("作品が見つかりません。", 404)
            result = allocate_showings(cur, movie, daily)
        return jsonify({"auto_schedule": result, "message": schedule_message(result)})
    except ScheduleInputError as error:
        return jsonify({"message": str(error), "errors": error.fields}), 422
    except Exception:
        current_app.logger.exception("Automatic scheduling failed")
        return failure("上映回を保存できませんでした。再試行してください。", 503)


@movies.put("/admin/movies/<movie_id>")
@admin_required
def update_movie(movie_id):
    payload, clean, problems = validated_input(editing=True)
    visibility_only = (isinstance(payload, dict) and set(payload) == {"is_published", "updated_at"}
                       and type(payload["is_published"]) is bool)
    if not isinstance(payload, dict):
        return jsonify({"message": "入力内容を確認してください。", "errors": problems}), 422
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM movies WHERE id = %s FOR UPDATE", (movie_id,))
        row = cur.fetchone()
        if not row:
            return failure("作品が見つかりません。", 404)
        if payload.get("updated_at") != row["updated_at"].isoformat():
            return failure("別の操作で作品が更新されています。再読み込みしてから編集してください。", 409)
        if row["tmdb_id"] and not visibility_only:
            for field in ("synopsis", "poster_image", "genre"):
                if not clean[field] and not row[field]:
                    problems.pop(field, None)
            if not payload.get("is_published",row["is_published"]) and clean["duration_minutes"] in (0,None) and not row["duration_minutes"]:
                clean["duration_minutes"] = None
                problems.pop("duration_minutes",None)
        if problems and not visibility_only:
            return jsonify({"message": "入力内容を確認してください。", "errors": problems}), 422
        if visibility_only:
            if not row["tmdb_id"] or (payload["is_published"] and not row["duration_minutes"]):
                return failure("作品情報を確認してください。", 422)
            cur.execute("UPDATE movies SET is_published=%s,updated_at=clock_timestamp() WHERE id=%s",
                        (payload["is_published"], movie_id))
            return jsonify({"movie": fetch_movie(cur, movie_id, admin=True), "message": "公開設定を保存しました。"})
        if not clean["screening_start"] and row["screening_start"]:
            return failure("設定済みの上映期間は空欄にできません。", 422)
        if clean["duration_minutes"] != row["duration_minutes"]:
            cur.execute("SELECT 1 FROM showings WHERE movie_id = %s AND show_date + start_time > CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tokyo' LIMIT 1", (movie_id,))
            if cur.fetchone():
                return jsonify({"message": "上映回の終了時刻に影響するため変更できません。", "errors": {"duration_minutes": "先に今後の上映回を整理してから上映時間を変更してください。"}}), 422
        cur.execute("SELECT 1 FROM showings WHERE movie_id = %s AND (show_date < %s OR show_date > %s) LIMIT 1", (movie_id, clean["screening_start"], clean["screening_end"]))
        if cur.fetchone():
            return jsonify({"message": "登録済みの上映回が期間外になります。", "errors": {"screening_end": "すべての上映回を含む期間にしてください。"}}), 422
        if missing_image(cur, clean):
            return failure("画像が見つかりません。もう一度アップロードしてください。", 422)
        # Older clients omit credits; only an explicit empty value clears them.
        fields = [field for field in MOVIE_FIELDS if field not in MOVIE_DETAIL_LIMITS or field in payload]
        if "is_published" in payload:
            clean["is_published"] = payload["is_published"]
            fields.append("is_published")
        if not row["tmdb_id"] and any(row[f] != clean[f] for f in ("title", "release_date", "duration_minutes", "is_published") if f in fields):
            cur.execute("DELETE FROM movie_previews WHERE movie_id=%s", (movie_id,))
        if row["tmdb_id"]:
            changed = {f for f in fields if f in SYNC_FIELDS and (row[f] or "") != (clean[f] or "")}
            clean["manual_fields"] = sorted(set(row["manual_fields"]) | changed)
            fields.append("manual_fields")
        cur.execute(f"UPDATE movies SET {', '.join(field + ' = %s' for field in fields)}, updated_at = clock_timestamp() WHERE id = %s",
                    (*(clean[field] for field in fields), movie_id))
    return jsonify({"movie": get_movie(movie_id, admin=True), "message": "変更を保存しました。"})


@movies.delete("/admin/movies/<movie_id>")
@admin_required
def delete_movie(movie_id):
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return failure("入力内容を確認してください。")
    try:
        with db_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT updated_at,tmdb_id FROM movies WHERE id = %s FOR UPDATE", (movie_id,))
            row = cur.fetchone()
            if not row:
                return failure("作品が見つかりません。", 404)
            if payload.get("updated_at") != row[0].isoformat():
                return failure("作品が更新されています。再読み込みしてください。", 409)
            cur.execute("SELECT 1 FROM reservation_seats rs JOIN showings s ON s.id = rs.showing_id WHERE s.movie_id = %s LIMIT 1", (movie_id,))
            if cur.fetchone():
                return failure("予約履歴のある作品は削除できません。上映終了後も履歴を保持します。", 409)
            cur.execute("SELECT id FROM showings WHERE movie_id=%s ORDER BY id FOR UPDATE",(movie_id,))
            cur.execute("""SELECT 1 FROM seat_holds h JOIN showings s ON s.id=h.showing_id
                WHERE s.movie_id=%s AND h.expires_at>clock_timestamp() LIMIT 1""",(movie_id,))
            if cur.fetchone():
                return failure("仮押さえ中の作品は削除できません。",409)
            if row[1] is not None:
                cur.execute("""INSERT INTO tmdb_releases(tmdb_id,excluded) VALUES(%s,TRUE)
                    ON CONFLICT(tmdb_id) DO UPDATE SET excluded=TRUE, jp_position=NULL""", (row[1],))
            cur.execute("DELETE FROM movies WHERE id = %s", (movie_id,))
        return jsonify({"message": "映画を削除しました。"})
    except errors.ForeignKeyViolation:
        return failure("予約が登録されたため削除できません。再読み込みしてください。", 409)


@movies.post("/admin/uploads")
@admin_required
def upload():
    try:
        file = request.files.get("image")
        if not file or file.mimetype not in IMAGE_TYPES:
            return failure("JPEG・PNG・WebP画像を選んでください。", 422)
        raw = file.read(MAX_IMAGE_BYTES + 1)
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            return failure("画像は5MB以下にしてください。", 413)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as check:
                if Image.MIME.get(check.format) != file.mimetype:
                    return failure("画像の内容と形式が一致しません。", 422)
                check.verify()
            with Image.open(io.BytesIO(raw)) as original:
                picture = ImageOps.exif_transpose(original).convert("RGB")
                picture.thumbnail((2400, 2400))
                try:
                    encoded = io.BytesIO()
                    picture.save(encoded, "WEBP", quality=88)
                    content = encoded.getvalue()
                    if len(content) > MAX_IMAGE_BYTES:
                        return failure("変換後の画像が5MBを超えています。小さい画像を選んでください。", 413)
                    filename = uuid.uuid4().hex + ".webp"
                    save_image(filename, content)
                except Exception:
                    current_app.logger.exception("Image storage failed")
                    return failure("画像を保存できませんでした。時間をおいて再試行してください。", 503)
        return jsonify({"url": f"/api/cinema/media/{filename}", "message": "画像を追加しました。"}), 201
    except RequestEntityTooLarge:
        return failure("画像は5MB以下にしてください。", 413)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return failure("画像を読み込めません。破損していない20メガピクセル以下の画像を選んでください。", 422)


@movies.get("/media/<filename>")
def media(filename):
    if not re.fullmatch(r"[a-f0-9]{32}\.webp", filename):
        return failure("画像が見つかりません。", 404)
    if uses_database():
        try:
            content = read_database_image(filename)
        except Exception:
            current_app.logger.exception("Image retrieval failed")
            return failure("画像を取得できませんでした。再試行してください。", 503)
        if content is None:
            return failure("画像が見つかりません。", 404)
        return send_file(io.BytesIO(content), mimetype="image/webp", max_age=31536000, etag=filename)
    return send_from_directory(upload_directory(), filename, mimetype="image/webp", max_age=31536000)
