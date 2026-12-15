"""Private Windows PostgreSQL 16 cluster. Never attach to another server on the port."""
import hashlib
import json
import secrets
import shutil
import socket
import subprocess
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from database.db import LOCAL_PORT, local_connection, local_home
from manage import check_db, migrate

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "node_modules/@embedded-postgres/windows-x64/native/bin"


def check_port(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            raise RuntimeError(f"127.0.0.1:{port} is in use. Stop the other service first.") from None


@contextmanager
def exclusive(home):
    import msvcrt
    home.parent.mkdir(parents=True, exist_ok=True)
    with home.with_name(home.name + ".lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("HAL CINEMA is already running. Stop it with Ctrl+C first.") from None
        yield  # Windows releases the lock when the file is closed.


def initialize(home):
    home.mkdir(parents=True, exist_ok=True)
    if any(home.iterdir()):
        raise RuntimeError(f"Refusing to initialize over existing files in {home}.")
    password = home / "password"
    with password.open("x", encoding="ascii") as stream:
        stream.write(secrets.token_hex(32) + "\n")
    subprocess.run([BIN / "initdb.exe", "-D", home / "pgdata", "-U", "postgres",
                    "--locale=C", "-E", "UTF8", "--auth=scram-sha-256", "--pwfile", password],
                   check=True)
    (home / "uploads").mkdir()


@contextmanager
def running(home):
    data = home / "pgdata"
    if (data / "PG_VERSION").read_text().strip() != "16" or not (home / "password").is_file():
        raise RuntimeError("This is not a HAL CINEMA PostgreSQL 16 cluster.")
    if (data / "postmaster.pid").exists():
        raise RuntimeError(f"Existing PostgreSQL process or stale PID in {data}. See README.")
    ctl = [BIN / "pg_ctl.exe", "-D", data, "-w"]
    subprocess.run([*ctl, "start", "-l", home / "postgres.log",
                    "-o", f"-h 127.0.0.1 -p {LOCAL_PORT} -c timezone=Asia/Tokyo"],
                   creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    try:
        with local_connection("postgres") as db:
            if not data.samefile(db.execute("SHOW data_directory").fetchone()[0]):
                raise RuntimeError("Unexpected database cluster.")
        yield
    finally:
        subprocess.run([*ctl, "stop", "-m", "fast"], check=True)


def prepare(fresh):
    if fresh:
        with local_connection("postgres") as db:
            db.autocommit = True
            db.execute("CREATE DATABASE movie TEMPLATE template0")
        ddl = (ROOT / "DDL.txt").read_text(encoding="utf-8-sig")
        with local_connection() as db:
            db.execute(ddl.replace("ALTER DATABASE movie SET timezone TO 'Asia/Tokyo';", ""))
    # Skip repeat DDL on a normal restart. Only mark a committed migration as complete.
    schema = ROOT / "backend/database"
    marker = local_home() / "schema.sha256"
    sources = [*sorted(schema.glob("*_migration.sql")), schema / "legacy_catalog.json", ROOT / "backend/manage.py"]
    digest = hashlib.sha256(b"".join(p.read_bytes() for p in sources)).hexdigest()
    if not marker.exists() or marker.read_text() != digest:
        migrate()
        marker.write_text(digest)
    check_db()


def checksums(folder):
    hashes = {}
    for path in folder.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise RuntimeError("External files and tablespaces are unsupported.")
        if path.is_file():
            with path.open("rb") as f:
                hashes[path.relative_to(folder).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
    return hashes


def offline_copy(source, destination, expected=None):
    if destination.exists() or source in destination.parents:
        raise RuntimeError("Choose a new directory outside the source.")
    data = source / "pgdata"
    if (data / "postmaster.pid").exists() or not (data / "PG_VERSION").is_file():
        raise RuntimeError("A stopped local database is required.")
    hashes = checksums(source)
    if expected is not None and hashes != expected:
        raise RuntimeError("Backup checksum mismatch.")
    shutil.copytree(source, destination)
    if hashes != checksums(destination) or hashes != checksums(source):
        raise RuntimeError("Files changed during copy. Do not use this copy.")
    return hashes


def backup(home):
    directory = home.parent / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S")
    directory.mkdir(parents=True)
    hashes = offline_copy(home, directory / "local")
    (directory / "sha256.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    print(f"Verified offline backup: {directory}")


def restore(home, directory):
    hashes = json.loads((directory / "sha256.json").read_text(encoding="utf-8"))
    offline_copy(directory / "local", home.resolve(), hashes)
    print(f"Restored and verified: {home}")
