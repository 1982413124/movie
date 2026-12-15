import os
import unittest
from collections import Counter
from datetime import date, timedelta
from unittest.mock import patch

import test_admin_api as fixtures
import test_booking_benefits as benefits
from database.db import db_conn
from demand import calculate, ranking, recalculate
from movie_domain import japan_today
from movie_repository import list_movies
from season import season_day, season_end
from planner import generate, validate, PlanError
from tmdb_catalog import discover


class PlanningTests(unittest.TestCase):
    def test_scores_ties_missing_and_zero(self):
        row = dict(
            id="a",
            tmdb_popularity=None,
            sold=None,
            supply=None,
            shows=None,
            weekend=None,
            weekday=None,
            release_date=None,
            recent=None,
            previous=None,
        )
        self.assertIsNone(next(calculate([row], japan_today()))[0])
        zero = dict(row, tmdb_popularity=0)
        self.assertEqual(next(calculate([zero], japan_today()))[0], 50)
        data = [zero, dict(zero, id="b"), dict(zero, id="c", tmdb_popularity=100000)]
        scores = list(calculate(data, japan_today()))
        self.assertEqual(scores, list(calculate(data, japan_today())))
        self.assertEqual([s for s, _, _ in scores], [25, 25, 100])
        self.assertEqual(
            [m["id"] for m in ranking([dict(id=k, demand_score=s) for s, _, k in reversed(scores)])],
            ["c", "a", "b"],
        )

    def test_season_calendar(self):
        release = date(2026, 12, 18)
        self.assertEqual([season_end(release, r).isoformat() for r in "SABCD"],
                         ["2027-03-17", "2027-02-17", "2027-01-17", "2026-12-31", "2026-12-24"])
        self.assertEqual(season_end(date(2028, 1, 31), "B"), date(2028, 2, 29))

    def test_season_limits_and_spacing(self):
        day = (japan_today() + timedelta(days=2)).isoformat()
        film = dict(id="hit", title="hit", duration_minutes=90, is_published=True,
                    candidate=True, release_date=day, screening_start=day, screening_end=day,
                    demand_score=98)
        films = {"hit": film, "new": dict(film, id="new", demand_score=2),
                 "unknown": dict(film, id="unknown", duration_minutes=None),
                 "private": dict(film, id="private", is_published=False)}
        rooms = {"large": dict(seat_count=200), "small": dict(seat_count=70)}
        history = Counter()
        cfg = dict(first=day, last=day)
        rows = season_day(cfg, films, rooms, [], history, Counter(), 0.3)
        self.assertEqual(set(history), {"hit", "new"})
        self.assertGreater(history["hit"], history["new"])
        starts = sorted(s["start"] for s in rows if s["movie"] == "hit")
        self.assertTrue(all(b - a >= 60 for a, b in zip(starts, starts[1:])))
        self.assertTrue(any(s["room"] == "large" and s["movie"] == "hit" for s in rows))

    def test_discover_all_pages(self):
        mock = [dict(page=i, total_pages=2, total_results=2, results=[dict(id=i)]) for i in [1, 2]]
        with patch("tmdb.fetch", side_effect=mock) as fetch:
            self.assertEqual(discover(japan_today(), japan_today(), {"pages": 0}), [1, 2])
            self.assertEqual(fetch.call_args.kwargs["with_release_type"], "3|2")

    def test_midnight_fixed_clearance_and_impossible(self):
        day = (japan_today() + timedelta(days=2)).isoformat()
        films = {
            "m": dict(
                id="m",
                title="test",
                duration_minutes=110,
                is_published=True,
                candidate=True,
                release_date=day,
                screening_start=day,
                screening_end=day,
                demand_score=90,
            )
        }
        rooms = {"r": dict(seat_count=70)}
        cfg = dict(first=day, last=day, open=1320, close=1440, rules={"m": {"min": 1}})
        slots, _ = generate(cfg, films, rooms, [], [])
        self.assertEqual(slots[0]["end"], 1440)
        slots[0]["fixed"] = True
        self.assertEqual(generate(cfg, films, rooms, [], slots)[0], slots)
        with self.assertRaises(PlanError):
            validate(cfg, films, rooms, [], slots + [dict(slots[0], id="other")])
        cfg["rules"]["m"]["min"] = 2
        with self.assertRaises(PlanError) as failure:
            generate(cfg, films, rooms, [], [])
        self.assertEqual(failure.exception.status, "INFEASIBLE")
        films["m"]["release_date"] = None
        with self.assertRaises(PlanError):
            generate(cfg, films, rooms, [], [])


@unittest.skipUnless(os.getenv("ADMIN_TEST_DATABASE_URL"), "Requires isolated _test database")
class PlanApiTests(unittest.TestCase):
    setUpClass = classmethod(fixtures.AdminApiTest.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.AdminApiTest.tearDownClass.__func__)
    setUp = benefits.BookingBenefitsTest.setUp
    create = fixtures.AdminApiTest.create
    showing = fixtures.AdminApiTest.showing
    book = benefits.BookingBenefitsTest.book
    booking_payload = benefits.BookingBenefitsTest.booking_payload

    def test_catalog_feature_order_is_public_only(self):
        high = self.create()["id"]
        hidden = self.create()["id"]
        with db_conn() as db:
            db.execute("UPDATE movies SET demand_score=91 WHERE id=%s", (high,))
            db.execute("UPDATE movies SET demand_score=99,is_published=false WHERE id=%s", (hidden,))
        movies = list_movies(include_times=True)
        self.assertEqual([m["id"] for m in movies], [high, self.movie["id"]])
        self.assertNotIn("demand_score", movies[0])
        self.assertNotIn("demand_basis", movies[0])

    def test_draft_edit_conflicts_and_protected_seats(self):
        self.assertEqual(self.book().status_code, 201)
        fixtures.hold_seats(self.customer, self.showing_id, [self.seats[1]["id"]])
        day = (self.today + timedelta(days=1)).isoformat()
        response = self.client.post(
            "/api/admin/plans",
            headers=self.headers,
            json=dict(first=day, last=day, rules={self.movie["id"]: {"min": 2}}),
        )
        self.assertEqual(response.status_code, 201, response.json)
        p = response.json
        url = "/api/admin/plans/" + p["id"]
        self.assertTrue(p["existing"][0]["reserved"] and p["existing"][0]["held"])
        self.assertEqual(len(self.client.get("/api/movies/" + self.movie["id"]).json["showings"]), 1)
        p["slots"][0]["fixed"] = True
        saved = self.client.put(url, headers=self.headers, json=p)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.client.put(url, headers=self.headers, json=p).status_code, 409)
        new = self.client.post(url + "/regenerate", headers=self.headers, json=saved.json)
        self.assertIn(p["slots"][0], new.json["slots"])
        with db_conn() as db:
            db.execute("UPDATE screens SET is_active=false")
        self.assertEqual(
            self.client.post(url + "/publish", headers=self.headers, json=new.json).status_code, 409
        )
        with db_conn() as db:
            self.assertEqual(db.execute("SELECT id FROM showings").fetchall(), [(self.showing_id,)])

    def test_paid_supply_cancel_refund_and_scope(self):
        self.assertEqual(self.book().status_code, 201)
        fixtures.hold_seats(self.customer, self.showing_id, [self.seats[1]["id"]])
        with db_conn() as db:
            db.execute("UPDATE showings SET show_date=current_date-1")
            db.execute("UPDATE payments SET paid_at=now()-interval '1 day'")
            db.execute("UPDATE movies SET tmdb_popularity=50")
        recalculate()
        self.assertEqual(list_movies(admin=True)[0]["demand_basis"]["rate"], 0.05)
        self.assertEqual(len(list_movies(admin=True, scope="playing")), 1)
        self.assertFalse(list_movies(admin=True, scope="upcoming"))
        for table, assignment in [
            ("payments", "payment_status='refunded'"),
            ("orders", "order_status='cancelled'"),
        ]:
            with db_conn() as db:
                db.execute("UPDATE payments SET payment_status='paid'")
                db.execute(f"UPDATE {table} SET {assignment}")
            recalculate()
            self.assertEqual(list_movies(admin=True)[0]["demand_basis"]["sold"], 0)

    def test_manual_link_only_updates_external_statistics(self):
        url = "/api/admin/movies/" + self.movie["id"] + "/link"
        with patch("tmdb.fetch",return_value=dict(id=22,title="Other",runtime=94,popularity=0)):
            rev = self.client.get("/api/admin/tmdb/22").json["revision"]
            data = dict(source=22,revision=rev,updated_at=self.movie["updated_at"])
            response = self.client.post(url,json=data,headers=self.headers)
            self.assertEqual(response.status_code,200,response.json)
            self.assertEqual(self.client.post(url,json=data,headers=self.headers).status_code,409)
        movie = list_movies(admin=True)[0]
        self.assertEqual(movie["tmdb_popularity"],0)
        self.assertEqual(movie["title"],self.movie["title"])
        self.assertFalse(movie["auto_sync_enabled"])

    def test_midnight_publication_and_double_click(self):
        day = (self.today + timedelta(days=2)).isoformat()
        p = self.client.post("/api/admin/plans", headers=self.headers,
            json=dict(first=day,last=day,open=1320,close=1440,rules={self.movie["id"]:{"min":1}})).json
        url = "/api/admin/plans/"+p["id"]+"/publish"
        with patch("plan_routes.ensure_screen_seats", side_effect=RuntimeError("injected")):
            self.assertEqual(self.client.post(url,json=p,headers=self.headers).status_code,503)
        with db_conn() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM showings").fetchone()[0],1)
        for _ in range(2):
            self.assertEqual(self.client.post(url,json=p,headers=self.headers).status_code,200)
        shows = self.client.get("/api/movies/"+self.movie["id"]).json["showings"]
        self.assertEqual(len(shows),2)
        self.assertEqual(shows[-1]["end_time"],"24:00:00")

    def test_weekly_once_and_hold_protection(self):
        from plan_routes import weekly
        with db_conn() as db:
            db.execute("TRUNCATE schedule_plans")
        fixtures.hold_seats(self.customer,self.showing_id,[self.seats[0]["id"]])
        result = self.client.delete("/api/admin/showings/"+self.showing_id,headers=self.headers)
        self.assertEqual(result.status_code,409)
        self.assertIsNotNone(weekly(self.today,1))
        self.assertIsNone(weekly(self.today,1))
        with db_conn() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM schedule_plans WHERE published_at IS NULL").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM showings").fetchone()[0],1)
