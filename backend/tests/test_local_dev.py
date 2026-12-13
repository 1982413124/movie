"""Runtime boundaries for the single-user Windows development setup."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from database.db import db_conn, upload_path
from local_dev import configure, service_environment
from local_postgres import initialize, offline_copy


class LocalDevelopmentTest(unittest.TestCase):
    @patch("database.db.psycopg.connect")
    def test_rejects_remote_and_indirect_addresses_before_connect(self, connect):
        for url in ("postgresql://remote.invalid/movie", "host=localhost,remote.invalid dbname=movie",
                    "host=localhost hostaddr=192.0.2.2", "service=legacy host=127.0.0.1"):
            with self.subTest(url=url), patch.dict(os.environ, {"DATABASE_URL": url}, clear=True):
                with self.assertRaises(RuntimeError):
                    db_conn()
        for name in ("PGHOSTADDR", "PGSERVICE"):
            with patch.dict(os.environ, {name: "legacy"}, clear=True), self.assertRaises(RuntimeError):
                db_conn()
        connect.assert_not_called()

    @patch("database.db.psycopg.connect")
    @patch("local_dev.user_tmdb_token", return_value="")
    def test_local_launcher_ignores_legacy_settings(self, read_user, connect):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "DATABASE_URL": "postgresql://legacy.invalid/movie", "PGSERVICE": "legacy",
            "PGHOSTADDR": "192.0.2.1", "UPLOAD_DIRECTORY": "legacy", "HAL_LOCAL_HOME": folder,
            "MOVIE_IMAGE_STORAGE": "database", "MAIL_ENABLED": "true", "RESEND_API_KEY": "dummy",
        }):
            configure()
            (Path(folder) / "password").write_text("test")
            db_conn()
            self.assertEqual(connect.call_args.kwargs["host"], "127.0.0.1")
            self.assertEqual(connect.call_args.kwargs["dbname"], "movie")
            self.assertEqual(os.environ["MAIL_ENABLED"], "false")
            self.assertNotIn("RESEND_API_KEY", os.environ)
            self.assertEqual(os.environ["MOVIE_IMAGE_STORAGE"], "local")
            if os.name == "nt":
                self.assertEqual(upload_path(), Path(folder) / "uploads")

    @patch("local_dev.user_tmdb_token", return_value="user-setting")
    def test_tmdb_setting_only_reaches_the_api_and_sync_processes(self, read_user):
        for inherited in (None, "", "process-setting"):
            with self.subTest(inherited=inherited), patch.dict(os.environ, {
                "TMDB_API_KEY": "unused", "NEXT_PUBLIC_TMDB_READ_TOKEN": "unused",
            }, clear=True):
                if inherited is not None:
                    os.environ["TMDB_READ_TOKEN"] = inherited
                token = configure()
                self.assertEqual(token, "user-setting" if inherited is None else inherited)
                self.assertFalse(any("TMDB" in key for key in os.environ))
                for name in ("Next.js", "mail-worker", "migrate", "check-db"):
                    self.assertNotIn("TMDB_READ_TOKEN", service_environment(name, token))
                for name in ("Flask", "operations-worker", "sync-tmdb"):
                    self.assertEqual(service_environment(name, token).get("TMDB_READ_TOKEN", ""), token)
        read_user.assert_called_once()

    def test_existing_or_running_data_and_incomplete_backups_are_protected(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "original"
            data = original / "pgdata"
            data.mkdir(parents=True)
            (data / "PG_VERSION").write_text("16")
            with self.assertRaises(RuntimeError):
                initialize(original)
            copy = Path(folder) / "copy"
            hashes = offline_copy(original, copy)
            with self.assertRaises(RuntimeError):
                offline_copy(copy, original, hashes)
            (copy / "pgdata/PG_VERSION").write_text("wrong")
            with self.assertRaises(RuntimeError):
                offline_copy(copy, Path(folder) / "restore", hashes)
            (data / "postmaster.pid").touch()
            with self.assertRaises(RuntimeError):
                offline_copy(original, Path(folder) / "running")
