"""JP release and trailer synchronization. Integration cases require an isolated *_test database."""
import os
import unittest
from unittest.mock import patch

import test_admin_api as fixtures
import tmdb
import tmdb_catalog as catalog
from database.db import db_conn
from movie_repository import get_movie, list_movies


def clip(key, language="ja", kind="Trailer", **options):
    return {"site": "YouTube", "official": True, "key": key * 11, "type": kind,
            "iso_639_1": language, **options}


def fake_fetch(path, **params):
    if path=="discover/movie":
        return dict(page=1,total_pages=1,total_results=2,results=[{"id":1},{"id":2}])
    if path == "movie/now_playing":
        page = params["page"]
        return dict(page=page, total_pages=2, results=[{"id": page}, {"id": 2}, {"id": 3, "adult": True}])
    if path.endswith("/videos"):
        return dict(id=int(path.split("/")[1]), results=[clip("j")])
    from movie_domain import japan_today
    return dict(id=int(path.split("/")[1]),title="同期作品",runtime=90,popularity=0,
        videos={"results":[clip("j")]},release_dates={"results":[{"iso_3166_1":"JP",
        "release_dates":[{"type":3,"release_date":japan_today().isoformat()}]}]})


class SourceTests(unittest.TestCase):
    def test_only_valid_domestic_theatrical_dates(self):
        response = {"id":1, "title":"作品", "release_date":"1999-01-01", "release_dates":{"results":[
            {"iso_3166_1":"US","release_dates":[{"type":3,"release_date":"2000-01-01"}]},
            {"iso_3166_1":"JP","release_dates":[{"type":4,"release_date":"2001-01-01"},
                {"type":2,"release_date":"2002-01-01invalid"}, {"type":3,"release_date":"2005-01-01"},
                {"type":2,"release_date":"2004-12-30T00:00:00Z"}]}]}}
        with patch.object(tmdb,"fetch",return_value=response):
            self.assertEqual(tmdb.details(1)["release_date"].isoformat(),"2005-01-01")

    def test_duplicate_pages_and_parameters(self):
        with patch.object(tmdb, "fetch", side_effect=fake_fetch) as fetch:
            self.assertEqual(catalog.fetch_releases(), ({1: 1, 2: 2}, 2))
            self.assertEqual(fetch.call_args.kwargs, {"region": "JP", "language": "ja-JP", "page": 2})

    def test_reject_incomplete_snapshot(self):
        for page in [dict(page=1, total_pages=2, results=[]), dict(page=2, total_pages=3, results=[{"id": 4}]),
                     dict(page=2, total_pages=2, results=[{"id": None}])]:
            with patch.object(tmdb, "fetch", side_effect=[fake_fetch("movie/now_playing", page=1), page]):
                with self.assertRaises(tmdb.SourceError):
                    catalog.fetch_releases()

    def test_priority_dedup_and_official_only(self):
        clips = [clip("t", "en", "Teaser"), clip("e", "en"), clip("b", "ja", "Teaser"),
                 clip("a"), clip("a"), clip("n", official=False), clip("m", kind="Featurette"),
                 clip("z", site="Vimeo"), clip("/"), clip("long")]
        with patch.object(tmdb, "fetch", return_value=dict(id=5, results=clips)) as fetch:
            self.assertEqual([v["key"] for v in catalog.video_candidates(5)], [x * 11 for x in "abet"])
            self.assertEqual(fetch.call_args.args, ("movie/5/videos",))
        with patch.object(tmdb, "fetch", return_value=dict(id=5, results=[])):
            self.assertEqual(catalog.video_candidates(5), [])


@unittest.skipUnless(os.getenv("ADMIN_TEST_DATABASE_URL"), "Requires isolated _test database")
class CatalogTests(unittest.TestCase):
    setUpClass = classmethod(fixtures.AdminApiTest.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.AdminApiTest.tearDownClass.__func__)

    def setUp(self):
        fixtures.AdminApiTest.setUp(self)
        self.fetch = self.enterContext(patch.object(tmdb, "fetch", side_effect=fake_fetch))
        with db_conn() as db:
            db.execute("TRUNCATE tmdb_releases")
            db.execute("""INSERT INTO movies(id,tmdb_id,title,duration_minutes,is_published,auto_sync_enabled)
                VALUES('private',1,'手動編集',80,FALSE,FALSE)""")

    def test_full_refresh_repeat_and_visibility(self):
        summary = catalog.sync_catalog()
        self.assertEqual((summary["pages"], summary["added"], summary["video_refresh"]), (2, 1, 1))
        self.assertFalse(list_movies())
        with db_conn() as db:
            db.execute("UPDATE movies SET is_published=true WHERE tmdb_id=2")
        [movie] = list_movies(include_times=True)
        self.assertEqual((movie["jp_position"], movie["showtimes"], movie["status"]), (2, [], "UNSCHEDULED"))
        self.assertEqual(movie["preview_keys"], ["j" * 11])
        self.assertNotIn("tmdb_id", movie)
        hidden = get_movie("private", admin=True)
        self.assertIsNone(get_movie("private"))
        self.assertEqual((hidden["title"], hidden["auto_sync_enabled"], hidden["preview_keys"]),
                         ("手動編集", False, []))
        self.fetch.reset_mock()
        self.assertEqual(catalog.sync_catalog()["added"], 0)
        self.assertEqual(list_movies(include_times=True)[0]["id"],movie["id"])
        url = "/api/admin/movies/" + movie["id"]
        payload = dict(is_published=False, updated_at=get_movie(movie["id"],admin=True)["updated_at"])
        result = self.client.put(url, headers=self.headers, json=payload)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.client.put(url, headers=self.headers, json=payload).status_code, 409)
        with db_conn() as db:
            db.execute("UPDATE tmdb_releases SET observed_at=now()-interval '25 hours'")
        self.assertEqual(catalog.sync_catalog()["added"], 0)
        self.assertFalse(list_movies())

    def test_exits_from_jp_do_not_delete_and_exclusions_persist(self):
        catalog.sync_catalog()
        film = next(m for m in list_movies(admin=True) if m["tmdb_id"]==2)
        with db_conn() as db:
            db.execute("UPDATE tmdb_releases SET observed_at=now()-interval '25 hours'")
        with patch.object(catalog, "fetch_releases", return_value=({1: 1}, 1)):
            catalog.sync_catalog()
        self.assertIsNone(get_movie(film["id"],admin=True)["jp_position"])
        result = self.client.delete("/api/admin/movies/" + film["id"], headers=self.headers,
                                    json={"updated_at": get_movie(film["id"],admin=True)["updated_at"]})
        self.assertEqual(result.status_code, 200, result.json)
        with db_conn() as db:
            db.execute("UPDATE tmdb_releases SET observed_at=now()-interval '25 hours'")
        self.assertEqual(catalog.sync_catalog()["added"], 0)
        self.assertIsNone(get_movie(film["id"]))

    def test_video_error_cannot_replace_previous_or_movie_error(self):
        self.assertEqual(catalog.refresh_previews("private"), "video_refresh")
        before = get_movie("private", admin=True)
        for failure, expected in [(tmdb.SourceError("invalid"), "error"), (tmdb.PauseSync("429"), "paused")]:
            with patch.object(catalog, "video_candidates", side_effect=failure):
                self.assertEqual(catalog.refresh_previews("private"), expected)
            self.assertEqual(get_movie("private", admin=True), before)

    def test_manual_matching_never_discloses_draft_or_changes_identity(self):
        with db_conn() as db:
            db.execute("""INSERT INTO movies(id,title,duration_minutes,is_published)
                       VALUES('manual','同期作品',90,TRUE),('draft','下書き',80,FALSE)""")
        self.assertEqual(catalog.refresh_previews("draft"), "video_refresh")
        self.fetch.assert_not_called()
        with patch.object(tmdb, "fetch", side_effect=[dict(results=[dict(id=7, title="同期作品")]),
                fake_fetch("movie/7"), fake_fetch("movie/7/videos")]):
            self.assertEqual(catalog.refresh_previews("manual"), "video_refresh")
        manual = get_movie("manual", admin=True)
        self.assertIsNone(manual["tmdb_id"])
        self.assertEqual(manual["preview_keys"], ["j" * 11])

    def test_concurrent_job_and_changed_identity(self):
        with db_conn() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext('hal-tmdb-catalog'))")
            response = self.client.get("/api/movies?include=showtimes&progress=1")
            self.assertEqual(response.json, {"movies": [], "updating": True})
            self.assertEqual(catalog.sync_catalog(), {"busy": True})
            self.fetch.assert_not_called()

        self.assertFalse(list_movies(with_progress=True)["updating"])

        def changed(_):
            with db_conn() as db:
                db.execute("UPDATE movies SET title='作業中' WHERE id='private'")
            return [clip("x")]

        with patch.object(catalog, "video_candidates", side_effect=changed):
            self.assertEqual(catalog.refresh_previews("private"), "skipped")
        self.assertFalse(get_movie("private", admin=True)["preview_keys"])
