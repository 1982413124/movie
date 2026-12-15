import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request
from psycopg import errors
from psycopg.rows import dict_row

from admin_auth import admin_required, failure
from database.db import db_conn
from movie_domain import japan_today
from movie_repository import fetch_movie, list_showings
from screening_service import LAYOUTS, TICKET_PRICES, ensure_screen_seats, room_has_conflict
from seat_holds import owner_hash

schedule = Blueprint("cinema_schedule", __name__, url_prefix="/api")


@schedule.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@schedule.get("/admin/operations")
@admin_required
def operations():
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT sc.id, sc.name, sc.seat_count, sc.is_active, sc.updated_at::text AS version, t.theater_name,
            (SELECT json_object_agg(row_name,n) FROM (SELECT row_name,count(*) AS n FROM seats
                WHERE screen_id=sc.id GROUP BY row_name) rows) AS layout
            FROM screens sc JOIN theaters t ON t.id = sc.theater_id ORDER BY sc.name""")
        screens = cur.fetchall()
        cur.execute("SELECT id,theater_name FROM theaters ORDER BY id")
        theaters = cur.fetchall()
        cur.execute("SELECT id,label,current_price FROM ticket_types ORDER BY current_price DESC,id")
        tickets = cur.fetchall()
        cur.execute("""SELECT o.id, o.order_num, o.order_status, o.total_amount, o.created_at,
            count(rs.id) AS seat_count, string_agg(DISTINCT rs.movie_title_at_purchase, ', ') AS movie_title
            FROM orders o LEFT JOIN reservation_seats rs ON rs.order_id = o.id
            GROUP BY o.id ORDER BY o.created_at DESC LIMIT 100""")
        reservations = cur.fetchall()
        for row in reservations:
            row["created_at"] = row["created_at"].isoformat()
        showings = list_showings(cur, admin=True)
    return jsonify({"screens": screens, "reservations": reservations, "showings": showings,
                    "theaters": theaters, "tickets": tickets, "layouts": LAYOUTS})


@schedule.put("/admin/screens/<screen_id>")
@admin_required
def update_screen(screen_id):
    data = request.get_json(silent=True)
    if (not isinstance(data, dict) or type(data.get("is_active")) is not bool
            or not isinstance(data.get("name"), str) or not 1 <= len(data["name"].strip()) <= 100
            or not isinstance(data.get("version"), str)):
        return failure("スクリーン名と利用設定を確認してください。", 422)
    try:
        with db_conn() as conn:
            row = conn.execute("""UPDATE screens SET name=%s,is_active=%s,updated_at=clock_timestamp()
                WHERE id=%s AND updated_at::text=%s RETURNING id""",
                (data["name"].strip(), data["is_active"], screen_id, data["version"])).fetchone()
            if not row:
                return failure("スクリーンが変更されました。再読み込みしてください。", 409)
        return jsonify(message="スクリーンを更新しました。")
    except errors.UniqueViolation:
        return failure("この劇場に同名のスクリーンがあります。", 409)


@schedule.post("/admin/screens")
@admin_required
def create_screen():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("name"), str) or not 1 <= len(data["name"].strip()) <= 100:
        return failure("スクリーン名を100文字以内で入力してください。", 422)
    if (not isinstance(data.get("layout"), str) or data["layout"] not in LAYOUTS
            or type(data.get("theater_id")) is not int or "seat_count" in data):
        return failure("劇場と座席配置を選択してください。", 422)
    rows, columns = LAYOUTS[data["layout"]]
    screen_id = "room-" + uuid.uuid4().hex
    try:
        with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""INSERT INTO screens(id,theater_id,name,seat_count)
                VALUES (%s,%s,%s,%s) RETURNING id,seat_count""",
                        (screen_id, data["theater_id"], data["name"].strip(), rows * columns))
            ensure_screen_seats(cur, cur.fetchone())
            cur.execute("""UPDATE screens SET seat_count=(SELECT count(*) FROM seats WHERE screen_id=%s)
                WHERE id=%s RETURNING seat_count""", (screen_id, screen_id))
            count = cur.fetchone()["seat_count"]
            if count != rows * columns:
                raise RuntimeError("Incomplete seat layout")
        return jsonify(id=screen_id, seat_count=count), 201
    except errors.UniqueViolation:
        return failure("この劇場に同名のスクリーンがあります。", 409)
    except errors.ForeignKeyViolation:
        return failure("劇場が見つかりません。", 422)


@schedule.post("/admin/showings")
@schedule.put("/admin/showings/<showing_id>")
@admin_required
def save_showing(showing_id=None):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return failure("上映情報を入力してください。", 422)
    if (payload.get("presentation_type", "standard") not in ("standard", "subtitled", "dubbed")
            or payload.get("publication_status", "on_sale") not in ("draft", "on_sale", "stopped")):
        return failure("上映形式と販売状態を確認してください。", 422)
    prices = payload.get("prices", {})
    if not isinstance(prices, dict) or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in prices.values()):
        return failure("個別価格は0〜1,000,000円の整数で指定してください。", 422)
    if not all(isinstance(payload.get(key), str) for key in ("movie_id", "screen_id")):
        return failure("作品とスクリーンを選択してください。", 422)
    try:
        show_date = date.fromisoformat(payload.get("show_date", ""))
        start = datetime.strptime(payload.get("start_time", ""), "%H:%M")
        if show_date < japan_today():
            return failure("今日以降の上映日を指定してください。", 422)
        if datetime.combine(show_date, start.time(), ZoneInfo("Asia/Tokyo")) <= datetime.now(ZoneInfo("Asia/Tokyo")):
            return failure("現在より後の開始時刻を指定してください。", 422)
    except (TypeError, ValueError):
        return failure("上映日と開始時刻を確認してください。", 422)
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM movies WHERE id = %s FOR SHARE", (payload.get("movie_id"),))
        movie = cur.fetchone()
        if not movie or not movie["duration_minutes"] or not movie["screening_start"] or not movie["screening_end"] or not movie["screening_start"] <= show_date <= movie["screening_end"]:
            return failure("作品の上映期間内の日付を選んでください。", 422)
        trailer,cleaning=0,20
        if showing_id:
            cur.execute("SELECT trailer_minutes,cleaning_minutes FROM showings WHERE id=%s",(showing_id,))
            timing=cur.fetchone()
            if timing:
                trailer,cleaning=timing["trailer_minutes"],timing["cleaning_minutes"]
        end = start + timedelta(minutes=movie["duration_minutes"]+trailer)
        if end.date() != start.date():
            return failure("日付をまたぐ上映は登録できません。", 422)
        if prices:
            cur.execute("SELECT id FROM ticket_types WHERE id=ANY(%s)", (list(prices),))
            if len(cur.fetchall()) != len(prices):
                return failure("未登録の券種です。", 422)
        rooms = [payload["screen_id"]]
        if showing_id:
            cur.execute("SELECT screen_id FROM showings WHERE id=%s", (showing_id,))
            previous = cur.fetchone()
            if not previous:
                return failure("上映回が見つかりません。", 404)
            rooms.append(previous["screen_id"])
        # Use the allocator's lock order. Check the version after locking both rooms.
        cur.execute("SELECT * FROM screens WHERE id=ANY(%s) ORDER BY id FOR UPDATE", (rooms,))
        screen = next((s for s in cur.fetchall() if s["id"] == rooms[0]), None)
        if not screen or not screen["is_active"]:
            return failure("スクリーンが見つかりません。", 422)
        values = (movie["id"], screen["id"], show_date, start.time(), end.time())
        if showing_id:
            cur.execute("""SELECT movie_id,screen_id,show_date,start_time,end_time::text,
                presentation_type,updated_at FROM showings WHERE id=%s FOR UPDATE""", (showing_id,))
            old = cur.fetchone()
            if not old or old["updated_at"].isoformat() != payload.get("updated_at"):
                return failure("上映回が更新されています。再読み込みしてください。", 409)
            if datetime.combine(
                    old["show_date"], old["start_time"], ZoneInfo("Asia/Tokyo")) <= datetime.now(ZoneInfo("Asia/Tokyo")):
                return failure("開始済みの上映は編集できません。", 409)
            if payload.get("presentation_type",old["presentation_type"]) != old["presentation_type"] or values[:-1] != tuple(old[k] for k in ("movie_id","screen_id","show_date","start_time")) or str(values[-1])!=old["end_time"]:
                cur.execute("""SELECT 1 FROM reservation_seats WHERE showing_id=%s UNION ALL
                    SELECT 1 FROM seat_holds WHERE showing_id=%s AND expires_at>clock_timestamp() LIMIT 1""",
                            (showing_id, showing_id))
                if cur.fetchone():
                    return failure("予約履歴または仮押さえがあるため、料金と販売状態だけ変更できます。", 409)
        if room_has_conflict(cur, screen["id"], show_date, start.time(), end.time(), showing_id, cleaning):
            return failure("このスクリーンの上映が重なるか、上映間隔が20分未満になります。", 409)
        editing = bool(showing_id)
        if editing:
            cur.execute("""UPDATE showings SET movie_id=%s,screen_id=%s,show_date=%s,start_time=%s,
                end_time=%s,updated_at=clock_timestamp() WHERE id=%s""", (*values, showing_id))
        else:
            showing_id = "show-" + uuid.uuid4().hex
            cur.execute("""INSERT INTO showings (id, movie_id, screen_id, show_date, start_time, end_time)
                VALUES (%s, %s, %s, %s, %s, %s)""", (showing_id, *values))
        if "presentation_type" in payload or "publication_status" in payload:
            cur.execute("""UPDATE showings SET presentation_type=COALESCE(%s,presentation_type),
                publication_status=COALESCE(%s,publication_status) WHERE id=%s""",
                (payload.get("presentation_type"),payload.get("publication_status"),showing_id))
        if "prices" in payload:
            cur.execute("DELETE FROM showing_ticket_prices WHERE showing_id=%s", (showing_id,))
            cur.executemany("INSERT INTO showing_ticket_prices(showing_id,ticket_type_id,price) VALUES (%s,%s,%s)",
                            [(showing_id, ticket, price) for ticket, price in prices.items()])
        ensure_screen_seats(cur, screen)
    return jsonify(id=showing_id, message="上映回を保存しました。"), 200 if editing else 201


@schedule.delete("/admin/showings/<showing_id>")
@admin_required
def delete_showing(showing_id):
    try:
        with db_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM showings WHERE id=%s FOR UPDATE",(showing_id,))
            cur.execute("SELECT 1 FROM seat_holds WHERE showing_id=%s AND expires_at>now() LIMIT 1",(showing_id,))
            if cur.fetchone():
                return failure("仮押さえ中の上映回は削除できません。",409)
            cur.execute("DELETE FROM showings WHERE id = %s RETURNING id", (showing_id,))
            if not cur.fetchone():
                return failure("上映回が見つかりません。", 404)
        return jsonify({"message": "上映回を削除しました。"})
    except errors.ForeignKeyViolation:
        return failure("予約履歴のある上映回は削除できません。", 409)


@schedule.get("/screenings/<showing_id>")
def showing_detail(showing_id):
    try:
        with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
            showing = next(iter(list_showings(cur, showing_id=showing_id)), None)
            if not showing:
                return failure("上映回が見つかりません。", 404)
            movie = fetch_movie(cur, showing["movie_id"])
            if not movie:
                return failure("上映回が見つかりません。", 404)
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            cur.execute("""SELECT st.id, st.row_name, st.seat_number, st.seat_label,
                EXISTS (SELECT 1 FROM reservation_seats rs JOIN orders o ON o.id = rs.order_id
                    WHERE rs.seat_id = st.id AND rs.showing_id = %s AND rs.released_at IS NULL
                    AND o.order_status IN ('pending', 'paid')) AS reserved,
                h.expires_at AS hold_expires_at, COALESCE(h.owner_hash = %s, FALSE) AS held_by_me
                FROM seats st LEFT JOIN seat_holds h ON h.seat_id = st.id
                    AND h.showing_id = %s AND h.expires_at > %s
                WHERE st.screen_id = %s ORDER BY st.row_name, st.seat_number""",
                        (showing_id, owner_hash(), showing_id, now, showing["screen_id"]))
            seats = cur.fetchall()
            for seat in seats:
                seat["hold_expires_at"] = seat["hold_expires_at"].isoformat() if seat["hold_expires_at"] else None
            cur.execute(TICKET_PRICES + " ORDER BY t.current_price DESC,t.id", (showing_id,))
            ticket_types = cur.fetchall()
        return jsonify({"showing": showing, "movie": movie, "seats": seats,
                        "ticket_types": ticket_types, "server_now": now.isoformat()})
    except Exception:
        current_app.logger.exception("Showing detail failed")
        return failure("上映情報を取得できませんでした。", 503)
