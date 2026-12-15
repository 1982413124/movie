"""Explicit operator commands: python manage.py migrate / admin / prune-uploads."""
import argparse
import getpass
import json
import os
import re
import secrets
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash
from database.db import db_conn, upload_path


def migrate():
    sql = Path(__file__).with_name("database").joinpath("admin_migration.sql").read_text(encoding="utf-8")
    with db_conn() as conn, conn.cursor() as cur:
        cur.execute(sql)
        cur.execute(Path(__file__).with_name("database").joinpath("booking_benefits_migration.sql").read_text(encoding="utf-8"))
        cur.execute(Path(__file__).with_name("database").joinpath("seat_holds_migration.sql").read_text(encoding="utf-8"))
        cur.execute(Path(__file__).with_name("database").joinpath("shared_images_migration.sql").read_text(encoding="utf-8"))
        cur.execute(Path(__file__).with_name("database").joinpath("movie_details_migration.sql").read_text(encoding="utf-8"))
        cur.execute(Path(__file__).with_name("database").joinpath("admin_operations_migration.sql").read_text(encoding="utf-8"))
        cur.execute(Path(__file__).with_name("database").joinpath("tmdb_catalog_migration.sql").read_text(encoding="utf-8"))
        cur.execute("CREATE TABLE IF NOT EXISTS cinema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        cur.execute(Path(__file__).with_name("database").joinpath("planning_migration.sql").read_text(encoding="utf-8"))
        cur.execute("INSERT INTO cinema_migrations (name) VALUES ('existing-catalog-20260910') ON CONFLICT DO NOTHING RETURNING name")
        if cur.fetchone():
            catalog = json.loads(Path(__file__).with_name("database").joinpath("legacy_catalog.json").read_text(encoding="utf-8"))
            for food in catalog["foods"]:
                cur.execute("INSERT INTO foods (id, name, current_price) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (food["id"], food["name"], food["price"]))
            for ticket in catalog["tickets"]:
                cur.execute("INSERT INTO ticket_types (id, label, current_price) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (ticket["id"], ticket["label"], ticket["price"]))
            # Preserve the image used by the former public catalog for this existing row.
            cur.execute("UPDATE movies SET poster_image = '/images/man.jpg' WHERE id = 'movie-001' AND (poster_image IS NULL OR poster_image = '')")
        cur.execute("INSERT INTO cinema_migrations (name) VALUES ('shared-images-20260915') ON CONFLICT DO NOTHING")
        cur.execute("INSERT INTO cinema_migrations (name) VALUES ('movie-details-20260915') ON CONFLICT DO NOTHING")
        cur.execute("""INSERT INTO cinema_migrations (name) VALUES ('admin-operations-v1')
            ON CONFLICT DO NOTHING RETURNING name""")
        if cur.fetchone():
            cur.execute("""INSERT INTO theaters(theater_name) SELECT 'HAL CINEMA 名古屋栄'
                WHERE NOT EXISTS (SELECT FROM theaters) ON CONFLICT DO NOTHING""")
        cur.execute("INSERT INTO cinema_migrations (name) VALUES ('tmdb-catalog-v1') ON CONFLICT DO NOTHING")
    print("Admin schema migration applied. Existing records preserved.")


def check_db():
    from movie_image_storage import IMAGE_FILENAME, REFERENCES

    with db_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM cinema_migrations WHERE name IN ('shared-images-20260915', 'movie-details-20260915', 'admin-operations-v1','tmdb-catalog-v1','planning-v1')")
        if cur.fetchone()[0] != 5:
            raise RuntimeError("Missing schema changes. Run migrate before starting the application.")
        cur.execute(f"SELECT DISTINCT url FROM ({REFERENCES}) r WHERE url LIKE '/api/cinema/media/%'")
        for url, in cur.fetchall():
            filename = url.removeprefix("/api/cinema/media/")
            if not IMAGE_FILENAME.fullmatch(filename):
                raise RuntimeError("Invalid media reference.")
            if os.getenv("MOVIE_IMAGE_STORAGE") == "database":
                cur.execute("SELECT 1 FROM movie_images WHERE filename = %s", (filename,))
                found = cur.fetchone() is not None
            else:
                found = (upload_path() / filename).is_file()
            if not found:
                raise RuntimeError("Missing image. Restore the matching uploads backup.")
    print("Local database and image references are ready.")


def admin(email, name):
    prompt = getpass.getpass if sys.stdin.isatty() else input
    password = prompt("New admin password (12+ characters): ")
    confirm = prompt("Repeat password: ")
    if not 12 <= len(password) <= 1024 or password != confirm:
        raise SystemExit("Passwords must match and contain 12-1024 characters.")
    email = email.strip().lower()
    if len(email) > 255 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or not 1 <= len(name.strip()) <= 255:
        raise SystemExit("A valid email and display name are required.")
    with db_conn() as conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO users (name, email, password, role) VALUES (%s, %s, %s, 'ADMIN')
            ON CONFLICT (email) DO UPDATE SET role = 'ADMIN', name = EXCLUDED.name,
            password = EXCLUDED.password, updated_at = CURRENT_TIMESTAMP RETURNING id""",
                    (name.strip(), email, generate_password_hash(password)))
        user_id = cur.fetchone()[0]
        cur.execute("DELETE FROM admin_sessions WHERE user_id = %s", (user_id,))
    print("Admin account saved; previous sessions revoked.")


def prepare_admin(email, name):
    """Provision an account with an unknown password until the operator sets it locally."""
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or not 1 <= len(name.strip()) <= 255:
        raise SystemExit("A valid email and display name are required.")
    with db_conn() as conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO users (name, email, password, role) VALUES (%s, %s, %s, 'ADMIN')
            ON CONFLICT (email) DO NOTHING RETURNING id""", (name.strip(), email, generate_password_hash(secrets.token_urlsafe(64))))
        created = cur.fetchone() is not None
    print("Admin account prepared. Set its password locally with the admin command." if created else "Existing account preserved. Use the admin command to set its password and role.")


def prune_uploads():
    from movie_image_storage import prune_images
    count = prune_images()
    print(f"Removed {count} unreferenced uploads older than 24 hours.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate")
    commands.add_parser("check-db")
    account = commands.add_parser("admin")
    account.add_argument("--email", required=True)
    account.add_argument("--name", required=True)
    prepared = commands.add_parser("prepare-admin")
    prepared.add_argument("--email", required=True)
    prepared.add_argument("--name", required=True)
    commands.add_parser("prune-uploads")
    images = commands.add_parser("import-movie-images")
    images.add_argument("--directory", default=str(upload_path()))
    commands.add_parser("operations-worker")
    sync=commands.add_parser("sync-tmdb")
    sync.add_argument("--dry-run",action="store_true")
    sync.add_argument("--backfill",action="store_true")
    commands.add_parser("recalculate-demand")
    commands.add_parser("weekly-plan")
    commands.add_parser("refresh-memberships")
    commands.add_parser("mail-worker")
    commands.add_parser("send-emails")
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
    elif args.command == "check-db":
        check_db()
    elif args.command == "admin":
        admin(args.email, args.name)
    elif args.command == "prepare-admin":
        prepare_admin(args.email, args.name)
    elif args.command == "import-movie-images":
        if os.getenv("MOVIE_IMAGE_STORAGE") != "database":
            raise SystemExit("Image import is disabled for local file storage.")
        from movie_image_storage import import_local_images
        print(json.dumps(import_local_images(args.directory)))
    elif args.command == "operations-worker":
        import time
        from membership import refresh_all
        from tmdb_catalog import sync_catalog
        if os.getenv("MOVIE_IMAGE_STORAGE") == "database":
            check_db()
        from datetime import datetime
        from auto_schedule import JAPAN
        from planner import PlanError
        from plan_routes import weekly
        from demand import recalculate
        last_hour=None
        last_day=None
        while True:
            now=datetime.now(JAPAN)
            if now.hour!=last_hour:
                refresh_all()
                last_hour=now.hour
            if now.hour>=3 and now.date()!=last_day:
                if os.getenv("TMDB_READ_TOKEN"):
                    outcome=sync_catalog(daily=True)
                    if outcome.get("busy"):
                        time.sleep(60)
                        continue
                    print(json.dumps(outcome),flush=True)
                else:
                    recalculate()
                if now.weekday()==int(os.getenv("HAL_WEEKLY_DAY","0")):
                    try:
                        weekly(now.date(),int(os.getenv("HAL_WEEKLY_DAYS","7")))
                    except PlanError as exc:
                        print(str(exc),flush=True)
                last_day=now.date()
            time.sleep(60)
    elif args.command == "sync-tmdb":
        from tmdb_catalog import sync_catalog
        print(json.dumps(sync_catalog(dry=args.dry_run,backfill=args.backfill)),flush=True)
    elif args.command=="recalculate-demand":
        from demand import recalculate
        print(recalculate())
    elif args.command=="weekly-plan":
        from movie_domain import japan_today
        from plan_routes import weekly
        print(weekly(japan_today(),int(os.getenv("HAL_WEEKLY_DAYS","7"))))
    elif args.command == "refresh-memberships":
        from membership import refresh_all
        refresh_all()
    elif args.command == "mail-worker":
        from reservation_mail import run_worker
        run_worker()
    elif args.command == "send-emails":
        from reservation_mail import deliver_batch
        print(json.dumps(deliver_batch()))
    else:
        prune_uploads()
