"""Local development files or small shared WebP images in PostgreSQL."""
import hashlib
import io
import os
import re
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

from flask import current_app, has_app_context
from PIL import Image

from database.db import db_conn, upload_path
from movie_domain import MAX_IMAGE_BYTES

IMAGE_FILENAME = re.compile(r"[a-f0-9]{32}\.webp")


def upload_directory():
    return Path(current_app.config["UPLOAD_DIRECTORY"]) if has_app_context() else upload_path()


def uses_database():
    config = current_app.config if has_app_context() else os.environ
    return config.get("MOVIE_IMAGE_STORAGE", "local") == "database"


def save_image(filename, content):
    if not IMAGE_FILENAME.fullmatch(filename) or not 0 < len(content) <= MAX_IMAGE_BYTES:
        raise ValueError("Invalid image filename or size")
    if uses_database():
        with db_conn() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO movie_images (filename, content) VALUES (%s, %s)", (filename, content))
    else:
        directory = upload_directory()
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / filename).open("xb") as file:
            file.write(content)


def imported_filename(source_url):
    # The CDN may vary its JPEG encoding across requests for the same size and asset.
    return hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:32] + ".webp"


def store_imported_image(cur, source_url, content):
    """Reuse immutable WebPs across repeated imports. The caller owns the movie transaction."""
    filename = imported_filename(source_url)
    url = "/api/cinema/media/" + filename
    if content is None:
        # Recheck under the cleanup lock before committing a reused reference.
        if not check_reference(cur, url):
            raise ValueError("Missing imported image")
        return url
    if not 0 < len(content) <= MAX_IMAGE_BYTES:
        raise ValueError("Invalid imported image size")
    cur.execute("SELECT pg_advisory_xact_lock_shared(485301)")
    if uses_database():
        cur.execute("INSERT INTO movie_images (filename, content) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (filename, content))
        if not cur.rowcount:
            cur.execute("SELECT 1 FROM movie_images WHERE filename=%s AND content=%s", (filename, content))
            if not cur.fetchone():
                raise ValueError("Image content mismatch")
    else:
        directory = upload_directory()
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / filename
        # Publish only complete files. A concurrent import may publish the same hash first.
        if not path.exists():
            with NamedTemporaryFile(dir=directory, delete_on_close=False) as temporary:
                temporary.write(content)
                temporary.close()
                try:
                    os.link(temporary.name, path)
                except FileExistsError:
                    pass
        if path.read_bytes() != content:
            raise ValueError("Image content mismatch")
    return url


def image_exists(filename):
    if not IMAGE_FILENAME.fullmatch(filename):
        return False
    if not uses_database():
        return (upload_directory() / filename).is_file()
    with db_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM movie_images WHERE filename = %s", (filename,))
        return cur.fetchone() is not None


def read_database_image(filename):
    with db_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT content FROM movie_images WHERE filename = %s", (filename,))
        row = cur.fetchone()
    return bytes(row[0]) if row else None


def import_local_images(directory):
    """Keep existing URLs. Repeating an import is safe; mismatched content aborts it."""
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError("Image directory does not exist")
    imported = unchanged = 0
    with db_conn() as conn, conn.cursor() as cur:
        for path in sorted(directory.iterdir()):
            if not IMAGE_FILENAME.fullmatch(path.name) or not path.is_file():
                continue
            if not 0 < path.stat().st_size <= MAX_IMAGE_BYTES:
                raise ValueError("Image exceeds the size limit")
            content = path.read_bytes()
            with Image.open(io.BytesIO(content)) as picture:
                if picture.format != "WEBP":
                    raise ValueError("Only decoded WebP images can be imported")
                picture.verify()
            cur.execute("INSERT INTO movie_images (filename, content) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING RETURNING filename", (path.name, content))
            if cur.fetchone():
                imported += 1
            else:
                cur.execute("SELECT content FROM movie_images WHERE filename = %s FOR UPDATE", (path.name,))
                existing = cur.fetchone()
                if not existing or bytes(existing[0]) != content:
                    raise ValueError("An image with this filename has different content; nothing was imported")
                unchanged += 1
    return {"imported": imported, "unchanged": unchanged}


REFERENCES = """SELECT poster_image AS url FROM movies UNION ALL SELECT backdrop_image FROM movies
    UNION ALL SELECT image_url FROM foods
    UNION ALL SELECT image_url FROM site_contents"""


def check_reference(cur, url):
    # Shared locks allow simultaneous saves. Operator cleanup takes the exclusive lock.
    if not isinstance(url, str) or not re.fullmatch(r"/api/cinema/media/[a-f0-9]{32}\.webp", url):
        return False
    cur.execute("SELECT pg_advisory_xact_lock_shared(485301)")
    return image_exists(url.rsplit("/", 1)[1])


def prune_images():
    """Explicit operator cleanup only; keep referenced and recent uploads."""
    with db_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(485301)")
        if os.getenv("MOVIE_IMAGE_STORAGE", "local") == "database":
            cur.execute(f"""DELETE FROM movie_images i
                WHERE i.created_at < CURRENT_TIMESTAMP - INTERVAL '1 day'
                  AND NOT EXISTS (SELECT 1 FROM ({REFERENCES}) r
                      WHERE r.url = '/api/cinema/media/' || i.filename)""")
            return cur.rowcount
        directory = upload_path()
        cur.execute(f"SELECT url FROM ({REFERENCES}) r WHERE url IS NOT NULL")
        used = {row[0].rsplit("/", 1)[-1] for row in cur.fetchall()}
        count = 0
        for file in directory.glob("*.webp"):
            if IMAGE_FILENAME.fullmatch(file.name) and file.name not in used and file.stat().st_mtime < time.time() - 86400:
                file.unlink()
                count += 1
    return count
