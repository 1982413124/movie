"""Read models for the dashboard, booking lookup and member desk."""

from datetime import date, datetime, timedelta
from uuid import uuid4
from movie_domain import valid_official_site_url

from flask import Blueprint, g, jsonify, request
from psycopg.rows import dict_row

from admin_auth import admin_required, failure
from database.db import db_conn
from member_auth import member_required
from reservation_policy import cancellation_info
from membership import member_summary, redeem
from movie_image_storage import check_reference

operations = Blueprint("admin_operations", __name__, url_prefix="/api")
RETRY = "status='pending' AND (attempts>0 OR last_error IS NOT NULL)"


@operations.after_request
def private(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@operations.get("/admin/alerts")
@admin_required
def alerts():
    with db_conn() as conn:
        sync, unscheduled, mail = conn.execute(f"""SELECT
            (SELECT count(*) FROM movies WHERE tmdb_id IS NOT NULL AND sync_error IS NOT NULL),
            (SELECT count(*) FROM movies m WHERE m.is_published
                AND CURRENT_DATE BETWEEN m.screening_start AND m.screening_end
                AND NOT EXISTS (SELECT FROM showings s WHERE s.movie_id=m.id
                    AND s.show_date+s.start_time > CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tokyo')),
            (SELECT count(*) FROM reservation_email_outbox WHERE {RETRY})""").fetchone()
    return jsonify({"ALERT-001": sync, "ALERT-002": unscheduled, "ALERT-003": mail})


ORDER_COLUMNS = """o.id,o.order_num,o.order_status,o.user_id,u.member_code,
    COALESCE(o.user_email,u.email) AS email,o.total_amount,o.created_at,o.subtotal_amount,
    o.coupon_code,o.coupon_discount_amount,o.points_used,
    count(rs.id) AS seat_count,string_agg(DISTINCT rs.movie_title_at_purchase, ', ') AS movie_title"""
ORDER_FROM = """FROM orders o LEFT JOIN users u ON u.id=o.user_id
    LEFT JOIN reservation_seats rs ON rs.order_id=o.id"""
GROUP_ORDER = "GROUP BY o.id,u.id"


def serial(row):
    return {k: v.isoformat() if isinstance(v, (date, datetime)) else v for k, v in row.items()}


@operations.post("/admin/reservations/search")
@admin_required
def reservations():
    # Keep email addresses out of access logs and browser history.
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or any(not isinstance(v, str) or len(v) > 255 for v in data.values()):
        return failure("検索条件を確認してください。", 422)
    where, params = [], []
    for key, predicate in (
        ("email", "(lower(o.user_email)=lower(%s) OR lower(u.email)=lower(%s))"),
        ("member_id", "(u.member_code=upper(%s) OR o.user_id::text=%s)"),
        ("order_num", "strpos(lower(o.order_num),lower(%s))>0"),
        ("status", "o.order_status=%s"),
        (
            "movie",
            """EXISTS (SELECT FROM reservation_seats r WHERE r.order_id=o.id
            AND strpos(lower(r.movie_title_at_purchase),lower(%s))>0)""",
        ),
        ("created_date", "o.created_at::date=%s"),
        (
            "show_date",
            """EXISTS (SELECT FROM reservation_seats r JOIN showings s ON s.id=r.showing_id
            WHERE r.order_id=o.id AND s.show_date=%s)""",
        ),
    ):
        value = data.get(key, "").strip()
        if not value:
            continue
        if key.endswith("_date"):
            try:
                value = date.fromisoformat(value)
            except ValueError:
                return failure("日付を確認してください。", 422)
        where.append(predicate)
        params.extend([value] * predicate.count("%s"))
    if data.get("retry") == "1":
        where.append(f"EXISTS (SELECT FROM reservation_email_outbox WHERE order_id=o.id AND {RETRY})")
    direction = "ASC" if data.get("sort") == "oldest" else "DESC"
    offset = data.get("offset", "0")
    if not offset.isdecimal() or len(offset) > 9:
        return failure("表示位置を確認してください。", 422)
    conditions = " AND ".join(where) or "TRUE"
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""SELECT {ORDER_COLUMNS} {ORDER_FROM} WHERE {conditions} {GROUP_ORDER}
            ORDER BY o.created_at {direction},o.id {direction} LIMIT 101 OFFSET %s""",
            (*params, int(offset)),
        )
        rows = cur.fetchall()
        return jsonify(reservations=[serial(row) for row in rows[:100]], more=len(rows) > 100)


@operations.get("/admin/reservations/<int:order_id>")
@admin_required
def reservation_detail(order_id):
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT {ORDER_COLUMNS} {ORDER_FROM} WHERE o.id=%s {GROUP_ORDER}", (order_id,))
        row = cur.fetchone()
        if not row:
            return failure("予約が見つかりません。", 404)
        result = serial(row)
        for key, sql in (
            (
                "seats",
                """SELECT st.seat_label,s.show_date,r.showing_time,r.screen_name,r.ticket_type_label,
                r.price_at_purchase FROM reservation_seats r JOIN seats st ON st.id=r.seat_id
                JOIN showings s ON s.id=r.showing_id WHERE r.order_id=%s ORDER BY r.id""",
            ),
            ("foods", "SELECT name,quantity,subtotal FROM food_order_details WHERE order_id=%s ORDER BY id"),
            (
                "payments",
                "SELECT payment_status,payment_amount,paid_at FROM payments WHERE order_id=%s ORDER BY id",
            ),
            (
                "emails",
                """SELECT event_type,status,attempts,next_attempt_at,last_error
                FROM reservation_email_outbox WHERE order_id=%s ORDER BY id""",
            ),
        ):
            cur.execute(sql, (order_id,))
            result[key] = [serial(r) for r in cur.fetchall()]
    result.update(cancellation_info(row["order_status"], [(s["show_date"],s["showing_time"]) for s in result["seats"]]))
    return jsonify(result)


@operations.get("/admin/members")
@admin_required
def members():
    code = request.args.get("code", "").strip().upper()
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """SELECT id,member_code,name FROM users WHERE role='USER'
            AND (%s='' OR member_code=%s OR id::text=%s) ORDER BY id DESC LIMIT 100""",
            (code, code, code),
        )
        return jsonify(members=cur.fetchall())


@operations.get("/admin/members/<int:user_id>")
@admin_required
def member_detail(user_id):
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """SELECT u.id,u.member_code,u.name,u.email,u.created_at,COALESCE(p.balance,0) AS points
            FROM users u LEFT JOIN point_accounts p ON p.user_id=u.id WHERE u.id=%s""",
            (user_id,),
        )
        user = cur.fetchone()
        if not user:
            return failure("会員が見つかりません。", 404)
        summary = member_summary(conn, user_id)
        cur.execute(
            "SELECT id,order_num,order_status,total_amount FROM orders WHERE user_id=%s ORDER BY id DESC",
            (user_id,),
        )
        return jsonify(user=serial(user), membership=summary, reservations=cur.fetchall())


@operations.get("/member/benefits")
@member_required
def own_benefits():
    with db_conn() as conn:
        return jsonify(member_summary(conn, g.member["id"]))


@operations.post("/admin/members/<int:user_id>/benefits/<int:benefit_id>/use")
@admin_required
def use_benefit(user_id, benefit_id):
    with db_conn() as conn, conn.cursor() as cur:
        if not redeem(cur, user_id, benefit_id):
            return failure("この特典は利用済みか、利用条件を満たしていません。", 409)
    return jsonify(message="特典を利用しました。")


@operations.get("/catalog-images")
def catalog_images():
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT id,image_url FROM foods WHERE is_active AND image_url IS NOT NULL")
        foods = {r["id"]: r["image_url"] for r in cur.fetchall()}
        cur.execute("""SELECT id,title,image_url FROM site_contents WHERE content_type='banner'
            AND is_active AND image_url IS NOT NULL AND (starts_at IS NULL OR starts_at<=now())
            AND (ends_at IS NULL OR ends_at>now()) ORDER BY display_order,id""")
        if request.args.get("menu") != "1":
            return jsonify(foods=foods, banners=cur.fetchall())
        cur.execute("""SELECT id,name,current_price AS price,category,size,description,allergen_info
            FROM foods WHERE is_active ORDER BY display_order,id""")
        menu = cur.fetchall()
        cur.execute("""SELECT c.id,c.title,c.image_url,c.content_type,c.body,c.link_url,c.food_id
            FROM site_contents c LEFT JOIN foods f ON f.id=c.food_id
            WHERE c.is_active AND (c.food_id IS NULL OR f.is_active)
            AND (c.starts_at IS NULL OR c.starts_at<=now()) AND (c.ends_at IS NULL OR c.ends_at>now())
            ORDER BY c.display_order,c.id""")
        content = cur.fetchall()
        return jsonify(foods=foods,menu=menu,banners=[c for c in content if c["content_type"]=="banner"],
                       notices=[c for c in content if c["content_type"]!="banner"])


@operations.get("/admin/catalog-images")
@admin_required
def image_list():
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT *,name AS title FROM foods ORDER BY display_order,id")
        foods = [serial(r) for r in cur.fetchall()]
        cur.execute("""SELECT * FROM site_contents ORDER BY display_order,id""")
        return jsonify(foods=foods, banners=[serial(r) for r in cur.fetchall()])


@operations.put("/admin/foods/<food_id>/image")
@admin_required
def food_image(food_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or "image_url" not in data:
        return failure("商品画像を指定してください。", 422)
    with db_conn() as conn:
        row = conn.execute("SELECT updated_at FROM foods WHERE id=%s FOR UPDATE", (food_id,)).fetchone()
        if not row:
            return failure("商品が見つかりません。", 404)
        if data.get("updated_at") != (row[0].isoformat() if row[0] else None):
            return failure("商品が更新されています。再読み込みしてください。", 409)
        url = data["image_url"]
        if url is not None and not check_reference(conn, url):
            return failure("商品画像をもう一度アップロードしてください。", 422)
        conn.execute("UPDATE foods SET image_url=%s,updated_at=clock_timestamp() WHERE id=%s", (url, food_id))
    return jsonify(message="商品画像を保存しました。")


@operations.post("/admin/foods")
@operations.put("/admin/foods/<food_id>")
@admin_required
def save_food(food_id=None):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return failure("商品情報を確認してください。", 422)
    title, price, active = data.get("title"),data.get("current_price"),data.get("is_active")
    order = data.get("display_order",0)
    if (not isinstance(title,str) or not title.strip() or type(price) is not int or not 0 <= price <= 1000000
            or type(active) is not bool or type(order) is not int or not 0 <= order <= 2147483647):
        return failure("商品名、価格、販売状態、表示順を確認してください。", 422)
    fields = []
    for key, limit in (("category",100),("size",30),("description",4000),("allergen_info",2000)):
        value = data.get(key)
        if value is not None and (not isinstance(value,str) or len(value)>limit):
            return failure("商品情報の長さを確認してください。",422)
        fields.append(value.strip() or None if value else None)
    if len(title.strip())+len(fields[1] or "")+bool(fields[1]) > 150:
        return failure("サイズを含む商品名を150文字以内にしてください。",422)
    url = data.get("image_url")
    with db_conn() as conn:
        if food_id:
            row = conn.execute("SELECT updated_at FROM foods WHERE id=%s FOR UPDATE",(food_id,)).fetchone()
            if not row or data.get("updated_at") != row[0].isoformat():
                return failure("商品が変更されました。再読み込みしてください。",409)
        if url is not None and not check_reference(conn,url):
            return failure("画像を再登録してください。",422)
        values = (title.strip(),price,active,order,url,*fields)
        if food_id:
            conn.execute("""UPDATE foods SET name=%s,current_price=%s,is_active=%s,display_order=%s,
                image_url=%s,category=%s,size=%s,description=%s,allergen_info=%s,updated_at=clock_timestamp()
                WHERE id=%s""",(*values,food_id))
        else:
            food_id="food-"+uuid4().hex
            conn.execute("""INSERT INTO foods(name,current_price,is_active,display_order,image_url,category,
                size,description,allergen_info,id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(*values,food_id))
    return jsonify(id=food_id,message="商品を保存しました。"), 201 if request.method=="POST" else 200


@operations.post("/admin/banners")
@operations.put("/admin/banners/<int:banner_id>")
@operations.delete("/admin/banners/<int:banner_id>")
@admin_required
def save_banner(banner_id=None):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return failure("バナー情報を確認してください。", 422)
    with db_conn() as conn:
        if banner_id is not None:
            row = conn.execute(
                """SELECT updated_at, starts_at, ends_at FROM site_contents WHERE id=%s
                FOR UPDATE""",
                (banner_id,),
            ).fetchone()
            if not row:
                return failure("バナーが見つかりません。", 404)
            if data.get("updated_at") != row[0].isoformat():
                return failure("バナーが更新されています。再読み込みしてください。", 409)
            if request.method == "DELETE":
                conn.execute("DELETE FROM site_contents WHERE id=%s", (banner_id,))
                return jsonify(message="バナーを削除しました。")
        title, url, active = data.get("title"), data.get("image_url"), data.get("is_active", False)
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 150 or type(active) is not bool:
            return failure("タイトルと公開設定を確認してください。", 422)
        kind = data.get("content_type","banner")
        food = data.get("food_id") if kind=="food_recommendation" else None
        if kind not in ("banner","food_recommendation","notice") or (kind=="food_recommendation" and
                (not isinstance(food,str) or not conn.execute("SELECT 1 FROM foods WHERE id=%s",(food,)).fetchone())):
            return failure("掲載種別と商品を確認してください。",422)
        order = data.get("display_order",0)
        body, link = data.get("body"),data.get("link_url") or None
        if (type(order) is not int or not 0<=order<=2147483647 or (link and not valid_official_site_url(link))
                or (body is not None and (not isinstance(body,str) or len(body)>4000))):
            return failure("説明、リンク先、表示順を確認してください。",422)
        try:
            start = date.fromisoformat(data["start_day"]) if data.get("start_day") else None
            end = date.fromisoformat(data["end_day"])+timedelta(days=1) if data.get("end_day") else None
            if banner_id is not None:
                if "start_day" not in data and row[1]:
                    start = row[1].date()
                if "end_day" not in data and row[2]:
                    end = row[2].date()
            if start and end and start>=end:
                raise ValueError()
        except (TypeError,ValueError,OverflowError):
            return failure("掲載期間を確認してください。",422)
        if ((active and kind=="banner") or url is not None) and not check_reference(conn, url):
            return failure("バナー画像をアップロードしてください。", 422)
        values=(kind,title.strip(),url,active,body,link,order,food,start,end)
        if banner_id is None:
            banner_id = conn.execute("""INSERT INTO site_contents(content_type,title,image_url,is_active,body,
                link_url,display_order,food_id,starts_at,ends_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id""",values).fetchone()[0]
            return jsonify(id=banner_id,message="掲載内容を登録しました。"),201
        conn.execute("""UPDATE site_contents SET content_type=%s,title=%s,image_url=%s,is_active=%s,
            body=%s,link_url=%s,display_order=%s,food_id=%s,
            starts_at=CASE WHEN %s THEN %s ELSE starts_at END,
            ends_at=CASE WHEN %s THEN %s ELSE ends_at END,updated_at=clock_timestamp() WHERE id=%s""",
            (*values[:8],"start_day" in data,start,"end_day" in data,end,banner_id))
        return jsonify(id=banner_id,message="掲載内容を保存しました。")


@operations.get("/admin/sales")
@admin_required
def sales():
    unit = request.args.get("unit", "day")
    if unit not in ("day", "week", "month"):
        return failure("集計単位を確認してください。", 422)
    try:
        start, end = (date.fromisoformat(request.args.get(key, "")) for key in ("from", "to"))
        if not 0 <= (end - start).days <= 366:
            raise ValueError
    except ValueError:
        return failure("集計期間は開始日から1年以内で指定してください。", 422)
    with db_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        # Each payment contributes one purchase and, if applicable, a separate negative event.
        cur.execute("""WITH events AS (
            SELECT o.id, p.payment_status, p.payment_amount, o.coupon_discount_amount + o.points_used AS discount,
                   e.sign, date_trunc(%s,e.at_time)::date AS period
            FROM payments p JOIN orders o ON p.order_id=o.id
            CROSS JOIN LATERAL (VALUES (p.paid_at,1),
                (CASE WHEN p.payment_status='refunded' THEN o.cancelled_at END,-1)) e(at_time,sign)
            WHERE p.payment_status IN ('paid','refunded') AND e.at_time::date BETWEEN %s AND %s
        ), tickets AS (
            SELECT r.order_id, r.movie_title_at_purchase AS label, sum(r.price_at_purchase) AS amount
            FROM reservation_seats r WHERE r.order_id IN (SELECT id FROM events) GROUP BY 1,2
        ), foods AS (
            SELECT f.order_id,f.name AS label,sum(f.subtotal) AS amount
            FROM food_order_details f WHERE f.order_id IN (SELECT id FROM events) GROUP BY 1,2
        ), totals AS (
            SELECT e.*, (SELECT sum(amount) FROM tickets WHERE order_id=e.id) AS ticket,
                   (SELECT sum(amount) FROM foods WHERE order_id=e.id) AS food FROM events e
        )
        SELECT period::text, sum(sign*payment_amount)::bigint AS net,
            sum(CASE WHEN sign=-1 THEN payment_amount ELSE 0 END) AS refunded,
            sum(sign*discount) AS discount,coalesce(sum(sign*ticket),0)::bigint AS ticket,
            coalesce(sum(sign*food),0)::bigint AS food,
            count(*) FILTER(WHERE payment_status='paid' AND ticket IS NOT NULL) AS orders,
            count(*) FILTER(WHERE payment_status='paid' AND ticket IS NOT NULL AND food IS NOT NULL) AS combined
        FROM totals GROUP BY period ORDER BY period""", (unit, start, end))
        periods = cur.fetchall()
        cur.execute("""WITH events AS (
            SELECT o.id, e.sign FROM payments p JOIN orders o ON p.order_id=o.id
            CROSS JOIN LATERAL (VALUES (p.paid_at,1),
                (CASE WHEN p.payment_status='refunded' THEN o.cancelled_at END,-1)) e(at_time,sign)
            WHERE p.payment_status IN ('paid','refunded') AND e.at_time::date BETWEEN %s AND %s)
            SELECT 'movie' AS kind, r.movie_title_at_purchase AS label, sum(e.sign*r.price_at_purchase) AS amount
            FROM events e JOIN reservation_seats r ON r.order_id=e.id GROUP BY r.movie_title_at_purchase
            UNION ALL SELECT 'food',f.name,sum(e.sign*f.subtotal)
            FROM events e JOIN food_order_details f ON f.order_id=e.id GROUP BY f.name ORDER BY amount DESC""", (start,end))
        items = cur.fetchall()
        cur.execute("""SELECT s.id,s.show_date::text,s.start_time::text,m.title,sc.name,sc.seat_count,
            count(o.id) AS occupied FROM showings s JOIN screens sc ON sc.id=s.screen_id
            JOIN movies m ON m.id=s.movie_id LEFT JOIN reservation_seats r ON r.showing_id=s.id AND r.released_at IS NULL
            LEFT JOIN orders o ON o.id=r.order_id AND o.order_status='paid'
            WHERE s.show_date BETWEEN %s AND %s GROUP BY s.id,m.title,sc.id ORDER BY s.show_date,s.start_time""", (start,end))
        return jsonify(periods=periods, items=items, screenings=cur.fetchall())
