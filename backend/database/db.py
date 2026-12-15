import os
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

DB_TIMEZONE_OPTION = "-c timezone=Asia/Tokyo"


LOCAL_PORT = 55432


def local_home():
    path = os.getenv("HAL_LOCAL_HOME")
    if path:
        if not Path(path).is_absolute():
            raise RuntimeError("HAL_LOCAL_HOME must be an absolute path")
        return Path(path)
    return Path(os.environ["LOCALAPPDATA"]) / "HAL-Cinema" / "local"


def upload_path():
    if path := os.getenv("UPLOAD_DIRECTORY"):
        return Path(path)
    if os.name == "nt" and not os.getenv("DATABASE_URL"):
        return local_home() / "uploads"
    return Path(__file__).resolve().parents[1] / "uploads"


def local_connection(database="movie"):
    return psycopg.connect(
        host="127.0.0.1", port=LOCAL_PORT, user="postgres", dbname=database,
        password=(local_home() / "password").read_text(encoding="ascii").strip(),
        connect_timeout=5, options=DB_TIMEZONE_OPTION,
    )


def db_conn():
    """The launcher uses the private cluster. Only explicit local tests/Compose may override it."""
    if os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE"):
        raise RuntimeError("Unset PGHOSTADDR and PGSERVICE for local development")
    url = os.getenv("DATABASE_URL")
    if not url:
        return local_connection()
    config = conninfo_to_dict(url)
    hosts = {"localhost", "127.0.0.1", "::1"}
    if os.name != "nt":
        hosts.add("db")  # Docker Compose internal service
    if config.get("host") not in hosts or "hostaddr" in config or "service" in config:
        raise RuntimeError("Only local PostgreSQL is permitted. Unset DATABASE_URL and run npm run dev.")
    return psycopg.connect(url, options=DB_TIMEZONE_OPTION)