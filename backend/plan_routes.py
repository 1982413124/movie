"""Drafts never enter showings until the explicit, versioned approval transaction."""

import hashlib
import json
import uuid
from datetime import timedelta
from movie_domain import japan_today
from functools import wraps

from flask import Blueprint, jsonify, request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from admin_auth import admin_required, failure
from database.db import db_conn
from planner import PlanError, dates, generate, require, validate
from screening_service import ensure_screen_seats

plans = Blueprint("plans", __name__, url_prefix="/api/admin/plans")


def snapshot(cur, cfg, lock=False):
    days = dates(cfg)
    cur.execute(
        """SELECT id, title, duration_minutes, is_published, release_date::text,
        screening_start::text, screening_end::text, demand_score,demand_basis,
        coalesce(candidate,is_published AND screening_start IS NOT NULL AND screening_end IS NOT NULL) candidate
        FROM movies ORDER BY id"""
        + (" FOR SHARE" if lock else "")
    )
    films = {m["id"]: m for m in cur.fetchall()}
    cur.execute(
        "SELECT id,name,seat_count FROM screens WHERE is_active ORDER BY id" + (" FOR UPDATE" if lock else "")
    )
    rooms = {r["id"]: r for r in cur.fetchall()}
    cur.execute(
        """SELECT s.id, movie_id AS movie, screen_id AS room, show_date::text AS day,
        floor(extract(epoch FROM start_time)/60)::int AS start,
        ceil(extract(epoch FROM end_time)/60)::int AS "end",
        s.updated_at::text version, publication_status,cleaning_minutes AS clean, true AS existing,
        EXISTS(SELECT FROM reservation_seats rs WHERE rs.showing_id=s.id) reserved,
        EXISTS(SELECT FROM seat_holds h WHERE h.showing_id=s.id AND h.expires_at>now()) held
        FROM showings s WHERE show_date BETWEEN %s::date-1 AND %s::date+1 ORDER BY s.id"""
        + (" FOR UPDATE OF s" if lock else ""),
        (days[0], days[-1]),
    )
    existing = cur.fetchall()
    # New holds or ticket sales cannot change the room footprint. All existing shows stay immutable.
    footprint = [{k: v for k, v in s.items() if k not in ("reserved", "held")} for s in existing]
    baseline = hashlib.sha256(json.dumps([footprint, rooms], sort_keys=True).encode()).hexdigest()
    return films, rooms, existing, baseline


def insert_plan(cur, cfg, baseline, slots, result, batch=None):
    cur.execute(
        """INSERT INTO schedule_plans(settings,baseline,slots,result,batch_key)
        VALUES(%s,%s,%s,%s,%s) RETURNING id::text""",
        (Jsonb(cfg), baseline, Jsonb(slots), Jsonb(result), batch),
    )
    return cur.fetchone()["id"]


def weekly(today, length):
    first = today + timedelta(days=7 - today.weekday())
    cfg = dict(first=first.isoformat(), last=(first + timedelta(days=length - 1)).isoformat())
    with db_conn() as db, db.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('hal-weekly')) acquired")
        if not cur.fetchone()["acquired"]:
            return
        cur.execute(
            """SELECT 1 FROM schedule_plans WHERE batch_key=%s OR (published_at IS NULL AND
            settings->>'first'<=%s AND settings->>'last'>=%s) LIMIT 1""",
            (first, cfg["last"], cfg["first"]),
        )
        if cur.fetchone():
            return
        films, rooms, existing, baseline = snapshot(cur, cfg)
        slots, result = generate(cfg, films, rooms, existing, [])
        if slots:
            return insert_plan(cur, cfg, baseline, slots, result, first)


def api(fn):
    @admin_required
    @wraps(fn)
    def handler(*args, **kwargs):
        try:
            with db_conn() as db, db.cursor(row_factory=dict_row) as cur:
                data = request.get_json(silent=True) if request.method != "GET" else {}
                require(isinstance(data, dict), "入力内容を確認してください。")
                return fn(cur, data, *args, **kwargs)
        except PlanError as exc:
            return jsonify(message=str(exc), status=exc.status), 422

    return handler


@plans.get("")
@api
def listing(cur, data):
    cur.execute("""SELECT id::text,version,settings->>'first' AS first,settings->>'last' AS last,
        jsonb_array_length(slots) AS count,updated_at::text,batch_key IS NOT NULL AS weekly
        FROM schedule_plans WHERE published_at IS NULL ORDER BY updated_at DESC""")
    return jsonify(plans=cur.fetchall())


@plans.post("")
@api
def create(cur, cfg):
    films, rooms, existing, baseline = snapshot(cur, cfg)
    slots, result = generate(cfg, films, rooms, existing, [])
    key = insert_plan(cur, cfg, baseline, slots, result)
    return jsonify(id=key, settings=cfg, version=1, result=result, slots=slots, existing=existing), 201


@plans.get("/<uuid:key>")
@plans.put("/<uuid:key>")
@plans.delete("/<uuid:key>")
@plans.post("/<uuid:key>/<action>")
@api
def plan(cur, data, key, action=None):
    cur.execute("SELECT * FROM schedule_plans WHERE id=%s FOR UPDATE", (key,))
    row = cur.fetchone()
    if not row:
        return failure("下書きがありません。", 404)
    if row["published_at"]:
        if action == "publish":
            return jsonify(message="公開済みです。")
        return failure("すでに公開されています。", 409)
    if request.method != "GET" and data.get("version") != row["version"]:
        return failure("他の管理者が変更しました。下書きを開き直してください。", 409)
    if request.method == "DELETE":
        cur.execute("DELETE FROM schedule_plans WHERE id=%s", (key,))
        return jsonify(message="下書きを破棄しました。")
    cfg, slots, result = row["settings"], row["slots"], row["result"]
    if action == "regenerate":
        cfg = data.get("settings", cfg)
        require(isinstance(cfg, dict), "設定を確認してください。")
    if request.method == "GET" and cfg["first"] < japan_today().isoformat():
        return jsonify(
            id=str(key),
            settings=cfg,
            version=row["version"],
            result=result,
            slots=slots,
            existing=[],
            stale=True,
        )
    films, rooms, existing, baseline = snapshot(cur, cfg, lock=action == "publish")
    stale = baseline != row["baseline"]
    if request.method == "GET":
        return jsonify(
            id=str(key),
            settings=cfg,
            version=row["version"],
            result=result,
            slots=slots,
            existing=existing,
            stale=stale,
        )
    if action == "regenerate":
        fixed = [s for s in slots if s["fixed"]]
        require(
            not fixed or all(cfg.get(k) == row["settings"][k] for k in ("clean", "trailer")),
            "固定回がある間は予告・清掃時間を変更できません。",
        )
        slots, result = generate(cfg, films, rooms, existing, fixed)
    elif stale:
        return failure("上映回またはスクリーンが変わりました。再生成してください。", 409)
    elif action == "publish":
        require(slots, "公開する上映回がありません。")
        validate(cfg, films, rooms, existing, slots)
        for room in sorted({s["room"] for s in slots}):
            ensure_screen_seats(cur, rooms[room])
        cur.executemany(
            """INSERT INTO showings(id,movie_id,screen_id,show_date,start_time,end_time,
            trailer_minutes,cleaning_minutes,publication_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'on_sale')""",
            [
                (
                    "show-" + uuid.uuid4().hex,
                    s["movie"],
                    s["room"],
                    s["day"],
                    clock(s["start"]),
                    clock(s["end"]),
                    cfg["trailer"],
                    cfg["clean"],
                )
                for s in slots
            ],
        )
        cur.execute("UPDATE schedule_plans SET published_at=now(),version=version+1 WHERE id=%s", (key,))
        return jsonify(message=f"{len(slots)}回を公開しました。")
    elif request.method == "PUT":
        previous = {s["id"]: s for s in slots}
        incoming = data.get("slots")
        require(isinstance(incoming, list), "上映回を確認してください。")
        slots = []
        for item in incoming:
            require(
                isinstance(item, dict)
                and isinstance(item.get("id"), str)
                and type(item.get("fixed")) is bool,
                "上映回を確認してください。",
            )
            slot = {k: item.get(k) for k in ("id", "day", "room", "movie", "start", "end", "fixed")}
            old = previous.pop(slot["id"], None)
            moved = not old or any(slot[k] != old[k] for k in ("day", "room", "movie", "start", "end"))
            require(not moved or not old or not old["fixed"], "移動する前に固定を解除して保存してください。")
            slot["manual"] = moved or old["manual"]
            slots.append(slot)
        require(not any(s["fixed"] for s in previous.values()), "固定した回を削除できません。")
        validate(cfg, films, rooms, existing, slots)
        result["edited"] = result.get("edited",False) or slots != row["slots"]
    else:
        return failure("操作を確認してください。", 404)
    cur.execute(
        """UPDATE schedule_plans SET version=version+1,updated_at=now(),slots=%s,result=%s,
                settings=%s,baseline=%s WHERE id=%s""",
        (Jsonb(slots), Jsonb(result), Jsonb(cfg), baseline, key),
    )
    return jsonify(
        id=str(key), version=row["version"] + 1, settings=cfg, result=result, slots=slots, existing=existing
    )


def clock(minutes):
    return f"{minutes // 60:02}:{minutes % 60:02}"
