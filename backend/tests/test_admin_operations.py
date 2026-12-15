"""Run after manage.py migrate, only on the opted-in _test database."""

import io
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import test_admin_api as fixtures
import test_booking_benefits as benefits
import tmdb
from manage import migrate
from app import app
from database.db import db_conn
from membership import refresh_membership
from movie_image_storage import prune_images
from reservation_policy import JST


def source(movie_id=52, **params):
    return dict(
        id=movie_id,
        title="取込作品",
        runtime=110,
        overview="あらすじ",
        genres=[{"name": "ドラマ"}],
        homepage="https://example.org/",
        credits={"crew": [{"job": "Director", "name": "監督"}], "cast": [{"name": "出演者"}]},
        production_companies=[{"name": "制作会社"}],
        release_dates={
            "results": [
                {
                    "iso_3166_1": "JP",
                    "release_dates": [{"type": 3, "release_date": "2026-03-10T00:00:00.000Z"}],
                }
            ]
        },
        **params,
    )


@unittest.skipUnless(os.getenv("ADMIN_TEST_DATABASE_URL"), "Requires isolated _test database")
class OperationsTest(unittest.TestCase):
    setUpClass = classmethod(fixtures.AdminApiTest.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.AdminApiTest.tearDownClass.__func__)
    setUp = benefits.BookingBenefitsTest.setUp
    create = fixtures.AdminApiTest.create
    showing = fixtures.AdminApiTest.showing
    book = benefits.BookingBenefitsTest.book
    booking_payload = benefits.BookingBenefitsTest.booking_payload
    cancel = benefits.BookingBenefitsTest.cancel
    coupon = benefits.BookingBenefitsTest.coupon

    def write(self, path, payload, status=200, method="post"):
        result = getattr(self.client, method)("/api/admin/" + path, headers=self.headers, json=payload)
        self.assertEqual(result.status_code, status, result.json)
        return result.json

    def get(self, path):
        result = self.client.get("/api/admin/" + path)
        self.assertEqual(result.status_code, 200, result.json)
        return result.json

    def test_stopped_showing_and_room_reject_sales(self):
        row = self.showing_row()
        path = "showings/" + row["id"]
        self.write(path, {**row, "start_time":"12:00", "publication_status":"stopped"}, 200, "put")
        self.assertEqual(self.client.get("/api/screenings/" + row["id"]).status_code,404)
        self.assertEqual(self.client.get("/api/movies?include=showtimes").json[0]["showtimes"],[])
        detail = self.client.get("/api/movies/" + self.movie["id"]).json
        self.assertEqual(detail["showings"][0]["publication_status"], "stopped")
        self.write(path, {**self.showing_row(), "start_time":"12:00", "publication_status":"on_sale"}, 200, "put")
        screen = next(s for s in self.get("operations")["screens"] if s["id"]==row["screen_id"])
        self.write("screens/" + screen["id"], {**screen, "is_active":False},200,"put")
        self.assertEqual(self.client.get("/api/screenings/" + row["id"]).status_code,404)

    def test_food_and_timed_content(self):
        item = self.write("foods",dict(title="試験",current_price=330,is_active=True,size="M"),201)
        banner = self.write("banners",dict(title="案内",content_type="food_recommendation",
            food_id=item["id"],is_active=True,start_day=self.today.isoformat(),end_day=self.today.isoformat()),201)
        menu = lambda: self.client.get("/api/catalog-images?menu=1").json
        self.assertIn(banner["id"], [n["id"] for n in menu()["notices"]])
        row = next(r for r in self.get("catalog-images")["foods"] if r["id"]==item["id"])
        self.write("foods/"+row["id"], {**row,"is_active":False},200,"put")
        self.assertNotIn(row["id"],[f["id"] for f in menu()["menu"]])
        self.assertNotIn(banner["id"], [n["id"] for n in menu()["notices"]])

    def test_sales_preserves_paid_and_refunded_events(self):
        response = self.book()
        self.assertEqual(response.status_code, 201)
        today = datetime.now(JST).date().isoformat()
        path = f"sales?from={today}&to={today}"
        row = self.get(path)["periods"][0]
        self.assertEqual(row["orders"], 1)
        self.assertEqual(row["net"], row["ticket"] + row["food"] - row["discount"])
        with db_conn() as conn:
            order = conn.execute("SELECT id FROM orders WHERE order_status='paid'").fetchone()[0]
        self.assertEqual(self.cancel(order).status_code, 200)
        after = self.get(path)["periods"][0]
        self.assertEqual(after["net"], 0)
        self.assertEqual(after["refunded"], row["net"])

    def test_catalog_times_are_current_minimal_and_only_for_public_films(self):
        def catalog():
            response = self.client.get("/api/movies?include=showtimes")
            self.assertEqual(response.status_code, 200)
            return {item["id"]: item for item in response.json}

        key = self.movie["id"]
        show = self.showing_row()
        self.assertEqual(catalog()[key]["showtimes"], [
            {field: show[field] for field in ("movie_id", "show_date", "start_time", "presentation_type")}
        ])
        self.assertNotIn("showtimes", self.client.get("/api/movies").json[0])
        with db_conn() as conn:
            conn.execute("UPDATE showings SET show_date=CURRENT_DATE-1 WHERE id=%s", (self.showing_id,))
        self.assertEqual(catalog()[key]["showtimes"], [])
        with db_conn() as conn:
            conn.execute("UPDATE movies SET is_published=false WHERE id=%s", (key,))
        self.assertNotIn(key, catalog())

    def showing_row(self):
        return next(s for s in self.get("operations")["showings"] if s["id"] == self.showing_id)

    def test_schedule_edit_clearance_price_checkout_and_history(self):
        row = self.showing_row()
        fields = {**row, "start_time": "14:09"}
        self.write("showings", fields, 409)
        other = self.write("showings", {**fields, "start_time": "14:10"}, 201)
        url = "showings/" + self.showing_id
        self.write(url, {**row, "start_time": "12:01"}, 409, "put")
        self.write(url, {**row, "start_time": "11:50", "prices": {"general": 0}}, 200, "put")
        self.assertNotEqual(self.showing_row()["id"], other["id"])
        self.assertEqual(self.showing_row()["start_time"], "11:50:00")
        self.assertEqual(
            self.client.get("/api/screenings/" + self.showing_id).json["ticket_types"][0]["price"], 0
        )
        self.write(url, {**row, "start_time": "11:45"}, 409, "put")
        row = {**self.showing_row(), "start_time": "11:50"}
        self.write(url, {**row, "prices": {"bad": 300}}, 422, "put")
        self.write(url, {**row, "prices": {"general": -1}}, 422, "put")
        self.write(url, {**row, "prices": {"general": 1250}}, 200, "put")
        detail = self.client.get("/api/movies/" + self.movie["id"]).json
        self.assertEqual(next(t["price"] for t in detail["ticket_types"] if t["id"] == "general"), 1800)
        self.assertEqual(next(s["prices"] for s in detail["showings"] if s["id"] == self.showing_id), {"general": 1250})
        quote = self.customer.post(
            "/api/reservations/quote", json=self.booking_payload(), headers=self.customer_headers
        )
        self.assertEqual(quote.json["ticket_total_price"], 1250)
        result = self.book(expected_total=1770)
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(result.json["ticket_total_price"], 1250)
        row = {**self.showing_row(), "start_time": "11:50"}
        self.write(url, {**row, "start_time": "11:00"}, 409, "put")
        self.write(url, {**row, "prices": {}}, 200, "put")
        self.assertEqual(
            self.client.get("/api/screenings/" + self.showing_id).json["ticket_types"][0]["price"], 1800
        )
        self.assertEqual(self.book(1, expected_total=1770).status_code, 409)
        self.assertEqual(
            self.get("reservations/" + str(result.json["reservation_id"]))["seats"][0]["price_at_purchase"],
            1250,
        )

    def test_layout_atomicity_and_real_guest_purchase(self):
        first = self.get("operations")
        theater = first["theaters"][0]["id"]
        payload = {"theater_id": theater, "name": "追加スクリーン", "layout": "small"}
        self.write("screens", {**payload, "seat_count": 100}, 422)
        self.write("screens", {**payload, "layout": "unknown"}, 422)
        with patch(
            "schedule_routes.ensure_screen_seats", side_effect=RuntimeError("injected layout failure")
        ):
            self.write("screens", payload, 503)
        self.assertEqual(first["screens"], self.get("operations")["screens"])
        room = self.write("screens", payload, 201)
        self.assertEqual(room["seat_count"], 70)
        for layout, count, last in [("medium", 120, "H-15"), ("large", 200, "J-20")]:
            added = self.write("screens", {**payload, "layout": layout, "name": layout}, 201)
            self.assertEqual(added["seat_count"], count)
            with db_conn() as conn:
                seats = conn.execute(
                    "SELECT seat_label FROM seats WHERE screen_id=%s ORDER BY row_name,seat_number",
                    (added["id"],),
                ).fetchall()
            self.assertEqual((len(seats), seats[0][0], seats[-1][0]), (count, "A-1", last))
        self.write("screens", payload, 409)
        self.showing_id = self.write(
            "showings", {**self.showing_row(), "screen_id": room["id"], "start_time": "11:00"}, 201
        )["id"]
        self.seats = self.client.get("/api/screenings/" + self.showing_id).json["seats"]
        self.assertEqual(len(self.seats), 70)
        self.assertEqual(self.seats[-1]["seat_label"], "G-10")
        guest = app.test_client()
        fixtures.hold_seats(guest, self.showing_id, [self.seats[-1]["id"]])
        row = self.showing_row()
        self.write("showings/" + self.showing_id, {**row, "start_time": "10:00"}, 409, "put")
        booked = guest.post(
            "/api/reservations",
            json=self.booking_payload(-1, contact_email="user@example.test"),
            headers=fixtures.ORIGIN,
        )
        self.assertEqual(booked.status_code, 201, booked.json)
        member = self.book(1)
        self.assertEqual(member.status_code, 201, member.json)
        criteria = {
            "email": " User@example.test ",
            "movie": self.movie["title"],
            "status": "paid",
            "show_date": row["show_date"],
        }
        found = self.write("reservations/search", criteria)["reservations"]
        self.assertEqual({r["user_id"] for r in found}, {None, self.user_id})
        expected = self.get("reservations/" + str(booked.json["reservation_id"]))
        self.assertIsNone(expected["user_id"])
        self.assertIsNone(expected["member_code"])
        self.assertEqual(expected["email"], "user@example.test")
        self.assertEqual(expected["seats"][0]["seat_label"], "G-10")
        self.assertEqual(expected["payments"][0]["payment_amount"], 2320)
        code = self.get("members/" + str(self.user_id))["user"]["member_code"]
        for key in (code, str(self.user_id)):
            match = self.write("reservations/search", {**criteria, "member_id": key})["reservations"]
            self.assertEqual([r["id"] for r in match], [member.json["reservation_id"]])
        self.assertFalse(
            self.write("reservations/search", {**criteria, "email": "nobody@example.test"})["reservations"]
        )
        self.assertEqual(self.client.get("/api/admin/members/0").status_code, 404)
        path = "reservations/" + str(expected["id"]) + "/cancel"
        self.assertEqual(self.customer.post("/api/admin/"+path).status_code,401)
        self.assertEqual(self.write(path,{})["reservation_status"], "cancelled")

    def test_coupon_conditions_toggle_and_history(self):
        c = self.coupon(members_only=True, minimum_amount=2500)
        self.assertEqual(self.book(coupon_code=c["code"]).json["code"], "coupon_minimum")
        path = "coupons/" + str(c["id"])
        c = self.write(path, {**c, "minimum_amount": 2000}, 200, "put")["coupon"]
        guest = app.test_client().post(
            "/api/reservations/quote",
            json=self.booking_payload(coupon_code=c["code"]),
            headers=fixtures.ORIGIN,
        )
        self.assertEqual(guest.json["code"], "coupon_member")
        order = self.book(coupon_code=c["code"])
        self.assertEqual(order.json["total_price"], 1820)
        c = self.write(path, {**c, "is_active": False, "code": "NEWCODE"}, 200, "put")["coupon"]
        self.assertEqual(self.book(1, coupon_code="NEWCODE").json["code"], "inactive_coupon")
        self.assertEqual(
            self.get("reservations/" + str(order.json["reservation_id"]))["coupon_code"], "HAL500"
        )
        self.write(path, {**c, "is_active": True}, 200, "put")
        self.assertEqual(self.book(1, coupon_code="NEWCODE").status_code, 201)

    def test_image_reference_lifecycle_and_prune_both_modes(self):
        for mode in ("database", "local"):
            with (
                self.subTest(mode=mode),
                tempfile.TemporaryDirectory() as directory,
                patch.dict(app.config, MOVIE_IMAGE_STORAGE=mode, UPLOAD_DIRECTORY=directory),
                patch.dict(os.environ, MOVIE_IMAGE_STORAGE=mode, UPLOAD_DIRECTORY=directory),
            ):

                def upload():
                    r = self.client.post(
                        "/api/admin/uploads",
                        data={"image": (io.BytesIO(fixtures.png_bytes()), "test.png")},
                        headers=self.headers,
                    )
                    self.assertEqual(r.status_code, 201)
                    return r.json["url"]

                one, two = upload(), upload()
                food = self.get("catalog-images")["foods"][0]
                path = "foods/popcorn/image"
                self.write(path, {**food, "image_url": "../not-an-image"}, 422, "put")
                self.write(path, {**food, "image_url": one}, 200, "put")
                self.write(path, {**food, "image_url": None}, 409, "put")
                banner = self.write("banners", {"title": "新着", "image_url": one, "is_active": True}, 201)
                data = self.client.get("/api/catalog-images").json
                self.assertEqual(data["foods"]["popcorn"], data["banners"][0]["image_url"])
                banner_path = "banners/" + str(banner["id"])
                self.write(
                    banner_path, {**self.get("catalog-images")["banners"][0], "image_url": two}, 200, "put"
                )
                if mode == "database":
                    with db_conn() as conn:
                        conn.execute(
                            "UPDATE movie_images SET created_at=now()-interval '2 days' WHERE filename=ANY(%s)",
                            ([one.split("/")[-1], two.split("/")[-1]],),
                        )
                else:
                    for file in Path(directory).iterdir():
                        os.utime(file, (1000, 1000))
                prune_images()
                for url in (one, two):
                    with self.client.get(url.replace("/cinema/", "/")) as response:
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.mimetype, "image/webp")
                self.write(path, {**self.get("catalog-images")["foods"][0], "image_url": two}, 200, "put")
                self.write(banner_path, self.get("catalog-images")["banners"][0], 200, "delete")
                prune_images()
                self.assertEqual(self.client.get(one.replace("/cinema/", "/")).status_code, 404)
                self.assertEqual(self.client.get("/api/catalog-images").json["foods"]["popcorn"], two)
                self.write(path, {**self.get("catalog-images")["foods"][0], "image_url": None}, 200, "put")
                self.assertEqual(self.client.get("/api/catalog-images").json, {"banners": [], "foods": {}})

    def test_import_keeps_official_candidates_when_sync_has_no_videos(self):
        def video(key, language):
            return {"key": key, "iso_639_1": language, "official": True, "site": "YouTube", "type": "Trailer"}

        clips = [video("abcdefghijk", "en"), video("ABCDEFGHIJK", "ja"),
                 {**video("12345678901", "ja"), "official": False}]
        with patch("tmdb.fetch", return_value=source(videos={"results": clips})):
            url = "movies/" + self.write("tmdb/52/import", {}, 201)["id"]
        movie = self.get(url)["movie"]
        self.assertEqual(movie["preview_keys"], ["ABCDEFGHIJK", "abcdefghijk"])
        self.assertEqual(movie["youtube_id"], "ABCDEFGHIJK")
        self.write(url, {**movie, "backdrop_image": "/images/man.jpg"}, 200, "put")
        movie = self.get(url)["movie"]
        self.assertEqual(movie["manual_fields"], ["backdrop_image"])
        with patch("tmdb.fetch", return_value=source()):
            self.write(url + "/sync", {
                "updated_at": movie["updated_at"], "confirm_overwrite": True,
                "revision": self.get("tmdb/52")["revision"],
            }, 200)
        self.assertEqual(self.get(url)["movie"]["preview_keys"], movie["preview_keys"])

    def test_tmdb_manual_priority_errors_retry_and_deduplication(self):
        with patch("tmdb.fetch", return_value={"results": [{"id": 52, "title": "取込作品"}]}):
            self.assertIsNone(self.get("tmdb/search?q=test")["results"][0]["existing"])
        with patch("tmdb.fetch", return_value=source()):
            self.assertEqual(self.get("tmdb/52")["director"], "監督")
            movie_id = self.write("tmdb/52/import", {}, 201)["id"]
            self.write("tmdb/52/import", {}, 409)
        url = "movies/" + movie_id

        def movie():
            return self.get(url)["movie"]

        imported = movie()
        self.assertEqual(
            [
                imported[k]
                for k in ("director", "cast_members", "distributor", "official_site_url", "release_date")
            ],
            ["監督", "出演者", "", "https://example.org/", "2026-03-10"],
        )
        self.assertFalse(imported["is_published"])
        self.assertEqual(self.client.get("/api/" + url).status_code, 404)
        self.write(
            url,
            {
                **imported,
                "poster_image": "/images/man.jpg",
                "is_published": True,
                "screening_start": self.payload["screening_start"],
                "screening_end": self.payload["screening_end"],
            },
            200,
            "put",
        )
        self.assertEqual(movie()["manual_fields"], ["poster_image"])
        with patch("tmdb.fetch", return_value=source()):
            confirmation = {
                "updated_at": movie()["updated_at"],
                "confirm_overwrite": True,
                "revision": self.get("tmdb/52")["revision"],
            }
            with patch("tmdb.fetch", return_value={"id": 52, "title": "差し替え"}):
                self.write(url + "/sync", confirmation, 409)
            self.assertEqual(movie()["manual_fields"], ["poster_image"])
            self.write(url + "/sync", confirmation)
        self.write(url, {**movie(), "distributor": "国内配給"}, 200, "put")
        self.assertTrue(movie()["auto_sync_enabled"])
        with db_conn() as conn:
            conn.execute("UPDATE movies SET sync_attempted_at=NULL")
        with patch("tmdb.fetch", return_value={"id": 52, "title": "再取得"}) as fetch:
            tmdb.sync_due()
            tmdb.sync_due()
            self.assertEqual(fetch.call_count, 1)
        self.assertEqual(movie()["title"], "再取得")
        self.assertEqual(movie()["director"], "監督")
        self.assertEqual(movie()["distributor"], "国内配給")
        self.assertEqual(movie()["screening_end"], self.payload["screening_end"])
        success = movie()["last_synced_at"]
        with patch("tmdb.fetch", return_value={"id": 99, "title": "別作品"}):
            self.assertEqual(tmdb.sync_one(movie_id), "error")
        self.assertEqual(movie()["last_synced_at"], success)
        self.assertEqual(movie()["title"], "再取得")
        self.assertEqual(self.get("alerts")["ALERT-001"], 1)
        with patch("tmdb.fetch", return_value=source()):
            self.assertEqual(tmdb.sync_one(movie_id), "success")
        self.assertEqual(self.get("alerts")["ALERT-001"], 0)

        def race(*args, **kwargs):
            self.write(
                url,
                {**movie(), "director": "手動変更", "cast_members": "", "official_site_url": ""},
                200,
                "put",
            )
            return source()

        with patch("tmdb.fetch", side_effect=race):
            self.assertEqual(tmdb.sync_one(movie_id), "skipped")
        with patch("tmdb.fetch", return_value={**source(), "title": "更新済み"}) as fetch:
            self.assertEqual(tmdb.sync_one(movie_id), "success")
            self.assertEqual(movie()["title"], "更新済み")
            fetch.reset_mock()
            self.assertEqual(tmdb.sync_one(self.movie["id"]), "skipped")
            fetch.assert_not_called()
        self.assertEqual(movie()["director"], "手動変更")
        self.assertEqual(movie()["cast_members"], "")
        self.assertEqual(movie()["official_site_url"], "")
        with patch("tmdb.fetch", return_value=source()):
            self.write(url + "/sync", {"updated_at": movie()["updated_at"], "confirm_overwrite": True,
                "revision": self.get("tmdb/52")["revision"], "restore_fields": ["director"]})
        self.assertEqual(movie()["director"], "監督")
        self.assertNotIn("director", movie()["manual_fields"])
        self.assertIn("cast_members", movie()["manual_fields"])
        self.assertEqual(movie()["cast_members"], "")
        self.assertNotIn("sync_error", self.client.get("/api/" + url).json["movie"])

    def test_real_alerts_exclude_drafts_normal_pending_and_resolved(self):
        self.assertEqual(sum(self.get("alerts").values()), 0)
        another = self.create()
        self.assertEqual(self.get("alerts")["ALERT-002"], 1)
        self.write("movies/" + another["id"], {**another, "is_published": False}, 200, "put")
        self.assertEqual(self.get("alerts")["ALERT-002"], 0)
        self.book()
        self.assertEqual(self.get("alerts")["ALERT-003"], 0)
        with db_conn() as conn:
            conn.execute("UPDATE reservation_email_outbox SET attempts=1,last_error='TimeoutError'")
        self.assertEqual(self.get("alerts")["ALERT-003"], 1)
        self.assertEqual(len(self.write("reservations/search", {"retry": "1"})["reservations"]), 1)
        with db_conn() as conn:
            conn.execute("UPDATE reservation_email_outbox SET status='sent'")
        self.assertEqual(self.get("alerts")["ALERT-003"], 0)

    def test_rolling_window_and_payment_filters(self):
        now = datetime(2025, 2, 28, 14, tzinfo=JST)
        with patch("membership.now_jst", return_value=now):
            self.book(0)
            self.book(1)
            fixtures.hold_seats(self.customer, self.showing_id, [self.seats[3]["id"]])
            with db_conn() as conn, conn.cursor() as cur:
                def count(at=now):
                    return refresh_membership(cur, self.user_id, at=at)["visits"]

                cur.execute("UPDATE showings SET show_date='2025-02-28',end_time='14:00'")
                self.assertEqual(count(now - timedelta(seconds=1)), 0)
                self.assertEqual(count(), 1)
                for status in ("pending", "expired", "cancelled"):
                    # Expiry also releases seats. Roll back all effects before the next case.
                    with conn.transaction(force_rollback=True):
                        cur.execute("UPDATE orders SET order_status=%s", (status,))
                        self.assertEqual(count(), 0)
                with conn.transaction(force_rollback=True):
                    cur.execute("UPDATE orders SET user_id=NULL")
                    self.assertEqual(count(), 0)
                cur.execute("UPDATE payments SET payment_status='refunded'")
                self.assertEqual(count(), 0)
                cur.execute("UPDATE payments SET payment_status='paid'")
                cur.execute("UPDATE showings SET show_date='2024-02-28'")
                self.assertEqual(count(), 1)
                self.assertEqual(count(now + timedelta(microseconds=1)), 0)
                cur.execute("UPDATE showings SET show_date='2023-02-28'")
                self.assertEqual(count(datetime(2024, 2, 29, 14, tzinfo=JST)), 1)
                self.assertEqual(count(datetime(2024, 2, 29, 14, 1, tzinfo=JST)), 0)
                cur.execute("UPDATE showings SET show_date='2024-02-29',end_time='24:00'")
                self.assertEqual(count(datetime(2024, 3, 1, tzinfo=JST)), 1)
                cur.execute("UPDATE reservation_seats SET released_at=now()")
                self.assertEqual(count(), 0)
                self.assertIsNone(refresh_membership(cur, None))

    def test_monthly_grants_demotion_restoration_and_single_use(self):
        now = datetime(2026, 7, 15, 18, tzinfo=JST)
        with patch("membership.now_jst", return_value=now):
            orders = [self.book(i).json["reservation_id"] for i in range(14)]
            with db_conn() as conn:
                conn.execute("UPDATE showings SET show_date=%s", (now.date(),))
                conn.execute(
                    """INSERT INTO reservation_seats(order_id,showing_id,seat_id,ticket_type_id,ticket_type_label)
                    VALUES (%s,%s,%s,'general','一般')""",
                    (orders[0], self.showing_id, self.seats[15]["id"]),
                )
                # First two orders share a showing. The third is a second show on the same day.
                for i, order in enumerate(orders[2:]):
                    key = f"visit-{i}"
                    conn.execute("""INSERT INTO showings(id,movie_id,screen_id,show_date,start_time,end_time)
                                    VALUES (%s,%s,'test-screen',%s,'09:00','11:00')""",
                                 (key, self.movie["id"], now.date() - timedelta(days=i)))
                    conn.execute("UPDATE reservation_seats SET showing_id=%s WHERE order_id=%s", (key, order))
            path = "members/" + str(self.user_id)

            def summary():
                return self.get(path)["membership"]

            def refresh(_):
                with db_conn() as conn, conn.cursor() as cur:
                    return refresh_membership(cur, self.user_id)["rank"]

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(list(pool.map(refresh, range(2))), ["platinum", "platinum"])
            self.assertEqual(summary(), self.customer.get("/api/member/benefits").json)
            self.assertEqual(summary()["monthly"], 14)
            self.assertEqual(len(summary()["available"]), 4)
            self.assertEqual(len(summary()["history"]), 4)
            for count, expected in [(0,"bronze"), (1,"bronze"), (2,"bronze"), (3,"silver"), (5,"silver"),
                                    (6,"gold"), (11,"gold"), (12,"platinum"), (13,"platinum")]:
                with db_conn() as conn:
                    conn.execute("UPDATE orders SET order_status=CASE WHEN id=ANY(%s) THEN 'paid' ELSE 'cancelled' END",
                                 (orders[:count+1] if count else [],))
                m = summary()
                self.assertEqual((m["visits"], m["rank"]), (count, expected))
                self.assertEqual(len(m["available"]), 4 if count>=2 else 3)
            self.assertEqual(sum(h["event"] == "granted" for h in summary()["history"]), 4)
            reward = summary()["available"][0]["id"]
            url = f"/api/admin/{path}/benefits/{reward}/use"
            token = self.client.get_cookie("cinema_admin_session").value

            def use(_):
                client = app.test_client()
                client.set_cookie("cinema_admin_session", token)
                return client.post(url, headers=self.headers).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(use, range(2))), [200, 409])
            self.assertEqual(len(summary()["available"]), 3)
            self.assertEqual(sum(h["event"] == "used" for h in summary()["history"]), 1)
            self.assertEqual(self.customer.get("/api/member/benefits").json["rank"], "platinum")
        with db_conn() as conn, conn.cursor() as cur:
            changed = refresh_membership(cur, self.user_id, at=now + timedelta(days=31))
            self.assertEqual(changed["rank"], "platinum")
            changed = refresh_membership(cur, self.user_id, at=now + timedelta(days=366))
            self.assertEqual(changed["rank"], "bronze")
            cur.execute("SELECT status,count(*) FROM membership_benefits GROUP BY status")
            self.assertEqual(dict(cur.fetchall()), {"expired": 6, "used": 1})

    def test_cancellation_revokes_monthly_qualification(self):
        with patch(
            "membership.now_jst",
            return_value=datetime.combine(self.today + timedelta(days=1), datetime.min.time(), JST),
        ):
            ids = [self.book(i).json["reservation_id"] for i in range(3)]
            with db_conn() as conn:
                self.assertEqual(
                    conn.execute("SELECT kind,status FROM membership_benefits").fetchall(),
                    [("monthly", "available")],
                )
            self.assertEqual(self.cancel(ids[0]).status_code, 200)
            self.assertEqual(self.cancel(ids[0]).status_code, 200)
            with db_conn() as conn:
                self.assertEqual(
                    conn.execute("SELECT event FROM benefit_history ORDER BY id").fetchall(),
                    [("granted",), ("revoked",)],
                )

    def test_preserve_checkout_and_rewards_across_migrations(self):
        code = self.coupon()["code"]
        with patch(
            "membership.now_jst",
            return_value=datetime.combine(self.today + timedelta(days=1), datetime.min.time(), JST),
        ):
            ids = [self.book(i, coupon_code=code).json["reservation_id"] for i in range(3)]
            path = "members/" + str(self.user_id)
            order = "reservations/" + str(ids[0])
            snapshot = self.get(path)
            self.assertEqual(len(snapshot["membership"]["history"]), 1)
            receipt = self.get(order)
            migrate()
            migrate()
            self.assertEqual(self.get(path), snapshot)
            self.assertEqual(self.get(order), receipt)

    def test_unknown_runtime_and_no_japanese_release_stay_unpublished(self):
        film = {"id": 71, "title": "情報未確定", "runtime": 0, "release_date": "2026-04-01"}
        with patch("tmdb.fetch", return_value=film):
            movie_id = self.write("tmdb/71/import", {}, 201)["id"]
        draft = self.get("movies/" + movie_id)["movie"]
        self.assertIsNone(draft["duration_minutes"])
        self.assertIsNone(draft["release_date"])
        self.assertIsNone(draft["screening_start"])
        self.assertFalse(draft["is_published"])
        self.write("movies/" + movie_id + "/auto-schedule", {}, 422)
        self.write("showings", {**self.showing_row(), "movie_id": movie_id, "start_time": "17:00"}, 422)
        self.assertNotIn(movie_id, [m["id"] for m in self.client.get("/api/movies").json])

    def test_missing_japanese_and_invalid_source_fields(self):
        raw = {"id": 73, "title": "", "original_title": "Original", "overview": None,
               "release_date": "2026-01-01", "poster_path": "//external.invalid/x.jpg",
               "backdrop_path": "/../a.jpg", "credits": {"cast": [{}], "crew": None}}
        with patch("tmdb.fetch", return_value={"results": [raw, {"id": 1}, {"id": True, "title": "x"}]}):
            self.assertEqual([m["title"] for m in self.get("tmdb/search?q=検索")["results"]], ["Original"])
        with patch("tmdb.fetch", return_value=raw), patch("tmdb.HTTPSConnection") as network:
            self.assertEqual(tmdb.details(73), {"title": "Original","original_title":"Original"})
            key = self.write("tmdb/73/import", {}, 201)["id"]
            self.assertEqual(tmdb.sync_one(key), "error")
            network.assert_not_called()
        movie = self.get("movies/" + key)["movie"]
        self.assertEqual(movie["title"], "Original")
        self.assertFalse(movie["is_published"])
        self.assertIsNone(movie["release_date"])
        for data in ({"id": 73, "title": "\ud800"}, {"id": True, "title": "true"}):
            with patch("tmdb.fetch", return_value=data), self.assertRaises(tmdb.SourceError):
                tmdb.details(data["id"] if type(data["id"]) is int else 1)

    def test_tmdb_images_stay_local_and_referenced_after_sync(self):
        def jpeg(size):
            stream = io.BytesIO()
            Image.new("RGB", size, "blue").save(stream, "JPEG")
            return stream.getvalue()

        film = source(poster_path="/poster.jpg", backdrop_path="/backdrop.jpg")
        with (tempfile.TemporaryDirectory() as folder,
              patch.dict(app.config, UPLOAD_DIRECTORY=folder, MOVIE_IMAGE_STORAGE="local"),
              patch.dict(os.environ, UPLOAD_DIRECTORY=folder, MOVIE_IMAGE_STORAGE="local",HTTPS_PROXY=""),
              patch("tmdb.fetch", return_value=film),
              patch("tmdb.HTTPSConnection") as network):
            client = network.return_value
            response = client.getresponse.return_value
            response.status = 200
            response.length = 0
            preview = self.get("tmdb/52")
            self.assertTrue(preview["backdrop_image"].endswith("/w1280/backdrop.jpg"))
            self.assertEqual(list(Path(folder).iterdir()), [])
            pair = [jpeg((16, 24)), jpeg((32, 18))]
            response.read.side_effect = pair
            with patch("movie_image_storage.os.link", side_effect=OSError("private path")):
                failed = self.write("tmdb/52/import", {}, 503)
                self.assertIn("保存", failed["message"])
                self.assertNotIn("private path", failed["message"])
            self.assertEqual(list(Path(folder).iterdir()), [])
            client.request.reset_mock()
            response.read.side_effect = [*pair, pair[0], b"not jpeg"]
            key = self.write("tmdb/52/import", {}, 201)["id"]
            self.write("tmdb/52/import", {}, 409)
            self.assertEqual(client.request.call_count, 2)
            self.assertEqual(network.call_args.args[0], "image.tmdb.org")
            for call in client.request.call_args_list:
                self.assertNotIn("Authorization", call.kwargs["headers"])
            self.assertEqual(tmdb.sync_one(key), "success")  # no Flask context in the worker
            self.assertEqual(client.request.call_count, 2)  # no CDN traffic for unchanged sources
            movie = self.get("movies/" + key)["movie"]
            self.assertEqual(len(list(Path(folder).glob("*.webp"))), 2)
            for path in Path(folder).glob("*.webp"):
                os.utime(path, (1, 1))
            self.assertEqual(prune_images(), 0)
            for field in ("poster_image", "backdrop_image"):
                self.assertRegex(movie[field], r"^/api/cinema/media/[a-f0-9]{32}\.webp$")
                with self.client.get(movie[field].replace("/cinema/", "/")) as image:
                    self.assertEqual(image.status_code, 200)
                    self.assertEqual(image.mimetype, "image/webp")
                    with Image.open(io.BytesIO(image.data)) as decoded:
                        self.assertEqual(decoded.format, "WEBP")
            film.update(title="途中の失敗で保存しない", poster_path="/next.jpg", backdrop_path="/broken.jpg")
            self.assertEqual(tmdb.sync_one(key), "error")
            after = self.get("movies/" + key)["movie"]
            for name in (*tmdb.SYNC_FIELDS, "last_synced_at"):
                self.assertEqual(after[name], movie[name])
            self.assertIn("画像", after["sync_error"])
            self.assertEqual(client.request.call_count, 4)
            film.pop("poster_path")
            film["backdrop_path"] = "/fixed.jpg"
            response.read.side_effect = [jpeg((48, 27))]
            self.assertEqual(tmdb.sync_one(key), "success")
            repaired = self.get("movies/" + key)["movie"]
            self.assertEqual(repaired["poster_image"], movie["poster_image"])
            self.assertNotEqual(repaired["backdrop_image"], movie["backdrop_image"])
            self.assertIsNone(repaired["sync_error"])

    def test_tmdb_upstream_failures_preserve_films_and_stop_throttled_batch(self):
        with patch("tmdb.fetch", return_value=source()):
            key = self.write("tmdb/52/import", {}, 201)["id"]
        before = self.get("movies/" + key)["movie"]
        with patch.dict(os.environ, TMDB_READ_TOKEN="not-a-real-token"), patch("tmdb.HTTPSConnection") as net:
            client = net.return_value
            response = client.getresponse.return_value
            response.length = 0
            for status, body, expected in [
                (401, b"not-a-real-token", "認証"), (403, b"", "認証"), (429, b"", "利用上限"),
                (503, b"", "障害"), (200, b'{"id":52}', "不正"), (200, b'{"id":', "不正"),
                (200, b"x" * 4_000_001, "上限"), (302, b"", "302"),
            ]:
                with self.subTest(status=status):
                    response.status = status
                    response.read.return_value = body
                    self.assertIn(tmdb.sync_one(key), ("error", "paused"))
                    after = self.get("movies/" + key)["movie"]
                    self.assertIn(expected, after["sync_error"])
                    self.assertNotIn("not-a-real-token", after["sync_error"])
                    for name in (*tmdb.SYNC_FIELDS, "last_synced_at", "is_published"):
                        self.assertEqual(after[name], before[name])
            response.status, response.length = 200, 13
            response.read.return_value = b'{"id":52,"title":"Part"}'
            self.assertEqual(tmdb.sync_one(key), "error")
            self.assertEqual(self.get("movies/" + key)["movie"]["title"], before["title"])
            response.length = 0
            client.request.side_effect = TimeoutError("not-a-real-token")
            self.assertEqual(tmdb.sync_one(key), "paused")
            self.assertIn("タイムアウト", self.get("movies/" + key)["movie"]["sync_error"])
            client.request.side_effect = None
            with patch("tmdb.fetch", return_value=source(53)):
                self.write("tmdb/53/import", {}, 201)
            with db_conn() as conn:
                conn.execute("UPDATE movies SET sync_attempted_at=NULL WHERE tmdb_id IS NOT NULL")
            response.status = 429
            client.request.reset_mock()
            tmdb.sync_due()
            self.assertEqual(client.request.call_count,3)
            self.assertEqual(len({call.args[1] for call in client.request.call_args_list}),1)
        with patch.dict(os.environ, TMDB_READ_TOKEN=""), patch("tmdb.HTTPSConnection") as net:
            self.assertEqual(tmdb.sync_one(key), "paused")
            self.assertIn("設定", self.get("movies/" + key)["movie"]["sync_error"])
            net.assert_not_called()
            self.assertEqual(self.client.get("/api/movies/" + self.movie["id"]).status_code, 200)
            self.assertEqual(self.book().status_code, 201)

    def test_tmdb_transport_errors_and_authentication(self):
        with patch.dict(os.environ, TMDB_READ_TOKEN=""):
            missing = self.client.get("/api/admin/tmdb/search?q=test")
            self.assertEqual(missing.status_code, 503)
            self.assertIn("認証情報が設定されていません", missing.json["message"])
        with (
            patch.dict(os.environ, TMDB_READ_TOKEN="local-test-token"),
            patch("tmdb.HTTPSConnection") as transport,
        ):
            client = transport.return_value
            response = client.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"results":[]}'
            self.assertEqual(self.get("tmdb/search?q=test")["results"], [])
            args, kwargs = client.request.call_args
            self.assertTrue(args[1].startswith("/3/search/movie?"))
            self.assertNotIn("local-test-token", args[1])
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer local-test-token")
            for status, content, message in [(401, b"", "認証"), (429, b"", "利用上限"), (200, b"invalid", "不正")]:
                response.status = status
                response.read.return_value = content
                failure = self.client.get("/api/admin/tmdb/52")
                self.assertEqual(failure.status_code, 503)
                self.assertIn(message, failure.json["message"])
                self.assertNotIn("local-test-token", failure.get_data(as_text=True))
            client.request.side_effect = TimeoutError()
            self.assertEqual(self.client.get("/api/admin/tmdb/52").status_code, 503)
            self.assertEqual(client.close.call_count, 9)

    def test_admin_only_and_csrf(self):
        guest = app.test_client()
        for path in (
            "catalog-images",
            "members",
            "members/2",
            "reservations/1",
            "alerts",
            "tmdb/search?q=a",
            "coupons",
            "operations",
        ):
            self.assertEqual(guest.get("/api/admin/" + path).status_code, 401)
            self.assertEqual(self.customer.get("/api/admin/" + path).status_code, 401)
        for path in (
            "reservations/search",
            "members/2/benefits/1/use",
            "screens",
            "banners",
            "tmdb/52/import",
            "coupons",
        ):
            self.assertEqual(
                self.client.post("/api/admin/" + path, json={}, headers=fixtures.ORIGIN).status_code, 403
            )
            self.assertEqual(guest.post("/api/admin/" + path, json={}).status_code, 401)
        self.assertEqual(guest.get("/api/member/benefits").status_code, 401)
