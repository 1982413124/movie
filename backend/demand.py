"""Relative demand, calculated from completed performances and paid seats only."""

import json
import os
from bisect import bisect_left, bisect_right

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from database.db import db_conn
from movie_domain import japan_today

BEFORE = {"P": 60, "V": 20, "F": 20}
AFTER = {"P": 20, "V": 10, "F": 10, "O": 40, "G": 20}
TARGETS = {"S": (5, 7), "A": (4, 5), "B": (2, 3), "C": (1, 2), "D": (0, 1)}

METRICS = """
WITH paid AS (
    SELECT DISTINCT rs.showing_id,rs.seat_id,p.paid_at,sh.movie_id
    FROM orders o JOIN reservation_seats rs ON rs.order_id=o.id
    JOIN showings sh ON sh.id=rs.showing_id
    JOIN seats st ON st.id=rs.seat_id AND st.screen_id=sh.screen_id
    JOIN LATERAL (SELECT payment_status,paid_at FROM payments
        WHERE order_id=o.id ORDER BY id DESC LIMIT 1) p ON true
    WHERE o.order_status='paid' AND p.payment_status='paid' AND rs.released_at IS NULL
        AND sh.publication_status='on_sale' AND (sh.show_date>=current_date-7 OR p.paid_at>=current_date-14)
), sales AS (
    SELECT showing_id,count(*) sold FROM paid GROUP BY showing_id
), capacity AS (
    SELECT screen_id,count(*) seats FROM seats GROUP BY screen_id
), runs AS (
    SELECT sh.movie_id,sh.id,c.seats,coalesce(s.sold,0) sold,
           extract(isodow FROM sh.show_date)>=6 weekend
    FROM showings sh JOIN capacity c USING(screen_id) LEFT JOIN sales s ON s.showing_id=sh.id
    WHERE sh.show_date>=current_date-7 AND sh.show_date<current_date
      AND sh.publication_status='on_sale'
), stats AS (
    SELECT movie_id,sum(seats)::int supply,sum(sold)::int sold,count(*) shows,
        sum(sold) FILTER(WHERE weekend)::float/nullif(sum(seats) FILTER(WHERE weekend),0) weekend,
        sum(sold) FILTER(WHERE NOT weekend)::float/nullif(sum(seats) FILTER(WHERE NOT weekend),0) weekday
    FROM runs GROUP BY movie_id
), trend AS (
    SELECT movie_id,count(*) FILTER(WHERE paid_at>=current_date-7) recent,
        count(*) FILTER(WHERE paid_at<current_date-7) previous
    FROM paid WHERE paid_at>=current_date-14 AND paid_at<current_date GROUP BY movie_id
)
SELECT m.id,m.release_date,m.tmdb_popularity,s.supply,s.sold,s.shows,s.weekend,s.weekday,
       t.recent,t.previous FROM movies m LEFT JOIN stats s ON s.movie_id=m.id
       LEFT JOIN trend t ON t.movie_id=m.id ORDER BY m.id
"""


def percentile(samples, value):
    if value is None:
        return None
    if samples[0] == samples[-1]:
        return 50
    return (bisect_left(samples, value) + bisect_right(samples, value) - 1) * 50 / (len(samples) - 1)


def calculate(rows, today):
    before = BEFORE | json.loads(os.getenv("HAL_BEFORE_WEIGHTS", "{}"))
    after = AFTER | json.loads(os.getenv("HAL_AFTER_WEIGHTS", "{}"))
    samples = sorted(m["tmdb_popularity"] for m in rows if m["tmdb_popularity"] is not None)
    for row in rows:
        supply = row["supply"] or 0
        sold = row["sold"] or 0
        rate = sold / supply if supply else None
        recent, previous = row["recent"] or 0, row["previous"] or 0
        # Symmetric growth is bounded and defined even for the first sale.
        growth = 100 * recent / (recent + previous) if recent + previous else None
        metrics = dict(
            P=percentile(samples, row["tmdb_popularity"]),
            V=None,
            F=None,
            O=100 * rate if supply else None,
            G=growth,
        )
        released = row["release_date"] and row["release_date"] <= today
        weights = dict(after if released else before)
        if released:
            weights["O"] *= supply / (supply + 300) * min(1, (row["shows"] or 0) / 3)
            weights["G"] *= (recent + previous) / (recent + previous + 20)
        active = {k: w for k, w in weights.items() if metrics.get(k) is not None and w > 0}
        score = sum(metrics[k] * w for k, w in active.items()) / sum(active.values()) if active else None
        basis = dict(
            metrics=metrics,
            weights=active,
            sold=sold,
            supply=supply,
            rate=rate,
            recent=recent,
            previous=previous,
            weekend=row["weekend"],
            weekday=row["weekday"],
        )
        yield (round(score, 2) if score is not None else None, basis, row["id"])


def recalculate():
    with db_conn() as db, db.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('hal-demand'))")
        cur.execute(METRICS)
        rows = list(calculate(cur.fetchall(), japan_today()))
        cur.executemany(
            """UPDATE movies SET demand_score=%s,demand_basis=%s,demand_calculated_at=now()
                           WHERE id=%s""",
            [(s, Jsonb(b), i) for s, b, i in rows],
        )
        return len(rows)


def ranking(movies):
    ranked = sorted(
        (m for m in movies if m["demand_score"] is not None), key=lambda m: (-m["demand_score"], m["id"])
    )
    for index, movie in enumerate(ranked):
        fraction = index / len(ranked)
        rank = "SABCD"[bisect_right([0.1, 0.3, 0.6, 0.9], fraction)]
        movie.update(rank=rank, position=index + 1, target=TARGETS[rank])
    return ranked
