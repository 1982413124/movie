"""Authenticated controls for the shared catalog worker."""

from threading import Thread

from flask import Blueprint, jsonify, request
from admin_auth import admin_required, failure
from database.db import db_conn
from demand import recalculate
from tmdb_catalog import sync_catalog

catalog = Blueprint("catalog", __name__, url_prefix="/api/admin/catalog")


@catalog.get("")
@admin_required
def state():
    with db_conn() as db:
        busy = db.execute("""SELECT EXISTS(SELECT FROM pg_locks WHERE locktype='advisory'
            AND granted AND objsubid=1 AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
            AND objid=hashtext('hal-tmdb-catalog')::oid)""").fetchone()[0]
        last = db.execute("""SELECT finished_at,summary FROM catalog_runs
            WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1""").fetchone()
    return jsonify(
        busy=busy, finished=last[0].isoformat() if last else None, summary=last[1] if last else None
    )


@catalog.post("/sync")
@admin_required
def synchronize():
    # Cross-process exclusion is held by sync_catalog for the entire run.
    Thread(target=sync_catalog, daemon=True, name="catalog-sync").start()
    return jsonify(message="同期を開始しました。"), 202


@catalog.post("/scores")
@admin_required
def scores():
    return jsonify(count=recalculate())


@catalog.put("/<movie_id>/candidate")
@admin_required
def candidate(movie_id):
    data = request.get_json(silent=True)
    if (
        not isinstance(data, dict)
        or type(data.get("candidate")) is not bool
        or not isinstance(data.get("updated_at"), str)
    ):
        return failure("上映候補の設定を確認してください。", 422)
    with db_conn() as db:
        movie = db.execute("SELECT updated_at FROM movies WHERE id=%s FOR UPDATE", (movie_id,)).fetchone()
        if not movie or movie[0].isoformat() != data["updated_at"]:
            return failure("作品が変更されました。再読み込みしてください。", 409)
        db.execute(
            "UPDATE movies SET candidate=%s,updated_at=clock_timestamp() WHERE id=%s",
            (data["candidate"], movie_id),
        )
    return jsonify(message="上映候補を更新しました。")
