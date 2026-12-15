"""Windows entry point used by the root npm scripts."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import webbrowser
import urllib.request
from pathlib import Path

import psycopg
from werkzeug.security import check_password_hash, generate_password_hash

from database.db import LOCAL_PORT, local_connection, local_home
from local_postgres import ROOT, backup, check_port, exclusive, initialize, prepare, restore, running

API = "http://127.0.0.1:5000"
WEB = "http://127.0.0.1:3000"
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
NEXT = "node_modules/next/dist/bin/next"

# Public test credentials for the loopback-only launcher.
DEV_ACCOUNTS = (
    ("team-admin@halcinema.example", "開発用管理者", "ADMIN", "CinemaAdmin123"),
    ("team-user@halcinema.example", "開発用会員", "USER", "CinemaUser123"),
)


def prepare_dev_accounts(db):
    for email, name, role, password in DEV_ACCOUNTS:
        existing = db.execute("SELECT role, password FROM users WHERE email = %s", (email,)).fetchone()
        if existing:
            if existing[0] != role or not check_password_hash(existing[1], password):
                print(f"Skipped dev login {email}: existing role or password differs. Account unchanged.")
            continue
        db.execute("""INSERT INTO users (name, email, password, role) VALUES (%s, %s, %s, %s)
                      ON CONFLICT (email) DO NOTHING""", (name, email, generate_password_hash(password), role))


def user_tmdb_token():
    # An already open terminal has a stale environment after a Windows settings change.
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, kind = winreg.QueryValueEx(key, "TMDB_READ_TOKEN")
                if kind == winreg.REG_SZ:
                    return value.strip()
        except OSError:
            pass
    return ""


def service_environment(name, token):
    env = os.environ.copy()
    if token and name in ("Flask", "operations-worker", "sync-tmdb"):
        env["TMDB_READ_TOKEN"] = token
    return env


def configure():
    token = os.environ.pop("TMDB_READ_TOKEN", None)
    # Do not pass an inherited connection, mail credentials or a test DB to app processes.
    for key in list(os.environ):
        if key.startswith(("PG", "POSTGRES_", "DB_", "MAIL_", "RESEND_", "FLASK_", "ADMIN_", "TMDB_", "NEXT_PUBLIC_TMDB_")) or key in (
            "DATABASE_URL", "UPLOAD_DIRECTORY", "PYTHONPATH", "WERKZEUG_RUN_MAIN"
        ):
            del os.environ[key]
    os.environ.update(
        FLASK_SKIP_DOTENV="1", FLASK_ENV="development", ADMIN_COOKIE_SECURE="false",
        ADMIN_ORIGINS=f"{WEB},http://localhost:3000", MAIL_ENABLED="false",
        MOVIE_IMAGE_STORAGE="local", API_INTERNAL_URL=API, NEXT_PUBLIC_API_BASE_URL=API,
        NEXT_TELEMETRY_DISABLED="1", PYTHONUNBUFFERED="1", NODE_ENV="development",
    )
    return user_tmdb_token() if token is None else token.strip()


def serve(stopping, token):
    children = {}

    def start(name, args, cwd=BACKEND):
        env = service_environment(name, token)
        children[name] = subprocess.Popen(args, cwd=cwd, env=env, stdout=sys.stdout, stderr=sys.stderr,
                                          creationflags=subprocess.CREATE_NO_WINDOW)

    def monitor():
        if stopping():
            raise KeyboardInterrupt
        for name, child in children.items():
            if child.poll() is not None:
                raise RuntimeError(f"{name} stopped unexpectedly (exit {child.returncode}).")

    def wait_for(url, valid):
        deadline = time.monotonic() + 90
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        while time.monotonic() < deadline:
            monitor()
            try:
                with client.open(url, timeout=3) as response:
                    if valid(json.load(response)):
                        return
            except (OSError, ValueError):
                pass
            time.sleep(0.25)
        raise RuntimeError(f"Startup timed out at {url}.")

    try:
        python = sys.executable
        start("Flask", [python, "-m", "flask", "--app", "app", "run", "--reload",
                        "--no-debugger", "--host", "127.0.0.1", "--port", "5000"])
        start("Next.js", [shutil.which("node"), NEXT, "dev", "--hostname", "127.0.0.1", "--port", "3000"], FRONTEND)
        wait_for(API + "/health/db", lambda data: data.get("db") == 1)
        for name in ("operations-worker", "mail-worker"):
            start(name, [python, "manage.py", name])
        wait_for(WEB + "/api/cinema/movies", lambda data: isinstance(data, list))
        monitor()
        print(f"HAL CINEMA ready  {WEB}  API {API}  PostgreSQL {LOCAL_PORT}", flush=True)
        print("operations-worker + mail-worker running (delivery OFF). Ctrl+C to stop.", flush=True)
        if sys.stdin and sys.stdin.isatty() and os.getenv("HAL_OPEN_BROWSER", "1") != "0":
            webbrowser.open(WEB)
        while True:
            monitor()
            time.sleep(0.3)
    finally:
        for child in reversed(children.values()):
            if child.poll() is None:
                # Include the Flask reloader and Next worker, never terminate processes by name or port.
                subprocess.run(["taskkill.exe", "/PID", str(child.pid), "/T", "/F"], stdout=subprocess.DEVNULL)
                child.wait(timeout=10)


def main(args):
    if sys.platform != "win32" or sys.version_info < (3, 12):
        raise RuntimeError("Windows x64 and Python 3.12+ required. See README.")
    token = configure()
    home = local_home()
    if args and args[0] == "manage":
        env = service_environment(args[1] if len(args) > 1 else "", token)
        return subprocess.call([sys.executable, "manage.py", *args[1:]], cwd=BACKEND, env=env)
    with exclusive(home):
        if args == ["backup"]:
            return backup(home)
        if len(args) == 2 and args[0] == "restore":
            return restore(home, Path(args[1]).resolve())
        if args:
            raise RuntimeError("Usage: npm run dev | backup | restore -- <backup-directory>")
        if not (FRONTEND / NEXT).is_file():
            raise RuntimeError("Run npm --prefix frontend ci first.")
        for port in (3000, 5000, LOCAL_PORT):
            check_port(port)
        # Defer interrupts until initdb/pg_ctl has finished, so we can always close our own cluster.
        interrupted = False

        def stop(*_):
            nonlocal interrupted
            interrupted = True

        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGBREAK, stop)
        signal.signal(signal.SIGTERM, stop)
        fresh = not home.exists()
        if fresh:
            initialize(home)
        with running(home):
            prepare(fresh)
            with local_connection() as db:
                prepare_dev_accounts(db)
            if not interrupted:
                serve(lambda: interrupted, token)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print("HAL CINEMA stopped.")
    except (OSError, RuntimeError, psycopg.Error, subprocess.SubprocessError) as exc:
        print(f"HAL CINEMA: {exc}", file=sys.stderr)
        sys.exit(1)
